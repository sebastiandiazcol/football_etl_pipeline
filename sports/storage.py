# sports/storage.py
"""Bases SQLite por deporte: <DATA_DIR>/<sport>/{bronze,silver,gold}.db. Fútbol sigue con sus propias bases."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from sports.config import SPORTS


@dataclass
class SportEngines:
    bronze: Engine
    silver: Engine
    gold: Engine


_ENGINES: Dict[str, SportEngines] = {}


def _data_dir() -> str:
    from db import database  # respeta FOOTBALL_DATA_DIR (pruebas y despliegues)

    return database.DATA_DIR


def get_engines(sport: str) -> SportEngines:
    if sport not in SPORTS:
        raise ValueError(f"Deporte desconocido: {sport!r}")
    if sport not in _ENGINES:
        folder = os.path.join(_data_dir(), sport)
        os.makedirs(folder, exist_ok=True)

        def url(name: str) -> str:
            return "sqlite:///" + os.path.join(folder, f"{name}.db").replace("\\", "/")

        _ENGINES[sport] = SportEngines(*(create_engine(url(n), echo=False) for n in ("bronze", "silver", "gold")))
    return _ENGINES[sport]


def ensure_sport_schema(sport: str) -> None:
    """Crea las tablas de Bronze y Silver que falten y agrega columnas nuevas (migración aditiva)."""
    from db.migrations import _add_missing_columns
    from sports.models import SportBronze, SportSilver

    eng = get_engines(sport)
    SportBronze.metadata.create_all(bind=eng.bronze)
    SportSilver.metadata.create_all(bind=eng.silver)
    _add_missing_columns(eng.silver, SportSilver)
    with eng.gold.connect():  # crea el archivo de Gold aunque todavía no tenga tablas
        pass


def reset_engines() -> None:
    """Cierra y olvida los motores (pruebas)."""
    for e in _ENGINES.values():
        for engine in (e.bronze, e.silver, e.gold):
            engine.dispose()
    _ENGINES.clear()
