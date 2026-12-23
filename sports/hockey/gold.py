# sports/hockey/gold.py
"""Gold NHL: `team_game` y `player_game`, reconstruidas desde Silver en cada corrida.

- Tiempo reglamentario (60 min) y final van separados: `goals_reg` suma P1 a P3; los penales nunca suman a
  `goals_reg` ni a los períodos.
- pp_goals / pp_opps salen de «Power Play» («1/6»); sh_goals de «Short Handed Goals»; ev_goals = goles sin penales (reglamentario + prórroga) − pp − sh,
  porque pp y sh de la API cuentan la prórroga.
- shot_attempts = tiros a puerta + shots_missed + shots_blocked: todos los intentos de tiro. Los dos últimos salen del
  tipo «Miss» del jugada a jugada, que trae juntos los tiros fuera y los bloqueados: con dos jugadores (quien tira y
  quien bloquea) es un tiro propio bloqueado por el rival (`shots_blocked`); con uno, un tiro fuera o tapado por un
  compañero (`shots_missed`). Nulo sin jugada a jugada.
- attempts es la columna antigua y está SUPERADA por `shot_attempts`: suma tiros a puerta + todos los «Miss» + bloqueos
  del rival, así que cuenta dos veces los tiros bloqueados (un 24 % de más). Se sigue calculando igual porque ya está
  publicada con esa cuenta y una columna no cambia de significado; nada la lee.
- Una hoja de equipo con 0 tiros a puerta en un partido terminado es una hoja vacía de la fuente: se deja en nulo.
- La hoja del portero solo trae paradas, tiros en contra y tiempo. Sus goles, asistencias, tiros a puerta y pérdidas
  sí están en el total del equipo y en el jugada a jugada: `goalie_part` los cuenta en columnas propias del equipo
  (`goalie_goals`, `goalie_assists`, `goalie_sog`, `goalie_giveaways`). Así jugadores + portero = equipo, y la fila
  del portero queda como la mandó la fuente. Nulo sin jugada a jugada.
- Al final pasan los controles de `sports/quality.py`: lo que no cuadra se guarda en la tabla `data_check` y en la
  columna `quality_flags`, esa estadística queda nula en los jugadores de ese equipo y partido y cada valor quitado se
  guarda en la tabla `excluded_value`.
- goalie_pulled_s = 3600 − minutos en hielo de todos los porteros del equipo, en partidos sin prórroga y solo si es
  mayor que 0 (si el titular sale, el suplente no cuenta como portería vacía).
"""
from __future__ import annotations

import json
from typing import Dict

import numpy as np
import pandas as pd

from sports import quality
from sports.config import SportConfig
from sports.gold_common import add_rest, null_empty_sheets, read_silver, stored_calendar, team_rows, wide_stats, write_gold
from sports.storage import get_engines

TEAM_KEYS = ("sog", "shots_against", "fo", "pp", "sh_goals", "pim", "penalties", "hits", "blocks", "giveaways",
             "takeaways", "saves", "save_pct", "assists")
SHEET_COLS = ("sog", "shots_against", "fo_won", "fo_total", "pp_goals", "pp_opps", "sh_goals", "pim", "penalties", "hits",
              "blocks", "giveaways", "takeaways", "saves", "save_pct", "assists")
PLAYER_KEYS = ("goals", "assists", "points", "sog", "hits", "blocks", "pim", "giveaways", "takeaways", "saves",
               "shots_against", "save_pct", "toi")
GOALIE_CATEGORY = 2
REGULATION_S = 3600
# lo que la hoja del portero no trae y el equipo sí cuenta -> columna del equipo con lo que dice el jugada a jugada
GOALIE_PART = {"goals": "goalie_goals", "assists": "goalie_assists", "sog": "goalie_sog", "giveaways": "goalie_giveaways"}


def _ensure(df: pd.DataFrame, cols) -> pd.DataFrame:
    for c in cols:
        if c not in df:
            df[c] = np.nan
    return df


def _goalie_events(tg: pd.DataFrame, pg: pd.DataFrame, pbp: pd.DataFrame) -> Dict[tuple, int]:
    """(partido, equipo, portero, estadística) -> veces, según el jugada a jugada. Sin leer el texto: una pérdida o un
    tiro a puerta de su equipo donde figura el portero es suyo; en un gol de su equipo, si es el único jugador propio
    es el goleador (gol y tiro a puerta) y, si hay más, un asistente. Los goles a portería vacía llegan sin tipo."""
    events = pbp[pbp["type_name"].isna() | pbp["type_name"].isin(["Goal", "Shot", "Giveaway"])]
    team_of = dict(zip(zip(pg["game_id"], pg["player_id"]), pg["team_id"]))
    goalies = {(g, p) for g, p, k in zip(pg["game_id"], pg["player_id"], pg["is_goalie"]) if bool(k)}
    side = {(g, 1 if home else 2): t for g, t, home in zip(tg["game_id"], tg["team_id"], tg["is_home"])}
    out: Dict[tuple, int] = {}
    for gid, kind, num, raw in zip(events["game_id"], events["type_name"], events["competitor_num"], events["player_ids"]):
        team = side.get((gid, num))
        own = [p for p in (json.loads(raw) if raw else []) if team is not None and team_of.get((gid, p)) == team]
        for p in own:
            if (gid, p) not in goalies:
                continue
            if kind == "Giveaway":
                stats = ("giveaways",)
            elif kind == "Shot":
                stats = ("sog",)
            else:
                stats = ("goals", "sog") if len(own) == 1 else ("assists",)
            for stat in stats:
                out[(gid, team, p, stat)] = out.get((gid, team, p, stat), 0) + 1
    return out


def goalie_part(tg: pd.DataFrame, pg: pd.DataFrame, pbp: pd.DataFrame) -> pd.DataFrame:
    """Por equipo y partido, lo que hicieron sus porteros según el jugada a jugada y su hoja no trae: goles, asistencias,
    tiros a puerta y pérdidas (`GOALIE_PART`). Es un conteo de jugadas: 0 si el partido tiene jugada a jugada y el
    portero no hizo nada de eso. Nulo si no se sabe (partido sin jugada a jugada o sin filas de jugador) o si la hoja
    del portero ya trae ese dato, que entonces ya está en las filas de jugador. No toca ninguna fila de jugador."""
    out = tg[["game_id", "team_id"]].copy()
    for col in GOALIE_PART.values():
        out[col] = np.nan
    if pbp is None or not len(pbp) or not len(pg) or any(c not in pg.columns for c in ("game_id", "team_id", "player_id", "is_goalie")):
        return out
    counts: Dict[tuple, int] = {}
    for (gid, team, _pid, stat), n in _goalie_events(tg, pg, pbp).items():
        counts[(gid, team, stat)] = counts.get((gid, team, stat), 0) + n
    with_pbp = set(pbp["game_id"].unique())
    goalies = pg[pg["is_goalie"].astype(bool)]
    known = set(zip(goalies["game_id"], goalies["team_id"]))
    for stat, col in GOALIE_PART.items():
        has = goalies[pd.to_numeric(goalies[stat], errors="coerce").notna()] if stat in goalies.columns else goalies.iloc[:0]
        in_sheet = set(zip(has["game_id"], has["team_id"]))
        out[col] = [float(counts.get((g, t, stat), 0)) if g in with_pbp and (g, t) in known and (g, t) not in in_sheet else np.nan
                    for g, t in zip(out["game_id"], out["team_id"])]
    return out


def build_nhl_gold(cfg: SportConfig) -> Dict[str, int]:
    eng = get_engines(cfg.key)
    games = read_silver(eng.silver, "game")
    periods = read_silver(eng.silver, "game_period")
    tstats = read_silver(eng.silver, "team_stat")
    pstats = read_silver(eng.silver, "player_stat")
    players = read_silver(eng.silver, "player")
    pbp = read_silver(eng.silver, "pbp_event")

    tg = team_rows(games).rename(columns={"score": "goals_final", "opp_score": "opp_goals_final", "score_reg": "goals_reg",
                                          "opp_score_reg": "opp_goals_reg"})
    full = tstats[tstats["period_key"] == "full"]
    names = {k: cfg.stat_names[k] for k in TEAM_KEYS}
    wide = wide_stats(full, ["game_id", "team_id"], names, ("fo", "pp")) if len(full) else pd.DataFrame(columns=["game_id", "team_id"])
    wide = _ensure(wide, ["fom", "foa", "ppm", "ppa"] + [k for k in TEAM_KEYS if k not in ("fo", "pp")])
    wide = wide.rename(columns={"fom": "fo_won", "foa": "fo_total", "ppm": "pp_goals", "ppa": "pp_opps"})
    tg = null_empty_sheets(tg.merge(wide, on=["game_id", "team_id"], how="left"), SHEET_COLS, "sog")
    so_bonus = (tg["went_so"].astype(bool) & (tg["goals_final"] > tg["opp_goals_final"])).astype(int)
    tg["ev_goals"] = tg["goals_final"] - so_bonus - tg["pp_goals"] - tg["sh_goals"]
    for i in range(1, cfg.regulation_periods + 1):
        p = periods[periods["period_key"] == f"p{i}"][["game_id", "home", "away"]]
        tg = tg.merge(p, on="game_id", how="left")
        tg[f"p{i}"] = np.where(tg["is_home"], tg["home"], tg["away"])
        tg[f"opp_p{i}"] = np.where(tg["is_home"], tg["away"], tg["home"])
        tg = tg.drop(columns=["home", "away"])

    # intentos de tiro con el jugada a jugada (competitor_num 1 = local, 2 = visitante)
    has_pbp = tg["game_id"].isin(set(pbp["game_id"].unique()) if len(pbp) else set())
    miss = pbp[pbp["type_name"] == "Miss"] if len(pbp) else pd.DataFrame(columns=["game_id", "competitor_num", "player_ids"])
    blocked = miss["player_ids"].map(lambda ids: len(json.loads(ids)) >= 2 if ids else False).astype(bool)
    counts = (miss.assign(shots_blocked=blocked.astype(int), shots_missed=(~blocked).astype(int))
              .groupby(["game_id", "competitor_num"])[["shots_missed", "shots_blocked"]].sum().reset_index())
    tg["competitor_num"] = np.where(tg["is_home"], 1, 2)
    tg = tg.merge(counts, on=["game_id", "competitor_num"], how="left")
    for col in ("shots_missed", "shots_blocked"):
        tg[col] = tg[col].fillna(0).where(has_pbp)
    # `attempts` conserva la cuenta con la que está publicada (cuenta dos veces los bloqueados); la buena es `shot_attempts`
    opp_blocks = tg[["game_id", "team_id", "blocks"]].rename(columns={"team_id": "opp_id", "blocks": "opp_blocks"})
    tg = tg.merge(opp_blocks, on=["game_id", "opp_id"], how="left")
    tg["attempts"] = tg["sog"] + tg["shots_missed"] + tg["shots_blocked"] + tg["opp_blocks"]
    tg["shot_attempts"] = tg["sog"] + tg["shots_missed"] + tg["shots_blocked"]
    tg = tg.drop(columns=["competitor_num", "opp_blocks"])
    new = ["shots_missed", "shots_blocked", "shot_attempts"]
    tg = tg[[c for c in tg.columns if c not in new] + new]

    # jugadores y porteros
    if len(pstats):
        pnames = {k: cfg.stat_names[k] for k in PLAYER_KEYS}
        pg = wide_stats(pstats, ["game_id", "team_id", "player_id"], pnames, (), clock_keys={"toi": "toi_s"})
        meta = pstats.drop_duplicates(["game_id", "player_id"])[["game_id", "player_id", "status_text", "position"]]
        goalies = set(map(tuple, pstats[pstats["category_id"] == GOALIE_CATEGORY][["game_id", "player_id"]].drop_duplicates().to_numpy()))
        pg = pg.merge(meta, on=["game_id", "player_id"], how="left")
        pg["is_goalie"] = [(g, p) in goalies for g, p in zip(pg["game_id"], pg["player_id"])]
        pg["started"] = pg["status_text"] == "Starting"
        pg = pg.merge(players[["player_id", "name"]], on="player_id", how="left").drop(columns="status_text")
        starters = pg[pg["is_goalie"] & pg["started"]].drop_duplicates(["game_id", "team_id"])
        tg = tg.merge(starters[["game_id", "team_id", "player_id", "toi_s"]].rename(
            columns={"player_id": "starting_goalie_id", "toi_s": "_starter_toi"}), on=["game_id", "team_id"], how="left")
        all_toi = (pg[pg["is_goalie"]].groupby(["game_id", "team_id"])["toi_s"].sum(min_count=1)
                   .rename("_g_toi").reset_index())
        tg = tg.merge(all_toi, on=["game_id", "team_id"], how="left")
        pulled = REGULATION_S - tg["_g_toi"]
        tg["goalie_pulled_s"] = pulled.where((pulled > 0) & tg["_starter_toi"].notna() & (~tg["went_ot"].astype(bool)))
        tg = tg.drop(columns=["_g_toi", "_starter_toi"])
        pg = pg.merge(tg[["game_id", "team_id", "in_model", "start_utc"]], on=["game_id", "team_id"], how="left")
    else:
        tg["starting_goalie_id"], tg["goalie_pulled_s"] = np.nan, np.nan
        pg = pd.DataFrame(columns=["game_id", "team_id", "player_id", "name", "is_goalie", "started", "toi_s"])
    tg = add_rest(tg, read_silver(eng.silver, "schedule_game"), read_silver(eng.silver, "schedule_coverage"), stored_calendar(cfg))
    tg = tg.merge(goalie_part(tg, pg, pbp), on=["game_id", "team_id"], how="left")
    marks = quality.marks_for(cfg, tg, pg, periods)
    tg, pg, kept = quality.apply_marks(tg, pg, marks, exclude=quality.excludes(cfg))
    return write_gold(eng.gold, {"team_game": tg, "player_game": pg, "data_check": marks, "excluded_value": kept})
