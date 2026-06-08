"""
Base Kafka Producer
Shared producer configuration used across all CloudGuardian services.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Callable

logger = logging.getLogger(__name__)


def _json_serializer(data: Any) -> bytes:
    return json.dumps(data, default=str).encode("utf-8")


def _delivery_report(err, msg):
    if err:
        logger.error("Kafka delivery failed: %s", err)
    else:
        logger.debug("Message delivered to %s [%d] @ %d", msg.topic(), msg.partition(), msg.offset())


class BaseProducer:
    """
    Thread-safe Kafka producer with JSON serialisation, retry logic, and error handling.
    """

    def __init__(
        self,
        bootstrap_servers: str | None = None,
        client_id: str = "cloudguardian-producer",
        max_retries: int = 3,
    ):
        self.bootstrap_servers = bootstrap_servers or os.getenv(
            "KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"
        )
        self.client_id = client_id
        self.max_retries = max_retries
        self._producer = None
        self._connect()

    def _connect(self) -> None:
        try:
            from kafka import KafkaProducer
            self._producer = KafkaProducer(
                bootstrap_servers=self.bootstrap_servers,
                value_serializer=_json_serializer,
                key_serializer=lambda k: k.encode("utf-8") if isinstance(k, str) else k,
                acks="all",
                retries=self.max_retries,
                retry_backoff_ms=500,
                request_timeout_ms=30000,
                compression_type="lz4",
                client_id=self.client_id,
            )
            logger.info("Kafka producer connected to %s", self.bootstrap_servers)
        except Exception as exc:
            logger.warning("Kafka producer could not connect: %s", exc)

    def send(self, topic: str, value: Any, key: str | None = None) -> bool:
        """Send a message to a Kafka topic. Returns True on success."""
        if not self._producer:
            logger.warning("Kafka unavailable; dropping message to %s", topic)
            return False

        for attempt in range(self.max_retries):
            try:
                future = self._producer.send(topic, value=value, key=key)
                future.get(timeout=10)
                return True
            except Exception as exc:
                logger.warning("Kafka send attempt %d failed: %s", attempt + 1, exc)
                if attempt < self.max_retries - 1:
                    time.sleep(0.5 * (2 ** attempt))
        return False

    def flush(self) -> None:
        if self._producer:
            self._producer.flush()

    def close(self) -> None:
        if self._producer:
            self._producer.flush()
            self._producer.close()
