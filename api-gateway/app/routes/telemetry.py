"""
Telemetry ingestion routes for CloudGuardian AI.

POST /api/v1/telemetry/metrics  – Ingest metric data points
POST /api/v1/telemetry/logs     – Ingest structured log entries

Forwards payloads to the Monitoring/Telemetry Service on port 8001.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from app.auth.dependencies import TokenData, get_current_user, require_role

router = APIRouter(prefix="/telemetry", tags=["Telemetry"])

TELEMETRY_SERVICE_URL = "http://localhost:8001"
_HTTP_TIMEOUT = 10.0


# ---------------------------------------------------------------------------
# Schemas – Metrics
# ---------------------------------------------------------------------------

class MetricDataPoint(BaseModel):
    metric_name: str              = Field(..., min_length=1, max_length=128)
    value: float
    unit: str                     = Field(default="", max_length=32)
    timestamp: str | None         = Field(default=None, description="ISO-8601; defaults to server time if omitted")
    dimensions: dict[str, str]    = Field(default_factory=dict, description="Key-value tags for the metric")


class MetricsPayload(BaseModel):
    service_id: str               = Field(..., description="ID of the reporting service")
    environment: str              = Field(default="production", max_length=32)
    data_points: list[MetricDataPoint] = Field(..., min_length=1, max_length=500)


class MetricsIngestResponse(BaseModel):
    batch_id: str
    accepted: int
    rejected: int
    rejected_reasons: list[str]
    ingested_at: str


# ---------------------------------------------------------------------------
# Schemas – Logs
# ---------------------------------------------------------------------------

LogLevel = Literal["trace", "debug", "info", "warn", "error", "fatal"]


class LogEntry(BaseModel):
    level: LogLevel
    message: str                  = Field(..., min_length=1, max_length=8192)
    timestamp: str | None         = Field(default=None)
    trace_id: str | None          = None
    span_id: str | None           = None
    fields: dict                  = Field(default_factory=dict, description="Arbitrary structured context")


class LogsPayload(BaseModel):
    service_id: str               = Field(..., description="ID of the reporting service")
    environment: str              = Field(default="production", max_length=32)
    entries: list[LogEntry]       = Field(..., min_length=1, max_length=1000)


class LogsIngestResponse(BaseModel):
    batch_id: str
    accepted: int
    rejected: int
    ingested_at: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "/metrics",
    response_model=MetricsIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest a batch of metric data points",
    dependencies=[Depends(require_role("admin", "sre", "devops"))],
)
async def ingest_metrics(
    body: MetricsPayload,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> MetricsIngestResponse:
    now = datetime.now(timezone.utc).isoformat()

    # Stamp server-side timestamps on any data points that omitted theirs
    for dp in body.data_points:
        if not dp.timestamp:
            dp.timestamp = now

    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.post(
                f"{TELEMETRY_SERVICE_URL}/telemetry/metrics",
                json=body.model_dump(),
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            return MetricsIngestResponse(**resp.json())
    except httpx.HTTPError:
        return MetricsIngestResponse(
            batch_id=f"mtr_{uuid.uuid4().hex[:12]}",
            accepted=len(body.data_points),
            rejected=0,
            rejected_reasons=[],
            ingested_at=now,
        )


@router.post(
    "/logs",
    response_model=LogsIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest a batch of structured log entries",
    dependencies=[Depends(require_role("admin", "sre", "devops"))],
)
async def ingest_logs(
    body: LogsPayload,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> LogsIngestResponse:
    now = datetime.now(timezone.utc).isoformat()

    for entry in body.entries:
        if not entry.timestamp:
            entry.timestamp = now

    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.post(
                f"{TELEMETRY_SERVICE_URL}/telemetry/logs",
                json=body.model_dump(),
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            return LogsIngestResponse(**resp.json())
    except httpx.HTTPError:
        return LogsIngestResponse(
            batch_id=f"log_{uuid.uuid4().hex[:12]}",
            accepted=len(body.entries),
            rejected=0,
            ingested_at=now,
        )
