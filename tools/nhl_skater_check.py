# tools/nhl_skater_check.py
"""Motor de patinadores NHL (`sports/hockey/skater_engine.py`) contra el modelo de hoy, en partidos ya descargados.

Uso:  python tools/nhl_skater_check.py --data <carpeta de datos> [--fold validacion prueba todo] [--jobs 2]
                                       [--cache <carpeta>] [--out predicciones.csv] [--dispersion] [--staleness 1 3 7]

No llama a ninguna API ni escribe en la carpeta de datos (la abre en solo lectura). Cada partido se predice solo con
los partidos que empezaron antes del primer partido de su día. Unidad: un patinador en un partido que jugó, con 15
partidos anteriores él y 15 cada equipo. Los partidos evaluables se parten en el tiempo: el primer 60 % («validacion»,
donde se eligió todo) y el 40 % final («prueba», que no se miró al elegir). «todo» junta los dos.

Modelos que se comparan, en las mismas unidades y las mismas líneas:
  hoy               `sports.dossier.players` (el código real del dossier) con Poisson, como `player_props`.
                    En bloqueos y golpes hoy no hay modelo: se usa el mismo método añadiendo la columna.
  posición          la media por partido de su posición en la liga (referencia trivial).
  simple            cada estadística acercada sola a la media de su posición.
  conjunto          todas las tasas del jugador acercadas juntas (caja + jugada a jugada).
  conjunto+entorno  lo anterior por el entorno del partido (rival y sede donde la medición mostró que ayudan).
  completo          lo anterior con la dispersión por mercado y posición. Es el modelo que se propone.
  caja              el modelo completo sin jugada a jugada (lo que saldría solo con Gold).

Imprime log loss y Brier de pasar líneas cercanas al nivel del jugador, con la diferencia contra «hoy» y su intervalo
del 90 % remuestreando partidos enteros; error de la media, calibración y cobertura del intervalo de conteos.
"""
from __future__ import annotations

import argparse
import copy
import dataclasses
import hashlib
import math
import os
import pickle
import sqlite3
import sys
import tempfile
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.stats import nbinom, poisson

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
warnings.filterwarnings("ignore")

from sports.compare import season_games  # noqa: E402
from sports.config import load_sport  # noqa: E402
from sports.dossier import player_props, players  # noqa: E402
from sports.hockey import skater_engine as SE  # noqa: E402
from sports.hockey import skater_features as SF  # noqa: E402

VAL_SHARE = 0.60                                   # parte inicial de los partidos evaluables donde se elige todo
NEAR = (0.15, 0.85)                                # una línea es «cercana» si su probabilidad con la media propia cae aquí
RESAMPLES, SEED = 4000, 7
FOLDS = {"validacion": ("validacion",), "prueba": ("prueba",), "todo": ("validacion", "prueba")}
EXTRA_PRODUCTION = [["blocks", "Bloqueos"], ["hits", "Golpes"]]      # mercados que el dossier de hoy no proyecta
MODELS = ("hoy", "posición", "simple", "conjunto", "conjunto+entorno", "completo", "caja")
PROPOSED = "completo"
LABELS = {"sog": "tiros a puerta", "blocks": "bloqueos", "points": "puntos (1 o más)", "assists": "asistencias (1 o más)",
          "hits": "golpes", "goals": "anotará (oculto en la app)"}
PREDICTION_COLUMNS = ["game_id", "start_utc", "fold", "team_id", "player_id", "stat", "line", "near", "main", "real",
                      "mean_today", "prob_today", "mean_new", "prob_new"]


# ----------------------------------------------------------------------------- datos

def read_data(data_dir) -> tuple:
    """(cfg, team_game, player_game, jugada a jugada o None, goles o None) de `<carpeta>/nhl/`, en solo lectura."""
    base = Path(data_dir) / "nhl"
    gold = sqlite3.connect(f"{(base / 'gold.db').resolve().as_uri()}?mode=ro", uri=True)
    tg, pg = pd.read_sql("select * from team_game", gold), pd.read_sql("select * from player_game", gold)
    gold.close()
    pbp = goals = None
    if (base / "silver.db").exists():
        silver = sqlite3.connect(f"{(base / 'silver.db').resolve().as_uri()}?mode=ro", uri=True)
        pbp = pd.read_sql("select game_id, type_name, competitor_num, player_ids, comment from pbp_event "
                          "where type_name in ('Shot', 'Miss', 'Giveaway')", silver)
        goals = pd.read_sql("select game_id, player_id, event_name, sub_type_name from game_event where event_name = 'Gol'", silver)
        silver.close()
    return load_sport("nhl"), tg, pg, pbp, goals


def prepare(cfg, tg: pd.DataFrame, pg: pd.DataFrame, pbp=None, goals=None, min_games: int = 15) -> tuple:
    """(partidos de la temporada, tabla de patinadores marcada, team_game y player_game de esos partidos)."""
    tg, pg = tg.copy(), pg.copy()
    tg["start_utc"], pg["start_utc"] = pd.to_datetime(tg["start_utc"]), pd.to_datetime(pg["start_utc"])
    games = season_games(cfg, tg)
    tg, pg = tg[tg["game_id"].isin(games["game_id"])], pg[pg["game_id"].isin(games["game_id"])]
    counts = None
    if pbp is not None and len(pbp):
        counts = SF.pbp_counts(pbp[pbp["game_id"].isin(games["game_id"])], pg, tg, goals)
    return games, mark_units(SF.skater_table(cfg, pg, tg, counts), games, min_games), tg, pg


def mark_units(table: pd.DataFrame, games: pd.DataFrame, min_games: int = 15) -> pd.DataFrame:
    """Añade a la tabla lo que define las unidades: partidos anteriores del jugador y de cada equipo, el tramo
    (previo / validacion / prueba) y la media propia anterior de cada estadística (`m0_<estadística>`)."""
    t = table.sort_values(SE.ORDER).reset_index(drop=True)
    t["gp_prior"] = t.groupby("player_id").cumcount()
    side = pd.concat([games[["game_id", "start_utc", "home_id"]].rename(columns={"home_id": "team_id"}),
                      games[["game_id", "start_utc", "away_id"]].rename(columns={"away_id": "team_id"})])
    side = side.sort_values(["start_utc", "game_id"])
    side["team_prior"] = side.groupby("team_id").cumcount()
    t = t.merge(side[["game_id", "team_id", "team_prior"]], on=["game_id", "team_id"], how="left")
    t = t.merge(side[["game_id", "team_id", "team_prior"]].rename(columns={"team_id": "opp_id", "team_prior": "opp_prior"}),
                on=["game_id", "opp_id"], how="left")
    t = t.merge(games[["game_id", "day"]], on="game_id", how="left")
    t["game_ok"] = (t["team_prior"] >= min_games) & (t["opp_prior"] >= min_games)
    ok = t.loc[t["game_ok"], ["game_id", "start_utc", "day"]].drop_duplicates("game_id").sort_values(["start_utc", "game_id"])
    cut = ok["day"].iloc[int(len(ok) * VAL_SHARE)] if len(ok) else None
    t["fold"] = np.where(~t["game_ok"], "previo", np.where(t["day"] < cut, "validacion", "prueba")) if len(ok) else "previo"
    for stat in SE.STATS:
        value = t[stat].astype(float)
        by = value.groupby(t["player_id"])
        n = by.transform(lambda x: x.notna().cumsum().shift(1).fillna(0))
        total = by.transform(lambda x: x.fillna(0).cumsum().shift(1).fillna(0))
        t[f"m0_{stat}"] = np.where(n > 0, total / n.where(n > 0, 1), np.nan)
    t.attrs["cut_day"] = cut
    return t


def evaluable_games(table: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    return games[games["game_id"].isin(table.loc[table["game_ok"], "game_id"])]


# ----------------------------------------------------------------------------- el modelo de hoy

def _extended(cfg):
    raw = copy.deepcopy(cfg.raw)
    have = {c for c, _ in raw["dossier"]["player_stats"]}
    raw["dossier"]["player_stats"] = list(raw["dossier"]["player_stats"]) + [e for e in EXTRA_PRODUCTION if e[0] not in have]
    return dataclasses.replace(cfg, raw=raw)


def production(cfg, pg: pd.DataFrame, tg: pd.DataFrame, games: pd.DataFrame, ok_games: pd.DataFrame,
               shard: int = 0, shards: int = 1) -> pd.DataFrame:
    """Proyección del dossier de hoy (`sports.dossier.players`, sin tocar) para cada equipo de cada partido evaluable,
    solo con lo anterior a su día. Una fila por partido, jugador y estadística: `prod` (media) y `prod_n`."""
    ext = _extended(cfg)
    first = games.groupby("day")["start_utc"].min()
    out = []
    for i, (day, block) in enumerate(ok_games.groupby("day", sort=True)):
        if i % shards != shard:
            continue
        tg_b, pg_b = tg[tg["start_utc"] < first[day]], pg[pg["start_utc"] < first[day]]
        for gm in block.itertuples(index=False):
            for team in (gm.home_id, gm.away_id):
                for r in players(ext, pg_b, tg_b, int(team), "x"):
                    for stat in SE.STATS:
                        s = r["stats"].get(stat) or {}
                        out.append((int(gm.game_id), int(team), int(r["player_id"]), stat, s.get("proj"), s.get("n")))
    d = pd.DataFrame(out, columns=["game_id", "team_id", "player_id", "stat", "prod", "prod_n"])
    return d.astype({"prod": float, "prod_n": float})


def _production_shard(job: tuple) -> pd.DataFrame:
    path, shard, shards = job
    with open(path, "rb") as fh:
        cfg, pg, tg, games, ok_games = pickle.load(fh)
    return production(cfg, pg, tg, games, ok_games, shard, shards)


def production_parallel(cfg, pg, tg, games, ok_games, jobs: int, work_dir: Path) -> pd.DataFrame:
    if jobs <= 1:
        return production(cfg, pg, tg, games, ok_games)
    path = work_dir / "_produccion_entrada.pkl"
    with open(path, "wb") as fh:
        pickle.dump((cfg, pg, tg, games, ok_games), fh)
    with ProcessPoolExecutor(jobs) as pool:
        parts = list(pool.map(_production_shard, [(str(path), i, jobs) for i in range(jobs)]))
    path.unlink()
    return pd.concat(parts, ignore_index=True)


def verify_production(cfg, pg, tg, games, ok_games, team_games: int = 3) -> int:
    """Comprueba en unos equipos que (1) añadir bloqueos y golpes no cambia las estadísticas reales del dossier y
    (2) la probabilidad que publica `player_props` es Poisson sobre esa proyección, que es lo que aquí se usa como
    «hoy». Devuelve cuántas probabilidades comparó; AssertionError si algo no cuadra."""
    ext, first, checked, done = _extended(cfg), games.groupby("day")["start_utc"].min(), 0, 0
    real_stats = [c for c, _ in cfg.raw["dossier"]["player_stats"]]
    families = {fam: cols for fam, cols in cfg.raw["dossier"]["prop_stats"].items()
                if fam not in cfg.raw["dossier"].get("hidden_props", [])}
    for gm in ok_games.sort_values("start_utc", ascending=False).itertuples(index=False):
        tg_b, pg_b = tg[tg["start_utc"] < first[gm.day]], pg[pg["start_utc"] < first[gm.day]]
        plist = players(cfg, pg_b, tg_b, int(gm.home_id), "x")
        for a, b in zip(plist, players(ext, pg_b, tg_b, int(gm.home_id), "x")):
            assert a["player_id"] == b["player_id"] and a["exp_minutes"] == b["exp_minutes"]
            assert all((a["stats"][c] or {}).get("proj") == (b["stats"][c] or {}).get("proj") for c in real_stats)
        rows, names = [], {}
        for p in plist:
            names[p["name"]] = SimpleNamespace(player_id=p["player_id"], ok=True)
            for fam, cols in families.items():
                proj = [(p["stats"].get(c) or {}).get("proj") for c in cols]
                if any(x is None for x in proj):
                    continue
                yes = cols == ["points"]
                line = 1.0 if yes else math.floor(sum(proj)) + 0.5
                rows.append(dict(family=fam, participant=p["name"], scope="game", includes_ot=True, includes_so=False,
                                 side="yes" if yes else "over", line=line, fair=0.5, best_odds=1.9, best_house="x", is_main=True))
        odds = SimpleNamespace(status="ok", markets=pd.DataFrame(rows), fetched_at=None, by_house=pd.DataFrame())
        for r in player_props(cfg, odds, [{**p, "is_home": True} for p in plist], pg_b, tg_b, names):
            if r["model"] is not None:
                assert abs(r["model"] - float(poisson.sf(math.floor(r["line"]), r["proj"]))) < 1e-12, r
                checked += 1
        done += 1
        if done >= team_games:
            break
    return checked


# ----------------------------------------------------------------------------- el motor nuevo, partido a partido

def engine_walk(table: pd.DataFrame, tg: pd.DataFrame, games: pd.DataFrame, ok_games: pd.DataFrame, params) -> pd.DataFrame:
    """Proyección del motor para quien jugó cada partido evaluable, solo con lo anterior a su día. Una fila por partido,
    jugador y estadística: media simple, conjunta y de caja (sin entorno), el multiplicador del entorno, el alfa y la
    media por partido de su posición."""
    box = table.drop(columns=[c for c in SF.PBP_COUNTS if c in table.columns])
    simple = dataclasses.replace(params, variant="simple")
    first = games.groupby("day")["start_utc"].min()
    out = []
    for day, block in ok_games.groupby("day", sort=True):
        before = table["start_utc"] < first[day]
        tg_b = tg[tg["start_utc"] < first[day]]
        engines = {"simple": SE.SkaterEngine(table[before], simple), "conjunto": SE.SkaterEngine(table[before], params),
                   "caja": SE.SkaterEngine(box[before], params)}
        position = table[before].groupby("pos")[list(SE.STATS)].mean()
        today = table[table["game_id"].isin(block["game_id"])]
        for (game_id, team_id), rows in today.groupby(["game_id", "team_id"], sort=True):
            ctx = SE.default_context(tg_b, int(team_id), int(rows["opp_id"].iloc[0]), bool(rows["is_home"].iloc[0]), params)
            ids = [int(x) for x in rows["player_id"]]
            f = {k: e.frame(ids).set_index(["player_id", "stat"]) for k, e in engines.items()}
            d = f["conjunto"][["alpha", "games_used", "model"]].copy()
            for k in f:
                d[k] = f[k]["mean"].astype(float)
            d = d.reset_index()
            d["mult"] = d["stat"].map(lambda s: ctx.multiplier(SE.DRIVER[s]))
            pos = d["player_id"].map(dict(zip(rows["player_id"], rows["pos"])))
            d["posición"] = [position.loc[p, s] if p in position.index else np.nan for p, s in zip(pos, d["stat"])]
            out.append(d.assign(game_id=int(game_id), team_id=int(team_id)))
    return pd.concat(out, ignore_index=True)


def assemble(table: pd.DataFrame, prod: pd.DataFrame, walk: pd.DataFrame, min_games: int = 15) -> pd.DataFrame:
    """Unidades evaluables en largo (una fila por partido, jugador y estadística) con lo real y la media de cada modelo."""
    keep = table[table["game_ok"] & (table["gp_prior"] >= min_games)]
    ids = ["game_id", "start_utc", "day", "fold", "team_id", "player_id", "pos"]
    parts = [keep[ids].assign(stat=s, y=keep[s].astype(float), m0=keep[f"m0_{s}"].astype(float)) for s in SE.STATS]
    u = pd.concat(parts, ignore_index=True).dropna(subset=["y"])
    u = u.merge(prod, on=["game_id", "team_id", "player_id", "stat"], how="left")
    u = u.merge(walk, on=["game_id", "team_id", "player_id", "stat"], how="left")
    u = u.rename(columns={"prod": "hoy"})
    u["conjunto+entorno"] = u["conjunto"] * u["mult"]
    u["completo"] = u["conjunto+entorno"]
    u["caja"] = u["caja"] * u["mult"]
    return u.sort_values(["start_utc", "game_id", "team_id", "player_id", "stat"]).reset_index(drop=True)


def model_alpha(u: pd.DataFrame, model: str) -> np.ndarray:
    """Dispersión que usa cada modelo: solo «completo» y «caja» llevan el alfa del mercado y la posición."""
    return u["alpha"].to_numpy(float) if model in ("completo", "caja") else np.zeros(len(u))


# ----------------------------------------------------------------------------- métricas

def line_rows(u: pd.DataFrame, lines: Sequence[float], models: Sequence[str]) -> pd.DataFrame:
    """Filas (unidad, línea) de UNA estadística, con las líneas cercanas al nivel del jugador: las que, con su media
    por partido anterior y Poisson, tienen probabilidad entre 15 % y 85 %. `main` marca la más cercana al 50 %."""
    m0, y = np.clip(u["m0"].to_numpy(float), 1e-6, None), u["y"].to_numpy(float)
    ref = np.column_stack([poisson.sf(math.floor(line), m0) for line in lines])
    best = np.argmin(np.abs(ref - 0.5), axis=1)
    parts = []
    for j, line in enumerate(lines):
        near = (ref[:, j] >= NEAR[0]) & (ref[:, j] <= NEAR[1])
        d = {"game_id": u["game_id"].to_numpy()[near], "player_id": u["player_id"].to_numpy()[near], "line": line,
             "y": (y[near] > line).astype(float), "main": (best == j)[near]}
        for m in models:
            d[m] = SE.prob_over(u[m].to_numpy(float), line, model_alpha(u, m))[near]
        parts.append(pd.DataFrame(d))
    return pd.concat(parts, ignore_index=True)


def log_loss(p, y) -> np.ndarray:
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def boot(diff, groups, seed: int = SEED, n: int = RESAMPLES) -> Tuple[float, float, float]:
    """Media de `diff` y su intervalo del 90 % remuestreando partidos enteros (nunca filas)."""
    g = pd.DataFrame({"g": np.asarray(groups), "d": np.asarray(diff, float)}).groupby("g")["d"].agg(["sum", "count"])
    s, c = g["sum"].to_numpy(), g["count"].to_numpy()
    pick = np.random.default_rng(seed).integers(0, len(s), (n, len(s)))
    draws = s[pick].sum(axis=1) / c[pick].sum(axis=1)
    return float(s.sum() / c.sum()), float(np.quantile(draws, 0.05)), float(np.quantile(draws, 0.95))


def compare(rows: pd.DataFrame, models: Sequence[str], base: str = "hoy") -> pd.DataFrame:
    """Log loss y Brier de cada modelo y su diferencia contra `base` con intervalo (negativo = mejor que `base`)."""
    y, out = rows["y"].to_numpy(), []
    for m in models:
        ll, br = log_loss(rows[m], y), (rows[m].to_numpy() - y) ** 2
        row = dict(model=m, rows=len(rows), games=rows["game_id"].nunique(), logloss=ll.mean(), brier=br.mean())
        if m != base:
            row["d_ll"], row["ll_lo"], row["ll_hi"] = boot(ll - log_loss(rows[base], y), rows["game_id"])
            row["d_br"], row["br_lo"], row["br_hi"] = boot(br - (rows[base].to_numpy() - y) ** 2, rows["game_id"])
        out.append(row)
    return pd.DataFrame(out)


def mean_errors(u: pd.DataFrame, models: Sequence[str]) -> pd.DataFrame:
    """Error absoluto medio de la media y CRPS de la distribución del conteo (menos es mejor en los dos)."""
    y, ks, out = u["y"].to_numpy(float), np.arange(0, 21), []
    for m in models:
        mu, a = np.clip(u[m].to_numpy(float), 1e-6, None), model_alpha(u, m)
        safe = np.where(a > 0, a, 1.0)[:, None]
        cdf = np.where(a[:, None] > 0, nbinom.cdf(ks[None, :], 1.0 / safe, 1.0 / (1.0 + safe * mu[:, None])),
                       poisson.cdf(ks[None, :], mu[:, None]))
        crps = ((cdf - (y[:, None] <= ks[None, :])) ** 2).sum(axis=1)
        out.append(dict(model=m, mae=float(np.abs(y - mu).mean()), crps=float(crps.mean()), bias=float((mu - y).mean())))
    return pd.DataFrame(out)


def calibration(rows: pd.DataFrame, model: str, edges=(0, .1, .2, .3, .4, .5, .6, .7, .8, .9, 1.0001)) -> pd.DataFrame:
    """Lo que el modelo dice contra lo que pasa, por tramos de probabilidad."""
    cut = pd.cut(rows[model], list(edges), right=False)
    return rows.groupby(cut, observed=True).agg(n=("y", "size"), says=(model, "mean"), happens=("y", "mean")).reset_index(drop=True)


def interval_coverage(u: pd.DataFrame, model: str = PROPOSED, level: float = 0.90) -> float:
    """Parte de los partidos en que el conteo real cae dentro del intervalo de conteos del modelo."""
    mu, a, y = np.clip(u[model].to_numpy(float), 1e-6, None), model_alpha(u, model), u["y"].to_numpy(float)
    safe = np.where(a > 0, a, 1.0)
    lo_q, hi_q = (1 - level) / 2, 1 - (1 - level) / 2
    lo = np.where(a > 0, nbinom.ppf(lo_q, 1 / safe, 1 / (1 + safe * mu)), poisson.ppf(lo_q, mu))
    hi = np.where(a > 0, nbinom.ppf(hi_q, 1 / safe, 1 / (1 + safe * mu)), poisson.ppf(hi_q, mu))
    return float(((y >= lo) & (y <= hi)).mean())


def dispersion_table(u: pd.DataFrame, model: str = "conjunto+entorno") -> pd.DataFrame:
    """Alfa por mercado y posición por máxima verosimilitud con todas las unidades que se le pasen, y cuánto mejora la
    verosimilitud por unidad frente a Poisson con su error típico entre partidos. Se propone el alfa solo si la mejora
    supera ese error; si no, 0 (Poisson)."""
    out = []
    for (stat, pos), g in u.dropna(subset=[model]).groupby(["stat", "pos"], sort=True):
        y, mu = g["y"].to_numpy(float), np.clip(g[model].to_numpy(float), 1e-6, None)
        alpha = SE.fit_dispersion(y, mu)
        gain = np.zeros(len(g)) if alpha == 0 else nbinom.logpmf(y, 1 / alpha, 1 / (1 + alpha * mu)) - poisson.logpmf(y, mu)
        per_game = pd.Series(gain).groupby(g["game_id"].to_numpy()).sum()
        error = float(per_game.std(ddof=1) * math.sqrt(len(per_game)) / len(g)) if len(per_game) > 1 else 0.0
        out.append(dict(stat=stat, pos=pos, units=len(g), alpha_ml=alpha, gain=float(gain.mean()), error=error,
                        proposed=round(alpha, 2) if gain.mean() > error else 0.0))
    return pd.DataFrame(out)


def predictions(u: pd.DataFrame, params) -> pd.DataFrame:
    """Tabla para recomputar las métricas por fuera: una fila por unidad y línea usual, con la media y la
    probabilidad del modelo de hoy y del propuesto, y lo que pasó."""
    parts = []
    for stat, g in u.groupby("stat", sort=True):
        lines = params.lines[stat]
        m0 = np.clip(g["m0"].to_numpy(float), 1e-6, None)
        ref = np.column_stack([poisson.sf(math.floor(line), m0) for line in lines])
        best = np.argmin(np.abs(ref - 0.5), axis=1)
        for j, line in enumerate(lines):
            parts.append(pd.DataFrame({
                "game_id": g["game_id"].to_numpy(), "start_utc": g["start_utc"].to_numpy(), "fold": g["fold"].to_numpy(),
                "team_id": g["team_id"].to_numpy(), "player_id": g["player_id"].to_numpy(), "stat": stat, "line": line,
                "near": (ref[:, j] >= NEAR[0]) & (ref[:, j] <= NEAR[1]), "main": best == j, "real": g["y"].to_numpy(),
                "mean_today": g["hoy"].to_numpy(float), "prob_today": SE.prob_over(g["hoy"].to_numpy(float), line, 0.0),
                "mean_new": g[PROPOSED].to_numpy(float),
                "prob_new": SE.prob_over(g[PROPOSED].to_numpy(float), line, model_alpha(g, PROPOSED))}))
    d = pd.concat(parts, ignore_index=True)
    d.loc[d["mean_today"].isna(), "prob_today"] = np.nan
    return d[PREDICTION_COLUMNS]


# ----------------------------------------------------------------------------- referencia de la liga guardada

def main_line(m0, lines: Sequence[float]) -> Tuple[np.ndarray, np.ndarray]:
    """Línea principal de cada unidad (la más cercana al 50 % con su media propia anterior) y si es «cercana»."""
    m0 = np.clip(np.asarray(m0, float), 1e-6, None)
    ref = np.column_stack([poisson.sf(math.floor(line), m0) for line in lines])
    best = np.argmin(np.abs(ref - 0.5), axis=1)
    own = ref[np.arange(len(m0)), best]
    return np.asarray(lines, float)[best], (own >= NEAR[0]) & (own <= NEAR[1])


def staleness(table: pd.DataFrame, games: pd.DataFrame, ok_games: pd.DataFrame, units: pd.DataFrame, params,
              ages: Sequence[int] = (1, 3, 7), fold: str = "prueba", stats: Optional[Sequence[str]] = None) -> pd.DataFrame:
    """Cuánto se mueve la probabilidad de la línea principal si la referencia de la liga guardada tiene días.

    Hace lo que hará la app: el motor con los partidos de los jugadores de los dos equipos (al día) más la referencia
    de la liga calculada con lo que había `edad` días antes del primer partido del día. Lo compara con lo que se
    midió con la liga entera (columna «caja» de las unidades). La edad 0 tiene que dar 0: comprueba que la
    referencia guardada basta. Solo con la caja, que es lo que hay en Gold. No usa lo que pasó en los partidos.

    Una fila por mercado (por defecto, los validados para mostrarse) y edad: unidades, cambio absoluto medio y máximo
    de la probabilidad, y qué parte de las unidades se mueve más de 1 punto."""
    stats = tuple(stats or params.display)
    box = table.drop(columns=[c for c in SF.PBP_COUNTS if c in table.columns])
    first = games.groupby("day")["start_utc"].min()
    want = units[units["fold"].isin(FOLDS[fold]) & units["stat"].isin(stats) & units["hoy"].notna() & units["caja"].notna()]
    key, every, out = ["game_id", "player_id", "stat"], (0, *ages), []
    for day, block in ok_games[ok_games["game_id"].isin(want["game_id"])].groupby("day", sort=True):
        before = box[box["start_utc"] < first[day]]
        refs = {age: SE.league_reference(box, params, as_of=first[day] - pd.Timedelta(days=age)) for age in every}
        today = want[want["game_id"].isin(block["game_id"])]
        for game_id, rows in today.groupby("game_id", sort=True):
            ids = before.loc[before["team_id"].isin(rows["team_id"].unique()), "player_id"].unique()
            two = before[before["player_id"].isin(ids)]                   # todos los partidos de los jugadores de los dos equipos
            who = [int(x) for x in rows["player_id"].unique()]
            for age, ref in refs.items():
                f = SE.SkaterEngine(two, params, league=ref).frame(who, stats=stats)
                out.append(f[["player_id", "stat", "mean"]].assign(game_id=game_id, age_days=age))
    d = pd.concat(out, ignore_index=True).merge(want[key + ["m0", "mult", "alpha", "caja"]], on=key)
    table_rows = []
    for stat in stats:
        g = d[d["stat"] == stat]
        line, near = main_line(g["m0"], params.lines[stat])
        g, line = g[near], line[near]
        stale, fresh, alpha = (g["mean"] * g["mult"]).to_numpy(float), g["caja"].to_numpy(float), g["alpha"].to_numpy(float)
        gap = np.zeros(len(g))
        for value in np.unique(line):
            m = line == value
            gap[m] = np.abs(SE.prob_over(stale[m], value, alpha[m]) - SE.prob_over(fresh[m], value, alpha[m]))
        for age in every:
            x = gap[(g["age_days"] == age).to_numpy()]
            table_rows.append(dict(stat=stat, age_days=int(age), units=len(x), mean_abs=float(x.mean()), max_abs=float(x.max()),
                                   over_1_point=float((x > 0.01).mean())))
    return pd.DataFrame(table_rows)


def staleness_report(t: pd.DataFrame, fold: str = "prueba") -> str:
    out = [f"## Referencia de la liga guardada: cuánto cambia la probabilidad de la línea principal según sus días (tramo {fold})",
           "", "Motor con los partidos de los jugadores de los dos equipos más la referencia guardada, contra el motor con la",
           "liga entera. Solo con la caja de Gold. Edad 0 = referencia calculada ese mismo día (tiene que dar 0).", "",
           "| mercado | días de la referencia | unidades | cambio medio | cambio máximo | se mueven más de 1 punto |",
           "|---|---|---|---|---|---|"]
    for r in t.itertuples(index=False):
        out.append(f"| {LABELS[r.stat]} | {r.age_days} | {r.units} | {100 * r.mean_abs:.3f} puntos | {100 * r.max_abs:.2f} puntos | "
                   f"{100 * r.over_1_point:.1f} % |")
    return "\n".join(out)


# ----------------------------------------------------------------------------- informe

def _signed(x: float) -> str:
    return f"{x:+.4f}"


def report(u: pd.DataFrame, params, fold: str, stats: Sequence[str] = SE.STATS) -> str:
    """Tabla de antes y después de un tramo, en texto: por mercado, cada modelo contra el de hoy."""
    f = u[u["fold"].isin(FOLDS[fold])]
    out = [f"## Tramo: {fold} — {f['game_id'].nunique()} partidos, {f['player_id'].nunique()} jugadores, "
           f"del {f['start_utc'].min():%Y-%m-%d} al {f['start_utc'].max():%Y-%m-%d}" if len(f) else f"## Tramo: {fold} — sin partidos"]
    for stat in stats:
        g = f[(f["stat"] == stat) & f["hoy"].notna() & f[PROPOSED].notna()]
        if g.empty:
            continue
        rows = line_rows(g, params.lines[stat], MODELS)
        table = compare(rows, MODELS).merge(mean_errors(g, MODELS), on="model")
        out += ["", f"### {LABELS[stat]} — {len(g)} unidades, {rows['game_id'].nunique()} partidos, {len(rows)} filas (unidad, línea)", "",
                "| modelo | log loss | Brier | log loss contra hoy [90 %] | Brier contra hoy [90 %] | error medio | CRPS |",
                "|---|---|---|---|---|---|---|"]
        for r in table.itertuples(index=False):
            dl = "—" if r.model == "hoy" else f"{_signed(r.d_ll)} [{_signed(r.ll_lo)}; {_signed(r.ll_hi)}]"
            db = "—" if r.model == "hoy" else f"{_signed(r.d_br)} [{_signed(r.br_lo)}; {_signed(r.br_hi)}]"
            out.append(f"| {r.model} | {r.logloss:.4f} | {r.brier:.4f} | {dl} | {db} | {r.mae:.3f} | {r.crps:.4f} |")
        cuts = [("solo la línea principal", rows[rows["main"]])]
        published = g[g["prod_n"] >= params.min_games]
        if len(published):
            cuts.append(("solo lo que hoy se publicaría", line_rows(published, params.lines[stat], MODELS)))
        for name, r in cuts:
            c = compare(r, ("hoy", PROPOSED)).iloc[1]
            out.append(f"- {name}: {len(r)} filas, {PROPOSED} contra hoy {_signed(c.d_ll)} [{_signed(c.ll_lo)}; {_signed(c.ll_hi)}]")
        cal = calibration(rows, PROPOSED)
        out.append("- calibración de «completo» (dice → pasa, n): "
                   + "; ".join(f"{c.says:.2f} → {c.happens:.2f} ({c.n})" for c in cal.itertuples() if c.n >= 30))
        out.append(f"- el conteo real cae en el intervalo de conteos del 90 % en el {100 * interval_coverage(g):.1f} % de las unidades")
    return "\n".join(out)


# ----------------------------------------------------------------------------- corrida

def _signature(*parts) -> str:
    return hashlib.sha1(repr(parts).encode("utf-8")).hexdigest()[:12]


def _cached(path: Path, build):
    if path.exists():
        return pd.read_pickle(path)
    value = build()
    value.to_pickle(path)
    return value


def run(data_dir, jobs: int = 2, cache: Optional[Path] = None, params=None, log=print,
        world: Optional[dict] = None) -> Tuple[pd.DataFrame, object]:
    """Corre todo y devuelve (unidades en largo, parámetros). La parte lenta se guarda en `cache`. Si se pasa un
    diccionario en `world`, deja ahí la tabla de patinadores y los partidos (para `staleness`)."""
    params = params or SE.load_params()
    cache = Path(cache or Path(tempfile.gettempdir()) / "nhl_skater_check")
    cache.mkdir(parents=True, exist_ok=True)
    files = [Path(data_dir) / "nhl" / n for n in ("gold.db", "silver.db")]
    stamp = _signature([(f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in files if f.exists()])
    cfg, tg, pg, pbp, goals = read_data(data_dir)
    games, table, tg, pg = prepare(cfg, tg, pg, pbp, goals, params.min_games)
    ok_games = evaluable_games(table, games)
    log(f"{len(games)} partidos de la temporada, {len(ok_games)} evaluables; {len(table)} filas de patinadores; "
        f"jugada a jugada: {'sí' if pbp is not None else 'no'}; corte validación/prueba: {table.attrs['cut_day']}")
    log(f"modelo de hoy comprobado contra player_props en {verify_production(cfg, pg, tg, games, ok_games)} probabilidades")
    prod = _cached(cache / f"hoy_{stamp}.pkl", lambda: production_parallel(cfg, pg, tg, games, ok_games, jobs, cache))
    walk = _cached(cache / f"motor_{stamp}_{_signature(params)}.pkl", lambda: engine_walk(table, tg, games, ok_games, params))
    if world is not None:
        world.update(table=table, games=games, ok_games=ok_games)
    return assemble(table, prod, walk, params.min_games), params


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", default=os.environ.get("FOOTBALL_DATA_DIR", "data"), help="carpeta con nhl/gold.db y nhl/silver.db")
    ap.add_argument("--fold", nargs="+", default=["validacion"], choices=list(FOLDS))
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--cache", default=None, help="carpeta para guardar lo lento (por defecto, la temporal del sistema)")
    ap.add_argument("--out", default=None, help="archivo .csv o .pkl con las predicciones por unidad y línea")
    ap.add_argument("--dispersion", action="store_true", help="imprime el alfa por mercado y posición estimado en validación")
    ap.add_argument("--staleness", nargs="*", type=int, default=None, metavar="DÍAS",
                    help="cuánto cambia la probabilidad si la referencia de la liga guardada tiene esos días (sin número: 1 3 7); "
                         "en el tramo de prueba y sin mirar resultados")
    a = ap.parse_args(argv)
    world: dict = {}
    u, params = run(a.data, a.jobs, a.cache, world=world)
    for fold in a.fold:
        print("\n" + report(u, params, fold))
    if a.dispersion:
        val = u[(u["fold"] == "validacion") & u["hoy"].notna()]
        print("\n## Dispersión estimada en validación (alfa; 0 = Poisson)\n\n" + dispersion_table(val).round(5).to_string(index=False))
    if a.staleness is not None:
        ages = tuple(a.staleness) or (1, 3, 7)
        print("\n" + staleness_report(staleness(world["table"], world["games"], world["ok_games"], u, params, ages)))
    if a.out:
        pred = predictions(u, params)
        if a.out.endswith(".pkl"):
            pred.to_pickle(a.out)
        else:
            with open(a.out, "w", encoding="utf-8", newline="") as fh:
                pred.to_csv(fh, index=False)
        print(f"\npredicciones: {len(pred)} filas en {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
