"""
In-memory rate limiting middleware for CloudGuardian AI API Gateway.

Limits:
  - Default:         100 requests / 60 seconds
  - /api/v1/ai/*:    20  requests / 60 seconds
  - /api/v1/remediation/*: 10 requests / 60 seconds

Keyed by client IP address. Uses a sliding-window (deque) approach so the
window is always the last 60 seconds of traffic, not a fixed-clock bucket.
"""

import time
from collections import defaultdict, deque
from typing import Callable, Deque

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


# ---------------------------------------------------------------------------
# Route-specific limits: (path_prefix, max_requests, window_seconds)
# More specific prefixes must come first.
# ---------------------------------------------------------------------------
RATE_LIMIT_RULES: list[tuple[str, int, int]] = [
    ("/api/v1/remediation", 10, 60),
    ("/api/v1/ai",          20, 60),
]
DEFAULT_LIMIT = 100
DEFAULT_WINDOW = 60  # seconds


def _get_client_ip(request: Request) -> str:
    """Extract the real client IP, respecting X-Forwarded-For if set."""
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


def _resolve_limit(path: str) -> tuple[int, int]:
    """Return (max_requests, window_seconds) for the given path."""
    for prefix, limit, window in RATE_LIMIT_RULES:
        if path.startswith(prefix):
            return limit, window
    return DEFAULT_LIMIT, DEFAULT_WINDOW


class RateLimiterMiddleware(BaseHTTPMiddleware):
    """
    Sliding-window in-memory rate limiter.

    Maintains a deque of request timestamps per (client_ip, path_key).
    On each request it purges timestamps older than the window and rejects
    if the count exceeds the configured limit.
    """

    def __init__(self, app, *, excluded_paths: list[str] | None = None) -> None:
        super().__init__(app)
        # { (client_ip, path_key): deque[float] }
        self._windows: dict[tuple[str, str], Deque[float]] = defaultdict(deque)
        self._excluded = set(excluded_paths or ["/health", "/docs", "/openapi.json", "/redoc"])

    def _path_key(self, path: str) -> str:
        """Reduce a full path to its rate-limit bucket key."""
        for prefix, _, _ in RATE_LIMIT_RULES:
            if path.startswith(prefix):
                return prefix
        return "default"

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        path = request.url.path

        # Skip rate limiting for health/docs endpoints
        if path in self._excluded:
            return await call_next(request)

        client_ip = _get_client_ip(request)
        max_requests, window_seconds = _resolve_limit(path)
        bucket_key = (client_ip, self._path_key(path))

        now = time.monotonic()
        window_start = now - window_seconds
        timestamps = self._windows[bucket_key]

        # Purge timestamps outside the current window
        while timestamps and timestamps[0] < window_start:
            timestamps.popleft()

        if len(timestamps) >= max_requests:
            retry_after = int(window_seconds - (now - timestamps[0])) + 1
            return JSONResponse(
                status_code=429,
                content={
                    "detail": "Rate limit exceeded. Please slow down.",
                    "limit": max_requests,
                    "window_seconds": window_seconds,
                    "retry_after": retry_after,
                },
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(max_requests),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Window": str(window_seconds),
                },
            )

        timestamps.append(now)
        remaining = max_requests - len(timestamps)

        response = await call_next(request)

        # Inject informational rate-limit headers into every response
        response.headers["X-RateLimit-Limit"] = str(max_requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Window"] = str(window_seconds)

        return response
