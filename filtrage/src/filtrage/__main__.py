"""Point d'entrée CLI : `python -m filtrage` ou `filtrage`."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading

from filtrage import app
from filtrage.config import load_settings
from filtrage.consumer import KafkaMessageSource
from filtrage.filters import Deduplicator, RecordFilter
from filtrage.sink import JsonlSink


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Consomme et filtre les messages d'un topic Kafka.")
    parser.add_argument("--config", help="Chemin du fichier TOML (défaut : config/settings.toml)")
    parser.add_argument("--idle-timeout", type=float, help="S'arrête après N secondes sans message")
    args = parser.parse_args(argv)

    settings = load_settings(args.config)
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    log = logging.getLogger("filtrage")

    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())

    f = settings.filters
    accepted = JsonlSink(settings.output.accepted_path)
    rejected = JsonlSink(settings.output.rejected_path)
    processor = app.MessageProcessor(
        RecordFilter(f.required_fields, f.rules),
        accepted,
        rejected,
        Deduplicator(f.deduplicate_on, f.dedup_cache_size) if f.deduplicate_on else None,
        f.keep_fields,
    )

    source = None
    try:
        source = KafkaMessageSource(settings.kafka)
        log.info("Écoute du topic '%s' (groupe '%s')", settings.kafka.topic, settings.kafka.group_id)
        stats = app.run(
            source,
            processor,
            poll_timeout_ms=settings.kafka.poll_timeout_ms,
            idle_timeout_seconds=args.idle_timeout if args.idle_timeout is not None
            else settings.kafka.idle_timeout_seconds,
            should_stop=stop.is_set,
        )
    except Exception:
        log.exception("Filtrage interrompu")
        return 1
    finally:
        if source is not None:
            source.close()
        accepted.close()
        rejected.close()

    log.info("Terminé : reçus=%d acceptés=%d rejetés=%d (sorties : %s, %s)",
             stats.received, stats.accepted, stats.rejected,
             settings.output.accepted_path, settings.output.rejected_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
