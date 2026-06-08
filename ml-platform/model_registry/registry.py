"""
CloudGuardian AI - Model Registry
Tracks trained model versions, performance metrics, and deployment status.
In production: backed by MLflow or AWS SageMaker Model Registry.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


class ModelRegistry:
    """
    Simple model registry backed by a JSON file (dev) or S3 (production).
    Tracks: model name, version, metrics, artifact path, and status.
    """

    REGISTRY_FILE = os.getenv("MODEL_REGISTRY_PATH", "ml-platform/model_registry/registry.json")

    def __init__(self):
        self._registry: dict[str, list[dict]] = self._load()

    def _load(self) -> dict[str, list[dict]]:
        if os.path.exists(self.REGISTRY_FILE):
            try:
                with open(self.REGISTRY_FILE) as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def _save(self):
        os.makedirs(os.path.dirname(self.REGISTRY_FILE), exist_ok=True)
        with open(self.REGISTRY_FILE, "w") as f:
            json.dump(self._registry, f, indent=2, default=str)

    def register(
        self,
        model_name: str,
        version: str,
        metrics: dict[str, float],
        artifact_path: str,
        framework: str = "sklearn",
    ) -> dict[str, Any]:
        """Register a new model version."""
        entry = {
            "version": version,
            "metrics": metrics,
            "artifact_path": artifact_path,
            "framework": framework,
            "status": "staged",
            "registered_at": datetime.now(timezone.utc).isoformat(),
        }

        if model_name not in self._registry:
            self._registry[model_name] = []

        self._registry[model_name].append(entry)
        self._save()

        logger.info("Registered model %s v%s (metrics: %s)", model_name, version, metrics)
        return entry

    def promote(self, model_name: str, version: str) -> bool:
        """Promote a model version to production."""
        for entry in self._registry.get(model_name, []):
            if entry["version"] == version:
                # Demote current production model
                for e in self._registry[model_name]:
                    if e["status"] == "production":
                        e["status"] = "archived"

                entry["status"] = "production"
                entry["promoted_at"] = datetime.now(timezone.utc).isoformat()
                self._save()
                logger.info("Promoted %s v%s to production", model_name, version)
                return True
        return False

    def get_production_model(self, model_name: str) -> dict | None:
        """Get the current production model for a given model name."""
        for entry in self._registry.get(model_name, []):
            if entry.get("status") == "production":
                return entry
        # Fall back to latest staged
        entries = self._registry.get(model_name, [])
        return entries[-1] if entries else None

    def list_models(self) -> dict[str, list[dict]]:
        return self._registry

    def compare_versions(self, model_name: str, metric_key: str = "accuracy") -> list[dict]:
        """Compare all versions of a model by a metric."""
        versions = self._registry.get(model_name, [])
        return sorted(versions, key=lambda v: v.get("metrics", {}).get(metric_key, 0), reverse=True)
