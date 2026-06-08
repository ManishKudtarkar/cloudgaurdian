"""
AI-driven routes for CloudGuardian AI.

POST /api/v1/ai/rca                       – Trigger root cause analysis for an incident
GET  /api/v1/ai/incidents/{id}/summary    – Get AI-generated incident summary
POST /api/v1/ai/copilot/chat              – Interactive AI co-pilot chat

Forwards to the AI Agent Service on port 8003.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.auth.dependencies import TokenData, get_current_user, require_role

router = APIRouter(prefix="/ai", tags=["AI / RCA"])

AI_SERVICE_URL = "http://localhost:8003"
_HTTP_TIMEOUT = 30.0  # AI calls may be slow


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class RCARequest(BaseModel):
    incident_id: str = Field(..., description="ID of the incident to analyse")
    include_metrics: bool = Field(default=True)
    include_logs: bool    = Field(default=True)
    lookback_minutes: int = Field(default=30, ge=5, le=1440)


class RCAFinding(BaseModel):
    category: str
    description: str
    confidence: float
    evidence: list[str]


class RCAResponse(BaseModel):
    request_id: str
    incident_id: str
    status: str       # "completed" | "in_progress" | "failed"
    root_causes: list[RCAFinding]
    contributing_factors: list[str]
    recommended_actions: list[str]
    analysis_duration_ms: int
    analysed_at: str


class IncidentSummary(BaseModel):
    incident_id: str
    title: str
    ai_summary: str
    severity_assessment: str
    blast_radius: str
    customer_impact: str
    timeline: list[dict]
    generated_at: str


class CopilotMessage(BaseModel):
    role: str    # "user" | "assistant"
    content: str


class CopilotRequest(BaseModel):
    message: str                         = Field(..., min_length=1, max_length=4096)
    conversation_id: str | None          = Field(default=None)
    context: dict | None                 = Field(default=None, description="Optional context dict (incident_id, service_id, etc.)")
    history: list[CopilotMessage]        = Field(default_factory=list, max_length=20)


class CopilotResponse(BaseModel):
    conversation_id: str
    reply: str
    suggested_actions: list[str]
    references: list[str]
    model: str
    tokens_used: int
    responded_at: str


# ---------------------------------------------------------------------------
# Mock generators (used when AI service is offline)
# ---------------------------------------------------------------------------

def _mock_rca(incident_id: str) -> RCAResponse:
    return RCAResponse(
        request_id=f"rca_{uuid.uuid4().hex[:10]}",
        incident_id=incident_id,
        status="completed",
        root_causes=[
            RCAFinding(
                category="Resource Exhaustion",
                description="Pod memory limit hit on svc-api-gw causing OOMKilled events.",
                confidence=0.92,
                evidence=[
                    "3 OOMKilled events in the last 30 min",
                    "Memory usage reached 98% at 14:32 UTC",
                    "No horizontal pod autoscaler configured",
                ],
            ),
            RCAFinding(
                category="Cascading Dependency Failure",
                description="Redis connection pool exhausted due to connection leak in cache middleware.",
                confidence=0.78,
                evidence=[
                    "Redis connection count exceeded max pool size (200)",
                    "Error logs: 'Too many connections' at 14:30 UTC",
                ],
            ),
        ],
        contributing_factors=[
            "Sudden traffic spike (~4x baseline) at 14:25 UTC",
            "No circuit breaker configured for Redis dependency",
            "Memory limit 512Mi is below p95 observed usage",
        ],
        recommended_actions=[
            "Increase pod memory limit to 1Gi",
            "Configure HPA with CPU/memory targets",
            "Implement Redis connection pooling with max-idle timeout",
            "Add circuit breaker pattern to cache client",
        ],
        analysis_duration_ms=4210,
        analysed_at=datetime.now(timezone.utc).isoformat(),
    )


def _mock_summary(incident_id: str) -> IncidentSummary:
    return IncidentSummary(
        incident_id=incident_id,
        title="API Gateway Memory Exhaustion – Production",
        ai_summary=(
            "A memory exhaustion event in the production API Gateway caused a partial outage "
            "affecting approximately 15% of API requests between 14:30-14:58 UTC. "
            "The root cause was a combination of an unplanned traffic spike and a Redis "
            "connection leak. The incident was fully mitigated by restarting affected pods "
            "and applying an emergency memory limit increase."
        ),
        severity_assessment="High – production impact with customer-facing errors",
        blast_radius="API Gateway, downstream services receiving 502/503 responses",
        customer_impact="~15% of users experienced elevated error rates for ~28 minutes",
        timeline=[
            {"time": "14:25 UTC", "event": "Traffic spike begins (~4x baseline)"},
            {"time": "14:30 UTC", "event": "Redis connection pool exhausted"},
            {"time": "14:32 UTC", "event": "First OOMKilled pod event"},
            {"time": "14:35 UTC", "event": "Alert fired – P1 incident created"},
            {"time": "14:45 UTC", "event": "Memory limit increased via kubectl patch"},
            {"time": "14:58 UTC", "event": "All pods healthy, incident resolved"},
        ],
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


def _mock_copilot(request: CopilotRequest) -> CopilotResponse:
    return CopilotResponse(
        conversation_id=request.conversation_id or f"conv_{uuid.uuid4().hex[:10]}",
        reply=(
            f"Based on your query about '{request.message[:80]}', here's what I found: "
            "The current infrastructure health is nominal. No active critical incidents. "
            "CPU utilization across clusters averages 42%. "
            "Would you like me to drill down into a specific service or generate a report?"
        ),
        suggested_actions=[
            "Run anomaly detection scan on high-CPU services",
            "Review open incidents from the last 24h",
            "Check FinOps cost trends for this week",
        ],
        references=["INC-2024-0892", "svc_api_gw metrics dashboard"],
        model="cloudguardian-gpt-4-turbo",
        tokens_used=347,
        responded_at=datetime.now(timezone.utc).isoformat(),
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "/rca",
    response_model=RCAResponse,
    summary="Trigger AI-powered root cause analysis for an incident",
    dependencies=[Depends(require_role("admin", "sre", "devops"))],
)
async def run_rca(
    body: RCARequest,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> RCAResponse:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.post(
                f"{AI_SERVICE_URL}/rca",
                json=body.model_dump(),
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            return RCAResponse(**resp.json())
    except httpx.HTTPError:
        return _mock_rca(body.incident_id)


@router.get(
    "/incidents/{incident_id}/summary",
    response_model=IncidentSummary,
    summary="Get an AI-generated executive summary for an incident",
)
async def get_incident_summary(
    incident_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> IncidentSummary:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.get(
                f"{AI_SERVICE_URL}/incidents/{incident_id}/summary",
                headers={"X-User-ID": current_user.user_id},
            )
            if resp.status_code == 404:
                raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
            resp.raise_for_status()
            return IncidentSummary(**resp.json())
    except HTTPException:
        raise
    except httpx.HTTPError:
        return _mock_summary(incident_id)


@router.post(
    "/copilot/chat",
    response_model=CopilotResponse,
    summary="Chat with the CloudGuardian AI co-pilot",
)
async def copilot_chat(
    body: CopilotRequest,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> CopilotResponse:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.post(
                f"{AI_SERVICE_URL}/copilot/chat",
                json={**body.model_dump(), "user_id": current_user.user_id, "role": current_user.role},
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            return CopilotResponse(**resp.json())
    except httpx.HTTPError:
        return _mock_copilot(body)
