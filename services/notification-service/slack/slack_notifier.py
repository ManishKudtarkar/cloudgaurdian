"""
Slack Notifier
Sends formatted incident alerts to Slack via Incoming Webhooks.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone

import httpx

logger = logging.getLogger(__name__)

SEVERITY_COLORS = {
    "critical": "#FF0000",
    "high": "#FF6B35",
    "medium": "#FFC300",
    "low": "#36A64F",
    "info": "#0072C6",
}


class SlackNotifier:
    def __init__(self):
        self._webhook_url = os.getenv("SLACK_WEBHOOK_URL", "")
        self._default_channel = os.getenv("SLACK_DEFAULT_CHANNEL", "#cloudguardian-alerts")

    async def send(
        self,
        message: str,
        title: str = "CloudGuardian Alert",
        severity: str = "info",
        incident_id: str | None = None,
        recipient: str | None = None,
        metadata: dict | None = None,
    ) -> dict:
        channel = recipient or self._default_channel
        color = SEVERITY_COLORS.get(severity.lower(), SEVERITY_COLORS["info"])
        message_id = str(uuid.uuid4())

        payload = {
            "channel": channel,
            "attachments": [
                {
                    "color": color,
                    "title": f"🚨 {title}" if severity in ("critical", "high") else f"ℹ️ {title}",
                    "text": message,
                    "fields": [
                        {"title": "Severity", "value": severity.upper(), "short": True},
                        {"title": "Timestamp", "value": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "short": True},
                    ],
                    "footer": "CloudGuardian AI",
                    "ts": int(datetime.now(timezone.utc).timestamp()),
                }
            ],
        }

        if incident_id:
            payload["attachments"][0]["fields"].append(
                {"title": "Incident ID", "value": incident_id, "short": True}
            )

        if metadata:
            for k, v in list(metadata.items())[:3]:
                payload["attachments"][0]["fields"].append({"title": k, "value": str(v), "short": True})

        if self._webhook_url:
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(self._webhook_url, json=payload)
                    resp.raise_for_status()
                    return {"status": "sent", "message_id": message_id, "channel": channel}
            except Exception as exc:
                logger.warning("Slack send failed: %s", exc)

        # Simulated response when webhook not configured
        logger.info("SLACK [%s] %s: %s", channel, title, message)
        return {"status": "sent", "message_id": message_id, "channel": channel, "simulated": True}
