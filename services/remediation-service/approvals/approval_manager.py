"""
Approval Manager
Manages remediation approval workflows, audit logging, and pending action tracking.
"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any


class ApprovalManager:
    def __init__(self):
        self._pending: dict[str, dict] = {}   # execution_id -> pending action
        self._audit_log: list[dict] = []
        self._lock = threading.Lock()

    def check_pending(self, incident_id: str, action: str) -> dict | None:
        """Check if there's a pending approval for this incident+action."""
        with self._lock:
            for exec_id, entry in self._pending.items():
                if entry.get("incident_id") == incident_id and entry.get("action") == action:
                    return entry
        return None

    def create_pending(self, incident_id: str, action: str, service: str, requested_by: str) -> dict:
        """Create a pending approval entry and return it."""
        execution_id = f"EXEC-{uuid.uuid4().hex[:8].upper()}"
        entry = {
            "execution_id": execution_id,
            "incident_id": incident_id,
            "action": action,
            "service": service,
            "requested_by": requested_by,
            "status": "pending_approval",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        with self._lock:
            self._pending[execution_id] = entry
        return entry

    def process_approval(self, execution_id: str, approved: bool, approved_by: str, reason: str | None) -> dict:
        """Process an approval decision."""
        with self._lock:
            entry = self._pending.pop(execution_id, None)

        if not entry:
            return {"status": "not_found", "execution_id": execution_id}

        entry["approved"] = approved
        entry["approved_by"] = approved_by
        entry["reason"] = reason
        entry["decided_at"] = datetime.now(timezone.utc).isoformat()
        entry["status"] = "approved" if approved else "rejected"

        self.log_execution(entry)
        return entry

    def log_execution(self, result: dict[str, Any]) -> None:
        """Add an execution record to the audit log."""
        with self._lock:
            self._audit_log.append({
                **result,
                "logged_at": datetime.now(timezone.utc).isoformat(),
            })
            if len(self._audit_log) > 10_000:
                self._audit_log = self._audit_log[-10_000:]

    def get_audit_log(self, limit: int = 50) -> list[dict]:
        with self._lock:
            return list(self._audit_log[-limit:])

    def get_pending(self) -> list[dict]:
        with self._lock:
            return list(self._pending.values())
