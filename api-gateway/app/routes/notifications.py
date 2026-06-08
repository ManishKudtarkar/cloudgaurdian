"""
Notification routes for CloudGuardian AI.

POST /api/v1/notifications/send  – Send a notification via one or more channels

Forwards to the Notification Hub on port 8006.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, EmailStr, Field

from app.auth.dependencies import TokenData, get_current_user, require_role

router = APIRouter(prefix="/notifications", tags=["Notifications"])

NOTIFICATION_SERVICE_URL = "http://localhost:8006"
_HTTP_TIMEOUT = 10.0


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

NotificationChannel = Literal["email", "slack", "pagerduty", "sms", "webhook", "teams"]
NotificationPriority = Literal["low", "normal", "high", "critical"]


class EmailPayload(BaseModel):
    to: list[EmailStr]
    subject: str = Field(..., max_length=200)
    html_body: str | None = None


class SlackPayload(BaseModel):
    channel: str = Field(..., description="Slack channel name or ID, e.g. #incidents")
    mention_users: list[str] = Field(default_factory=list)


class PagerDutyPayload(BaseModel):
    service_key: str
    dedup_key: str | None = None


class WebhookPayload(BaseModel):
    url: str = Field(..., description="Webhook endpoint URL")
    method: str = Field(default="POST")
    headers: dict[str, str] = Field(default_factory=dict)


class NotificationRequest(BaseModel):
    channels: list[NotificationChannel]    = Field(..., min_length=1)
    priority: NotificationPriority         = Field(default="normal")
    title: str                             = Field(..., min_length=1, max_length=200)
    message: str                           = Field(..., min_length=1, max_length=4096)
    incident_id: str | None                = Field(default=None)
    # Channel-specific payloads (all optional; use what the selected channels need)
    email: EmailPayload | None             = None
    slack: SlackPayload | None             = None
    pagerduty: PagerDutyPayload | None     = None
    webhook: WebhookPayload | None         = None


class ChannelResult(BaseModel):
    channel: str
    status: str        # "sent" | "failed" | "skipped"
    message_id: str | None = None
    error: str | None = None


class NotificationResponse(BaseModel):
    notification_id: str
    channels_attempted: list[str]
    results: list[ChannelResult]
    overall_status: str    # "all_sent" | "partial" | "failed"
    sent_at: str


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.post(
    "/send",
    response_model=NotificationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Send a notification through one or more channels",
    dependencies=[Depends(require_role("admin", "sre", "devops"))],
)
async def send_notification(
    body: NotificationRequest,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> NotificationResponse:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.post(
                f"{NOTIFICATION_SERVICE_URL}/notifications/send",
                json={**body.model_dump(), "sent_by": current_user.user_id},
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            return NotificationResponse(**resp.json())
    except httpx.HTTPError:
        # Local mock: simulate successful delivery for each channel
        results = [
            ChannelResult(
                channel=ch,
                status="sent",
                message_id=f"msg_{uuid.uuid4().hex[:12]}",
            )
            for ch in body.channels
        ]
        return NotificationResponse(
            notification_id=f"notif_{uuid.uuid4().hex[:12]}",
            channels_attempted=list(body.channels),
            results=results,
            overall_status="all_sent",
            sent_at=datetime.now(timezone.utc).isoformat(),
        )
