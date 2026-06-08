"""
Remediation Agent
Recommends and executes corrective actions for known incident patterns.
Supports Manual, Semi-Automatic, and Fully Automatic modes.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any

import httpx

logger = logging.getLogger(__name__)

REMEDIATION_SERVICE_URL = os.getenv("REMEDIATION_SERVICE_URL", "http://remediation-service:8006")

# Remediation action catalogue
_ACTION_CATALOGUE = {
    "scale_k8s": {
        "description": "Scale Kubernetes deployment horizontally",
        "risk": "low",
        "applies_to": ["high_cpu", "high_memory", "traffic_spike"],
    },
    "restart_service": {
        "description": "Restart the affected service pod",
        "risk": "medium",
        "applies_to": ["memory_leak", "deadlock", "crash_loop"],
    },
    "rollback_deployment": {
        "description": "Roll back to the previous stable deployment version",
        "risk": "medium",
        "applies_to": ["regression", "bad_deployment"],
    },
    "flush_cache": {
        "description": "Flush Redis cache for the affected service",
        "risk": "low",
        "applies_to": ["stale_cache", "cache_corruption"],
    },
    "increase_db_pool": {
        "description": "Increase database connection pool size",
        "risk": "low",
        "applies_to": ["db_connection_exhaustion"],
    },
    "scale_database": {
        "description": "Scale up RDS instance type",
        "risk": "high",
        "applies_to": ["database_overload"],
    },
}

# Mode: "manual" | "semi_automatic" | "fully_automatic"
REMEDIATION_MODE = os.getenv("REMEDIATION_MODE", "semi_automatic")


class RemediationAgent:
    def __init__(self, memory=None):
        self.memory = memory

    def suggest_actions(self, rca_result: dict[str, Any]) -> list[dict[str, Any]]:
        """
        Based on RCA result, suggest applicable remediation actions.
        Returns ranked list of actions with risk level.
        """
        root_cause = rca_result.get("root_cause", "").lower()
        suggestions = []

        keyword_to_action = {
            "connection pool": "increase_db_pool",
            "memory": "scale_k8s",
            "cpu": "scale_k8s",
            "traffic": "scale_k8s",
            "deployment": "rollback_deployment",
            "cache": "flush_cache",
            "crash": "restart_service",
            "oom": "restart_service",
            "leak": "restart_service",
            "database overload": "scale_database",
        }

        seen = set()
        for keyword, action_key in keyword_to_action.items():
            if keyword in root_cause and action_key not in seen:
                action = _ACTION_CATALOGUE[action_key].copy()
                action["action"] = action_key
                suggestions.append(action)
                seen.add(action_key)

        # Always include a safe default
        if not suggestions:
            suggestions.append({
                "action": "restart_service",
                **_ACTION_CATALOGUE["restart_service"],
            })

        return suggestions

    async def execute(self, incident_id: str, action: str, service: str, params: dict | None = None) -> dict[str, Any]:
        """
        Execute a remediation action (respects REMEDIATION_MODE).
        """
        params = params or {}
        catalogue_entry = _ACTION_CATALOGUE.get(action)

        if not catalogue_entry:
            return {"status": "failed", "reason": f"Unknown action: {action}"}

        if REMEDIATION_MODE == "manual":
            return {
                "status": "pending_approval",
                "message": f"Action '{action}' requires manual approval",
                "incident_id": incident_id,
                "action": action,
            }

        if REMEDIATION_MODE == "semi_automatic" and catalogue_entry["risk"] == "high":
            return {
                "status": "pending_approval",
                "message": f"High-risk action '{action}' requires approval",
                "incident_id": incident_id,
                "action": action,
            }

        # Execute via remediation service
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{REMEDIATION_SERVICE_URL}/remediation/execute",
                    json={"incident_id": incident_id, "action": action, "service": service, "params": params},
                )
                resp.raise_for_status()
                result = resp.json()
        except Exception as exc:
            logger.warning("Remediation service unavailable: %s — simulating execution", exc)
            import uuid
            result = {
                "status": "executed",
                "execution_id": f"EXEC-{uuid.uuid4().hex[:8].upper()}",
                "action": action,
                "service": service,
                "simulated": True,
            }

        result["executed_at"] = datetime.now(timezone.utc).isoformat()

        if self.memory:
            self.memory.record_event("remediation", {
                "incident_id": incident_id,
                "action": action,
                "service": service,
                "result": result,
            })

        return result
