"""Lecture des fixtures JSON présentes dans un dossier."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

Record = dict[str, Any]


class FixtureError(Exception):
    """Fixture illisible ou de format inattendu."""


def list_fixture_files(directory: Path, pattern: str = "*.json") -> list[Path]:
    """Retourne les fichiers correspondant au motif, triés par nom (ordre déterministe)."""
    if not directory.is_dir():
        raise FileNotFoundError(f"Dossier de fixtures introuvable : {directory}")
    return sorted(p for p in directory.glob(pattern) if p.is_file())


def load_records(path: Path) -> list[Record]:
    """Charge un fichier JSON contenant un objet ou une liste d'objets.

    Chaque objet deviendra un message Kafka.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FixtureError(f"{path.name} : lecture impossible ({exc})") from exc

    if isinstance(data, dict):
        return [data]
    if data == []:
        raise FixtureError(f"{path.name} : fixture vide (aucun enregistrement)")
    if isinstance(data, list) and all(isinstance(item, dict) for item in data):
        return data
    raise FixtureError(f"{path.name} : un objet JSON ou une liste d'objets est attendu")
