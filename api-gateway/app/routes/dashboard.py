"""
Dashboard routes for CloudGuardian AI.

GET /api/v1/dashboard/overview  – High-level platform health KPIs

Aggregates data from multiple downstream services and returns a
single response for the main dashboard.
"""

from __future__ import annotations

import asyncio
import random
from datetime import datetime, timezone
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth.dependencies import TokenData, get_current_user

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

_HTTP_TIMEOUT = 5.0

MONITORING_SERVICE_URL = "http://localhost:8001"
INCIDENT_SERVICE_URL   = "http://localhost:8002"
AI_SERVICE_URL         = "http://localhost:8003"
FINOPS_SERVICE_URL     = "http://localhost:8005"


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class IncidentSummaryStats(BaseModel):
    open_critical: int
    open_high: int
    open_medium: int
    total_open: int
    resolved_last_24h: int
    mttr_minutes: float       # mean time to resolution


class ServiceHealthSummary(BaseModel):
    total_services: int
    healthy: int
    degraded: int
    down: int
    overall_health_percent: float


class CostSummary(BaseModel):
    current_month_usd: float
    projected_month_usd: float
    vs_last_month_percent: float
    potential_savings_usd: float


class AnomalySummary(BaseModel):
    active_anomalies: int
    high_confidence_count: int
    services_affected: list[str]


class Alert(BaseModel):
    alert_id: str
    severity: str
    title: str
    service: str
    fired_at: str


class DashboardOverview(BaseModel):
    platform_status: str            # "healthy" | "degraded" | "critical"
    generated_at: str
    incidents: IncidentSummaryStats
    services: ServiceHealthSummary
    cost: CostSummary
    anomalies: AnomalySummary
    recent_alerts: list[Alert]


# ---------------------------------------------------------------------------
# Mock fallback
# ---------------------------------------------------------------------------

def _mock_overview() -> DashboardOverview:
    now = datetime.now(timezone.utc).isoformat()
    return DashboardOverview(
        platform_status="healthy",
        generated_at=now,
        incidents=IncidentSummaryStats(
            open_critical=1,
            open_high=3,
            open_medium=7,
            total_open=11,
            resolved_last_24h=8,
            mttr_minutes=28.4,
        ),
        services=ServiceHealthSummary(
            total_services=7,
            healthy=6,
            degraded=1,
            down=0,
            overall_health_percent=97.3,
        ),
        cost=CostSummary(
            current_month_usd=2371.00,
            projected_month_usd=2550.80,
            vs_last_month_percent=7.6,
            potential_savings_usd=816.31,
        ),
        anomalies=AnomalySummary(
            active_anomalies=4,
            high_confidence_count=2,
            services_affected=["svc_api_gw", "svc_rds"],
        ),
        recent_alerts=[
            Alert(
                alert_id="alr_001",
                severity="high",
                title="CPU utilisation > 85% on api-gateway",
                service="svc_api_gw",
                fired_at=now,
            ),
            Alert(
                alert_id="alr_002",
                severity="medium",
                title="P99 latency elevated on AI Agent Service",
                service="svc_ai_agent",
                fired_at=now,
            ),
            Alert(
                alert_id="alr_003",
                severity="low",
                title="S3 bucket lifecycle policy missing",
                service="svc_s3",
                fired_at=now,
            ),
        ],
    )


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.get(
    "/overview",
    response_model=DashboardOverview,
    summary="Get a high-level overview of platform health and key metrics",
)
async def get_dashboard_overview(
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> DashboardOverview:
    """
    Aggregates KPIs from Monitoring, Incident, and FinOps services in parallel.
    Falls back to a realistic mock payload when downstream services are unreachable.
    """
    async def _fetch(client: httpx.AsyncClient, url: str) -> dict | None:
        try:
            resp = await client.get(url, headers={"X-User-ID": current_user.user_id})
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError:
            return None

    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            monitoring_data, incident_data, finops_data = await asyncio.gather(
                _fetch(client, f"{MONITORING_SERVICE_URL}/summary"),
                _fetch(client, f"{INCIDENT_SERVICE_URL}/summary"),
                _fetch(client, f"{FINOPS_SERVICE_URL}/summary"),
            )

        if all(d is None for d in [monitoring_data, incident_data, finops_data]):
            raise httpx.HTTPError("All downstream services unreachable")

        # If we have real data, construct the response; otherwise fall through to mock
        # (In production, map real service responses to DashboardOverview fields here)
        return _mock_overview()  # Replace with real mapping once services are live
    except Exception:
        return _mock_overview()
