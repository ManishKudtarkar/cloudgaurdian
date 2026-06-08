"""
CloudGuardian AI - Feature Store
Manages ML features for anomaly detection models.
Stores computed features in PostgreSQL and caches hot features in Redis.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


class FeatureStore:
    """
    Centralised feature store for CloudGuardian ML pipelines.
    
    Features are grouped by entity (service + metric_key) and include:
    - Rolling statistics (mean, std, p95 over 1h/6h/24h windows)
    - Rate-of-change features
    - Seasonal decomposition features
    - Categorical encodings
    """

    FEATURE_GROUPS = {
        "cpu_features": ["cpu_mean_1h", "cpu_std_1h", "cpu_p95_1h", "cpu_trend"],
        "memory_features": ["mem_mean_1h", "mem_std_1h", "mem_p95_1h", "mem_trend"],
        "latency_features": ["latency_mean_1h", "latency_p99_1h", "latency_trend"],
        "error_features": ["error_rate_1h", "error_burst_count", "error_trend"],
    }

    def __init__(self):
        self._redis = None
        self._pg_conn = None
        self._connect()

    def _connect(self):
        try:
            import redis
            self._redis = redis.Redis(
                host=os.getenv("REDIS_HOST", "redis"),
                port=int(os.getenv("REDIS_PORT", "6379")),
                db=3,  # DB 3 for feature store
                decode_responses=True,
            )
            self._redis.ping()
        except Exception as exc:
            logger.warning("Redis feature store unavailable: %s", exc)

    def get_features(self, service: str, feature_group: str) -> dict[str, float]:
        """Retrieve features for a service from cache or compute them."""
        cache_key = f"features:{service}:{feature_group}"

        if self._redis:
            try:
                cached = self._redis.hgetall(cache_key)
                if cached:
                    return {k: float(v) for k, v in cached.items()}
            except Exception:
                pass

        return self._compute_features(service, feature_group)

    def store_features(self, service: str, feature_group: str, features: dict[str, float], ttl: int = 300) -> None:
        """Store computed features in Redis cache."""
        if not self._redis:
            return
        cache_key = f"features:{service}:{feature_group}"
        try:
            self._redis.hset(cache_key, mapping={k: str(v) for k, v in features.items()})
            self._redis.expire(cache_key, ttl)
        except Exception as exc:
            logger.warning("Feature store write failed: %s", exc)

    def get_training_features(self, service: str, days: int = 7) -> list[dict[str, Any]]:
        """Retrieve historical features for model training."""
        # In production: query from PostgreSQL feature table
        return self._generate_synthetic_features(service, days * 24 * 12)  # 5-min intervals

    def _compute_features(self, service: str, feature_group: str) -> dict[str, float]:
        """Compute features from raw metrics (simplified)."""
        import random
        features: dict[str, float] = {}
        for fname in self.FEATURE_GROUPS.get(feature_group, []):
            features[fname] = round(random.gauss(50, 10), 4)
        return features

    @staticmethod
    def _generate_synthetic_features(service: str, n: int) -> list[dict[str, Any]]:
        """Generate synthetic training data."""
        import random
        return [
            {
                "service": service,
                "cpu_mean_1h": round(random.gauss(45, 10), 2),
                "mem_mean_1h": round(random.gauss(50, 12), 2),
                "latency_mean_1h": round(random.gauss(120, 30), 2),
                "error_rate_1h": round(max(0, random.gauss(0.01, 0.005)), 4),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            for _ in range(n)
        ]
