"""Chargement de la configuration (fichier TOML + surcharges par variables d'environnement)."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from filtrage.filters import Rule

DEFAULT_CONFIG_PATH = Path("config/settings.toml")

# Variable d'environnement -> (section, clé) dans le fichier TOML.
ENV_OVERRIDES: dict[str, tuple[str, str]] = {
    "KAFKA_BOOTSTRAP_SERVERS": ("kafka", "bootstrap_servers"),
    "KAFKA_TOPIC": ("kafka", "topic"),
    "KAFKA_GROUP_ID": ("kafka", "group_id"),
    "OUTPUT_DIR": ("output", "directory"),
    "LOG_LEVEL": ("app", "log_level"),
}


@dataclass(frozen=True)
class KafkaSettings:
    bootstrap_servers: list[str]
    topic: str
    group_id: str
    client_id: str = "filtrage"
    auto_offset_reset: str = "earliest"
    poll_timeout_ms: int = 1000
    idle_timeout_seconds: float = 0


@dataclass(frozen=True)
class FilterSettings:
    required_fields: list[str] = field(default_factory=list)
    rules: list[Rule] = field(default_factory=list)
    deduplicate_on: str | None = None
    dedup_cache_size: int = 10000
    keep_fields: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class OutputSettings:
    accepted_path: Path
    rejected_path: Path


@dataclass(frozen=True)
class Settings:
    kafka: KafkaSettings
    filters: FilterSettings
    output: OutputSettings
    log_level: str = "INFO"


def load_settings(
    path: str | Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Settings:
    """Lit le fichier TOML puis applique les surcharges d'environnement."""
    env = os.environ if env is None else env
    config_path = Path(path or env.get("FILTRAGE_CONFIG") or DEFAULT_CONFIG_PATH)
    with config_path.open("rb") as fh:
        raw = tomllib.load(fh)

    for var, (section, key) in ENV_OVERRIDES.items():
        if env.get(var):
            raw.setdefault(section, {})[key] = env[var]

    kafka = raw.get("kafka", {})
    filters = raw.get("filters", {})
    processing = raw.get("processing", {})
    output = raw.get("output", {})
    app = raw.get("app", {})
    output_dir = Path(output.get("directory", "output"))

    return Settings(
        kafka=KafkaSettings(
            bootstrap_servers=_split_csv(kafka.get("bootstrap_servers", "localhost:9092")),
            topic=_required(kafka, "topic", "kafka"),
            group_id=_required(kafka, "group_id", "kafka"),
            client_id=kafka.get("client_id", "filtrage"),
            auto_offset_reset=kafka.get("auto_offset_reset", "earliest"),
            poll_timeout_ms=int(kafka.get("poll_timeout_ms", 1000)),
            idle_timeout_seconds=float(kafka.get("idle_timeout_seconds", 0)),
        ),
        filters=FilterSettings(
            required_fields=list(filters.get("required_fields", [])),
            rules=[Rule(**rule) for rule in filters.get("rules", [])],
            deduplicate_on=filters.get("deduplicate_on") or None,
            dedup_cache_size=int(filters.get("dedup_cache_size", 10000)),
            keep_fields=list(processing.get("keep_fields", [])),
        ),
        output=OutputSettings(
            accepted_path=output_dir / output.get("accepted_file", "accepted.jsonl"),
            rejected_path=output_dir / output.get("rejected_file", "rejected.jsonl"),
        ),
        log_level=str(app.get("log_level", "INFO")).upper(),
    )


def _split_csv(value: str | list[str]) -> list[str]:
    if isinstance(value, list):
        return value
    return [item.strip() for item in value.split(",") if item.strip()]


def _required(section: Mapping, key: str, section_name: str) -> str:
    if not section.get(key):
        raise ValueError(f"Configuration invalide : [{section_name}].{key} est obligatoire")
    return section[key]
