# sports/gold_common.py
"""Piezas de Gold compartidas por NBA y NHL: lectura de Silver, una fila por equipo y partido, estadísticas a lo
ancho y descanso (solo con partidos anteriores: nunca se usa información posterior al partido)."""
from __future__ import annotations

from typing import Dict, Iterable

import numpy as np
import pandas as pd

GAME_COLS = ["game_id", "season_num", "game_type", "in_model", "is_playoffs", "start_utc", "start_local", "went_ot",
             "ot_periods", "went_so", "status_group"]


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


def add_rest(df: pd.DataFrame) -> pd.DataFrame:
    """rest_days (días completos desde el partido anterior del equipo), b2b y three_in_four (3+ partidos en las 4
    noches que terminan en esta). Fechas locales del partido; solo mira hacia atrás."""
    df = df.copy()
    df["_date"] = pd.to_datetime(df["start_local"].str[:10])
    df = df.sort_values(["team_id", "_date", "game_id"])
    prev = df.groupby("team_id")["_date"].shift(1)
    df["rest_days"] = (df["_date"] - prev).dt.days - 1
    df["b2b"] = df["rest_days"] == 0
    counts = []
    for _, grp in df.groupby("team_id", sort=False):
        dates = grp["_date"].to_numpy()
        for d in dates:
            counts.append(int(((dates <= d) & (dates >= d - np.timedelta64(3, "D"))).sum()))
    df["three_in_four"] = np.array(counts) >= 3
    return df.drop(columns="_date")


def write_gold(engine, frames: Dict[str, pd.DataFrame]) -> Dict[str, int]:
    for name, frame in frames.items():
        frame.to_sql(name, engine, if_exists="replace", index=False)
    return {name: len(frame) for name, frame in frames.items()}
