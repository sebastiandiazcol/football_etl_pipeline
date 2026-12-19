# analysis/player_games.py
"""B2 (informativo, no entra al modelo): últimos 10 partidos de cada titular o jugador con cuota.

Por partido con minutos: fecha, rival, sede, titular, banda (posición en la alineación de 365Scores), minutos,
remates, tiros a puerta, xG, faltas cometidas y recibidas, tarjetas. Más los aciertos por línea de sus cuotas de hoy
(los mismos del «observado» de las selecciones). Un dato faltante es «sin dato», nunca 0.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Set, Tuple

import numpy as np
import pandas as pd

from analysis.odds import normalize_player

GAMES = 10
KIND_TEXT = {"sot": "tiros a puerta", "shots": "remates", "fouls": "faltas", "goal": "goles", "card": "tarjetas"}
SIN = "sin dato"


def _val(v, nd: int = 0):
    x = pd.to_numeric(pd.Series([v]), errors="coerce").iloc[0]
    if pd.isna(x):
        return SIN
    return int(round(x)) if nd == 0 else round(float(x), nd)


def selected_ids(players: Optional[pd.DataFrame], market_keys: Iterable[str]) -> Set[int]:
    """Titulares (probables u oficiales) y jugadores con alguna cuota de jugador hoy."""
    if players is None or players.empty:
        return set()
    with_odds = {".".join(str(k).split(".")[2:-1]) for k in market_keys if str(k).startswith("player.")}
    out = set()
    for r in players.itertuples(index=False):
        if bool(getattr(r, "probable_starter", False)) or normalize_player(str(r.player_name)) in with_odds:
            out.add(int(r.player_id))
    return out


def load_flanks(match_ids: Iterable[int], player_ids: Iterable[int]) -> Dict[Tuple[int, int], str]:
    """(match_id, player_id) → banda/posición de la alineación guardada en Silver. Vacío si no se puede leer."""
    from sqlalchemy import bindparam, text

    from db.database import engine_silver

    mids, pids = sorted({int(m) for m in match_ids}), sorted({int(p) for p in player_ids})
    if not mids or not pids:
        return {}
    try:
        stmt = text("SELECT match_id, player_id, formation_name FROM silver_match_lineups "
                    "WHERE match_id IN :m AND player_id IN :p").bindparams(bindparam("m", expanding=True),
                                                                           bindparam("p", expanding=True))
        with engine_silver.connect() as conn:
            rows = conn.execute(stmt, {"m": mids, "p": pids}).fetchall()
    except Exception:  # noqa: BLE001 - informativo
        return {}
    return {(int(m), int(p)): str(f) for m, p, f in rows if f}


def player_games(raw: pd.DataFrame, ids: Set[int], flanks: Optional[Dict[Tuple[int, int], str]] = None
                 ) -> Dict[int, List[dict]]:
    """{player_id: últimos 10 partidos con minutos, del más reciente al más viejo}."""
    flanks = flanks or {}
    out: Dict[int, List[dict]] = {}
    if raw is None or raw.empty or not ids:
        return out
    df = raw[raw["player_id"].isin(list(ids))].copy()
    df["_min"] = pd.to_numeric(df.get("minutes_played"), errors="coerce")
    df = df[df["_min"] > 0].sort_values("match_date", ascending=False)
    for pid, g in df.groupby("player_id", sort=False):
        rows = []
        for r in g.head(GAMES).to_dict("records"):
            home = pd.to_numeric(pd.Series([r.get("is_home")]), errors="coerce").iloc[0]
            starter = pd.to_numeric(pd.Series([r.get("is_starter")]), errors="coerce").iloc[0]
            yc, rc = _val(r.get("yellow_cards")), _val(r.get("red_cards"))
            rows.append({
                "Fecha": pd.Timestamp(r["match_date"]).strftime("%Y-%m-%d") if pd.notna(r.get("match_date")) else SIN,
                "Rival": r.get("opponent_name") or SIN,
                "Sede": SIN if pd.isna(home) else ("local" if int(home) == 1 else "visitante"),
                "Titular": SIN if pd.isna(starter) else ("sí" if int(starter) == 1 else "no"),
                "Banda": flanks.get((int(r["match_id"]), int(pid)), SIN),
                "Min": _val(r.get("minutes_played")), "Remates": _val(r.get("total_shots")),
                "A puerta": _val(r.get("shots_on_target")), "xG": _val(r.get("xg"), 2),
                "Faltas com.": _val(r.get("fouls_committed")), "Faltas rec.": _val(r.get("fouls_received")),
                "Tarjetas": SIN if SIN in (yc, rc) else f"{yc} A / {rc} R",
            })
        out[int(pid)] = rows
    return out


def hits_text(player_name: str, observed: Dict[str, dict]) -> str:
    """Aciertos de cada línea con cuota hoy en sus últimos 10 (y en la sede de hoy), del observado de selecciones."""
    norm = normalize_player(str(player_name))
    parts = []
    for key, ob in observed.items():
        p = str(key).split(".")
        if len(p) < 4 or ".".join(p[2:-1]) != norm or not ob.get("n_total"):
            continue
        n_t = int(ob["n_total"])
        txt = f"{p[-1]}+ {KIND_TEXT.get(p[1], p[1])}: {round(float(ob['obs_total']) * n_t)}/{n_t}"
        if ob.get("obs_venue") is not None and ob.get("n_venue"):
            n_v = int(ob["n_venue"])
            txt += f" (en su sede {round(float(ob['obs_venue']) * n_v)}/{n_v})"
        parts.append(txt)
    return " · ".join(parts) if parts else "sin cuotas de jugador hoy"
