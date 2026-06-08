"""
Microsoft Teams Notifier
Sends incident alerts to MS Teams via Incoming Webhook connector.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone

import httpx

logger = logging.getLogger(__name__)

SEVERITY_COLOR = {
    "critical": "FF0000",
    "high": "FF6B35",
    "medium": "FFC300",
    "low": "36A64F",
    "info": "0072C6",
}


class TeamsNotifier:
    def __init__(self):
        self._webhook_url = os.getenv("TEAMS_WEBHOOK_URL", "")

    async def send(
        self,
        message: str,
        title: str = "CloudGuardian Alert",
        severity: str = "info",
        incident_id: str | None = None,
        recipient: str | None = None,
        metadata: dict | None = None,
    ) -> dict:
        message_id = str(uuid.uuid4())
        color = SEVERITY_COLOR.get(severity.lower(), SEVERITY_COLOR["info"])

        facts = [
            {"name": "Severity", "value": severity.upper()},
            {"name": "Time", "value": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")},
        ]
        if incident_id:
            facts.append({"name": "Incident ID", "value": incident_id})
        if metadata:
            for k, v in list(metadata.items())[:3]:
                facts.append({"name": k, "value": str(v)})

        payload = {
            "@type": "MessageCard",
            "@context": "http://schema.org/extensions",
            "themeColor": color,
            "summary": title,
            "sections": [
                {
                    "activityTitle": f"**{title}**",
                    "activitySubtitle": f"Severity: {severity.upper()}",
                    "activityImage": "https://cloudguardian.ai/logo.png",
                    "facts": facts,
                    "text": message,
                }
            ],
            "potentialAction": [
                {
                    "@type": "OpenUri",
                    "name": "View in Dashboard",
                    "targets": [{"os": "default", "uri": "https://dashboard.cloudguardian.ai"}],
                }
            ],
        }

        if self._webhook_url:
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(self._webhook_url, json=payload)
                    resp.raise_for_status()
                return {"status": "sent", "message_id": message_id}
            except Exception as exc:
                logger.warning("Teams send failed: %s", exc)

        logger.info("TEAMS [%s]: %s", title, message[:100])
        return {"status": "sent", "message_id": message_id, "simulated": True}
