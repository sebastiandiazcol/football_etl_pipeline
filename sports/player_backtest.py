"""Jugadores: elección de k (minutos «de previa») por estadística, con la temporada actual.

Predicción para cada partido de un jugador, solo con lo anterior:
  minutos esperados = media de sus últimos 5 partidos
  tasa de temporada = (conteo + k × tasa de su posición en la liga hasta el día anterior) / (minutos + k)
  tasa              = (conteo últimos 15 + k × tasa de temporada) / (minutos últimos 15 + k)
  esperado          = tasa × minutos esperados
k se elige con la primera mitad de la temporada (desvío de Poisson medio) y se mide con la segunda.
"""
from __future__ import annotations

from typing import Iterable, Optional

import numpy as np
import pandas as pd

from sports.compare import calibration_bins, season_games

DEFAULT_GRID = (30.0, 60.0, 120.0, 240.0, 480.0, 960.0)


def player_frame(cfg, pg: pd.DataFrame, tg: pd.DataFrame) -> pd.DataFrame:
    """Partidos de jugadores de campo de la temporada actual (sin pretemporada), con ceros deducidos y minutos."""
    from sports.dossier import fill_omitted_zeros

    d = cfg.raw["dossier"]
    season = season_games(cfg, tg)
    p = pg[pg["game_id"].isin(season["game_id"])].copy()
    if "is_goalie" in p.columns:
        p = p[pd.to_numeric(p["is_goalie"], errors="coerce").fillna(0) != 1]
    p = fill_omitted_zeros(cfg, p, tg)
    p["start_utc"] = pd.to_datetime(p["start_utc"])
    p["min"] = pd.to_numeric(p[d["minutes_col"]], errors="coerce") / 60.0
    p = p[p["min"] > 0]
    p["day"] = (p["start_utc"] - pd.Timedelta(hours=5)).dt.normalize()
    p["group"] = p["position"] if "position" in p.columns else p.get("started", 0)
    return p.sort_values(["start_utc", "game_id"]).reset_index(drop=True)


def predict(cfg, pg: pd.DataFrame, tg: pd.DataFrame, stat: str, k: float,
            frame: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Una fila por partido de jugador con al menos `min_games_for_rate` partidos previos: pred, real, fecha."""
    p = player_frame(cfg, pg, tg) if frame is None else frame
    p = p.copy()
    valid = p[stat].notna()
    p["_s"] = p[stat].where(valid, 0.0)
    p["_m"] = p["min"].where(valid, 0.0)
    p["_v"] = valid.astype(float)
    g = p.groupby("player_id", sort=False)
    prev = lambda col, win=None: (g[col].transform(lambda x: x.shift(1).rolling(win, min_periods=1).sum()) if win
                                  else g[col].transform(lambda x: x.shift(1).cumsum()))
    p["s15"], p["m15"], p["ss"], p["ms"], p["nv"] = prev("_s", 15), prev("_m", 15), prev("_s"), prev("_m"), prev("_v")
    p["exp_min"] = g["min"].transform(lambda x: x.shift(1).rolling(5, min_periods=1).mean())
    # tasa de la posición en la liga con los días ANTERIORES
    daily = p.groupby(["group", "day"])[["_s", "_m"]].sum().sort_index()
    cum = daily.groupby(level=0).cumsum() - daily
    cum = cum.rename(columns={"_s": "ps", "_m": "pm"}).reset_index()
    p = p.merge(cum, on=["group", "day"], how="left")
    prate = np.where(p["pm"] > 0, p["ps"] / p["pm"].where(p["pm"] > 0, 1.0), np.nan)
    season_rate = (p["ss"] + k * prate) / (p["ms"] + k)
    rate = (p["s15"] + k * season_rate) / (p["m15"] + k)
    p["pred"] = rate * p["exp_min"]
    need = int(cfg.raw["dossier"].get("min_games_for_rate", 3))
    ok = valid & (p["nv"] >= need) & p["pred"].notna()
    return p.loc[ok, ["player_id", "game_id", "start_utc", "pred", stat]].rename(columns={stat: "y"}).reset_index(drop=True)


def poisson_deviance(y, mu) -> np.ndarray:
    y, mu = np.asarray(y, float), np.clip(np.asarray(mu, float), 1e-9, None)
    with np.errstate(divide="ignore", invalid="ignore"):
        term = np.where(y > 0, y * np.log(y / mu), 0.0)
    return 2 * (term - (y - mu))


def choose_k(cfg, pg: pd.DataFrame, tg: pd.DataFrame, grid: Iterable[float] = DEFAULT_GRID,
             stats: Optional[Iterable[str]] = None) -> dict:
    """Mejor k por estadística (primera mitad) y su desvío en la segunda. Calibración de «anotará» en la segunda."""
    frame = player_frame(cfg, pg, tg)
    stats = list(stats or [c for c, _ in cfg.raw["dossier"]["player_stats"]])
    days = season_games(cfg, tg)["start_utc"]
    cut = days.iloc[int(len(days) * float(cfg.raw["compare"]["validation_share"]))]
    rows, best, preds = [], {}, {}
    for stat in stats:
        if stat not in frame.columns:
            continue
        for k in grid:
            pr = predict(cfg, pg, tg, stat, float(k), frame=frame)
            dev = poisson_deviance(pr["y"], pr["pred"])
            v, t = pr["start_utc"] < cut, pr["start_utc"] >= cut
            rows.append(dict(stat=stat, k=float(k), val_dev=float(dev[v].mean()), test_dev=float(dev[t].mean()),
                             n_val=int(v.sum()), n_test=int(t.sum())))
            preds[(stat, float(k))] = pr
        st = [r for r in rows if r["stat"] == stat]
        best[stat] = min(st, key=lambda r: r["val_dev"])["k"]
    out = {"best": best, "table": pd.DataFrame(rows), "cut": cut}
    if "goals" in best:
        pr = preds[("goals", best["goals"])]
        t = pr[pr["start_utc"] >= cut]
        out["goal_calibration"] = calibration_bins(1 - np.exp(-t["pred"]), (t["y"] >= 1).astype(float),
                                                   bins=(0.0, 0.05, 0.10, 0.15, 0.20, 0.30, 0.40, 1.0001))
        out["n_test_goals"] = int(len(t))
    return out
