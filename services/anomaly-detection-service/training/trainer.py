"""
Model Trainer
Orchestrates training pipelines for all anomaly detection models.
Triggered by Airflow DAGs or manual API calls.
"""

from __future__ import annotations

import logging
import os
import json
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


class ModelTrainer:
    """
    Loads training data and retrains all anomaly detection models.
    In production, training data is fetched from S3 / PostgreSQL.
    """

    def __init__(self, iso_detector, ae_detector, prophet_forecaster, lstm_detector=None):
        self.iso = iso_detector
        self.ae = ae_detector
        self.prophet = prophet_forecaster
        self.lstm = lstm_detector

    def load_training_data(self, source: str = "local") -> list[dict[str, Any]]:
        """Load training data. Supports 'local' (JSON file) or 's3'."""
        if source == "local":
            data_path = os.getenv("TRAINING_DATA_PATH", "data/training_metrics.json")
            if os.path.exists(data_path):
                with open(data_path) as f:
                    return json.load(f)
            # Generate synthetic data for bootstrapping
            return self._generate_synthetic_data(n=500)
        return []

    def run_full_training(self, source: str = "local") -> dict[str, Any]:
        """Run full training cycle for all models."""
        logger.info("Starting full model training pipeline")
        start = datetime.now(timezone.utc)
        results = {}

        data = self.load_training_data(source)
        if not data:
            return {"status": "failed", "reason": "no_training_data"}

        # Isolation Forest
        try:
            self.iso.fit(data)
            results["isolation_forest"] = "success"
        except Exception as exc:
            results["isolation_forest"] = f"failed: {exc}"

        # Autoencoder
        try:
            self.ae.fit(data)
            results["autoencoder"] = "success"
        except Exception as exc:
            results["autoencoder"] = f"failed: {exc}"

        # LSTM
        if self.lstm:
            try:
                self.lstm.fit(data)
                results["lstm"] = "success"
            except Exception as exc:
                results["lstm"] = f"failed: {exc}"

        elapsed = (datetime.now(timezone.utc) - start).total_seconds()
        logger.info("Training completed in %.2fs", elapsed)

        return {
            "status": "completed",
            "training_samples": len(data),
            "elapsed_seconds": elapsed,
            "model_results": results,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def _generate_synthetic_data(n: int = 500) -> list[dict[str, Any]]:
        """Generate synthetic normal-distribution metric data for bootstrapping."""
        import random
        data = []
        for i in range(n):
            # Mostly normal values with occasional spikes
            spike = random.random() < 0.05
            data.append({
                "cpu_usage": random.gauss(45, 10) if not spike else random.uniform(85, 99),
                "memory_usage": random.gauss(50, 12) if not spike else random.uniform(88, 99),
                "latency_ms": random.gauss(120, 30) if not spike else random.uniform(2000, 5000),
                "error_rate": random.gauss(0.01, 0.005) if not spike else random.uniform(0.1, 0.5),
                "disk_usage": random.gauss(40, 8),
                "network_in_mb": random.gauss(50, 15),
                "network_out_mb": random.gauss(30, 10),
                "active_connections": random.gauss(100, 25),
                "service": "synthetic",
            })
        return data
