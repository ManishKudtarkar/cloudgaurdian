"""
Cache Flusher
Flushes Redis cache for a given service namespace.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

try:
    import redis as redis_lib
    _REDIS_AVAILABLE = True
except ImportError:
    _REDIS_AVAILABLE = False


class CacheFlusher:
    def __init__(self):
        self._redis = None
        if _REDIS_AVAILABLE:
            try:
                self._redis = redis_lib.Redis(
                    host=os.getenv("REDIS_HOST", "redis"),
                    port=int(os.getenv("REDIS_PORT", "6379")),
                    password=os.getenv("REDIS_PASSWORD"),
                    decode_responses=True,
                    socket_connect_timeout=3,
                )
                self._redis.ping()
            except Exception as exc:
                logger.warning("Redis not reachable: %s", exc)
                self._redis = None

    async def flush(self, service: str, params: dict) -> dict:
        """
        Flush Redis keys for a service.
        params may include: pattern (str), flush_all (bool)
        """
        execution_id = f"EXEC-{uuid.uuid4().hex[:8].upper()}"
        now = datetime.now(timezone.utc).isoformat()
        flush_all = params.get("flush_all", False)
        pattern = params.get("pattern", f"{service}:*")

        keys_deleted = 0

        if self._redis:
            try:
                if flush_all:
                    self._redis.flushdb()
                    keys_deleted = -1  # indicates full flush
                else:
                    keys = self._redis.keys(pattern)
                    if keys:
                        keys_deleted = self._redis.delete(*keys)
            except Exception as exc:
                logger.error("Cache flush failed: %s", exc)

        return {
            "status": "executed",
            "execution_id": execution_id,
            "action": "flush_cache",
            "service": service,
            "pattern": pattern,
            "keys_deleted": keys_deleted,
            "simulated": self._redis is None,
            "executed_at": now,
        }
