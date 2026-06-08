"""
Database Collector
Collects PostgreSQL and Redis performance metrics.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class DatabaseCollector:
    def __init__(self):
        self._pg_conn = None
        self._redis_client = None
        self._pg_available = False
        self._redis_available = False
        self._connect()

    def _connect(self) -> None:
        # PostgreSQL
        try:
            import psycopg2
            self._pg_conn = psycopg2.connect(
                host=os.getenv("POSTGRES_HOST", "postgres"),
                port=os.getenv("POSTGRES_PORT", "5432"),
                database=os.getenv("POSTGRES_DB", "cloudguardian"),
                user=os.getenv("POSTGRES_USER", "cloudguardian"),
                password=os.getenv("POSTGRES_PASSWORD"),
                connect_timeout=5,
            )
            self._pg_available = True
        except Exception as exc:
            logger.warning("PostgreSQL connection failed: %s", exc)

        # Redis
        try:
            import redis
            self._redis_client = redis.Redis(
                host=os.getenv("REDIS_HOST", "redis"),
                port=int(os.getenv("REDIS_PORT", "6379")),
                socket_connect_timeout=3,
            )
            self._redis_client.ping()
            self._redis_available = True
        except Exception as exc:
            logger.warning("Redis connection failed: %s", exc)

    def collect_postgres_metrics(self) -> dict:
        """Collect PostgreSQL performance metrics."""
        if not self._pg_available:
            return self._simulated_pg_metrics()

        try:
            with self._pg_conn.cursor() as cur:
                # Connection count
                cur.execute("SELECT count(*) FROM pg_stat_activity WHERE state = 'active'")
                active_connections = cur.fetchone()[0]

                # DB size
                cur.execute("SELECT pg_database_size(current_database())")
                db_size_bytes = cur.fetchone()[0]

                # Cache hit ratio
                cur.execute("""
                    SELECT
                        round(100.0 * sum(blks_hit) / nullif(sum(blks_hit) + sum(blks_read), 0), 2)
                    FROM pg_stat_database
                """)
                cache_hit_ratio = float(cur.fetchone()[0] or 0)

                # Slow queries
                cur.execute("""
                    SELECT count(*) FROM pg_stat_activity
                    WHERE state = 'active'
                      AND query_start < NOW() - INTERVAL '30 seconds'
                """)
                slow_queries = cur.fetchone()[0]

            return {
                "service": "postgres",
                "active_connections": active_connections,
                "db_size_bytes": db_size_bytes,
                "cache_hit_ratio": cache_hit_ratio,
                "slow_queries": slow_queries,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as exc:
            logger.warning("PG metrics collection failed: %s", exc)
            self._pg_available = False
            return self._simulated_pg_metrics()

    def collect_redis_metrics(self) -> dict:
        """Collect Redis performance metrics."""
        if not self._redis_available:
            return self._simulated_redis_metrics()

        try:
            info = self._redis_client.info()
            return {
                "service": "redis",
                "used_memory_mb": round(info.get("used_memory", 0) / 1024 / 1024, 2),
                "connected_clients": info.get("connected_clients", 0),
                "commands_per_second": info.get("instantaneous_ops_per_sec", 0),
                "keyspace_hits": info.get("keyspace_hits", 0),
                "keyspace_misses": info.get("keyspace_misses", 0),
                "hit_rate": self._calculate_hit_rate(info),
                "evicted_keys": info.get("evicted_keys", 0),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as exc:
            logger.warning("Redis metrics collection failed: %s", exc)
            self._redis_available = False
            return self._simulated_redis_metrics()

    @staticmethod
    def _calculate_hit_rate(info: dict) -> float:
        hits = info.get("keyspace_hits", 0)
        misses = info.get("keyspace_misses", 0)
        total = hits + misses
        return round(hits / total * 100, 2) if total > 0 else 0.0

    @staticmethod
    def _simulated_pg_metrics() -> dict:
        import random
        return {
            "service": "postgres",
            "active_connections": random.randint(5, 50),
            "db_size_bytes": random.randint(100_000_000, 500_000_000),
            "cache_hit_ratio": round(random.uniform(90, 99), 2),
            "slow_queries": random.randint(0, 3),
            "simulated": True,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def _simulated_redis_metrics() -> dict:
        import random
        return {
            "service": "redis",
            "used_memory_mb": round(random.uniform(50, 200), 2),
            "connected_clients": random.randint(10, 80),
            "commands_per_second": random.randint(100, 5000),
            "hit_rate": round(random.uniform(85, 99), 2),
            "simulated": True,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
