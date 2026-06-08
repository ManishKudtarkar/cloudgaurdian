"""
Inference Engine
Orchestrates all anomaly detection models and fuses their results into
a single incident-candidate verdict.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


class InferenceEngine:
    """
    Runs multiple models in sequence and applies ensemble voting.
    Emits an enriched anomaly result with contributing model details.
    """

    # Confidence weights for each model
    WEIGHTS = {
        "isolation_forest": 0.4,
        "autoencoder": 0.35,
        "prophet": 0.25,
    }

    def __init__(self, iso_detector, ae_detector, prophet_forecaster):
        self.iso = iso_detector
        self.ae = ae_detector
        self.prophet = prophet_forecaster

    def detect(self, metric: dict[str, Any]) -> dict[str, Any]:
        """
        Run all models on a metric dict and return a fused result.
        """
        service = metric.get("service", "unknown")
        results = {}

        # --- Isolation Forest ---
        try:
            results["isolation_forest"] = self.iso.predict(metric)
        except Exception as exc:
            logger.warning("IsolationForest failed: %s", exc)
            results["isolation_forest"] = {"anomaly": False, "score": 0.0, "model_used": "isolation_forest"}

        # --- Autoencoder ---
        try:
            results["autoencoder"] = self.ae.predict(metric)
        except Exception as exc:
            logger.warning("Autoencoder failed: %s", exc)
            results["autoencoder"] = {"anomaly": False, "score": 0.0, "model_used": "autoencoder"}

        # --- Prophet (per-metric-key per service) ---
        for metric_key in ("cpu_usage", "memory_usage", "latency_ms"):
            val = metric.get(metric_key)
            if val is not None:
                try:
                    key = f"{service}.{metric_key}"
                    p_result = self.prophet.predict(key, float(val), metric.get("timestamp"))
                    # Take the most anomalous prophet signal
                    if p_result.get("score", 0) > results.get("prophet", {}).get("score", 0):
                        results["prophet"] = p_result
                except Exception as exc:
                    logger.warning("Prophet failed for %s: %s", metric_key, exc)

        if "prophet" not in results:
            results["prophet"] = {"anomaly": False, "score": 0.0, "model_used": "prophet"}

        # --- Ensemble fusion ---
        ensemble_score = sum(
            self.WEIGHTS.get(name, 0.33) * r.get("score", 0.0)
            for name, r in results.items()
        )
        # Majority vote for anomaly flag
        votes = sum(1 for r in results.values() if r.get("anomaly"))
        anomaly = votes >= 2 or ensemble_score > 0.65

        return {
            "service": service,
            "anomaly": anomaly,
            "score": round(ensemble_score, 4),
            "model_used": "ensemble",
            "votes": votes,
            "model_results": results,
            "metric": metric,
            "detected_at": datetime.now(timezone.utc).isoformat(),
            "severity": _score_to_severity(ensemble_score),
        }


def _score_to_severity(score: float) -> str:
    if score >= 0.85:
        return "critical"
    if score >= 0.65:
        return "high"
    if score >= 0.40:
        return "medium"
    return "low"
