"""Source de messages Kafka."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from filtrage.config import KafkaSettings


@dataclass(frozen=True)
class IncomingMessage:
    value: bytes | None
    key: bytes | None = None
    topic: str = ""
    partition: int = 0
    offset: int = 0


class MessageSource(Protocol):
    def poll(self, timeout_ms: int) -> list[IncomingMessage]: ...

    def commit(self) -> None: ...

    def close(self) -> None: ...


class KafkaMessageSource:
    """Consommateur Kafka avec commit manuel (au moins une fois)."""

    def __init__(self, settings: KafkaSettings) -> None:
        from kafka import KafkaConsumer  # import local : les tests n'en ont pas besoin

        self._consumer = KafkaConsumer(
            settings.topic,
            bootstrap_servers=settings.bootstrap_servers,
            group_id=settings.group_id,
            client_id=settings.client_id,
            auto_offset_reset=settings.auto_offset_reset,
            enable_auto_commit=False,
        )

    def poll(self, timeout_ms: int) -> list[IncomingMessage]:
        batches = self._consumer.poll(timeout_ms=timeout_ms)
        return [
            IncomingMessage(r.value, r.key, r.topic, r.partition, r.offset)
            for records in batches.values()
            for r in records
        ]

    def commit(self) -> None:
        self._consumer.commit()

    def close(self) -> None:
        self._consumer.close()
