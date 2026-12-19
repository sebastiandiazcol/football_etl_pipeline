# analysis/observed.py
"""Frecuencia observada de un mercado en los partidos oficiales de cada equipo (sin modelo de por medio).

Para cada clave de mercado se cuenta en cuántos partidos de la muestra se habría cumplido, por separado para el
equipo local y para el visitante: "12 de 17". Se usa la misma liquidación que el registro de predicciones
(`tracking.outcome`), poniendo a cada equipo en el papel que tendrá en el partido analizado: en la muestra del
local el equipo es «local» del mercado; en la del visitante es «visitante» (se intercambian a favor / en contra).
Así "Gana el local" cuenta victorias del local en su muestra y derrotas del visitante en la suya.

Solo partidos oficiales (se excluyen amistosos, juveniles y reservas). Un partido sin el dato necesario (sin
estadísticas, sin marcador al descanso) o con apuesta nula no cuenta en el total. Sin ponderar: son conteos.
"""
from __future__ import annotations

from typing import Iterable, List

import numpy as np
import pandas as pd

from analysis import tracking

OBSERVED_COLUMNS = ["market_key", "obs_home_hits", "obs_home_n", "obs_away_hits", "obs_away_n", "obs_rate",
                    "obs_venue_hits", "obs_venue_n", "obs_venue_rate"]
MINOR_TIER = 4


def official_rows(sample: pd.DataFrame) -> pd.DataFrame:
    """Filas de competición oficial: todo menos el tier 4 (amistoso, juvenil, reserva)."""
    if sample is None or sample.empty:
        return pd.DataFrame() if sample is None else sample
    if "competition_tier" in sample.columns:
        tier = pd.to_numeric(sample["competition_tier"], errors="coerce")
    else:
        tier = pd.Series(np.nan, index=sample.index)
    if "competition_name" in sample.columns and tier.isna().any():
        from analysis.context import competition_tier

        tier = tier.fillna(sample["competition_name"].map(competition_tier))
    return sample[tier.fillna(1).astype(int) != MINOR_TIER]


def _swap_sides(sample: pd.DataFrame) -> pd.DataFrame:
    """Intercambia las columnas `_for` y `_against`: el equipo de la muestra pasa a ser el «visitante» del mercado."""
    rename = {}
    for col in sample.columns:
        if col.endswith("_for"):
            rename[col] = col[: -len("_for")] + "_against"
        elif col.endswith("_against"):
            rename[col] = col[: -len("_against")] + "_for"
    return sample.rename(columns=rename)


def _rows(sample: pd.DataFrame) -> List[pd.Series]:
    return [row for _, row in sample.iterrows()]


def _count(key: str, rows: List[pd.Series]) -> tuple:
    hits = n = 0
    for row in rows:
        res = tracking.outcome(key, row)
        if res is None:
            continue
        n += 1
        hits += int(res)
    return hits, n


def observed_frequencies(keys: Iterable[str], home_sample: pd.DataFrame, away_sample: pd.DataFrame) -> pd.DataFrame:
    """Una fila por clave con aciertos y partidos válidos de cada equipo y la tasa conjunta (`obs_rate`)."""
    home_rows = _rows(official_rows(home_sample)) if home_sample is not None and not home_sample.empty else []
    away_rows = _rows(_swap_sides(official_rows(away_sample))) if away_sample is not None and not away_sample.empty else []
    at = lambda rows, flag: [r for r in rows if pd.to_numeric(r.get("is_home"), errors="coerce") == flag]  # noqa: E731
    home_venue, away_venue = at(home_rows, 1), at(away_rows, 0)       # el local en casa, el visitante fuera
    out = []
    for key in dict.fromkeys(str(k) for k in keys):
        hh, hn = _count(key, home_rows)
        ah, an = _count(key, away_rows)
        vh, vn = _count(key, home_venue)
        wh, wn = _count(key, away_venue)
        total = hn + an
        out.append({"market_key": key, "obs_home_hits": hh, "obs_home_n": hn, "obs_away_hits": ah, "obs_away_n": an,
                    "obs_rate": (hh + ah) / total if total > 0 else float("nan"),
                    "obs_venue_hits": vh + wh, "obs_venue_n": vn + wn,
                    "obs_venue_rate": (vh + wh) / (vn + wn) if vn + wn > 0 else float("nan")})
    return pd.DataFrame(out, columns=OBSERVED_COLUMNS)
