"""
Inbox Agent — finds replies from leads in Gmail and answers them.

Privacy: the mailbox is opened read-only, and only messages FROM a lead we have
already emailed, received AFTER that first email, are fetched.
"""
import email
import imaplib
import re
import time
from datetime import datetime, timezone
from email import policy
from email.utils import parseaddr

from bs4 import BeautifulSoup

from agents.email_agent import send_gmail
from agents.preflight import gmail_configured
from config import GMAIL_ADDRESS, GMAIL_APP_PASSWORD, FOUNDER_NAME
from database import (get_conn, get_lead, get_outreach, log_outreach, syslog,
                      update_deal_stage, update_lead)

MAX_BYTES = 200_000  # enough for the text of any reply; attachments are cut off
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class InboxError(Exception):
    """Message is safe to show to the user."""


def _emailed_leads() -> list[dict]:
    """Leads with at least one sent email, and when the first one was sent (UTC)."""
    conn = get_conn()
    rows = conn.execute("""
        SELECT l.id, l.email, l.status, MIN(o.sent_at) AS first_sent
        FROM leads l JOIN outreach o ON o.lead_id = l.id
        WHERE o.channel='email' AND o.status='sent' AND COALESCE(l.email,'') != ''
        GROUP BY l.id""").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def _text_of(msg) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return "(no text in this email)"
    try:
        text = part.get_content()
    except (LookupError, ValueError):  # unknown charset
        text = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
    if part.get_content_type() == "text/html":
        text = BeautifulSoup(text, "html.parser").get_text("\n")
    # Hide the quoted earlier email ("On <date>, <name> wrote:"), unless nothing else is left
    answer = re.split(r"^On .{5,200}?wrote:\s*$", text, maxsplit=1, flags=re.M | re.S)[0]
    return (answer.strip() or text.strip())[:20000]


def _fetch_from(box, lead: dict) -> list[dict]:
    address = lead["email"].strip()
    # The address goes into an IMAP command, so accept only plain ones
    if not re.fullmatch(r"[A-Za-z0-9._%+\-']+@[A-Za-z0-9.\-]+", address):
        return []
    since = datetime.fromisoformat(lead["first_sent"]).replace(tzinfo=timezone.utc)
    day = time.gmtime(since.timestamp() - 86400)  # a day early: IMAP compares dates without timezones
    _, found = box.search(None, "FROM", f'"{address}"', "SINCE",
                          f"{day.tm_mday:02d}-{MONTHS[day.tm_mon - 1]}-{day.tm_year}")
    replies = []
    for num in (found[0] or b"").split():
        _, data = box.fetch(num, f"(INTERNALDATE BODY.PEEK[]<0.{MAX_BYTES}>)")
        part = next((d for d in data if isinstance(d, tuple)), None)
        if part is None:
            continue
        meta = b" ".join([part[0]] + [d for d in data if isinstance(d, bytes)])
        received = imaplib.Internaldate2tuple(meta)
        when = time.mktime(received) if received else time.time()
        msg = email.message_from_bytes(part[1], policy=policy.default)
        # FROM "a@b.com" also matches "xa@b.com"
        if when < since.timestamp() or parseaddr(str(msg["From"]))[1].lower() != address.lower():
            continue
        received_at = datetime.fromtimestamp(when, timezone.utc).isoformat()
        replies.append({
            "message_id": " ".join(str(msg["Message-ID"] or f"{address} {received_at}").split()),
            "subject": " ".join(str(msg["Subject"] or "").split()),
            "body": _text_of(msg),
            "received_at": received_at,
        })
    return replies


def sync_inbox() -> int:
    """Fetch new replies. Returns how many were new."""
    if not gmail_configured():
        raise InboxError("Gmail is not set up. Add GMAIL_ADDRESS and GMAIL_APP_PASSWORD to ai-sales-system/.env and restart the dashboard.")
    leads = _emailed_leads()
    if not leads:
        return 0

    try:
        with imaplib.IMAP4_SSL("imap.gmail.com", timeout=30) as box:
            try:
                box.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
            except imaplib.IMAP4.error:
                raise InboxError("Gmail rejected the login. Use a 16-character app password in ai-sales-system/.env.")
            box.select("INBOX", readonly=True)
            found = [(lead, _fetch_from(box, lead)) for lead in leads]
    except (OSError, imaplib.IMAP4.error) as e:
        syslog("Inbox", f"Sync failed: {type(e).__name__}", "error")
        raise InboxError("Could not read Gmail. Check your internet connection and try again.")

    new = 0
    for lead, replies in found:
        conn = get_conn()
        added = sum(conn.execute(
            "INSERT OR IGNORE INTO replies (lead_id,message_id,subject,body,received_at) VALUES (?,?,?,?,?)",
            (lead["id"], r["message_id"], r["subject"], r["body"], r["received_at"])).rowcount for r in replies)
        conn.commit()
        conn.close()
        new += added
        # Never move a lead back from a later stage
        if added and lead["status"] in ("new", "researched", "contacted", "cold"):
            update_lead(lead["id"], status="replied")
            update_deal_stage(lead["id"], "replied")
    syslog("Inbox", f"Checked {len(leads)} leads, {new} new replies")
    return new


def get_inbox() -> list[dict]:
    """One entry per lead that replied, waiting ones first, then newest."""
    conn = get_conn()
    leads = [dict(r) for r in conn.execute("""
        SELECT id, name, company, email FROM leads
        WHERE status='replied' OR id IN (SELECT lead_id FROM replies)""").fetchall()]
    for lead in leads:
        lead["messages"] = [dict(r) for r in conn.execute(
            "SELECT subject, body, received_at, answered_at FROM replies WHERE lead_id=? ORDER BY received_at",
            (lead["id"],)).fetchall()]
        lead["waiting"] = any(not m["answered_at"] for m in lead["messages"])
    conn.close()
    leads.sort(key=lambda l: (l["waiting"], l["messages"][-1]["received_at"] if l["messages"] else ""), reverse=True)
    return leads


def send_reply(lead_id: int, text: str) -> str:
    """Send the user's answer to the lead. Returns the address it went to."""
    lead = get_lead(lead_id)
    if not lead or not lead.get("email"):
        raise InboxError("This lead has no email address.")
    if not gmail_configured():
        raise InboxError("Gmail is not set up, so nothing was sent. Add it to ai-sales-system/.env and restart the dashboard.")

    conn = get_conn()
    last = conn.execute("SELECT id, message_id, subject FROM replies WHERE lead_id=? ORDER BY received_at DESC LIMIT 1",
                        (lead_id,)).fetchone()
    conn.close()
    sent = [o for o in get_outreach(lead_id) if o["channel"] == "email" and o["subject"]]
    subject = (last["subject"] if last else "") or (sent[0]["subject"] if sent else "") or "Our conversation"
    subject = " ".join(subject.split())
    if not subject.lower().startswith("re:"):
        subject = "Re: " + subject
    headers = {}
    if last and re.fullmatch(r"<[^<>\s]+>", last["message_id"]):
        headers = {"In-Reply-To": last["message_id"], "References": last["message_id"]}

    ok = send_gmail(lead["email"], subject, text, headers)
    log_outreach(lead_id, "email", text, subject, "sent" if ok else "failed")
    if not ok:
        raise InboxError("Gmail did not accept the email, so it was not sent. See System logs for the reason.")
    if last:
        conn = get_conn()
        conn.execute("UPDATE replies SET answered_at=? WHERE lead_id=? AND answered_at IS NULL",
                     (datetime.now(timezone.utc).isoformat(), lead_id))
        conn.commit()
        conn.close()
    return lead["email"]


def reply_template(lead: dict) -> str:
    return f"Hi {lead.get('name') or 'there'},\n\n\n\nBest regards,\n{FOUNDER_NAME}"
