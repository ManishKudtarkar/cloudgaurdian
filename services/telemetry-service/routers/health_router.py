"""Health-check router."""

import platform
import time
from datetime import datetime, timezone

import psutil
from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter()

_START_TIME = time.time()


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    uptime_seconds: float
    timestamp: str
    system: dict


@router.get("/health", response_model=HealthResponse, summary="Health check")
async def health_check(request: Request) -> HealthResponse:
    """Returns service liveness and basic system stats."""
    uptime = time.time() - _START_TIME
    cpu_pct = psutil.cpu_percent(interval=None)
    mem = psutil.virtual_memory()

    kafka_ok = False
    try:
        producer = getattr(request.app.state, "producer", None)
        kafka_ok = producer is not None and producer.is_connected()
    except Exception:
        kafka_ok = False

    return HealthResponse(
        status="healthy" if kafka_ok else "degraded",
        service="telemetry-service",
        version="1.0.0",
        uptime_seconds=round(uptime, 2),
        timestamp=datetime.now(timezone.utc).isoformat(),
        system={
            "platform": platform.system(),
            "python_version": platform.python_version(),
            "cpu_percent": cpu_pct,
            "memory_used_mb": round(mem.used / 1024 / 1024, 2),
            "memory_total_mb": round(mem.total / 1024 / 1024, 2),
            "kafka_connected": kafka_ok,
        },
    )
