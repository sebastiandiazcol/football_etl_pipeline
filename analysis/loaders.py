# analysis/loaders.py
"""Lectura de la capa Gold con nombres legibles (equipo, rival, jugador, competición, árbitro).

Toda consulta usa parámetros bind. Ningún módulo de `analysis/` importa Streamlit.
"""
from __future__ import annotations

from typing import Iterable, List, Optional, Set

import pandas as pd
from sqlalchemy import bindparam, text

from db.database import engine_gold


def _short_competition(name: Optional[str]) -> str:
    try:
        from analysis.context import short_competition_name
    except ImportError:  # pragma: no cover - solo hasta que exista analysis.context
        return name or "Desconocida"
    return short_competition_name(name)


def _date_from_key(date_key: pd.Series) -> pd.Series:
    as_text = date_key.astype("Int64").astype("string")
    return pd.to_datetime(as_text, format="%Y%m%d", errors="coerce")


_SAMPLE_SQL = """
SELECT f.*,
       t.team_name           AS team_name,
       o.team_name           AS opponent_name,
       c.competition_name    AS competition_name,
       c.tier                AS competition_tier,
       r.referee_name        AS referee_name
FROM fact_team_match f
LEFT JOIN dim_team        t ON t.team_id = f.team_id
LEFT JOIN dim_team        o ON o.team_id = f.opponent_id
LEFT JOIN dim_competition c ON c.competition_id = f.competition_id
LEFT JOIN dim_referee     r ON r.referee_id = f.referee_id
WHERE f.team_id = :team_id
"""


def load_team_sample(team_id: int, n: int, exclude_match_id: Optional[int] = None,
                     before_date: Optional[pd.Timestamp] = None) -> pd.DataFrame:
    """Las `n` filas más recientes (por fecha) del equipo, con nombres y `rank_recent` (0 = más reciente).

    `exclude_match_id` saca el partido que se analiza (si ya se jugó). `before_date` deja solo partidos anteriores
    a esa fecha (análisis retrospectivo sin mirar al futuro; las filas sin fecha quedan fuera). En vivo, filas sin
    fecha solo entran si faltan partidos fechados para completar `n`, y van al final. Filas sin marcador no entran.
    """
    df = pd.read_sql(text(_SAMPLE_SQL), engine_gold, params={"team_id": int(team_id)})
    if not df.empty:                                        # sin marcador no hay partido que analizar
        df = df[df["goals_for"].notna() & df["goals_against"].notna()]
    if exclude_match_id is not None and not df.empty:
        df = df[df["match_id"] != int(exclude_match_id)]
    if before_date is not None and not df.empty:
        dates = _date_from_key(df["date_key"])
        cutoff = pd.Timestamp(before_date).normalize()
        df = df[dates.notna() & (dates < cutoff)]          # sin fecha no se sabe si es anterior: fuera
    if df.empty:
        df = df.copy()
        df["match_date"] = pd.Series(dtype="datetime64[ns]")
        df["competition_short"] = pd.Series(dtype="string")
        df["rank_recent"] = pd.Series(dtype="int64")
        return df

    df = df.copy()
    df["match_date"] = _date_from_key(df["date_key"])
    dated = df[df["match_date"].notna()].sort_values(["match_date", "match_id"]).tail(int(n))
    undated = df[df["match_date"].isna()].sort_values("match_id")
    if len(dated) < n:
        undated = undated.head(int(n) - len(dated))
    else:
        undated = undated.iloc[0:0]
    sample = pd.concat([dated, undated], ignore_index=True)
    # rank 0 = más reciente entre los fechados; los sin fecha quedan como los más antiguos
    ranks = list(range(len(dated) - 1, -1, -1)) + list(range(len(dated), len(dated) + len(undated)))
    sample["rank_recent"] = ranks
    sample["competition_short"] = sample["competition_name"].map(_short_competition)
    from analysis.models import add_card_points

    return add_card_points(sample)


def existing_match_ids(team_id: int) -> Set[int]:
    with engine_gold.connect() as conn:
        rows = conn.execute(
            text("SELECT match_id FROM fact_team_match WHERE team_id = :team_id"), {"team_id": int(team_id)}
        ).fetchall()
    return {int(r[0]) for r in rows}


def team_name(team_id: int) -> Optional[str]:
    with engine_gold.connect() as conn:
        row = conn.execute(
            text("SELECT team_name FROM dim_team WHERE team_id = :team_id"), {"team_id": int(team_id)}
        ).fetchone()
    return None if row is None else row[0]


def _in_query(sql: str, name: str, values: Iterable[int]) -> tuple:
    stmt = text(sql).bindparams(bindparam(name, expanding=True))
    return stmt, {name: [int(v) for v in values]}


_PLAYERS_SQL = """
SELECT fp.*,
       dp.player_name   AS player_name,
       dt.team_name     AS team_name,
       op.team_name     AS opponent_name
FROM fact_player_match fp
LEFT JOIN dim_player dp ON dp.player_id = fp.player_id
LEFT JOIN dim_team   dt ON dt.team_id = fp.team_id
LEFT JOIN fact_team_match ftm ON ftm.match_id = fp.match_id AND ftm.team_id = fp.team_id
LEFT JOIN dim_team   op ON op.team_id = ftm.opponent_id
WHERE fp.team_id IN :team_ids
"""


_CHECKS_SQL = """
SELECT match_id, team_id, "check", stat, detail
FROM data_check
WHERE match_id IN :match_ids
ORDER BY match_id, team_id, "check", stat
"""


def load_data_checks(match_ids: List[int]) -> pd.DataFrame:
    """Controles que no cuadraron en esos partidos; lo marcado ya está nulo en las tablas de hechos."""
    if not match_ids:
        return pd.DataFrame(columns=["match_id", "team_id", "check", "stat", "detail"])
    stmt, params = _in_query(_CHECKS_SQL, "match_ids", match_ids)
    return pd.read_sql(stmt, engine_gold, params=params)


def load_players(team_ids: List[int]) -> pd.DataFrame:
    if not team_ids:
        return pd.DataFrame()
    stmt, params = _in_query(_PLAYERS_SQL, "team_ids", team_ids)
    df = pd.read_sql(stmt, engine_gold, params=params)
    if not df.empty:
        df["match_date"] = _date_from_key(df["date_key"])
    return df


_SHOTS_SQL = """
SELECT s.*,
       dp.player_name AS player_name,
       dt.team_name   AS team_name,
       op.team_name   AS opponent_name
FROM fact_shot s
LEFT JOIN dim_player dp ON dp.player_id = s.player_id
LEFT JOIN dim_team   dt ON dt.team_id = s.team_id
LEFT JOIN dim_team   op ON op.team_id = s.opponent_id
WHERE s.team_id IN :team_ids
"""


def load_shots(team_ids: List[int]) -> pd.DataFrame:
    if not team_ids:
        return pd.DataFrame()
    stmt, params = _in_query(_SHOTS_SQL, "team_ids", team_ids)
    df = pd.read_sql(stmt, engine_gold, params=params)
    if not df.empty:
        df["match_date"] = _date_from_key(df["date_key"])
    return df


_EVENTS_SQL = """
SELECT e.*,
       dt.team_name   AS team_name,
       dp.player_name AS primary_player_name
FROM fact_event e
LEFT JOIN dim_team   dt ON dt.team_id = e.team_id
LEFT JOIN dim_player dp ON dp.player_id = e.primary_player_id
WHERE e.match_id IN :match_ids
"""


def load_events(match_ids: List[int]) -> pd.DataFrame:
    if not match_ids:
        return pd.DataFrame(columns=["match_id", "team_id", "minute", "is_goal", "is_yellow", "is_red", "is_sub"])
    stmt, params = _in_query(_EVENTS_SQL, "match_ids", match_ids)
    return pd.read_sql(stmt, engine_gold, params=params)


def load_referee_history(referee_name: Optional[str]) -> Optional[dict]:
    """Resumen del árbitro con las mismas filas que su perfil (`analysis.referee`), no con otra tabla."""
    from analysis.referee import referee_profile

    p = referee_profile(referee_name)
    if p is None:
        return None
    return {"matches_refereed": p["matches"], "avg_yellow_cards": p["cards_pg"], "avg_red_cards": p["reds_pg"]}