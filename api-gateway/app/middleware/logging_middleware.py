"""
Structured request/response logging middleware for CloudGuardian AI.

Logs:
  - Unique request ID (UUID4 injected as X-Request-ID header)
  - Method, path, query string
  - Response status code
  - Total processing time (ms)
  - Client IP
"""

import logging
import time
import uuid
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("cloudguardian.access")


class LoggingMiddleware(BaseHTTPMiddleware):
    """
    Attaches a unique X-Request-ID to every request/response and emits a
    structured access log entry on completion.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Generate or propagate a request ID
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        start_time = time.perf_counter()

        # Make the request ID accessible to downstream handlers via request.state
        request.state.request_id = request_id

        # Capture client identity
        forwarded_for = request.headers.get("X-Forwarded-For")
        client_ip = (
            forwarded_for.split(",")[0].strip()
            if forwarded_for
            else (request.client.host if request.client else "unknown")
        )

        logger.info(
            "request_received",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "query": str(request.url.query),
                "client_ip": client_ip,
                "user_agent": request.headers.get("User-Agent", ""),
            },
        )

        try:
            response: Response = await call_next(request)
        except Exception as exc:  # noqa: BLE001
            elapsed_ms = (time.perf_counter() - start_time) * 1_000
            logger.error(
                "request_failed",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "client_ip": client_ip,
                    "elapsed_ms": round(elapsed_ms, 2),
                    "error": str(exc),
                },
            )
            raise

        elapsed_ms = (time.perf_counter() - start_time) * 1_000

        logger.info(
            "request_completed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "client_ip": client_ip,
                "elapsed_ms": round(elapsed_ms, 2),
            },
        )

        # Propagate the request ID back to the caller
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time"] = f"{elapsed_ms:.2f}ms"

        return response


def configure_logging(level: str = "INFO") -> None:
    """
    Configure the root logger with a structured JSON-like format.
    Call this once at application startup.
    """
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format=(
            '{"time": "%(asctime)s", "level": "%(levelname)s", '
            '"logger": "%(name)s", "message": "%(message)s"}'
        ),
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    # Quieten noisy third-party loggers
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
