"""
TelemetryProducer — wraps kafka-python KafkaProducer with:
  • JSON serialisation
  • Per-message error callbacks
  • Configurable retry logic
  • Connection health check
"""

import json
import logging
import os
import socket
import time
from typing import Any

from kafka import KafkaProducer
from kafka.errors import KafkaError, NoBrokersAvailable

logger = logging.getLogger("telemetry-service.producer")

LOGS_TOPIC = os.getenv("KAFKA_LOGS_TOPIC", "telemetry.logs")
_DEFAULT_RETRIES = 3
_RETRY_BACKOFF_MS = 500


def _json_serializer(data: Any) -> bytes:
    return json.dumps(data, default=str).encode("utf-8")


class TelemetryProducer:
    """
    Thread-safe Kafka producer for telemetry events.

    Parameters
    ----------
    bootstrap_servers : str
        Comma-separated list of broker host:port pairs.
    retries : int
        Number of send retries at the Kafka level.
    acks : str | int
        Producer acknowledgement mode (default "all").
    """

    def __init__(
        self,
        bootstrap_servers: str = "localhost:9092",
        retries: int = _DEFAULT_RETRIES,
        acks: str | int = "all",
    ) -> None:
        self._bootstrap_servers = bootstrap_servers
        self._retries = retries
        self._acks = acks
        self._producer: KafkaProducer | None = None
        self._connect()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _connect(self) -> None:
        """Attempt to create the underlying KafkaProducer."""
        try:
            self._producer = KafkaProducer(
                bootstrap_servers=self._bootstrap_servers,
                value_serializer=_json_serializer,
                key_serializer=lambda k: k.encode("utf-8") if k else None,
                acks=self._acks,
                retries=self._retries,
                retry_backoff_ms=_RETRY_BACKOFF_MS,
                linger_ms=10,          # small batching window
                compression_type="gzip",
                max_block_ms=10_000,   # 10 s max blocking on send
                request_timeout_ms=30_000,
                metadata_max_age_ms=60_000,
            )
            logger.info("KafkaProducer connected to %s", self._bootstrap_servers)
        except NoBrokersAvailable:
            logger.warning(
                "No Kafka brokers available at %s — producer will retry on first send",
                self._bootstrap_servers,
            )
            self._producer = None
        except Exception as exc:
            logger.error("Failed to initialise KafkaProducer: %s", exc)
            self._producer = None

    def _ensure_connected(self) -> bool:
        """Re-connect if the producer is not available."""
        if self._producer is None:
            self._connect()
        return self._producer is not None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def is_connected(self) -> bool:
        """Return True if the producer is initialised and brokers are reachable."""
        if self._producer is None:
            return False
        try:
            # Quick TCP-level check
            host, port = self._bootstrap_servers.split(",")[0].split(":")
            with socket.create_connection((host, int(port)), timeout=2):
                return True
        except Exception:
            return False

    def send_metric(self, topic: str, data: dict[str, Any]) -> bool:
        """
        Publish a metric dict to *topic*.

        Returns True on successful queue, False on error.
        The record key is built from ``data.get('metric_id')``.
        """
        if not self._ensure_connected():
            logger.error("Cannot send metric — Kafka not connected")
            return False

        key = data.get("metric_id") or data.get("source", "unknown")

        def _on_error(exc: Exception) -> None:
            logger.error("Failed to deliver metric to %s: %s", topic, exc)

        def _on_success(meta: Any) -> None:
            logger.debug(
                "Metric delivered | topic=%s partition=%s offset=%s",
                meta.topic,
                meta.partition,
                meta.offset,
            )

        try:
            future = self._producer.send(topic, value=data, key=str(key))
            future.add_callback(_on_success).add_errback(_on_error)
            return True
        except KafkaError as exc:
            logger.error("KafkaError sending metric: %s", exc)
            return False
        except Exception as exc:
            logger.exception("Unexpected error sending metric: %s", exc)
            return False

    def send_log(self, data: dict[str, Any]) -> bool:
        """
        Publish a log dict to the configured logs topic.

        Returns True on successful queue, False on error.
        """
        if not self._ensure_connected():
            logger.error("Cannot send log — Kafka not connected")
            return False

        key = data.get("log_id") or data.get("source", "unknown")

        def _on_error(exc: Exception) -> None:
            logger.error("Failed to deliver log to %s: %s", LOGS_TOPIC, exc)

        def _on_success(meta: Any) -> None:
            logger.debug(
                "Log delivered | topic=%s partition=%s offset=%s",
                meta.topic,
                meta.partition,
                meta.offset,
            )

        try:
            future = self._producer.send(LOGS_TOPIC, value=data, key=str(key))
            future.add_callback(_on_success).add_errback(_on_error)
            return True
        except KafkaError as exc:
            logger.error("KafkaError sending log: %s", exc)
            return False
        except Exception as exc:
            logger.exception("Unexpected error sending log: %s", exc)
            return False

    def flush(self, timeout: float = 10.0) -> None:
        """Block until all pending messages are delivered."""
        if self._producer:
            self._producer.flush(timeout=timeout)

    def close(self) -> None:
        """Flush pending messages and shut down the producer cleanly."""
        if self._producer:
            try:
                self._producer.flush(timeout=10)
                self._producer.close(timeout=10)
                logger.info("KafkaProducer closed")
            except Exception as exc:
                logger.warning("Error closing KafkaProducer: %s", exc)
            finally:
                self._producer = None
