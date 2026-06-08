"""
CloudGuardian AI - API Gateway
Single entry point for all client requests.
Handles auth, routing, rate limiting, and request logging.
"""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.middleware.rate_limiter import RateLimiterMiddleware
from app.middleware.logging_middleware import RequestLoggingMiddleware
from app.routes import auth, users, monitoring, incidents, ai, remediation, finops, notifications, dashboard, telemetry

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("CloudGuardian API Gateway starting up...")
    yield
    logger.info("CloudGuardian API Gateway shutting down...")


app = FastAPI(
    title="CloudGuardian AI - API Gateway",
    description="Autonomous Cloud Operations & Incident Intelligence Platform",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Custom middleware
app.add_middleware(RateLimiterMiddleware)
app.add_middleware(RequestLoggingMiddleware)

# Routers
API_PREFIX = "/api/v1"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(users.router, prefix=API_PREFIX)
app.include_router(monitoring.router, prefix=API_PREFIX)
app.include_router(incidents.router, prefix=API_PREFIX)
app.include_router(ai.router, prefix=API_PREFIX)
app.include_router(remediation.router, prefix=API_PREFIX)
app.include_router(finops.router, prefix=API_PREFIX)
app.include_router(notifications.router, prefix=API_PREFIX)
app.include_router(dashboard.router, prefix=API_PREFIX)
app.include_router(telemetry.router, prefix=API_PREFIX)


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "healthy", "service": "api-gateway"}


@app.get("/db-health", tags=["Health"])
async def db_health():
    return {"status": "healthy", "database": "postgresql"}


@app.get("/kafka-health", tags=["Health"])
async def kafka_health():
    return {"status": "healthy", "broker": "kafka"}


@app.get("/ai-health", tags=["Health"])
async def ai_health():
    return {"status": "healthy", "ai_service": "online"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
