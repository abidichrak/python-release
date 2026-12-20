"""Traitement des messages et boucle de consommation."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from filtrage.consumer import IncomingMessage, MessageSource
from filtrage.filters import Deduplicator, Record, RecordFilter, project
from filtrage.sink import JsonlSink

log = logging.getLogger(__name__)


@dataclass
class Stats:
    received: int = 0
    accepted: int = 0
    rejected: int = 0


class MessageProcessor:
    """Décode, filtre, déduplique puis route chaque message vers la sortie acceptée ou rejetée."""

    def __init__(
        self,
        record_filter: RecordFilter,
        accepted: JsonlSink,
        rejected: JsonlSink,
        deduplicator: Deduplicator | None = None,
        keep_fields: Iterable[str] = (),
    ) -> None:
        self.record_filter = record_filter
        self.accepted = accepted
        self.rejected = rejected
        self.deduplicator = deduplicator
        self.keep_fields = list(keep_fields)
        self.stats = Stats()

    def process(self, message: IncomingMessage) -> bool:
        """Retourne True si le message est accepté."""
        self.stats.received += 1
        source = {"topic": message.topic, "partition": message.partition, "offset": message.offset}

        record = _decode(message.value)
        if record is None:
            raw = (message.value or b"").decode("utf-8", errors="replace")
            return self._reject(["message non décodable : objet JSON attendu"], raw, source)

        reasons = self.record_filter.evaluate(record)
        if not reasons and self.deduplicator and self.deduplicator.is_duplicate(record):
            reasons = [f"doublon sur {self.deduplicator.field}"]
        if reasons:
            return self._reject(reasons, record, source)

        if self.deduplicator:
            self.deduplicator.remember(record)
        self.accepted.write(project(record, self.keep_fields))
        self.stats.accepted += 1
        return True

    def flush(self) -> None:
        self.accepted.flush()
        self.rejected.flush()

    def _reject(self, reasons: list[str], record: object, source: dict) -> bool:
        self.rejected.write({"reasons": reasons, "record": record, "source": source})
        self.stats.rejected += 1
        log.debug("Message rejeté (%s) : %s", source, "; ".join(reasons))
        return False


def _decode(value: bytes | None) -> Record | None:
    if value is None:
        return None
    try:
        data = json.loads(value)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def run(
    source: MessageSource,
    processor: MessageProcessor,
    poll_timeout_ms: int = 1000,
    idle_timeout_seconds: float = 0,
    should_stop: Callable[[], bool] = lambda: False,
) -> Stats:
    """Consomme jusqu'à l'arrêt demandé ou jusqu'au délai d'inactivité (si > 0).

    Les offsets ne sont validés qu'après écriture des résultats sur disque :
    en cas d'arrêt brutal, les messages sont relus plutôt que perdus.
    """
    last_activity = time.monotonic()
    while not should_stop():
        messages = source.poll(poll_timeout_ms)
        if not messages:
            if idle_timeout_seconds and time.monotonic() - last_activity >= idle_timeout_seconds:
                log.info("Aucun message depuis %ss : arrêt", idle_timeout_seconds)
                break
            continue

        for message in messages:
            processor.process(message)
        processor.flush()
        source.commit()
        last_activity = time.monotonic()
        s = processor.stats
        log.info("Lot de %d message(s) traité - total reçus=%d acceptés=%d rejetés=%d",
                 len(messages), s.received, s.accepted, s.rejected)

    return processor.stats
