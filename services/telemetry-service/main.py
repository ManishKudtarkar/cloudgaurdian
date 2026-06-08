"""
CloudGuardian AI - Telemetry Service
Collects infrastructure telemetry from AWS, Kubernetes, Linux, and databases.
Publishes events to Kafka.
"""

import logging
import os
from contextlib import asynccontextmanager

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Histogram, make_asgi_app

from kafka_producer.producer import TelemetryProducer
from processors.metric_processor import MetricProcessor
from processors.log_processor import LogProcessor
from routers import metrics_router, logs_router, health_router

load_dotenv()

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("telemetry-service")

# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------
REQUEST_COUNT = Counter(
    "telemetry_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"],
)
REQUEST_LATENCY = Histogram(
    "telemetry_request_latency_seconds",
    "HTTP request latency",
    ["endpoint"],
)

# ---------------------------------------------------------------------------
# App state
# ---------------------------------------------------------------------------
_producer: TelemetryProducer | None = None
_metric_processor: MetricProcessor | None = None
_log_processor: LogProcessor | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown logic."""
    global _producer, _metric_processor, _log_processor

    kafka_bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    logger.info("Initialising Kafka producer at %s", kafka_bootstrap)
    _producer = TelemetryProducer(bootstrap_servers=kafka_bootstrap)

    _metric_processor = MetricProcessor()
    _log_processor = LogProcessor()

    # Attach shared objects to app state so routers can access them
    app.state.producer = _producer
    app.state.metric_processor = _metric_processor
    app.state.log_processor = _log_processor

    logger.info("Telemetry service started successfully")
    yield

    # Shutdown
    if _producer:
        logger.info("Closing Kafka producer…")
        _producer.close()
    logger.info("Telemetry service shut down cleanly")


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------
app = FastAPI(
    title="CloudGuardian AI – Telemetry Service",
    description=(
        "Collects infrastructure telemetry from AWS, Kubernetes, Linux, and "
        "databases, then publishes events to Kafka."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("ALLOWED_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Prometheus ASGI sub-app mounted at /metrics-prometheus (avoid clash with our
# /telemetry/metrics endpoint)
metrics_app = make_asgi_app()
app.mount("/metrics-prometheus", metrics_app)


# ---------------------------------------------------------------------------
# Request instrumentation middleware
# ---------------------------------------------------------------------------
@app.middleware("http")
async def instrument_requests(request: Request, call_next):
    import time

    start = time.perf_counter()
    response = await call_next(request)
    duration = time.perf_counter() - start

    REQUEST_COUNT.labels(
        method=request.method,
        endpoint=request.url.path,
        status=response.status_code,
    ).inc()
    REQUEST_LATENCY.labels(endpoint=request.url.path).observe(duration)
    return response


# ---------------------------------------------------------------------------
# Global exception handler
# ---------------------------------------------------------------------------
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception on %s: %s", request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "error": str(exc)},
    )


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(health_router.router, tags=["Health"])
app.include_router(
    metrics_router.router, prefix="/telemetry", tags=["Metrics"]
)
app.include_router(logs_router.router, prefix="/telemetry", tags=["Logs"])


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", 8001)),
        reload=os.getenv("RELOAD", "false").lower() == "true",
        log_level="info",
    )
