"""
CloudGuardian AI - Remediation Service
Executes corrective actions: scale K8s, restart services, rollback deployments,
flush cache, and manages approval workflows.
"""

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from actions.scale_k8s.scaler import KubernetesScaler
from actions.restart_service.restarter import ServiceRestarter
from actions.rollback.rollback_manager import RollbackManager
from actions.cache_flush.cache_flusher import CacheFlusher
from approvals.approval_manager import ApprovalManager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

scaler = KubernetesScaler()
restarter = ServiceRestarter()
rollback_manager = RollbackManager()
cache_flusher = CacheFlusher()
approval_manager = ApprovalManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Remediation Service started")
    yield


app = FastAPI(title="CloudGuardian Remediation Service", version="1.0.0", lifespan=lifespan)


class ExecuteRequest(BaseModel):
    incident_id: str
    action: str
    service: str
    params: Optional[dict] = Field(default_factory=dict)
    requested_by: Optional[str] = "system"


class ApprovalRequest(BaseModel):
    execution_id: str
    approved: bool
    approved_by: str
    reason: Optional[str] = None


class SuggestionResponse(BaseModel):
    action: str
    description: str
    risk: str


@app.get("/remediation/{incident_id}/suggestions", response_model=list[SuggestionResponse], tags=["Remediation"])
async def get_suggestions(incident_id: str):
    """Return suggested remediation actions for an incident."""
    # In production: query RCA service for context
    suggestions = [
        SuggestionResponse(action="scale_k8s", description="Scale Kubernetes deployment", risk="low"),
        SuggestionResponse(action="restart_service", description="Restart affected service pods", risk="medium"),
        SuggestionResponse(action="flush_cache", description="Flush Redis cache", risk="low"),
        SuggestionResponse(action="rollback_deployment", description="Roll back to previous version", risk="medium"),
    ]
    return suggestions


@app.post("/remediation/execute", tags=["Remediation"])
async def execute_remediation(req: ExecuteRequest):
    """Execute a remediation action."""
    action_map = {
        "scale_k8s": lambda: scaler.scale(req.service, req.params),
        "restart_service": lambda: restarter.restart(req.service, req.params),
        "rollback_deployment": lambda: rollback_manager.rollback(req.service, req.params),
        "flush_cache": lambda: cache_flusher.flush(req.service, req.params),
    }

    handler = action_map.get(req.action)
    if not handler:
        raise HTTPException(status_code=400, detail=f"Unknown action: {req.action}")

    # Check if approval required
    pending = approval_manager.check_pending(req.incident_id, req.action)
    if pending:
        return {"status": "pending_approval", "execution_id": pending["execution_id"], "incident_id": req.incident_id}

    try:
        result = await handler()
        result["incident_id"] = req.incident_id
        result["requested_by"] = req.requested_by
        # Log to audit trail
        approval_manager.log_execution(result)
        return result
    except Exception as exc:
        logger.error("Remediation failed for %s: %s", req.action, exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/remediation/approve", tags=["Approvals"])
async def approve_action(req: ApprovalRequest):
    result = approval_manager.process_approval(req.execution_id, req.approved, req.approved_by, req.reason)
    return result


@app.get("/remediation/audit", tags=["Audit"])
async def get_audit_log(limit: int = 50):
    return {"executions": approval_manager.get_audit_log(limit)}


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "healthy", "service": "remediation-service"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8006, reload=True)
