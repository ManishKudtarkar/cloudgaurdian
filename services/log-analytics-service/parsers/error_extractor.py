"""
ErrorExtractor: Pulls error details, stack traces, error codes,
and semantic error type classifications from parsed log entries.
"""

import re
import logging
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Compiled patterns
# ---------------------------------------------------------------------------

# Stack trace indicators (Python, Java, JS, Go, Ruby, C# patterns)
_STACK_TRACE_STARTS = re.compile(
    r"(?:Traceback \(most recent call last\)|"
    r"Exception in thread|"
    r"at \w[\w.$]+\(|"
    r"^\s+at .*:\d+|"
    r"goroutine \d+ \[|"
    r"panic:|"
    r"\s+from .*\.rb:\d+|"
    r"--- Exception ---|"
    r"System\.\w+Exception:)",
    re.MULTILINE | re.IGNORECASE,
)

# Individual stack frame patterns
_STACK_FRAME = re.compile(
    r"(?:"
    r'File "[^"]+", line \d+|'  # Python
    r"at [\w.$<>]+\([\w./]+:\d+\)|"  # Java / JS
    r"\w+\.go:\d+|"  # Go
    r"from .*\.rb:\d+|"  # Ruby
    r"at [\w.\\/ ]+\.cs:\d+"  # C#
    r")",
    re.MULTILINE,
)

# HTTP / app error codes
_ERROR_CODE = re.compile(
    r"(?:"
    r"(?:error[_\- ]?code|err_code|errno|code)[=:\s]+([A-Z0-9_\-]{2,30})|"
    r"\b(E[A-Z]{2,10}\d*)\b|"  # POSIX-style: ECONNREFUSED
    r"\bHTTP[/ ](\d{3})\b|"  # HTTP status
    r"\b(ORA-\d+|PG\d+|SQLSTATE \d+)\b|"  # DB codes
    r"\b([A-Z]{2,8}_[A-Z_]{2,30})\b"  # UPPER_SNAKE codes
    r")",
    re.IGNORECASE,
)

# Error type classifiers — ordered from most specific to most generic
_ERROR_CLASSIFIERS: list[tuple[str, re.Pattern]] = [
    ("db_error", re.compile(
        r"(?:sqlstate|ora-\d+|deadlock|duplicate key|foreign key|"
        r"constraint violation|query timeout|connection pool|"
        r"database|postgres|mysql|sqlite|mongodb|redis.*error)",
        re.IGNORECASE,
    )),
    ("network_error", re.compile(
        r"(?:connection refused|connection reset|econnrefused|econnreset|"
        r"network unreachable|socket timeout|broken pipe|"
        r"dns resolution|no route to host|enetunreach)",
        re.IGNORECASE,
    )),
    ("auth_error", re.compile(
        r"(?:unauthorized|forbidden|401|403|invalid token|"
        r"authentication failed|access denied|permission denied|"
        r"jwt expired|invalid credentials|invalid signature)",
        re.IGNORECASE,
    )),
    ("timeout", re.compile(
        r"(?:timeout|timed out|deadline exceeded|read timeout|"
        r"write timeout|request timeout|context deadline)",
        re.IGNORECASE,
    )),
    ("resource_error", re.compile(
        r"(?:out of memory|oom|memory limit|disk full|no space left|"
        r"too many open files|resource exhausted|quota exceeded)",
        re.IGNORECASE,
    )),
    ("rate_limit", re.compile(
        r"(?:rate limit|too many requests|429|throttl|quota|"
        r"requests per second|backoff)",
        re.IGNORECASE,
    )),
    ("validation_error", re.compile(
        r"(?:validation error|invalid input|bad request|400|"
        r"schema violation|required field|missing param|"
        r"type error|value error|assertion error)",
        re.IGNORECASE,
    )),
    ("configuration_error", re.compile(
        r"(?:missing config|invalid config|configuration error|"
        r"env variable|environment variable|no such file|"
        r"file not found|module not found|import error)",
        re.IGNORECASE,
    )),
    ("service_unavailable", re.compile(
        r"(?:service unavailable|503|upstream|backend|"
        r"unhealthy|circuit breaker|no healthy upstream)",
        re.IGNORECASE,
    )),
    ("internal_error", re.compile(
        r"(?:internal server error|500|unhandled exception|"
        r"null pointer|nil pointer|segfault|panic|"
        r"stack overflow|index out of range)",
        re.IGNORECASE,
    )),
]


class ErrorExtractor:
    """
    Extracts structured error information from parsed log entries.
    """

    def extract_errors(self, log_entry: dict[str, Any]) -> list[dict[str, Any]]:
        """
        Return a list of error objects found in the log entry.
        Each object contains: message, type, code, stack_trace.
        An empty list is returned for non-error logs.
        """
        level = (log_entry.get("level") or "INFO").upper()
        if level not in {"ERROR", "CRITICAL", "FATAL", "WARN"}:
            return []

        raw = log_entry.get("raw", "")
        message = log_entry.get("message", "")
        combined = f"{message}\n{raw}"

        error_type = self.classify_error_type(combined)
        error_code = self.extract_error_code(combined)
        stack_trace = self.extract_stack_trace(combined)

        # Try to find multiple distinct errors separated by "caused by" chains
        error_blocks = self._split_error_blocks(combined)

        if not error_blocks:
            return [
                {
                    "message": message,
                    "type": error_type,
                    "code": error_code,
                    "stack_trace": stack_trace,
                    "level": level,
                }
            ]

        errors = []
        for block in error_blocks:
            errors.append(
                {
                    "message": block["headline"],
                    "type": self.classify_error_type(block["text"]),
                    "code": self.extract_error_code(block["text"]) or error_code,
                    "stack_trace": self.extract_stack_trace(block["text"]),
                    "level": level,
                }
            )
        return errors

    def extract_stack_trace(self, log: str) -> str | None:
        """
        Return the stack trace portion of the log string, or None if absent.
        """
        if not log:
            return None

        # Check if any known stack-trace indicator exists
        if not _STACK_TRACE_STARTS.search(log):
            # Also check for multiple consecutive indented lines (generic heuristic)
            indented_lines = [l for l in log.splitlines() if l.startswith("  ") or l.startswith("\t")]
            if len(indented_lines) < 2:
                return None

        lines = log.splitlines()
        trace_lines: list[str] = []
        in_trace = False

        for line in lines:
            if _STACK_TRACE_STARTS.search(line) or _STACK_FRAME.search(line):
                in_trace = True
            if in_trace:
                trace_lines.append(line)
                # Stop collecting after a long blank gap
                if not line.strip() and len(trace_lines) > 2:
                    # Keep one trailing blank line then stop
                    break

        return "\n".join(trace_lines).strip() or None

    def classify_error_type(self, error: str) -> str:
        """
        Return a semantic error type label for the given error text.
        Falls back to 'unknown_error'.
        """
        if not error:
            return "unknown_error"

        text = str(error)
        for error_type, pattern in _ERROR_CLASSIFIERS:
            if pattern.search(text):
                return error_type

        return "unknown_error"

    def extract_error_code(self, log: str) -> str | None:
        """
        Extract a machine-readable error code from the log text.
        Returns None when no code is found.
        """
        if not log:
            return None

        m = _ERROR_CODE.search(str(log))
        if not m:
            return None

        # Return the first non-None capture group
        for group in m.groups():
            if group:
                return group.upper()

        return None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _split_error_blocks(text: str) -> list[dict[str, str]]:
        """
        Split chained exceptions (e.g. 'Caused by:' in Java) into individual
        error blocks, each with a 'headline' and the full 'text'.
        """
        # Java-style chained exceptions
        caused_by = re.split(r"(?:Caused by:|Caused by |nested exception is)", text, flags=re.IGNORECASE)
        if len(caused_by) > 1:
            blocks = []
            for chunk in caused_by:
                chunk = chunk.strip()
                if not chunk:
                    continue
                headline = chunk.splitlines()[0].strip()
                blocks.append({"headline": headline, "text": chunk})
            return blocks

        # Python exception chain: "During handling of the above exception…"
        py_chain = re.split(
            r"During handling of the above exception, another exception occurred:",
            text,
            flags=re.IGNORECASE,
        )
        if len(py_chain) > 1:
            blocks = []
            for chunk in py_chain:
                chunk = chunk.strip()
                if not chunk:
                    continue
                headline = chunk.splitlines()[-1].strip()  # Last line is the exception
                blocks.append({"headline": headline, "text": chunk})
            return blocks

        return []
