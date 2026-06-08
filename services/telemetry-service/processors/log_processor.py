"""
LogProcessor — parses, classifies, and extracts metadata from raw log entries.

Handles both:
  • Structured logs  (dict / JSON string)
  • Unstructured logs (plain-text strings)
"""

import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("telemetry-service.log_processor")

# ---------------------------------------------------------------------------
# Severity classification rules
# ---------------------------------------------------------------------------
_SEVERITY_KEYWORDS: dict[str, list[str]] = {
    "CRITICAL": ["critical", "fatal", "panic", "emerg"],
    "ERROR": ["error", "err", "exception", "traceback", "fail", "failed", "failure"],
    "WARNING": ["warn", "warning", "deprecated", "caution"],
    "INFO": ["info", "information", "notice", "started", "stopped", "connected"],
    "DEBUG": ["debug", "trace", "verbose"],
}

# Syslog / common numeric levels
_NUMERIC_LEVEL_MAP: dict[str, str] = {
    "0": "CRITICAL",
    "1": "CRITICAL",
    "2": "CRITICAL",
    "3": "ERROR",
    "4": "WARNING",
    "5": "INFO",
    "6": "INFO",
    "7": "DEBUG",
}

# Regex patterns for metadata extraction
_PATTERNS = {
    "ip_address": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    "request_id": re.compile(r"(?:request[_-]?id|req_id|rid)[=:\s]+([a-f0-9\-]{8,})", re.I),
    "user_id": re.compile(r"(?:user[_-]?id|uid)[=:\s]+(\w+)", re.I),
    "trace_id": re.compile(r"(?:trace[_-]?id|traceId)[=:\s]+([a-f0-9\-]{8,})", re.I),
    "span_id": re.compile(r"(?:span[_-]?id|spanId)[=:\s]+([a-f0-9\-]{8,})", re.I),
    "http_status": re.compile(r"\b([1-5]\d{2})\b"),
    "duration_ms": re.compile(r"(\d+(?:\.\d+)?)\s*ms\b", re.I),
    "error_code": re.compile(r"(?:error[_-]?code|errno)[=:\s]+(\w+)", re.I),
}


class LogProcessor:
    """
    Stateless processor for log payloads.

    Pipeline:
        raw payload  →  parse_log()  →  classify_severity()  →  extract_metadata()
    """

    # ------------------------------------------------------------------
    # parse_log
    # ------------------------------------------------------------------

    def parse_log(self, payload: dict[str, Any]) -> dict[str, Any]:
        """
        Convert a raw payload dict into a canonical log dict.

        The ``raw_log`` field may be:
          - A plain string  (syslog, application log line, etc.)
          - A JSON string   (pre-serialised structured log)
          - A dict          (already structured)

        The result always contains:
          - ``log_id``      unique ID for this log event
          - ``source``      origin system / service
          - ``timestamp``   ISO-8601 UTC ingest time
          - ``message``     human-readable log text
          - ``raw``         the original raw value (for audit)
          - ``structured``  True if the log was already structured
        """
        raw_log = payload.get("raw_log", "")
        source = str(payload.get("source", "unknown"))

        parsed: dict[str, Any] = {
            "log_id": str(uuid.uuid4()),
            "source": source,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "raw": raw_log,
            "structured": False,
        }

        # ---- Case 1: already a dict ----
        if isinstance(raw_log, dict):
            parsed["structured"] = True
            parsed["message"] = raw_log.get(
                "message",
                raw_log.get("msg", raw_log.get("log", json.dumps(raw_log, default=str))),
            )
            # Hoist known fields
            for field in ("level", "severity", "timestamp", "logger", "thread",
                          "file", "line", "stack_trace", "exception"):
                if field in raw_log:
                    parsed[field] = raw_log[field]
            parsed["extra_fields"] = {
                k: v for k, v in raw_log.items()
                if k not in ("message", "msg", "log", "level", "severity",
                             "timestamp", "logger", "thread", "file", "line",
                             "stack_trace", "exception")
            }
            return parsed

        raw_str = str(raw_log)

        # ---- Case 2: JSON string ----
        if raw_str.lstrip().startswith("{"):
            try:
                log_dict = json.loads(raw_str)
                parsed["structured"] = True
                parsed["message"] = log_dict.get(
                    "message",
                    log_dict.get("msg", log_dict.get("log", raw_str)),
                )
                for field in ("level", "severity", "logger", "thread",
                              "stack_trace", "exception"):
                    if field in log_dict:
                        parsed[field] = log_dict[field]
                parsed["extra_fields"] = {
                    k: v for k, v in log_dict.items()
                    if k not in ("message", "msg", "log", "level", "severity",
                                 "logger", "thread", "stack_trace", "exception")
                }
                return parsed
            except json.JSONDecodeError:
                pass  # fall through to unstructured parsing

        # ---- Case 3: plain text ----
        parsed["message"] = raw_str
        parsed["structured"] = False

        # Try to extract level from common log prefixes:
        # e.g.  "2024-01-15 10:00:00 ERROR Something went wrong"
        # e.g.  "[ERROR] Something went wrong"
        level_match = re.search(
            r"\b(DEBUG|INFO|NOTICE|WARNING|WARN|ERROR|CRITICAL|FATAL|PANIC)\b",
            raw_str,
            re.I,
        )
        if level_match:
            parsed["level"] = level_match.group(1).upper()

        return parsed

    # ------------------------------------------------------------------
    # classify_severity
    # ------------------------------------------------------------------

    def classify_severity(self, log: dict[str, Any]) -> str:
        """
        Assign a normalised severity level string to a parsed log.

        Priority:
          1. Explicit ``severity`` field
          2. Explicit ``level`` field (normalised)
          3. Numeric syslog level inside the message
          4. Keyword scan of the message
          5. Default: "INFO"
        """
        # Explicit severity / level
        for field in ("severity", "level"):
            value = str(log.get(field, "")).upper().strip()
            if value:
                # Map synonyms
                if value in ("WARN",):
                    return "WARNING"
                if value in ("FATAL", "PANIC", "EMERG"):
                    return "CRITICAL"
                if value in _SEVERITY_KEYWORDS:
                    return value

        # Numeric syslog level in message
        message = str(log.get("message", ""))
        num_match = re.search(r"\blevel[=:\s]+([0-7])\b", message, re.I)
        if num_match:
            return _NUMERIC_LEVEL_MAP.get(num_match.group(1), "INFO")

        # Keyword scan (case-insensitive)
        message_lower = message.lower()
        for severity, keywords in _SEVERITY_KEYWORDS.items():
            for kw in keywords:
                if kw in message_lower:
                    return severity

        return "INFO"

    # ------------------------------------------------------------------
    # extract_metadata
    # ------------------------------------------------------------------

    def extract_metadata(self, log: dict[str, Any]) -> dict[str, Any]:
        """
        Extract structured metadata from the log message and fields.

        Returns a dict with all discovered fields; absent fields are omitted.
        """
        message = str(log.get("message", ""))
        metadata: dict[str, Any] = {}

        # Regex-based extraction from message text
        for key, pattern in _PATTERNS.items():
            match = pattern.search(message)
            if match:
                if key == "http_status":
                    # Return as int for easier downstream filtering
                    metadata[key] = int(match.group(1))
                elif key == "duration_ms":
                    metadata[key] = float(match.group(1))
                elif key == "ip_address":
                    metadata[key] = match.group(0)
                else:
                    metadata[key] = match.group(1)

        # Hoist stack traces / exceptions
        if "stack_trace" in log:
            metadata["has_stack_trace"] = True
        if "exception" in log:
            metadata["exception_type"] = self._extract_exception_type(
                str(log["exception"])
            )

        # HTTP method detection
        http_method_match = re.search(
            r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\b", message
        )
        if http_method_match:
            metadata["http_method"] = http_method_match.group(1)

        # URL path extraction
        url_match = re.search(r'"(?:GET|POST|PUT|PATCH|DELETE)\s(/[^"]*)"', message)
        if url_match:
            metadata["url_path"] = url_match.group(1).split("?")[0]

        # Service / pod name from Kubernetes-style logs
        k8s_match = re.search(r"pod[=/:]([a-z0-9\-]+)", message, re.I)
        if k8s_match:
            metadata["pod_name"] = k8s_match.group(1)

        # Structured extra_fields pass-through
        extra = log.get("extra_fields", {})
        if isinstance(extra, dict) and extra:
            metadata["extra_fields"] = extra

        return metadata

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_exception_type(exception_text: str) -> str:
        """Pull the exception class name from a traceback or exception string."""
        # Python-style: "SomeError: message"
        match = re.search(r"^(\w+(?:\.\w+)*(?:Error|Exception|Warning|Panic))", exception_text)
        if match:
            return match.group(1)
        # Java-style: "com.example.SomeException: message"
        match = re.search(r"([\w.]+Exception|[\w.]+Error)\b", exception_text)
        if match:
            return match.group(1)
        return "UnknownException"
