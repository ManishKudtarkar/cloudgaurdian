"""
CloudGuardian AI - RCA Service
Dedicated microservice for Root Cause Analysis.
Manages dependency graphs, event correlation, and incident analysis pipelines.
"""

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from dependency_graph.graph_builder import DependencyGraphBuilder
from event_correlation.correlator import EventCorrelator
from incident_analysis.analyser import IncidentAnalyser

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

graph_builder = DependencyGraphBuilder()
correlator = EventCorrelator()
analyser = IncidentAnalyser(graph_builder, correlator)


@asynccontextmanager
async def lifespan(app: FastAPI):
    graph_builder.initialise_default_topology()
    logger.info("RCA Service started")
    yield


app = FastAPI(title="CloudGuardian RCA Service", version="1.0.0", lifespan=lifespan)


class RCARequest(BaseModel):
    incident_id: str
    service: str
    logs: Optional[list[dict]] = Field(default_factory=list)
    metrics: Optional[dict] = Field(default_factory=dict)
    deployments: Optional[list[dict]] = Field(default_factory=list)
    timerange_minutes: int = 30


class RCAResponse(BaseModel):
    incident_id: str
    root_cause: str
    confidence: float
    recommendation: str
    evidence: list[str]
    dependency_path: list[str]
    correlated_events: int


@app.post("/rca/analyse", response_model=RCAResponse, tags=["RCA"])
async def analyse_incident(req: RCARequest):
    try:
        result = await analyser.analyse(req.model_dump())
        return RCAResponse(**result)
    except Exception as exc:
        logger.error("RCA analysis failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/rca/dependency-graph", tags=["Graph"])
async def get_dependency_graph():
    return graph_builder.get_graph_json()


@app.post("/rca/dependency-graph/update", tags=["Graph"])
async def update_dependency_graph(topology: dict):
    graph_builder.update_topology(topology)
    return {"message": "Dependency graph updated"}


@app.get("/rca/correlations", tags=["Correlation"])
async def get_correlations(service: Optional[str] = None, window_minutes: int = 30):
    correlations = correlator.get_recent_correlations(service, window_minutes)
    return {"correlations": correlations}


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "healthy", "service": "rca-service"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8005, reload=True)
