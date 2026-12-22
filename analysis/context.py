# analysis/context.py
"""Contexto de cada partido de la muestra: tier de competición, recencia, sede, descanso.

Peso de contexto por fila: w_ctx = recencia × sede × tier. Nunca importa Streamlit.
"""
from __future__ import annotations

import unicodedata
from datetime import datetime
from typing import Optional

import numpy as np
import pandas as pd

TIER_WEIGHTS = {1: 1.0, 2: 0.85, 3: 0.9, 4: 0.5}
LOWER_DIVISION_WEIGHT = 0.5      # copa contra rival de división inferior. Prueba de 98 partidos: sin mejora ni daño claros
MIN_LEAGUE_TEAMS = 15            # equipos de liga conocidos del país para poder decir que un rival es de otra división
DEFAULT_HALF_LIFE = 6.0
AWAY_VENUE_WEIGHT = 0.6

_TIER4_KEYWORDS = ("amistoso", "friendly", "sub ", "sub-", "u19", "u20", "u21", "u23", "reserv", "juvenil", "youth")
_TIER3_KEYWORDS = ("champions", "libertadores", "sudamericana", "europa", "conference", "concacaf", "afc", "caf ", "caf,")
_TIER2_KEYWORDS = ("copa", "cup", "pokal", "coppa", "coupe", "taca", "taça", "supercopa", "super cup")


def _normalize(text: Optional[str]) -> str:
    if not isinstance(text, str) or not text:
        return ""
    stripped = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in stripped if not unicodedata.combining(ch)).lower().strip()


def competition_tier(name: Optional[str]) -> int:
    """1 liga, 2 copa, 3 internacional de clubes, 4 amistoso/juvenil/reserva."""
    n = _normalize(name)
    if not n:
        return 1
    padded = f" {n} "
    if any(k in padded for k in _TIER4_KEYWORDS):
        return 4
    if any(k in padded for k in _TIER3_KEYWORDS):
        return 3
    if any(k in padded for k in _TIER2_KEYWORDS):
        return 2
    return 1


def is_official(name: Optional[str]) -> bool:
    """Liga, copa o internacional; no amistosos, juveniles ni reservas."""
    return competition_tier(name) <= 3


def short_competition_name(name: Optional[str]) -> str:
    """'España, LaLiga' → 'LaLiga'. Sin coma devuelve el nombre tal cual."""
    if not isinstance(name, str) or not name.strip():
        return "Desconocida"
    short = (name.rsplit(",", 1)[1].strip() or name.strip()) if "," in name else name.strip()
    return short.split(" - ")[0].strip() or short           # la base guarda un nombre por torneo: la ronda sería la del último partido


def recency_weights(rank_recent: np.ndarray, half_life: float = DEFAULT_HALF_LIFE) -> np.ndarray:
    ranks = np.asarray(rank_recent, dtype=float)
    return np.power(0.5, ranks / float(half_life))


def venue_weights(is_home: np.ndarray, analyzing_home: bool) -> np.ndarray:
    home = np.asarray(is_home, dtype=float)
    matches_venue = home == (1.0 if analyzing_home else 0.0)
    return np.where(matches_venue, 1.0, AWAY_VENUE_WEIGHT)


def tier_weights(tier: pd.Series) -> np.ndarray:
    t = pd.to_numeric(tier, errors="coerce").fillna(1).astype(int)
    return t.map(TIER_WEIGHTS).fillna(1.0).to_numpy(dtype=float)


def context_weights(df: pd.DataFrame, analyzing_home: bool, half_life: float = DEFAULT_HALF_LIFE) -> pd.Series:
    if df.empty:
        return pd.Series(dtype=float, index=df.index)
    w = recency_weights(df["rank_recent"].to_numpy(), half_life)
    w = w * venue_weights(df["is_home"].to_numpy(), analyzing_home)
    if "competition_tier" in df.columns:
        w = w * tier_weights(df["competition_tier"])
        if "lower_division" in df.columns:
            lower = df["lower_division"].fillna(False).to_numpy(dtype=bool)
            w = np.where(lower, w * LOWER_DIVISION_WEIGHT / TIER_WEIGHTS[2], w)
    return pd.Series(w, index=df.index, name="w_ctx")


def mark_lower_division(df: pd.DataFrame) -> pd.DataFrame:
    """Columna `lower_division`: partido de copa contra un rival que nunca aparece en la liga de ese país. En liga un
    equipo grande marca 1,50 goles por partido y contra estos rivales 3,16. Si la base conoce menos de
    `MIN_LEAGUE_TEAMS` equipos de esa liga, no se marca nada."""
    from sqlalchemy import text

    from db.database import engine_gold

    out = df.assign(lower_division=False)
    if df.empty or not {"competition_tier", "competition_name", "opponent_id"} <= set(df.columns):
        return out
    cup = pd.to_numeric(df["competition_tier"], errors="coerce") == 2
    if not cup.any():
        return out
    rows = pd.read_sql(text("SELECT c.competition_name, f.team_id, f.opponent_id FROM fact_team_match f "
                            "JOIN dim_competition c ON c.competition_id = f.competition_id WHERE c.tier = 1"), engine_gold)
    country = lambda s: s.astype(str).str.split(",").str[0].str.strip()  # noqa: E731
    known = {c: set(g["team_id"]) | set(g["opponent_id"]) for c, g in rows.groupby(country(rows["competition_name"]))}
    out["lower_division"] = [bool(k and len(known.get(c, ())) >= MIN_LEAGUE_TEAMS and o not in known[c])
                             for k, c, o in zip(cup, country(df["competition_name"]), df["opponent_id"])]
    return out


def rest_days(df: pd.DataFrame) -> pd.Series:
    """Días desde el partido anterior (orden cronológico). NaN en el primero y en fechas faltantes."""
    if df.empty or "match_date" not in df.columns:
        return pd.Series(dtype=float, index=df.index)
    dates = pd.to_datetime(df["match_date"])
    order = dates.sort_values().index
    diffs = dates.loc[order].diff().dt.days.astype(float)
    return diffs.reindex(df.index).rename("rest_days")


def days_to_fixture(df: pd.DataFrame, fixture_date: Optional[datetime]) -> Optional[int]:
    if fixture_date is None or df.empty or "match_date" not in df.columns:
        return None
    last = pd.to_datetime(df["match_date"]).max()
    if pd.isna(last):
        return None
    return int((pd.Timestamp(fixture_date).normalize() - last.normalize()).days)
