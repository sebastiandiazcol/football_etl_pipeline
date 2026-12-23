"""Margen de las escaleras de jugador («N o más»), medido con sus propios precios.

La línea normal de un jugador tiene dos lados («más de» y «menos de»): sus dos precios dicen cuánto margen lleva y qué
probabilidad le da la casa al «más de». Esa es el ancla. Un escalón tiene un solo lado: para saber cuánto margen lleva
hay que saber qué probabilidad le da la casa, y eso sale de ajustar a la escalera entera una distribución que pase por
el ancla.

Precio de la casa como probabilidad (1 / cuota) = probabilidad + margen. El margen se describe con dos números:
- nivel `c`: lo que suman de más los dos lados de una línea (0,073 = 7,3 %);
- reparto `t`: 0 = proporcional a la probabilidad (el costo es el mismo en todas las cuotas); 1 = el mismo corte en
  cada precio (el costo sube con la cuota). Con cualquier reparto los dos lados de una línea suman 1 + c: las líneas
  de dos lados dan el nivel pero no el reparto; el reparto sale de las escaleras.

Distribución: binomial negativa sobre X / escala (escala 1 en lo que se cuenta de a uno, como rebotes, asistencias y
triples; mayor en puntos, que llegan de a 1, 2 y 3), con la media fijada por el ancla y la dispersión libre en cada
escalera. El error del ajuste se mide en pasos de la rejilla de precios de la casa: un ajuste perfecto deja 0,29 (lo
que mueve el redondeo del precio).

Costo en los términos de la app (`core/selection.py`): 1 − probabilidad sin margen × cuota.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

import numpy as np
import pandas as pd
from scipy.special import betainc

from sports.ladders import base_family, is_ladder, stat_key

GRID = ((2.0, 0.01), (2.5, 0.025), (4.0, 0.05), (6.0, 0.1), (7.0, 0.25), (12.0, 0.5))   # (cuota hasta, paso); después 1
T_GRID = np.round(np.arange(-0.5, 2.51, 0.1), 2)
C_GRID = np.round(np.arange(0.060, 0.0901, 0.0005), 4)
R_GRID = np.append(np.geomspace(0.5, 300.0, 60), 1e6)                                   # 1e6: prácticamente Poisson
SCALES = (1.0, 1.5, 2.0, 2.5, 3.0)
CAPTURE = ["event_id", "fetched_at", "scope", "participant"]                            # una consulta de un jugador
COLUMNS = CAPTURE[:2] + ["house", "scope", "participant", "stat", "family", "line", "kind", "rung", "odds",
                         "anchor_house", "anchor_line", "anchor_over", "anchor_under", "overround", "anchor_fair"]


# ----------------------------------------------------------------------------- precios y margen

def tick(odds) -> np.ndarray:
    """Paso de la rejilla de precios de la casa alrededor de cada cuota (medido en sus precios del 23/12/2026)."""
    o = np.asarray(odds, float)
    return np.select([o < top for top, _ in GRID], [step for _, step in GRID], 1.0)


def to_grid(odds) -> np.ndarray:
    """La cuota de la rejilla más cercana."""
    o = np.asarray(odds, float)
    return np.round(o / tick(o)) * tick(o)


def implied(p, c, t):
    """Precio de la casa como probabilidad (1 / cuota) de un resultado de probabilidad `p`."""
    return p + c * ((1.0 - t) * p + t / 2.0)


def fair(q, c, t):
    """Probabilidad sin margen de un precio `q` = 1 / cuota: la inversa de `implied`."""
    return (q - c * t / 2.0) / (1.0 + c * (1.0 - t))


def cost(q, c, t):
    """Costo en los términos de la app: 1 − probabilidad sin margen × cuota."""
    return 1.0 - fair(q, c, t) / q


def anchor_fair(q_over, q_under, t):
    """Probabilidad sin margen del «más de» de una línea de dos lados, con su propio nivel y el reparto `t`
    (con t = 0 es la de la app: proporcional)."""
    return fair(q_over, q_over + q_under - 1.0, t)


# ----------------------------------------------------------------------------- escalones con su ancla

def rung_table(rows: pd.DataFrame, cfg) -> pd.DataFrame:
    """Una fila por escalón guardado, con su ancla: la línea normal de dos lados del mismo jugador y estadística en la
    misma consulta, de su casa o, si allí solo tiene un lado, de otra casa. Sin ancla, sus columnas quedan vacías.

    `rows`: filas como las guarda la app (`house`, `family`, `scope`, `side`, `line`, `odds`, `participant` y, si hay
    varias consultas, `event_id` y `fetched_at`). La clave de estadística y escalón es la del motor de jugadores:
    `stat`, `family` (la de la línea normal), `line` = N − 0,5, `kind` = "ladder" y `rung` = N."""
    d = rows[rows["participant"].notna()].copy()
    for col, default in (("event_id", 0), ("fetched_at", "")):
        d[col] = d[col].fillna(default) if col in d else default
    keys = CAPTURE + ["family"]
    main = d[~is_ladder(d["family"]) & d["side"].isin(["over", "under"])]
    two = (main.pivot_table(index=keys + ["house", "line"], columns="side", values="odds", aggfunc="first")
           .reindex(columns=["over", "under"]).dropna().reset_index())
    two["overround"] = 1.0 / two["over"] + 1.0 / two["under"] - 1.0
    two["anchor_fair"] = (1.0 / two["over"]) / (1.0 + two["overround"])
    two = two.assign(_far=(two["anchor_fair"] - 0.5).abs()).sort_values("_far").drop_duplicates(keys + ["house"])
    two = two.drop(columns="_far").rename(columns={"house": "anchor_house", "line": "anchor_line", "over": "anchor_over",
                                                   "under": "anchor_under"})
    rung = d.loc[is_ladder(d["family"]), CAPTURE + ["house", "family", "line", "odds"]]
    rung = rung.assign(family=rung["family"].map(base_family), _row=np.arange(len(rung)))
    out = rung.merge(two, on=keys, how="left")
    out["_other"] = (out["anchor_house"] != out["house"]).astype(int)                   # primero la de su casa
    out = out.sort_values(["_row", "_other", "anchor_house"]).drop_duplicates("_row")
    out["stat"] = [stat_key(cfg, f) for f in out["family"]]
    out["rung"] = (out["line"] + 0.5).round().astype(int)
    out["kind"] = "ladder"
    return out[COLUMNS].reset_index(drop=True)


def on_main_line(rungs: pd.DataFrame) -> pd.DataFrame:
    """Escalones cuyo umbral es justo la línea normal de dos lados (la misma apuesta con dos precios): `steps`
    (pasos de la rejilla entre el precio del escalón y el del «más de»; negativo = el escalón paga menos), `margin`
    (precio / probabilidad sin margen − 1) y `cost`. Una fila por apuesta: dos casas con el mismo precio cuentan una
    vez. No supone ninguna distribución."""
    d = rungs[rungs["anchor_line"].notna() & (rungs["line"] == rungs["anchor_line"])]
    d = d.drop_duplicates(CAPTURE + ["family", "rung", "odds", "anchor_over", "anchor_under"]).copy()
    d["steps"] = np.round((d["odds"] - d["anchor_over"]) / tick(d["anchor_over"])).astype(int)
    d["margin"] = (1.0 / d["odds"]) / d["anchor_fair"] - 1.0
    d["cost"] = 1.0 - d["anchor_fair"] * d["odds"]
    return d.reset_index(drop=True)


def with_ladder(rungs: pd.DataFrame) -> pd.DataFrame:
    """Los escalones con ancla y su número de escalera (`ladder`). Dos casas con los mismos precios y la misma ancla
    comparten número: son una observación, no dos."""
    d = rungs[rungs["anchor_line"].notna()]
    numbers, parts = {}, []
    for key, g in d.groupby(CAPTURE + ["family", "house"], sort=True):
        g = g.sort_values("rung")
        signature = key[:-1] + (tuple(zip(g["rung"].tolist(), g["odds"].tolist())),
                                *(float(g[c].iloc[0]) for c in ("anchor_line", "anchor_over", "anchor_under")))
        parts.append(g.assign(ladder=numbers.setdefault(signature, len(numbers))))
    return pd.concat(parts, ignore_index=True) if parts else d.assign(ladder=pd.Series(dtype=int))


def unique_ladders(rungs: pd.DataFrame) -> pd.DataFrame:
    """Los escalones con ancla, cada escalera una sola vez (la de la primera casa); ordenado por escalera y escalón."""
    d = with_ladder(rungs)
    return d.drop_duplicates(["ladder", "rung"]).sort_values(["ladder", "rung"]).reset_index(drop=True)


# ----------------------------------------------------------------------------- distribución y ajuste

def _mean(top, a, r: float) -> np.ndarray:
    """Media de la binomial negativa de dispersión `r` con P(valor ≥ `top`) = `a` (bisección: crece con la media)."""
    lo, hi = np.full(np.shape(top), 1e-4), np.full(np.shape(top), 500.0)
    for _ in range(60):
        mid = (lo + hi) / 2.0
        above = betainc(top, r, mid / (r + mid)) > a
        hi, lo = np.where(above, mid, hi), np.where(above, lo, mid)
    return (lo + hi) / 2.0


def survival(n, line, a, r: float, scale=1.0) -> np.ndarray:
    """P(X ≥ n) con X / `scale` binomial negativa de dispersión `r` (muy grande = Poisson) y la media fijada por el
    ancla: P(X > línea normal) = `a`. Por fila: `line` y `a` son los de la escalera de ese escalón."""
    n, line, a = (np.asarray(x, float) for x in (n, line, a))
    mean = _mean((line + 0.5) / scale, a, r)
    return betainc(n / scale, r, mean / (r + mean))


@dataclass
class Profile:
    """Error del ajuste de cada escalera (suma de cuadrados, en pasos de precio) para cada reparto y nivel del margen,
    ya con la dispersión que mejor le va a esa escalera."""
    loss: np.ndarray                 # [reparto, nivel, escalera]
    ladders: pd.DataFrame            # una fila por escalera: ladder, participant, family, stat, rungs
    t_grid: np.ndarray
    c_grid: np.ndarray


def _arrays(rungs: pd.DataFrame, scale) -> tuple:
    d = rungs.sort_values(["ladder", "rung"]).reset_index(drop=True)
    first = d.drop_duplicates("ladder")
    idx = d["ladder"].map({k: i for i, k in enumerate(first["ladder"])}).to_numpy()
    s = np.array([float(scale.get(f, 1.0)) if isinstance(scale, dict) else float(scale) for f in first["family"]])
    top = (first["anchor_line"].to_numpy(float) + 0.5) / s
    odds = d["odds"].to_numpy(float)
    return d, first, idx, s, top, d["rung"].to_numpy(float) / s[idx], odds, tick(odds), np.flatnonzero(np.r_[True, np.diff(idx) > 0])


def _probabilities(first, idx, top, n, t, r_grid) -> tuple:
    """Por dispersión de la rejilla: probabilidad de cada escalón y media de cada escalera, con el ancla del reparto `t`."""
    a = anchor_fair(1.0 / first["anchor_over"].to_numpy(float), 1.0 / first["anchor_under"].to_numpy(float), t)
    means = np.stack([_mean(top, a, r) for r in r_grid])                                # [dispersión, escalera]
    prob = np.stack([betainc(n, r, m[idx] / (r + m[idx])) for r, m in zip(r_grid, means)])   # [dispersión, escalón]
    return prob, means


def profile(rungs: pd.DataFrame, scale=1.0, t_grid=T_GRID, c_grid=C_GRID, r_grid=R_GRID) -> Profile:
    """Ajusta cada escalera de `unique_ladders` con cada reparto y nivel de las rejillas. `scale`: número o
    {familia: escala}."""
    d, first, idx, s, top, n, odds, step, starts = _arrays(rungs, scale)
    loss = np.empty((len(t_grid), len(c_grid), len(first)))
    for i, t in enumerate(t_grid):
        prob, _ = _probabilities(first, idx, top, n, t, r_grid)
        for j, c in enumerate(c_grid):
            off = (1.0 / np.clip(implied(prob, c, t), 1e-9, None) - odds) / step
            loss[i, j] = np.add.reduceat(off ** 2, starts, axis=1).min(axis=0)
    ladders = first[["ladder", "participant", "family", "stat"]].assign(rungs=np.bincount(idx)).reset_index(drop=True)
    return Profile(loss, ladders, np.asarray(t_grid, float), np.asarray(c_grid, float))


def best(prof: Profile, mask=None, t: Optional[float] = None) -> dict:
    """Reparto y nivel con menor error en las escaleras de `mask` (todas si falta); con `t`, solo ese reparto.
    `rms`: error típico por escalón en pasos de precio."""
    keep = np.ones(len(prof.ladders), bool) if mask is None else np.asarray(mask, bool)
    rows = np.arange(len(prof.t_grid)) if t is None else np.array([int(np.argmin(np.abs(prof.t_grid - t)))])
    total = prof.loss[:, :, keep].sum(axis=2)[rows]
    i, j = np.unravel_index(total.argmin(), total.shape)
    n = int(prof.ladders.loc[keep, "rungs"].sum())
    return dict(t=float(prof.t_grid[rows[i]]), c=float(prof.c_grid[j]), rms=float(np.sqrt(total[i, j] / n)), rungs=n,
                ladders=int(keep.sum()))


def bootstrap(prof: Profile, mask=None, resamples: int = 2000, seed: int = 20261223) -> pd.DataFrame:
    """Reparto y nivel en cada remuestreo de jugadores enteros (cada uno con todas sus escaleras): de ahí salen los
    intervalos. Columnas `t` y `c`."""
    keep = np.ones(len(prof.ladders), bool) if mask is None else np.asarray(mask, bool)
    who = prof.ladders.loc[keep, "participant"].to_numpy(dtype=object)
    players = np.array(sorted(set(who)), dtype=object)
    member = (who[None, :] == players[:, None]).astype(float)                           # [jugador, escalera]
    picks = np.random.default_rng(seed).integers(0, len(players), size=(resamples, len(players)))
    counts = np.zeros((resamples, len(players)))
    np.add.at(counts, (np.arange(resamples)[:, None], picks), 1.0)
    flat = prof.loss[:, :, keep].reshape(-1, int(keep.sum()))                           # [reparto · nivel, escalera]
    where = (flat @ (counts @ member).T).argmin(axis=0)
    return pd.DataFrame({"t": prof.t_grid[where // len(prof.c_grid)], "c": prof.c_grid[where % len(prof.c_grid)]})


def fitted(rungs: pd.DataFrame, c: float, t: float, scale=1.0, r_grid=R_GRID) -> pd.DataFrame:
    """Con ese margen, la distribución de cada escalera: `p_fit` (probabilidad ajustada del escalón), `r_fit`,
    `mean_fit` y `scale` (dispersión, media y escala de la escalera) y `steps_off` (precio del ajuste − precio real,
    en pasos)."""
    d, first, idx, s, top, n, odds, step, starts = _arrays(rungs, scale)
    prob, means = _probabilities(first, idx, top, n, t, r_grid)
    off = (1.0 / np.clip(implied(prob, c, t), 1e-9, None) - odds) / step
    pick = np.add.reduceat(off ** 2, starts, axis=1).argmin(axis=0)                     # mejor dispersión por escalera
    row, lad = np.arange(len(d)), np.arange(len(first))
    return d.assign(p_fit=prob[pick[idx], row], r_fit=np.asarray(r_grid, float)[pick][idx],
                    mean_fit=(means[pick, lad] * s)[idx], scale=s[idx], steps_off=off[pick[idx], row])


def choose_scale(rungs: pd.DataFrame, c: float, t: float, scales=SCALES, r_grid=R_GRID) -> Dict[str, dict]:
    """Por familia, la escala con menor error con ese margen: {familia: {"scale", "rms", "tried": {escala: rms}}}."""
    out = {}
    for family, g in rungs.groupby("family"):
        tried = {float(s): float(np.sqrt((fitted(g, c, t, float(s), r_grid)["steps_off"] ** 2).mean())) for s in scales}
        scale = min(tried, key=tried.get)
        out[str(family)] = dict(scale=scale, rms=tried[scale], tried=tried)
    return out


# ----------------------------------------------------------------------------- lo que se informa

def one_by_one(rungs: pd.DataFrame) -> list:
    """Familias cuya escalera trae todos los números seguidos (3+, 4+, 5+…): lo que se cuenta de a uno. Solo en ellas
    la forma de la distribución está fijada de antemano, y solo ellas miden el reparto del margen."""
    out = []
    for family, g in rungs.groupby("family"):
        gaps = g.sort_values("rung").groupby(CAPTURE + ["house"])["rung"].diff().dropna()
        if len(gaps) and gaps.min() == 1:
            out.append(str(family))
    return sorted(out)


def readings(rungs: pd.DataFrame, c: float, t: float, level: Optional[float] = None) -> pd.DataFrame:
    """Probabilidad de mercado (`fair_…`) y costo (`cost_…`) de cada escalón con tres lecturas del margen:
    - `flat`: parejo (reparto 0), lo que hace hoy la app con las líneas de dos lados;
    - `cut`: el mismo corte en cada precio (reparto 1);
    - `measured`: el nivel `c` y el reparto `t` ajustados a las escaleras (una sola fórmula del precio).
    Parejo y corte fijo usan el nivel de la línea de dos lados de ese jugador (`level` en la tabla; si no la tiene, el
    general, `level`). Un precio tan largo que la lectura no da una probabilidad positiva queda vacío."""
    d = rungs.copy()
    q = 1.0 / d["odds"].to_numpy(float)
    general = c if level is None else level
    own = pd.to_numeric(d["overround"], errors="coerce").fillna(general).to_numpy(float) if "overround" in d else np.full(len(d), general)
    d["level"] = own
    for name, level_used, split in (("flat", own, 0.0), ("cut", own, 1.0), ("measured", c, float(t))):
        p = fair(q, level_used, split)
        p = np.where((p > 0) & (p < 1), p, np.nan)
        d[f"fair_{name}"], d[f"cost_{name}"] = p, 1.0 - p / q
    return d


def cost_at(prices, t: float, c: float, draws: Optional[pd.DataFrame] = None, level: Optional[float] = None) -> pd.DataFrame:
    """Costo a cada cuota con las tres lecturas: `flat` y `cut` con el nivel `level` (el de las líneas normales; si
    falta, `c`) y `measured` con el nivel `c` y el reparto `t`; con los remuestreos de `bootstrap`, el intervalo 90 %
    del medido (`low`, `high`)."""
    prices = [float(o) for o in prices]
    q = 1.0 / np.asarray(prices)
    general = c if level is None else level
    out = pd.DataFrame({"odds": prices, "flat": cost(q, general, 0.0), "cut": cost(q, general, 1.0), "measured": cost(q, c, t)})
    out["low"] = out["high"] = np.nan
    if draws is not None and len(draws):
        every = cost(q[None, :], draws["c"].to_numpy(float)[:, None], draws["t"].to_numpy(float)[:, None])
        out["low"], out["high"] = np.percentile(every, 5, axis=0), np.percentile(every, 95, axis=0)
    return out


def real_dispersion(games: pd.DataFrame, prop_stats: Dict[str, list], min_seconds: float = 1440.0, min_games: int = 15,
                    min_prior: int = 10) -> dict:
    """Anchura real de cada estadística en los jugadores habituales (al menos `min_games` partidos y `min_seconds` de
    media): cada partido se compara con la media de los partidos ANTERIORES del mismo jugador (al menos `min_prior`),
    como quien pronostica sin saber nada más. `ratio` = varianza / media (1 = Poisson; más = más irregular); `r` = la
    dispersión de la binomial negativa con esa anchura. {familia: {"ratio", "r", "players", "games"}}; vacío si no hay
    nadie."""
    d = games[games["seconds"] > 0]
    d = d.sort_values(["player_id", "start_utc"] if "start_utc" in d else ["player_id"], kind="stable")
    by = d.groupby("player_id")["seconds"].agg(["size", "mean"])
    d = d[d["player_id"].isin(by[(by["size"] >= min_games) & (by["mean"] >= min_seconds)].index)]
    out = {}
    for family, columns in prop_stats.items():
        if d.empty or any(col not in d for col in columns):
            continue
        value = d[list(columns)].sum(axis=1, min_count=len(columns))
        g = value.groupby(d["player_id"])
        prior = g.cumcount()
        mean = (g.cumsum() - value) / prior.where(prior > 0)                            # media de los anteriores
        ok = (prior >= min_prior) & value.notna() & mean.notna()
        x, m = value[ok].to_numpy(float), mean[ok].to_numpy(float)
        if not len(x) or m.sum() <= 0:
            continue
        extra = float(((x - m) ** 2 - m).sum())                                         # varianza por encima de Poisson
        out[family] = dict(ratio=float(((x - m) ** 2).sum() / m.sum()), r=float((m ** 2).sum() / extra) if extra > 0 else 1e6,
                           players=int(d.loc[ok, "player_id"].nunique()), games=int(len(x)))
    return out
