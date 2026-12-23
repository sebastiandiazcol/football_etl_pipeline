"""Datos por equipo y partido que Gold no trae y salen de la jugada a jugada (Silver `pbp_event`).

- Tiros a puerta por periodo (365Scores solo da estadísticas de equipo del partido entero).
- Intentos de tiro contando una sola vez los bloqueados. La columna `attempts` de Gold los cuenta dos veces: suma
  todos los eventos «Miss» (que ya incluyen los «bloqueado») y además los bloqueos del rival. Aquí los intentos son
  tiros a puerta + desviados + tiros propios que bloqueó el rival.
- Goles a portería vacía (vienen sin tipo, con «(Portería Vacía)» en el comentario).

Un partido sin jugada a jugada queda con estas columnas vacías, nunca en cero.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

PERIODS = {"1": "p1", "2": "p2", "3": "p3", "4": "ot"}          # el 5 es la tanda de penaltis: no cuenta
FEATURES = ["sog_p1", "sog_p2", "sog_p3", "sog_ot", "miss", "blk_own", "en_for"]
BOX_RIVAL = ["pp_opps"]                                          # de la planilla: Gold no trae la columna del rival


def pbp_team_features(pbp: pd.DataFrame) -> pd.DataFrame:
    """Una fila por partido y bando (`competitor_num` 1 = local, 2 = visitante) con las columnas de `FEATURES`."""
    cols = ["game_id", "competitor_num", *FEATURES]
    if pbp is None or pbp.empty:
        return pd.DataFrame(columns=cols)
    p = pbp[pbp["period"].astype(str).isin(list(PERIODS)) & pd.to_numeric(pbp["competitor_num"], errors="coerce").isin([1, 2])]
    if p.empty:
        return pd.DataFrame(columns=cols)
    comment = p["comment"].fillna("").astype(str)
    kind = p["type_name"].fillna("").astype(str)
    untyped = pd.to_numeric(p["type_id"], errors="coerce") == 0
    goal = (kind == "Goal") | (untyped & comment.str.contains(r"\bGol\b"))
    saved = (kind == "Shot") | (untyped & comment.str.contains("atajad|detenid", case=False))
    blocked = (kind == "Miss") & comment.str.contains("bloquead", case=False)
    wide = (kind == "Miss") & ~blocked
    empty_net = goal & untyped & comment.str.contains("vac", case=False) & (p["period"].astype(str) != "4")
    on_goal = goal | saved
    key = [p["game_id"].astype(int), p["competitor_num"].astype(int)]
    # los dos bandos de cada partido que tiene jugada a jugada: el que no tiene eventos de un tipo cuenta cero
    out = pd.DataFrame(index=pd.MultiIndex.from_product([sorted(key[0].unique()), [1, 2]], names=["game_id", "competitor_num"]))
    for code, name in PERIODS.items():
        out[f"sog_{name}"] = (on_goal & (p["period"].astype(str) == code)).groupby(key).sum()
    out["miss"] = wide.groupby(key).sum()
    out["blk_own"] = blocked.groupby(key).sum()
    out["en_for"] = empty_net.groupby(key).sum()
    return out.fillna(0.0).astype(float).reset_index()[cols]


def add_team_features(tg: pd.DataFrame, feats: pd.DataFrame) -> pd.DataFrame:
    """`team_game` con las columnas de la jugada a jugada, los intentos `att`, `opp_sog`, las superioridades del rival
    (`opp_pp_opps`) y las mismas columnas del rival (`opp_…`). Lo que falta queda vacío."""
    t = tg.copy()
    t["competitor_num"] = np.where(pd.to_numeric(t["is_home"], errors="coerce") == 1, 1, 2)
    f = feats.copy() if feats is not None and len(feats) else pd.DataFrame(columns=["game_id", "competitor_num", *FEATURES])
    f[["game_id", "competitor_num"]] = f[["game_id", "competitor_num"]].astype("int64")
    t = t.drop(columns=[c for c in t.columns if c in FEATURES or c in ("att", "opp_att")], errors="ignore")
    t = t.merge(f, on=["game_id", "competitor_num"], how="left").drop(columns="competitor_num")
    t["att"] = pd.to_numeric(t["sog"], errors="coerce") + t["miss"] + t["blk_own"]
    own = ["sog", "att", *FEATURES] + [c for c in BOX_RIVAL if c in t.columns]
    rival = t[["game_id", "team_id", *own]].rename(columns={"team_id": "opp_id", **{c: f"opp_{c}" for c in own}})
    t = t.drop(columns=[c for c in rival.columns if c.startswith("opp_") and c != "opp_id" and c in t.columns])
    return t.merge(rival, on=["game_id", "opp_id"], how="left")
