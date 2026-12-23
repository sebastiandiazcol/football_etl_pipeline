# tools/nba_team_check.py
"""Motor de equipos NBA y paso 1 (`sports/basketball/team_engine.py`, `team_markets.py`) contra el modelo de hoy, en
partidos ya descargados.

Uso:  python tools/nba_team_check.py [--data CARPETA] [--cut 2026-12-10] [--seen-until 2026-12-22] [--jobs 2]
                                      [--cache CARPETA | --no-cache] [--out tabla.csv] [--bwin bwin_history.db]
                                      [--typical] [--until DÍA] [--pace-level-days N] [--resamples 20000]

Cada partido se predice solo con lo anterior al primer partido de su día: las medias, la separación entre equipos de la
liga y la dispersión (lo que cada modelo falló en los partidos que ya había predicho). No llama a la API ni escribe en
las bases. Compara, en los mismos partidos y en las mismas líneas:

  liga     promedio de la liga con ventaja de local
  hoy      el modelo de producción con su propio código (`sports.simple_model`). Solo cubre el partido entero; en mitades
           y cuartos la referencia son sus medias y sus desviaciones cortadas a partes iguales (un cuarto = la cuarta
           parte), que es lo que darían sus números sin la distribución del motor
  paso 1   las dos medias de hoy con la distribución del motor medida alrededor de ellas (`team_markets.around`): mitades,
           cuartos y total de cada equipo. Su total, su hándicap y su ganador del partido son los de hoy
  motor    el motor de equipos con sus propias medias

Las líneas no salen de ningún modelo que se compara. Dos escaleras, siempre las dos:
  centrada en la liga   medios puntos alrededor de lo que espera el promedio de la liga ese día
  cuantiles             medios puntos en los cuantiles 30, 40, 50, 60 y 70 % de lo que pasó en los partidos anteriores
«Donde apuesta el usuario» usa los cuantiles 20 a 80 % y se queda con lo que un modelo da con 70 % o más.

Imprime log loss (y Brier, CRPS y error absoluto) por familia de mercados con intervalo 90 % por remuestreo de partidos
enteros (20 000 remuestreos). Detrás de cada intervalo: «fuera de 0» si lo excluye por más de 3 errores de Monte Carlo;
«al filo ±error» si algún extremo queda a menos de 3 errores de 0 (con otra semilla podría caer al otro lado: no se
concluye nada); nada si contiene el 0. También el ganador, el ganador de cada parte con empate y «empate no apuesta», la
calibración, la cobertura de los intervalos, el entorno para el motor de jugadores y la paliza.

`--cut` separa selección (antes) de prueba (desde ese día); `--seen-until`, lo ya mirado de lo jugado después (lo único
que vale como veredicto nuevo). `--bwin` añade la casa sin margen en sus propias líneas. `--typical` imprime los valores
típicos para `config/sports/nba_team.toml` (los del motor y el bloque del paso 1). `--out` guarda la tabla de
predicciones. `--until` deja fuera los partidos desde ese día (para elegir sin mirar la prueba). Lo lento (las medias
del motor y el modelo de hoy) se guarda en `--cache`, por defecto en la carpeta temporal del sistema; con otros datos u
otros parámetros se calcula de nuevo. La primera vez tarda unos minutos con `--jobs 2`, según lo ocupado que esté el PC.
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
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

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
GRID = np.arange(-60.0, 61.0)                  # CRPS: líneas de punto en punto alrededor de lo que espera la liga
LADDERS = ("liga", "cuantiles")                # escaleras con las que se puntúa; ninguna sale de un modelo que se compara
LADDER_TEXT = {"liga": "escalera centrada en la liga", "cuantiles": "escalera de cuantiles de los partidos anteriores"}
QUANTILES = (0.3, 0.4, 0.5, 0.6, 0.7)
BETS, BET_QUANTILES, BET_FROM = "apuestas", (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8), 0.70      # donde apuesta el usuario
MODELS = ("liga", "hoy", "paso1", "motor")
LABEL = {"liga": "liga", "hoy": "hoy", "paso1": "paso 1", "motor": "motor", "casa": "casa"}
METRICS = {"logloss": "log loss", "brier": "Brier", "crps": "CRPS (no depende de las líneas)",
           "abs": "error absoluto de la media (no depende de las líneas)"}
GAPS = (("liga", "paso1"), ("hoy", "paso1"), ("motor", "paso1"), ("hoy", "motor"), ("liga", "motor"), ("liga", "hoy"))
HALVES, QUARTERS = ("h1", "h2"), ("q1", "q2", "q3", "q4")
PERIODS = HALVES + QUARTERS
TEAMS = ("home", "away")
FAMILIES = {                                   # familia -> (alcances, variables)
    "partido: total": (("game",), ("total",)), "partido: margen (hándicap)": (("game",), ("margin",)),
    "partido: total por equipo": (("game",), TEAMS),
    "mitades: total": (HALVES, ("total",)), "mitades: margen": (HALVES, ("margin",)), "mitades: total por equipo": (HALVES, TEAMS),
    "cuartos: total": (QUARTERS, ("total",)), "cuartos: margen": (QUARTERS, ("margin",)),
    "cuartos: total por equipo": (QUARTERS, TEAMS),
    "1.ª mitad: total": (("h1",), ("total",)), "1.ª mitad: margen": (("h1",), ("margin",)),        # lo que vende la casa
    "1.ª mitad: total por equipo": (("h1",), TEAMS), "1.er cuarto: total": (("q1",), ("total",)),
    "1.er cuarto: margen": (("q1",), ("margin",)), "1.er cuarto: total por equipo": (("q1",), TEAMS),
    "1.ª mitad (todo)": (("h1",), TE.VARIABLES),
    "1.er cuarto (todo)": (("q1",), TE.VARIABLES), "1.ª mitad y 1.er cuarto (todo)": (("h1", "q1"), TE.VARIABLES),
    "mitades y cuartos (todo)": (PERIODS, TE.VARIABLES)}
SOLD = tuple(name for name in FAMILIES if name.startswith(("1.ª mitad: ", "1.er cuarto: ")))     # por periodo, mercado a mercado
STRENGTH = ("pace_tau", "pace_phi", "eff_edge", "eff_tau_attack", "eff_tau_defence", "eff_phi")
NEUTRAL_OVERTIME = dict(ot_points=22.0, ot_points_sd=8.0, ot_margin_sd=6.0)   # mientras no haya 5 empates anteriores
UNIT_MIN_GAMES = 15                            # partido evaluable: los dos equipos con 15 partidos anteriores
RESAMPLES = 20000
EDGE = 3.0                                     # un extremo a menos de tantos errores de Monte Carlo de 0 está «al filo»
HOUSE_FAMILIES = {"moneyline": "ganador", "spread": "hándicap", "total": "total"}
NAN = float("nan")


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
    """El modelo de producción para los partidos de un día, llamado como lo llama el dossier (`sports/dossier.py`).
    `k`: otro freno en vez del publicado (solo para medir qué pasaría; None = el de la configuración)."""
    from sports.compare import walk_simple
    from sports.config import load_sport
    from sports.dossier import _b2b
    from sports.simple_model import project

    table, day_start, games, k = job
    cfg = load_sport("nba")
    d = cfg.raw["dossier"]
    half_life, features = float(d["half_life_games"]), tuple(d.get("features", []))
    k = float(d["k"]) if k is None else float(k)
    before = table[pd.to_datetime(table["start_utc"]) < day_start]
    simple_walk = walk_simple(cfg, before, half_life, k, features=features)
    return {int(game_id): project(cfg, before, int(home_id), int(away_id), start, half_life, k, walk=simple_walk,
                                  features=features, min_games=int(d["min_games_publish"]),
                                  b2b_h=_b2b(cfg, before, int(home_id), start), b2b_a=_b2b(cfg, before, int(away_id), start))
            for game_id, home_id, away_id, start in games}


def today(table: pd.DataFrame, means: pd.DataFrame, jobs: int = 1, k: Optional[float] = None) -> Dict[int, object]:
    """Proyección del modelo de producción para cada partido de `means`: su código, con lo que se sabía ese día."""
    work = [(table, day, list(block[["game_id", "home_id", "away_id", "start_utc"]].itertuples(index=False, name=None)), k)
            for day, block in means.groupby("day_start")]
    return {game_id: p for part in _each(_today_day, work, jobs) for game_id, p in part.items()}


# ----------------------------------------------------------------------------- líneas y pérdidas

def ladder(centre: float, scope: str, variable: str) -> np.ndarray:
    """Cinco líneas de medio punto alrededor de `centre`, las mismas para todos los modelos."""
    offsets = OFFSETS[(KIND[scope], "team" if variable in TEAMS else variable)]
    return np.floor(centre + np.asarray(offsets, float)) + 0.5


def quantile_lines(values, steps) -> np.ndarray:
    """Medios puntos en los cuantiles `steps` de lo que pasó en partidos anteriores; las líneas repetidas, una vez."""
    return np.unique(np.floor(np.quantile(np.asarray(values, float), steps)) + 0.5)


def _parts(model, scope: str, variable: str) -> Tuple[float, float]:
    """Media y desviación de «hoy a partes iguales» en una mitad o un cuarto: la parte que toca de sus medias de 48
    minutos y su desviación por la raíz de esa parte (la de un equipo, la del total entre √2, como hace su código)."""
    part = len(TE.SCOPES[scope]) / 4.0
    mean = {"total": model.mu_h + model.mu_a, "margin": model.mu_h - model.mu_a, "home": model.mu_h, "away": model.mu_a}[variable]
    sd = {"total": model.sd_total, "margin": model.sd_margin}.get(variable, model.sd_total / np.sqrt(2.0))
    return part * mean, float(np.sqrt(part)) * sd


def _prob(model, scope: str, variable: str, lines: np.ndarray) -> np.ndarray:
    """P(variable > línea) de un modelo: el motor (o lo que use su distribución) o el modelo de hoy con su código."""
    if isinstance(model, TE.TeamProjection):
        return model.prob_over(scope, variable, lines)
    if scope != "game":                                 # hoy no tiene modelo de mitades ni cuartos: sus números a partes iguales
        mean, sd = _parts(model, scope, variable)
        return norm.sf((np.asarray(lines, float) - mean) / sd)
    from sports.simple_model import market_prob

    family, side, sign = {"total": ("total", "over", 1.0), "margin": ("spread", "home", -1.0),
                          "home": ("team_total_home", "over", 1.0), "away": ("team_total_away", "over", 1.0)}[variable]
    return np.array([market_prob(model, family, "game", side, sign * float(x)) for x in lines])


def _mean(model, scope: str, variable: str) -> float:
    if isinstance(model, TE.TeamProjection):
        return model.moments(scope, variable)[0]
    if scope != "game":
        return _parts(model, scope, variable)[0]
    d = model.mu_h - model.mu_a
    extra = float(norm.cdf((0.5 - d) / model.sd_margin) - norm.cdf((-0.5 - d) / model.sd_margin)) * model.ot_pts
    return {"total": model.mu_h + model.mu_a + extra, "margin": d, "home": model.mu_h + extra / 2, "away": model.mu_a + extra / 2}[variable]


def _home_win(model) -> float:
    if isinstance(model, TE.TeamProjection):
        return model.market_prob("moneyline", "game", "home", None)
    from sports.simple_model import market_prob

    return market_prob(model, "moneyline", "game", "home", None)


def _three(model, scope: str) -> Tuple[float, float, float]:
    """(local, empate, visitante) de una mitad o un cuarto."""
    if isinstance(model, TE.TeamProjection):
        return tuple(model.market_prob("match_3way", scope, side, None) for side in ("home", "draw", "away"))
    mean, sd = _parts(model, scope, "margin")
    home, away = float(norm.sf((0.5 - mean) / sd)), float(norm.cdf((-0.5 - mean) / sd))
    return home, 1.0 - home - away, away


def _source(models: dict, name: str, scope: str, variable: str):
    """De quién sale cada mercado: el paso 1 no toca el total ni el margen del partido, que siguen siendo los de hoy."""
    return models["hoy"] if name == "paso1" and scope == "game" and variable in ("total", "margin") else models[name]


def _actual(game, scope: str, variable: str):
    """Lo que pasó: el partido entero con prórroga (así lo vende la casa); mitades y cuartos, sin ella. `game`: un partido
    o la tabla de partidos (entonces devuelve la columna)."""
    if scope == "game":
        home, away = game.pts, game.opp_pts
    else:
        home = sum(getattr(game, TE.QUARTERS[i]) for i in TE.SCOPES[scope])
        away = sum(getattr(game, f"opp_{TE.QUARTERS[i]}") for i in TE.SCOPES[scope])
    return {"total": home + away, "margin": home - away, "home": home, "away": away}[variable]


def day_lines(earlier: pd.DataFrame) -> dict:
    """Las líneas de cuantiles de un día, para cada mercado: salen de lo que pasó en los partidos anteriores (`earlier`) y
    son las mismas para todos los partidos del día y para todos los modelos."""
    out = {}
    for scope in SCOPES:
        for variable in TE.VARIABLES:
            values = _actual(earlier, scope, variable).dropna().to_numpy(float)
            out[("cuantiles", scope, variable)] = quantile_lines(values, QUANTILES)
            out[(BETS, scope, variable)] = quantile_lines(values, BET_QUANTILES)
    return out


def _score(game, models: dict, fixed: dict, scopes=SCOPES) -> tuple:
    """Filas de un partido: una por línea (probabilidad de cada modelo y si pasó), en las dos escaleras y en la de «donde
    apuesta el usuario», y una por mercado y escalera (sus pérdidas). `fixed`: las líneas de cuantiles de su día."""
    lines, markets = [], []
    for scope in scopes:
        for variable in TE.VARIABLES:
            y = float(_actual(game, scope, variable))
            centre = _mean(models["liga"], scope, variable)
            steps = {"liga": ladder(centre, scope, variable), "cuantiles": fixed[("cuantiles", scope, variable)],
                     BETS: fixed[(BETS, scope, variable)]}
            grid = np.floor(centre) + 0.5 + GRID
            every = np.concatenate([*steps.values(), grid])
            found = {}
            for name in models:
                model = _source(models, name, scope, variable)
                found[name] = (np.asarray(_prob(model, scope, variable, every), float), _mean(model, scope, variable))
            team = game.home_id if variable == "home" else game.away_id if variable == "away" else np.nan
            start = 0
            for name_of_ladder, values in steps.items():
                hit = (y > values).astype(float)
                rows = [dict(game_id=game.game_id, start_utc=game.start_utc, home_id=game.home_id, away_id=game.away_id, team_id=team,
                             ladder=name_of_ladder, scope=scope, variable=variable, line=float(x), y=y, hit=bool(h))
                        for x, h in zip(values, hit)]
                market = dict(game_id=game.game_id, start_utc=game.start_utc, ladder=name_of_ladder, scope=scope, variable=variable, y=y)
                for name, (p, mean) in found.items():
                    on_steps = p[start:start + len(values)]
                    safe = np.clip(on_steps, 1e-6, 1 - 1e-6)
                    market[f"logloss_{name}"] = float(-(hit * np.log(safe) + (1 - hit) * np.log(1 - safe)).mean())
                    market[f"brier_{name}"] = float(((on_steps - hit) ** 2).mean())
                    market[f"crps_{name}"] = float(((p[len(every) - len(grid):] - (y > grid)) ** 2).sum())
                    market[f"mean_{name}"], market[f"abs_{name}"] = mean, abs(mean - y)
                    for row, value in zip(rows, on_steps):
                        row[f"p_{name}"], row[f"mean_{name}"] = float(value), mean
                lines += rows
                if name_of_ladder in LADDERS:
                    markets.append(market)
                start += len(values)
    return lines, markets


def _period_rows(game, models: dict) -> list:
    """Ganador de cada mitad y cada cuarto: lo que pasó, lo que daba cada modelo a local, empate y visitante, su log loss
    con empate (`logloss_`) y en «empate no apuesta» (`dnb_`; si hubo empate la apuesta se devuelve: sin dato)."""
    out = []
    for scope in PERIODS:
        margin = _actual(game, scope, "margin")
        outcome = "home" if margin > 0 else "away" if margin < 0 else "draw"
        row = dict(game_id=game.game_id, start_utc=game.start_utc, scope=scope, outcome=outcome)
        for name, model in models.items():
            p = dict(zip(("home", "draw", "away"), _three(model, scope)))
            row.update({f"p_{side}_{name}": float(value) for side, value in p.items()})
            row[f"logloss_{name}"] = float(-np.log(max(p[outcome], 1e-6)))
            row[f"dnb_{name}"] = NAN if outcome == "draw" else float(-np.log(max(p[outcome] / (p["home"] + p["away"]), 1e-6)))
        out.append(row)
    return out


@lru_cache(maxsize=8)
def _resampled(games: int, seed: int, resamples: int) -> np.ndarray:
    """Cuántas veces entra cada partido en cada remuestreo de `games` partidos con reposición (una fila por remuestreo)."""
    return np.random.default_rng(seed).multinomial(games, np.full(games, 1.0 / games), size=resamples).astype(np.uint16)


def _quantile_error(draws: np.ndarray, q: float, width: float = 0.01) -> float:
    """Error de Monte Carlo del cuantil `q` de los remuestreos: √(q(1 − q)/B) entre la densidad en ese punto, medida con
    los cuantiles q ± width. Es lo que se mueve ese extremo del intervalo al cambiar de semilla."""
    below, above = np.quantile(draws, [q - width, q + width])
    return float(np.sqrt(q * (1.0 - q) / len(draws)) * (above - below) / (2.0 * width))


def compare(rows: pd.DataFrame, a: str, b: str, metric: str, seed: int = 7) -> dict:
    """Media de `metric` de los modelos `a` y `b` en las mismas filas y diferencia b − a (negativo: mejor b), con intervalo
    90 % por remuestreo de partidos enteros, el error de Monte Carlo de cada extremo y lo que se puede decir (`verdict`):
    «mejor» o «peor» b solo si el intervalo excluye el 0 por más de 3 errores; «al filo» si algún extremo queda a menos de 3
    errores de 0; «sin diferencia» si lo contiene de sobra; «iguales» si son los mismos números."""
    d = rows[["game_id", f"{metric}_{a}", f"{metric}_{b}"]].dropna()
    if d.empty:
        return dict(games=0, a=NAN, b=NAN, diff=NAN, low=NAN, high=NAN, low_error=NAN, high_error=NAN, verdict="sin datos")
    _, game = np.unique(d["game_id"].to_numpy(), return_inverse=True)
    sum_a, sum_b = np.bincount(game, d[f"{metric}_{a}"].to_numpy(float)), np.bincount(game, d[f"{metric}_{b}"].to_numpy(float))
    n, diff = np.bincount(game).astype(float), sum_b - sum_a
    times = _resampled(len(n), seed, RESAMPLES)
    draws = (times @ diff) / (times @ n)
    low, high = (float(x) for x in np.quantile(draws, [0.05, 0.95]))
    low_error, high_error = _quantile_error(draws, 0.05), _quantile_error(draws, 0.95)
    if not diff.any():
        verdict = "iguales"
    elif high < -EDGE * high_error:
        verdict = "mejor"
    elif low > EDGE * low_error:
        verdict = "peor"
    elif high < 0 or low > 0 or (high_error > 0 and abs(high) <= EDGE * high_error) or (low_error > 0 and abs(low) <= EDGE * low_error):
        verdict = "al filo"
    else:
        verdict = "sin diferencia"
    return dict(games=len(n), a=float(sum_a.sum() / n.sum()), b=float(sum_b.sum() / n.sum()), diff=float(diff.sum() / n.sum()),
                low=low, high=high, low_error=low_error, high_error=high_error, verdict=verdict)


def _says_happens(rows: pd.DataFrame) -> dict:
    """`rows`: una fila por apuesta (game_id, x_says, x_happens). Lo que el modelo dice contra lo que pasa."""
    if rows.empty:
        return dict(n=0, games=0, says=NAN, happens=NAN, low=NAN, high=NAN, text="")
    r = compare(rows, "says", "happens", "x")
    return dict(n=len(rows), games=r["games"], says=r["a"], happens=r["b"], low=r["low"], high=r["high"], text=_interval(r, 3))


def user_bets(lines: pd.DataFrame, model: str, scopes, variables, floor: float = BET_FROM) -> dict:
    """Donde apuesta el usuario: de las líneas en los cuantiles 20 a 80 % de los partidos anteriores, los lados («más de» o
    «menos de») a los que `model` da `floor` o más. Cuántos son, lo que dice de media y lo que pasa, con el intervalo 90 %
    de «pasa − dice» por remuestreo de partidos."""
    d = lines[(lines["ladder"] == BETS) & lines["scope"].isin(scopes) & lines["variable"].isin(variables)]
    d = d.dropna(subset=[f"p_{model}"])
    p, hit = d[f"p_{model}"].to_numpy(float), d["hit"].to_numpy(bool)
    both = pd.DataFrame({"game_id": np.r_[d["game_id"], d["game_id"]], "x_says": np.r_[p, 1.0 - p],
                         "x_happens": np.r_[hit, ~hit].astype(float)})
    return _says_happens(both[both["x_says"] >= floor])


def period_bets(periods: pd.DataFrame, model: str, scopes, floor: float = BET_FROM) -> dict:
    """Lo mismo para el ganador de una mitad o un cuarto: con empate y en «empate no apuesta» (sin los empates)."""
    d, parts = periods[periods["scope"].isin(scopes)], []
    for side in ("home", "away"):
        parts.append(pd.DataFrame({"game_id": d["game_id"], "x_says": d[f"p_{side}_{model}"],
                                   "x_happens": (d["outcome"] == side).astype(float)}))
        live = d[d["outcome"] != "draw"]
        parts.append(pd.DataFrame({"game_id": live["game_id"], "x_happens": (live["outcome"] == side).astype(float),
                                   "x_says": live[f"p_{side}_{model}"] / (live[f"p_home_{model}"] + live[f"p_away_{model}"])}))
    both = pd.concat(parts, ignore_index=True)
    return _says_happens(both[both["x_says"] >= floor])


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


def _days(means: pd.DataFrame, min_pool: int):
    """Cada día con los partidos ya predichos antes de él, si son bastantes para medir una dispersión."""
    for day_start, block in means.groupby("day_start"):
        pool = means[means["start_utc"] < day_start]
        if len(pool) >= min_pool:
            yield day_start, block, pool


def around_published(means: pd.DataFrame, published: dict, rows: pd.DataFrame, base: TE.TeamParams,
                     min_pool: int = 60) -> Dict[int, TE.TeamProjection]:
    """El paso 1 de cada partido: las dos medias de `published` (proyecciones del modelo de hoy) y la distribución del
    motor medida ese día con los errores de esas mismas medias en los partidos anteriores. El ritmo es el del motor."""
    neutral = dataclasses.replace(base, **NEUTRAL_OVERTIME)
    mine = means.assign(mu_home=[published[g].mu_h for g in means["game_id"]], mu_away=[published[g].mu_a for g in means["game_id"]])
    out = {}
    for day_start, block, pool in _days(mine.dropna(subset=["mu_home", "mu_away"]), min_pool):
        spread = TT.measure_distribution(pool[["game_id", "mu_home", "mu_away", "pace"]], rows[rows["start_utc"] < day_start], neutral)
        params = dataclasses.replace(base, **spread)
        for r in block.itertuples(index=False):
            out[r.game_id] = _as_projection(r.mu_home, r.mu_away, r.pace, params, "medias de hoy con la distribución del motor", r)
    return out


def run(table: pd.DataFrame, base: TE.TeamParams, jobs: int = 1, cache=None, min_league_games: int = 60, pool_min_games: int = 8,
        min_pool: int = 60, unit_min_games: int = UNIT_MIN_GAMES) -> dict:
    """Predice hacia adelante y devuelve las tablas de la comparación (`lines`, `markets`, `winner`, `periods`,
    `environment`), los partidos evaluados (`games`), las medias del motor (`means`), la proyección de cada modelo
    (`projections`; `hoy_all`: la de hoy para todos los partidos de `means`, también los que no se evalúan) y las líneas
    de cuantiles del día de cada partido (`day_lines`)."""
    key = _key(table, base, min_league_games, pool_min_games)
    means = _cached(cache, f"means_{key}.pkl", lambda: walk(table, base, jobs, min_league_games, pool_min_games))
    simple = _cached(cache, f"today_{key}.pkl", lambda: today(table, means, jobs))
    rows, every_game = TE.season_rows(table, pd.Timestamp.max), game_list(table, base.timezone)
    games = every_game.set_index("game_id")
    neutral = dataclasses.replace(base, **NEUTRAL_OVERTIME)
    step_one = around_published(means, simple, rows, base, min_pool)
    projections, fixed = {name: {} for name in MODELS}, {}
    for day_start, block, pool in _days(means, min_pool):
        before = rows[rows["start_utc"] < day_start]
        home = before[before["is_home"] == 1]
        league = (float(home["pts_reg"].mean()), float(home["opp_pts_reg"].mean()), float(home["pace48"].mean()))
        spread = lambda p: TT.measure_distribution(p, before, neutral)  # noqa: E731
        motor = dataclasses.replace(base, **{k: float(block[k].iloc[0]) for k in STRENGTH},
                                    **spread(pool[["game_id", "mu_home", "mu_away", "pace"]]))
        liga = dataclasses.replace(base, **spread(pd.DataFrame({"game_id": home["game_id"].to_numpy(), "mu_home": league[0],
                                                                "mu_away": league[1], "pace": league[2]})))
        lines_of_day = None
        for r in block.itertuples(index=False):
            p = simple[r.game_id]
            if min(r.n_home, r.n_away) < unit_min_games or p.status != "ok" or r.game_id not in step_one:
                continue
            if lines_of_day is None:
                lines_of_day = day_lines(every_game[every_game["start_utc"] < day_start])
            projections["motor"][r.game_id] = _as_projection(r.mu_home, r.mu_away, r.pace, motor, "motor de equipos", r)
            projections["liga"][r.game_id] = _as_projection(league[0], league[1], league[2], liga, "promedio de la liga", r)
            projections["paso1"][r.game_id] = step_one[r.game_id]
            projections["hoy"][r.game_id] = p
            fixed[r.game_id] = lines_of_day
    kept = games.loc[list(projections["motor"])].reset_index()
    lines, markets, winner, periods, environment = [], [], [], [], []
    for g in kept.itertuples(index=False):
        models = {name: projections[name][g.game_id] for name in MODELS}
        a, b = _score(g, models, fixed[g.game_id])
        lines.extend(a)
        markets.extend(b)
        periods.extend(_period_rows(g, models))
        won = float(g.pts > g.opp_pts)
        winner.append(dict(game_id=g.game_id, start_utc=g.start_utc, y=won,
                           **{f"p_{n}": _home_win(_source(models, n, "game", "margin")) for n in models}))
        after_three = sum(getattr(g, q) - getattr(g, f"opp_{q}") for q in TE.QUARTERS[:3])
        environment.append(dict(
            game_id=g.game_id, start_utc=g.start_utc, pace=g.pace48, pace_motor=models["motor"].pace, pace_liga=models["liga"].pace,
            home=g.pts_reg, away=g.opp_pts_reg, **{f"home_{n}": m.mu_h if n == "hoy" else m.mu_home for n, m in models.items()},
            **{f"away_{n}": m.mu_a if n == "hoy" else m.mu_away for n, m in models.items()}, margin_after_three=after_three,
            blowout=float(abs(after_three) >= base.blowout_threshold),
            **{f"blowout_{n}": models[n].blowout()["any"] for n in ("motor", "paso1", "liga")}))
    return dict(games=kept, means=means, lines=pd.DataFrame(lines), markets=pd.DataFrame(markets), winner=pd.DataFrame(winner),
                periods=pd.DataFrame(periods), environment=pd.DataFrame(environment), projections={**projections, "hoy_all": simple},
                day_lines=fixed, threshold=base.blowout_threshold)


def typical_values(table: pd.DataFrame, means: pd.DataFrame, published: dict, base: TE.TeamParams) -> Tuple[TE.TeamParams, TE.TeamParams]:
    """Los valores típicos con todos los partidos de la tabla, que es lo que se usa a partir de hoy: los del motor y los
    del paso 1 (la misma medida alrededor de las medias de `published`, las proyecciones del modelo de hoy)."""
    rows, neutral = TE.season_rows(table, pd.Timestamp.max), dataclasses.replace(base, **NEUTRAL_OVERTIME)
    engine = TT.typical(neutral, rows, means[["game_id", "mu_home", "mu_away", "pace"]])
    pool = pd.DataFrame({"game_id": means["game_id"], "mu_home": [published[g].mu_h for g in means["game_id"]],
                         "mu_away": [published[g].mu_a for g in means["game_id"]], "pace": means["pace"]})
    return engine, dataclasses.replace(engine, **TT.measure_distribution(pool.dropna(), rows, neutral))


def typical_text(engine: TE.TeamParams, step_one: TE.TeamParams, model: str, games: int, shown_scopes, k: float,
                 half_life: float) -> str:
    """Los dos juegos de valores como van en `config/sports/nba_team.toml`. `model`, `k` y `half_life`: los del modelo de
    hoy con cuyas medias se midió el segundo."""
    return TT.to_toml(engine) + "\n" + TT.published_to_toml(step_one, model, games, shown_scopes, k, half_life)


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
    pasó y la probabilidad de la casa sin margen y de cada modelo en ESA línea. Si el resultado cae en la línea, fuera.
    En estos mercados el paso 1 es el modelo de hoy."""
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
            model = result["projections"]["hoy" if name == "paso1" else name][r.game_id]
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
    out = ["  error absoluto medio   partidos   casa     hoy      motor  |  " + _head(("casa", "motor"), ("casa", "hoy")) +
           "motor frente a casa: diferencia media y correlación"]
    for target in ("total", "margen", "puntos del local", "puntos del visitante"):
        d = rows[rows["target"] == target]
        if d.empty:
            continue
        together = f"{np.corrcoef(d['motor'], d['casa'])[0, 1]:.2f}" if len(d) > 2 else "—"
        out.append(f"  {target:21s}  {len(d):7d}   " + "  ".join(f"{d[f'abs_{m}'].mean():7.3f}" for m in ("casa", "hoy", "motor")) +
                   f" |  {_gaps(d, (('casa', 'motor'), ('casa', 'hoy')), 'abs', 3)}{(d['motor'] - d['casa']).mean():+.2f}, {together}")
    return "\n".join(out)


def house_report(rows: pd.DataFrame) -> str:
    pairs = (("casa", "motor"), ("casa", "hoy"), ("hoy", "motor"))
    out = ["  familia     partidos  mercados   casa     hoy      motor    liga   |  " + _head(*pairs).rstrip()]
    for family, label in HOUSE_FAMILIES.items():
        d = rows[rows["family"] == family]
        if d.empty:
            continue
        out.append(f"  {label:10s}  {d['game_id'].nunique():7d}  {len(d):8d}   " + "   ".join(
            f"{d[f'logloss_{m}'].mean():.4f}" for m in ("casa", "hoy", "motor", "liga")) + f" |  {_gaps(d, pairs, 'logloss').rstrip()}")
    return "\n".join(out)


# ----------------------------------------------------------------------------- informe

CELL = 44                                      # ancho de una diferencia con su intervalo y su nota


def _interval(r: dict, digits: int = 4) -> str:
    """Diferencia con su intervalo y lo que se puede decir de él."""
    text = f"{r['diff']:+.{digits}f} [{r['low']:+.{digits}f}, {r['high']:+.{digits}f}]"
    if r["verdict"] in ("mejor", "peor"):
        return text + " fuera de 0"
    if r["verdict"] == "al filo":
        error = r["high_error"] if abs(r["high"]) <= abs(r["low"]) else r["low_error"]
        return text + f" al filo ±{error:.{digits + 1}f}"
    return text


def _gap(rows: pd.DataFrame, a: str, b: str, metric: str, digits: int = 4) -> str:
    r = compare(rows, a, b, metric)
    return "—" if not r["games"] else "los mismos números" if r["verdict"] == "iguales" else _interval(r, digits)


def _gaps(rows: pd.DataFrame, pairs, metric: str, digits: int = 4) -> str:
    return "".join(_gap(rows, a, b, metric, digits).ljust(CELL) for a, b in pairs)


def _head(*pairs) -> str:
    return "".join(f"{LABEL[b]} − {LABEL[a]} [90 %]".ljust(CELL) for a, b in pairs)


def _cell(values: pd.Series, form: str = "7.4f") -> str:
    return "   —   " if values.isna().all() else f"{values.mean():{form}}"


def _family_table(markets: pd.DataFrame, metric: str, title: str) -> list:
    """Dos tablas con las mismas filas: la media de cada modelo y el paso 1 contra los demás; luego el motor y hoy."""
    frames = {family: markets[markets["scope"].isin(scopes) & markets["variable"].isin(variables)]
              for family, (scopes, variables) in FAMILIES.items()}
    out = [f"  {title}", f"    {'':32s}" + "".join(f"{LABEL[m]:>9s}" for m in MODELS) + "  |  " + _head(*GAPS[:3]).rstrip()]
    for family, d in frames.items():
        cells = "  ".join(_cell(d[f"{metric}_{m}"]) for m in MODELS)
        out.append(f"    {family:34s}{cells}  |  {_gaps(d, GAPS[:3], metric).rstrip()}")
    out.append(f"    {'':32s}  |  " + _head(*GAPS[3:]).rstrip())
    for family, d in frames.items():
        out.append(f"    {family:34s}|  {_gaps(d, GAPS[3:], metric).rstrip()}")
    return out


def _calibration(lines: pd.DataFrame, model: str, scopes, variables=TE.VARIABLES) -> list:
    """Lo que dice el modelo contra lo que pasa, juntando «más de» y «menos de» de cada línea (cuantiles 20 a 80 %)."""
    d = lines[(lines["ladder"] == BETS) & lines["scope"].isin(scopes) & lines["variable"].isin(variables)].dropna(subset=[f"p_{model}"])
    p, hit = np.r_[d[f"p_{model}"], 1 - d[f"p_{model}"]], np.r_[d["hit"], ~d["hit"].astype(bool)].astype(float)
    bins = pd.cut(p, [0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0001], right=False)
    t = pd.DataFrame({"tramo": bins, "p": p, "hit": hit}).groupby("tramo", observed=True).agg(
        n=("p", "size"), dice=("p", "mean"), pasa=("hit", "mean"))
    return [f"    {str(k):12s} n {int(v.n):6d}   dice {v.dice:.3f}   pasa {v.pasa:.3f}" for k, v in t.iterrows()]


def _bet_line(label: str, model: str, b: dict) -> str:
    if not b["n"]:
        return f"    {label:36s}{LABEL[model]:8s}nunca llega a {BET_FROM:.0%}"
    return (f"    {label:36s}{LABEL[model]:8s}n {b['n']:5d} en {b['games']:3d} partidos   dice {b['says']:.3f}   pasa {b['happens']:.3f}"
            f"   pasa − dice {b['text']}")


def _bets(lines: pd.DataFrame, periods: pd.DataFrame) -> list:
    out = [f"  donde apuesta el usuario: lados a los que cada modelo da {BET_FROM:.0%} o más (líneas en los cuantiles 20 a 80 % de "
           "los partidos anteriores)"]
    for label, scopes, variables in (("1.ª mitad", ("h1",), TE.VARIABLES), ("1.er cuarto", ("q1",), TE.VARIABLES),
                                     ("1.ª mitad y 1.er cuarto", ("h1", "q1"), TE.VARIABLES),
                                     ("partido: total por equipo", ("game",), TEAMS), *((name, *FAMILIES[name]) for name in SOLD)):
        out += [_bet_line(label, model, user_bets(lines, model, scopes, variables)) for model in ("paso1", "hoy", "motor", "liga")]
    out += [_bet_line("ganador de 1.ª mitad o 1.er cuarto", model, period_bets(periods, model, ("h1", "q1")))
            for model in ("paso1", "motor")]
    return out


def _period_winner(periods: pd.DataFrame) -> list:
    out = ["  ganador de cada parte: con empate (tres resultados) y «empate no apuesta»; log loss",
           f"    {'':52s}" + "".join(f"{LABEL[m]:>9s}" for m in MODELS) + "  |  " + _head(*GAPS[:3]).rstrip()]
    for label, scopes in (("1.ª mitad", ("h1",)), ("1.er cuarto", ("q1",)), ("las otras cuatro (no se enseñan)", ("h2", "q2", "q3", "q4"))):
        d = periods[periods["scope"].isin(scopes)]
        for metric, text in (("logloss", "con empate"), ("dnb", "empate no apuesta")):
            cells = "  ".join(_cell(d[f"{metric}_{m}"]) for m in MODELS)
            out.append(f"    {label:34s}{text:20s}{cells}  |  {_gaps(d, GAPS[:3], metric).rstrip()}")
        out.append(f"    {'':34s}empates: hubo {(d['outcome'] == 'draw').mean():.1%}; decían " +
                   ", ".join(f"{LABEL[m]} {d[f'p_draw_{m}'].mean():.1%}" for m in MODELS))
    return out


def _coverage(result: dict, ids, name: str) -> list:
    """Errores de un modelo en unidades de su propia desviación (48 minutos, mitades y cuartos): cuántos caen en su 50 % y 80 %."""
    games, z = result["games"].set_index("game_id"), {}
    for game_id in ids:
        g, p = games.loc[game_id], result["projections"][name][game_id]
        for scope in ("regulation",) + PERIODS:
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
    long, shown = [], ("liga", "hoy", "motor")                    # las medias del paso 1 son las de hoy
    for target, real, models in (("posesiones", env["pace"], {"liga": env["pace_liga"], "motor": env["pace_motor"]}),
                                 ("puntos del local", env["home"], {m: env[f"home_{m}"] for m in shown}),
                                 ("puntos del visitante", env["away"], {m: env[f"away_{m}"] for m in shown}),
                                 ("total", env["home"] + env["away"], {m: env[f"home_{m}"] + env[f"away_{m}"] for m in shown}),
                                 ("margen", env["home"] - env["away"], {m: env[f"home_{m}"] - env[f"away_{m}"] for m in shown})):
        d = pd.DataFrame({"game_id": env["game_id"], "target": target, **{f"abs_{m}": (v - real).abs() for m, v in models.items()},
                          **{f"bias_{m}": v - real for m, v in models.items()}})
        long.append(d)
    long = pd.concat(long, ignore_index=True)
    pairs = (("hoy", "motor"), ("liga", "motor"), ("liga", "hoy"))
    out = ["  error absoluto medio (48 minutos)   liga     hoy      motor  |  " + _head(*pairs) + "sesgo de hoy y del motor"]
    for target, d in [(t, long[long["target"] == t]) for t in long["target"].unique()] + [
            ("puntos por equipo", long[long["target"].isin(["puntos del local", "puntos del visitante"])])]:
        cells = "  ".join(_cell(d[f"abs_{m}"], "7.3f") for m in shown)
        bias = "   —  " if d["bias_hoy"].isna().all() else f"{d['bias_hoy'].mean():+.2f}"
        out.append(f"  {target:34s}{cells} |  {_gaps(d, pairs, 'abs', 3)}{bias}, {d['bias_motor'].mean():+.2f}")
    return out


def _winner(w: pd.DataFrame) -> list:
    d, shown = w.copy(), ("liga", "hoy", "motor")
    for m in shown:
        p = d[f"p_{m}"].clip(1e-6, 1 - 1e-6)
        d[f"logloss_{m}"], d[f"brier_{m}"] = -(d["y"] * np.log(p) + (1 - d["y"]) * np.log(1 - p)), (d[f"p_{m}"] - d["y"]) ** 2
    out = ["  ganador (con prórroga; el del paso 1 es el de hoy)   log loss   Brier    acierto |  contra hoy, log loss [90 %]"]
    for m in shown:
        gap = "" if m == "hoy" else _gap(d, "hoy", m, "logloss")
        out.append(f"    {LABEL[m]:50s} {d[f'logloss_{m}'].mean():.4f}     {d[f'brier_{m}'].mean():.4f}   "
                   f"{((d[f'p_{m}'] > 0.5) == (d['y'] > 0.5)).mean():.1%}  |  {gap}")
    return out


def _blowout(env: pd.DataFrame, threshold: float) -> list:
    names = ("motor", "paso1", "liga")
    d = env.assign(**{f"brier_{n}": (env[f"blowout_{n}"] - env["blowout"]) ** 2 for n in names})
    out = [f"  paliza (ventaja de {threshold:.0f} o más tras tres cuartos): pasó en {d['blowout'].mean():.1%}; decían " +
           ", ".join(f"{LABEL[n]} {d[f'blowout_{n}'].mean():.1%}" for n in names) + ". Brier " +
           ", ".join(f"{LABEL[n]} {d[f'brier_{n}'].mean():.4f}" for n in names) +
           f"; paso 1 − liga {_gap(d, 'liga', 'paso1', 'brier')}; motor − liga {_gap(d, 'liga', 'motor', 'brier')}"]
    for name in ("paso1", "motor"):
        thirds = pd.qcut(d[f"blowout_{name}"], 3, duplicates="drop")
        by_third = d.groupby(thirds, observed=True).agg(n=("blowout", "size"), dice=(f"blowout_{name}", "mean"), pasa=("blowout", "mean"))
        out += [f"    {LABEL[name]} decía {v.dice:.1%} (n {int(v.n)}): pasó {v.pasa:.1%}" for _, v in by_third.iterrows()]
    return out


def report(result: dict, cut: Optional[pd.Timestamp] = None, seen_until: Optional[pd.Timestamp] = None) -> str:
    """El informe de texto: una sección por tramo. Con fecha de corte: selección (antes) y prueba (desde ese día). Con
    `seen_until`: además, los partidos jugados desde ese día, que son los únicos que nadie había mirado."""
    games = result["games"]
    everything = games["start_utc"] > pd.Timestamp.min
    seen = games["start_utc"] < seen_until if seen_until is not None else everything
    parts = [("todo", everything)]
    if seen_until is not None:
        parts = [("nuevos (jugados después de la última mirada: lo único que vale como veredicto nuevo)", ~seen)] + parts
    if cut is not None:
        parts = [("selección (con estos se eligió)", games["start_utc"] < cut),
                 ("prueba (partidos ya mirados: no es un veredicto nuevo)", (games["start_utc"] >= cut) & seen)] + parts
    out = [f"Partidos predichos por el motor: {len(result['means'])}; evaluables (los dos equipos con {UNIT_MIN_GAMES} anteriores): "
           f"{len(games)}. Intervalos 90 % con {RESAMPLES} remuestreos de partidos enteros."]
    for name, mask in parts:
        ids = set(games.loc[mask, "game_id"])
        if not ids:
            continue
        pick = lambda d: d[d["game_id"].isin(ids)]  # noqa: E731
        when, markets, lines, periods = games.loc[mask, "start_utc"], pick(result["markets"]), pick(result["lines"]), pick(result["periods"])
        out += ["", f"=== {name}: {len(ids)} partidos, del {when.min():%Y-%m-%d} al {when.max():%Y-%m-%d} ===", ""]
        out += _environment(pick(result["environment"])) + [""]
        for metric in ("logloss", "brier"):
            for name_of_ladder in LADDERS:
                out += _family_table(markets[markets["ladder"] == name_of_ladder], metric,
                                     f"{METRICS[metric]}, {LADDER_TEXT[name_of_ladder]}") + [""]
        for metric in ("crps", "abs"):
            out += _family_table(markets[markets["ladder"] == LADDERS[0]], metric, METRICS[metric]) + [""]
        out += _winner(pick(result["winner"])) + [""] + _period_winner(periods) + [""] + _bets(lines, periods) + [""]
        for label, scopes, variables, models in (
                ("1.ª mitad y 1.er cuarto", ("h1", "q1"), TE.VARIABLES, ("paso1", "hoy", "liga")),
                ("mitades y cuartos", PERIODS, TE.VARIABLES, ("paso1", "motor")),
                ("partido: total por equipo", ("game",), TEAMS, ("paso1", "hoy", "motor"))):
            for model in models:
                out += [f"  calibración, {label}: {LABEL[model]}"] + _calibration(lines, model, scopes, variables)
        for model in ("paso1", "motor"):
            out += ["", f"  cobertura de los intervalos: {LABEL[model]}"] + _coverage(result, ids, model)
        out += [""] + _blowout(pick(result["environment"]), result["threshold"])
    return "\n".join(out)


def main() -> int:
    global RESAMPLES
    from sports.basketball import team_markets as TM
    from sports.config import load_sport

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=os.environ.get("FOOTBALL_DATA_DIR") or str(Path(__file__).resolve().parents[1] / "data"),
                    help="carpeta de datos (la que contiene nba/gold.db)")
    ap.add_argument("--cut", default="2026-12-10", help="primer día de la prueba (UTC); vacío: sin tramos")
    ap.add_argument("--seen-until", default="2026-12-22", help="los partidos desde ese día (UTC) no los había mirado nadie; "
                    "vacío: no se separan")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--cache", default=str(Path(tempfile.gettempdir()) / "nba_team_check"))
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--out", help="archivo CSV para la tabla de predicciones (una fila por partido, mercado, escalera y línea)")
    ap.add_argument("--bwin", help="bwin_history.db; sin él se busca en la carpeta de datos")
    ap.add_argument("--typical", action="store_true", help="imprime los valores típicos para config/sports/nba_team.toml")
    ap.add_argument("--until", help="usa solo los partidos anteriores a este día (para elegir sin mirar la prueba)")
    ap.add_argument("--pace-level-days", type=float, help="otra vida media para el nivel de ritmo de la liga (0: el mismo "
                    "toda la temporada); por defecto, la del archivo de parámetros")
    ap.add_argument("--resamples", type=int, default=RESAMPLES, help="remuestreos de cada intervalo")
    a = ap.parse_args()
    RESAMPLES = a.resamples
    table, base = load_table(a.data), TE.load_params()
    if a.until:
        table = table[pd.to_datetime(table["start_utc"]) < pd.Timestamp(a.until)].reset_index(drop=True)
    if a.pace_level_days is not None:
        base = dataclasses.replace(base, pace_level_half_life_days=a.pace_level_days)
    cut = pd.Timestamp(a.cut) if a.cut and not a.until else None
    seen_until = pd.Timestamp(a.seen_until) if a.seen_until and not a.until else None
    result = run(table, base, jobs=a.jobs, cache=None if a.no_cache else a.cache)
    print(report(result, cut, seen_until))
    bwin = Path(a.bwin) if a.bwin else Path(a.data) / "bwin_history.db"
    if bwin.exists():
        house = load_house(bwin)
        rows, env = house_rows(result, house), house_environment(result, house)
        parts = lambda d: ([("selección", d[d["start_utc"] < cut]), ("prueba (ya mirados)", d[d["start_utc"] >= cut])]  # noqa: E731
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
        engine, step_one = typical_values(table, result["means"], result["projections"]["hoy_all"], base)
        d = load_sport("nba").raw["dossier"]
        print("\n# valores típicos con todos los partidos de la tabla\n" +
              typical_text(engine, step_one, str(d["model_version"]), len(result["means"]), TM.load_published().shown_scopes,
                           float(d["k"]), float(d["half_life_games"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
