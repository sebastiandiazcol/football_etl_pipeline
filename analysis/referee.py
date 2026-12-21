# analysis/referee.py
"""Perfil del árbitro y factores para tarjetas, faltas y rojas. Sin Streamlit.

Los totales por partido suman ambos equipos (se usa solo la fila del local de cada partido) y se excluyen las
filas con `stats_missing = 1`. Un partido sin el dato de faltas (o tarjetas) no entra en ese promedio: nulo no es 0.
"""
from __future__ import annotations

import logging
from typing import Optional

import numpy as np
import pandas as pd
from sqlalchemy.exc import SQLAlchemyError

REF_DEFAULTS = {"cards_pg": 4.2, "fouls_pg": 24.0, "reds_pg": 0.17}
FACTOR_CLIP = (0.75, 1.35)
MANUAL_N = 20
MIN_MATCHES = 10          # con menos partidos del árbitro el factor es 1.00

_FAMILIES = {"cards": "yellows", "fouls": "fouls", "reds": "reds"}

log = logging.getLogger(__name__)


def _rows() -> pd.DataFrame:
    """Partidos con árbitro (base externa + Gold local). Si la externa falla se usa lo local para mostrar; la
    exportación se bloquea aparte (`analysis.sample_guard.history_problem`)."""
    from analysis import referee_store

    try:
        return referee_store.load()
    except SQLAlchemyError:
        log.warning("Árbitros: no se pudo leer la base externa; solo Gold local")
        try:
            return referee_store.local_rows()
        except SQLAlchemyError:
            return pd.DataFrame(columns=referee_store.COLUMNS)


def _averages(rows: pd.DataFrame) -> dict:
    """{"cards_pg", "fouls_pg", "reds_pg"} y sus n; None si ningún partido trae el dato."""
    out = {}
    for fam, col in _FAMILIES.items():
        v = pd.to_numeric(rows[col], errors="coerce").dropna()
        out[f"{fam}_pg"], out[f"n_{fam}"] = (float(v.mean()) if len(v) else None), int(len(v))
    return out


def referee_profile(name: Optional[str]) -> Optional[dict]:
    if not name:
        return None
    rows = _rows()
    rows = rows[rows["referee_name"] == name]
    return None if rows.empty else {"name": name, "matches": int(len(rows)), **_averages(rows)}


def reference_means(competition_name: Optional[str], min_matches: int = 40) -> dict:
    rows = _rows()
    for part, source in ((rows[rows["competition_name"] == competition_name] if competition_name else rows.iloc[0:0],
                          "base propia"), (rows, "base global")):
        if len(part) and len(part) >= int(min_matches):
            avg = _averages(part)
            return {**{k: d if avg[k] is None else avg[k] for k, d in REF_DEFAULTS.items()}, "source": source}
    return {**REF_DEFAULTS, "source": "por defecto"}


def _factor(value: Optional[float], n: float, ref: float, k: float) -> float:
    if value is None or not np.isfinite(value) or n <= 0 or not ref or not np.isfinite(ref) or ref <= 0:
        return 1.0
    shrunk = (n * value + k * ref) / (n + k)
    return float(np.clip(shrunk / ref, *FACTOR_CLIP))


def referee_factors(profile: Optional[dict], reference: dict, manual_cards_pg: Optional[float] = None,
                    k: float = 8.0) -> dict:
    """Factor multiplicativo por familia = (n·árbitro + k·referencia)/(n+k)/referencia, acotado a [0.75, 1.35].
    Con menos de `MIN_MATCHES` partidos con ese dato, 1.00."""
    out = {"cards": 1.0, "fouls": 1.0, "reds": 1.0, "source": "sin datos", "n": 0}
    if profile:
        n = int(profile["matches"])
        for fam in ("cards", "fouls", "reds"):         # n propio de cada dato: los partidos sin faltas no cuentan ahí
            n_fam = int(profile.get(f"n_{fam}", n))
            if n_fam >= MIN_MATCHES:
                out[fam] = _factor(profile[f"{fam}_pg"], n_fam, reference[f"{fam}_pg"], k)
        out.update({"source": "historial" if n >= MIN_MATCHES else f"menos de {MIN_MATCHES} partidos: sin ajuste", "n": n})
    if manual_cards_pg is not None:
        out["cards"] = _factor(float(manual_cards_pg), MANUAL_N, reference["cards_pg"], k)
        out.update({"source": "manual", "n": MANUAL_N})
    return out
