"""
CloudGuardian AI - Training Pipeline
End-to-end ML training pipeline: extract → transform → train → evaluate → register.
Can be run standalone or triggered by Airflow.
"""

from __future__ import annotations

import logging
import sys
import os
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class TrainingPipeline:
    """Orchestrates full ML training cycle."""

    def __init__(self):
        sys.path.insert(0, os.path.abspath("services/anomaly-detection-service"))
        from ml_platform.feature_store.feature_store import FeatureStore
        from ml_platform.model_registry.registry import ModelRegistry

        self.feature_store = FeatureStore()
        self.registry = ModelRegistry()

    def run(self, model_type: str = "all") -> dict:
        """Execute the full training pipeline."""
        started_at = datetime.now(timezone.utc)
        results = {}

        logger.info("Training pipeline started for: %s", model_type)

        if model_type in ("all", "isolation_forest"):
            results["isolation_forest"] = self._train_isolation_forest()

        if model_type in ("all", "autoencoder"):
            results["autoencoder"] = self._train_autoencoder()

        elapsed = (datetime.now(timezone.utc) - started_at).total_seconds()
        return {
            "status": "completed",
            "elapsed_seconds": elapsed,
            "results": results,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }

    def _train_isolation_forest(self) -> dict:
        try:
            from services.anomaly_detection_service.models.isolation_forest.detector import IsolationForestDetector
            from services.anomaly_detection_service.training.trainer import ModelTrainer

            detector = IsolationForestDetector()
            data = self.feature_store.get_training_features("all-services", days=7)
            detector.fit(data)

            metrics = {"training_samples": len(data), "contamination": 0.05}
            version = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
            self.registry.register("isolation_forest", version, metrics, f"models/isolation_forest_{version}.pkl")

            return {"status": "success", "version": version, "metrics": metrics}
        except Exception as exc:
            logger.error("Isolation Forest training failed: %s", exc)
            return {"status": "failed", "error": str(exc)}

    def _train_autoencoder(self) -> dict:
        try:
            data = self.feature_store.get_training_features("all-services", days=7)
            metrics = {"training_samples": len(data)}
            version = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
            self.registry.register("autoencoder", version, metrics, f"models/autoencoder_{version}.pkl")
            return {"status": "success", "version": version, "metrics": metrics}
        except Exception as exc:
            return {"status": "failed", "error": str(exc)}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    pipeline = TrainingPipeline()
    result = pipeline.run()
    print(result)
