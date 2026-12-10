# analysis/referee.py
"""Perfil del árbitro y factores para tarjetas, faltas y rojas. Sin Streamlit.

Los totales por partido suman ambos equipos (se usa solo la fila del local de cada partido) y se excluyen las
filas con `stats_missing = 1`.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

REF_DEFAULTS = {"cards_pg": 4.2, "fouls_pg": 24.0, "reds_pg": 0.17}
FACTOR_CLIP = (0.75, 1.35)
MANUAL_N = 20

_AGG = (
    "SELECT AVG(COALESCE(f.yellow_cards_for,0) + COALESCE(f.yellow_cards_against,0)), "
    "AVG(COALESCE(f.fouls_for,0) + COALESCE(f.fouls_against,0)), "
    "AVG(COALESCE(f.red_cards_for,0) + COALESCE(f.red_cards_against,0)), COUNT(*) "
    "FROM fact_team_match f "
)
_WHERE = "f.is_home = 1 AND COALESCE(f.stats_missing, 0) != 1"


def _run(sql: str, params: dict):
    from db.database import engine_gold

    try:
        with engine_gold.connect() as conn:
            return conn.execute(text(sql), params).fetchone()
    except SQLAlchemyError:
        return None


def referee_profile(name: Optional[str]) -> Optional[dict]:
    if not name:
        return None
    row = _run(_AGG + "JOIN dim_referee r ON r.referee_id = f.referee_id WHERE r.referee_name = :name AND " + _WHERE,
               {"name": name})
    if row is None or not row[3]:
        return None
    return {"name": name, "matches": int(row[3]), "cards_pg": float(row[0]), "fouls_pg": float(row[1]),
            "reds_pg": float(row[2])}


def reference_means(competition_name: Optional[str], min_matches: int = 40) -> dict:
    if competition_name:
        row = _run(_AGG + "JOIN dim_competition c ON c.competition_id = f.competition_id "
                   "WHERE c.competition_name = :name AND " + _WHERE, {"name": competition_name})
        if row is not None and row[3] and int(row[3]) >= int(min_matches):
            return {"cards_pg": float(row[0]), "fouls_pg": float(row[1]), "reds_pg": float(row[2]),
                    "source": "base propia"}
    row = _run(_AGG + "WHERE " + _WHERE, {})
    if row is not None and row[3] and int(row[3]) >= int(min_matches):
        return {"cards_pg": float(row[0]), "fouls_pg": float(row[1]), "reds_pg": float(row[2]),
                "source": "base global"}
    return {**REF_DEFAULTS, "source": "por defecto"}


def _factor(value: float, n: float, ref: float, k: float) -> float:
    if not ref or not np.isfinite(ref) or ref <= 0:
        return 1.0
    shrunk = (n * value + k * ref) / (n + k)
    return float(np.clip(shrunk / ref, *FACTOR_CLIP))


def referee_factors(profile: Optional[dict], reference: dict, manual_cards_pg: Optional[float] = None,
                    k: float = 8.0) -> dict:
    """Factor multiplicativo por familia = (n·árbitro + k·referencia)/(n+k)/referencia, acotado a [0.75, 1.35]."""
    out = {"cards": 1.0, "fouls": 1.0, "reds": 1.0, "source": "sin datos", "n": 0}
    if profile:
        n = int(profile["matches"])
        out["cards"] = _factor(profile["cards_pg"], n, reference["cards_pg"], k)
        out["fouls"] = _factor(profile["fouls_pg"], n, reference["fouls_pg"], k)
        out["reds"] = _factor(profile["reds_pg"], n, reference["reds_pg"], k)
        out.update({"source": "historial", "n": n})
    if manual_cards_pg is not None:
        out["cards"] = _factor(float(manual_cards_pg), MANUAL_N, reference["cards_pg"], k)
        out.update({"source": "manual", "n": MANUAL_N})
    return out
