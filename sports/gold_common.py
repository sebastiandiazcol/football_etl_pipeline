# sports/gold_common.py
"""Piezas de Gold compartidas por NBA y NHL: lectura de Silver, una fila por equipo y partido, estadísticas a lo
ancho y descanso (solo con partidos anteriores: nunca se usa información posterior al partido)."""
from __future__ import annotations

import logging
from collections import defaultdict
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd
from sqlalchemy import types as sqltypes

log = logging.getLogger(__name__)

GAME_COLS = ["game_id", "season_num", "game_type", "in_model", "is_playoffs", "start_utc", "start_local", "went_ot",
             "ot_periods", "went_so", "status_group"]
# Tipo de cada columna de Gold, fijo. Sin esto pandas lo decide con lo que traiga el lote (una cuenta sin nulos sale
# BIGINT y con un nulo FLOAT), y la base externa copia el tipo de aquí: quedaría distinto según publique primero la
# actualización automática (pocos partidos) o el PC (todos). Enteros, sí/no y textos se listan; todo otro número es
# FLOAT. Son los tipos que ya tiene la base completa.
INT_COLUMNS = ("game_id", "team_id", "opp_id", "player_id", "season_num", "in_model", "is_playoffs", "went_ot", "ot_periods",
               "went_so", "status_group", "rest_days")
BOOL_COLUMNS = ("is_home", "b2b", "three_in_four", "started", "is_goalie", "excluded")
TEXT_COLUMNS = ("game_type", "start_utc", "start_local", "name", "position", "position_group", "position_role",
                "quality_flags", "stat", "check", "detail", "rule")


def read_silver(engine, table: str) -> pd.DataFrame:
    return pd.read_sql(f"select * from {table}", engine)


def team_rows(games: pd.DataFrame) -> pd.DataFrame:
    """Dos filas por partido finalizado (local y visitante) con marcador propio y del rival."""
    g = games[games["status_group"] == 4]
    common = g[GAME_COLS]
    home = common.assign(team_id=g["home_id"], opp_id=g["away_id"], is_home=True, score=g["home_score"],
                         opp_score=g["away_score"], score_reg=g["home_reg"], opp_score_reg=g["away_reg"])
    away = common.assign(team_id=g["away_id"], opp_id=g["home_id"], is_home=False, score=g["away_score"],
                         opp_score=g["home_score"], score_reg=g["away_reg"], opp_score_reg=g["home_reg"])
    return pd.concat([home, away], ignore_index=True)


def wide_stats(stats: pd.DataFrame, id_cols: list, names: Dict[str, str], ratio_keys: Iterable[str],
               clock_keys: Dict[str, str] = None) -> pd.DataFrame:
    """Formato largo → ancho. `names`: columna → nombre de la API. Ratios («7/22») dan `<k>m` y `<k>a`; los relojes
    («31:43») van en segundos con el nombre de `clock_keys` (por defecto `min` → `seconds`)."""
    clock_keys = {"min": "seconds"} if clock_keys is None else clock_keys
    ratio_keys = set(ratio_keys)
    out = stats[id_cols].drop_duplicates().reset_index(drop=True)
    for key, api_name in names.items():
        sub = stats[stats["stat_name"] == api_name].drop_duplicates(subset=id_cols)
        if key in ratio_keys:
            cols = sub[id_cols + ["made", "attempted"]].rename(columns={"made": f"{key}m", "attempted": f"{key}a"})
        elif key in clock_keys:
            cols = sub[id_cols + ["seconds"]].rename(columns={"seconds": clock_keys[key]})
        else:
            cols = sub[id_cols + ["num"]].rename(columns={"num": key})
        out = out.merge(cols, on=id_cols, how="left")
    return out


def null_empty_sheets(df: pd.DataFrame, cols: Iterable[str], anchor: str) -> pd.DataFrame:
    """Un partido terminado en el que un equipo no tiene ni un tiro (`anchor` en 0), o en el que todo lo que trae la
    hoja es 0, no existe: es una hoja vacía de la fuente (NHL 4862916, pretemporada: todo en 0 salvo un saque, con
    marcador 4-2). Se deja en nulo entera: dato faltante, nunca 0."""
    present = [c for c in cols if c in df.columns]
    if anchor not in df.columns or not present or df.empty:
        return df
    values = df[present].apply(pd.to_numeric, errors="coerce")
    all_zero = values.fillna(0).eq(0).all(axis=1) & values.notna().any(axis=1)
    empty = pd.to_numeric(df[anchor], errors="coerce").eq(0) | all_zero
    if empty.any():
        df = df.copy()
        df.loc[empty, present] = np.nan
    return df


CALENDAR_COLS = ["team_id", "game_id", "start_utc", "start_local"]


def _team_calendar(df: pd.DataFrame, schedule: Optional[pd.DataFrame], stored: Optional[pd.DataFrame] = None) -> Dict[int, pd.DataFrame]:
    """Partidos conocidos de cada equipo: los de Gold, los del calendario listado y los que ya están en la base externa
    (sin repetir partido)."""
    parts = [df[CALENDAR_COLS]]
    if schedule is not None and len(schedule):
        for side in ("home_id", "away_id"):
            parts.append(schedule[[side, "game_id", "start_utc", "start_local"]].rename(columns={side: "team_id"}))
    if stored is not None and len(stored):
        parts.append(stored[CALENDAR_COLS])
    cal = pd.concat(parts, ignore_index=True).dropna(subset=["team_id", "start_utc"])
    cal["start_utc"] = pd.to_datetime(cal["start_utc"])
    cal = cal.drop_duplicates(["team_id", "game_id"], keep="first")
    cal["date"] = pd.to_datetime(cal["start_local"].astype(str).str[:10], errors="coerce")
    return {int(t): g.sort_values("start_utc") for t, g in cal.groupby("team_id")}


def _joined(stretches: List[Tuple]) -> List[Tuple]:
    """Tramos que se pisan o se tocan, unidos en uno."""
    out: List[Tuple] = []
    for start, end in sorted(stretches):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out


def _known_stretches(coverage: Optional[pd.DataFrame], stored: Optional[pd.DataFrame]) -> Dict[int, List[Tuple]]:
    """Por equipo, los tramos de tiempo en que su calendario se conoce completo: los de `schedule_coverage` (un listado
    seguido) y, si hay base externa, desde su primer partido guardado allí hasta el INICIO del último día guardado
    (esa base se llena con todos los partidos de la competición; su último día puede estar a medias). Del equipo que
    sí tiene partido guardado ese último día se sabe hasta ese partido: nadie juega dos veces el mismo día."""
    known: Dict[int, List[Tuple]] = defaultdict(list)
    if coverage is not None and len(coverage):
        c = coverage.assign(start_utc=pd.to_datetime(coverage["start_utc"]), end_utc=pd.to_datetime(coverage["end_utc"]))
        for team, start, end in zip(c["team_id"], c["start_utc"], c["end_utc"]):
            if pd.notna(team) and pd.notna(start) and pd.notna(end):
                known[int(team)].append((start, end))
    if stored is not None and len(stored):
        s = stored.assign(start_utc=pd.to_datetime(stored["start_utc"]),
                          day=pd.to_datetime(stored["start_local"].astype(str).str[:10], errors="coerce"))
        s = s.dropna(subset=["team_id", "start_utc", "day"])
        if len(s):
            limit = s.loc[s["day"] == s["day"].max(), "start_utc"].min()
            span = s.groupby("team_id")["start_utc"].agg(["min", "max"])
            for team, first, last in zip(span.index, span["min"], span["max"]):
                known[int(team)].append((first, max(limit, last)))
    return {team: _joined(stretches) for team, stretches in known.items()}


def read_stored_calendar(cfg) -> Optional[pd.DataFrame]:
    """Partidos que ya están en la base externa (equipo, partido, inicio). None si no hay base externa o todavía no
    guarda partidos de este deporte. Si está configurada y no se pudo leer, lanza `remote.RemoteUnavailable`."""
    from sports import remote

    if remote.remote_engine() is None:
        return None
    ids = remote.remote_game_ids(cfg)
    tg = remote.read_all_team_games(cfg, strict=True)
    if tg.empty or not ids or not all(c in tg.columns for c in CALENDAR_COLS):
        return None
    return tg.loc[tg["game_id"].isin(ids), CALENDAR_COLS].reset_index(drop=True)


def stored_calendar(cfg) -> Optional[pd.DataFrame]:
    """El calendario guardado en la base externa (`read_stored_calendar`), para calcular el descanso con el partido
    anterior de cada equipo aunque no esté en esta máquina (la actualización automática arranca con la carpeta vacía).
    None si no hay base externa o no se pudo leer: entonces el descanso sale solo de los tramos listados, como siempre."""
    from sports import remote

    try:
        return read_stored_calendar(cfg)
    except remote.RemoteUnavailable as exc:
        log.warning("Descanso sin la base externa (%s): %s", cfg.key, exc)
        return None


def add_rest(df: pd.DataFrame, schedule: Optional[pd.DataFrame] = None, coverage: Optional[pd.DataFrame] = None,
             stored: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """rest_days (días completos desde el partido anterior del equipo), b2b y three_in_four (3+ partidos en las 4
    noches que terminan en esta). Solo mira hacia atrás y solo responde si el calendario del equipo se conoce completo
    en ese tramo (`_known_stretches`: listados seguidos y, con `stored`, lo que ya hay en la base externa); si no,
    nulo: nunca un número sacado de los partidos que casualmente se bajaron. `stored`: `stored_calendar(cfg)`."""
    df = df.copy()
    cal = _team_calendar(df, schedule, stored)
    cov = _known_stretches(coverage, stored)

    def covered(team, a, b) -> bool:
        return any(s <= a and e >= b for s, e in cov.get(int(team), []))

    rest, b2b, three = [], [], []
    for team, gid, start, local in zip(df["team_id"], df["game_id"], pd.to_datetime(df["start_utc"]), df["start_local"]):
        games = cal.get(int(team))
        day = pd.to_datetime(str(local)[:10], errors="coerce")
        prev = games[(games["start_utc"] < start) & (games["game_id"] != gid)] if games is not None else None
        if prev is not None and len(prev) and covered(team, prev["start_utc"].iloc[-1], start) and pd.notna(day):
            r = int((day - prev["date"].iloc[-1]).days - 1)
            rest.append(r)
            b2b.append(r == 0)
        else:
            rest.append(None)
            b2b.append(None)
        if games is not None and pd.notna(day) and covered(team, start - pd.Timedelta(days=3, hours=12), start):
            window = games[(games["date"] <= day) & (games["date"] >= day - pd.Timedelta(days=3)) & (games["start_utc"] <= start)]
            three.append(len(window) >= 3)
        else:
            three.append(None)
    df["rest_days"] = pd.array(rest, dtype="Int64")
    df["b2b"] = pd.array(b2b, dtype="boolean")
    df["three_in_four"] = pd.array(three, dtype="boolean")
    return df


def column_types(frame: pd.DataFrame) -> Dict[str, object]:
    """Tipo SQL declarado de cada columna de una tabla de Gold (ver `INT_COLUMNS`). Una columna de texto o de fechas que
    no esté en las listas se deja a pandas."""
    out: Dict[str, object] = {}
    for col in frame.columns:
        kind = frame[col].dtype.kind
        if col in INT_COLUMNS:
            if kind in "iuf":
                out[col] = sqltypes.BigInteger()
        elif col in BOOL_COLUMNS:
            if kind in "bO":
                out[col] = sqltypes.Boolean()
        elif col in TEXT_COLUMNS:
            if kind in "OUS":
                out[col] = sqltypes.Text()
        elif kind in "iuf":
            out[col] = sqltypes.Float()
    return out


def write_gold(engine, frames: Dict[str, pd.DataFrame]) -> Dict[str, int]:
    for name, frame in frames.items():
        frame.to_sql(name, engine, if_exists="replace", index=False, dtype=column_types(frame))
    return {name: len(frame) for name, frame in frames.items()}
