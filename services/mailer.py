import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import List


def _build_email(to: List[str], subject: str, body_html: str) -> MIMEMultipart:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = os.getenv("GMAIL_USER")
    msg["To"]      = ", ".join(to)
    msg.attach(MIMEText(body_html, "html"))
    return msg


def _send(msg: MIMEMultipart):
    gmail_user = os.getenv("GMAIL_USER")
    gmail_pass = os.getenv("GMAIL_APP_PASSWORD")  # Gmail App Password, not account password

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(gmail_user, gmail_pass)
        server.send_message(msg)


def send_session_summary(
    user_email: str,
    user_name: str,
    summary: str,
    session_id: str
):
    """Send summary to both user and admin."""
    admin_email = os.getenv("ADMIN_EMAIL")
    subject = f"Enquiry Summary – {user_name} (Session #{session_id[-6:].upper()})"

    html = f"""
    <div style="font-family:sans-serif;max-width:640px;margin:0 auto;color:#1a1a1a;">
      <div style="background:#0f0e0d;padding:24px 32px;border-radius:12px 12px 0 0;">
        <h2 style="color:#f7f5f0;margin:0;font-size:20px;">Enquiry Completed</h2>
        <p style="color:rgba(247,245,240,0.5);margin:4px 0 0;font-size:13px;">
          Session #{session_id[-6:].upper()} &nbsp;·&nbsp; {user_name}
        </p>
      </div>
      <div style="background:#f7f5f0;padding:28px 32px;border-radius:0 0 12px 12px;border:1px solid #e5e1d8;border-top:none;">
        <pre style="white-space:pre-wrap;font-family:sans-serif;font-size:14px;line-height:1.7;color:#3a3835;">{summary}</pre>
        <hr style="border:none;border-top:1px solid #e5e1d8;margin:24px 0;">
        <p style="font-size:12px;color:#7a7670;margin:0;">
          This summary was automatically generated at the end of the enquiry session.
        </p>
      </div>
    </div>
    """

    try:
        msg = _build_email([user_email, admin_email], subject, html)
        _send(msg)
        return True
    except Exception as e:
        print(f"[EMAIL ERROR] {e}")
        return False
