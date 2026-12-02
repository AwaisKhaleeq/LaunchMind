"""
Preflight — checks every connection before a live run starts.
Nothing is created, posted or emailed by these checks.
"""
import os
import smtplib
import requests

import config

OK, FAIL, SKIP = "ok", "failed", "skipped"
TIMEOUT = 15


def gmail_configured() -> bool:
    return (config.GMAIL_APP_PASSWORD not in ("", "your_app_password_here")
            and config.GMAIL_ADDRESS not in ("", "your_email@gmail.com"))


def check_ai() -> tuple[str, str]:
    if config.USE_MOCK_AI:
        return SKIP, "mock AI is on"
    key = config.OPENROUTER_KEY
    if not key or key.startswith("your_"):
        if config.GEMINI_KEYS[0].startswith("your_") and config.GROK_KEYS[0].startswith("your_"):
            return FAIL, "no AI key in .env"
        return SKIP, "no OpenRouter key; the Gemini/Grok key was not checked"
    r = requests.get("https://openrouter.ai/api/v1/key",
                     headers={"Authorization": f"Bearer {key}"}, timeout=TIMEOUT)
    if r.status_code != 200:
        return FAIL, f"OpenRouter rejected the key (HTTP {r.status_code})"
    return OK, "OpenRouter key accepted"


def check_github() -> tuple[str, str]:
    token = os.environ.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPO", "")
    if not token:
        return SKIP, "no GITHUB_TOKEN in .env"
    if not repo or "<" in repo:
        return FAIL, "GITHUB_REPO is not set in .env (use owner/repo)"
    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github+json"}
    base = f"https://api.github.com/repos/{repo}"

    r = requests.get(f"{base}/git/refs/heads/main", headers=headers, timeout=TIMEOUT)
    if r.status_code == 401:
        return FAIL, "token is wrong, expired or revoked"
    if r.status_code != 200:
        return FAIL, f"cannot read branch 'main' of {repo} (HTTP {r.status_code})"

    # Reading works on any public repo, so it says nothing about write access.
    # These requests are deliberately invalid: GitHub answers 422 when the token
    # may write (and creates nothing), or 403/404 when it may not.
    probes = {
        "Contents": ("git/refs", {"ref": "refs/heads/preflight-check", "sha": "0" * 40}),
        "Issues": ("issues", {}),
        "Pull requests": ("pulls", {}),
    }
    denied, unclear = [], []
    for name, (path, body) in probes.items():
        code = requests.post(f"{base}/{path}", headers=headers, json=body, timeout=TIMEOUT).status_code
        if code in (401, 403, 404):
            denied.append(name)
        elif code != 422:
            unclear.append(f"{name} (HTTP {code})")
    if denied:
        return FAIL, "token needs 'Read and write' for: " + ", ".join(denied)
    if unclear:
        return SKIP, "write access could not be confirmed for: " + ", ".join(unclear)
    return OK, f"can write to {repo}"


def check_slack() -> tuple[str, str]:
    token = os.environ.get("SLACK_BOT_TOKEN", "")
    if not token:
        return SKIP, "no SLACK_BOT_TOKEN in .env"
    r = requests.post("https://slack.com/api/auth.test",
                      headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT).json()
    if not r.get("ok"):
        return FAIL, f"Slack rejected the token ({r.get('error')})"
    return OK, "token accepted"


def check_gmail() -> tuple[str, str]:
    if not gmail_configured():
        return SKIP, "not configured"
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=TIMEOUT) as server:
            server.login(config.GMAIL_ADDRESS, config.GMAIL_APP_PASSWORD)
    except smtplib.SMTPAuthenticationError:
        return FAIL, "Gmail rejected the login (use a 16-character app password)"
    return OK, "login accepted"


def run_preflight() -> dict[str, tuple[str, str]]:
    results = {}
    for name, check in (("AI", check_ai), ("GitHub", check_github),
                        ("Slack", check_slack), ("Gmail", check_gmail)):
        try:
            results[name] = check()
        except Exception as e:
            # Only the type: some exception messages can contain request details
            results[name] = (FAIL, f"could not connect ({type(e).__name__})")
    return results
