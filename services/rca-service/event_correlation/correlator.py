"""
Event Correlator
Correlates events across services using temporal proximity and dependency relationships.
"""

from __future__ import annotations

import threading
from collections import deque
from datetime import datetime, timezone, timedelta
from typing import Any


class EventCorrelator:
    """
    Maintains a sliding window of events and correlates them by:
    - Temporal proximity (events within N minutes of each other)
    - Service dependency relationships
    - Shared error patterns
    """

    WINDOW_MINUTES = 30
    MAX_EVENTS = 50_000

    def __init__(self):
        self._events: deque[dict[str, Any]] = deque(maxlen=self.MAX_EVENTS)
        self._lock = threading.Lock()

    def ingest_event(self, event: dict[str, Any]) -> None:
        """Add an event to the correlation window."""
        event["ingested_at"] = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._events.append(event)

    def correlate(self, incident: dict[str, Any]) -> list[dict[str, Any]]:
        """
        Find events correlated with the given incident.
        Returns a list of correlated event groups.
        """
        service = incident.get("service", "")
        incident_time_str = incident.get("timestamp") or datetime.now(timezone.utc).isoformat()

        try:
            incident_time = datetime.fromisoformat(incident_time_str.replace("Z", "+00:00"))
        except Exception:
            incident_time = datetime.now(timezone.utc)

        window_start = incident_time - timedelta(minutes=self.WINDOW_MINUTES)

        with self._lock:
            events = list(self._events)

        correlated = []
        for event in events:
            # Time filter
            event_time_str = event.get("timestamp") or event.get("ingested_at", "")
            try:
                event_time = datetime.fromisoformat(event_time_str.replace("Z", "+00:00"))
            except Exception:
                continue

            if not (window_start <= event_time <= incident_time + timedelta(minutes=5)):
                continue

            # Service relationship or shared error pattern
            event_service = event.get("service", "")
            shared_error = self._share_error_type(incident, event)

            if event_service == service or shared_error:
                correlated.append({
                    "event": event,
                    "correlation_reason": "same_service" if event_service == service else "shared_error_pattern",
                    "time_delta_seconds": abs((event_time - incident_time).total_seconds()),
                })

        # Sort by temporal proximity
        correlated.sort(key=lambda c: c["time_delta_seconds"])
        return correlated[:20]

    def get_recent_correlations(self, service: str | None, window_minutes: int) -> list[dict]:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
        with self._lock:
            events = list(self._events)

        results = []
        for event in events:
            ts_str = event.get("ingested_at", "")
            try:
                ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            except Exception:
                continue
            if ts >= cutoff:
                if not service or event.get("service") == service:
                    results.append(event)

        return results[-50:]

    @staticmethod
    def _share_error_type(a: dict, b: dict) -> bool:
        keywords = ["timeout", "connection", "oom", "crash", "error", "exception"]
        msg_a = (a.get("message") or "").lower()
        msg_b = (b.get("message") or "").lower()
        return any(kw in msg_a and kw in msg_b for kw in keywords)
