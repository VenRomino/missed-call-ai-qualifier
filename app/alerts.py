"""Founder alerts (usage thresholds). Email if SMTP is configured, otherwise a log warning."""

import logging
import smtplib
from email.message import EmailMessage

from app.config import Settings

log = logging.getLogger(__name__)


class AdminAlerter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def alert(self, subject: str, body: str) -> None:
        s = self.settings
        if not (s.admin_alert_email and s.smtp_host):
            log.warning("ADMIN ALERT: %s | %s", subject, body)
            return
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = s.smtp_from or s.smtp_username
        msg["To"] = s.admin_alert_email
        msg.set_content(body)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
                smtp.starttls()
                if s.smtp_username:
                    smtp.login(s.smtp_username, s.smtp_password)
                smtp.send_message(msg)
        except Exception:
            log.exception("admin alert email failed; alert was: %s | %s", subject, body)
