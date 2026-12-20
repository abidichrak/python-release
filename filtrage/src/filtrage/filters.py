"""Règles de filtrage, déduplication et projection des enregistrements."""

from __future__ import annotations

import operator
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

Record = dict[str, Any]

MISSING = object()

OPERATORS: dict[str, Callable[[Any, Any], bool]] = {
    "eq": operator.eq,
    "ne": operator.ne,
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le,
    "in": lambda actual, expected: actual in expected,
    "not_in": lambda actual, expected: actual not in expected,
    "contains": lambda actual, expected: expected in actual,  # sous-chaîne ou élément de liste
}


def get_field(record: Record, path: str) -> Any:
    """Lit un champ, éventuellement imbriqué (« customer.id »). Retourne MISSING s'il est absent."""
    current: Any = record
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return MISSING
        current = current[part]
    return current


@dataclass(frozen=True)
class Rule:
    field: str
    op: str
    value: Any = None

    def __post_init__(self) -> None:
        if self.op not in OPERATORS:
            raise ValueError(f"Opérateur inconnu '{self.op}' (attendu : {', '.join(OPERATORS)})")

    def violation(self, record: Record) -> str | None:
        """Retourne la raison du rejet, ou None si la règle est respectée."""
        actual = get_field(record, self.field)
        if actual is MISSING:
            return f"{self.field} absent"
        try:
            ok = OPERATORS[self.op](actual, self.value)
        except TypeError:  # ex. comparaison texte / nombre
            ok = False
        return None if ok else f"{self.field}={actual!r} ne respecte pas '{self.op} {self.value!r}'"


def _is_empty(value: Any) -> bool:
    """Absent, null ou chaîne vide (après suppression des espaces)."""
    return value is MISSING or value is None or (isinstance(value, str) and not value.strip())


class RecordFilter:
    """Vérifie les champs obligatoires puis applique toutes les règles."""

    def __init__(self, required_fields: Iterable[str] = (), rules: Iterable[Rule] = ()) -> None:
        self.required_fields = list(required_fields)
        self.rules = list(rules)

    def evaluate(self, record: Record) -> list[str]:
        """Retourne la liste des raisons de rejet (vide = enregistrement accepté)."""
        missing = [f for f in self.required_fields if _is_empty(get_field(record, f))]
        reasons = [f"champ obligatoire manquant : {f}" for f in missing]
        for rule in self.rules:
            if rule.field in missing:
                continue  # déjà signalé
            reason = rule.violation(record)
            if reason:
                reasons.append(reason)
        return reasons


class Deduplicator:
    """Mémorise les dernières clés vues (cache LRU borné, en mémoire uniquement)."""

    def __init__(self, field: str, max_size: int = 10000) -> None:
        self.field = field
        self.max_size = max_size
        self._seen: OrderedDict[Any, None] = OrderedDict()

    def _key(self, record: Record) -> Any:
        value = get_field(record, self.field)
        return None if value is MISSING else repr(value)

    def is_duplicate(self, record: Record) -> bool:
        key = self._key(record)
        return key is not None and key in self._seen

    def remember(self, record: Record) -> None:
        key = self._key(record)
        if key is None:
            return
        self._seen[key] = None
        self._seen.move_to_end(key)
        while len(self._seen) > self.max_size:
            self._seen.popitem(last=False)


def project(record: Record, keep_fields: Iterable[str]) -> Record:
    """Ne conserve que les champs de premier niveau demandés (aucun = tout garder)."""
    keep = list(keep_fields)
    if not keep:
        return record
    return {k: record[k] for k in keep if k in record}
