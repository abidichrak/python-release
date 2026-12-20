"""Chargement de la configuration (fichier TOML + surcharges par variables d'environnement)."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CONFIG_PATH = Path("config/settings.toml")

# Variable d'environnement -> (section, clé) dans le fichier TOML.
ENV_OVERRIDES: dict[str, tuple[str, str]] = {
    "KAFKA_BOOTSTRAP_SERVERS": ("kafka", "bootstrap_servers"),
    "KAFKA_TOPIC": ("kafka", "topic"),
    "INGESTION_FIXTURES_DIR": ("fixtures", "directory"),
    "LOG_LEVEL": ("app", "log_level"),
}


@dataclass(frozen=True)
class KafkaSettings:
    bootstrap_servers: list[str]
    topic: str
    client_id: str = "ingestion"
    send_timeout_seconds: float = 30.0


@dataclass(frozen=True)
class FixturesSettings:
    directory: Path
    pattern: str = "*.json"
    key_field: str | None = None
    processed_directory: Path | None = None


@dataclass(frozen=True)
class Settings:
    kafka: KafkaSettings
    fixtures: FixturesSettings
    log_level: str = "INFO"


def load_settings(
    path: str | Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Settings:
    """Lit le fichier TOML puis applique les surcharges d'environnement."""
    env = os.environ if env is None else env
    config_path = Path(path or env.get("INGESTION_CONFIG") or DEFAULT_CONFIG_PATH)
    with config_path.open("rb") as fh:
        raw = tomllib.load(fh)

    for var, (section, key) in ENV_OVERRIDES.items():
        if env.get(var):
            raw.setdefault(section, {})[key] = env[var]

    kafka = raw.get("kafka", {})
    fixtures = raw.get("fixtures", {})
    app = raw.get("app", {})

    return Settings(
        kafka=KafkaSettings(
            bootstrap_servers=_split_csv(kafka.get("bootstrap_servers", "localhost:9092")),
            topic=_required(kafka, "topic", "kafka"),
            client_id=kafka.get("client_id", "ingestion"),
            send_timeout_seconds=float(kafka.get("send_timeout_seconds", 30)),
        ),
        fixtures=FixturesSettings(
            directory=Path(fixtures.get("directory", "fixtures")),
            pattern=fixtures.get("pattern", "*.json"),
            key_field=fixtures.get("key_field") or None,
            processed_directory=_optional_path(fixtures.get("processed_directory")),
        ),
        log_level=str(app.get("log_level", "INFO")).upper(),
    )


def _split_csv(value: str | list[str]) -> list[str]:
    if isinstance(value, list):
        return value
    return [item.strip() for item in value.split(",") if item.strip()]


def _optional_path(value: str | None) -> Path | None:
    return Path(value) if value else None


def _required(section: Mapping, key: str, section_name: str) -> str:
    if not section.get(key):
        raise ValueError(f"Configuration invalide : [{section_name}].{key} est obligatoire")
    return section[key]
