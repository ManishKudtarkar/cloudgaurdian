"""
Isolation Forest Detector
Used for detecting CPU spikes, memory spikes, and point anomalies.
"""

from __future__ import annotations

import logging
import numpy as np
from typing import Any

logger = logging.getLogger(__name__)

try:
    from sklearn.ensemble import IsolationForest as _IsolationForest
    _SKLEARN_AVAILABLE = True
except ImportError:
    _SKLEARN_AVAILABLE = False
    logger.warning("scikit-learn not installed; IsolationForestDetector will use heuristic fallback")


class IsolationForestDetector:
    """
    Wraps sklearn IsolationForest for infrastructure metric anomaly detection.
    Falls back to a simple z-score heuristic when sklearn is unavailable.
    """

    def __init__(self, contamination: float = 0.05, n_estimators: int = 100, random_state: int = 42):
        self.contamination = contamination
        self.n_estimators = n_estimators
        self.random_state = random_state
        self._model = None
        self._fitted = False
        self._history: list[list[float]] = []

        if _SKLEARN_AVAILABLE:
            self._model = _IsolationForest(
                contamination=contamination,
                n_estimators=n_estimators,
                random_state=random_state,
            )

    # ------------------------------------------------------------------
    def fit(self, data: list[dict[str, Any]]) -> None:
        """Train on a list of metric dicts.  Each dict must have numeric values."""
        if not data:
            logger.info("IsolationForestDetector: no training data provided, skipping fit")
            return

        X = self._extract_features(data)
        if X.size == 0:
            return

        if _SKLEARN_AVAILABLE and self._model is not None:
            self._model.fit(X)
            self._fitted = True
            logger.info("IsolationForestDetector trained on %d samples", len(X))
        else:
            # Store history for heuristic fallback
            self._history = X.tolist()
            self._fitted = True

    def predict(self, metric: dict[str, Any]) -> dict[str, Any]:
        """
        Returns:
            {
              "anomaly": bool,
              "score": float,          # higher = more anomalous (0-1)
              "model_used": "isolation_forest"
            }
        """
        features = self._metric_to_vector(metric)
        score = 0.0
        anomaly = False

        if _SKLEARN_AVAILABLE and self._fitted and self._model is not None:
            arr = np.array([features])
            raw_score = self._model.score_samples(arr)[0]        # negative; more negative = anomalous
            # Normalise to [0, 1] where 1 = very anomalous
            score = float(np.clip(-raw_score / 0.5, 0.0, 1.0))
            prediction = self._model.predict(arr)[0]             # -1 = anomaly, 1 = normal
            anomaly = prediction == -1
        else:
            # Heuristic: z-score on cpu_usage / memory_usage
            score = self._heuristic_score(metric)
            anomaly = score > 0.7

        return {
            "anomaly": anomaly,
            "score": round(score, 4),
            "model_used": "isolation_forest",
            "features": features,
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _metric_to_vector(metric: dict[str, Any]) -> list[float]:
        return [
            float(metric.get("cpu_usage") or 0.0),
            float(metric.get("memory_usage") or 0.0),
            float(metric.get("latency_ms") or 0.0),
            float(metric.get("error_rate") or 0.0),
            float(metric.get("disk_usage") or 0.0),
        ]

    def _extract_features(self, data: list[dict[str, Any]]) -> np.ndarray:
        return np.array([self._metric_to_vector(d) for d in data])

    def _heuristic_score(self, metric: dict[str, Any]) -> float:
        cpu = float(metric.get("cpu_usage") or 0.0)
        mem = float(metric.get("memory_usage") or 0.0)
        latency = float(metric.get("latency_ms") or 0.0)
        error_rate = float(metric.get("error_rate") or 0.0)

        score = 0.0
        if cpu > 90:
            score = max(score, (cpu - 90) / 10)
        if mem > 90:
            score = max(score, (mem - 90) / 10)
        if latency > 2000:
            score = max(score, min((latency - 2000) / 3000, 1.0))
        if error_rate > 0.1:
            score = max(score, min(error_rate * 5, 1.0))
        return min(score, 1.0)
