"""
Slack Marketing Agent — Generates marketing copy and sends real Slack messages + Emails.
"""
import json
import os
import sys
import requests
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agents.message_bus import send_message, get_latest_message
import config
from agents.ui_utils import print_step, print_status_update

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

AGENT = "marketing"
SLACK_TOKEN = os.environ.get("SLACK_BOT_TOKEN", "")


from agents.ai_router import ai_call

def _llm(prompt: str) -> str:
    return ai_call(prompt)


class SlackMarketingAgent:
    def __init__(self):
        self.email_status = "skipped"   # sent | failed | skipped
        self.slack_statuses = []        # one entry per post: sent | failed | skipped

    @property
    def slack_status(self) -> str:
        if "failed" in self.slack_statuses:
            return "failed"
        return "sent" if "sent" in self.slack_statuses else "skipped"

    def revise(self, spec: dict, issues: list) -> dict:
        """Rewrite the copy based on QA feedback. Nothing is sent."""
        print("\n🔄 [MARKETING AGENT] Revising copy based on QA feedback...")
        return self._generate_copy(spec, "FIX THESE PROBLEMS:\n" + "\n".join(f"- {i}" for i in issues))

    def _generate_copy(self, spec: dict, focus: str = "") -> dict:
        prompt = f"""You are a Growth Marketing Manager. Based on this product spec:
{json.dumps(spec, indent=2)}

Generate:
1. "tagline": A catchy product tagline (under 10 words)
2. "description": A short product description (2-3 sentences)
3. "email_subject": Subject for a cold outreach email
4. "email_body": HTML body for the cold outreach email
5. "social_posts": String array of 3 social media drafts

Do NOT invent URLs, domains, testimonials, statistics or customers. Include no links.
Do not claim the product is already available.
{focus}

Return ONLY a valid JSON object."""

        response = _llm(prompt)
        response = response.replace("```json", "").replace("```", "").strip()
        try:
            return json.loads(response)
        except Exception:
            return {
                "tagline": "Automate your sales pipeline effortlessly.",
                "description": "ConvoSol AI Sales OS finds and emails leads automatically.",
                "email_subject": "Automate your lead generation today",
                "email_body": "<p>Hi there,</p><p>We can help you automate sales. Reply to book a call.</p>",
                "social_posts": ["Just launched our new AI sales agent! #AI #Sales", "Stop manual prospecting.", "Try ConvoSol today."]
            }

    def _send_email(self, subject: str, html_body: str, to_email: str) -> bool:
        if config.GMAIL_APP_PASSWORD in ("", "your_app_password_here") or config.GMAIL_ADDRESS == "your_email@gmail.com":
            print("⚠️ [MARKETING] Warning: Gmail is not configured. Skipping email.")
            self.email_status = "skipped"
            return False
        print(f"   📧 Sending real email to {to_email}...")
        try:
            msg = MIMEMultipart()
            msg['From'] = f"{config.GMAIL_SENDER_NAME} <{config.GMAIL_ADDRESS}>"
            msg['To'] = to_email
            msg['Subject'] = subject
            msg.attach(MIMEText(html_body, 'html'))

            server = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10)
            server.login(config.GMAIL_ADDRESS, config.GMAIL_APP_PASSWORD)
            server.sendmail(config.GMAIL_ADDRESS, to_email, msg.as_string())
            server.quit()
            print("   ✅ Email sent successfully.")
            self.email_status = "sent"
            return True
        except Exception as e:
            print(f"   ❌ Email failed: {e}")
            self.email_status = "failed"
            return False

    def post_final_summary(self, summary_info: dict, pr_url: str) -> bool:
        """Used by CEO at the very end to post Block Kit message to Slack."""
        if not SLACK_TOKEN:
            print("⚠️ [MARKETING] Warning: SLACK_BOT_TOKEN not found. Skipping Slack post.")
            self.slack_statuses.append("skipped")
            return False

        tagline = summary_info.get("tagline", "New Launch")
        if "startup" in summary_info:
            desc = f"MAS run finished for: {summary_info['startup']}"
        else:
            desc = summary_info.get("description") or "Marketing copy is ready."
        pr_text = f"<{pr_url}|View PR>" if pr_url else "not created"

        payload = {
            "channel": "#launches",
            "blocks": [
                {
                    "type": "header",
                    "text": {"type": "plain_text", "text": ("🚀 LaunchMind: " + tagline)[:150]}
                },
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": desc}
                },
                {
                    "type": "section",
                    "fields": [
                        {"type": "mrkdwn", "text": f"*GitHub PR:* {pr_text}"},
                        {"type": "mrkdwn", "text": f"*QA Status:* {summary_info.get('qa_verdict', 'pending').upper()}"}
                    ]
                }
            ]
        }
        
        r = requests.post(
            "https://slack.com/api/chat.postMessage",
            headers={"Authorization": f"Bearer {SLACK_TOKEN}"},
            json=payload
        )
        if r.status_code == 200 and r.json().get("ok"):
            print("   💬 Slack message posted successfully via Block Kit!")
            self.slack_statuses.append("sent")
            return True
        else:
            print(f"   ❌ Slack API Error: {r.text}")
            self.slack_statuses.append("failed")
            return False

    def run(self, spec: dict, pr_url: str = "") -> dict:
        print_step("marketing", "Launching Marketing Campaign")
        
        # Step 1: Generate Copy
        copy = self._generate_copy(spec)
        print_status_update("Marketing copy generated.")

        # Step 2: Send Email
        email_sent = self._send_email(
            subject=f"Exciting News: {copy.get('tagline')}",
            html_body=copy.get('email_body', ''),
            to_email=config.GMAIL_ADDRESS
        )
        if email_sent:
            print_status_update("Email sent via Gmail SMTP.")

        # Step 3: Post to Slack
        if self.post_final_summary(copy, pr_url):
            print_status_update("Slack notification posted to #launches.")

        # Return to CEO
        send_message(AGENT, "ceo", "result", copy)
        return copy
