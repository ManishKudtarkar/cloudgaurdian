"""
Root Cause Analysis Agent
Correlates events, builds a dependency graph, and determines the probable
root cause of an incident using AI reasoning.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

try:
    from openai import AsyncOpenAI
    _OPENAI_AVAILABLE = True
except ImportError:
    _OPENAI_AVAILABLE = False

_RCA_SYSTEM_PROMPT = """
You are CloudGuardian's Root Cause Analysis Agent — an expert SRE.
Given incident evidence (logs, metrics, deployment history, dependency graph),
determine the most probable root cause and provide a confidence score (0-1).
Format your response as:
ROOT_CAUSE: <concise single sentence>
CONFIDENCE: <0.0-1.0>
RECOMMENDATION: <actionable fix>
EVIDENCE: <comma-separated key evidence points>
"""

# Known root cause patterns (rule-based fallback)
_PATTERNS = [
    {
        "keywords": ["connection pool", "pool exhausted", "too many connections"],
        "root_cause": "Database connection pool saturation",
        "recommendation": "Increase pool size via DATABASE_POOL_SIZE env var or add read replicas",
        "confidence": 0.91,
    },
    {
        "keywords": ["oom", "out of memory", "memory limit", "killed"],
        "root_cause": "Container memory limit exceeded causing OOM kill",
        "recommendation": "Increase memory limits in Kubernetes deployment manifest",
        "confidence": 0.95,
    },
    {
        "keywords": ["timeout", "deadline exceeded", "read timeout"],
        "root_cause": "Upstream service timeout causing cascade failure",
        "recommendation": "Implement circuit breaker pattern and increase timeout thresholds",
        "confidence": 0.85,
    },
    {
        "keywords": ["deployment", "version", "rollout"],
        "root_cause": "Regression introduced by recent deployment",
        "recommendation": "Roll back to previous stable version and review changelog",
        "confidence": 0.88,
    },
    {
        "keywords": ["disk", "no space", "disk full", "inode"],
        "root_cause": "Disk space exhaustion",
        "recommendation": "Expand PVC size or clean up old log files and temporary data",
        "confidence": 0.97,
    },
    {
        "keywords": ["certificate", "ssl", "tls", "expired"],
        "root_cause": "TLS/SSL certificate expired",
        "recommendation": "Renew certificate via AWS ACM or Let's Encrypt",
        "confidence": 0.99,
    },
]


class RCAAgent:
    def __init__(self, memory=None, investigation_agent=None):
        self.memory = memory
        self.investigation_agent = investigation_agent
        self._client = None
        if _OPENAI_AVAILABLE and os.getenv("OPENAI_API_KEY"):
            self._client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    async def analyse(self, incident_id: str, service: str, context: dict[str, Any]) -> dict[str, Any]:
        """
        Perform root cause analysis for an incident.
        """
        # Gather evidence text
        evidence_text = self._build_evidence_text(context)

        if self._client:
            result = await self._llm_rca(incident_id, service, evidence_text)
        else:
            result = self._pattern_rca(incident_id, service, evidence_text)

        result["incident_id"] = incident_id
        result["service"] = service
        result["analysed_at"] = datetime.now(timezone.utc).isoformat()

        if self.memory:
            self.memory.record_event("rca", result)

        return result

    async def _llm_rca(self, incident_id: str, service: str, evidence_text: str) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": _RCA_SYSTEM_PROMPT},
            {"role": "user", "content": f"Service: {service}\nIncident: {incident_id}\n\nEvidence:\n{evidence_text}"},
        ]
        try:
            resp = await self._client.chat.completions.create(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                messages=messages,
                max_tokens=400,
                temperature=0.1,
            )
            raw = resp.choices[0].message.content.strip()
            return self._parse_llm_response(raw)
        except Exception as exc:
            logger.warning("LLM RCA failed: %s", exc)
            return self._pattern_rca(incident_id, service, evidence_text)

    def _pattern_rca(self, incident_id: str, service: str, evidence_text: str) -> dict[str, Any]:
        text_lower = evidence_text.lower()
        for pattern in _PATTERNS:
            if any(kw in text_lower for kw in pattern["keywords"]):
                return {
                    "root_cause": pattern["root_cause"],
                    "confidence": pattern["confidence"],
                    "recommendation": pattern["recommendation"],
                    "evidence": pattern["keywords"][:3],
                }

        # Generic fallback
        return {
            "root_cause": f"Undetermined root cause in {service} — further investigation required",
            "confidence": 0.45,
            "recommendation": "Review error logs and metric trends in the last 30 minutes",
            "evidence": ["insufficient_evidence"],
        }

    @staticmethod
    def _build_evidence_text(context: dict) -> str:
        parts = []
        if context.get("error_logs"):
            parts.append("Error logs:\n" + "\n".join(
                f"  - {log.get('message', '')[:120]}"
                for log in context["error_logs"][:5]
            ))
        if context.get("recent_metrics"):
            m = context["recent_metrics"]
            parts.append(f"Metrics: CPU={m.get('cpu_usage')}%, Memory={m.get('memory_usage')}%, Latency={m.get('latency_ms')}ms")
        if context.get("recent_deployments"):
            parts.append("Recent deployments:\n" + "\n".join(
                f"  - {d.get('version')} at {d.get('deployed_at')}"
                for d in context["recent_deployments"][:3]
            ))
        if context.get("timeline"):
            parts.append("Timeline:\n" + "\n".join(f"  {t}" for t in context["timeline"][:5]))
        return "\n\n".join(parts) or "No structured evidence available."

    @staticmethod
    def _parse_llm_response(raw: str) -> dict[str, Any]:
        result = {
            "root_cause": "Unable to parse LLM response",
            "confidence": 0.5,
            "recommendation": "Review the incident manually",
            "evidence": [],
        }
        for line in raw.splitlines():
            if line.startswith("ROOT_CAUSE:"):
                result["root_cause"] = line.split(":", 1)[1].strip()
            elif line.startswith("CONFIDENCE:"):
                try:
                    result["confidence"] = float(line.split(":", 1)[1].strip())
                except ValueError:
                    pass
            elif line.startswith("RECOMMENDATION:"):
                result["recommendation"] = line.split(":", 1)[1].strip()
            elif line.startswith("EVIDENCE:"):
                result["evidence"] = [e.strip() for e in line.split(":", 1)[1].split(",")]
        return result
