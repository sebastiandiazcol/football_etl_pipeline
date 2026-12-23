# tools/discipline_check.py
"""Mide el motor de faltas y tarjetas (equipos y jugadores) contra el modelo de producción, en partidos ya jugados.

Cada partido se calcula SOLO con lo anterior a su día: las muestras de `loaders.load_team_sample` con `before_date`, las
filas de jugador de esos mismos partidos y los partidos del árbitro anteriores. «Antes» es el análisis real de producción
(`run_analysis`, 20 partidos por equipo) con el árbitro limitado también a lo anterior: tal como está, el factor del árbitro
de un partido pasado se calcularía con ese mismo partido y los posteriores. «Referencia» es lo más simple: el promedio de
la competición (equipos).

JUGADORES: se mide lo que sale del análisis real (`run_analysis` ya trae la tarjeta y las faltas recibidas del modelo de
jugadores), en las mismas filas a las que el análisis da número (`players.gets_probability`: aquí no hay otro mínimo ni
filtro). «Antes» es la fórmula anterior de producción (`p_card_simple`); en las faltas recibidas, que no existían, esa misma
fórmula aplicada a las faltas recibidas. Un partido pasado trae su alineación: se mide con ella y también como se habría
visto antes de conocerla.

El 60 % más antiguo de los partidos comparables es el periodo de ELECCIÓN (con él se eligieron los parámetros); el 40 % más
reciente fue el VEREDICTO de la primera ronda. Desde la segunda ronda esos partidos son una MIRADA POSTERIOR, no un veredicto:
ya se leyeron varias veces. Cada diferencia lleva un intervalo del 90 % remuestreando partidos enteros.

Uso, con la carpeta de datos en FOOTBALL_DATA_DIR:
    python -m tools.discipline_check --cache CARPETA [--jobs 2] [--out CARPETA] [--selection-only] [--typical]
                                     [--set teams.fouls.ridge=50] [--limit N]
`--cache` guarda el análisis de producción de cada partido (lo lento: unos 12 minutos la primera vez, menos de 1 después);
`--out` deja el informe y las tablas de predicciones (`discipline_teams.csv`, `discipline_players.csv`);
`--selection-only` no muestra el veredicto; `--typical` vuelve a medir los valores típicos de
`config/sports/football_discipline.toml` con los partidos del periodo de elección; `--set` cambia un parámetro para probar.
También compara con bwin el total de tarjetas y «habrá roja» en los partidos que tengan esa línea guardada.
"""
from __future__ import annotations

import argparse
import copy
import gzip
import json
import pickle
import sqlite3
import sys
import tempfile
import time
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

import numpy as np
import pandas as pd
from scipy.optimize import minimize, minimize_scalar

FAMILIES = {"fouls": "fouls", "cards": "card_points", "yellow": "yellow_cards"}
PRODUCTION_FAMILIES = ("fouls", "cards")               # producción no tiene mercado de solo amarillas
PERIODS = {"ft": "", "ht": "_ht", "2h": "_2h"}
SCOPES = ("home", "away", "total")
LINE_QUANTILES = (0.3, 0.5, 0.7)                       # líneas cerca de lo habitual, como las de las casas
RESAMPLES = 4000
SPLIT = 0.6
N_NEW, N_PRODUCTION = 40, 20                           # partidos por equipo: el motor nuevo usa hasta 40, producción sus 20
TEAM_FLOOR, PLAYER_FLOOR, SELECTION_FLOOR = 8, 15, 5
POSITIONS = ("POR", "DEF", "MED", "DEL")
# mercado -> (lo que pasó, k, columna del análisis, columna de antes). Las faltas cometidas no cambian: no tienen «antes».
PLAYER_MARKETS = {"card": ("carded", 1, "p_card", "p_card_simple"),
                  "fouled_1": ("fouls_received", 1, "p_fouled_1", "p_fouled_1_fair"),
                  "fouled_2": ("fouls_received", 2, "p_fouled_2", "p_fouled_2_fair"),
                  "foul_1": ("fouls_committed", 1, "p_foul_1", None), "foul_2": ("fouls_committed", 2, "p_foul_2", None)}
EARLY = "_early"                                       # las mismas columnas, antes de conocer la alineación
WIRED_COLUMNS = ["apps", "expected_minutes", "probable_starter", "p_foul_1", "p_foul_2", "p_card", "p_card_simple", "p_fouled_1",
                 "p_fouled_2", "card_model", "fouled_model", "discipline_played"]
BWIN_CARDS, BWIN_RED = 141, 142                        # «Total de tarjetas» y «Tarjetas rojas en el partido» en las líneas de bwin


# ------------------------------------------------------------------ piezas puras (con pruebas)
def over(pmf) -> np.ndarray:
    """over[k] = P(más de k)."""
    return np.clip(1.0 - np.cumsum(np.asarray(pmf, float)), 0.0, 1.0)


def lines_for(values) -> List[int]:
    """Líneas k («más de k,5») en los cuantiles 30, 50 y 70 % de lo que pasó."""
    return sorted({int(np.floor(q)) for q in np.quantile(np.asarray(values, float), LINE_QUANTILES)})


def brier(p, hit) -> np.ndarray:
    return (np.asarray(p, float) - np.asarray(hit, float)) ** 2


def log_loss(p, hit) -> np.ndarray:
    p, hit = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6), np.asarray(hit, float)
    return -(hit * np.log(p) + (1 - hit) * np.log(1 - p))


def compare(match_ids, before, after, seed: int = 7, resamples: int = RESAMPLES) -> dict:
    """Media de dos pérdidas por fila y su diferencia (después − antes) con intervalo del 90 %, remuestreando partidos."""
    ids, inv = np.unique(np.asarray(match_ids), return_inverse=True)
    a, b, n = (np.bincount(inv, weights=np.asarray(x, float), minlength=len(ids)) for x in (before, after, np.ones(len(inv))))
    pick = np.random.default_rng(seed).integers(0, len(ids), (resamples, len(ids)))
    draws = (b - a)[pick].sum(axis=1) / n[pick].sum(axis=1)
    return {"matches": int(len(ids)), "rows": int(len(inv)), "before": float(a.sum() / n.sum()), "after": float(b.sum() / n.sum()),
            "diff": float((b - a).sum() / n.sum()), "low": float(np.quantile(draws, 0.05)), "high": float(np.quantile(draws, 0.95))}


def prior_counts(rows: pd.DataFrame, usable: pd.Series, key: str) -> pd.Series:
    """Por fila, cuántas filas `usable` tiene ese `key` (equipo o jugador) en días estrictamente anteriores."""
    d = pd.DataFrame({"key": rows[key].to_numpy(), "day": rows["date_key"].to_numpy(), "ok": usable.to_numpy().astype(int)})
    by_day = d.groupby(["key", "day"])["ok"].sum().groupby(level=0).cumsum()
    before = by_day.groupby(level=0).shift(1).fillna(0)
    return pd.Series(before.reindex(pd.MultiIndex.from_frame(d[["key", "day"]])).to_numpy(), index=rows.index)


def split_date(dates, share: float = SPLIT) -> int:
    """Primer día del veredicto: la parte `share` de los partidos queda estrictamente antes."""
    dates = np.sort(np.asarray(dates))
    return int(dates[min(int(np.ceil(share * len(dates))), len(dates) - 1)])


def deep_merge(base: dict, changes: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in changes.items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def parse_overrides(items: Optional[List[str]]) -> dict:
    """['teams.fouls.ridge=50'] -> {'teams': {'fouls': {'ridge': 50.0}}}."""
    out: dict = {}
    for item in items or []:
        path, value = item.split("=", 1)
        node = out
        *parents, leaf = path.split(".")
        for p in parents:
            node = node.setdefault(p, {})
        node[leaf] = json.loads(value)
    return out


def level_within_teams(rows: pd.DataFrame, col: str, tier: int, min_league: int = 4, min_other: int = 2) -> tuple:
    """(nivel del torneo `tier` frente a la liga con los MISMOS equipos, equipos, partidos). Suma lo propio y lo del rival."""
    d = rows[rows["competition_tier"].isin([1, tier])]
    value = d[f"{col}_for"] + d[f"{col}_against"]
    g = pd.DataFrame({"team": d["team_id"], "league": d["competition_tier"] == 1, "v": value}).dropna()
    t = g.groupby(["team", "league"])["v"].agg(["sum", "count"]).unstack()
    if ("count", True) not in t.columns or ("count", False) not in t.columns:      # falta la liga o el otro torneo
        return float("nan"), 0, 0
    t = t.dropna()
    t = t[(t[("count", True)] >= min_league) & (t[("count", False)] >= min_other)]
    if t.empty:
        return float("nan"), 0, 0
    ratio = (t[("sum", False)].sum() / t[("count", False)].sum()) / (t[("sum", True)].sum() / t[("count", True)].sum())
    return float(ratio), int(len(t)), int(t[("count", False)].sum())


def fit_card(pos, features, weights, exposure, carded, ridge: float = 1e-3) -> dict:
    """Coeficientes del riesgo de tarjeta por máxima verosimilitud. Fila i: posición `pos[i]`, `features[i]` = log de
    (faltas propias / posición, tarjetas propias / posición, amarillas del equipo hoy / típicas), y sus casos de minutos
    (`weights[i]`, `exposure[i]` = minutos / 90 por lo que pesa un suplente).
    P(tarjeta) = Σ peso × (1 − exp(−riesgo × exposición))."""
    keys = sorted(set(pos))
    which = np.array([keys.index(p) for p in pos])
    X, y = np.asarray(features, float), np.asarray(carded, float)
    length = np.array([len(w) for w in weights])
    row = np.repeat(np.arange(len(y)), length)
    w, e = np.concatenate(weights), np.concatenate(exposure)

    def loss(theta):
        risk = np.exp(np.clip(theta[which] + X @ theta[len(keys):], -12, 5))
        p = np.clip(np.bincount(row, weights=w * -np.expm1(-risk[row] * e), minlength=len(y)), 1e-9, 1 - 1e-9)
        return -(y * np.log(p) + (1 - y) * np.log(1 - p)).sum() + ridge * (theta ** 2).sum()

    start = np.r_[np.full(len(keys), np.log(0.15)), np.zeros(X.shape[1])]
    best = minimize(loss, start, method="L-BFGS-B")
    return {"base": dict(zip(keys, map(float, best.x[:len(keys)]))), "powers": [float(v) for v in best.x[len(keys):]],
            "loss": float(best.fun / len(y))}


def _two_way(line: dict, yes: str, no: str) -> Optional[dict]:
    """Una línea de dos opciones de bwin ya liquidada: si se dio `yes` y su probabilidad sin margen al cierre y en la apertura."""
    options = {str(o.get("name") or "").strip(): o for o in line.get("options") or []}
    if set(options) != {yes, no}:
        return None
    won = [bool(options[n].get("isWon")) for n in (yes, no)]
    if sum(won) != 1:                                                 # sin liquidar o devuelta
        return None
    item = {"hit": won[0]}
    for name, key in (("close", "rate"), ("open", "originalRate")):
        odds = [(options[n].get(key) or {}).get("decimal") for n in (yes, no)]
        item[name] = (1 / odds[0]) / (1 / odds[0] + 1 / odds[1]) if all(o and float(o) > 1 for o in odds) else float("nan")
    return item


def bwin_card_lines(payload: dict) -> List[dict]:
    """Líneas de «Total de tarjetas» de bwin: línea, probabilidad sin margen de «más de» (cierre y apertura) y si se dio."""
    out = []
    for line in (payload or {}).get("lines") or []:
        value = pd.to_numeric(line.get("internalOptionValue"), errors="coerce")
        item = _two_way(line, "Más de", "Menos de") if line.get("lineTypeId") == BWIN_CARDS and pd.notna(value) else None
        if item is not None:
            out.append({"line": float(value), **item})
    return out


def bwin_red_line(payload: dict) -> Optional[dict]:
    """«Tarjetas rojas en el partido» de bwin: si hubo roja y la probabilidad sin margen del «sí»; None si no hay línea liquidada."""
    for line in (payload or {}).get("lines") or []:
        item = _two_way(line, "Sí", "No") if line.get("lineTypeId") == BWIN_RED else None
        if item is not None:
            return item
    return None


# ------------------------------------------------------------------ datos
@lru_cache(maxsize=1)
def team_rows() -> pd.DataFrame:
    """Todas las filas de equipo con torneo, árbitro y puntos de tarjeta."""
    from sqlalchemy import text

    from analysis.models import add_card_points
    from db.database import engine_gold

    d = pd.read_sql(text("SELECT f.*, c.competition_name, c.tier AS competition_tier, r.referee_name FROM fact_team_match f "
                         "LEFT JOIN dim_competition c ON c.competition_id = f.competition_id "
                         "LEFT JOIN dim_referee r ON r.referee_id = f.referee_id WHERE f.date_key IS NOT NULL"), engine_gold)
    return add_card_points(d)


@lru_cache(maxsize=1)
def player_rows() -> pd.DataFrame:
    from sqlalchemy import text

    from db.database import engine_gold

    d = pd.read_sql(text("SELECT fp.*, c.tier AS competition_tier, f.extra_time AS extra_time FROM fact_player_match fp "
                         "LEFT JOIN fact_team_match f ON f.match_id = fp.match_id AND f.team_id = fp.team_id "
                         "LEFT JOIN dim_competition c ON c.competition_id = f.competition_id"), engine_gold)
    d = d.loc[:, ~d.columns.duplicated()]
    d["carded"] = ((d["yellow_cards"].fillna(0) + d["red_cards"].fillna(0)) > 0).astype(float)
    official = (d["competition_tier"] <= 3) & (d["minutes_played"] > 0) & (d["extra_time"].fillna(0) != 1)
    d["prior_played"] = prior_counts(d, official, "player_id")
    return d


@lru_cache(maxsize=1)
def _players_index() -> tuple:
    p = player_rows()
    return {k: g for k, g in p.groupby("team_id")}, {k: g for k, g in p.groupby("match_id")}


@lru_cache(maxsize=1)
def referee_rows() -> pd.DataFrame:
    from analysis import referee_store

    return referee_store.local_rows()


def match_table() -> pd.DataFrame:
    """Un partido oficial por fila (vista del local), sin prórroga y con marcador: lo que pasó y cuántos partidos oficiales con
    faltas tenía antes cada equipo."""
    t = team_rows()
    usable = (t["competition_tier"] <= 3) & t["fouls_for"].notna() & (t["stats_missing"].fillna(0) != 1) & (t["extra_time"].fillna(0) != 1)
    t = t.assign(prior=prior_counts(t, usable, "team_id"))
    ok = (t["competition_tier"] <= 3) & (t["extra_time"].fillna(0) != 1) & t["goals_for"].notna()
    home = t[ok & (t["is_home"] == 1)].drop_duplicates("match_id").set_index("match_id")
    away = t[ok & (t["is_home"] == 0)].drop_duplicates("match_id").set_index("match_id")
    m = home.join(away[["prior"]], rsuffix="_away", how="inner").reset_index()
    m["has_stats"] = (m["stats_missing"].fillna(0) != 1) & m["fouls_for"].notna()
    return m.sort_values(["date_key", "match_id"]).reset_index(drop=True)


def production_set() -> set:
    """Partidos donde se corre producción: los dos equipos con 8 partidos antes, o alguno con 15 (para jugadores)."""
    from tools import backtest as bt

    m = bt.eligible_matches(1)
    keep = ((m["prior"] >= TEAM_FLOOR) & (m["prior_away"] >= TEAM_FLOOR)) | (m[["prior", "prior_away"]].max(axis=1) >= PLAYER_FLOOR)
    return set(m.loc[keep, "match_id"].astype(int))


# ------------------------------------------------------------------ un partido: motor nuevo y producción
def _settings(overrides: dict) -> tuple:
    from analysis import discipline_engine as DE
    from analysis import player_discipline as PD

    return deep_merge(DE.config(), overrides.get("teams", {})), deep_merge(PD.config(), overrides.get("players", {}))


def reference_players(players_cfg: dict) -> dict:
    """Mismos minutos, pero cada jugador vale el promedio de su posición: sin tasa propia ni partido de hoy."""
    c = copy.deepcopy(players_cfg)
    for stat in ("fouls", "fouled", "card"):
        c[stat]["prior_strength"] = 1e12
    c["card"].update(base={k: float(np.log(v)) for k, v in c["card"]["rate"].items()}, foul_power=0.0, card_power=0.0, team_power=0.0)
    return c


def new_engine(m: dict, overrides: dict, detail: bool = False) -> dict:
    """Motor nuevo para un partido pasado, solo con lo anterior a su día."""
    from analysis import discipline_engine as DE
    from analysis import loaders
    from analysis import player_discipline as PD

    teams_cfg, players_cfg = _settings(overrides)
    mid, day = int(m["match_id"]), int(m["date_key"])
    date = pd.to_datetime(str(day), format="%Y%m%d")
    samples = [loaders.load_team_sample(int(t), N_NEW, exclude_match_id=mid, before_date=date) for t in (m["team_id"], m["opponent_id"])]
    out = {"match_id": mid, "teams": {}, "players": None, "red": None, "referee": {}}
    if min(len(s) for s in samples) == 0:
        return out
    refs = referee_rows()
    engine = DE.build(*samples, int(m["competition_tier"]), m.get("referee_name"),
                      refs[pd.to_numeric(refs["date_key"], errors="coerce") < day], settings=teams_cfg)
    for family in DE.FAMILIES:
        for period in DE.PERIODS:
            mean = engine.mean(family, period)
            if mean is not None:
                out["teams"][(family, period)] = {"mean": mean, "over": {s: over(engine.pmf(family, period, s)) for s in SCOPES},
                                                  "most": engine.most(family, period)}
    out["red"], out["referee"], out["known"] = engine.red_card(), dict(engine.referee), dict(engine.known)
    by_team, by_match = _players_index()
    now = by_match.get(mid)
    if now is None or not detail:                                    # los jugadores del informe salen del análisis real (`production`)
        return out
    now = now[now["minutes_played"] > 0]
    history = []
    for team, s in zip((m["team_id"], m["opponent_id"]), samples):
        rank = dict(zip(s["match_id"].astype(int), s["rank_recent"]))
        rows = by_team.get(int(team))
        if rows is not None:
            rows = rows[rows["match_id"].isin(rank)]
            history.append(rows.assign(rank_recent=rows["match_id"].map(rank)))
    if now.empty or not history:
        return out
    today = pd.DataFrame({"player_id": now["player_id"], "team_id": now["team_id"], "starter": now["is_starter"].fillna(0) > 0,
                          "position_name": now["position_name"]})
    history = pd.concat(history, ignore_index=True)
    result = PD.build(history, today, engine.player_context(), settings=players_cfg)
    plain = PD.build(history, today, None, settings=reference_players(players_cfg)).table
    table = result.table.merge(plain[["player_id", "team_id", "p_foul_1", "p_foul_2", "p_card", "p_fouled_1", "p_fouled_2"]],
                               on=["player_id", "team_id"], suffixes=("", "_ref"))
    actual = now[["player_id", "team_id", "fouls_committed", "fouls_received", "carded", "prior_played"]]
    table = table.merge(actual, on=["player_id", "team_id"])
    mixes = [result.mixes.get((int(t), int(p))) for t, p in zip(table["team_id"], table["player_id"])]   # para ajustar la tarjeta
    table["card_w"] = [None if x is None else x["card"][0] for x in mixes]
    table["card_e"] = [None if x is None else x["card"][1] / r for x, r in zip(mixes, table["card_risk_p90"])]
    out["players"] = table.drop(columns=["model"]).assign(match_id=mid)
    return out


_REAL_REFEREE_ROWS = None


def wired_players(players: Optional[pd.DataFrame], seen: dict) -> Optional[pd.DataFrame]:
    """Lo que el análisis dio de cada jugador (con la alineación del partido) y, al lado, la fórmula de producción aplicada a
    las faltas recibidas (`*_fair`: el rival justo de ese mercado) y todo lo mismo como se habría visto antes de conocer la
    alineación (`*_early`). `seen`: lo que el análisis le pasó a `players.player_rates` y a `player_discipline.for_match`."""
    from analysis import player_discipline as PD
    from analysis import players as plr

    if players is None or not len(players) or "rates" not in seen:
        return None
    key = ["player_id", "team_id"]
    df, args, kwargs = seen["rates"]
    half_life = args[0] if args else kwargs.get("half_life", 6.0)
    before = {k: v for k, v in kwargs.items() if k in ("team_factors", "doubtful_ids")}       # sin alineación ni bajas deducidas de ella
    swapped = df.assign(fouls_committed=df["fouls_received"])

    def table(t: pd.DataFrame, rates_args: tuple, rates_kwargs: dict) -> pd.DataFrame:
        fair = plr.player_rates(swapped, *rates_args, **{**rates_kwargs, "team_factors": None})
        fair = fair[key + ["p_foul_1", "p_foul_2"]].rename(columns={"p_foul_1": "p_fouled_1_fair", "p_foul_2": "p_fouled_2_fair"})
        return t.reindex(columns=key + WIRED_COLUMNS).merge(fair.drop_duplicates(key), on=key, how="left").drop_duplicates(key)

    early = PD.for_match(plr.player_rates(df, half_life, **before), df, seen.get("context"))
    early = table(early, (half_life,), before).drop(columns="probable_starter")
    return table(players, args, kwargs).merge(early.rename(columns={c: c + EARLY for c in early.columns if c not in key}), on=key, how="left")


def production(m: dict) -> dict:
    """El análisis real de un partido pasado, con el árbitro limitado a sus partidos anteriores. Se anota lo que el análisis
    le pasa al cálculo de jugadores para poder repetirlo sin alineación (`wired_players`)."""
    global _REAL_REFEREE_ROWS
    from analysis import player_discipline as PD
    from analysis import players as plr
    from analysis import referee as rf
    from analysis.pipeline import AnalysisSettings, run_analysis
    from tools import backtest as bt

    if _REAL_REFEREE_ROWS is None:
        _REAL_REFEREE_ROWS = rf._rows
    mid, day = int(m["match_id"]), int(m["date_key"])
    date = pd.to_datetime(str(day), format="%Y%m%d")

    def rows_before():
        rows = _REAL_REFEREE_ROWS()
        return rows[pd.to_numeric(rows["date_key"], errors="coerce") < day]

    seen, real_rates, real_for_match = {}, plr.player_rates, PD.for_match

    def rates(df, *args, **kwargs):
        seen["rates"] = (df, args, kwargs)
        return real_rates(df, *args, **kwargs)

    def for_match(players, players_raw, context=None, settings=None):
        seen["context"] = context
        return real_for_match(players, players_raw, context, settings)

    rf._rows, plr.player_rates, PD.for_match = rows_before, rates, for_match
    row = {"match_id": mid, "error": None, "teams": {}, "red": None, "players": None}
    try:
        res = run_analysis(int(m["team_id"]), int(m["opponent_id"]), "Local", "Visitante",
                           AnalysisSettings(n_matches=N_PRODUCTION, bootstrap_b=0, exclude_match_id=mid, before_date=date,
                                            fetch_odds=False, log_prediction=False),
                           game_json=bt.stored_game_json(mid), strength_fetcher=bt.db_strength_fetcher(date),
                           competition_name=m["competition_name"], is_scheduled=False)
    except Exception as exc:  # noqa: BLE001 — un partido que producción no puede analizar se cuenta y se sigue
        row["error"] = f"{type(exc).__name__}: {exc}"
        return row
    finally:
        rf._rows, plr.player_rates, PD.for_match = _REAL_REFEREE_ROWS, real_rates, real_for_match
    for period in PERIODS:
        for family in PRODUCTION_FAMILIES:
            c = (res.aux.get("counts") or {}).get(period, {}).get(family)
            if c:
                row["teams"][(family, period)] = {
                    "mean": {s: float(c[s]["mean"]) for s in SCOPES}, "over": {s: over(c[s]["pmf"]) for s in SCOPES},
                    "most": {"home": float(c["most"]["1"]), "draw": float(c["most"]["X"]), "away": float(c["most"]["2"])}}
    red = res.aux.get("red_card")
    row["red"] = float(red) if isinstance(red, (int, float)) and np.isfinite(red) else None
    row["players"] = wired_players(res.players, seen)
    return row


def _work(job: tuple) -> list:
    matches, overrides, with_production, detail = job
    return [{"new": new_engine(m, overrides, detail), "old": production(m) if m["match_id"] in with_production else None} for m in matches]


def run(cache: Path, jobs: int = 2, overrides: Optional[dict] = None, limit: int = 0, detail: bool = False) -> dict:
    """Recorre los partidos. Devuelve {"matches", "new": {id: …}, "old": {id: …}}; producción se guarda en `cache`."""
    overrides = overrides or {}
    matches = match_table()
    if limit:
        matches = matches.tail(limit)
    cache.mkdir(parents=True, exist_ok=True)
    store = cache / "wired.pkl"                                       # el análisis real, ya con el modelo de jugadores dentro
    old = pickle.loads(store.read_bytes()) if store.exists() else {}
    wanted = production_set() & set(matches["match_id"].astype(int))
    missing = wanted - set(old)
    columns = ["match_id", "date_key", "team_id", "opponent_id", "competition_tier", "competition_name", "referee_name"]
    records = matches[columns].to_dict("records")
    for r in records:
        r["match_id"] = int(r["match_id"])
    records.sort(key=lambda r: r["match_id"] not in missing)             # primero los que cuestan (producción)
    size = 4
    chunks = [(records[i:i + size], overrides, missing, detail) for i in range(0, len(records), size)]
    new, started, fresh = {}, time.time(), 0

    def take(results: list) -> None:
        nonlocal fresh
        for r in results:
            new[r["new"]["match_id"]] = r["new"]
            if r["old"] is not None:
                old[r["old"]["match_id"]] = r["old"]
                fresh += 1
                if fresh % 20 == 0:                                       # resultados parciales a disco
                    store.write_bytes(pickle.dumps(old))
                    print(f"  producción: {fresh}/{len(missing)} partidos, {time.time() - started:.0f} s", file=sys.stderr, flush=True)

    if jobs <= 1:
        for c in chunks:
            take(_work(c))
    else:
        import multiprocessing as mp

        with mp.get_context("spawn").Pool(jobs) as pool:
            for results in pool.imap_unordered(_work, chunks):
                take(results)
    if fresh:
        store.write_bytes(pickle.dumps(old))
    return {"matches": matches, "new": new, "old": {k: v for k, v in old.items() if k in wanted}}


# ------------------------------------------------------------------ tablas de comparación
def reference_means(matches: pd.DataFrame) -> dict:
    """Referencia simple por partido: promedio por equipo de los partidos oficiales anteriores de esa competición (20 filas o
    más; si no, de todos). {(match_id, familia, periodo): media por equipo}."""
    t = team_rows()
    t = t[(t["competition_tier"] <= 3) & (t["stats_missing"].fillna(0) != 1) & (t["extra_time"].fillna(0) != 1)].sort_values("date_key")
    out = {}
    for family, col in FAMILIES.items():
        for period, suffix in PERIODS.items():
            name = f"{col}{suffix}_for"
            d = t[["date_key", "competition_name", name]].dropna()
            days = d["date_key"].to_numpy()
            total = np.cumsum(d[name].to_numpy(float))
            by_comp = {c: (g["date_key"].to_numpy(), np.cumsum(g[name].to_numpy(float))) for c, g in d.groupby("competition_name")}
            for m in matches.itertuples(index=False):
                n_all = int(np.searchsorted(days, m.date_key, side="left"))
                mean = total[n_all - 1] / n_all if n_all else np.nan
                if m.competition_name in by_comp:
                    cd, ct = by_comp[m.competition_name]
                    n = int(np.searchsorted(cd, m.date_key, side="left"))
                    if n >= 20:
                        mean = ct[n - 1] / n
                out[(int(m.match_id), family, period)] = float(mean)
    return out


def team_frame(result: dict) -> pd.DataFrame:
    """Una fila por partido, familia, periodo y bando (local, visitante, total) con lo que pasó y lo que dijo cada modelo."""
    from analysis.discipline_engine import count_pmf

    matches, ref = result["matches"], reference_means(result["matches"])
    rows = []
    for m in matches.to_dict("records"):
        mid = int(m["match_id"])
        new, old = result["new"].get(mid) or {"teams": {}}, result["old"].get(mid) or {"teams": {}}
        for family, col in FAMILIES.items():
            for period, suffix in PERIODS.items():
                actual = {"home": m.get(f"{col}{suffix}_for"), "away": m.get(f"{col}{suffix}_against")}
                if not m["has_stats"] or any(v is None or not np.isfinite(v) for v in actual.values()):
                    continue
                actual["total"] = actual["home"] + actual["away"]
                n_, o_, r_ = new["teams"].get((family, period)), old["teams"].get((family, period)), ref.get((mid, family, period))
                base = {"match_id": mid, "date_key": int(m["date_key"]), "tier": int(m["competition_tier"]), "family": family,
                        "period": period, "prior": min(m["prior"], m["prior_away"]), "home_id": int(m["team_id"]),
                        "away_id": int(m["opponent_id"])}
                for scope in SCOPES:
                    r_mean = None if r_ is None or not np.isfinite(r_) else r_ * (2.0 if scope == "total" else 1.0)
                    rows.append({**base, "scope": scope, "y": float(actual[scope]),
                                 "mean_new": n_ and n_["mean"][scope], "over_new": n_ and n_["over"][scope],
                                 "mean_old": o_ and o_["mean"][scope], "over_old": o_ and o_["over"][scope],
                                 "mean_ref": r_mean, "over_ref": None if r_mean is None else over(count_pmf(r_mean)),
                                 "most_new": n_ and n_["most"], "most_old": o_ and o_["most"]})
    return pd.DataFrame(rows)


def line_rows(frame: pd.DataFrame, models=("old", "new", "ref"), extra=()) -> pd.DataFrame:
    """Una fila por partido, bando y línea: probabilidad de «más de» de cada modelo y si se dio. Solo filas con todos los
    `models`; los de `extra` se añaden donde existan (vacío donde no)."""
    out = []
    kinds = frame.assign(kind=np.where(frame["scope"] == "total", "total", "team"))
    for (family, period, kind), g in kinds.groupby(["family", "period", "kind"]):
        g = g[np.logical_and.reduce([g[f"over_{k}"].notna() for k in models])]
        if g.empty:
            continue
        for line in lines_for(g["y"]):
            keep = ["match_id", "date_key", "tier", "prior", "scope", "y", "home_id", "away_id"]
            part = g[keep + [f"mean_{k}" for k in (*models, *extra)]].assign(
                family=family, period=period, kind=kind, line=line + 0.5, hit=(g["y"] > line).astype(float))
            for k in (*models, *extra):
                part[f"p_{k}"] = [v[line] if isinstance(v, np.ndarray) else np.nan for v in g[f"over_{k}"]]
            out.append(part)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def most_rows(frame: pd.DataFrame) -> pd.DataFrame:
    """Quién tiene más (local, igual, visitante): Brier y pérdida logarítmica de tres resultados, producción y motor nuevo."""
    g = frame[(frame["scope"] == "home") & frame["most_new"].notna() & frame["most_old"].notna()]
    away = frame[frame["scope"] == "away"].set_index(["match_id", "family", "period"])["y"]
    rows = []
    for r in g.itertuples(index=False):
        other = away.get((r.match_id, r.family, r.period))
        outcome = "home" if r.y > other else "away" if r.y < other else "draw"
        row = {"match_id": r.match_id, "date_key": r.date_key, "tier": r.tier, "prior": r.prior, "family": r.family, "period": r.period}
        for k, most in (("old", r.most_old), ("new", r.most_new)):
            row[f"brier_{k}"] = sum((most[o] - (o == outcome)) ** 2 for o in ("home", "draw", "away"))
            row[f"log_{k}"] = -np.log(max(most[outcome], 1e-6))
        rows.append(row)
    return pd.DataFrame(rows, columns=["match_id", "date_key", "tier", "prior", "family", "period",
                                       "brier_old", "log_old", "brier_new", "log_new"])


def player_frame(result: dict, by_match: Optional[dict] = None) -> pd.DataFrame:
    """Una fila por jugador que jugó el partido: lo que hizo y lo que el análisis decía de él (vacío donde no le da número)."""
    by_match = _players_index()[1] if by_match is None else by_match
    days = result["matches"].set_index("match_id")[["date_key", "competition_tier"]]
    parts = []
    for mid, old in sorted(result["old"].items()):                    # orden fijo: los procesos terminan en orden distinto cada vez
        said, now = (old or {}).get("players"), by_match.get(mid)
        if said is None or now is None:
            continue
        did = now.loc[now["minutes_played"] > 0, ["player_id", "team_id", "fouls_committed", "fouls_received", "carded", "is_starter"]]
        t = did.merge(said, on=["player_id", "team_id"], how="inner")
        t["role"] = np.where(t["is_starter"].fillna(0) > 0, "titular", "suplente")
        parts.append(t.assign(match_id=mid, date_key=int(days.loc[mid, "date_key"]), tier=int(days.loc[mid, "competition_tier"])))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["match_id", "date_key", "role"])


def fit_frame(result: dict) -> pd.DataFrame:
    """Solo para volver a medir los valores típicos (`typical`): una fila por jugador que jugó, con el detalle del modelo de
    jugadores corrido aparte con 40 partidos por equipo. El informe no usa esta tabla."""
    parts = []
    days = result["matches"].set_index("match_id")[["date_key", "competition_tier"]]
    for mid, new in sorted(result["new"].items()):                    # orden fijo: los procesos terminan en orden distinto cada vez
        if new.get("players") is None:
            continue
        t = new["players"]
        old = (result["old"].get(mid) or {}).get("players")
        if old is not None:
            old = old.drop_duplicates(["player_id", "team_id"])[["player_id", "team_id", "apps", "p_foul_1", "p_foul_2", "p_card"]]
            old = old.rename(columns={c: f"{c}_old" for c in ("p_foul_1", "p_foul_2", "p_card")})
            t = t.merge(old, on=["player_id", "team_id"], how="left")
        parts.append(t.assign(date_key=int(days.loc[mid, "date_key"]), tier=int(days.loc[mid, "competition_tier"])))
    d = pd.concat(parts, ignore_index=True)
    for c in ("p_foul_1_old", "p_foul_2_old", "p_card_old", "apps"):
        if c not in d.columns:
            d[c] = np.nan
    return d


def _interval(c: dict) -> str:
    return f"{c['before']:.4f} → {c['after']:.4f} ({c['diff']:+.4f} [{c['low']:+.4f}; {c['high']:+.4f}])"


def team_report(lines: pd.DataFrame, most: pd.DataFrame, label: str, before: str = "old") -> List[str]:
    """Tabla antes → después por familia, periodo y tipo. `before`: «old» (producción) o «ref» (promedio de la competición)."""
    out = [f"### {label}", "",
           "| mercado | partidos | filas | Brier antes → después (dif. [90 %]) | pérdida log. antes → después | error medio antes → después |",
           "|---|---|---|---|---|---|"]
    names = {"team": "por equipo", "total": "total del partido"}
    for (family, period, kind), g in lines.groupby(["family", "period", "kind"], sort=False):
        if g[f"p_{before}"].isna().any():
            continue
        b, ll = (compare(g["match_id"], f(g[f"p_{before}"], g["hit"]), f(g["p_new"], g["hit"])) for f in (brier, log_loss))
        one = g.drop_duplicates(["match_id", "scope"])
        mae = (np.abs(one["y"] - one[f"mean_{before}"]).mean(), np.abs(one["y"] - one["mean_new"]).mean())
        shown = ", ".join(f"{v:g}" for v in sorted(g["line"].unique()))
        out.append(f"| {family} {period} {names[kind]} (líneas {shown}) | {b['matches']} | {b['rows']} | "
                   f"{_interval(b)} | {_interval(ll)} | {mae[0]:.3f} → {mae[1]:.3f} |")
    if before == "old" and len(most):
        for (family, period), g in most.groupby(["family", "period"], sort=False):
            b, ll = compare(g["match_id"], g["brier_old"], g["brier_new"]), compare(g["match_id"], g["log_old"], g["log_new"])
            out.append(f"| {family} {period} quién tiene más | {b['matches']} | {b['rows']} | {_interval(b)} | {_interval(ll)} | |")
    return out + [""]


def player_report(d: pd.DataFrame, label: str, suffix: str = "") -> List[str]:
    """Antes → después por mercado y papel, en las filas a las que el análisis da número. `suffix`: «» con la alineación del
    partido; `EARLY` antes de conocerla."""
    out = [f"### {label}", "",
           "| mercado | grupo | partidos | filas | se dio | decía antes → después | Brier antes → después (dif. [90 %]) | pérdida log. antes → después |",
           "|---|---|---|---|---|---|---|---|"]
    for market, (col, k, after, before) in PLAYER_MARKETS.items():
        if before is None or after + suffix not in d.columns or before + suffix not in d.columns:
            continue
        g = d[d[after + suffix].notna() & d[before + suffix].notna() & d[col].notna()]
        for group, part in (("todos", g), ("titulares", g[g["role"] == "titular"]), ("suplentes", g[g["role"] == "suplente"])):
            if part["match_id"].nunique() < 5:
                continue
            hit = (part[col] >= k).astype(float)
            b, ll = (compare(part["match_id"], f(part[before + suffix], hit), f(part[after + suffix], hit)) for f in (brier, log_loss))
            out.append(f"| {market} | {group} | {b['matches']} | {b['rows']} | {hit.mean():.3f} | {part[before + suffix].mean():.3f} → "
                       f"{part[after + suffix].mean():.3f} | {_interval(b)} | {_interval(ll)} |")
    return out + [""]


def band(p, hit, low: float = 0.70) -> str:
    """Tramo de `low` o más: «filas, dijo, pasó»."""
    p, hit = np.asarray(p, float), np.asarray(hit, float)
    inside = p >= low
    return f"{int(inside.sum())} filas, dijo {p[inside].mean():.3f}, pasó {hit[inside].mean():.3f}" if inside.any() else "0 filas"


def added_minutes(key, minutes, substitute, events) -> float:
    """Minutos que hay que añadirle a cada entrada de suplente para que un minuto suyo valga lo que uno de titular, comparando a
    cada jugador consigo mismo: con el total de cada jugador fijo, solo se mira en qué partidos cayeron sus faltas o tarjetas
    (Poisson condicionada al total del jugador). 0 = un minuto es un minuto."""
    idx = pd.factorize(np.asarray(key))[0]
    t, sub, y = np.asarray(minutes, float), np.asarray(substitute, float), np.asarray(events, float)
    total = np.bincount(idx, weights=y)

    def loss(extra: float) -> float:
        e = t + sub * extra
        return -(float(y @ np.log(e)) - float(total @ np.log(np.bincount(idx, weights=e))))

    return float(minimize_scalar(loss, bounds=(0.0, 60.0), method="bounded", options={"xatol": 1e-3}).x)


def calibration(p, hit, edges=(0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.85, 1.0)) -> str:
    """Lo que dijo el modelo contra lo que pasó, por tramos: «dicho/pasó (casos)»."""
    p, hit = np.asarray(p, float), np.asarray(hit, float)
    cells = []
    for lo, hi in zip(edges, edges[1:]):
        inside = (p >= lo) & (p < hi) if hi < 1 else (p >= lo)
        if inside.sum() >= 20:
            cells.append(f"{p[inside].mean():.2f}/{hit[inside].mean():.2f} ({int(inside.sum())})")
    return "  ".join(cells)


def _market_table(d: pd.DataFrame, title: str) -> List[str]:
    """Tabla de la casa, producción y el motor nuevo sobre las mismas líneas, y cada modelo menos el cierre de la casa."""
    out = [f"### {title}: {len(d)} líneas de {d['match_id'].nunique()} partidos (liquidadas por bwin)", "",
           f"Se dio el «más de» o el «sí» en {d['hit'].mean():.3f}; bwin decía {d['close'].mean():.3f}, "
           f"producción {d['old'].mean():.3f}, el motor nuevo {d['new'].mean():.3f}.", "",
           "| quién | Brier | pérdida log. |", "|---|---|---|"]
    for name, col in (("bwin al cierre", "close"), ("bwin en la apertura", "open"), ("producción", "old"), ("motor nuevo", "new")):
        out.append(f"| {name} | {brier(d[col], d['hit']).mean():.4f} | {log_loss(d[col], d['hit']).mean():.4f} |")
    out.append("")
    for name, col in (("producción", "old"), ("motor nuevo", "new")):
        c = compare(d["match_id"], log_loss(d["close"], d["hit"]), log_loss(d[col], d["hit"]))
        out.append(f"{name} menos bwin al cierre, pérdida log.: {c['diff']:+.4f} [{c['low']:+.4f}; {c['high']:+.4f}]")
    return out + [""]


def bwin_report(result: dict, frame: pd.DataFrame, bwin_path: Path) -> List[str]:
    """Total de tarjetas y «habrá roja» contra los precios de bwin guardados, en los partidos donde hay los dos modelos."""
    if not bwin_path.exists():
        return [f"(sin {bwin_path.name}: no se compara con bwin)", ""]
    conn = sqlite3.connect(f"file:{bwin_path.as_posix()}?mode=ro", uri=True)
    query = "SELECT game_id, payload FROM bwin_lines WHERE sport = 'football' AND n_lines > 0"
    stored = {int(g): json.loads(gzip.decompress(p)) for g, p in conn.execute(query)}
    conn.close()
    total = frame[(frame["family"] == "cards") & (frame["period"] == "ft") & (frame["scope"] == "total")].set_index("match_id")
    cards, reds = [], []
    for mid, payload in stored.items():
        new, old = result["new"].get(mid) or {}, result["old"].get(mid) or {}
        red = bwin_red_line(payload)
        if red is not None and new.get("red") is not None and old.get("red") is not None:
            reds.append({"match_id": mid, "hit": float(red["hit"]), "new": new["red"], "old": old["red"],
                         "close": red["close"], "open": red["open"]})
        if mid not in total.index:
            continue
        r = total.loc[mid]
        if not isinstance(r["over_new"], np.ndarray) or not isinstance(r["over_old"], np.ndarray):
            continue
        for line in bwin_card_lines(payload):
            k = int(np.floor(line["line"]))
            cards.append({"match_id": mid, "hit": float(line["hit"]), "new": r["over_new"][k], "old": r["over_old"][k],
                          "close": line["close"], "open": line["open"]})
    out = []
    for rows, title in ((cards, "Total de tarjetas contra bwin"), (reds, "Roja en el partido contra bwin")):
        d = pd.DataFrame(rows).dropna() if rows else pd.DataFrame()
        out += _market_table(d, title) if len(d) else [f"({title}: ningún partido medido tiene esa línea)", ""]
    return out + ["Son menos de las 200 selecciones que pide el spec: no dice nada sobre ganarle a la casa.", ""]


def report(result: dict, bwin_path: Optional[Path] = None, selection_only: bool = False) -> str:
    """Informe completo. `selection_only`: solo el periodo de elección (para ajustar sin mirar el veredicto)."""
    frame = team_frame(result)
    e8 = frame[frame["prior"] >= TEAM_FLOOR]
    cut = split_date(e8.drop_duplicates("match_id")["date_key"])
    parts = {"VEREDICTO": e8[e8["date_key"] >= cut], "ELECCIÓN": e8[e8["date_key"] < cut], "TODO (recorrido completo)": e8}
    counts = {name: part["match_id"].nunique() for name, part in parts.items()}
    if selection_only:
        parts = {"ELECCIÓN": parts["ELECCIÓN"]}
    errors = sum(1 for v in result["old"].values() if v.get("error"))
    out = [f"# Faltas y tarjetas: motor nuevo contra producción", "",
           f"Partidos oficiales recorridos: {len(result['matches'])}. Con los dos equipos con {TEAM_FLOOR}+ partidos oficiales antes: "
           f"{e8['match_id'].nunique()}. Veredicto desde el {cut} ({counts['VEREDICTO']} partidos); elección antes "
           f"({counts['ELECCIÓN']}). Producción corrió en {len(result['old'])} partidos ({errors} con error).", ""]
    full = {name: (line_rows(part), most_rows(part)) for name, part in parts.items()}
    for name, (lines, most) in full.items():
        out += [f"## Equipos — {name}", ""]
        if lines.empty:
            continue
        out += team_report(lines, most, f"{name}: contra producción, todas las competiciones")
        if name != "TODO (recorrido completo)":
            for label, mask, mmask in (("solo liga", lines["tier"] == 1, most["tier"] == 1),
                                       ("copas y Europa", lines["tier"] > 1, most["tier"] > 1)):
                ft = lines[mask & (lines["period"] == "ft")]
                if ft["match_id"].nunique() >= 10:
                    out += team_report(ft, most[mmask & (most["period"] == "ft")], f"{name}: contra producción, {label}, partido completo")
        if name == "VEREDICTO":
            e15 = lines[(lines["prior"] >= PLAYER_FLOOR) & (lines["period"] == "ft")]
            if e15["match_id"].nunique() >= 10:
                out += team_report(e15, most[(most["prior"] >= PLAYER_FLOOR) & (most["period"] == "ft")],
                                   f"{name}: contra producción, los dos equipos con {PLAYER_FLOOR}+ partidos, partido completo")
        ref_lines = line_rows(parts[name], models=("new", "ref"))
        out += team_report(ref_lines, pd.DataFrame(), f"{name}: contra el promedio de la competición (incluye solo amarillas, "
                           "que producción no calcula)", before="ref")
        team = lines[(lines["kind"] == "team") & (lines["period"] == "ft")]
        for family in PRODUCTION_FAMILIES:
            g = team[team["family"] == family]
            out += [f"Calibración {family} por equipo, dicho/pasó (casos) — nuevo: {calibration(g['p_new'], g['hit'])}",
                    f"Calibración {family} por equipo — producción: {calibration(g['p_old'], g['hit'])}", ""]
    # roja en el partido
    reds = []
    for m in result["matches"].to_dict("records"):
        mid = int(m["match_id"])
        new, old = result["new"].get(mid) or {}, result["old"].get(mid) or {}
        known = m["has_stats"] and pd.notna(m["red_cards_for"]) and pd.notna(m["red_cards_against"])
        if new.get("red") is not None and old.get("red") is not None and known and min(m["prior"], m["prior_away"]) >= TEAM_FLOOR:
            reds.append({"match_id": mid, "date_key": m["date_key"], "new": new["red"], "old": old["red"],
                         "hit": float(m["red_cards_for"] + m["red_cards_against"] > 0)})
    reds = pd.DataFrame(reds, columns=["match_id", "date_key", "hit", "new", "old"])
    out += ["## Roja en el partido (sí/no)", ""]
    for name, part in (("VEREDICTO", reds[reds["date_key"] >= cut]), ("ELECCIÓN", reds[reds["date_key"] < cut])):
        if len(part) >= 10 and name in parts:
            c = compare(part["match_id"], log_loss(part["old"], part["hit"]), log_loss(part["new"], part["hit"]))
            out.append(f"{name}: {len(part)} partidos, hubo roja en {part['hit'].mean():.3f}; producción dijo "
                       f"{part['old'].mean():.3f}, nuevo {part['new'].mean():.3f}; pérdida log. {_interval(c)}")
    out.append("")
    # jugadores: lo que sale del análisis real, en las filas a las que da número
    players = player_frame(result)
    if len(players):
        priced = players[players["p_card"].notna()]
        thin = priced[priced["discipline_played"] < PLAYER_FLOOR]
        out += ["## Jugadores — lo que sale del análisis (mismas filas que ya tenían número)", "",
                f"Filas con número de jugadores que jugaron: {len(priced)} de {priced['match_id'].nunique()} partidos "
                f"({int((priced['role'] == 'titular').sum())} titulares, {int((priced['role'] == 'suplente').sum())} suplentes). "
                f"Con menos de {PLAYER_FLOOR} partidos CON MINUTOS en la muestra: {len(thin)} "
                f"({int((thin['role'] == 'titular').sum())} titulares, {int((thin['role'] == 'suplente').sum())} suplentes): producción "
                f"cuenta los partidos en que estuvo en la lista, haya jugado o no.", ""]
        blocks = [("ELECCIÓN", players[players["date_key"] < cut])]
        if not selection_only:
            blocks += [("MIRADA POSTERIOR (no es un veredicto: ya se leyó)", players[players["date_key"] >= cut]), ("TODO", players)]
        for name, part in blocks:
            for suffix, text in (("", "con la alineación del partido"), (EARLY, "antes de conocer la alineación")):
                out += player_report(part, f"{name}: {text}", suffix)
            for market, (col, k, after, before) in PLAYER_MARKETS.items():
                g = part[part[after].notna() & part[col].notna()]
                if g.empty:
                    continue
                hit = (g[col] >= k).astype(float)
                out.append(f"{name}, {market} — calibración dicho/pasó (casos): {calibration(g[after], hit)} · 70 % o más: {band(g[after], hit)}")
                if before is not None and g[before].notna().any():
                    go = g[g[before].notna()]
                    out.append(f"{name}, {market} — antes: {calibration(go[before], (go[col] >= k).astype(float))}")
            for label, mask in ((f"menos de {PLAYER_FLOOR} partidos con minutos", part["discipline_played"] < PLAYER_FLOOR),
                                (f"{PLAYER_FLOOR} o más partidos con minutos", part["discipline_played"] >= PLAYER_FLOOR),
                                ("solo liga", part["tier"] == 1), ("copas y Europa", part["tier"] > 1)):
                out += player_report(part[mask], f"{name}: {label}, con la alineación del partido")
            out.append("")
    if bwin_path is not None and not selection_only:
        out += ["## Mercado", ""] + bwin_report(result, frame, bwin_path)
    return "\n".join(out)


# ------------------------------------------------------------------ valores típicos
def typical(result: dict) -> str:
    """Vuelve a medir, con los partidos anteriores al veredicto, los valores típicos del archivo de configuración."""
    from analysis import player_discipline as PD
    from analysis.discipline_engine import count_pmf
    from analysis.players import position_label

    frame = team_frame(result)
    e8 = frame[frame["prior"] >= TEAM_FLOOR]
    cut = split_date(e8.drop_duplicates("match_id")["date_key"])
    t = team_rows()
    t = t[(t["date_key"] < cut) & (t["stats_missing"].fillna(0) != 1) & (t["extra_time"].fillna(0) != 1)]
    official = t[t["competition_tier"] <= 3]
    out = [f"# Valores típicos medidos con los partidos anteriores al {cut}", "", "[teams]"]
    for family, col in FAMILIES.items():
        h = official[[f"{col}_ht_for", f"{col}_2h_for"]].dropna()
        home, away = official.loc[official["is_home"] == 1, f"{col}_for"].sum(), official.loc[official["is_home"] == 0, f"{col}_for"].sum()
        levels = {name: level_within_teams(t, col, tier) for name, tier in (("cup", 2), ("international", 3), ("friendly", 4))}
        out.append(f"{family}: first_half = {h.iloc[:, 0].sum() / h.to_numpy().sum():.3f} ({len(h)} filas); "
                   f"home_edge = {np.log(home / away):+.3f}; nivel con los mismos equipos: "
                   + "; ".join(f"{k} = {v[0]:.2f} ({v[1]} equipos, {v[2]} partidos)" for k, v in levels.items()))
    league = official[official["competition_tier"] == 1]
    out.append(f"red.rate = {official['red_cards_for'].mean():.3f}; typical_team_fouls = {official['fouls_for'].mean():.2f}; "
               f"typical_team_yellow (liga) = {league['yellow_cards_for'].mean():.2f}")
    out += ["", "Forma de la distribución en el periodo de elección (pérdida logarítmica del valor real; 1.0 = Poisson):"]
    choice = e8[e8["date_key"] < cut]
    for (family, period), g in choice.groupby(["family", "period"], sort=False):
        g = g[g["mean_new"].notna()]
        for kind, part in (("team", g[g["scope"] != "total"]), ("total", g[g["scope"] == "total"])):
            pairs = list(zip(part["mean_new"], part["y"]))
            scores = {nu: float(np.mean([-np.log(max(count_pmf(m, nu)[int(y)], 1e-12)) for m, y in pairs])) for nu in (1.0, 1.15, 1.3, 1.5)}
            out.append(f"  {family} {period} {kind} ({len(part)} filas): " + "  ".join(f"{nu:g}: {s:.4f}" for nu, s in scores.items()))
    p = player_rows()
    p = p[(p["date_key"] < cut) & (p["competition_tier"] <= 3) & (p["minutes_played"] > 0) & (p["extra_time"].fillna(0) != 1)].copy()
    p["pos"] = p["position_name"].map(position_label).where(lambda s: s.isin(POSITIONS), "other")
    p["minutes"], p["starter"] = p["minutes_played"].clip(upper=90.0), p["is_starter"].fillna(0) > 0
    out += ["", f"[players] ({len(p)} filas de jugador con minutos)"]
    for stat, col in (("fouls", "fouls_committed"), ("fouled", "fouls_received"), ("card", "carded")):
        d = p[p[col].notna()]
        per90 = lambda g: g[col].sum() / g["minutes"].sum() * 90.0  # noqa: E731,B023
        rates = {k: per90(g) for k, g in d[d["starter"]].groupby("pos")}
        known = d[d["pos"] != "other"]
        extra = added_minutes(known["player_id"].astype(str) + "_" + known["team_id"].astype(str), known["minutes"], ~known["starter"], known[col])
        out.append(f"{stat}: substitute_minutes = {extra:.1f} (cada jugador contra sí mismo; suplente/titular por minuto sin separar "
                   f"jugadores: {per90(d[~d['starter']]) / per90(d[d['starter']]):.2f}); rate = {{ "
                   + ", ".join(f"{k} = {rates[k]:.3f}" for k in (*POSITIONS, "other") if k in rates) + " }")
    for role, name in ((True, "starter"), (False, "substitute")):
        d = p[p["starter"] == role]
        deciles = {k: np.round(np.quantile(g["minutes"], np.arange(0.05, 1.0, 0.1))).astype(int).tolist()
                   for k, g in d.groupby("pos") if len(g) >= 100}
        out.append(f"minutes.{name} = {{ " + ", ".join(f"{k} = {v}" for k, v in deciles.items()) + " }")
    players = fit_frame(result)
    fit = players[(players["date_key"] < cut) & (players["prior_played"] >= SELECTION_FLOOR) & (players["played"] >= SELECTION_FLOOR)
                  & players["card_w"].notna()]
    c = PD.config()
    pos = fit["position"].where(fit["position"].isin(POSITIONS), "other").to_numpy()
    X = np.log(np.column_stack([fit["foul_ratio"], fit["card_ratio"], fit["team_cards_ratio"]]).astype(float))
    exposure = [e for e in fit["card_e"]]
    best = fit_card(pos, X, list(fit["card_w"]), exposure, fit["carded"].to_numpy(float))
    out += ["", f"[players.card] ajustado con {len(fit)} filas de {fit['match_id'].nunique()} partidos (pérdida log. {best['loss']:.5f}; "
            f"con lo que hay hoy en el archivo: {log_loss(fit['p_card'], fit['carded']).mean():.5f}; "
            f"promedio de la posición: {log_loss(fit['p_card_ref'], fit['carded']).mean():.5f})",
            "base = { " + ", ".join(f"{k} = {best['base'][k]:.3f}" for k in (*POSITIONS, "other") if k in best["base"]) + " }",
            f"foul_power = {best['powers'][0]:.2f}", f"card_power = {best['powers'][1]:.2f}", f"team_power = {best['powers'][2]:.2f}",
            f"(tasa de tarjeta por posición que usa hoy el archivo: {c['card']['rate']})"]
    return "\n".join(out)


def prediction_tables(frame: pd.DataFrame, players: pd.DataFrame, cut: int) -> tuple:
    """Tablas para recalcular las métricas por fuera. Equipos: una fila por partido, bando y línea, con las líneas del
    informe (las de cada parte: elección o veredicto). Jugadores: una fila por jugador que jugó y mercado, con lo que el
    análisis decía (`p_new`), lo de antes (`p_old`) y lo mismo antes de conocer la alineación; vacío donde no se le da número."""
    parts = []
    for name, part in (("eleccion", frame[frame["date_key"] < cut]), ("veredicto", frame[frame["date_key"] >= cut])):
        lines = line_rows(part, models=("new", "ref"), extra=("old",))
        if len(lines):
            parts.append(lines.assign(part=name))
    teams = pd.concat(parts, ignore_index=True)
    teams["team_id"] = np.where(teams["scope"] == "home", teams["home_id"], np.where(teams["scope"] == "away", teams["away_id"], np.nan))
    teams = teams[["part", "match_id", "date_key", "tier", "team_id", "family", "period", "scope", "line", "p_old", "mean_old",
                   "p_new", "mean_new", "p_ref", "mean_ref", "y", "hit", "prior"]]
    rows = []
    get = lambda name: players[name] if name is not None and name in players.columns else np.nan  # noqa: E731
    for market, (col, k, after, before) in PLAYER_MARKETS.items():
        model = get("fouled_model") if col == "fouls_received" else get("card_model") if col == "carded" else "fórmula de producción"
        keep = ["match_id", "date_key", "tier", "team_id", "player_id", "role", "apps", "expected_minutes"]
        rows.append(players[keep].assign(
            part=np.where(players["date_key"] < cut, "eleccion", "posterior"), stat=market, line=k - 0.5, model=model,
            played=get("discipline_played"), p_old=get(before), p_new=get(after), p_old_early=get(before and before + EARLY),
            p_new_early=get(after + EARLY), y=players[col], hit=(players[col] >= k).astype(float).where(players[col].notna())))
    return teams, pd.concat(rows, ignore_index=True)


def save_predictions(result: dict, folder: Path) -> None:
    """Escribe las dos tablas (`discipline_teams.csv`, `discipline_players.csv`) de los partidos con los dos equipos con 8+ antes."""
    folder.mkdir(parents=True, exist_ok=True)
    frame = team_frame(result)
    e8 = frame[frame["prior"] >= TEAM_FLOOR]
    teams, players = prediction_tables(e8, player_frame(result), split_date(e8.drop_duplicates("match_id")["date_key"]))
    teams.to_csv(folder / "discipline_teams.csv", index=False, lineterminator="\n")
    players.to_csv(folder / "discipline_players.csv", index=False, lineterminator="\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, default=Path(tempfile.gettempdir()) / "discipline_check",
                        help="carpeta donde se guarda producción por partido")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--out", type=Path, default=None, help="carpeta para las tablas de predicciones (CSV) y el informe")
    parser.add_argument("--typical", action="store_true", help="medir los valores típicos en vez de comparar")
    parser.add_argument("--set", action="append", default=[], metavar="clave=valor",
                        help="cambiar un parámetro, p. ej. teams.fouls.ridge=50")
    parser.add_argument("--limit", type=int, default=0, help="solo los últimos N partidos (prueba rápida)")
    parser.add_argument("--selection-only", action="store_true", help="mostrar solo el periodo de elección (no mira el veredicto)")
    args = parser.parse_args(argv)
    from db import database

    if database.TRACKING_IS_EXTERNAL:
        print("Esta herramienta no debe correr contra la base externa: define FOOTBALL_TRACKING_LOCAL=1.", file=sys.stderr)
        return 2
    result = run(args.cache, args.jobs, parse_overrides(args.set), args.limit, detail=args.typical)
    text = typical(result) if args.typical else report(result, Path(database.DATA_DIR) / "bwin_history.db", args.selection_only)
    print(text)
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        name = "discipline_typical.md" if args.typical else "discipline_report.md"
        (args.out / name).write_text(text + "\n", encoding="utf-8", newline="\n")
        if not args.typical and not args.selection_only:
            save_predictions(result, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
