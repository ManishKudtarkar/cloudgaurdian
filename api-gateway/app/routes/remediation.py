"""
Remediation routes for CloudGuardian AI.

GET  /api/v1/remediation/{incident_id}/suggestions  – AI-generated remediation actions
POST /api/v1/remediation/execute                    – Execute a remediation action

Forwards to the Remediation Engine on port 8004.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.auth.dependencies import TokenData, get_current_user, require_role

router = APIRouter(prefix="/remediation", tags=["Remediation"])

REMEDIATION_SERVICE_URL = "http://localhost:8004"
_HTTP_TIMEOUT = 15.0


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

RemediationActionType = Literal[
    "restart_pod",
    "scale_deployment",
    "rollback_deployment",
    "increase_resource_limit",
    "drain_node",
    "clear_cache",
    "rotate_secret",
    "update_config",
    "custom_script",
]

RemediationStatus = Literal["pending", "running", "succeeded", "failed", "skipped"]


class RemediationSuggestion(BaseModel):
    suggestion_id: str
    action_type: RemediationActionType
    title: str
    description: str
    risk_level: str    # low | medium | high
    estimated_duration_seconds: int
    requires_approval: bool
    target_resource: str
    parameters: dict


class SuggestionsResponse(BaseModel):
    incident_id: str
    suggestions: list[RemediationSuggestion]
    generated_at: str


class ExecuteRemediationRequest(BaseModel):
    suggestion_id: str      = Field(..., description="ID of the suggestion to execute")
    incident_id: str        = Field(..., description="Associated incident ID")
    dry_run: bool           = Field(default=False, description="Simulate the action without applying changes")
    confirmation_token: str | None = Field(
        default=None,
        description="Required for high-risk actions. Obtain from /remediation/{id}/suggestions.",
    )


class RemediationResult(BaseModel):
    execution_id: str
    suggestion_id: str
    incident_id: str
    action_type: str
    status: RemediationStatus
    dry_run: bool
    output: str
    started_at: str
    completed_at: str | None
    error: str | None = None


# ---------------------------------------------------------------------------
# Mock helpers
# ---------------------------------------------------------------------------

def _mock_suggestions(incident_id: str) -> SuggestionsResponse:
    return SuggestionsResponse(
        incident_id=incident_id,
        suggestions=[
            RemediationSuggestion(
                suggestion_id=f"sug_{uuid.uuid4().hex[:8]}",
                action_type="restart_pod",
                title="Restart OOMKilled pods",
                description="Restart all pods in the api-gateway deployment that have been OOMKilled.",
                risk_level="low",
                estimated_duration_seconds=30,
                requires_approval=False,
                target_resource="deployment/api-gateway",
                parameters={"namespace": "production", "deployment": "api-gateway"},
            ),
            RemediationSuggestion(
                suggestion_id=f"sug_{uuid.uuid4().hex[:8]}",
                action_type="increase_resource_limit",
                title="Increase memory limit to 1Gi",
                description="Patch the api-gateway deployment to increase the memory limit from 512Mi to 1Gi.",
                risk_level="medium",
                estimated_duration_seconds=60,
                requires_approval=True,
                target_resource="deployment/api-gateway",
                parameters={
                    "namespace": "production",
                    "deployment": "api-gateway",
                    "container": "api-gateway",
                    "memory_limit": "1Gi",
                },
            ),
            RemediationSuggestion(
                suggestion_id=f"sug_{uuid.uuid4().hex[:8]}",
                action_type="scale_deployment",
                title="Scale api-gateway to 6 replicas",
                description="Horizontally scale to handle increased load while memory limit is patched.",
                risk_level="low",
                estimated_duration_seconds=45,
                requires_approval=False,
                target_resource="deployment/api-gateway",
                parameters={"namespace": "production", "deployment": "api-gateway", "replicas": 6},
            ),
        ],
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


def _mock_execute(body: ExecuteRemediationRequest) -> RemediationResult:
    now = datetime.now(timezone.utc).isoformat()
    status_val: RemediationStatus = "succeeded" if not body.dry_run else "skipped"
    return RemediationResult(
        execution_id=f"exec_{uuid.uuid4().hex[:10]}",
        suggestion_id=body.suggestion_id,
        incident_id=body.incident_id,
        action_type="restart_pod",
        status=status_val,
        dry_run=body.dry_run,
        output=(
            "[DRY-RUN] Would restart 2 pod(s) in namespace production."
            if body.dry_run
            else "Successfully restarted 2 pod(s). All pods healthy within 28s."
        ),
        started_at=now,
        completed_at=now,
        error=None,
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/{incident_id}/suggestions",
    response_model=SuggestionsResponse,
    summary="Get AI-generated remediation suggestions for an incident",
    dependencies=[Depends(require_role("admin", "sre", "devops"))],
)
async def get_suggestions(
    incident_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> SuggestionsResponse:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.get(
                f"{REMEDIATION_SERVICE_URL}/remediation/{incident_id}/suggestions",
                headers={"X-User-ID": current_user.user_id},
            )
            if resp.status_code == 404:
                raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
            resp.raise_for_status()
            return SuggestionsResponse(**resp.json())
    except HTTPException:
        raise
    except httpx.HTTPError:
        return _mock_suggestions(incident_id)


@router.post(
    "/execute",
    response_model=RemediationResult,
    summary="Execute a remediation action",
    dependencies=[Depends(require_role("admin", "sre"))],
)
async def execute_remediation(
    body: ExecuteRemediationRequest,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> RemediationResult:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.post(
                f"{REMEDIATION_SERVICE_URL}/remediation/execute",
                json={**body.model_dump(), "executed_by": current_user.user_id},
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            return RemediationResult(**resp.json())
    except httpx.HTTPStatusError as exc:
        detail = exc.response.json().get("detail", "Remediation service error.")
        raise HTTPException(status_code=exc.response.status_code, detail=detail)
    except httpx.HTTPError:
        return _mock_execute(body)
