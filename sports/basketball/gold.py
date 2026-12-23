# sports/basketball/gold.py
"""Gold NBA: `team_game` y `player_game`, reconstruidas desde Silver en cada corrida.

Fórmulas (por equipo y partido):
- poss = fga − oreb + tov + 0.44 × fta
- pace = 48 × (poss + opp_poss) / (2 × minutes / 5), con minutes = 5 × (48 + 5 × prórrogas)
- off_rtg = 100 × pts / ((poss + opp_poss) / 2); def_rtg = 100 × opp_pts / ((poss + opp_poss) / 2)
- efg = (fgm + 0.5 × fg3m) / fga; tov_pct = tov / (fga + 0.44 × fta + tov); orb_pct = oreb / (oreb + opp_dreb);
  ft_rate = ftm / fga
- usage (jugador) = 100 × ((fga + 0.44 × fta + tov) × (minutes / 5)) / (seconds / 60 × (team_fga + 0.44 × team_fta + team_tov))
Un dato faltante deja nulo todo lo que depende de él.

Al final pasan los controles de `sports/quality.py`: lo que no cuadra se guarda en la tabla `data_check` y en la
columna `quality_flags`. Queda nulo solo lo que se demuestra mal (con el mapa de tiros se busca al culpable; si no lo
hay, esa estadística en los jugadores de ese equipo y partido) y cada valor quitado se guarda en `excluded_value`.
"""
from __future__ import annotations

from typing import Dict

import numpy as np
import pandas as pd

from sports import quality
from sports.config import SportConfig
from sports.gold_common import add_rest, null_empty_sheets, read_silver, stored_calendar, team_rows, wide_stats, write_gold
from sports.storage import get_engines

RATIO = ("fg", "fg3", "ft")
TEAM_KEYS = ("fg", "fg3", "ft", "oreb", "dreb", "ast", "stl", "blk", "tov", "pf")
PLAYER_KEYS = ("min", "pts", "reb", "oreb", "dreb", "ast", "stl", "blk", "tov", "pf", "fg", "fg3", "ft", "plus_minus")
SHEET_COLS = ("fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "oreb", "dreb", "ast", "stl", "blk", "tov", "pf")


def _div(a, b):
    a, b = pd.to_numeric(a, errors="coerce"), pd.to_numeric(b, errors="coerce")
    return a / b.where(b != 0)


def build_nba_gold(cfg: SportConfig) -> Dict[str, int]:
    eng = get_engines(cfg.key)
    games = read_silver(eng.silver, "game")
    periods = read_silver(eng.silver, "game_period")
    tstats = read_silver(eng.silver, "team_stat")
    pstats = read_silver(eng.silver, "player_stat")
    players = read_silver(eng.silver, "player")

    tg = team_rows(games).rename(columns={"score": "pts", "opp_score": "opp_pts", "score_reg": "pts_reg",
                                          "opp_score_reg": "opp_pts_reg"})
    tg["minutes"] = 5 * (4 * cfg.period_minutes + cfg.ot_minutes * tg["ot_periods"].fillna(0))
    names = {k: cfg.stat_names[k] for k in TEAM_KEYS}
    full = tstats[tstats["period_key"] == "full"]
    wide = wide_stats(full, ["game_id", "team_id"], names, RATIO) if len(full) else pd.DataFrame(columns=["game_id", "team_id"])
    for k in TEAM_KEYS:
        for col in ([f"{k}m", f"{k}a"] if k in RATIO else [k]):
            if col not in wide:
                wide[col] = np.nan
    tg = null_empty_sheets(tg.merge(wide, on=["game_id", "team_id"], how="left"), SHEET_COLS, "fga")
    tg["poss"] = tg["fga"] - tg["oreb"] + tg["tov"] + 0.44 * tg["fta"]
    opp = tg[["game_id", "team_id", "poss", "dreb"]].rename(columns={"team_id": "opp_id", "poss": "opp_poss", "dreb": "opp_dreb"})
    tg = tg.merge(opp, on=["game_id", "opp_id"], how="left")
    avg_poss = (tg["poss"] + tg["opp_poss"]) / 2
    tg["pace"] = 48 * (tg["poss"] + tg["opp_poss"]) / (2 * tg["minutes"] / 5)
    tg["off_rtg"] = 100 * _div(tg["pts"], avg_poss)
    tg["def_rtg"] = 100 * _div(tg["opp_pts"], avg_poss)
    tg["net_rtg"] = tg["off_rtg"] - tg["def_rtg"]
    tg["efg"] = _div(tg["fgm"] + 0.5 * tg["fg3m"], tg["fga"])
    tg["tov_pct"] = _div(tg["tov"], tg["fga"] + 0.44 * tg["fta"] + tg["tov"])
    tg["orb_pct"] = _div(tg["oreb"], tg["oreb"] + tg["opp_dreb"])
    tg["ft_rate"] = _div(tg["ftm"], tg["fga"])
    for i in range(1, cfg.regulation_periods + 1):
        q = periods[periods["period_key"] == f"q{i}"][["game_id", "home", "away"]]
        tg = tg.merge(q, on="game_id", how="left")
        tg[f"q{i}"] = np.where(tg["is_home"], tg["home"], tg["away"])
        tg[f"opp_q{i}"] = np.where(tg["is_home"], tg["away"], tg["home"])
        tg = tg.drop(columns=["home", "away"])
    tg = add_rest(tg, read_silver(eng.silver, "schedule_game"), read_silver(eng.silver, "schedule_coverage"), stored_calendar(cfg))

    # jugadores
    pnames = {k: cfg.stat_names[k] for k in PLAYER_KEYS}
    if len(pstats):
        pg = wide_stats(pstats, ["game_id", "team_id", "player_id"], pnames, RATIO)
        # posición (Base, Atacante, Pivot) y puesto (PG..C). No se llaman `position`: el dossier agrupa por esa columna
        # en cuanto existe, y cambiar el grupo de comparación de NBA es un cambio de modelo que se valida aparte
        status = (pstats.drop_duplicates(["game_id", "player_id"])[["game_id", "player_id", "status_text", "position", "formation"]]
                  .rename(columns={"position": "position_group", "formation": "position_role"}))
        pg = pg.merge(status, on=["game_id", "player_id"], how="left")
        pg["started"] = pg["status_text"] == "Starting"
        pg = pg.merge(players[["player_id", "name"]], on="player_id", how="left")
        team = tg[["game_id", "team_id", "fga", "fta", "tov", "minutes", "in_model", "start_utc"]].rename(
            columns={"fga": "team_fga", "fta": "team_fta", "tov": "team_tov"})
        pg = pg.merge(team, on=["game_id", "team_id"], how="left")
        num = (pg["fga"] + 0.44 * pg["fta"] + pg["tov"]) * (pg["minutes"] / 5)
        den = (pg["seconds"] / 60) * (pg["team_fga"] + 0.44 * pg["team_fta"] + pg["team_tov"])
        pg["usage"] = 100 * _div(num, den)
        pg = pg.drop(columns=["status_text", "team_fga", "team_fta", "team_tov", "minutes"])
        pg = pg[[c for c in pg.columns if c not in ("position_group", "position_role")] + ["position_group", "position_role"]]
    else:
        pg = pd.DataFrame(columns=["game_id", "team_id", "player_id", "name", "started", "seconds", "usage", "position_group",
                                   "position_role"])
    marks = quality.marks_for(cfg, tg, pg, periods, read_silver(eng.silver, "shot_chart"))
    tg, pg, kept = quality.apply_marks(tg, pg, marks, exclude=quality.excludes(cfg))
    return write_gold(eng.gold, {"team_game": tg, "player_game": pg, "data_check": marks, "excluded_value": kept})
