"""Point d'entrée CLI : `python -m ingestion` ou `ingestion`."""

from __future__ import annotations

import argparse
import dataclasses
import logging
import sys
from pathlib import Path

from ingestion import app
from ingestion.config import load_settings
from ingestion.publisher import KafkaPublisher, LoggingPublisher, Publisher


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publie des fixtures JSON dans Kafka.")
    parser.add_argument("--config", help="Chemin du fichier TOML (défaut : config/settings.toml)")
    parser.add_argument("--dry-run", action="store_true", help="Affiche les messages sans les envoyer")
    parser.add_argument("--fixtures-dir", type=Path, help="Dossier des fixtures (prioritaire sur la configuration)")
    args = parser.parse_args(argv)

    settings = load_settings(args.config)
    if args.fixtures_dir:
        settings = dataclasses.replace(
            settings, fixtures=dataclasses.replace(settings.fixtures, directory=args.fixtures_dir)
        )
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    log = logging.getLogger("ingestion")

    publisher: Publisher = LoggingPublisher() if args.dry_run else KafkaPublisher(settings.kafka)
    try:
        report = app.run(settings.fixtures, publisher)
    except Exception:
        log.exception("Ingestion interrompue")
        return 1
    finally:
        publisher.close()

    log.info(
        "Terminé : %d fichier(s), %d message(s) publiés vers '%s', %d fichier(s) en erreur",
        report.files_published,
        report.messages_published,
        settings.kafka.topic,
        len(report.files_failed),
    )
    return 2 if report.files_failed else 0


if __name__ == "__main__":
    sys.exit(main())
