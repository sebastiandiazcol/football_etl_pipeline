# analysis/league.py
"""Priors por liga, corrección entre ligas y liga dominante de una muestra. Sin Streamlit.

El prior de goles de una liga sale de sus resultados completos anteriores al partido (`analysis/league_table.py`); si no
están, de los partidos de esa competición en la propia base (Gold), con al menos `min_matches`; si no, de la tabla
`config/leagues.py` (valores aproximados); si la liga no se reconoce, del prior por defecto.
"""
from __future__ import annotations

import re
from typing import Optional

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from analysis import models as m
from analysis.context import _normalize, competition_tier
from config.leagues import COUNTRY_ALIASES, DEFAULT_PRIOR, LEAGUES

FACTOR_CLIP = (0.80, 1.25)


LOWER_DIVISION_MARKERS = {"2", "3", "ii", "iii", "b", "c", "segunda", "second", "tercera", "next"}


def _tokens(text_: str) -> list:
    """Letras y dígitos como fichas separadas: "LaLiga2" -> ["laliga", "2"]; "2. Bundesliga" -> ["2", "bundesliga"]."""
    return re.findall(r"[a-z]+|\d+", _normalize(text_))


def _has_phrase(tokens: list, phrase: str) -> bool:
    ph = _tokens(phrase)
    n = len(ph)
    return n > 0 and any(tokens[i:i + n] == ph for i in range(len(tokens) - n + 1))


def league_entry(competition_name: Optional[str]) -> Optional[dict]:
    """Primera entrada cuyo país (si lo tiene) y alguna palabra clave aparecen como fichas completas del nombre.

    Un nombre con marcador de división inferior ("2", "II", "B", "segunda"...) solo puede resolver a entradas de
    segunda división; si no hay ninguna, devuelve None (prior por defecto, sin corrección entre ligas).
    """
    tokens = _tokens(competition_name or "")
    if not tokens:
        return None
    lower = bool(LOWER_DIVISION_MARKERS & set(tokens))
    for entry in LEAGUES:
        if lower and not entry.get("second"):
            continue
        country = entry.get("country") or ""
        if country and not any(_has_phrase(tokens, a) for a in COUNTRY_ALIASES.get(country, (country,))):
            continue
        if any(_has_phrase(tokens, k) for k in entry["keywords"]):
            return entry
    return None


def gold_league_means(competition_name: str, min_matches: int = 40, before_date=None) -> Optional[dict]:
    """Goles medios de local y visitante en la base (una fila por partido: la del local). None si n < min_matches.
    `before_date` deja solo partidos anteriores a esa fecha (análisis retrospectivo sin mirar al futuro)."""
    from db.database import engine_gold

    sql = text(
        "SELECT AVG(f.goals_for), AVG(f.goals_against), COUNT(*) FROM fact_team_match f "
        "JOIN dim_competition c ON c.competition_id = f.competition_id "
        "WHERE c.competition_name = :name AND f.is_home = 1 AND f.goals_for IS NOT NULL AND f.goals_against IS NOT NULL"
        + (" AND f.date_key < :cutoff" if before_date is not None else "")
    )
    params = {"name": competition_name}
    if before_date is not None:
        import pandas as pd

        params["cutoff"] = int(pd.Timestamp(before_date).strftime("%Y%m%d"))
    try:
        with engine_gold.connect() as conn:
            row = conn.execute(sql, params).fetchone()
    except SQLAlchemyError:
        return None
    if row is None or not row[2] or int(row[2]) < int(min_matches):
        return None
    return {"home": float(row[0]), "away": float(row[1]), "n": int(row[2])}


def uses_full_league(competition_name: Optional[str]) -> bool:
    """Ligas e internacionales. Las primeras rondas de una copa enfrentan a aficionados en casa contra profesionales: su
    promedio no sirve para dos equipos de primera."""
    return competition_tier(competition_name) in (1, 3)


def league_prior(competition_name: Optional[str], use_gold: bool = True, before_date=None,
                 competition_id: Optional[int] = None, before_utc=None) -> dict:
    if competition_id is not None and before_utc is not None and uses_full_league(competition_name):
        from analysis.league_table import league_goal_means_before

        means = league_goal_means_before(competition_id, before_utc)
        if means is not None:
            return {**means, "source": "liga completa"}
    if use_gold and competition_name:
        means = gold_league_means(competition_name, before_date=before_date)
        if means is not None:
            return {**means, "source": "base propia"}
    entry = league_entry(competition_name)
    if entry is not None:
        return {"home": entry["home"], "away": entry["away"], "source": "tabla", "n": 0}
    return {"home": DEFAULT_PRIOR[0], "away": DEFAULT_PRIOR[1], "source": "por defecto", "n": 0}


def period_priors(prior: dict) -> dict:
    """Promedio de liga del partido y de cada mitad: las mitades, con la parte típica del 1T (`models.first_half_goal_share`)."""
    h, a = float(prior["home"]), float(prior["away"])
    first = m.first_half_goal_share()
    return {
        "ft": (h, a),
        "ht": (first * h, first * a),
        "2h": ((1.0 - first) * h, (1.0 - first) * a),
    }


def dominant_league(sample: pd.DataFrame, w: pd.Series) -> Optional[str]:
    """Competición de liga (tier 1) con más peso en la muestra; None si no hay filas de liga."""
    if sample is None or sample.empty or "competition_name" not in sample.columns:
        return None
    weights = np.asarray(w, dtype=float)
    totals: dict = {}
    for name, wt in zip(sample["competition_name"], weights):
        if not isinstance(name, str) or not name or competition_tier(name) != 1 or not np.isfinite(wt):
            continue
        totals[name] = totals.get(name, 0.0) + float(wt)
    if not totals:
        return None
    return max(totals, key=totals.get)


def cross_league(home_league: Optional[str], away_league: Optional[str]) -> dict:
    """Factores multiplicativos de λ cuando los equipos vienen de ligas de distinta calidad."""
    differs = home_league != away_league
    if home_league is None or away_league is None:
        return {"differs": bool(differs), "factor_home": 1.0, "factor_away": 1.0, "applied": False,
                "strength_home": None, "strength_away": None,
                "note": "No se pudo determinar la liga dominante de uno de los equipos: no se aplica corrección entre ligas."}
    out = {"differs": bool(differs), "factor_home": 1.0, "factor_away": 1.0, "applied": False,
           "strength_home": None, "strength_away": None, "note": ""}
    if not differs:
        out["note"] = "Ambos equipos vienen de la misma liga."
        return out
    eh, ea = league_entry(home_league), league_entry(away_league)
    if eh is None or ea is None:
        out["note"] = "Ligas distintas, pero alguna no está en la tabla: no se aplica corrección."
        return out
    sh, sa = float(eh["strength"]), float(ea["strength"])
    rel = sh / sa
    lo, hi = FACTOR_CLIP
    out.update({
        "factor_home": float(np.clip(rel ** 0.5, lo, hi)),
        "factor_away": float(np.clip(rel ** -0.5, lo, hi)),
        "applied": True, "strength_home": sh, "strength_away": sa,
        "note": f"Corrección entre ligas (fuerza {sh:.2f} vs {sa:.2f}).",
    })
    return out
