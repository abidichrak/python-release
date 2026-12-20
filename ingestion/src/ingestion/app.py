"""Orchestration : lire chaque fixture et la publier."""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from ingestion.config import FixturesSettings
from ingestion.publisher import Message, Publisher
from ingestion.reader import FixtureError, Record, list_fixture_files, load_records

log = logging.getLogger(__name__)


@dataclass
class IngestionReport:
    files_published: int = 0
    messages_published: int = 0
    files_failed: list[str] = field(default_factory=list)


def build_messages(records: list[Record], key_field: str | None) -> list[Message]:
    """Associe à chaque enregistrement sa clé Kafka (ou None)."""
    messages: list[Message] = []
    for record in records:
        key = record.get(key_field) if key_field else None
        messages.append((str(key) if key is not None else None, record))
    return messages


def run(settings: FixturesSettings, publisher: Publisher) -> IngestionReport:
    """Publie toutes les fixtures du dossier.

    Une fixture invalide est ignorée et signalée ; une erreur Kafka interrompt
    le traitement (le fichier n'est alors pas marqué comme traité).
    """
    report = IngestionReport()
    files = list_fixture_files(settings.directory, settings.pattern)
    log.info("%d fichier(s) trouvé(s) dans %s", len(files), settings.directory)

    for path in files:
        try:
            records = load_records(path)
        except FixtureError as exc:
            log.error("Fixture ignorée : %s", exc)
            report.files_failed.append(path.name)
            continue

        publisher.publish_batch(build_messages(records, settings.key_field), source=path.name)
        report.files_published += 1
        report.messages_published += len(records)
        log.info("%s : %d message(s) publié(s)", path.name, len(records))

        if settings.processed_directory:
            _archive(path, settings.processed_directory)

    return report


def _archive(path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), destination / path.name)
