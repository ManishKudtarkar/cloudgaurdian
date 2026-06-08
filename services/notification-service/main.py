"""
CloudGuardian AI - Notification Service
Sends incident alerts and status updates via Slack, Email, and MS Teams.
"""

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from slack.slack_notifier import SlackNotifier
from email.email_notifier import EmailNotifier
from teams.teams_notifier import TeamsNotifier

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

slack = SlackNotifier()
emailer = EmailNotifier()
teams = TeamsNotifier()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Notification Service started")
    yield


app = FastAPI(title="CloudGuardian Notification Service", version="1.0.0", lifespan=lifespan)


CHANNEL_MAP = {
    "slack": slack,
    "email": emailer,
    "teams": teams,
}


class NotificationRequest(BaseModel):
    channel: str = Field(..., description="Channel: slack, email, teams")
    message: str
    title: Optional[str] = "CloudGuardian Alert"
    severity: Optional[str] = "info"
    incident_id: Optional[str] = None
    recipient: Optional[str] = None   # email address or slack channel
    metadata: Optional[dict] = Field(default_factory=dict)


class NotificationResponse(BaseModel):
    status: str
    channel: str
    message_id: Optional[str] = None


@app.post("/notifications/send", response_model=NotificationResponse, tags=["Notifications"])
async def send_notification(req: NotificationRequest):
    notifier = CHANNEL_MAP.get(req.channel.lower())
    if not notifier:
        raise HTTPException(status_code=400, detail=f"Unsupported channel: {req.channel}. Use: slack, email, teams")

    try:
        result = await notifier.send(
            message=req.message,
            title=req.title,
            severity=req.severity,
            incident_id=req.incident_id,
            recipient=req.recipient,
            metadata=req.metadata or {},
        )
        return NotificationResponse(**result, channel=req.channel)
    except Exception as exc:
        logger.error("Notification failed via %s: %s", req.channel, exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/notifications/broadcast", tags=["Notifications"])
async def broadcast(req: NotificationRequest):
    """Send to all configured channels simultaneously."""
    results = {}
    for channel, notifier in CHANNEL_MAP.items():
        try:
            result = await notifier.send(
                message=req.message,
                title=req.title,
                severity=req.severity,
                incident_id=req.incident_id,
            )
            results[channel] = result
        except Exception as exc:
            results[channel] = {"status": "failed", "error": str(exc)}

    return {"broadcast_results": results}


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "healthy", "service": "notification-service"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8007, reload=True)
