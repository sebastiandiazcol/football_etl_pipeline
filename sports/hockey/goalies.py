"""Portero de NHL: quién sale (solo si una fuente lo publica), su % de paradas y su carga reciente.

365Scores casi nunca publica el titular antes del partido (21/12/2026: 0 de 16); entonces se toma de Daily Faceoff (`starters`). Adivinarlo con el historial acierta 64 % (848 casos de la temporada
2026-27), así que nunca se adivina: sin una fuente el estado es «sin dato» y no hay selecciones.
"""
from __future__ import annotations

from typing import List, Optional

import pandas as pd

CONFIRMED, PROBABLE, UNKNOWN = "confirmado", "probable", "sin dato"
REASON = "portero sin confirmar"


def _before(pg: Optional[pd.DataFrame], start) -> pd.DataFrame:
    cols = ["team_id", "player_id", "name", "start_utc", "started", "saves", "shots_against"]
    if pg is None or pg.empty or any(c not in pg.columns for c in [*cols, "is_goalie"]):
        return pd.DataFrame(columns=cols)
    ts = pd.Timestamp(start)
    ts = ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts
    g = pg[pd.to_numeric(pg["is_goalie"], errors="coerce") == 1]
    if "in_model" in g.columns:
        g = g[pd.to_numeric(g["in_model"], errors="coerce") == 1]
    g = g.assign(start_utc=pd.to_datetime(g["start_utc"]), saves=pd.to_numeric(g["saves"], errors="coerce"),
                 shots_against=pd.to_numeric(g["shots_against"], errors="coerce"))
    return g[g["start_utc"] < ts]


def _line(g: pd.DataFrame, start) -> dict:
    ts = pd.Timestamp(start)
    ts = ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts
    day = lambda x: (x - pd.Timedelta(hours=5)).normalize()  # noqa: E731
    ok = g.dropna(subset=["saves", "shots_against"])
    shots = float(ok["shots_against"].sum())
    starts = g[pd.to_numeric(g["started"], errors="coerce") == 1]
    ago = (day(ts) - starts["start_utc"].map(day)).dt.days if len(starts) else pd.Series(dtype=float)
    return dict(player_id=int(g["player_id"].iloc[-1]), name=str(g["name"].iloc[-1]), games=int(len(g)),
                starts=int(len(starts)), shots=int(shots), save_pct=float(ok["saves"].sum() / shots) if shots else None,
                starts_7d=int((ago <= 7).sum()),
                days_since_start=int(ago.min()) if len(ago) else None)


def report(pg: Optional[pd.DataFrame], team_id: int, start, choice: Optional[dict]) -> dict:
    """Titular elegido (`choice` = {"player_id", "status"} y, si no viene de la alineación, "source", "by", "at") y porteros del equipo, de más a menos titularidades."""
    g = _before(pg, start).sort_values("start_utc")
    g = g[g["team_id"].astype(float) == float(team_id)]
    roster: List[dict] = sorted((_line(x, start) for _, x in g.groupby("player_id")), key=lambda r: -r["starts"])
    empty = dict(player_id=None, name=None, games=None, starts=None, shots=None, save_pct=None, starts_7d=None,
                 days_since_start=None)
    picked = next((r for r in roster if choice and r["player_id"] == choice.get("player_id")), None)
    status = choice.get("status") if picked and choice.get("status") in (CONFIRMED, PROBABLE) else UNKNOWN
    return {**(picked or empty), "status": status, "roster": roster, "factor": 1.0,
            **{k: (choice or {}).get(k) if status != UNKNOWN else None for k in ("source", "by", "at")}}


def factor(pg: Optional[pd.DataFrame], team_id: int, player_id: Optional[int], start, k_shots: float) -> float:
    """Cuánto cambian los goles que recibe el equipo con ese portero, frente a los porteros que ya jugaron con él (la
    defensa del equipo ya los incluye). % de paradas contraído hacia la liga con `k_shots` tiros."""
    g = _before(pg, start).dropna(subset=["saves", "shots_against"])
    shots = float(g["shots_against"].sum())
    if player_id is None or shots <= 0 or not (g["player_id"] == player_id).any():
        return 1.0
    league = float(g["saves"].sum()) / shots
    by = g.groupby("player_id")[["saves", "shots_against"]].sum()
    conceded = 1 - (by["saves"] + k_shots * league) / (by["shots_against"] + k_shots)
    team = g[g["team_id"].astype(float) == float(team_id)].groupby("player_id")["shots_against"].sum()
    if team.sum() <= 0:
        return 1.0
    usual = float((conceded.reindex(team.index) * team).sum() / team.sum())
    return float(conceded[player_id] / usual) if usual > 0 else 1.0
