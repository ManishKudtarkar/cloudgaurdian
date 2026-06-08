"""
CloudGuardian AI - Anomaly Detection Service
Runs ML models (Isolation Forest, Autoencoder, Prophet, LSTM) to detect
abnormal infrastructure behaviour and emit incident candidates.
"""

import logging
import threading
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI
from pydantic import BaseModel, Field

from models.isolation_forest.detector import IsolationForestDetector
from models.prophet.forecaster import ProphetForecaster
from models.autoencoder.detector import AutoencoderDetector
from inference.inference_engine import InferenceEngine

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Shared model instances
iso_detector = IsolationForestDetector()
prophet_forecaster = ProphetForecaster()
ae_detector = AutoencoderDetector()
engine = InferenceEngine(iso_detector, ae_detector, prophet_forecaster)

_anomaly_store: list[dict] = []
_store_lock = threading.Lock()


def _kafka_consumer_thread():
    """Consume metrics-topic and run anomaly detection."""
    try:
        from kafka import KafkaConsumer
        import json, os

        bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
        consumer = KafkaConsumer(
            "metrics-topic",
            bootstrap_servers=bootstrap,
            value_deserializer=lambda m: json.loads(m.decode("utf-8")),
            group_id="anomaly-detection-group",
            auto_offset_reset="latest",
        )
        logger.info("Anomaly detection Kafka consumer started")
        for msg in consumer:
            result = engine.detect(msg.value)
            if result.get("anomaly"):
                with _store_lock:
                    _anomaly_store.append(result)
                    if len(_anomaly_store) > 10_000:
                        _anomaly_store.pop(0)
    except Exception as exc:
        logger.warning("Kafka unavailable for anomaly detection: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    t = threading.Thread(target=_kafka_consumer_thread, daemon=True)
    t.start()
    logger.info("Anomaly Detection Service started")
    yield


app = FastAPI(title="CloudGuardian Anomaly Detection Service", version="1.0.0", lifespan=lifespan)


# ---------- Schemas ----------

class MetricPayload(BaseModel):
    service: str
    cpu_usage: Optional[float] = None
    memory_usage: Optional[float] = None
    latency_ms: Optional[float] = None
    error_rate: Optional[float] = None
    timestamp: Optional[str] = None


class AnomalyResult(BaseModel):
    service: str
    anomaly: bool
    score: float
    model_used: str
    details: dict


# ---------- Endpoints ----------

@app.post("/anomaly/detect", response_model=AnomalyResult, tags=["Anomaly"])
async def detect_anomaly(payload: MetricPayload):
    result = engine.detect(payload.model_dump())
    return AnomalyResult(**result)


@app.get("/anomaly/recent", tags=["Anomaly"])
async def get_recent_anomalies(limit: int = 50):
    with _store_lock:
        data = list(_anomaly_store[-limit:])
    return {"anomalies": data, "total": len(_anomaly_store)}


@app.post("/anomaly/train", tags=["Training"])
async def trigger_training():
    """Trigger model retraining on stored data."""
    try:
        iso_detector.fit([])   # In production: pass real dataset
        ae_detector.fit([])
        return {"message": "Training triggered", "status": "queued"}
    except Exception as exc:
        return {"message": str(exc), "status": "failed"}


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "healthy", "service": "anomaly-detection-service", "anomalies_detected": len(_anomaly_store)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8003, reload=True)
