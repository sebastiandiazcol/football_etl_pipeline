# tools/nba_team_check.py
"""Motor de equipos NBA (`sports/basketball/team_engine.py`) contra el modelo de hoy, en partidos ya descargados.

Uso:  python tools/nba_team_check.py [--data CARPETA] [--cut 2026-12-10] [--jobs 2] [--cache CARPETA | --no-cache]
                                      [--out tabla.csv] [--bwin bwin_history.db] [--typical] [--until DÍA]
                                      [--pace-level-days N]

Cada partido se predice solo con lo anterior al primer partido de su día: las medias del motor, la separación entre equipos
de la liga y la dispersión (lo que el propio motor falló en los partidos que ya había predicho). No llama a la API ni
escribe en las bases. Compara, en los mismos partidos y en las mismas líneas (medios puntos alrededor de lo que espera el
modelo de hoy):

  liga            promedio de la liga con ventaja de local
  hoy             el modelo de producción con su propio código (`sports.simple_model`); solo cubre el partido entero
  hoy repartido   las medias de hoy repartidas por cuartos con la misma distribución del motor
  motor           el motor de equipos

Imprime log loss (y Brier, CRPS y error absoluto) por familia de mercados con intervalo 90 % por remuestreo de partidos
enteros, el ganador, la calibración, la cobertura de los intervalos, el entorno para el motor de jugadores y la paliza.
`--cut` separa selección (antes) de prueba (desde ese día). `--bwin` añade la casa sin margen en sus propias líneas.
`--typical` imprime los valores típicos para `config/sports/nba_team.toml`. `--out` guarda la tabla de predicciones.
`--until` deja fuera los partidos desde ese día (para elegir sin mirar la prueba). Lo lento (las medias del motor y el
modelo de hoy) se guarda en `--cache`, por defecto en la carpeta temporal del sistema; con otros datos u otros parámetros
se calcula de nuevo. La primera vez tarda de uno a tres minutos con `--jobs 2`, según lo ocupado que esté el PC.
"""
from __future__ import annotations

import argparse
import dataclasses
import gzip
import hashlib
import json
import os
import pickle
import sqlite3
import sys
import tempfile
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Callable, Dict, Optional

import numpy as np
import pandas as pd
from scipy.stats import norm

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
warnings.filterwarnings("ignore")

from sports.basketball import team_engine as TE  # noqa: E402
from sports.basketball import team_typical as TT  # noqa: E402

SCOPES = ("game", "h1", "h2", "q1", "q2", "q3", "q4")
KIND = {"game": "game", "h1": "half", "h2": "half", "q1": "quarter", "q2": "quarter", "q3": "quarter", "q4": "quarter"}
OFFSETS = {("game", "total"): (-10, -5, 0, 5, 10), ("game", "margin"): (-6, -3, 0, 3, 6), ("game", "team"): (-6, -3, 0, 3, 6),
           ("half", "total"): (-6, -3, 0, 3, 6), ("half", "margin"): (-4, -2, 0, 2, 4), ("half", "team"): (-4, -2, 0, 2, 4),
           ("quarter", "total"): (-4, -2, 0, 2, 4), ("quarter", "margin"): (-3, -1.5, 0, 1.5, 3),
           ("quarter", "team"): (-3, -1.5, 0, 1.5, 3)}
GRID = np.arange(-60.0, 61.0)                  # CRPS: líneas de punto en punto alrededor del centro
MODELS = ("liga", "hoy", "hoy_repartido", "motor")
LABEL = {"liga": "liga", "hoy": "hoy", "hoy_repartido": "hoy repartido", "motor": "motor", "casa": "casa"}
HALVES, QUARTERS = ("h1", "h2"), ("q1", "q2", "q3", "q4")
TEAMS = ("home", "away")
FAMILIES = {                                   # familia -> (alcances, variables)
    "partido: total": (("game",), ("total",)), "partido: margen (hándicap)": (("game",), ("margin",)),
    "partido: total por equipo": (("game",), TEAMS), "partido (los tres)": (("game",), TE.VARIABLES),
    "mitades: total": (HALVES, ("total",)), "mitades: margen": (HALVES, ("margin",)), "mitades: total por equipo": (HALVES, TEAMS),
    "cuartos: total": (QUARTERS, ("total",)), "cuartos: margen": (QUARTERS, ("margin",)),
    "cuartos: total por equipo": (QUARTERS, TEAMS), "1.ª mitad (todo)": (("h1",), TE.VARIABLES),
    "1.er cuarto (todo)": (("q1",), TE.VARIABLES), "mitades y cuartos (todo)": (HALVES + QUARTERS, TE.VARIABLES)}
STRENGTH = ("pace_tau", "pace_phi", "eff_edge", "eff_tau_attack", "eff_tau_defence", "eff_phi")
NEUTRAL_OVERTIME = dict(ot_points=22.0, ot_points_sd=8.0, ot_margin_sd=6.0)   # mientras no haya 5 empates anteriores
UNIT_MIN_GAMES = 15                            # partido evaluable: los dos equipos con 15 partidos anteriores
RESAMPLES = 4000
HOUSE_FAMILIES = {"moneyline": "ganador", "spread": "hándicap", "total": "total"}


# ----------------------------------------------------------------------------- datos y predicción hacia adelante

def load_table(folder) -> pd.DataFrame:
    """`team_game` de Gold, abierto solo para leer."""
    conn = sqlite3.connect(f"file:{(Path(folder) / 'nba' / 'gold.db').as_posix()}?mode=ro", uri=True)
    try:
        return pd.read_sql("SELECT * FROM team_game", conn)
    finally:
        conn.close()


def game_list(table: pd.DataFrame, timezone: str) -> pd.DataFrame:
    """Un partido por fila (la del local) con lo que pasó, y el primer inicio de su día: lo anterior a esa hora es lo que
    se sabía, la misma regla que usa el modelo de hoy para medirse."""
    rows = TE.season_rows(table, pd.Timestamp.max)
    home = rows[rows["is_home"] == 1].rename(columns={"team_id": "home_id", "opp_id": "away_id"}).reset_index(drop=True)
    day = home["start_utc"].dt.tz_localize("UTC").dt.tz_convert(timezone).dt.tz_localize(None).dt.normalize()
    home["day_start"] = home.groupby(day)["start_utc"].transform("min")
    return home


def _each(function: Callable, work: list, jobs: int) -> list:
    """`function` sobre cada trabajo, en `jobs` procesos si son más de uno. El orden de los resultados no cambia."""
    if jobs <= 1:
        return [function(job) for job in work]
    with ProcessPoolExecutor(jobs) as pool:
        return list(pool.map(function, work))


def _day(job) -> list:
    """Los partidos de un día: separación entre equipos medida con lo anterior y la proyección de cada uno."""
    table, base, day_start, games, min_league_games, pool_min_games = job
    rows = TE.season_rows(table, day_start)
    if rows["game_id"].nunique() < min_league_games:
        return []
    strength = TT.measure_strength(rows)
    params, out = dataclasses.replace(base, **strength), []
    for game_id, home_id, away_id, start in games:
        p = TE.project(table, home_id, away_id, day_start, params, min_games=pool_min_games)
        if p.ok:
            out.append(dict(game_id=int(game_id), start_utc=start, day_start=day_start, home_id=int(home_id), away_id=int(away_id),
                            n_home=p.n_home, n_away=p.n_away, pace=p.pace, mu_home=p.mu_home, mu_away=p.mu_away, **strength))
    return out


def walk(table: pd.DataFrame, base: TE.TeamParams, jobs: int = 1, min_league_games: int = 60, pool_min_games: int = 8) -> pd.DataFrame:
    """Medias del motor para cada partido con `pool_min_games` anteriores por equipo, cada uno solo con lo anterior a su día."""
    games = game_list(table, base.timezone)
    work = [(table, base, day, list(block[["game_id", "home_id", "away_id", "start_utc"]].itertuples(index=False, name=None)),
             min_league_games, pool_min_games) for day, block in games.groupby("day_start")]
    found = [r for part in _each(_day, work, jobs) for r in part]
    if not found:
        return pd.DataFrame(columns=["game_id", "start_utc", "day_start", "home_id", "away_id", "n_home", "n_away", "pace",
                                     "mu_home", "mu_away", *STRENGTH])
    return pd.DataFrame(found).sort_values(["start_utc", "game_id"]).reset_index(drop=True)


def _today_day(job) -> dict:
    """El modelo de producción para los partidos de un día, llamado como lo llama el dossier (`sports/dossier.py`)."""
    from sports.compare import walk_simple
    from sports.config import load_sport
    from sports.simple_model import project

    table, day_start, games = job
    cfg = load_sport("nba")
    d = cfg.raw["dossier"]
    half_life, k, features = float(d["half_life_games"]), float(d["k"]), tuple(d.get("features", []))
    before = table[pd.to_datetime(table["start_utc"]) < day_start]
    simple_walk = walk_simple(cfg, before, half_life, k, features=features)
    return {int(game_id): project(cfg, before, int(home_id), int(away_id), start, half_life, k, walk=simple_walk,
                                  features=features, min_games=int(d["min_games_publish"]))
            for game_id, home_id, away_id, start in games}


def today(table: pd.DataFrame, means: pd.DataFrame, jobs: int = 1) -> Dict[int, object]:
    """Proyección del modelo de producción para cada partido de `means`: su código, con lo que se sabía ese día."""
    work = [(table, day, list(block[["game_id", "home_id", "away_id", "start_utc"]].itertuples(index=False, name=None)))
            for day, block in means.groupby("day_start")]
    return {game_id: p for part in _each(_today_day, work, jobs) for game_id, p in part.items()}


# ----------------------------------------------------------------------------- líneas y pérdidas

def ladder(centre: float, scope: str, variable: str) -> np.ndarray:
    """Cinco líneas de medio punto alrededor de `centre`, las mismas para todos los modelos."""
    offsets = OFFSETS[(KIND[scope], "team" if variable in TEAMS else variable)]
    return np.floor(centre + np.asarray(offsets, float)) + 0.5


def _prob(model, scope: str, variable: str, lines: np.ndarray) -> Optional[np.ndarray]:
    """P(variable > línea) de un modelo: el motor (o lo que use su distribución) o el modelo de hoy con su código."""
    if isinstance(model, TE.TeamProjection):
        return model.prob_over(scope, variable, lines)
    if scope != "game":
        return None                                     # hoy no hay modelo de mitades ni cuartos
    from sports.simple_model import market_prob

    family, side, sign = {"total": ("total", "over", 1.0), "margin": ("spread", "home", -1.0),
                          "home": ("team_total_home", "over", 1.0), "away": ("team_total_away", "over", 1.0)}[variable]
    return np.array([market_prob(model, family, "game", side, sign * float(x)) for x in lines])


def _mean(model, scope: str, variable: str) -> float:
    if isinstance(model, TE.TeamProjection):
        return model.moments(scope, variable)[0]
    if scope != "game":
        return float("nan")
    d = model.mu_h - model.mu_a
    extra = float(norm.cdf((0.5 - d) / model.sd_margin) - norm.cdf((-0.5 - d) / model.sd_margin)) * model.ot_pts
    return {"total": model.mu_h + model.mu_a + extra, "margin": d, "home": model.mu_h + extra / 2, "away": model.mu_a + extra / 2}[variable]


def _home_win(model) -> float:
    if isinstance(model, TE.TeamProjection):
        return model.market_prob("moneyline", "game", "home", None)
    from sports.simple_model import market_prob

    return market_prob(model, "moneyline", "game", "home", None)


def _actual(game, scope: str, variable: str) -> float:
    """Lo que pasó: el partido entero con prórroga (así lo vende la casa); mitades y cuartos, sin ella."""
    if scope == "game":
        home, away = game.pts, game.opp_pts
    else:
        home = sum(getattr(game, TE.QUARTERS[i]) for i in TE.SCOPES[scope])
        away = sum(getattr(game, f"opp_{TE.QUARTERS[i]}") for i in TE.SCOPES[scope])
    return float({"total": home + away, "margin": home - away, "home": home, "away": away}[variable])


def _score(game, models: dict) -> tuple:
    """Filas de un partido: una por línea (probabilidad de cada modelo y si pasó) y una por mercado (sus pérdidas)."""
    lines, markets = [], []
    for scope in SCOPES:
        for variable in TE.VARIABLES:
            y = _actual(game, scope, variable)
            centre = _mean(models["hoy"] if scope == "game" else models["hoy_repartido"], scope, variable)
            steps, grid = ladder(centre, scope, variable), np.floor(centre) + 0.5 + GRID
            hit = (y > steps).astype(float)
            team = game.home_id if variable == "home" else game.away_id if variable == "away" else np.nan
            market = dict(game_id=game.game_id, start_utc=game.start_utc, scope=scope, variable=variable, y=y)
            per_line = [dict(game_id=game.game_id, start_utc=game.start_utc, home_id=game.home_id, away_id=game.away_id, team_id=team,
                             scope=scope, variable=variable, line=float(x), y=y, hit=bool(h)) for x, h in zip(steps, hit)]
            for name, model in models.items():
                p, mean = _prob(model, scope, variable, np.r_[steps, grid]), _mean(model, scope, variable)
                if p is None:
                    p = np.full(len(steps) + len(grid), np.nan)
                on_steps, safe = p[:len(steps)], np.clip(p[:len(steps)], 1e-6, 1 - 1e-6)
                market[f"logloss_{name}"] = float(-(hit * np.log(safe) + (1 - hit) * np.log(1 - safe)).mean())
                market[f"brier_{name}"] = float(((on_steps - hit) ** 2).mean())
                market[f"crps_{name}"] = float(((p[len(steps):] - (y > grid)) ** 2).sum())
                market[f"mean_{name}"], market[f"abs_{name}"] = mean, abs(mean - y)
                for row, value in zip(per_line, on_steps):
                    row[f"p_{name}"], row[f"mean_{name}"] = float(value), mean
            lines += per_line
            markets.append(market)
    return lines, markets


def compare(rows: pd.DataFrame, a: str, b: str, metric: str, seed: int = 7) -> dict:
    """Media de `metric` de los modelos `a` y `b` en las mismas filas y diferencia b − a (negativo: mejor b), con intervalo
    90 % por remuestreo de partidos enteros."""
    d = rows[["game_id", f"{metric}_{a}", f"{metric}_{b}"]].dropna()
    if d.empty:
        return dict(games=0, a=np.nan, b=np.nan, diff=np.nan, low=np.nan, high=np.nan)
    _, game = np.unique(d["game_id"].to_numpy(), return_inverse=True)
    sum_a, sum_b = np.bincount(game, d[f"{metric}_{a}"].to_numpy(float)), np.bincount(game, d[f"{metric}_{b}"].to_numpy(float))
    n, diff = np.bincount(game).astype(float), sum_b - sum_a
    pick = np.random.default_rng(seed).integers(0, len(n), (RESAMPLES, len(n)))
    draws = diff[pick].sum(axis=1) / n[pick].sum(axis=1)
    return dict(games=len(n), a=float(sum_a.sum() / n.sum()), b=float(sum_b.sum() / n.sum()), diff=float(diff.sum() / n.sum()),
                low=float(np.quantile(draws, 0.05)), high=float(np.quantile(draws, 0.95)))


# ----------------------------------------------------------------------------- la medición completa

def _cached(folder, name: str, build: Callable):
    if folder is None:
        return build()
    path = Path(folder) / name
    if path.exists():
        with open(path, "rb") as fh:
            return pickle.load(fh)
    value = build()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as fh:
        pickle.dump(value, fh)
    return value


def _key(table: pd.DataFrame, base: TE.TeamParams, *sizes) -> str:
    """Huella de los datos y de los parámetros: si cambia algo, lo guardado no vale."""
    params = json.dumps({k: np.asarray(v).tolist() for k, v in dataclasses.asdict(base).items()}, sort_keys=True)
    return hashlib.sha1((table.to_csv(index=False) + params + repr(sizes)).encode()).hexdigest()[:16]


def _as_projection(mu_home: float, mu_away: float, pace: float, params: TE.TeamParams, why: str, r) -> TE.TeamProjection:
    return TE.TeamProjection("ok", why, home_id=int(r.home_id), away_id=int(r.away_id), n_home=int(r.n_home), n_away=int(r.n_away),
                             pace=float(pace), ppp_home=mu_home / pace, ppp_away=mu_away / pace, mu_home=float(mu_home),
                             mu_away=float(mu_away), params=params)


def run(table: pd.DataFrame, base: TE.TeamParams, jobs: int = 1, cache=None, min_league_games: int = 60, pool_min_games: int = 8,
        min_pool: int = 60, unit_min_games: int = UNIT_MIN_GAMES) -> dict:
    """Predice hacia adelante y devuelve las tablas de la comparación (`lines`, `markets`, `winner`, `environment`), los
    partidos evaluados (`games`), las medias del motor (`means`) y la proyección de cada modelo (`projections`)."""
    key = _key(table, base, min_league_games, pool_min_games)
    means = _cached(cache, f"means_{key}.pkl", lambda: walk(table, base, jobs, min_league_games, pool_min_games))
    simple = _cached(cache, f"today_{key}.pkl", lambda: today(table, means, jobs))
    rows, games = TE.season_rows(table, pd.Timestamp.max), game_list(table, base.timezone).set_index("game_id")
    neutral = dataclasses.replace(base, **NEUTRAL_OVERTIME)
    mine = means.assign(hoy_home=[simple[g].mu_h for g in means["game_id"]], hoy_away=[simple[g].mu_a for g in means["game_id"]])
    projections = {name: {} for name in MODELS}
    for day_start, block in mine.groupby("day_start"):
        pool = mine[mine["start_utc"] < day_start]
        if len(pool) < min_pool:
            continue
        before = rows[rows["start_utc"] < day_start]
        home = before[before["is_home"] == 1]
        league = (float(home["pts_reg"].mean()), float(home["opp_pts_reg"].mean()), float(home["pace48"].mean()))
        spread = lambda p: TT.measure_distribution(p, before, neutral)  # noqa: E731
        motor = dataclasses.replace(base, **{k: float(block[k].iloc[0]) for k in STRENGTH},
                                    **spread(pool[["game_id", "mu_home", "mu_away", "pace"]]))
        liga = dataclasses.replace(base, **spread(pd.DataFrame({"game_id": home["game_id"].to_numpy(), "mu_home": league[0],
                                                                "mu_away": league[1], "pace": league[2]})))
        split = dataclasses.replace(base, **spread(pd.DataFrame({
            "game_id": pool["game_id"].to_numpy(), "mu_home": pool["hoy_home"].to_numpy(), "mu_away": pool["hoy_away"].to_numpy(),
            "pace": league[2]})))
        for r in block.itertuples(index=False):
            p = simple[r.game_id]
            if min(r.n_home, r.n_away) < unit_min_games or p.status != "ok":
                continue
            projections["motor"][r.game_id] = _as_projection(r.mu_home, r.mu_away, r.pace, motor, "motor de equipos", r)
            projections["liga"][r.game_id] = _as_projection(league[0], league[1], league[2], liga, "promedio de la liga", r)
            projections["hoy_repartido"][r.game_id] = _as_projection(p.mu_h, p.mu_a, league[2], split, "medias de hoy repartidas", r)
            projections["hoy"][r.game_id] = p
    kept = games.loc[list(projections["motor"])].reset_index()
    lines, markets, winner, environment = [], [], [], []
    for g in kept.itertuples(index=False):
        models = {name: projections[name][g.game_id] for name in MODELS}
        a, b = _score(g, models)
        lines, markets = lines + a, markets + b
        won = float(g.pts > g.opp_pts)
        winner.append(dict(game_id=g.game_id, start_utc=g.start_utc, y=won, **{f"p_{n}": _home_win(m) for n, m in models.items()}))
        after_three = sum(getattr(g, q) - getattr(g, f"opp_{q}") for q in TE.QUARTERS[:3])
        motor, liga = models["motor"], models["liga"]
        environment.append(dict(
            game_id=g.game_id, start_utc=g.start_utc, pace=g.pace48, pace_motor=motor.pace, pace_liga=liga.pace, home=g.pts_reg,
            away=g.opp_pts_reg, **{f"home_{n}": m.mu_h if n == "hoy" else m.mu_home for n, m in models.items()},
            **{f"away_{n}": m.mu_a if n == "hoy" else m.mu_away for n, m in models.items()}, margin_after_three=after_three,
            blowout=float(abs(after_three) >= base.blowout_threshold), blowout_motor=motor.blowout()["any"],
            blowout_liga=liga.blowout()["any"]))
    return dict(games=kept, means=means, lines=pd.DataFrame(lines), markets=pd.DataFrame(markets), winner=pd.DataFrame(winner),
                environment=pd.DataFrame(environment), projections=projections, threshold=base.blowout_threshold)


def typical_values(table: pd.DataFrame, means: pd.DataFrame, base: TE.TeamParams) -> TE.TeamParams:
    """Los valores típicos con todos los partidos de la tabla: lo que usará el motor a partir de hoy."""
    return TT.typical(dataclasses.replace(base, **NEUTRAL_OVERTIME), TE.season_rows(table, pd.Timestamp.max),
                      means[["game_id", "mu_home", "mu_away", "pace"]])


# ----------------------------------------------------------------------------- la casa en sus propias líneas

def load_house(path) -> pd.DataFrame:
    """Cuotas de bwin guardadas por `tools/bwin_history.py` (última cuota), leídas con el parser de la app."""
    from sports.config import load_sport
    from sports.reference_odds import parse_lines

    cfg, parts = load_sport("nba"), []
    conn = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    try:
        stored = conn.execute("SELECT game_id, payload FROM bwin_lines WHERE sport = 'nba' AND n_lines > 0").fetchall()
    finally:
        conn.close()
    for game_id, payload in stored:
        found = parse_lines(cfg, json.loads(gzip.decompress(payload)))
        if len(found):
            parts.append(found.assign(game_id=int(game_id)))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["game_id", "family", "side", "line", "fair"])


def house_rows(result: dict, house: pd.DataFrame) -> pd.DataFrame:
    """Una fila por mercado de la casa (ganador, cada hándicap y cada total del partido) en los partidos evaluados: lo que
    pasó y la probabilidad de la casa sin margen y de cada modelo en ESA línea. Si el resultado cae en la línea, fuera."""
    from sports.simple_model import market_prob

    games, out = result["games"].set_index("game_id"), []
    first_side = house[house["side"].isin(["home", "over"]) & house["family"].isin(list(HOUSE_FAMILIES))]
    for r in first_side[first_side["game_id"].isin(games.index)].itertuples(index=False):
        g = games.loc[r.game_id]
        margin, total = g["pts"] - g["opp_pts"], g["pts"] + g["opp_pts"]
        line = None if r.family == "moneyline" else float(r.line)
        value = margin if r.family == "moneyline" else margin + line if r.family == "spread" else total - line
        if value == 0 or pd.isna(r.fair):
            continue
        row = dict(game_id=int(r.game_id), start_utc=g["start_utc"], family=r.family, line=line, y=float(value > 0), p_casa=float(r.fair))
        for name in MODELS:
            model = result["projections"][name][r.game_id]
            row[f"p_{name}"] = (model.market_prob(r.family, "game", r.side, line) if isinstance(model, TE.TeamProjection)
                                else market_prob(model, r.family, "game", r.side, line))
        out.append(row)
    d = pd.DataFrame(out)
    for name in ("casa",) + MODELS:
        p = d[f"p_{name}"].clip(1e-6, 1 - 1e-6)
        d[f"logloss_{name}"], d[f"brier_{name}"] = -(d["y"] * np.log(p) + (1 - d["y"]) * np.log(1 - p)), (d[f"p_{name}"] - d["y"]) ** 2
    return d


def house_environment(result: dict, house: pd.DataFrame) -> pd.DataFrame:
    """Lo que da a entender la casa con su línea principal (la que deja los dos lados más parejos): total del partido,
    margen y, donde hay las dos, puntos de cada equipo = (total ± margen) / 2. Al lado, lo que esperan hoy y el motor
    (con prórroga, como la línea) y lo que pasó. Una fila por partido y dato."""
    games, out = result["games"].set_index("game_id"), []
    main = (house[house["side"].isin(["home", "over"]) & house["family"].isin(["spread", "total"]) & house["fair"].notna()]
            .assign(off=lambda d: (d["fair"] - 0.5).abs()).sort_values("off").drop_duplicates(["game_id", "family"]))
    lines = main.pivot(index="game_id", columns="family", values="line").reindex(columns=["spread", "total"])
    for game_id, r in lines[lines.index.isin(games.index)].iterrows():
        g, motor, hoy = games.loc[game_id], result["projections"]["motor"][game_id], result["projections"]["hoy"][game_id]
        total, margin = r["total"], -r["spread"]
        both = {"total": total, "margen": margin, "puntos del local": (total + margin) / 2, "puntos del visitante": (total - margin) / 2}
        real = {"total": g["pts"] + g["opp_pts"], "margen": g["pts"] - g["opp_pts"], "puntos del local": g["pts"],
                "puntos del visitante": g["opp_pts"]}
        for (target, casa), variable in zip(both.items(), TE.VARIABLES):
            if pd.isna(casa):
                continue
            out.append(dict(game_id=int(game_id), start_utc=g["start_utc"], target=target, real=float(real[target]), casa=float(casa),
                            motor=motor.moments("game", variable)[0], hoy=_mean(hoy, "game", variable)))
    d = pd.DataFrame(out, columns=["game_id", "start_utc", "target", "real", "casa", "motor", "hoy"])
    for name in ("casa", "motor", "hoy"):
        d[f"abs_{name}"] = (d[name] - d["real"]).abs()
    return d


def house_environment_report(rows: pd.DataFrame) -> str:
    out = ["  error absoluto medio   partidos   casa     hoy      motor  |  motor − casa [90 %]         hoy − casa [90 %]"
           "           motor frente a casa: diferencia media y correlación"]
    for target in ("total", "margen", "puntos del local", "puntos del visitante"):
        d = rows[rows["target"] == target]
        if d.empty:
            continue
        gap = lambda a, b: "{diff:+.3f} [{low:+.3f}, {high:+.3f}]".format(**compare(d, a, b, "abs"))  # noqa: E731
        together = f"{np.corrcoef(d['motor'], d['casa'])[0, 1]:.2f}" if len(d) > 2 else "—"
        out.append(f"  {target:21s}  {len(d):7d}   " + "  ".join(f"{d[f'abs_{m}'].mean():7.3f}" for m in ("casa", "hoy", "motor")) +
                   f" |  {gap('casa', 'motor')}   {gap('casa', 'hoy')}   {(d['motor'] - d['casa']).mean():+.2f}, {together}")
    return "\n".join(out)


def house_report(rows: pd.DataFrame) -> str:
    out = ["  familia     partidos  mercados   casa     hoy      motor    liga   |  motor − casa [90 %]         hoy − casa [90 %]"
           "           motor − hoy [90 %]"]
    for family, label in HOUSE_FAMILIES.items():
        d = rows[rows["family"] == family]
        if d.empty:
            continue
        gap = lambda a, b: "{diff:+.4f} [{low:+.4f}, {high:+.4f}]".format(**compare(d, a, b, "logloss"))  # noqa: E731
        out.append(f"  {label:10s}  {d['game_id'].nunique():7d}  {len(d):8d}   " + "   ".join(
            f"{d[f'logloss_{m}'].mean():.4f}" for m in ("casa", "hoy", "motor", "liga")) +
            f" |  {gap('casa', 'motor')}   {gap('casa', 'hoy')}   {gap('hoy', 'motor')}")
    return "\n".join(out)


# ----------------------------------------------------------------------------- informe

def _gap(rows: pd.DataFrame, a: str, b: str, metric: str) -> str:
    r = compare(rows, a, b, metric)
    return "—".center(27) if not r["games"] else f"{r['diff']:+.4f} [{r['low']:+.4f}, {r['high']:+.4f}]"


def _family_table(markets: pd.DataFrame, metric: str) -> list:
    out = [f"  {metric:44s}liga     hoy      hoy rep. motor  |  motor − hoy [90 %]          motor − liga [90 %]"
           "         motor − hoy repartido [90 %]"]
    for family, (scopes, variables) in FAMILIES.items():
        d = markets[markets["scope"].isin(scopes) & markets["variable"].isin(variables)]
        cells = "  ".join("   —   " if d[f"{metric}_{m}"].isna().all() else f"{d[f'{metric}_{m}'].mean():7.4f}" for m in MODELS)
        out.append(f"  {family:38s}{cells} |  {_gap(d, 'hoy', 'motor', metric)}   {_gap(d, 'liga', 'motor', metric)}   "
                   f"{_gap(d, 'hoy_repartido', 'motor', metric)}")
    return out


def _calibration(lines: pd.DataFrame, model: str, scopes) -> list:
    """Lo que dice el modelo contra lo que pasa, juntando «más de» y «menos de» de cada línea."""
    d = lines[lines["scope"].isin(scopes)].dropna(subset=[f"p_{model}"])
    p, hit = np.r_[d[f"p_{model}"], 1 - d[f"p_{model}"]], np.r_[d["hit"], ~d["hit"].astype(bool)].astype(float)
    bins = pd.cut(p, [0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0001], right=False)
    t = pd.DataFrame({"tramo": bins, "p": p, "hit": hit}).groupby("tramo", observed=True).agg(
        n=("p", "size"), dice=("p", "mean"), pasa=("hit", "mean"))
    return [f"    {str(k):12s} n {int(v.n):6d}   dice {v.dice:.3f}   pasa {v.pasa:.3f}" for k, v in t.iterrows()]


def _coverage(result: dict, ids) -> list:
    """Errores del motor en unidades de su propia desviación (48 minutos, mitades y cuartos): cuántos caen en su 50 % y 80 %."""
    games, z = result["games"].set_index("game_id"), {}
    for game_id in ids:
        g, p = games.loc[game_id], result["projections"]["motor"][game_id]
        for scope in ("regulation",) + HALVES + QUARTERS:
            for variable in TE.VARIABLES:
                home = sum(g[TE.QUARTERS[i]] for i in TE.SCOPES[scope])
                away = sum(g[f"opp_{TE.QUARTERS[i]}"] for i in TE.SCOPES[scope])
                y = {"total": home + away, "margin": home - away, "home": home, "away": away}[variable]
                mean, sd = p.moments(scope, variable)
                kind = "48 minutos" if scope == "regulation" else "mitades" if scope in HALVES else "cuartos"
                what = "equipo" if variable in TEAMS else {"total": "total", "margin": "margen"}[variable]
                z.setdefault((kind, what), []).append((y - mean) / sd)
    out = []
    for (kind, variable), values in z.items():
        v = np.array(values)
        out.append(f"    {kind:11s}{variable:7s} n {len(v):5d}   sesgo {v.mean():+.2f}   desviación {v.std():.2f} (ideal 1)   "
                   f"en el 50 %: {(np.abs(v) < 0.6745).mean():.1%}   en el 80 %: {(np.abs(v) < 1.2816).mean():.1%}")
    return out


def _environment(env: pd.DataFrame) -> list:
    long = []
    for target, real, models in (("posesiones", env["pace"], {"liga": env["pace_liga"], "motor": env["pace_motor"]}),
                                 ("puntos del local", env["home"], {m: env[f"home_{m}"] for m in MODELS}),
                                 ("puntos del visitante", env["away"], {m: env[f"away_{m}"] for m in MODELS}),
                                 ("total", env["home"] + env["away"], {m: env[f"home_{m}"] + env[f"away_{m}"] for m in MODELS}),
                                 ("margen", env["home"] - env["away"], {m: env[f"home_{m}"] - env[f"away_{m}"] for m in MODELS})):
        d = pd.DataFrame({"game_id": env["game_id"], "target": target, **{f"abs_{m}": (v - real).abs() for m, v in models.items()},
                          **{f"bias_{m}": v - real for m, v in models.items()}})
        long.append(d)
    long = pd.concat(long, ignore_index=True)
    out = ["  error absoluto medio (48 minutos)   liga     hoy      motor  |  motor − hoy [90 %]          motor − liga [90 %]"
           "         sesgo del motor"]
    for target, d in [(t, long[long["target"] == t]) for t in long["target"].unique()] + [
            ("puntos por equipo", long[long["target"].isin(["puntos del local", "puntos del visitante"])])]:
        cells = "  ".join("   —   " if d[f"abs_{m}"].isna().all() else f"{d[f'abs_{m}'].mean():7.3f}" for m in ("liga", "hoy", "motor"))
        hoy = "—".center(27) if d["abs_hoy"].isna().all() else _gap(d, "hoy", "motor", "abs")
        out.append(f"  {target:34s}{cells} |  {hoy}   {_gap(d, 'liga', 'motor', 'abs')}   {d['bias_motor'].mean():+.2f}")
    return out


def _winner(w: pd.DataFrame) -> list:
    d = w.copy()
    for m in MODELS:
        p = d[f"p_{m}"].clip(1e-6, 1 - 1e-6)
        d[f"logloss_{m}"], d[f"brier_{m}"] = -(d["y"] * np.log(p) + (1 - d["y"]) * np.log(1 - p)), (d[f"p_{m}"] - d["y"]) ** 2
    out = ["  ganador (con prórroga)   log loss   Brier    acierto |  contra hoy, log loss [90 %]"]
    for m in MODELS:
        gap = "" if m == "hoy" else _gap(d, "hoy", m, "logloss")
        out.append(f"    {LABEL[m]:22s} {d[f'logloss_{m}'].mean():.4f}     {d[f'brier_{m}'].mean():.4f}   "
                   f"{((d[f'p_{m}'] > 0.5) == (d['y'] > 0.5)).mean():.1%}  |  {gap}")
    return out


def _blowout(env: pd.DataFrame, threshold: float) -> list:
    d = env.assign(brier_motor=(env["blowout_motor"] - env["blowout"]) ** 2, brier_liga=(env["blowout_liga"] - env["blowout"]) ** 2)
    out = [f"  paliza (ventaja de {threshold:.0f} o más tras tres cuartos): pasó en {d['blowout'].mean():.1%}; el motor decía "
           f"{d['blowout_motor'].mean():.1%} y la liga {d['blowout_liga'].mean():.1%}. Brier motor {d['brier_motor'].mean():.4f}, "
           f"liga {d['brier_liga'].mean():.4f}, motor − liga {_gap(d, 'liga', 'motor', 'brier')}"]
    thirds = pd.qcut(d["blowout_motor"], 3, duplicates="drop")
    by_third = d.groupby(thirds, observed=True).agg(n=("blowout", "size"), dice=("blowout_motor", "mean"), pasa=("blowout", "mean"))
    for k, v in by_third.iterrows():
        out.append(f"    el motor decía {v.dice:.1%} (n {int(v.n)}): pasó {v.pasa:.1%}")
    return out


def report(result: dict, cut: Optional[pd.Timestamp] = None) -> str:
    """El informe de texto: una sección por tramo (selección, prueba y todo si hay fecha de corte)."""
    games = result["games"]
    parts = [("todo", games["start_utc"] > pd.Timestamp.min)]
    if cut is not None:
        parts = [("selección", games["start_utc"] < cut), ("prueba", games["start_utc"] >= cut)] + parts
    out = [f"Partidos predichos por el motor: {len(result['means'])}; evaluables (los dos equipos con {UNIT_MIN_GAMES} anteriores): "
           f"{len(games)}"]
    for name, mask in parts:
        ids = set(games.loc[mask, "game_id"])
        if not ids:
            continue
        pick = lambda d: d[d["game_id"].isin(ids)]  # noqa: E731
        when = games.loc[mask, "start_utc"]
        out += ["", f"=== {name}: {len(ids)} partidos, del {when.min():%Y-%m-%d} al {when.max():%Y-%m-%d} ===", ""]
        out += _environment(pick(result["environment"])) + [""]
        for metric in ("logloss", "brier", "crps", "abs"):
            out += _family_table(pick(result["markets"]), metric) + [""]
        out += _winner(pick(result["winner"])) + [""]
        for label, scopes in (("mitades y cuartos", HALVES + QUARTERS), ("partido", ("game",))):
            for model in ("motor",) + (("hoy",) if label == "partido" else ("liga",)):
                out += [f"  calibración, {label}: {LABEL[model]}"] + _calibration(pick(result["lines"]), model, scopes)
        out += ["", "  cobertura de los intervalos del motor"] + _coverage(result, ids) + [""]
        out += _blowout(pick(result["environment"]), result["threshold"])
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=os.environ.get("FOOTBALL_DATA_DIR") or str(Path(__file__).resolve().parents[1] / "data"),
                    help="carpeta de datos (la que contiene nba/gold.db)")
    ap.add_argument("--cut", default="2026-12-10", help="primer día de la prueba (UTC); vacío: sin tramos")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--cache", default=str(Path(tempfile.gettempdir()) / "nba_team_check"))
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--out", help="archivo CSV para la tabla de predicciones (una fila por partido, mercado y línea)")
    ap.add_argument("--bwin", help="bwin_history.db; sin él se busca en la carpeta de datos")
    ap.add_argument("--typical", action="store_true", help="imprime los valores típicos para config/sports/nba_team.toml")
    ap.add_argument("--until", help="usa solo los partidos anteriores a este día (para elegir sin mirar la prueba)")
    ap.add_argument("--pace-level-days", type=float, help="otra vida media para el nivel de ritmo de la liga (0: el mismo "
                    "toda la temporada); por defecto, la del archivo de parámetros")
    a = ap.parse_args()
    table, base = load_table(a.data), TE.load_params()
    if a.until:
        table = table[pd.to_datetime(table["start_utc"]) < pd.Timestamp(a.until)].reset_index(drop=True)
    if a.pace_level_days is not None:
        base = dataclasses.replace(base, pace_level_half_life_days=a.pace_level_days)
    cut = pd.Timestamp(a.cut) if a.cut and not a.until else None
    result = run(table, base, jobs=a.jobs, cache=None if a.no_cache else a.cache)
    print(report(result, cut))
    bwin = Path(a.bwin) if a.bwin else Path(a.data) / "bwin_history.db"
    if bwin.exists():
        house = load_house(bwin)
        rows, env = house_rows(result, house), house_environment(result, house)
        parts = lambda d: ([("selección", d[d["start_utc"] < cut]), ("prueba", d[d["start_utc"] >= cut])]  # noqa: E731
                           if cut is not None else []) + [("todo", d)]
        print("\n=== la casa (bwin, última cuota sin margen) en sus propias líneas; log loss ===")
        for name, part in parts(rows):
            print(f"\n{name}\n{house_report(part)}")
        print("\n=== la línea principal de la casa como entorno del partido (total, margen y puntos por equipo, con prórroga) ===")
        for name, part in parts(env):
            print(f"\n{name}\n{house_environment_report(part)}")
    if a.out:
        result["lines"].to_csv(a.out, index=False, lineterminator="\n")
        print(f"\nTabla de predicciones: {a.out} ({len(result['lines'])} filas)")
    if a.typical:
        print("\n# valores típicos con todos los partidos de la tabla\n" + TT.to_toml(typical_values(table, result["means"], base)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
