"""Varianza de las líneas de jugador (puntos, combinadas): la del jugador acercada a la de su posición.

    dispersión de la posición = varianza dentro de cada jugador / media (todos los de su posición o rol)
    varianza = ((n − 1) × varianza del jugador + k × dispersión × esperado) / ((n − 1) + k)

Con pocos partidos manda la posición; con muchos, el jugador. Las combinadas (puntos + rebotes + asistencias) usan la
varianza de la suma por partido, no la suma de varianzas, porque esas cifras suben y bajan juntas.
`k` se elige con la primera mitad de la temporada y se mide con la segunda (`choose_var_k`)."""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional

import numpy as np
import pandas as pd
from scipy.stats import norm


def combined(frame: pd.DataFrame, cols: List[str]) -> pd.Series:
    """Suma de las estadísticas por partido; nula si falta alguna."""
    return frame[cols].apply(pd.to_numeric, errors="coerce").sum(axis=1, min_count=len(cols))


def position_dispersion(frame: pd.DataFrame, cols: List[str], group_col: str, min_games: int = 5) -> Dict:
    """{posición: varianza dentro del jugador / media}, con jugadores de al menos `min_games`. `None` = todos juntos."""
    d = pd.DataFrame({"v": combined(frame, cols), "g": frame[group_col], "p": frame["player_id"]}).dropna(subset=["v"])
    by = d.groupby(["g", "p"], dropna=False)["v"].agg(["count", "mean", "var"]).reset_index()
    by = by[by["count"] >= min_games]
    out = {}
    for key, x in [(None, by)] + list(by.groupby("g")):
        mean = float((x["mean"] * x["count"]).sum() / x["count"].sum()) if len(x) else 0.0
        dof = float((x["count"] - 1).sum()) if len(x) else 0.0
        if mean > 0 and dof > 0:
            out[key] = float((x["var"] * (x["count"] - 1)).sum() / dof / mean)
    return out


def shrunk_sd(var: Optional[float], n: int, expected: float, dispersion: Optional[float], k: float) -> Optional[float]:
    """Desviación típica contraída hacia la posición. None si no hay ni varianza propia ni dispersión de la posición."""
    own = 0.0 if var is None or not math.isfinite(var) or n < 2 else n - 1.0
    prior = 0.0 if dispersion is None or not math.isfinite(dispersion) or expected <= 0 else float(k)
    if own + prior <= 0:
        return None
    total = (own * float(var) if own else 0.0) + (prior * float(dispersion) * float(expected) if prior else 0.0)
    return math.sqrt(total / (own + prior)) if total > 0 else None


# ----------------------------------------------------------------------------- medición

def variance_predictions(cfg, pg: pd.DataFrame, tg: pd.DataFrame, cols: List[str], min_prior: int) -> pd.DataFrame:
    """Una fila por partido de jugador con ≥ `min_prior` previos: esperado, varianza propia (de la suma y con el método
    anterior, suma de varianzas), dispersión de su posición hasta el día anterior, y el valor real."""
    from sports.player_backtest import player_frame, predict

    d = cfg.raw["dossier"]
    frame = player_frame(cfg, pg, tg)
    out = None
    for c in cols:
        pr = predict(cfg, pg, tg, c, float(d["player_k_minutes"][c]), frame=frame).rename(columns={"pred": f"m_{c}", "y": f"y_{c}"})
        out = pr if out is None else out.merge(pr.drop(columns="start_utc"), on=["player_id", "game_id"])
    f = frame.assign(v=combined(frame, cols)).dropna(subset=["v"])
    g = f.groupby("player_id", sort=False)
    f["n"] = g.cumcount()
    f["var"] = g["v"].transform(lambda x: x.shift(1).expanding(2).var())
    f["old_var"] = sum(g[c].transform(lambda x: x.shift(1).expanding(5).var()) for c in cols)
    prev_mean = g["v"].transform(lambda x: x.shift(1).expanding(5).mean())
    f["dev2"], f["base"] = (f["v"] - prev_mean) ** 2 * (f["n"] / (f["n"] + 1.0)), prev_mean
    ok = f[f["base"].notna()]
    daily = ok.groupby(["group", "day"])[["dev2", "base"]].sum().sort_index()
    cum = (daily.groupby(level=0).cumsum() - daily).reset_index()
    cum["disp"] = cum["dev2"] / cum["base"].where(cum["base"] > 0)
    f = f.merge(cum[["group", "day", "disp"]], on=["group", "day"], how="left")
    out = out.merge(f[["player_id", "game_id", "n", "var", "old_var", "disp", "v"]], on=["player_id", "game_id"])
    out["mu"] = out[[f"m_{c}" for c in cols]].sum(axis=1)
    return out[(out["n"] >= min_prior) & out["var"].notna() & (out["mu"] > 0)].reset_index(drop=True)


def score(pred: pd.DataFrame, sd: np.ndarray) -> dict:
    """Log-verosimilitud normal media (menor es mejor) y cobertura del intervalo central del 80 %."""
    z = (pred["v"].to_numpy(float) - pred["mu"].to_numpy(float)) / sd
    return {"n": int(len(z)), "nll": float(np.mean(0.5 * z ** 2 + np.log(sd))),
            "cover80": float(np.mean(np.abs(z) <= norm.ppf(0.9)))}


def choose_var_k(cfg, pg: pd.DataFrame, tg: pd.DataFrame, cols: List[str], min_prior: int = 15,
                 grid: Iterable[float] = (0.0, 5.0, 10.0, 20.0, 40.0, 80.0, 1e6)) -> dict:
    """k elegido en la primera mitad de las filas y resultado de cada k (y del método anterior) en la segunda."""
    p = variance_predictions(cfg, pg, tg, cols, min_prior).sort_values("start_utc").reset_index(drop=True)
    cut = p["start_utc"].iloc[len(p) // 2]
    val, test = p[p["start_utc"] < cut], p[p["start_utc"] >= cut]

    def sds(x, k):
        own = x["n"].to_numpy(float) - 1.0
        prior = np.where(x["disp"].notna(), k, 0.0)
        tot = own * x["var"].to_numpy(float) + prior * x["disp"].fillna(0).to_numpy(float) * x["mu"].to_numpy(float)
        return np.maximum(np.sqrt(tot / (own + prior)), 1.0)

    rows = [dict(k="anterior", **{f"val_{a}": b for a, b in score(val, np.maximum(np.sqrt(val["old_var"]), 1.0)).items()},
                 **{f"test_{a}": b for a, b in score(test, np.maximum(np.sqrt(test["old_var"]), 1.0)).items()})]
    for k in grid:
        rows.append(dict(k=k, **{f"val_{a}": b for a, b in score(val, sds(val, k)).items()},
                         **{f"test_{a}": b for a, b in score(test, sds(test, k)).items()}))
    table = pd.DataFrame(rows)
    best = min(rows[1:], key=lambda r: r["val_nll"])["k"]
    return {"best": best, "table": table}
