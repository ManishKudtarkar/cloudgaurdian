"""
Autoencoder Anomaly Detector
Used for detecting complex multi-dimensional anomalies in infrastructure metrics.
Reconstruction error above a learned threshold signals an anomaly.
"""

from __future__ import annotations

import logging
import numpy as np
from typing import Any

logger = logging.getLogger(__name__)

try:
    import torch
    import torch.nn as nn
    _TORCH_AVAILABLE = True
except ImportError:
    _TORCH_AVAILABLE = False
    logger.warning("PyTorch not installed; AutoencoderDetector will use PCA-based fallback")


# ---------------------------------------------------------------------------
# PyTorch model definition (only used when torch is available)
# ---------------------------------------------------------------------------
if _TORCH_AVAILABLE:
    class _AE(nn.Module):
        def __init__(self, input_dim: int, latent_dim: int):
            super().__init__()
            self.encoder = nn.Sequential(
                nn.Linear(input_dim, 32),
                nn.ReLU(),
                nn.Linear(32, latent_dim),
            )
            self.decoder = nn.Sequential(
                nn.Linear(latent_dim, 32),
                nn.ReLU(),
                nn.Linear(32, input_dim),
            )

        def forward(self, x):
            return self.decoder(self.encoder(x))


class AutoencoderDetector:
    """
    Autoencoder-based anomaly detector.
    Computes reconstruction error; high error = anomaly.
    """

    INPUT_DIM = 8
    LATENT_DIM = 4
    THRESHOLD = 0.15    # reconstruction error threshold

    def __init__(self):
        self._model = None
        self._fitted = False
        self._threshold = self.THRESHOLD
        self._mean = np.zeros(self.INPUT_DIM)
        self._std = np.ones(self.INPUT_DIM)

        if _TORCH_AVAILABLE:
            self._model = _AE(self.INPUT_DIM, self.LATENT_DIM)

    def fit(self, data: list[dict[str, Any]], epochs: int = 50, lr: float = 1e-3) -> None:
        if not data:
            logger.info("AutoencoderDetector: no training data, skipping fit")
            return

        X = self._extract_features(data)
        if X.shape[0] < 10:
            return

        # Normalise
        self._mean = X.mean(axis=0)
        self._std = X.std(axis=0) + 1e-9
        X_norm = (X - self._mean) / self._std

        if _TORCH_AVAILABLE and self._model is not None:
            self._torch_fit(X_norm, epochs, lr)
        else:
            # PCA fallback: store covariance for Mahalanobis distance
            self._cov = np.cov(X_norm.T)
            self._cov_inv = np.linalg.pinv(self._cov)
            self._fitted = True

    def _torch_fit(self, X_norm: np.ndarray, epochs: int, lr: float) -> None:
        import torch
        import torch.nn as nn

        tensor = torch.FloatTensor(X_norm)
        optimiser = torch.optim.Adam(self._model.parameters(), lr=lr)
        criterion = nn.MSELoss()

        self._model.train()
        for _ in range(epochs):
            optimiser.zero_grad()
            output = self._model(tensor)
            loss = criterion(output, tensor)
            loss.backward()
            optimiser.step()

        # Compute threshold as 95th percentile of training reconstruction errors
        self._model.eval()
        with torch.no_grad():
            recon = self._model(tensor).numpy()
        errors = np.mean((X_norm - recon) ** 2, axis=1)
        self._threshold = float(np.percentile(errors, 95))
        self._fitted = True
        logger.info("Autoencoder trained; threshold=%.4f", self._threshold)

    def predict(self, metric: dict[str, Any]) -> dict[str, Any]:
        features = np.array(self._extract_features([metric])[0])
        features_norm = (features - self._mean) / self._std

        if _TORCH_AVAILABLE and self._fitted and self._model is not None:
            import torch
            self._model.eval()
            with torch.no_grad():
                tensor = torch.FloatTensor([features_norm])
                recon = self._model(tensor).numpy()[0]
            error = float(np.mean((features_norm - recon) ** 2))
        elif self._fitted:
            # Mahalanobis distance as proxy
            diff = features_norm - self._mean
            error = float(diff @ self._cov_inv @ diff)
            error = min(error / 10.0, 1.0)
        else:
            error = self._heuristic_error(metric)

        anomaly = error > self._threshold
        score = min(error / (self._threshold + 1e-9), 1.0)

        return {
            "anomaly": anomaly,
            "score": round(score, 4),
            "reconstruction_error": round(error, 6),
            "threshold": round(self._threshold, 6),
            "model_used": "autoencoder",
        }

    # ------------------------------------------------------------------
    @staticmethod
    def _extract_features(data: list[dict[str, Any]]) -> np.ndarray:
        def to_vec(d):
            return [
                float(d.get("cpu_usage") or 0),
                float(d.get("memory_usage") or 0),
                float(d.get("latency_ms") or 0),
                float(d.get("error_rate") or 0),
                float(d.get("disk_usage") or 0),
                float(d.get("network_in_mb") or 0),
                float(d.get("network_out_mb") or 0),
                float(d.get("active_connections") or 0),
            ]
        return np.array([to_vec(d) for d in data])

    @staticmethod
    def _heuristic_error(metric: dict[str, Any]) -> float:
        cpu = float(metric.get("cpu_usage") or 0)
        mem = float(metric.get("memory_usage") or 0)
        lat = float(metric.get("latency_ms") or 0)
        err = float(metric.get("error_rate") or 0)
        score = max(
            (cpu - 80) / 20 if cpu > 80 else 0,
            (mem - 80) / 20 if mem > 80 else 0,
            (lat - 1000) / 2000 if lat > 1000 else 0,
            err * 3,
        )
        return min(max(score, 0.0), 1.0)
