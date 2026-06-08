"""
Investigation Agent
Collects evidence for a detected incident: gathers related logs,
metrics, deployment history, and builds a timeline for RCA.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any

import httpx

logger = logging.getLogger(__name__)

LOG_ANALYTICS_URL = os.getenv("LOG_ANALYTICS_URL", "http://log-analytics-service:8002")
TELEMETRY_URL = os.getenv("TELEMETRY_URL", "http://telemetry-service:8001")


class InvestigationAgent:
    def __init__(self, memory=None):
        self.memory = memory

    async def investigate(self, incident_id: str, service: str, context: dict[str, Any]) -> dict[str, Any]:
        """
        Gather all available evidence for an incident.
        Returns an evidence bundle used by the RCA agent.
        """
        evidence: dict[str, Any] = {
            "incident_id": incident_id,
            "service": service,
            "investigated_at": datetime.now(timezone.utc).isoformat(),
        }

        # Fetch recent error logs for the service
        evidence["error_logs"] = await self._fetch_error_logs(service)

        # Fetch recent metrics
        evidence["recent_metrics"] = await self._fetch_metrics(service)

        # Fetch deployment history (stubbed — integrate with CI/CD)
        evidence["recent_deployments"] = self._get_deployment_history(service)

        # Fetch dependency services
        evidence["dependencies"] = self._get_dependencies(service)

        # Compute timeline
        evidence["timeline"] = self._build_timeline(evidence)

        if self.memory:
            self.memory.record_event("investigation", {"incident_id": incident_id, "evidence_summary": evidence["timeline"]})

        return evidence

    async def summarise(self, incident_id: str) -> dict[str, Any]:
        """Generate a human-readable summary of an incident."""
        if self.memory:
            events = [e for e in self.memory.get_recent(50) if e.get("incident_id") == incident_id]
        else:
            events = []

        timeline = [e.get("description", str(e)) for e in events if e.get("description")]
        affected_services = list({e.get("service") for e in events if e.get("service")})

        summary = (
            f"Incident {incident_id}: "
            + (f"Affected services: {', '.join(affected_services)}. " if affected_services else "No services identified. ")
            + (f"Timeline: {len(timeline)} events recorded." if timeline else "No timeline data available.")
        )

        return {
            "incident_id": incident_id,
            "summary": summary,
            "timeline": timeline[-10:],
            "affected_services": affected_services,
        }

    # ------------------------------------------------------------------

    async def _fetch_error_logs(self, service: str) -> list[dict]:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    f"{LOG_ANALYTICS_URL}/logs/search",
                    params={"service": service, "level": "ERROR", "limit": 20},
                )
                if resp.status_code == 200:
                    return resp.json().get("logs", [])
        except Exception as exc:
            logger.warning("Could not fetch error logs: %s", exc)
        return []

    async def _fetch_metrics(self, service: str) -> dict:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{TELEMETRY_URL}/api/v1/metrics/{service}")
                if resp.status_code == 200:
                    return resp.json()
        except Exception as exc:
            logger.warning("Could not fetch metrics: %s", exc)
        return {}

    @staticmethod
    def _get_deployment_history(service: str) -> list[dict]:
        # In production: query CI/CD system or deployment database
        return [
            {"version": "3.2.1", "deployed_at": "2026-06-08T10:00:00Z", "deployed_by": "ci-pipeline"},
            {"version": "3.2.0", "deployed_at": "2026-06-07T14:00:00Z", "deployed_by": "ci-pipeline"},
        ]

    @staticmethod
    def _get_dependencies(service: str) -> list[str]:
        dependency_map = {
            "payment-service": ["postgres", "redis", "auth-service"],
            "auth-service": ["postgres", "redis"],
            "api-gateway": ["auth-service", "payment-service", "notification-service"],
        }
        return dependency_map.get(service, ["postgres", "redis"])

    @staticmethod
    def _build_timeline(evidence: dict) -> list[str]:
        timeline = []
        deployments = evidence.get("recent_deployments", [])
        for dep in deployments:
            timeline.append(f"[{dep.get('deployed_at')}] Deployment {dep.get('version')} by {dep.get('deployed_by')}")

        error_logs = evidence.get("error_logs", [])
        for log in error_logs[:5]:
            timeline.append(f"[{log.get('timestamp', 'unknown')}] ERROR in {log.get('service', 'unknown')}: {log.get('message', '')[:80]}")

        return sorted(timeline)
