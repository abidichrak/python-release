"""Publication des enregistrements : implémentation Kafka et implémentation « dry-run »."""

from __future__ import annotations

import json
import logging
from typing import Any, Protocol

from ingestion.config import KafkaSettings

Record = dict[str, Any]
Message = tuple[str | None, Record]  # (clé, valeur)

log = logging.getLogger(__name__)


class Publisher(Protocol):
    def publish_batch(self, messages: list[Message], source: str) -> None:
        """Publie tous les messages ou lève une exception."""

    def close(self) -> None: ...


class KafkaPublisher:
    """Publie des messages JSON dans un topic Kafka (acks=all, attente de confirmation)."""

    def __init__(self, settings: KafkaSettings) -> None:
        from kafka import KafkaProducer  # import local : les tests n'en ont pas besoin

        self._topic = settings.topic
        self._timeout = settings.send_timeout_seconds
        self._producer = KafkaProducer(
            bootstrap_servers=settings.bootstrap_servers,
            client_id=settings.client_id,
            acks="all",
            retries=5,
            key_serializer=lambda key: key.encode("utf-8") if key is not None else None,
            value_serializer=lambda value: json.dumps(value, ensure_ascii=False).encode("utf-8"),
        )

    def publish_batch(self, messages: list[Message], source: str) -> None:
        headers = [("source_file", source.encode("utf-8"))]
        futures = [
            self._producer.send(self._topic, key=key, value=value, headers=headers)
            for key, value in messages
        ]
        self._producer.flush(timeout=self._timeout)
        for future in futures:
            future.get(timeout=self._timeout)  # lève KafkaError si l'envoi a échoué

    def close(self) -> None:
        self._producer.close(timeout=self._timeout)


class LoggingPublisher:
    """Affiche les messages au lieu de les envoyer (option --dry-run)."""

    def publish_batch(self, messages: list[Message], source: str) -> None:
        for key, value in messages:
            log.info("[dry-run] %s key=%s value=%s", source, key, json.dumps(value, ensure_ascii=False))

    def close(self) -> None:
        pass
