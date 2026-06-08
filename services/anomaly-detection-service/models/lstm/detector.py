"""
LSTM Anomaly Detector
Used for sequential pattern analysis — detects anomalies in time-ordered metric streams.
"""

from __future__ import annotations

import logging
from collections import deque
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

try:
    import torch
    import torch.nn as nn
    _TORCH_AVAILABLE = True
except ImportError:
    _TORCH_AVAILABLE = False
    logger.warning("PyTorch not available; LSTMDetector will use moving-average fallback")


if _TORCH_AVAILABLE:
    class _LSTMModel(nn.Module):
        def __init__(self, input_size: int, hidden_size: int, num_layers: int):
            super().__init__()
            self.lstm = nn.LSTM(input_size, hidden_size, num_layers, batch_first=True)
            self.fc = nn.Linear(hidden_size, input_size)

        def forward(self, x):
            out, _ = self.lstm(x)
            return self.fc(out[:, -1, :])


class LSTMDetector:
    """
    Predicts the next metric value from a sequence; high prediction error = anomaly.
    """

    SEQ_LEN = 20
    INPUT_SIZE = 5
    HIDDEN_SIZE = 32
    NUM_LAYERS = 2

    def __init__(self):
        self._model = None
        self._fitted = False
        self._threshold = 0.2
        self._sequences: dict[str, deque] = {}

        if _TORCH_AVAILABLE:
            self._model = _LSTMModel(self.INPUT_SIZE, self.HIDDEN_SIZE, self.NUM_LAYERS)

    def _get_sequence(self, service: str) -> deque:
        if service not in self._sequences:
            self._sequences[service] = deque(maxlen=self.SEQ_LEN + 1)
        return self._sequences[service]

    def _metric_to_vec(self, metric: dict) -> list[float]:
        return [
            float(metric.get("cpu_usage") or 0),
            float(metric.get("memory_usage") or 0),
            float(metric.get("latency_ms") or 0),
            float(metric.get("error_rate") or 0),
            float(metric.get("disk_usage") or 0),
        ]

    def fit(self, data: list[dict[str, Any]], epochs: int = 30) -> None:
        if not data or not _TORCH_AVAILABLE:
            return

        import torch
        import torch.nn as nn

        sequences = [self._metric_to_vec(d) for d in data]
        if len(sequences) < self.SEQ_LEN + 1:
            return

        X, y = [], []
        for i in range(len(sequences) - self.SEQ_LEN):
            X.append(sequences[i:i + self.SEQ_LEN])
            y.append(sequences[i + self.SEQ_LEN])

        X_t = torch.FloatTensor(X)
        y_t = torch.FloatTensor(y)

        optimiser = torch.optim.Adam(self._model.parameters(), lr=1e-3)
        criterion = nn.MSELoss()

        self._model.train()
        for _ in range(epochs):
            optimiser.zero_grad()
            output = self._model(X_t)
            loss = criterion(output, y_t)
            loss.backward()
            optimiser.step()

        # Compute threshold
        self._model.eval()
        with torch.no_grad():
            preds = self._model(X_t).numpy()
        errors = np.mean((np.array(y) - preds) ** 2, axis=1)
        self._threshold = float(np.percentile(errors, 95))
        self._fitted = True

    def predict(self, metric: dict[str, Any]) -> dict[str, Any]:
        service = metric.get("service", "default")
        vec = self._metric_to_vec(metric)
        seq = self._get_sequence(service)
        seq.append(vec)

        if len(seq) < self.SEQ_LEN:
            return {"anomaly": False, "score": 0.0, "model_used": "lstm", "reason": "insufficient_history"}

        if _TORCH_AVAILABLE and self._fitted and self._model is not None:
            import torch
            self._model.eval()
            x = torch.FloatTensor([list(seq)[-self.SEQ_LEN:]])
            with torch.no_grad():
                pred = self._model(x).numpy()[0]
            error = float(np.mean((np.array(vec) - pred) ** 2))
            anomaly = error > self._threshold
            score = min(error / (self._threshold + 1e-9), 1.0)
        else:
            # Moving average fallback
            history = list(seq)[:-1]
            mean = np.mean(history, axis=0)
            error = float(np.mean((np.array(vec) - mean) ** 2))
            anomaly = error > 500
            score = min(error / 1000, 1.0)

        return {
            "anomaly": anomaly,
            "score": round(score, 4),
            "model_used": "lstm",
            "prediction_error": round(error, 6),
        }
