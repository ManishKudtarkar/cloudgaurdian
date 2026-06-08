"""
Incident Analyser
Combines dependency graph traversal, event correlation, and temporal analysis
to determine root cause and generate actionable recommendations.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

_KNOWN_PATTERNS = [
    {"signals": ["connection pool", "too many connections", "pool exhausted"],
     "root_cause": "Database connection pool saturation caused by traffic spike or connection leak",
     "recommendation": "Increase DATABASE_POOL_SIZE, check for connection leaks, add read replica",
     "confidence": 0.92},
    {"signals": ["oom", "out of memory", "memory limit exceeded", "killed"],
     "root_cause": "Container OOM kill due to memory limit breach",
     "recommendation": "Increase Kubernetes memory limit in deployment manifest",
     "confidence": 0.96},
    {"signals": ["timeout", "deadline exceeded", "upstream timeout"],
     "root_cause": "Upstream service timeout causing cascade latency",
     "recommendation": "Implement circuit breaker, tune timeout values, check upstream service health",
     "confidence": 0.87},
    {"signals": ["deployment", "version", "rollout", "new release"],
     "root_cause": "Regression introduced in recent deployment",
     "recommendation": "Roll back to previous stable version and inspect changeset",
     "confidence": 0.85},
    {"signals": ["disk full", "no space", "inode"],
     "root_cause": "Disk space exhaustion on host or PVC",
     "recommendation": "Expand persistent volume or clean up old data and log files",
     "confidence": 0.98},
    {"signals": ["rate limit", "429", "throttled"],
     "root_cause": "External API rate limit exceeded",
     "recommendation": "Implement request queuing with exponential backoff",
     "confidence": 0.93},
    {"signals": ["auth fail", "unauthorized", "403", "invalid token"],
     "root_cause": "Authentication or authorisation failure",
     "recommendation": "Rotate credentials, verify RBAC policies, check token expiry",
     "confidence": 0.91},
]


class IncidentAnalyser:
    def __init__(self, graph_builder, correlator):
        self.graph = graph_builder
        self.correlator = correlator

    async def analyse(self, incident: dict[str, Any]) -> dict[str, Any]:
        incident_id = incident.get("incident_id", "UNKNOWN")
        service = incident.get("service", "unknown")
        logs = incident.get("logs", [])
        metrics = incident.get("metrics", {})
        deployments = incident.get("deployments", [])

        # Build combined evidence text
        evidence_text = self._build_evidence_text(logs, metrics, deployments)

        # Pattern matching
        match = self._pattern_match(evidence_text)

        # Dependency analysis
        dependency_path = self.graph.find_failure_path(service)
        root_candidates = self.graph.find_root_service(service)

        # Event correlation
        correlated = self.correlator.correlate({"service": service, "timestamp": incident.get("timestamp")})
        n_correlated = len(correlated)

        # Build evidence list
        evidence = [
            f"Service: {service}",
            f"Correlated events: {n_correlated}",
            f"Blast radius: {', '.join(dependency_path[:4])}",
        ]
        if root_candidates:
            evidence.append(f"Root service candidates: {', '.join(root_candidates[:3])}")
        if deployments:
            latest = deployments[0]
            evidence.append(f"Last deployment: {latest.get('version')} at {latest.get('deployed_at')}")

        if match:
            return {
                "incident_id": incident_id,
                "root_cause": match["root_cause"],
                "confidence": match["confidence"],
                "recommendation": match["recommendation"],
                "evidence": evidence + match.get("signals", [])[:2],
                "dependency_path": dependency_path,
                "correlated_events": n_correlated,
                "analysed_at": datetime.now(timezone.utc).isoformat(),
            }

        # Generic fallback with dependency context
        root_cause = (
            f"Root cause undetermined for {service}. "
            f"Likely originates in: {', '.join(root_candidates[:2]) if root_candidates else 'unknown upstream service'}."
        )
        return {
            "incident_id": incident_id,
            "root_cause": root_cause,
            "confidence": 0.40,
            "recommendation": "Review error logs, check upstream service health, and compare metrics before/after last deployment",
            "evidence": evidence,
            "dependency_path": dependency_path,
            "correlated_events": n_correlated,
            "analysed_at": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def _build_evidence_text(logs: list, metrics: dict, deployments: list) -> str:
        parts = []
        for log in logs[:10]:
            parts.append((log.get("message") or "").lower())
        if metrics:
            parts.append(f"cpu={metrics.get('cpu_usage')} mem={metrics.get('memory_usage')} latency={metrics.get('latency_ms')}")
        for dep in deployments[:3]:
            parts.append(f"deployment {dep.get('version')}")
        return " ".join(parts)

    @staticmethod
    def _pattern_match(text: str) -> dict | None:
        text_lower = text.lower()
        for pattern in _KNOWN_PATTERNS:
            if any(sig in text_lower for sig in pattern["signals"]):
                return pattern
        return None
