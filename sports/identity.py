# sports/identity.py
"""Identidad de equipos y jugadores: normalización de nombres e índice con alias.

Un nombre que no cruza nunca se descarta en silencio: queda en `unmatched()` para listarlo en el informe.
Un nombre normalizado que apunta a dos ids distintos es ambiguo y tampoco cruza.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Set

SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}
_APOSTROPHES = "'’`´‘"


def normalize_name(name: str) -> str:
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    for ch in _APOSTROPHES + ".":
        text = text.replace(ch, "")
    text = re.sub(r"[-_/,]", " ", text)
    words = text.split()
    while len(words) > 1 and words[-1] in SUFFIXES:
        words.pop()
    return " ".join(words)


class NameIndex:
    def __init__(self) -> None:
        self._ids: Dict[str, Set[int]] = {}
        self._unmatched: List[str] = []

    def add(self, entity_id: int, name: str, source: str = "api") -> None:
        key = normalize_name(name)
        if key:
            self._ids.setdefault(key, set()).add(int(entity_id))

    def resolve(self, name: str) -> Optional[int]:
        ids = self._ids.get(normalize_name(name)) or set()
        if len(ids) == 1:
            return next(iter(ids))
        if name not in self._unmatched:
            self._unmatched.append(name)
        return None

    def unmatched(self) -> List[str]:
        return list(self._unmatched)


def load_index(silver_engine, kind: str) -> NameIndex:
    """Índice de `team` o `player` de Silver más sus alias."""
    from sqlalchemy.orm import Session

    from sports.models import Alias, Player, Team

    model, id_col = (Team, "team_id") if kind == "team" else (Player, "player_id")
    ix = NameIndex()
    with Session(silver_engine) as s:
        for row in s.query(model).all():
            ix.add(getattr(row, id_col), row.name or "")
        for a in s.query(Alias).filter(Alias.kind == kind).all():
            ix.add(a.entity_id, a.alias, source=a.source or "alias")
    return ix
