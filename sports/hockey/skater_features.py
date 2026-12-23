# sports/hockey/skater_features.py
"""Tabla de patinadores por partido para el motor de jugadores NHL.

Junta dos fuentes:
- la caja de Gold (`player_game`), con los ceros deducidos por la misma función que usa el dossier
  (`sports.dossier.fill_omitted_zeros`): la API calla los ceros y un nulo sigue siendo «sin dato»;
- lo que se puede reconstruir del jugada a jugada de Silver (`pbp_event`): tiros que no fueron a puerta, tiros que
  bloqueó un rival, pérdidas de disco e intentos en superioridad numérica.

En el jugada a jugada el orden de `player_ids` no dice quién hizo qué: el papel de cada uno sale del equipo al que
pertenece (el que actúa es `competitor_num`: 1 local, 2 visitante). La situación (superioridad, inferioridad) solo está
en el comentario, traducido de muchas maneras, y se lee por palabras clave.
"""
from __future__ import annotations

import json
import re
from typing import Optional

import numpy as np
import pandas as pd

from sports.dossier import fill_omitted_zeros
from sports.hockey.skater_engine import counted_games

BOX_COUNTS = ("sog", "goals", "assists", "points", "blocks", "hits", "takeaways")
PBP_COUNTS = ("missed", "blocked_att", "giveaways_pbp", "pp_attempts")
KEYS = ["game_id", "player_id"]

_POWER_PLAY = re.compile(r"superioridad|ventaja|poder|power ?play", re.I)
_SHORT_HANDED = re.compile(r"inferioridad|desventaja|corto|short|contra el penal", re.I)
_BLOCKED = "bloque"
_PP_GOAL = "Gol de poder"
_ATTEMPTS = ("Shot", "Miss")
_USED = _ATTEMPTS + ("Giveaway",)


def strength(comment) -> str:
    """«pp» (superioridad), «sh» (inferioridad) o «ev» (igualdad) según el comentario de la jugada."""
    text = "" if comment is None else str(comment)
    if _SHORT_HANDED.search(text):                 # «desventaja» contiene «ventaja»: la inferioridad se mira primero
        return "sh"
    return "pp" if _POWER_PLAY.search(text) else "ev"


def _ids(value) -> list:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return list(value) if isinstance(value, (list, tuple)) else []


def _roster(pg: pd.DataFrame) -> pd.DataFrame:
    r = pg[["game_id", "player_id", "team_id"]].astype("int64")
    goalie = pg["is_goalie"] if "is_goalie" in pg.columns else pd.Series(0, index=pg.index)
    return r.assign(goalie=(pd.to_numeric(goalie, errors="coerce").fillna(0) == 1).to_numpy()).drop_duplicates(KEYS)


def pbp_counts(pbp: pd.DataFrame, pg: pd.DataFrame, tg: pd.DataFrame, goal_events: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Conteos por patinador y partido sacados del jugada a jugada (columnas `PBP_COUNTS`).

    Devuelve una fila por cada patinador de cada partido que TIENE jugada a jugada (con 0 si no hizo nada); los
    partidos sin jugada a jugada no aparecen, para que al cruzar queden nulos y no en 0. `goal_events` (opcional) son
    los goles de Silver `game_event`: suman a los intentos en superioridad los goles marcados así."""
    roster = _roster(pg)
    home = tg.loc[pd.to_numeric(tg["is_home"], errors="coerce") == 1, ["game_id", "team_id"]].rename(columns={"team_id": "home_id"})
    away = tg.loc[pd.to_numeric(tg["is_home"], errors="coerce") == 0, ["game_id", "team_id"]].rename(columns={"team_id": "away_id"})
    sides = home.drop_duplicates("game_id").merge(away.drop_duplicates("game_id"), on="game_id")
    covered = pd.unique(pbp["game_id"])
    ev = pbp[pbp["type_name"].isin(_USED)].merge(sides, on="game_id").reset_index(drop=True)
    side = pd.to_numeric(ev["competitor_num"], errors="coerce")
    ev["acting"] = np.where(side == 1, ev["home_id"], np.where(side == 2, ev["away_id"], -1))
    ev["event"] = np.arange(len(ev))
    long = ev[["event", "game_id", "acting"]].assign(player_id=ev["player_ids"].map(_ids)).explode("player_id")
    long = long.dropna(subset=["player_id"])
    long["order"] = long.groupby("event").cumcount()
    long["player_id"] = long["player_id"].astype("int64")
    long = long.merge(roster, on=KEYS, how="inner")
    long = long[(long["team_id"] == long["acting"]) & ~long["goalie"]].sort_values(["event", "order"])
    actor = long.drop_duplicates("event")[["event", "player_id"]]          # el primero de la lista que es del equipo que actúa
    ev = ev.merge(actor, on="event", how="inner")
    attempt = ev["type_name"].isin(_ATTEMPTS)
    blocked = (ev["type_name"] == "Miss") & ev["comment"].astype(str).str.lower().str.contains(_BLOCKED, regex=False)
    marks = pd.DataFrame({
        "game_id": ev["game_id"].to_numpy(), "player_id": ev["player_id"].to_numpy(),
        "missed": ((ev["type_name"] == "Miss") & ~blocked).to_numpy(), "blocked_att": blocked.to_numpy(),
        "giveaways_pbp": (ev["type_name"] == "Giveaway").to_numpy(),
        "pp_attempts": (attempt & (ev["comment"].map(strength) == "pp")).to_numpy()})
    counts = marks.groupby(KEYS)[list(PBP_COUNTS)].sum().astype(float)
    if goal_events is not None and len(goal_events):
        g = goal_events[(goal_events["event_name"] == "Gol") & (goal_events["sub_type_name"] == _PP_GOAL)]
        extra = g.groupby(["game_id", "player_id"]).size().astype(float).rename("pp_attempts")
        extra.index = extra.index.set_levels([lvl.astype("int64") for lvl in extra.index.levels])
        counts = counts.reindex(counts.index.union(extra.index), fill_value=0.0)
        counts.loc[extra.index, "pp_attempts"] += extra
    base = roster[roster["game_id"].isin(covered) & ~roster["goalie"]][KEYS]
    out = base.merge(counts.reset_index(), on=KEYS, how="left")
    out[list(PBP_COUNTS)] = out[list(PBP_COUNTS)].fillna(0.0)
    return out.sort_values(KEYS).reset_index(drop=True)


def skater_table(cfg, pg: pd.DataFrame, tg: pd.DataFrame, counts: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Una fila por patinador y partido jugado (minutos > 0, sin porteros), en orden de tiempo.

    Columnas: partido, fecha, equipo, rival, sede, jugador, `pos` («F» delantero, «D» defensa), `minutes` y los conteos
    de `BOX_COUNTS`; con `counts` (de `pbp_counts`) también los de `PBP_COUNTS`. Lo que falta queda nulo, nunca 0.

    Se le puede pasar Gold tal cual: la pretemporada (`in_model` = 0) y las temporadas anteriores se quedan fuera
    aquí, con la misma regla que el dossier de hoy y que la medición (`skater_engine.counted_games`)."""
    d = cfg.raw["dossier"]
    counted = counted_games(tg)
    keep = ~pg["game_id"].isin(set(tg["game_id"]) - set(counted["game_id"]))      # partidos que `team_game` dice que no cuentan
    if "in_model" in pg.columns:
        keep &= pd.to_numeric(pg["in_model"], errors="coerce") == 1
    pg, tg = pg[keep], counted
    p = fill_omitted_zeros(cfg, pg, tg)
    toi = pd.to_numeric(p[d["minutes_col"]], errors="coerce")
    goalie = pd.to_numeric(p["is_goalie"], errors="coerce").fillna(0) == 1 if "is_goalie" in p.columns else False
    p = p[(toi > 0) & ~goalie]
    out = pd.DataFrame({
        "game_id": p["game_id"].astype("int64"), "start_utc": pd.to_datetime(p["start_utc"]),
        "team_id": p["team_id"].astype("int64"), "player_id": p["player_id"].astype("int64"),
        "name": p["name"] if "name" in p.columns else None,
        "pos": np.where(p["position"].astype(str) == "Defenseman", "D", "F"),
        "minutes": pd.to_numeric(p[d["minutes_col"]], errors="coerce") / 60.0})
    for col in BOX_COUNTS:
        out[col] = pd.to_numeric(p[col], errors="coerce") if col in p.columns else np.nan
    venue = tg[["game_id", "team_id", "opp_id", "is_home"]].drop_duplicates(["game_id", "team_id"])
    out = out.merge(venue.astype({"game_id": "int64", "team_id": "int64"}), on=["game_id", "team_id"], how="left")
    out["is_home"] = pd.to_numeric(out["is_home"], errors="coerce")
    if counts is not None:
        out = out.merge(counts[KEYS + list(PBP_COUNTS)], on=KEYS, how="left")
    return out.sort_values(["start_utc", "game_id", "team_id", "player_id"]).reset_index(drop=True)
