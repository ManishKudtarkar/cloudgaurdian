"""Logs ingestion router — POST /telemetry/logs."""

import logging
import os
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

logger = logging.getLogger("telemetry-service.logs_router")

router = APIRouter()

LOGS_TOPIC = os.getenv("KAFKA_LOGS_TOPIC", "telemetry.logs")


class LogPayload(BaseModel):
    source: str = Field(..., description="Origin system or service name")
    raw_log: str | dict[str, Any] = Field(..., description="Raw log string or structured dict")
    environment: str = Field(default="production")
    host: str | None = Field(default=None)
    tags: dict[str, str] = Field(default_factory=dict)


class LogResponse(BaseModel):
    status: str
    message: str
    log_id: str
    severity: str
    topic: str


@router.post(
    "/logs",
    response_model=LogResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest infrastructure logs",
)
async def ingest_logs(payload: LogPayload, request: Request) -> LogResponse:
    """
    Accepts a log payload, parses, classifies severity, extracts metadata,
    then publishes to the Kafka logs topic.
    """
    processor = request.app.state.log_processor
    producer = request.app.state.producer

    try:
        parsed = processor.parse_log(payload.model_dump())
        severity = processor.classify_severity(parsed)
        metadata = processor.extract_metadata(parsed)

        enriched_log = {
            **parsed,
            "severity": severity,
            "metadata": metadata,
            "environment": payload.environment,
            "host": payload.host,
            "tags": payload.tags,
        }

        log_id = enriched_log["log_id"]
        producer.send_log(enriched_log)

        logger.info(
            "Log published | id=%s severity=%s source=%s topic=%s",
            log_id,
            severity,
            payload.source,
            LOGS_TOPIC,
        )
        return LogResponse(
            status="accepted",
            message="Log published to Kafka",
            log_id=log_id,
            severity=severity,
            topic=LOGS_TOPIC,
        )

    except Exception as exc:
        logger.exception("Failed to process log: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to process log: {exc}",
        ) from exc
