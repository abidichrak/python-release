"""Écriture des résultats dans des fichiers JSON Lines (un objet JSON par ligne)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class JsonlSink:
    """Ajoute des objets JSON à un fichier, une ligne par objet."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = path.open("a", encoding="utf-8")

    def write(self, obj: Any) -> None:
        self._fh.write(json.dumps(obj, ensure_ascii=False) + "\n")

    def flush(self) -> None:
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()
