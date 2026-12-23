# sports/standings.py
"""Tabla de posiciones, promedios de la liga y últimos partidos de un equipo, tal como estaban ANTES de un partido.

Todo sale de Gold `team_game` y nunca mira adelante: solo cuentan los partidos oficiales (`in_model` = 1) con
marcador que empezaron al menos `settle_hours` antes del momento pedido, porque Gold no guarda la hora en que acaba
un partido y a las cuatro horas de empezar ya terminó. Un partido que se está jugando a esa hora no entra.

La tabla es de toda la liga: la fuente no trae conferencia ni división. El orden es por porcentaje (NBA: victorias;
NHL: puntos sobre los posibles) y, si empatan, por diferencia de tantos por partido; no aplica los desempates
oficiales de cada liga.

Parámetros en `[data]` del TOML de cada deporte: `last_games` (40), `settle_hours` (4) y `overtime_loss_point`.
"""
from __future__ import annotations

from typing import Iterable, Optional, Tuple

import pandas as pd

TABLE_COLUMNS = ["rank", "team_id", "played", "wins", "losses", "otl", "points", "pct", "scored_pg", "allowed_pg"]
DEFAULT_LAST_GAMES = 40
DEFAULT_SETTLE_HOURS = 4.0


def settings(cfg) -> dict:
    """Lo que cada deporte fija en su TOML: ventana de partidos, espera y qué columnas son el marcador final."""
    data = cfg.raw.get("data", {})
    return dict(last_games=int(data.get("last_games", DEFAULT_LAST_GAMES)),
                settle_hours=float(data.get("settle_hours", DEFAULT_SETTLE_HOURS)),
                overtime_loss_point=bool(data.get("overtime_loss_point", False)),
                score=tuple(cfg.raw["compare"]["score_final"]))


def _moment(value) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo is not None else ts


def official_before(tg: pd.DataFrame, before, score: Tuple[str, str] = ("pts", "opp_pts"),
                    settle_hours: float = DEFAULT_SETTLE_HOURS) -> pd.DataFrame:
    """Filas de `team_game` de partidos oficiales, con marcador, ya terminados en el momento `before`."""
    if tg is None or tg.empty:
        return pd.DataFrame(columns=list(tg.columns) if tg is not None else [])
    start, moment = pd.to_datetime(tg["start_utc"]), _moment(before)
    done = (start + pd.Timedelta(hours=float(settle_hours)) <= moment) & (start < moment)    # el propio partido nunca entra
    official = pd.to_numeric(tg["in_model"], errors="coerce") == 1
    scored = tg[score[0]].notna() & tg[score[1]].notna()
    return tg.assign(start_utc=start)[done & official & scored].sort_values(["start_utc", "game_id"]).reset_index(drop=True)


def games_before(tg: pd.DataFrame, before, score: Tuple[str, str] = ("pts", "opp_pts"),
                 settle_hours: float = DEFAULT_SETTLE_HOURS) -> pd.Series:
    """Partidos oficiales jugados por cada equipo antes de `before` (con menos de 15 no se publica probabilidad)."""
    return official_before(tg, before, score, settle_hours).groupby("team_id").size()


def last_games(tg: pd.DataFrame, team_id: int, before, n: int = DEFAULT_LAST_GAMES, score: Tuple[str, str] = ("pts", "opp_pts"),
               settle_hours: float = DEFAULT_SETTLE_HOURS) -> pd.DataFrame:
    """Los últimos `n` partidos oficiales del equipo antes de `before`, del más antiguo al más reciente."""
    done = official_before(tg, before, score, settle_hours)
    return done[done["team_id"].astype("int64") == int(team_id)].tail(int(n)).reset_index(drop=True)


def standings_before(tg: pd.DataFrame, before, score: Tuple[str, str] = ("pts", "opp_pts"), overtime_loss_point: bool = False,
                     settle_hours: float = DEFAULT_SETTLE_HOURS) -> pd.DataFrame:
    """Tabla de la liga antes de `before`. `overtime_loss_point` (NHL): perder en prórroga o penales da 1 punto y va en
    `otl`; ganar da 2. Sin esa regla (NBA) no hay puntos: `points` queda nulo y `pct` es victorias entre jugados."""
    done = official_before(tg, before, score, settle_hours)
    if done.empty:
        return pd.DataFrame(columns=TABLE_COLUMNS)
    mine, theirs = pd.to_numeric(done[score[0]], errors="coerce"), pd.to_numeric(done[score[1]], errors="coerce")
    extra = pd.to_numeric(done["went_ot"], errors="coerce").fillna(0) > 0 if "went_ot" in done.columns else False
    lost = mine < theirs
    rows = pd.DataFrame({"team_id": done["team_id"].astype("int64"), "played": 1, "wins": (mine > theirs).astype(int),
                         "losses": (lost & ~(extra & overtime_loss_point)).astype(int),
                         "otl": (lost & extra & overtime_loss_point).astype(int), "scored": mine, "allowed": theirs})
    t = rows.groupby("team_id").sum().reset_index()
    if overtime_loss_point:
        t["points"] = 2 * t["wins"] + t["otl"]
        t["pct"] = t["points"] / (2 * t["played"])
    else:
        t["points"] = pd.NA
        t["pct"] = t["wins"] / t["played"]
    t["scored_pg"], t["allowed_pg"] = t["scored"] / t["played"], t["allowed"] / t["played"]
    t["_diff"] = t["scored_pg"] - t["allowed_pg"]
    t = t.sort_values(["pct", "_diff", "team_id"], ascending=[False, False, True]).reset_index(drop=True)
    t["rank"] = t.index + 1
    return t[TABLE_COLUMNS]


def league_averages_before(tg: pd.DataFrame, before, cols: Iterable[str], score: Tuple[str, str] = ("pts", "opp_pts"),
                           settle_hours: float = DEFAULT_SETTLE_HOURS, last_n: Optional[int] = None) -> pd.DataFrame:
    """Promedio de la liga por equipo y partido de cada columna, con lo jugado antes de `before`. Un dato faltante no
    cuenta (ni como 0): `n` dice con cuántas filas se hizo cada promedio. `last_n`: solo los últimos partidos de cada equipo."""
    done = official_before(tg, before, score, settle_hours)
    if last_n is not None and len(done):
        done = done.groupby("team_id", group_keys=False).tail(int(last_n))
    out = []
    for col in cols:
        values = pd.to_numeric(done[col], errors="coerce").dropna() if col in done.columns else pd.Series(dtype=float)
        out.append(dict(stat=col, mean=float(values.mean()) if len(values) else float("nan"), n=int(len(values))))
    return pd.DataFrame(out, columns=["stat", "mean", "n"])
