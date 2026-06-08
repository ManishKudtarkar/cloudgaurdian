"""
Agent Memory
Shared in-memory store for all agents.
Provides short-term event history and incident context retrieval.
In production: backed by Redis + vector database for semantic search.
"""

from __future__ import annotations

import threading
from collections import deque
from datetime import datetime, timezone
from typing import Any


class AgentMemory:
    """
    Thread-safe in-memory event store for agent collaboration.
    All agents read/write through this shared context.
    """

    MAX_EVENTS = 10_000

    def __init__(self):
        self._events: deque[dict[str, Any]] = deque(maxlen=self.MAX_EVENTS)
        self._lock = threading.Lock()

    def record_event(self, agent_type: str, data: dict[str, Any]) -> None:
        """Record an event from any agent."""
        event = {
            "type": agent_type,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            **data,
        }
        with self._lock:
            self._events.append(event)

    def get_recent(self, n: int = 20) -> list[dict[str, Any]]:
        """Return the n most recent events."""
        with self._lock:
            return list(self._events)[-n:]

    def get_by_incident(self, incident_id: str) -> list[dict[str, Any]]:
        """Return all events for a specific incident."""
        with self._lock:
            return [e for e in self._events if e.get("incident_id") == incident_id]

    def get_by_service(self, service: str, n: int = 50) -> list[dict[str, Any]]:
        """Return recent events for a specific service."""
        with self._lock:
            results = [e for e in self._events if e.get("service") == service]
            return results[-n:]

    def get_by_type(self, agent_type: str, n: int = 20) -> list[dict[str, Any]]:
        """Return recent events from a specific agent type."""
        with self._lock:
            results = [e for e in self._events if e.get("type") == agent_type]
            return results[-n:]

    def clear(self) -> None:
        with self._lock:
            self._events.clear()

    def stats(self) -> dict[str, Any]:
        with self._lock:
            type_counts: dict[str, int] = {}
            for e in self._events:
                t = e.get("type", "unknown")
                type_counts[t] = type_counts.get(t, 0) + 1
            return {
                "total_events": len(self._events),
                "by_type": type_counts,
            }
