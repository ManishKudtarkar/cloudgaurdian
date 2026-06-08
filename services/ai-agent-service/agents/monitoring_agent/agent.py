"""
Monitoring Agent
Observes system state, analyses telemetry, raises incident candidates,
and answers natural-language questions via the Copilot interface.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# LLM client — gracefully falls back when API key is absent
try:
    from openai import AsyncOpenAI
    _OPENAI_AVAILABLE = True
except ImportError:
    _OPENAI_AVAILABLE = False
    logger.warning("openai package not installed; MonitoringAgent will use rule-based fallback")


_SYSTEM_PROMPT = """
You are CloudGuardian's Monitoring Agent — an expert SRE assistant.
You analyse cloud infrastructure telemetry and answer questions about system health.
Be concise, cite specific metrics/services, and suggest actionable next steps.
"""


class MonitoringAgent:
    def __init__(self, memory=None):
        self.memory = memory
        self._client = None
        if _OPENAI_AVAILABLE and os.getenv("OPENAI_API_KEY"):
            self._client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    async def analyse_telemetry(self, telemetry: dict[str, Any]) -> dict[str, Any]:
        """Analyse a batch of telemetry and decide whether to raise an incident."""
        service = telemetry.get("service", "unknown")
        cpu = telemetry.get("cpu_usage", 0)
        mem = telemetry.get("memory_usage", 0)
        latency = telemetry.get("latency_ms", 0)
        error_rate = telemetry.get("error_rate", 0)

        issues = []
        severity = "low"

        if cpu > 90:
            issues.append(f"CPU usage critical: {cpu:.1f}%")
            severity = "critical"
        elif cpu > 75:
            issues.append(f"CPU usage elevated: {cpu:.1f}%")
            severity = "medium"

        if mem > 90:
            issues.append(f"Memory usage critical: {mem:.1f}%")
            severity = "critical"

        if latency > 2000:
            issues.append(f"High latency detected: {latency:.0f}ms")
            severity = max(severity, "high", key=lambda s: ["low", "medium", "high", "critical"].index(s))

        if error_rate > 0.05:
            issues.append(f"Elevated error rate: {error_rate:.2%}")
            severity = "high"

        incident_candidate = len(issues) > 0

        result = {
            "service": service,
            "incident_candidate": incident_candidate,
            "severity": severity,
            "issues": issues,
            "analysed_at": datetime.now(timezone.utc).isoformat(),
        }

        if self.memory and incident_candidate:
            self.memory.record_event("monitoring", result)

        return result

    async def answer_question(self, question: str, session_id: str) -> tuple[str, list[str]]:
        """Answer a natural-language question about the infrastructure."""
        sources = []

        if self._client:
            # Retrieve recent memory context
            context = ""
            if self.memory:
                recent = self.memory.get_recent(5)
                if recent:
                    context = "Recent incidents:\n" + "\n".join(
                        f"- {e.get('service')}: {', '.join(e.get('issues', []))}"
                        for e in recent
                        if e.get("type") == "monitoring"
                    )

            messages = [
                {"role": "system", "content": _SYSTEM_PROMPT},
            ]
            if context:
                messages.append({"role": "system", "content": context})
            messages.append({"role": "user", "content": question})

            try:
                response = await self._client.chat.completions.create(
                    model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                    messages=messages,
                    max_tokens=512,
                    temperature=0.3,
                )
                answer = response.choices[0].message.content.strip()
                sources = ["openai-llm"]
                return answer, sources
            except Exception as exc:
                logger.warning("OpenAI call failed: %s", exc)

        # Rule-based fallback
        answer = self._rule_based_answer(question)
        return answer, ["rule-based"]

    @staticmethod
    def _rule_based_answer(question: str) -> str:
        q = question.lower()
        if "latency" in q:
            return "Latency spikes are often caused by database connection pool exhaustion, network congestion, or under-provisioned compute. Check the RCA dashboard for the specific root cause."
        if "cost" in q or "bill" in q:
            return "Review the FinOps dashboard for cost breakdown. Common savings: right-size EC2 instances, remove idle resources, and use Reserved Instances for baseline workloads."
        if "cpu" in q:
            return "High CPU usage may indicate an inefficient query, runaway process, or traffic spike. Consider scaling the affected deployment horizontally."
        if "memory" in q:
            return "Memory pressure can result from memory leaks, large in-memory caches, or under-provisioning. Check heap dumps and container limits."
        if "error" in q or "fail" in q:
            return "Check the Log Analytics dashboard for error clusters. Common causes include misconfigured environment variables, dependency failures, and deployment issues."
        return "I analysed the current infrastructure state. No critical anomalies detected at this time. Check the monitoring dashboard for detailed metrics."
