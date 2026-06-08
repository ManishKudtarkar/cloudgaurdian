"""
Incident Workflow
Orchestrates the full incident response pipeline:
  Detect → Investigate → RCA → Remediate → Verify
Uses a simple async state-machine (LangGraph-compatible pattern).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


class WorkflowState:
    DETECTED = "detected"
    INVESTIGATING = "investigating"
    ANALYSING = "analysing"
    REMEDIATING = "remediating"
    VERIFYING = "verifying"
    RESOLVED = "resolved"
    FAILED = "failed"


class IncidentWorkflow:
    """
    Runs the full multi-agent incident response workflow.
    Each step feeds its output as context into the next step.
    """

    def __init__(self, monitoring, investigation, rca, remediation):
        self.monitoring = monitoring
        self.investigation = investigation
        self.rca = rca
        self.remediation = remediation

    async def run(self, incident: dict[str, Any]) -> dict[str, Any]:
        """
        Execute the full workflow for an incident.
        Returns a comprehensive workflow result with all agent outputs.
        """
        incident_id = incident.get("incident_id", "UNKNOWN")
        service = incident.get("service", "unknown")
        started_at = datetime.now(timezone.utc).isoformat()

        workflow_result = {
            "incident_id": incident_id,
            "service": service,
            "started_at": started_at,
            "state": WorkflowState.DETECTED,
            "steps": [],
        }

        try:
            # Step 1: Investigate
            workflow_result["state"] = WorkflowState.INVESTIGATING
            logger.info("[%s] Step 1: Investigation", incident_id)
            evidence = await self.investigation.investigate(incident_id, service, incident)
            workflow_result["steps"].append({"step": "investigation", "status": "completed", "evidence_items": len(evidence.get("timeline", []))})

            # Step 2: RCA
            workflow_result["state"] = WorkflowState.ANALYSING
            logger.info("[%s] Step 2: Root Cause Analysis", incident_id)
            rca_result = await self.rca.analyse(incident_id, service, evidence)
            workflow_result["steps"].append({"step": "rca", "status": "completed", "root_cause": rca_result.get("root_cause"), "confidence": rca_result.get("confidence")})
            workflow_result["rca"] = rca_result

            # Step 3: Remediation suggestions
            workflow_result["state"] = WorkflowState.REMEDIATING
            logger.info("[%s] Step 3: Remediation", incident_id)
            suggestions = self.remediation.suggest_actions(rca_result)
            workflow_result["suggestions"] = suggestions

            # Auto-execute if configured and confidence is high
            auto_execute = incident.get("auto_execute", False)
            if auto_execute and rca_result.get("confidence", 0) > 0.80 and suggestions:
                best_action = suggestions[0]
                exec_result = await self.remediation.execute(
                    incident_id, best_action["action"], service
                )
                workflow_result["remediation_executed"] = exec_result
                workflow_result["steps"].append({"step": "remediation", "status": "executed", "action": best_action["action"]})
            else:
                workflow_result["steps"].append({"step": "remediation", "status": "suggestions_ready", "count": len(suggestions)})

            workflow_result["state"] = WorkflowState.RESOLVED

        except Exception as exc:
            logger.error("[%s] Workflow failed: %s", incident_id, exc)
            workflow_result["state"] = WorkflowState.FAILED
            workflow_result["error"] = str(exc)

        workflow_result["completed_at"] = datetime.now(timezone.utc).isoformat()
        return workflow_result
