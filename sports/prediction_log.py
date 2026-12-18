"""Registro de predicciones NBA/NHL para la prueba B (modelo vs casa): cada exportación guarda la predicción del
modelo, la cuota y la hora; el resultado se cruza después con Gold. Aviso al llegar a 200 partidos liquidados."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, Optional

import numpy as np
import pandas as pd
from sqlalchemy import inspect, text

from sports.odds_store import _iso, _local_engine
from sports.remote import read_all_team_games, remote_engine, remote_table

TABLE = "prediction_log"
TARGET_GAMES = 200
COLUMNS = ["created_at", "game_id", "start_utc", "family", "scope", "side", "line", "model", "fair", "mix",
           "best_odds", "best_house", "n", "price_label", "odds_fetched_at"]


def _target(cfg):
    eng = remote_engine()
    return (eng, remote_table(cfg, TABLE)) if eng is not None else (_local_engine(cfg), TABLE)


def log_predictions(cfg, game_id: int, start_utc, rows: Iterable[dict], price_label: str, odds_fetched_at,
                    now: Optional[datetime] = None) -> int:
    """Guarda las filas con probabilidad del modelo (las «sin modelo» no). Devuelve cuántas guardó."""
    keep = [r for r in rows if r.get("model") is not None]
    if not keep:
        return 0
    df = pd.DataFrame(keep)
    df["created_at"] = _iso(now or datetime.now(timezone.utc))
    df["game_id"] = int(game_id)
    df["start_utc"] = _iso(start_utc)
    df["price_label"] = price_label
    df["odds_fetched_at"] = _iso(odds_fetched_at)
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = None
    eng, table = _target(cfg)
    df[COLUMNS].to_sql(table, eng, if_exists="append", index=False)
    return len(df)


def _results(cfg) -> pd.DataFrame:
    c = cfg.raw["compare"]
    tg = read_all_team_games(cfg)
    if tg.empty:
        return pd.DataFrame(columns=["game_id", "hf", "af", "hr", "ar"])
    home = tg[tg["is_home"].astype(float) == 1]
    out = pd.DataFrame({"game_id": home["game_id"].astype(int), "hf": home[c["score_final"][0]],
                        "af": home[c["score_final"][1]], "hr": home[c["score_reg"][0]], "ar": home[c["score_reg"][1]]})
    return out.dropna()


def _won(r) -> Optional[float]:
    if r.scope not in ("game", "regulation") or pd.isna(r.hf):
        return np.nan
    h, a = (r.hf, r.af) if r.scope == "game" else (r.hr, r.ar)
    line = None if pd.isna(r.line) else float(r.line)
    if r.family in ("moneyline", "match_3way"):
        return float({"home": h > a, "away": a > h, "draw": h == a}[r.side])
    if r.family == "spread" and line is not None:
        diff = (h - a if r.side == "home" else a - h) + line
        return np.nan if diff == 0 else float(diff > 0)
    if r.family in ("total", "team_total_home", "team_total_away") and line is not None:
        v = h + a if r.family == "total" else h if r.family == "team_total_home" else a
        return np.nan if v == line else float(v > line if r.side == "over" else v < line)
    return np.nan


def read_log(cfg, settle: bool = False) -> pd.DataFrame:
    eng, table = _target(cfg)
    if not inspect(eng).has_table(table):
        return pd.DataFrame(columns=COLUMNS)
    with eng.connect() as conn:
        log = pd.read_sql(text(f'SELECT * FROM "{table}"'), conn)
    if settle and not log.empty:
        log = log.merge(_results(cfg), on="game_id", how="left")
        log["won"] = [_won(r) for r in log.itertuples(index=False)]
    return log


def progress(cfg) -> dict:
    """Partidos con predicción y cuota (`games_logged`) y con resultado (`games_settled`); `ready` a los 200."""
    log = read_log(cfg, settle=True)
    if log.empty:
        return {"games_logged": 0, "games_settled": 0, "target": TARGET_GAMES, "ready": False}
    settled = int(log.loc[log["hf"].notna(), "game_id"].nunique())
    return {"games_logged": int(log["game_id"].nunique()), "games_settled": settled, "target": TARGET_GAMES,
            "ready": settled >= TARGET_GAMES}
