"""Metrics ingestion router — POST /telemetry/metrics."""

import logging
import os
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

logger = logging.getLogger("telemetry-service.metrics_router")

router = APIRouter()

METRICS_TOPIC = os.getenv("KAFKA_METRICS_TOPIC", "telemetry.metrics")


class MetricPayload(BaseModel):
    source: str = Field(..., description="Origin system: aws | kubernetes | linux | database")
    data: dict[str, Any] = Field(..., description="Raw metric data")
    environment: str = Field(default="production")
    region: str | None = Field(default=None)
    tags: dict[str, str] = Field(default_factory=dict)


class MetricResponse(BaseModel):
    status: str
    message: str
    metric_id: str
    topic: str


@router.post(
    "/metrics",
    response_model=MetricResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest infrastructure metrics",
)
async def ingest_metrics(payload: MetricPayload, request: Request) -> MetricResponse:
    """
    Accepts a metric payload, validates, normalises, enriches, then
    publishes to the Kafka metrics topic.
    """
    processor = request.app.state.metric_processor
    producer = request.app.state.producer

    try:
        # Normalise → enrich → validate
        normalised = processor.normalize_metric(payload.model_dump())
        enriched = processor.enrich_metric(normalised)
        valid, error = processor.validate_metric(enriched)
        if not valid:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Metric validation failed: {error}",
            )

        # Publish
        metric_id = enriched["metric_id"]
        producer.send_metric(METRICS_TOPIC, enriched)

        logger.info(
            "Metric published | id=%s source=%s topic=%s",
            metric_id,
            payload.source,
            METRICS_TOPIC,
        )
        return MetricResponse(
            status="accepted",
            message="Metric published to Kafka",
            metric_id=metric_id,
            topic=METRICS_TOPIC,
        )

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to process metric: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to process metric: {exc}",
        ) from exc
