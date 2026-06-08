"""
MetricProcessor — normalises, enriches, and validates raw metric dicts
before they are published to Kafka.
"""

import hashlib
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("telemetry-service.metric_processor")

_REQUIRED_FIELDS = {"source", "data"}
_VALID_SOURCES = {"aws", "kubernetes", "linux", "database"}
_SERVICE_ID = os.getenv("SERVICE_ID", "telemetry-service")
_ENVIRONMENT = os.getenv("ENVIRONMENT", "production")


class MetricProcessor:
    """
    Stateless processor for infrastructure metric payloads.

    Pipeline:
        raw dict  →  normalize_metric()  →  enrich_metric()  →  validate_metric()
    """

    # ------------------------------------------------------------------
    # normalize_metric
    # ------------------------------------------------------------------

    def normalize_metric(self, raw: dict[str, Any]) -> dict[str, Any]:
        """
        Produce a canonical metric structure from an arbitrary raw dict.

        Normalisation steps:
        - Ensure required top-level fields exist
        - Convert numeric strings to floats inside ``data``
        - Lower-case the ``source`` field
        - Flatten a single-level nested ``data`` dict for easy querying
        """
        metric = dict(raw)  # shallow copy — avoid mutating the caller's dict

        # Source normalisation
        metric["source"] = str(metric.get("source", "unknown")).lower().strip()

        # Data must be a dict
        if not isinstance(metric.get("data"), dict):
            logger.warning("metric.data is not a dict; wrapping it")
            metric["data"] = {"value": metric.get("data")}

        # Coerce numeric strings inside data values
        metric["data"] = self._coerce_numerics(metric["data"])

        # Environment default
        metric.setdefault("environment", _ENVIRONMENT)

        return metric

    # ------------------------------------------------------------------
    # enrich_metric
    # ------------------------------------------------------------------

    def enrich_metric(self, metric: dict[str, Any]) -> dict[str, Any]:
        """
        Add observability and routing metadata to a normalised metric.

        Fields added:
        - ``metric_id``    — deterministic UUID-v5 based on content hash
        - ``timestamp``    — ISO-8601 UTC
        - ``service_id``   — originating service identifier
        - ``environment``  — deployment environment tag
        - ``schema_version`` — payload schema version
        - ``tags``         — merged tag dict (caller tags + auto-generated)
        """
        enriched = dict(metric)

        # Deterministic metric ID
        content_hash = hashlib.md5(
            json.dumps(metric, sort_keys=True, default=str).encode()
        ).hexdigest()
        enriched["metric_id"] = str(
            uuid.uuid5(uuid.NAMESPACE_OID, content_hash)
        )

        enriched["timestamp"] = datetime.now(timezone.utc).isoformat()
        enriched["service_id"] = _SERVICE_ID
        enriched["environment"] = metric.get("environment", _ENVIRONMENT)
        enriched["schema_version"] = "1.0"

        # Merge caller-supplied tags with auto-generated ones
        auto_tags: dict[str, str] = {
            "source": enriched["source"],
            "environment": enriched["environment"],
            "service_id": _SERVICE_ID,
        }
        if enriched.get("region"):
            auto_tags["region"] = enriched["region"]

        caller_tags: dict[str, str] = metric.get("tags") or {}
        enriched["tags"] = {**auto_tags, **caller_tags}

        return enriched

    # ------------------------------------------------------------------
    # validate_metric
    # ------------------------------------------------------------------

    def validate_metric(self, metric: dict[str, Any]) -> tuple[bool, str]:
        """
        Validate an enriched metric.

        Returns
        -------
        (True, "")        — valid
        (False, reason)   — invalid, with reason string
        """
        # Required fields
        for field in _REQUIRED_FIELDS:
            if field not in metric:
                return False, f"Missing required field: '{field}'"

        # Source must be known
        if metric["source"] not in _VALID_SOURCES:
            return (
                False,
                f"Unknown source '{metric['source']}'. "
                f"Must be one of {_VALID_SOURCES}",
            )

        # data must be non-empty
        if not metric.get("data"):
            return False, "Field 'data' must not be empty"

        # metric_id must be present (added by enrich_metric)
        if not metric.get("metric_id"):
            return False, "Missing 'metric_id' — was enrich_metric() called?"

        # timestamp must be present
        if not metric.get("timestamp"):
            return False, "Missing 'timestamp'"

        return True, ""

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _coerce_numerics(data: dict[str, Any]) -> dict[str, Any]:
        """Try to convert string values to float where possible."""
        result = {}
        for key, value in data.items():
            if isinstance(value, str):
                try:
                    result[key] = float(value)
                except (ValueError, TypeError):
                    result[key] = value
            elif isinstance(value, dict):
                result[key] = MetricProcessor._coerce_numerics(value)
            else:
                result[key] = value
        return result
