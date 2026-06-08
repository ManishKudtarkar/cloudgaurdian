"""
ContextEnricher: Adds service, deployment, and dependency context
to enriched log entries by querying Redis for operational metadata.
"""

import os
import json
import logging
from datetime import datetime, timezone
from typing import Any

import redis

logger = logging.getLogger(__name__)


class ContextEnricher:
    """
    Adds three categories of context to a log entry dict:

    1. service_context  – owner team, tier, repo URL, SLA
    2. deployment_context – version, deploy time, replicas, cluster
    3. dependency_context – upstream/downstream services and their health
    """

    # Redis key prefixes
    _SVC_PREFIX = "ctx:service:"
    _DEPLOY_PREFIX = "ctx:deploy:"
    _DEP_PREFIX = "ctx:deps:"

    def __init__(self, redis_client: redis.Redis | None = None) -> None:
        self._redis = redis_client or self._default_redis()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_service_context(self, log: dict[str, Any]) -> dict[str, Any]:
        """
        Attach metadata about the service that emitted the log.

        Redis key: ``ctx:service:<service_name>``
        Expected value: JSON-encoded dict, e.g.
          {"team": "platform", "tier": "critical", "repo": "...", "sla": "99.9"}
        """
        service = log.get("service", "unknown")
        ctx = self._fetch_json(f"{self._SVC_PREFIX}{service}")
        if ctx:
            log["service_context"] = ctx
        else:
            log["service_context"] = self._default_service_context(service)
        return log

    def add_deployment_context(self, log: dict[str, Any]) -> dict[str, Any]:
        """
        Attach the active deployment metadata for the service.

        Redis key: ``ctx:deploy:<service_name>``
        Expected value: JSON-encoded dict, e.g.
          {"version": "1.4.2", "deployed_at": "...", "replicas": 3, "cluster": "us-east-1"}
        """
        service = log.get("service", "unknown")
        ctx = self._fetch_json(f"{self._DEPLOY_PREFIX}{service}")
        if ctx:
            log["deployment_context"] = ctx
        else:
            log["deployment_context"] = self._default_deployment_context(service)
        return log

    def add_dependency_context(self, log: dict[str, Any]) -> dict[str, Any]:
        """
        Attach known upstream/downstream dependencies for the service.

        Redis key: ``ctx:deps:<service_name>``
        Expected value: JSON-encoded dict, e.g.
          {
            "upstream": ["api-gateway", "auth-service"],
            "downstream": ["postgres", "redis"],
            "health": {"postgres": "healthy", "redis": "degraded"}
          }
        """
        service = log.get("service", "unknown")
        ctx = self._fetch_json(f"{self._DEP_PREFIX}{service}")
        if ctx:
            log["dependency_context"] = ctx
        else:
            log["dependency_context"] = {
                "upstream": [],
                "downstream": [],
                "health": {},
            }
        return log

    def enrich_all(self, log: dict[str, Any]) -> dict[str, Any]:
        """Convenience method: apply all three context enrichments in order."""
        log = self.add_service_context(log)
        log = self.add_deployment_context(log)
        log = self.add_dependency_context(log)
        log["context_enriched_at"] = datetime.now(timezone.utc).isoformat()
        return log

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _fetch_json(self, key: str) -> dict[str, Any] | None:
        """Fetch and decode a JSON value from Redis; return None on any error."""
        if self._redis is None:
            return None
        try:
            raw = self._redis.get(key)
            if raw is None:
                return None
            text = raw.decode() if isinstance(raw, bytes) else raw
            return json.loads(text)
        except json.JSONDecodeError as exc:
            logger.warning("ContextEnricher: malformed JSON at key '%s': %s", key, exc)
            return None
        except Exception as exc:
            logger.debug("ContextEnricher: Redis GET '%s' failed: %s", key, exc)
            return None

    @staticmethod
    def _default_service_context(service: str) -> dict[str, Any]:
        return {
            "service": service,
            "team": "unknown",
            "tier": "standard",
            "repo": None,
            "sla": "99.0",
            "source": "default",
        }

    @staticmethod
    def _default_deployment_context(service: str) -> dict[str, Any]:
        return {
            "service": service,
            "version": "unknown",
            "deployed_at": None,
            "replicas": None,
            "cluster": os.getenv("CLUSTER_NAME", "unknown"),
            "namespace": os.getenv("K8S_NAMESPACE", "default"),
            "source": "default",
        }

    @staticmethod
    def _default_redis() -> redis.Redis | None:
        host = os.getenv("REDIS_HOST", "localhost")
        port = int(os.getenv("REDIS_PORT", "6379"))
        password = os.getenv("REDIS_PASSWORD")
        db = int(os.getenv("REDIS_DB", "0"))
        try:
            client = redis.Redis(
                host=host,
                port=port,
                password=password or None,
                db=db,
                socket_connect_timeout=2,
                socket_timeout=2,
                decode_responses=False,
            )
            client.ping()
            logger.info("ContextEnricher: Redis connected at %s:%s", host, port)
            return client
        except Exception as exc:
            logger.warning("ContextEnricher: Redis unavailable (%s) — running without context cache", exc)
            return None
