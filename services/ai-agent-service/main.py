"""
CloudGuardian AI - AI Agent Service
Hosts multi-agent AI system: Monitoring, Investigation, RCA, Remediation,
FinOps, and Security agents powered by LangGraph + LLM.
Also exposes the Incident Copilot chat interface.
"""

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from agents.monitoring_agent.agent import MonitoringAgent
from agents.investigation_agent.agent import InvestigationAgent
from agents.rca_agent.agent import RCAAgent
from agents.remediation_agent.agent import RemediationAgent
from agents.finops_agent.agent import FinOpsAgent
from workflows.incident_workflow import IncidentWorkflow
from memory.agent_memory import AgentMemory

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialise agents and shared memory
memory = AgentMemory()
monitoring_agent = MonitoringAgent(memory=memory)
investigation_agent = InvestigationAgent(memory=memory)
rca_agent = RCAAgent(memory=memory)
remediation_agent = RemediationAgent(memory=memory)
finops_agent = FinOpsAgent(memory=memory)
workflow = IncidentWorkflow(
    monitoring=monitoring_agent,
    investigation=investigation_agent,
    rca=rca_agent,
    remediation=remediation_agent,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("AI Agent Service started — agents online")
    yield
    logger.info("AI Agent Service shutting down")


app = FastAPI(title="CloudGuardian AI Agent Service", version="1.0.0", lifespan=lifespan)


# ---------- Schemas ----------

class RCARequest(BaseModel):
    incident_id: str
    service: Optional[str] = None
    context: Optional[dict] = Field(default_factory=dict)


class RCAResponse(BaseModel):
    incident_id: str
    root_cause: str
    confidence: float
    recommendation: str
    evidence: list[str]


class CopilotRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    context: Optional[dict] = Field(default_factory=dict)


class CopilotResponse(BaseModel):
    answer: str
    session_id: str
    sources: list[str]


class IncidentSummaryResponse(BaseModel):
    incident_id: str
    summary: str
    timeline: list[str]
    affected_services: list[str]


class WorkflowRequest(BaseModel):
    incident_id: str
    incident_type: str
    severity: str
    service: str
    metrics: Optional[dict] = Field(default_factory=dict)


# ---------- Endpoints ----------

@app.post("/ai/rca", response_model=RCAResponse, tags=["RCA"])
async def generate_rca(req: RCARequest):
    try:
        result = await rca_agent.analyse(
            incident_id=req.incident_id,
            service=req.service or "unknown",
            context=req.context or {},
        )
        return RCAResponse(**result)
    except Exception as exc:
        logger.error("RCA failed for %s: %s", req.incident_id, exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/ai/incidents/{incident_id}/summary", response_model=IncidentSummaryResponse, tags=["RCA"])
async def incident_summary(incident_id: str):
    result = await investigation_agent.summarise(incident_id)
    return IncidentSummaryResponse(**result)


@app.post("/ai/copilot/chat", response_model=CopilotResponse, tags=["Copilot"])
async def copilot_chat(req: CopilotRequest):
    import uuid
    session_id = req.session_id or str(uuid.uuid4())
    answer, sources = await monitoring_agent.answer_question(req.message, session_id)
    return CopilotResponse(answer=answer, session_id=session_id, sources=sources)


@app.post("/ai/workflow/run", tags=["Workflow"])
async def run_workflow(req: WorkflowRequest):
    result = await workflow.run(req.model_dump())
    return result


@app.get("/ai/finops/insights", tags=["FinOps"])
async def finops_insights():
    return await finops_agent.get_insights()


@app.get("/ai/memory/incidents", tags=["Memory"])
async def get_memory():
    return {"incidents": memory.get_recent(20)}


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "healthy", "service": "ai-agent-service", "agents": ["monitoring", "investigation", "rca", "remediation", "finops"]}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8004, reload=True)
