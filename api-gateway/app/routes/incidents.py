"""
Incident management routes for CloudGuardian AI.

POST  /api/v1/incidents                  – Create a new incident
GET   /api/v1/incidents                  – List incidents (filterable)
GET   /api/v1/incidents/{id}             – Get incident details
PATCH /api/v1/incidents/{id}/close       – Close an incident

Forwards to the Incident Service on port 8002.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.auth.dependencies import TokenData, get_current_user, require_role

router = APIRouter(prefix="/incidents", tags=["Incidents"])

INCIDENT_SERVICE_URL = "http://localhost:8002"
_HTTP_TIMEOUT = 5.0

# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

IncidentSeverity = Literal["critical", "high", "medium", "low", "info"]
IncidentStatus   = Literal["open", "investigating", "mitigating", "resolved", "closed"]


class IncidentCreate(BaseModel):
    title: str                          = Field(..., min_length=5, max_length=200)
    description: str                    = Field(..., min_length=10)
    severity: IncidentSeverity          = Field(default="medium")
    service_id: str                     = Field(..., description="Affected service ID")
    region: str | None                  = Field(default=None, max_length=50)
    tags: list[str]                     = Field(default_factory=list)
    alert_source: str | None            = Field(default=None, description="Originating alert/monitoring tool")


class IncidentCloseRequest(BaseModel):
    resolution_notes: str = Field(..., min_length=10, description="Description of how the incident was resolved")
    root_cause: str | None = Field(default=None)


class IncidentOut(BaseModel):
    id: str
    title: str
    description: str
    severity: str
    status: str
    service_id: str
    region: str | None
    tags: list[str]
    alert_source: str | None
    created_by: str
    created_at: str
    updated_at: str
    closed_at: str | None = None
    resolution_notes: str | None = None
    root_cause: str | None = None


class IncidentListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    incidents: list[IncidentOut]


# ---------------------------------------------------------------------------
# In-memory store (replace with DB calls in production)
# ---------------------------------------------------------------------------

_incidents_db: dict[str, dict] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "",
    response_model=IncidentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new incident",
    dependencies=[Depends(require_role("admin", "sre", "devops"))],
)
async def create_incident(
    body: IncidentCreate,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> IncidentOut:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.post(
                f"{INCIDENT_SERVICE_URL}/incidents",
                json={**body.model_dump(), "created_by": current_user.user_id},
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            return IncidentOut(**resp.json())
    except httpx.HTTPError:
        # Local fallback
        incident_id = f"inc_{uuid.uuid4().hex[:10]}"
        now = _now_iso()
        record = {
            "id": incident_id,
            **body.model_dump(),
            "status": "open",
            "created_by": current_user.user_id,
            "created_at": now,
            "updated_at": now,
            "closed_at": None,
            "resolution_notes": None,
            "root_cause": None,
        }
        _incidents_db[incident_id] = record
        return IncidentOut(**record)


@router.get(
    "",
    response_model=IncidentListResponse,
    summary="List incidents with optional filters",
)
async def list_incidents(
    current_user: Annotated[TokenData, Depends(get_current_user)],
    severity: str | None     = Query(default=None),
    inc_status: str | None   = Query(default=None, alias="status"),
    service_id: str | None   = Query(default=None),
    page: int                = Query(default=1, ge=1),
    page_size: int           = Query(default=20, ge=1, le=100),
) -> IncidentListResponse:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.get(
                f"{INCIDENT_SERVICE_URL}/incidents",
                params={
                    "severity": severity,
                    "status": inc_status,
                    "service_id": service_id,
                    "page": page,
                    "page_size": page_size,
                },
                headers={"X-User-ID": current_user.user_id},
            )
            resp.raise_for_status()
            return IncidentListResponse(**resp.json())
    except httpx.HTTPError:
        items = list(_incidents_db.values())
        if severity:
            items = [i for i in items if i["severity"] == severity]
        if inc_status:
            items = [i for i in items if i["status"] == inc_status]
        if service_id:
            items = [i for i in items if i["service_id"] == service_id]

        total = len(items)
        start = (page - 1) * page_size
        paginated = items[start : start + page_size]

        return IncidentListResponse(
            total=total,
            page=page,
            page_size=page_size,
            incidents=[IncidentOut(**i) for i in paginated],
        )


@router.get(
    "/{incident_id}",
    response_model=IncidentOut,
    summary="Get a specific incident by ID",
)
async def get_incident(
    incident_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> IncidentOut:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.get(
                f"{INCIDENT_SERVICE_URL}/incidents/{incident_id}",
                headers={"X-User-ID": current_user.user_id},
            )
            if resp.status_code == 404:
                raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
            resp.raise_for_status()
            return IncidentOut(**resp.json())
    except HTTPException:
        raise
    except httpx.HTTPError:
        incident = _incidents_db.get(incident_id)
        if not incident:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
        return IncidentOut(**incident)


@router.patch(
    "/{incident_id}/close",
    response_model=IncidentOut,
    summary="Close an incident and record resolution notes",
    dependencies=[Depends(require_role("admin", "sre", "devops"))],
)
async def close_incident(
    incident_id: str,
    body: IncidentCloseRequest,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> IncidentOut:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.patch(
                f"{INCIDENT_SERVICE_URL}/incidents/{incident_id}/close",
                json=body.model_dump(),
                headers={"X-User-ID": current_user.user_id},
            )
            if resp.status_code == 404:
                raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
            resp.raise_for_status()
            return IncidentOut(**resp.json())
    except HTTPException:
        raise
    except httpx.HTTPError:
        incident = _incidents_db.get(incident_id)
        if not incident:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
        if incident["status"] == "closed":
            raise HTTPException(status_code=409, detail="Incident is already closed.")

        now = _now_iso()
        incident.update({
            "status": "closed",
            "closed_at": now,
            "updated_at": now,
            "resolution_notes": body.resolution_notes,
            "root_cause": body.root_cause,
        })
        return IncidentOut(**incident)
