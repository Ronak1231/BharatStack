import logging
import smtplib
import threading
from email.message import EmailMessage

from app.config import get_settings

log = logging.getLogger(__name__)


def send_email(to: str, subject: str, body: str) -> bool:
    s = get_settings()
    if not (to and s.smtp_user and s.smtp_password):
        log.warning("SMTP not configured or no recipient; skipping email '%s'", subject)
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from or s.smtp_user, to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            smtp.starttls()
            smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as e:
        log.error("Failed to send email: %s", e)
        return False


def lead_email_body(tenant_name: str, lead: dict) -> tuple[str, str]:
    subject = f"New lead for {tenant_name}: {lead.get('name') or 'Unknown'}"
    body = (f"You have a new lead from your chatbot ({lead.get('source')}).\n\n"
            f"Name:  {lead.get('name')}\nPhone: {lead.get('phone')}\nEmail: {lead.get('email') or '-'}\n"
            f"Need:  {lead.get('need') or '-'}\n\n--- Conversation ---\n{lead.get('transcript')}\n")
    return subject, body


def notify_lead_async(owner_email: str, tenant_name: str, lead: dict) -> None:
    subject, body = lead_email_body(tenant_name, lead)
    threading.Thread(target=send_email, args=(owner_email, subject, body), daemon=True).start()
