"""
LogParser: Handles JSON, key=value, and plain text log formats.
Extracts level, timestamp, service name, and message from raw log strings.
"""

import json
import re
import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# Regex patterns compiled once at module load for performance
_TS_ISO = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
)
_TS_EPOCH = re.compile(r"\b(\d{10}|\d{13})\b")
_LEVEL_RE = re.compile(
    r"\b(TRACE|DEBUG|INFO|NOTICE|WARN(?:ING)?|ERROR|CRITICAL|FATAL|SEVERE)\b",
    re.IGNORECASE,
)
_SERVICE_RE = re.compile(
    r"(?:service[=:\s]+|app[=:\s]+|component[=:\s]+)([A-Za-z0-9_\-\.]+)",
    re.IGNORECASE,
)
_KV_RE = re.compile(r'(\w[\w\-.]*)\s*=\s*(?:"([^"]*?)"|\'([^\']*?)\'|(\S+))')

# Canonical level mapping
_LEVEL_MAP = {
    "trace": "TRACE",
    "debug": "DEBUG",
    "info": "INFO",
    "notice": "INFO",
    "warn": "WARN",
    "warning": "WARN",
    "error": "ERROR",
    "critical": "CRITICAL",
    "fatal": "FATAL",
    "severe": "FATAL",
}


class LogParser:
    """
    Parses raw log strings into structured dicts.

    Supports:
      - JSON (single object or NDJSON first line)
      - key=value structured logs
      - Plain text / syslog-style logs
    """

    def parse(self, raw_log: str) -> dict[str, Any]:
        """
        Entry point. Auto-detects format and delegates to the appropriate method.

        Returns a normalised dict with at minimum:
          timestamp, level, service, message, raw, format
        """
        if not raw_log or not raw_log.strip():
            return self._base(raw_log or "", "empty")

        text = raw_log.strip()

        # Try JSON first
        if text.startswith("{") or text.startswith("["):
            try:
                return self.parse_json_log(text)
            except (json.JSONDecodeError, ValueError):
                pass

        # Try key=value structured log
        kv = _KV_RE.findall(text)
        if len(kv) >= 2:
            return self.parse_plain_log(text, kv_pairs=kv, fmt="kv")

        # Fall back to plain text
        return self.parse_plain_log(text)

    # ------------------------------------------------------------------
    # Format-specific parsers
    # ------------------------------------------------------------------

    def parse_json_log(self, log: str) -> dict[str, Any]:
        """Parse a JSON-encoded log line."""
        data = json.loads(log)

        # Handle JSON arrays: take the first element
        if isinstance(data, list):
            data = data[0] if data else {}

        if not isinstance(data, dict):
            raise ValueError("JSON log did not deserialise to a dict")

        # Normalise common field aliases
        message = (
            data.get("message")
            or data.get("msg")
            or data.get("log")
            or data.get("text")
            or ""
        )
        level = self.extract_level(
            data.get("level") or data.get("severity") or data.get("lvl") or ""
        )
        timestamp = self.extract_timestamp(
            data.get("timestamp")
            or data.get("time")
            or data.get("@timestamp")
            or data.get("ts")
            or ""
        )
        service = self.extract_service(
            data.get("service")
            or data.get("app")
            or data.get("component")
            or data.get("logger")
            or ""
        )

        result = self._base(log, "json")
        result.update(
            {
                "message": str(message),
                "level": level,
                "timestamp": timestamp,
                "service": service,
                "extra": {
                    k: v
                    for k, v in data.items()
                    if k
                    not in {
                        "message",
                        "msg",
                        "log",
                        "text",
                        "level",
                        "severity",
                        "lvl",
                        "timestamp",
                        "time",
                        "@timestamp",
                        "ts",
                        "service",
                        "app",
                        "component",
                        "logger",
                    }
                },
            }
        )
        return result

    def parse_plain_log(
        self,
        log: str,
        kv_pairs: list | None = None,
        fmt: str = "plaintext",
    ) -> dict[str, Any]:
        """Parse a plain-text or key=value log line."""
        result = self._base(log, fmt)

        if kv_pairs:
            # Build a dict from captured kv groups
            kv_dict: dict[str, str] = {}
            for key, dq, sq, unquoted in kv_pairs:
                kv_dict[key.lower()] = dq or sq or unquoted

            result["message"] = (
                kv_dict.get("message")
                or kv_dict.get("msg")
                or kv_dict.get("log")
                or self.extract_message(log)
            )
            result["level"] = self.extract_level(
                kv_dict.get("level") or kv_dict.get("severity") or log
            )
            result["timestamp"] = self.extract_timestamp(
                kv_dict.get("timestamp") or kv_dict.get("time") or kv_dict.get("ts") or log
            )
            result["service"] = self.extract_service(
                kv_dict.get("service") or kv_dict.get("app") or log
            )
            result["extra"] = kv_dict
        else:
            result["message"] = self.extract_message(log)
            result["level"] = self.extract_level(log)
            result["timestamp"] = self.extract_timestamp(log)
            result["service"] = self.extract_service(log)

        return result

    # ------------------------------------------------------------------
    # Field extractors (public so other components can reuse them)
    # ------------------------------------------------------------------

    def extract_level(self, log: str) -> str:
        """Return a canonical log level string, defaulting to 'INFO'."""
        if not log:
            return "INFO"
        m = _LEVEL_RE.search(str(log))
        if m:
            return _LEVEL_MAP.get(m.group(1).lower(), "INFO")
        return "INFO"

    def extract_timestamp(self, log: str) -> str:
        """
        Return an ISO-8601 UTC timestamp string.
        Falls back to 'now' when no timestamp can be found.
        """
        if not log:
            return datetime.now(timezone.utc).isoformat()

        text = str(log)

        # ISO-like string
        m = _TS_ISO.search(text)
        if m:
            raw_ts = m.group(0).replace(",", ".").replace(" ", "T")
            # Ensure Z-suffix for naive strings
            if not re.search(r"[Z+\-]\d*$", raw_ts):
                raw_ts += "Z"
            return raw_ts

        # Unix epoch (10 or 13 digits)
        m = _TS_EPOCH.search(text)
        if m:
            epoch = int(m.group(1))
            if len(m.group(1)) == 13:
                epoch //= 1000
            return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()

        return datetime.now(timezone.utc).isoformat()

    def extract_service(self, log: str) -> str:
        """
        Attempt to extract a service/app name from the log string.
        Returns 'unknown' if nothing is found.
        """
        if not log:
            return "unknown"
        text = str(log)

        # Explicit key hints
        m = _SERVICE_RE.search(text)
        if m:
            return m.group(1)

        # Syslog-style: "hostname process[pid]: …" — take the process name
        syslog = re.match(
            r"\w+\s+\d+\s+[\d:]+\s+\S+\s+(\S+?)(?:\[\d+\])?:", text
        )
        if syslog:
            return syslog.group(1)

        return "unknown"

    def extract_message(self, log: str) -> str:
        """
        Extract the human-readable message body from a plain-text log line.
        Strips leading timestamp / level tokens and returns the remainder.
        """
        if not log:
            return ""
        text = str(log)

        # Strip leading ISO timestamp
        text = _TS_ISO.sub("", text, count=1).strip()
        # Strip leading log level token
        text = _LEVEL_RE.sub("", text, count=1).strip()
        # Strip leading punctuation artifacts like "- " or "| "
        text = re.sub(r"^[\[\]|:\-\s]+", "", text).strip()

        return text or log.strip()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _base(raw: str, fmt: str) -> dict[str, Any]:
        return {
            "raw": raw,
            "format": fmt,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": "INFO",
            "service": "unknown",
            "message": "",
            "extra": {},
        }
