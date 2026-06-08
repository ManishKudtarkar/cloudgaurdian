"""
Base Kafka Consumer
Shared consumer configuration and message processing loop for CloudGuardian services.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any, Callable

logger = logging.getLogger(__name__)


def _json_deserializer(data: bytes | None) -> Any:
    if not data:
        return None
    try:
        return json.loads(data.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.warning("Failed to deserialise message: %s", exc)
        return {"raw": data.decode("utf-8", errors="replace")}


class BaseConsumer:
    """
    Kafka consumer that runs in a background thread and delegates messages to a handler.
    """

    def __init__(
        self,
        topics: list[str],
        group_id: str,
        handler: Callable[[str, Any], None],
        bootstrap_servers: str | None = None,
        auto_offset_reset: str = "latest",
    ):
        self.topics = topics
        self.group_id = group_id
        self.handler = handler
        self.bootstrap_servers = bootstrap_servers or os.getenv(
            "KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"
        )
        self.auto_offset_reset = auto_offset_reset
        self._consumer = None
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start consuming in a background daemon thread."""
        self._running = True
        self._thread = threading.Thread(target=self._consume_loop, daemon=True)
        self._thread.start()
        logger.info("Consumer started for topics: %s (group: %s)", self.topics, self.group_id)

    def stop(self) -> None:
        self._running = False
        if self._consumer:
            self._consumer.close()

    def _consume_loop(self) -> None:
        try:
            from kafka import KafkaConsumer
            self._consumer = KafkaConsumer(
                *self.topics,
                bootstrap_servers=self.bootstrap_servers,
                group_id=self.group_id,
                value_deserializer=_json_deserializer,
                auto_offset_reset=self.auto_offset_reset,
                enable_auto_commit=True,
                auto_commit_interval_ms=1000,
                session_timeout_ms=30000,
                heartbeat_interval_ms=10000,
                max_poll_records=500,
            )
            logger.info("Kafka consumer connected")

            while self._running:
                messages = self._consumer.poll(timeout_ms=1000)
                for topic_partition, records in messages.items():
                    for record in records:
                        try:
                            self.handler(record.topic, record.value)
                        except Exception as exc:
                            logger.error(
                                "Handler error for topic %s: %s",
                                record.topic, exc
                            )
        except Exception as exc:
            logger.warning("Kafka consumer loop error: %s", exc)
