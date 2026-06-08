"""
LogEnricher: Enriches parsed log entries with geo-IP info, service version
from Redis, environment tags, correlation IDs, and incident candidate flags.
"""

import os
import uuid
import json
import logging
import ipaddress
import re
from datetime import datetime, timezone
from typing import Any

import redis

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------
_IP_RE = re.compile(
    r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b"
)

# Severity levels that qualify as incident candidates
_INCIDENT_LEVELS = {"ERROR", "CRITICAL", "FATAL"}

# In production you'd call a real GeoIP service/database.
# We ship a lightweight stub that returns country/region from well-known ranges.
_GEO_STUB: dict[str, dict[str, str]] = {
    "10.": {"country": "internal", "region": "private", "isp": "internal-network"},
    "192.168.": {"country": "internal", "region": "private", "isp": "internal-network"},
    "172.": {"country": "internal", "region": "private", "isp": "internal-network"},
}


class LogEnricher:
    """
    Adds operational context to a parsed log entry dict.

    Enrichments applied:
      - geo_ip          – country/region for any public IP found in the log
      - service_version – looked up from Redis cache key 'version:<service>'
      - environment     – from ENV_NAME env-var (default: 'production')
      - correlation_id  – existing value preserved; generated if absent
      - incident_candidate – True when level is ERROR/CRITICAL/FATAL
      - enriched_at     – ISO timestamp of enrichment
    """

    def __init__(self, redis_client: redis.Redis | None = None) -> None:
        self._redis = redis_client or self._default_redis()
        self._env = os.getenv("ENV_NAME", "production")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def enrich(self, log_entry: dict[str, Any]) -> dict[str, Any]:
        """Return a new dict that is *log_entry* extended with enrichment fields."""
        entry = dict(log_entry)  # shallow copy — avoid mutating the original

        entry = self._add_correlation_id(entry)
        entry = self._add_environment(entry)
        entry = self._add_geo_ip(entry)
        entry = self._add_service_version(entry)
        entry = self._add_incident_flag(entry)
        entry["enriched_at"] = datetime.now(timezone.utc).isoformat()

        return entry

    # ------------------------------------------------------------------
    # Individual enrichment steps
    # ------------------------------------------------------------------

    def _add_correlation_id(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Preserve existing correlation_id or generate a new UUID4."""
        if not entry.get("correlation_id"):
            # Check common field aliases inside 'extra'
            extra = entry.get("extra") or {}
            cid = (
                extra.get("correlation_id")
                or extra.get("trace_id")
                or extra.get("request_id")
                or extra.get("x-request-id")
            )
            entry["correlation_id"] = cid or str(uuid.uuid4())
        return entry

    def _add_environment(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Tag with the deployment environment."""
        entry.setdefault("environment", self._env)
        return entry

    def _add_geo_ip(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Resolve the first public IP found in the log to geo metadata."""
        raw = entry.get("raw", "") or entry.get("message", "")
        ip = self._find_public_ip(raw)
        if ip:
            entry["geo_ip"] = self._lookup_geo(ip)
            entry["remote_ip"] = ip
        return entry

    def _add_service_version(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Look up the service version from Redis; fall back gracefully."""
        service = entry.get("service", "unknown")
        version = self._redis_get(f"version:{service}")
        entry["service_version"] = version or "unknown"
        return entry

    def _add_incident_flag(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Flag entries whose level indicates a potential incident."""
        level = (entry.get("level") or "INFO").upper()
        entry["incident_candidate"] = level in _INCIDENT_LEVELS
        return entry

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _find_public_ip(text: str) -> str | None:
        """Return the first routable (non-private) IPv4 address in *text*."""
        for match in _IP_RE.finditer(text or ""):
            ip_str = match.group(0)
            try:
                addr = ipaddress.ip_address(ip_str)
                if not addr.is_private and not addr.is_loopback and not addr.is_link_local:
                    return ip_str
            except ValueError:
                continue
        return None

    @staticmethod
    def _lookup_geo(ip: str) -> dict[str, str]:
        """
        Stub geo-IP resolver.
        In production, replace with calls to MaxMind GeoIP2 or ip-api.com.
        """
        for prefix, geo in _GEO_STUB.items():
            if ip.startswith(prefix):
                return {**geo, "ip": ip}
        # Return minimal placeholder for public IPs
        return {"ip": ip, "country": "unknown", "region": "unknown", "isp": "unknown"}

    def _redis_get(self, key: str) -> str | None:
        """Safe Redis GET — returns None on any error."""
        if self._redis is None:
            return None
        try:
            value = self._redis.get(key)
            if value is None:
                return None
            return value.decode() if isinstance(value, bytes) else str(value)
        except Exception as exc:
            logger.debug("Redis GET '%s' failed: %s", key, exc)
            return None

    @staticmethod
    def _default_redis() -> redis.Redis | None:
        """Build a Redis client from env vars; return None if unavailable."""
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
            logger.info("LogEnricher: Redis connected at %s:%s", host, port)
            return client
        except Exception as exc:
            logger.warning("LogEnricher: Redis unavailable (%s) — running without cache", exc)
            return None
