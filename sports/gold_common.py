# sports/gold_common.py
"""Piezas de Gold compartidas por NBA y NHL: lectura de Silver, una fila por equipo y partido, estadísticas a lo
ancho y descanso (solo con partidos anteriores: nunca se usa información posterior al partido)."""
from __future__ import annotations

from typing import Dict, Iterable, Optional

import numpy as np
import pandas as pd
from sqlalchemy import types as sqltypes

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


def _team_calendar(df: pd.DataFrame, schedule: Optional[pd.DataFrame]) -> Dict[int, pd.DataFrame]:
    """Partidos conocidos de cada equipo: los de Gold más los del calendario listado (sin repetir partido)."""
    parts = [df[["team_id", "game_id", "start_utc", "start_local"]]]
    if schedule is not None and len(schedule):
        for side in ("home_id", "away_id"):
            parts.append(schedule[[side, "game_id", "start_utc", "start_local"]].rename(columns={side: "team_id"}))
    cal = pd.concat(parts, ignore_index=True).dropna(subset=["team_id", "start_utc"])
    cal["start_utc"] = pd.to_datetime(cal["start_utc"])
    cal = cal.drop_duplicates(["team_id", "game_id"], keep="first")
    cal["date"] = pd.to_datetime(cal["start_local"].astype(str).str[:10], errors="coerce")
    return {int(t): g.sort_values("start_utc") for t, g in cal.groupby("team_id")}


def add_rest(df: pd.DataFrame, schedule: Optional[pd.DataFrame] = None, coverage: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """rest_days (días completos desde el partido anterior del equipo), b2b y three_in_four (3+ partidos en las 4
    noches que terminan en esta). Solo mira hacia atrás y solo responde si se conoce el calendario completo del
    equipo en ese tramo (`schedule_coverage`); si no, nulo: nunca un número sacado de los partidos que se bajaron."""
    df = df.copy()
    cal = _team_calendar(df, schedule)
    cov = {}
    if coverage is not None and len(coverage):
        c = coverage.assign(start_utc=pd.to_datetime(coverage["start_utc"]), end_utc=pd.to_datetime(coverage["end_utc"]))
        cov = {int(t): list(zip(g["start_utc"], g["end_utc"])) for t, g in c.groupby("team_id")}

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
