"""
Prophet Forecaster
Used for trend forecasting and seasonal anomaly detection.
Detects when a metric deviates significantly from its forecasted value.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

try:
    from prophet import Prophet as _Prophet  # type: ignore
    import pandas as pd
    _PROPHET_AVAILABLE = True
except ImportError:
    _PROPHET_AVAILABLE = False
    logger.warning("prophet not installed; ProphetForecaster will use linear extrapolation fallback")


class ProphetForecaster:
    """
    Wraps Facebook Prophet for time-series anomaly detection.
    Maintains a rolling window of historical observations per metric key.
    """

    WINDOW_SIZE = 500    # observations kept per metric
    DEVIATION_THRESHOLD = 2.5   # standard deviations to flag anomaly

    def __init__(self):
        self._models: dict[str, Any] = {}          # metric_key -> fitted Prophet model
        self._history: dict[str, list[dict]] = {}  # metric_key -> [{ds, y}]

    def add_observation(self, metric_key: str, timestamp: str, value: float) -> None:
        """Record a new observation for a metric time series."""
        if metric_key not in self._history:
            self._history[metric_key] = []

        self._history[metric_key].append({
            "ds": timestamp or datetime.now(timezone.utc).isoformat(),
            "y": value,
        })

        # Trim to window
        if len(self._history[metric_key]) > self.WINDOW_SIZE:
            self._history[metric_key] = self._history[metric_key][-self.WINDOW_SIZE:]

    def fit(self, metric_key: str) -> bool:
        """Fit a Prophet model on the stored history for a metric key."""
        history = self._history.get(metric_key, [])
        if len(history) < 30:
            return False

        if not _PROPHET_AVAILABLE:
            return False

        try:
            import pandas as pd
            df = pd.DataFrame(history)
            df["ds"] = pd.to_datetime(df["ds"], utc=True).dt.tz_localize(None)
            model = _Prophet(
                changepoint_prior_scale=0.05,
                seasonality_mode="additive",
                daily_seasonality=True,
                weekly_seasonality=False,
            )
            model.fit(df)
            self._models[metric_key] = (model, df["y"].std())
            return True
        except Exception as exc:
            logger.warning("Prophet fit failed for %s: %s", metric_key, exc)
            return False

    def predict(self, metric_key: str, value: float, timestamp: str | None = None) -> dict[str, Any]:
        """
        Predict whether the given value is an anomaly for the metric key.
        Records the observation first, then evaluates against forecast.
        """
        ts = timestamp or datetime.now(timezone.utc).isoformat()
        self.add_observation(metric_key, ts, value)

        # Try to fit if not yet fitted
        if metric_key not in self._models:
            self.fit(metric_key)

        if metric_key in self._models and _PROPHET_AVAILABLE:
            return self._prophet_predict(metric_key, value, ts)

        return self._heuristic_predict(metric_key, value)

    def _prophet_predict(self, metric_key: str, value: float, ts: str) -> dict[str, Any]:
        import pandas as pd
        model, std = self._models[metric_key]
        future = pd.DataFrame({"ds": [pd.Timestamp(ts).tz_localize(None)]})
        forecast = model.predict(future)
        yhat = float(forecast["yhat"].iloc[0])
        yhat_lower = float(forecast["yhat_lower"].iloc[0])
        yhat_upper = float(forecast["yhat_upper"].iloc[0])

        deviation = abs(value - yhat) / (std + 1e-9)
        anomaly = value < yhat_lower or value > yhat_upper
        score = min(deviation / self.DEVIATION_THRESHOLD, 1.0)

        return {
            "anomaly": anomaly,
            "score": round(score, 4),
            "model_used": "prophet",
            "forecasted_value": round(yhat, 4),
            "actual_value": round(value, 4),
            "deviation_sigma": round(deviation, 4),
        }

    def _heuristic_predict(self, metric_key: str, value: float) -> dict[str, Any]:
        history = self._history.get(metric_key, [])
        if len(history) < 5:
            return {"anomaly": False, "score": 0.0, "model_used": "prophet_fallback"}

        values = [h["y"] for h in history[:-1]]
        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        std = variance ** 0.5 or 1.0

        deviation = abs(value - mean) / std
        anomaly = deviation > self.DEVIATION_THRESHOLD
        score = min(deviation / self.DEVIATION_THRESHOLD, 1.0)

        return {
            "anomaly": anomaly,
            "score": round(score, 4),
            "model_used": "prophet_fallback",
            "mean": round(mean, 4),
            "std": round(std, 4),
            "actual_value": round(value, 4),
        }
