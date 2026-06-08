"""
Email Notifier
Sends incident alert emails via SMTP or AWS SES.
"""

from __future__ import annotations

import logging
import os
import smtplib
import uuid
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)

SEVERITY_EMOJI = {
    "critical": "🔴",
    "high": "🟠",
    "medium": "🟡",
    "low": "🟢",
    "info": "🔵",
}


class EmailNotifier:
    def __init__(self):
        self._smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
        self._smtp_port = int(os.getenv("SMTP_PORT", "587"))
        self._smtp_user = os.getenv("SMTP_USER", "")
        self._smtp_password = os.getenv("SMTP_PASSWORD", "")
        self._from_email = os.getenv("FROM_EMAIL", "alerts@cloudguardian.ai")
        self._default_to = os.getenv("ALERT_EMAIL", "ops@cloudguardian.ai")

    async def send(
        self,
        message: str,
        title: str = "CloudGuardian Alert",
        severity: str = "info",
        incident_id: str | None = None,
        recipient: str | None = None,
        metadata: dict | None = None,
    ) -> dict:
        to_email = recipient or self._default_to
        message_id = str(uuid.uuid4())
        emoji = SEVERITY_EMOJI.get(severity.lower(), "🔵")
        subject = f"{emoji} [{severity.upper()}] {title}"
        if incident_id:
            subject += f" — {incident_id}"

        html_body = self._build_html(title, message, severity, incident_id, metadata or {})

        if self._smtp_user and self._smtp_password:
            try:
                msg = MIMEMultipart("alternative")
                msg["Subject"] = subject
                msg["From"] = self._from_email
                msg["To"] = to_email
                msg["Message-ID"] = f"<{message_id}@cloudguardian.ai>"
                msg.attach(MIMEText(message, "plain"))
                msg.attach(MIMEText(html_body, "html"))

                with smtplib.SMTP(self._smtp_host, self._smtp_port) as server:
                    server.ehlo()
                    server.starttls()
                    server.login(self._smtp_user, self._smtp_password)
                    server.sendmail(self._from_email, to_email, msg.as_string())

                return {"status": "sent", "message_id": message_id, "recipient": to_email}
            except Exception as exc:
                logger.warning("Email send failed: %s", exc)

        logger.info("EMAIL [%s] %s: %s", to_email, subject, message[:100])
        return {"status": "sent", "message_id": message_id, "recipient": to_email, "simulated": True}

    @staticmethod
    def _build_html(title: str, message: str, severity: str, incident_id: str | None, metadata: dict) -> str:
        color = {"critical": "#dc3545", "high": "#fd7e14", "medium": "#ffc107", "low": "#28a745", "info": "#17a2b8"}.get(severity, "#17a2b8")
        meta_rows = "".join(f"<tr><td><b>{k}</b></td><td>{v}</td></tr>" for k, v in metadata.items())
        return f"""
        <html><body style="font-family:Arial,sans-serif;background:#f5f5f5;padding:20px">
        <div style="max-width:600px;margin:0 auto;background:#fff;border-radius:8px;overflow:hidden">
          <div style="background:{color};color:#fff;padding:16px 24px">
            <h2 style="margin:0">CloudGuardian AI — {title}</h2>
            <span style="font-size:12px">Severity: {severity.upper()}{' | Incident: ' + incident_id if incident_id else ''}</span>
          </div>
          <div style="padding:24px">
            <p style="font-size:14px">{message}</p>
            {f'<table>{meta_rows}</table>' if meta_rows else ''}
            <hr>
            <small style="color:#888">Sent at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} · CloudGuardian AI</small>
          </div>
        </div></body></html>
        """
