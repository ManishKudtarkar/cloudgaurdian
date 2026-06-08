"""
PatternDetector: Identifies recurring error patterns, error bursts,
and temporal anomalies within a collection of log entries.
"""

import re
import logging
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Pattern type constants
# ---------------------------------------------------------------------------
PT_RECURRING_ERROR = "recurring_error"
PT_ERROR_BURST = "error_burst"
PT_REPEATED_MESSAGE = "repeated_message"
PT_CASCADE_FAILURE = "cascade_failure"
PT_INTERMITTENT = "intermittent_failure"
PT_RESOURCE_LEAK = "resource_leak"

# Normalisation regex: strip dynamic tokens (IDs, IPs, numbers, UUIDs)
_NORMALISE = re.compile(
    r"(?:"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|"  # UUID
    r"\b[0-9a-f]{24,}\b|"                                                # hex id
    r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b|"                          # IPv4
    r"\b\d+\b"                                                           # any number
    r")",
    re.IGNORECASE,
)

_RESOURCE_KEYWORDS = re.compile(
    r"(?:memory|heap|gc|garbage collect|cpu|thread|connection pool|fd|file descriptor|handle|leak)",
    re.IGNORECASE,
)


def _normalise_message(msg: str) -> str:
    """Replace dynamic tokens with a placeholder to form a stable pattern key."""
    return _NORMALISE.sub("<VAR>", msg).strip().lower()


def _parse_ts(ts_str: str | None) -> datetime | None:
    """Best-effort ISO timestamp parser; returns None on failure."""
    if not ts_str:
        return None
    ts_str = ts_str.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(ts_str)
    except (ValueError, TypeError):
        return None


class PatternDetector:
    """
    Analyses a list of log entry dicts and returns detected patterns.
    """

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def detect_patterns(self, logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """
        Run all detectors against *logs* and return a deduplicated list of
        pattern objects.

        Each pattern object contains:
          pattern_type, frequency, affected_services, description,
          first_seen, last_seen, sample_messages
        """
        if not logs:
            return []

        patterns: list[dict[str, Any]] = []
        patterns.extend(self._detect_repeated_messages(logs))
        patterns.extend(self._detect_cascade_failures(logs))
        patterns.extend(self._detect_resource_patterns(logs))
        patterns.extend(self.find_recurring_errors(logs))

        # Deduplicate by pattern_type + first affected service
        seen: set[str] = set()
        unique: list[dict[str, Any]] = []
        for p in patterns:
            key = f"{p['pattern_type']}|{p['description'][:60]}"
            if key not in seen:
                seen.add(key)
                unique.append(p)

        # Sort by frequency descending
        unique.sort(key=lambda p: p.get("frequency", 0), reverse=True)
        return unique

    def find_recurring_errors(
        self,
        logs: list[dict[str, Any]],
        window_minutes: int = 60,
        min_occurrences: int = 3,
    ) -> list[dict[str, Any]]:
        """
        Find error messages that recur ≥ *min_occurrences* times within
        any *window_minutes* sliding window.

        Returns pattern objects with pattern_type=recurring_error.
        """
        error_logs = [
            l for l in logs
            if (l.get("level") or "").upper() in {"ERROR", "CRITICAL", "FATAL", "WARN"}
        ]
        if not error_logs:
            return []

        # Group by normalised message
        buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for log in error_logs:
            key = _normalise_message(log.get("message", "") or log.get("raw", ""))
            buckets[key].append(log)

        patterns: list[dict[str, Any]] = []
        window = timedelta(minutes=window_minutes)

        for norm_msg, group in buckets.items():
            if len(group) < min_occurrences:
                continue

            # Sort by timestamp
            timestamped = sorted(
                [(g, _parse_ts(g.get("timestamp"))) for g in group],
                key=lambda x: x[1] or datetime.min.replace(tzinfo=timezone.utc),
            )

            # Sliding window to find bursts within the time boundary
            max_window_count = 0
            window_start_ts: datetime | None = None
            window_end_ts: datetime | None = None

            for i, (log_i, ts_i) in enumerate(timestamped):
                if ts_i is None:
                    continue
                count = 1
                for j in range(i + 1, len(timestamped)):
                    ts_j = timestamped[j][1]
                    if ts_j is None:
                        continue
                    if ts_j - ts_i <= window:
                        count += 1
                    else:
                        break
                if count > max_window_count:
                    max_window_count = count
                    window_start_ts = ts_i
                    if i + count - 1 < len(timestamped):
                        window_end_ts = timestamped[min(i + count - 1, len(timestamped) - 1)][1]

            if max_window_count >= min_occurrences:
                affected = list({g.get("service", "unknown") for g in group if g.get("service")})
                sample = [g.get("message", g.get("raw", ""))[:150] for g in group[:5]]
                patterns.append(
                    self._make_pattern(
                        pattern_type=PT_RECURRING_ERROR,
                        frequency=max_window_count,
                        affected_services=affected,
                        description=f"Recurring error: '{norm_msg[:100]}'",
                        first_seen=window_start_ts.isoformat() if window_start_ts else None,
                        last_seen=window_end_ts.isoformat() if window_end_ts else None,
                        sample_messages=sample,
                        metadata={"window_minutes": window_minutes, "total_occurrences": len(group)},
                    )
                )

        return patterns

    def detect_error_burst(
        self,
        service: str,
        logs: list[dict[str, Any]] | None = None,
        threshold: int = 10,
        window_minutes: int = 5,
    ) -> bool:
        """
        Return True if *service* has ≥ *threshold* error-level logs within
        any *window_minutes* window in *logs*.
        """
        if not logs:
            return False

        service_errors = [
            l for l in logs
            if l.get("service") == service
            and (l.get("level") or "").upper() in {"ERROR", "CRITICAL", "FATAL"}
        ]

        if len(service_errors) < threshold:
            return False

        timestamped = sorted(
            [(l, _parse_ts(l.get("timestamp"))) for l in service_errors],
            key=lambda x: x[1] or datetime.min.replace(tzinfo=timezone.utc),
        )
        window = timedelta(minutes=window_minutes)

        for i, (_, ts_i) in enumerate(timestamped):
            if ts_i is None:
                continue
            count = sum(
                1
                for _, ts_j in timestamped[i:]
                if ts_j and ts_j - ts_i <= window
            )
            if count >= threshold:
                return True

        return False

    # ------------------------------------------------------------------
    # Internal detectors
    # ------------------------------------------------------------------

    def _detect_repeated_messages(
        self, logs: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Detect messages that are repeated ≥ 5 times across the entire log set."""
        counter: Counter = Counter()
        for log in logs:
            key = _normalise_message(log.get("message", "") or log.get("raw", ""))
            counter[key] += 1

        patterns = []
        for norm_msg, count in counter.most_common(20):
            if count < 5:
                break
            matching = [
                l for l in logs
                if _normalise_message(l.get("message", "") or l.get("raw", "")) == norm_msg
            ]
            affected = list({l.get("service", "unknown") for l in matching})
            sample = [l.get("message", l.get("raw", ""))[:150] for l in matching[:3]]
            patterns.append(
                self._make_pattern(
                    pattern_type=PT_REPEATED_MESSAGE,
                    frequency=count,
                    affected_services=affected,
                    description=f"Repeated message: '{norm_msg[:100]}'",
                    sample_messages=sample,
                )
            )
        return patterns

    def _detect_cascade_failures(
        self, logs: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Detect cascade failures: ≥ 3 distinct services all erroring within
        a short time window (2 minutes).
        """
        error_logs = [
            l for l in logs
            if (l.get("level") or "").upper() in {"ERROR", "CRITICAL", "FATAL"}
        ]
        if len(error_logs) < 3:
            return []

        timestamped = sorted(
            [(l, _parse_ts(l.get("timestamp"))) for l in error_logs],
            key=lambda x: x[1] or datetime.min.replace(tzinfo=timezone.utc),
        )
        window = timedelta(minutes=2)
        patterns = []

        for i, (_, ts_i) in enumerate(timestamped):
            if ts_i is None:
                continue
            window_entries = [
                t for t in timestamped[i:]
                if t[1] and t[1] - ts_i <= window
            ]
            services_in_window = {e[0].get("service", "unknown") for e in window_entries}
            if len(services_in_window) >= 3:
                sample = [e[0].get("message", e[0].get("raw", ""))[:100] for e in window_entries[:5]]
                patterns.append(
                    self._make_pattern(
                        pattern_type=PT_CASCADE_FAILURE,
                        frequency=len(window_entries),
                        affected_services=sorted(services_in_window),
                        description=(
                            f"Cascade failure across {len(services_in_window)} services "
                            f"within {window.seconds // 60} minutes"
                        ),
                        sample_messages=sample,
                        metadata={"window_start": ts_i.isoformat()},
                    )
                )
                # Skip ahead to avoid overlapping windows
                break

        return patterns

    def _detect_resource_patterns(
        self, logs: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Detect resource-exhaustion patterns (memory, CPU, connection pool, etc.)."""
        resource_logs = [
            l for l in logs
            if _RESOURCE_KEYWORDS.search(l.get("message", "") or l.get("raw", ""))
        ]
        if len(resource_logs) < 3:
            return []

        affected = list({l.get("service", "unknown") for l in resource_logs})
        sample = [l.get("message", l.get("raw", ""))[:150] for l in resource_logs[:5]]
        return [
            self._make_pattern(
                pattern_type=PT_RESOURCE_LEAK,
                frequency=len(resource_logs),
                affected_services=affected,
                description=f"Resource exhaustion pattern detected ({len(resource_logs)} events)",
                sample_messages=sample,
            )
        ]

    # ------------------------------------------------------------------
    # Factory helper
    # ------------------------------------------------------------------

    @staticmethod
    def _make_pattern(
        pattern_type: str,
        frequency: int,
        affected_services: list[str],
        description: str,
        first_seen: str | None = None,
        last_seen: str | None = None,
        sample_messages: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "pattern_type": pattern_type,
            "frequency": frequency,
            "affected_services": affected_services,
            "description": description,
            "first_seen": first_seen,
            "last_seen": last_seen,
            "sample_messages": sample_messages or [],
            "metadata": metadata or {},
        }
