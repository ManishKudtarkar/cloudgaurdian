"""
Monitoring routes – service health and metrics.

GET /api/v1/monitoring/services                        – List all monitored services with health status
GET /api/v1/monitoring/services/{service_id}/metrics   – Return metrics for a specific service

Forwards requests to the Monitoring Service on port 8001.
Falls back to realistic mock data when the downstream service is unreachable.
"""

from __future__ import annotations

import random
from datetime import datetime, timezone
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.auth.dependencies import TokenData, get_current_user

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])

MONITORING_SERVICE_URL = "http://localhost:8001"
_HTTP_TIMEOUT = 5.0


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class ServiceHealth(BaseModel):
    service_id: str
    name: str
    status: str            # "healthy" | "degraded" | "down"
    uptime_percent: float
    last_checked: str
    region: str
    environment: str


class ServiceMetric(BaseModel):
    name: str
    value: float
    unit: str
    timestamp: str


class ServiceMetricsResponse(BaseModel):
    service_id: str
    service_name: str
    period: str
    metrics: list[ServiceMetric]


class ServicesListResponse(BaseModel):
    total: int
    services: list[ServiceHealth]


# ---------------------------------------------------------------------------
# Mock data helpers
# ---------------------------------------------------------------------------

_MOCK_SERVICES = [
    {"service_id": "svc_api_gw",    "name": "API Gateway",        "region": "us-east-1", "environment": "production"},
    {"service_id": "svc_ai_agent",  "name": "AI Agent Service",   "region": "us-east-1", "environment": "production"},
    {"service_id": "svc_monitor",   "name": "Monitoring Service", "region": "us-east-1", "environment": "production"},
    {"service_id": "svc_incident",  "name": "Incident Service",   "region": "us-west-2", "environment": "production"},
    {"service_id": "svc_remediate", "name": "Remediation Engine", "region": "us-west-2", "environment": "production"},
    {"service_id": "svc_finops",    "name": "FinOps Service",     "region": "eu-west-1", "environment": "production"},
    {"service_id": "svc_notif",     "name": "Notification Hub",   "region": "us-east-1", "environment": "production"},
]


def _mock_service_list() -> list[ServiceHealth]:
    now = datetime.now(timezone.utc).isoformat()
    return [
        ServiceHealth(
            **svc,
            status=random.choice(["healthy", "healthy", "healthy", "degraded"]),
            uptime_percent=round(random.uniform(99.0, 99.99), 2),
            last_checked=now,
        )
        for svc in _MOCK_SERVICES
    ]


def _mock_metrics(service_id: str, period: str) -> ServiceMetricsResponse:
    now = datetime.now(timezone.utc).isoformat()
    svc = next((s for s in _MOCK_SERVICES if s["service_id"] == service_id), None)
    if not svc:
        return None  # type: ignore[return-value]

    metrics = [
        ServiceMetric(name="cpu_utilization",    value=round(random.uniform(5, 75), 1),   unit="%",  timestamp=now),
        ServiceMetric(name="memory_utilization",  value=round(random.uniform(20, 80), 1),  unit="%",  timestamp=now),
        ServiceMetric(name="request_rate",        value=round(random.uniform(50, 2000), 0), unit="req/s", timestamp=now),
        ServiceMetric(name="p99_latency",         value=round(random.uniform(5, 250), 1),  unit="ms", timestamp=now),
        ServiceMetric(name="error_rate",          value=round(random.uniform(0, 2.5), 2),  unit="%",  timestamp=now),
        ServiceMetric(name="active_connections",  value=round(random.uniform(10, 500), 0), unit="count", timestamp=now),
    ]
    return ServiceMetricsResponse(
        service_id=service_id,
        service_name=svc["name"],
        period=period,
        metrics=metrics,
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/services",
    response_model=ServicesListResponse,
    summary="List all monitored cloud services with health status",
)
async def list_services(
    current_user: Annotated[TokenData, Depends(get_current_user)],
    environment: str | None = Query(default=None, description="Filter by environment (production, staging)"),
    status_filter: str | None = Query(default=None, alias="status", description="Filter by health status"),
) -> ServicesListResponse:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.get(
                f"{MONITORING_SERVICE_URL}/services",
                params={"environment": environment, "status": status_filter},
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            data = resp.json()
            return ServicesListResponse(**data)
    except httpx.HTTPError:
        # Fall back to mock data when downstream is unavailable
        services = _mock_service_list()
        if environment:
            services = [s for s in services if s.environment == environment]
        if status_filter:
            services = [s for s in services if s.status == status_filter]
        return ServicesListResponse(total=len(services), services=services)


@router.get(
    "/services/{service_id}/metrics",
    response_model=ServiceMetricsResponse,
    summary="Get performance metrics for a specific service",
)
async def get_service_metrics(
    service_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    period: str = Query(default="1h", description="Metric period: 5m, 15m, 1h, 6h, 24h"),
) -> ServiceMetricsResponse:
    valid_periods = {"5m", "15m", "1h", "6h", "24h"}
    if period not in valid_periods:
        raise HTTPException(status_code=400, detail=f"Invalid period. Valid options: {sorted(valid_periods)}")

    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.get(
                f"{MONITORING_SERVICE_URL}/services/{service_id}/metrics",
                params={"period": period},
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            return ServiceMetricsResponse(**resp.json())
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail=f"Service '{service_id}' not found.")
        raise HTTPException(status_code=502, detail="Monitoring service error.")
    except httpx.HTTPError:
        result = _mock_metrics(service_id, period)
        if result is None:
            raise HTTPException(status_code=404, detail=f"Service '{service_id}' not found.")
        return result
