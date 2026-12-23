# tools/nba_player_check.py
"""Motor de jugadores NBA (`sports/basketball/player_engine.py`) contra el modelo de hoy, en partidos ya descargados.

Uso:  python tools/nba_player_check.py --data <carpeta con gold.db, y si están silver.db y odds.db>
          [--cut "2026-12-11 00:30"] [--jobs 4] [--cache <carpeta>] [--scenario strict|absences|lineup] [--out tabla.csv]
          [--max-games 40] [--limit 0] [--typical] [--only-selection] [--params <otro archivo de parámetros>]

Cada partido con 15 partidos previos de los dos equipos se predice dos veces, solo con partidos de días anteriores y sin
llamar a internet: con el código real de producción (`sports.dossier.players` y `player_props`) y con el motor nuevo, en
las MISMAS líneas (la de la casa donde `odds.db` la tiene; si no, la línea central del modelo de hoy y sus dos vecinas).
Imprime log loss y Brier de "más de" por mercado (menos es mejor), la diferencia con intervalo 90 % por remuestreo de
partidos enteros, la comparación con la media de la temporada, lo que cada modelo promete en "más de" contra lo que pasa,
y el error de minutos, antes y después de la fecha de corte; todo también para los jugadores de 20 minutos o más y para
los titulares de 28 o más. Aparte mide los escalones "N o más" que vende la casa (los de `[ladder]` del archivo de
parámetros): en los que el motor o el modelo de hoy dicen entre 55 % y 97 %, log loss de los dos y lo que prometen
contra lo que pasa por tramo. Escenarios: `strict` (nada
del partido: la comparación principal), `absences` (se le dicen al motor las bajas de la tabla `availability` de Silver) y
`lineup` (se le dice exactamente quién jugó). Los dos últimos usan datos que aquí se conocieron después del partido: son
techos de lo que da confirmar las bajas o la alineación, no una medida de uso real.
`--typical` imprime los valores típicos que van en `config/sports/nba_players.toml`, medidos antes del corte, y el día
del último partido que entró (`typical_cut`). `--params` mide con otro archivo de parámetros: sirve para repetir una
medición con los valores típicos con los que se hizo, aunque los del repositorio se hayan vuelto a medir después.
La parte lenta es producción (unos 3 s por partido); con `--cache` se guarda y la segunda corrida tarda segundos.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import pickle
import sqlite3
import sys
import types
import warnings
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import poisson

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
warnings.filterwarnings("ignore")

from sports.basketball import player_engine as pe  # noqa: E402
from sports.basketball import player_math as pm  # noqa: E402

# familia de la casa -> (mercado del motor, columnas de Gold que se suman para saber qué pasó)
FAMILIES = {"player_rebounds": ("reb", ("reb",)), "player_assists": ("ast", ("ast",)), "player_threes": ("fg3m", ("fg3m",)),
            "player_points": ("pts", ("pts",)), "player_pra": ("pra", ("pts", "reb", "ast")),
            "player_pr": ("pr", ("pts", "reb")), "player_pa": ("pa", ("pts", "ast")), "player_ra": ("ra", ("reb", "ast"))}
PRIORITY = ("reb", "ast", "fg3m")
DEFAULT_CUT = "2026-12-11 00:30"
RESAMPLES = 4000
CLIP = 1e-4
NODE_COUNT = 20
BET_ZONE = (0.62, 0.77)                         # cuotas 1.30 a 1.60: donde apuesta el usuario
HIGH_ZONE = (0.70, 1.01)                        # "70 % o más": el umbral del usuario
BANDS = ((0.55, 0.70), (0.70, 0.80), (0.80, 0.90), (0.90, 0.97))   # tramos de los escalones "N o más"
REGULAR_MINUTES = 20.0                          # minutos esperados (modelo de hoy) desde los que suele haber línea
STARTER_MINUTES = 28.0                          # titular con estos minutos: lo que la app puede marcar como candidata
CACHE_VERSION = 2                               # cambia cuando cambian las filas guardadas de producción
NAMES = pe.STAT_NAMES
POOLS = (("rebotes, asistencias y triples", PRIORITY), ("puntos y combinadas", ("pts", "pra", "pr", "pa", "ra")))


def local_day(ts: pd.Series) -> pd.Series:
    return (pd.to_datetime(ts) - pd.Timedelta(hours=pe.LOCAL_OFFSET_HOURS)).dt.normalize()


def _read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def load_tables(data_dir) -> dict:
    """Gold (obligatorio) y, si están, posiciones y nombres de Silver y líneas de jugador de `odds.db`. Solo lectura."""
    folder = Path(data_dir)
    with _read_only(folder / "gold.db") as gold:
        tg = pd.read_sql("select * from team_game", gold, parse_dates=["start_utc"])
        pg = pd.read_sql("select * from player_game", gold, parse_dates=["start_utc"])
    tg["day"], pg["day"] = local_day(tg["start_utc"]), local_day(pg["start_utc"])
    positions, names, house, out_list = {}, {}, pd.DataFrame(), {}
    if (folder / "silver.db").exists():
        with _read_only(folder / "silver.db") as silver:
            seen = pd.read_sql("select player_id, formation, count(*) n from player_stat where formation is not null "
                               "group by 1, 2", silver)
            names = pd.read_sql("select team_id, name from team", silver).set_index("team_id")["name"].to_dict()
            if silver.execute("select count(*) from sqlite_master where name = 'availability'").fetchone()[0]:
                listed = pd.read_sql("select game_id, player_id from availability", silver)
                out_list = {int(g): set(rows["player_id"].astype(int)) for g, rows in listed.groupby("game_id")}
        seen = seen.sort_values("n").drop_duplicates("player_id", keep="last")
        positions = dict(zip(seen["player_id"].astype(int), seen["formation"].astype(str)))
    if (folder / "odds.db").exists():
        with _read_only(folder / "odds.db") as odds:
            house = pd.read_sql("select * from odds_snapshot where family like 'player%' and scope = 'game' "
                                "and side = 'over'", odds)
        house = house[house["fetched_at"] == house.groupby("game_id")["fetched_at"].transform("max")]
        house = house.drop_duplicates(["game_id", "participant", "family"])
    return dict(tg=tg, pg=pg, positions=positions, names=names, house=house, out_list=out_list)


def eligible_games(tg: pd.DataFrame, min_games: int) -> pd.DataFrame:
    """Partidos del modelo en que los dos equipos ya tenían `min_games` partidos jugados."""
    t = tg[tg["in_model"] == 1].sort_values(["start_utc", "game_id"]).copy()
    t["before"] = t.groupby("team_id").cumcount()
    games = t.groupby("game_id").agg(start_utc=("start_utc", "first"), day=("day", "first"), least=("before", "min"))
    home = t[t["is_home"] == 1].set_index("game_id")[["team_id", "opp_id"]]
    games = games.join(home.rename(columns={"team_id": "home_id", "opp_id": "away_id"}), how="inner")
    games = games[games["least"] >= int(min_games)].reset_index().sort_values(["start_utc", "game_id"])
    return games[["game_id", "start_utc", "day", "home_id", "away_id"]].reset_index(drop=True)


def central_line(mean: float, normal: bool) -> float:
    """Línea de medio punto en que el modelo de hoy queda más cerca del 50 %: la que pondría una casa."""
    if normal:
        return float(np.floor(mean)) + 0.5
    k = np.arange(0, 80)
    return float(k[np.argmin(np.abs(poisson.sf(k, mean) - 0.5))]) + 0.5


def median_line(values) -> float:
    """Sin proyección de hoy: la línea de medio punto más cercana a la mediana de sus últimos valores."""
    v = np.asarray(values, float)
    k = np.arange(0, int(v.max()) + 2)
    return float(k[np.argmin(np.abs(np.array([(v > x + 0.5).mean() for x in k]) - 0.5))]) + 0.5


def production_rows(game, tg_prev: pd.DataFrame, pg_prev: pd.DataFrame, actual: pd.DataFrame, names: dict,
                    house: pd.DataFrame, ladder: dict | None = None) -> list:
    """El modelo de hoy, llamado de verdad, sobre datos de días anteriores. Una fila por jugador que jugó, mercado y línea:
    las líneas alrededor de su centro (o la de la casa) y, aparte (`kind` = "ladder"), los escalones "N o más" de `ladder`."""
    import sports.dossier as dossier
    from core.names import Match, resolve
    from sports.config import load_sport

    cfg = load_sport("nba")
    normal = set(cfg.raw["dossier"]["normal_props"])
    saved, dossier._hits = dossier._hits, (lambda *a, **k: {})      # columnas descriptivas del dossier; no son del modelo
    try:
        plist = []
        for team in (int(game.home_id), int(game.away_id)):
            plist += [{**p, "team_id": team} for p in dossier.players(cfg, pg_prev, tg_prev, team, names.get(team, str(team)))]
        ids = {(p["team"], p["name"]): p for p in plist}
        offered = {}
        own = house[house["game_id"] == game.game_id] if len(house) else house
        if len(own):
            found = resolve([str(x) for x in own["participant"].unique()],
                            [dict(id=int(p["player_id"]), name=p["name"]) for p in plist])
            for r in own.itertuples(index=False):
                match = found.get(r.participant)
                if match is not None and match.ok:
                    offered[(match.player_id, r.family)] = float(r.line)
        around, rungs = [], []                                      # (jugador, familia, línea, tipo, escalón)
        for p in plist:
            pid = p["player_id"]
            if pid not in actual.index:
                continue                                            # no jugó: la apuesta se anula
            past = pg_prev[(pg_prev["player_id"] == pid) & (pg_prev["team_id"] == p["team_id"]) & (pg_prev["in_model"] == 1)
                           & (pg_prev["seconds"] > 0)].sort_values("start_utc")
            for family, (stat, columns) in FAMILIES.items():
                parts = [p["stats"].get(c) for c in columns]
                if any(s is None or s.get("proj") is None for s in parts):
                    if past.empty:
                        continue
                    centre = median_line(past[list(columns)].sum(axis=1).tail(15))
                else:
                    centre = central_line(sum(s["proj"] for s in parts), family in normal)
                lines = [(centre - 1, "lo"), (centre, "mid"), (centre + 1, "hi")]
                if (pid, family) in offered:
                    lines = [(offered[(pid, family)], "house")] + [x for x in lines if x[0] != offered[(pid, family)]]
                around += [(p, family, float(line), kind, None) for line, kind in lines if line >= 0.5]
                rungs += [(p, family, float(n) - 0.5, "ladder", int(n)) for n in (ladder or {}).get(stat, ())]

        def ask(lines: list) -> list:
            """Una llamada al modelo de hoy con esas líneas; cada una va como un participante aparte para que la evalúe."""
            if not lines:
                return []
            who, markets, tags = {}, [], {}
            for p, family, line, kind, rung in lines:
                label = f"{p['player_id']}|{family}|{line}"
                who[label] = Match(house_name=label, player_id=p["player_id"], player_name=p["name"])
                tags[(p["player_id"], family, line)] = (kind, rung)
                markets.append(dict(family=family, scope="game", participant=label, side="over", line=line, is_main=True,
                                    fair=0.5, best_odds=1.9, best_house="x"))
            odds = types.SimpleNamespace(status="ok", markets=pd.DataFrame(markets))
            out = []
            for r in dossier.player_props(cfg, odds, plist, pg_prev, tg_prev, who):
                p = ids[(r["team"], r["name"])]
                pid = p["player_id"]
                stat, columns = FAMILIES[r["family"]]
                kind, rung = tags[(pid, r["family"], r["line"])]
                y = float(actual.loc[pid, list(columns)].sum())
                out.append(dict(game_id=int(game.game_id), start_utc=game.start_utc, team_id=p["team_id"], player_id=pid,
                                stat=stat, family=r["family"], line=float(r["line"]), kind=kind, rung=rung, y=y,
                                over=float(y > r["line"]), p_prod=r["model"], mean_prod=r["proj"], games_prod=r["n"],
                                discarded=r["discarded"], p_simple=r["p_simple"], min_prod=r["exp_minutes"],
                                starter=bool(r["starter"]), min_real=float(actual.loc[pid, "seconds"]) / 60.0))
            return out

        return ask(around) + ask(rungs)
    finally:
        dossier._hits = saved


def scenario_inputs(scenario: str, game, actual: pd.DataFrame, out_list: dict) -> tuple:
    """Qué se le cuenta al motor sobre quién juega: (bajas, lista de quién juega por equipo). `strict`: nada."""
    if scenario == "strict":
        return frozenset(), None
    if scenario == "absences":                                      # la lista de bajas guardada para ese partido
        return frozenset(out_list.get(int(game.game_id), ())), None
    if scenario == "lineup":                                        # exactamente quién jugó: el techo
        return frozenset(), {int(team): frozenset(int(p) for p in actual.index[actual["team_id"] == team])
                             for team in (game.home_id, game.away_id)}
    raise ValueError(f"escenario desconocido: {scenario}")


def engine_rows(rows: list, game, tg_prev: pd.DataFrame, pg_prev: pd.DataFrame, positions: dict, params: pe.PlayerParams,
                absent=frozenset(), playing=None) -> list:
    """Añade a cada fila lo que dice el motor nuevo en esa misma línea, y la referencia trivial (media de la posición)."""
    pair = [int(game.home_id), int(game.away_id)]
    ctx = pe.default_context(tg_prev, pair[0], pair[1], game.start_utc, game_id=int(game.game_id), absent=absent,
                             playing=playing, max_games=params.max_games)
    projected = {p.player_id: p for p in pe.project_game(pg_prev, tg_prev, ctx, params, positions)}
    out = []
    for row in rows:
        p = projected.get(row["player_id"])
        s = p.stats[row["stat"]] if p else None
        new = dict(p_new=None, mean_new=None, min_new=None, games_new=None, model_new=None, p_pos=None)
        if p is not None:
            new.update(p_new=s.prob_over(row["line"]), mean_new=s.mean, min_new=p.minutes, games_new=p.games, model_new=s.model)
            if p.status == "ok" and row["stat"] in PRIORITY:
                prior = params.priors.get(p.position or "all", params.priors["all"])
                rate = prior["fg3a"] * prior["fg3_pct"] if row["stat"] == "fg3m" else prior[row["stat"]]
                new["p_pos"] = float(poisson.sf(np.floor(row["line"]), rate * p.minutes))
        out.append({**row, **new})
    return out


def _stamp(folder: Path, ladder: dict | None = None) -> str:
    parts = [f"v{CACHE_VERSION}", repr(sorted((ladder or {}).items()))]
    for name in ("gold.db", "odds.db"):
        if (folder / name).exists():
            info = (folder / name).stat()
            parts.append(f"{name}:{info.st_size}:{int(info.st_mtime)}")
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def _shard(job: tuple) -> list:
    data_dir, game_ids, cache, scenario, params = job
    tables = load_tables(data_dir)
    tg, pg = tables["tg"], tables["pg"]
    games = eligible_games(tg, params.min_games)
    games = games[games["game_id"].isin(game_ids)]
    stamp = _stamp(Path(data_dir), params.ladder)
    out = []
    for game in games.itertuples(index=False):
        tg_prev = tg[tg["day"] < game.day]
        pg_prev = pg[(pg["day"] < game.day) & pg["team_id"].isin([game.home_id, game.away_id])]
        actual = pg[(pg["game_id"] == game.game_id) & (pg["seconds"] > 0)].set_index("player_id")
        saved = Path(cache) / f"prod_{stamp}_{int(game.game_id)}.pkl" if cache else None
        if saved is not None and saved.exists():
            rows = pickle.loads(saved.read_bytes())
        else:
            rows = production_rows(game, tg_prev, pg_prev, actual, tables["names"], tables["house"], params.ladder)
            if saved is not None:
                saved.write_bytes(pickle.dumps(rows))
        absent, playing = scenario_inputs(scenario, game, actual, tables["out_list"])
        out.extend(engine_rows(rows, game, tg_prev, pg_prev, tables["positions"], params, absent, playing))
    return out


def run(data_dir, jobs: int = 4, cache=None, scenario: str = "strict", params: pe.PlayerParams | None = None,
        limit: int = 0) -> pd.DataFrame:
    """Recorre los partidos elegibles en orden y devuelve la tabla de predicciones de los dos modelos."""
    params = params or pe.load_params()
    if cache:
        Path(cache).mkdir(parents=True, exist_ok=True)
    ids = eligible_games(load_tables(data_dir)["tg"], params.min_games)["game_id"].tolist()
    ids = ids[-int(limit):] if limit else ids
    jobs = max(1, min(int(jobs), len(ids) or 1))
    work = [(str(data_dir), ids[i::jobs], cache, scenario, params) for i in range(jobs)]
    if jobs == 1:
        parts = [_shard(work[0])]
    else:
        with Pool(jobs) as pool:
            parts = pool.map(_shard, work)
    rows = pd.DataFrame([r for part in parts for r in part])
    return rows.sort_values(["start_utc", "game_id", "player_id", "stat", "line"]).reset_index(drop=True)


def _clip(p) -> np.ndarray:
    return np.clip(np.asarray(p, float), CLIP, 1.0 - CLIP)


def log_loss(p, y) -> np.ndarray:
    p, y = _clip(p), np.asarray(y, float)
    return -(y * np.log(p) + (1.0 - y) * np.log(1.0 - p))


def brier(p, y) -> np.ndarray:
    return (np.asarray(p, float) - np.asarray(y, float)) ** 2


def _game_bootstrap(diff: np.ndarray, games: np.ndarray, seed: int, resamples: int) -> tuple:
    """Media de `diff` e intervalo 90 % remuestreando partidos enteros (cociente de sumas): las filas de un partido van juntas."""
    by = pd.DataFrame({"d": diff, "g": games}).groupby("g")["d"].agg(["sum", "count"])
    s, c = by["sum"].to_numpy(), by["count"].to_numpy()
    pick = np.random.default_rng(seed).integers(0, len(s), (int(resamples), len(s)))
    draws = s[pick].sum(axis=1) / c[pick].sum(axis=1)
    return float(s.sum() / c.sum()), float(np.quantile(draws, 0.05)), float(np.quantile(draws, 0.95))


def compare(rows: pd.DataFrame, new: str = "p_new", old: str = "p_prod", seed: int = 7, resamples: int = RESAMPLES) -> dict:
    """Log loss y Brier de los dos modelos en las filas donde ambos dan probabilidad, y la diferencia (nuevo − de hoy)."""
    d = rows[rows[new].notna() & rows[old].notna()]
    if d.empty:
        return dict(n=0, games=0)
    y, games = d["over"].to_numpy(float), d["game_id"].to_numpy()
    out = dict(n=int(len(d)), games=int(d["game_id"].nunique()))
    for name, score in (("ll", log_loss), ("br", brier)):
        a, b = score(d[new].to_numpy(float), y), score(d[old].to_numpy(float), y)
        diff, low, high = _game_bootstrap(a - b, games, seed, resamples)
        out.update({f"{name}_old": float(b.mean()), f"{name}_new": float(a.mean()), f"{name}_diff": diff,
                    f"{name}_lo": low, f"{name}_hi": high})
    return out


def calibration(p, y, edges=(0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0001)) -> pd.DataFrame:
    """Lo que dice el modelo contra lo que pasa, por tramos de probabilidad."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    where = np.digitize(p, edges) - 1
    rows = [(f"{edges[i]:.1f}-{min(edges[i + 1], 1.0):.1f}", int((where == i).sum()), float(p[where == i].mean()),
             float(y[where == i].mean())) for i in range(len(edges) - 1) if (where == i).any()]
    return pd.DataFrame(rows, columns=["tramo", "n", "dice", "pasa"])


def side_gap(rows: pd.DataFrame, column: str, side: str = "over", low: float = BET_ZONE[0], high: float = BET_ZONE[1],
             seed: int = 7, resamples: int = RESAMPLES) -> dict:
    """Lo que dice el modelo menos lo que pasa (positivo: promete de más) en UN lado, "over" (más de) o "under" (menos
    de), en las filas donde a ese lado le da entre `low` y `high`; con intervalo 90 % remuestreando partidos enteros."""
    d = rows[rows[column].notna()]
    p, y = d[column].to_numpy(float), d["over"].to_numpy(float)
    says, won = (p, y) if side == "over" else (1.0 - p, 1.0 - y)
    inside = (says >= low) & (says < high)
    if not inside.any():
        return dict(n=0)
    gap, lo, hi = _game_bootstrap((says - won)[inside], d["game_id"].to_numpy()[inside], seed, resamples)
    return dict(n=int(inside.sum()), says=float(says[inside].mean()), happens=float(won[inside].mean()), gap=gap, lo=lo, hi=hi)


def band_table(rows: pd.DataFrame, column: str, bands=BANDS) -> list:
    """`side_gap` de "más de" por tramo de lo que dice el modelo."""
    return [dict(band=f"{low * 100:.0f}-{high * 100:.0f} %", **side_gap(rows, column, "over", low, high)) for low, high in bands]


def populations(rows: pd.DataFrame) -> list:
    """[(nombre, filas)]: todos; los de 20 minutos esperados o más; y los titulares con 28 o más, que son los que la app
    puede marcar como candidata. Minutos y titularidad, los del modelo de hoy: la misma gente para los dos modelos."""
    regular = rows[rows["min_prod"] >= REGULAR_MINUTES]
    starters = rows[(rows["min_prod"] >= STARTER_MINUTES) & rows["starter"].astype(bool)] if "starter" in rows else rows.iloc[0:0]
    return [("todos", rows), ("20 minutos o más", regular), ("titulares con 28 minutos o más", starters)]


def ladder_rungs(rows: pd.DataFrame) -> pd.DataFrame:
    """Escalones "N o más" en que los dos modelos dan probabilidad y el motor O el de hoy dicen entre 55 % y 97 %."""
    d = rows[(rows["kind"] == "ladder") & rows["p_new"].notna() & rows["p_prod"].notna()]
    low, high = BANDS[0][0], BANDS[-1][1]
    return d[((d["p_new"] >= low) & (d["p_new"] < high)) | ((d["p_prod"] >= low) & (d["p_prod"] < high))]


def ladder_summary(rows: pd.DataFrame) -> list:
    """Por población: `compare` de los dos modelos en esos escalones y, por tramo, lo que promete cada uno y lo que pasa."""
    rungs = ladder_rungs(rows)
    out = []
    for name, part in populations(rungs):
        c = compare(part)
        if c["n"]:
            out.append(dict(label=name, **c, bands={column: band_table(part, column) for column in ("p_prod", "p_new")}))
    return out


def against_average(rows: pd.DataFrame) -> list:
    """El motor y el modelo de hoy contra la media de la temporada del jugador (la referencia simple del dossier), en las
    filas donde los tres dan probabilidad; por población y por grupo de mercados."""
    d = rows[rows["p_new"].notna() & rows["p_prod"].notna() & rows["p_simple"].notna()]
    out = []
    for name, part in populations(d):
        for group, stats in list(POOLS) + [("los ocho", tuple(NAMES))]:
            g = part[part["stat"].isin(stats)]
            if len(g):
                out.append(dict(label=f"{name}: {group}", new=compare(g, "p_new", "p_simple"), old=compare(g, "p_prod", "p_simple")))
    return out


def overs(rows: pd.DataFrame, side: str = "over") -> list:
    """Lo que promete cada modelo en un lado contra lo que pasa, en la zona de apuesta y de 70 % en adelante; por
    población y grupo de mercados, en las filas donde los dos dan probabilidad."""
    both = rows[rows["p_new"].notna() & rows["p_prod"].notna()]
    out = []
    for name, part in populations(both):
        for group, stats in list(POOLS) + [("los ocho", tuple(NAMES))]:
            g = part[part["stat"].isin(stats)]
            for zone, (low, high) in ((f"{BET_ZONE[0]:.0%}-{BET_ZONE[1]:.0%}", BET_ZONE), ("70 % o más", HIGH_ZONE)):
                out.append(dict(label=f"{name}: {group}, {zone}", old=side_gap(g, "p_prod", side, low, high),
                                new=side_gap(g, "p_new", side, low, high)))
    return out


def cuts(rows: pd.DataFrame) -> list:
    """Cortes de lectura, no usados para elegir: jugadores con 20 minutos esperados o más según el modelo de hoy (los
    que suelen tener línea), los de menos, y todos; por mercado y juntando mercados. Cada uno es un `compare` con etiqueta."""
    both = rows[rows["p_new"].notna() & rows["p_prod"].notna()]
    out = []
    for group, part, single in (("20 minutos o más", both[both["min_prod"] >= REGULAR_MINUTES], True),
                                ("menos de 20 minutos", both[both["min_prod"] < REGULAR_MINUTES], True),
                                ("todos", both, False)):
        pieces = [(s, (s,)) for s in PRIORITY + ("pts",)] if single else []
        for name, stats in pieces + list(POOLS) + [("los ocho", tuple(NAMES))]:
            c = compare(part[part["stat"].isin(stats)])
            if c["n"]:
                out.append(dict(label=f"{group}: {NAMES.get(name, name)}", **c))
    return out


def minutes_history(tg: pd.DataFrame, pg: pd.DataFrame, params: pe.PlayerParams) -> pd.DataFrame:
    """Por jugador y partido con `min_games` partidos previos en su equipo: minutos esperados antes del partido y reales."""
    t = tg[tg["in_model"] == 1]
    p = pg[(pg["in_model"] == 1) & (pg["seconds"] > 0)].merge(t[["game_id", "team_id", "minutes"]], on=["game_id", "team_id"])
    p = p.sort_values(["start_utc", "game_id"])
    p["real"] = p["seconds"] / 60.0
    p["m48"] = p["real"] * pe.REGULATION / p["minutes"].fillna(pe.REGULATION)
    out = []
    for _, g in p.groupby(["player_id", "team_id"], sort=False):
        m48 = g["m48"].to_numpy()
        for i in range(params.min_games, len(g)):
            past = m48[max(0, i - params.max_games):i]
            out.append((g["start_utc"].iloc[i], pm.expected_minutes(past, params.half_life, params.recent_weight),
                        g["real"].iloc[i]))
    return pd.DataFrame(out, columns=["start_utc", "expected", "real"])


def typical_values(tg: pd.DataFrame, pg: pd.DataFrame, positions: dict, params: pe.PlayerParams, cut) -> dict:
    """Valores típicos medidos solo con partidos anteriores a `cut`: tasas por minuto de cada posición, acierto de triples
    de la liga y escenarios de minutos por tramo."""
    cut = pd.Timestamp(cut)
    p = pg[(pg["in_model"] == 1) & (pg["seconds"] > 0) & (pg["start_utc"] < cut)].copy()
    p["position"] = p["player_id"].map(positions)
    p["fg2m"] = p["fgm"] - p["fg3m"]

    def rates(g: pd.DataFrame) -> dict:
        minutes = g["seconds"].sum() / 60.0
        return {**{s: float(g[s].sum() / minutes) for s in ("reb", "ast", "fg3a", "fg2m", "ftm")}, "rows": int(len(g))}

    league_pct = float(p["fg3m"].sum() / p["fg3a"].sum())
    priors = {"all": rates(p), **{str(pos): rates(g) for pos, g in p.groupby("position")}}
    for row in priors.values():
        row["fg3_pct"] = league_pct
    history = minutes_history(tg[tg["start_utc"] < cut], pg[pg["start_utc"] < cut], params)
    ratio = (history["real"] / history["expected"]).to_numpy()
    where = np.searchsorted(np.asarray(params.edges, float), history["expected"].to_numpy(), side="right")
    marks = (np.arange(NODE_COUNT) + 0.5) / NODE_COUNT
    nodes, counts = [], []
    for i in range(len(params.edges) + 1):
        inside = ratio[where == i]
        counts.append(int(len(inside)))
        row = np.quantile(inside, marks) if len(inside) else np.ones(NODE_COUNT)
        nodes.append((row / row.mean()).round(3).tolist())
    return dict(priors=priors, nodes=nodes, node_rows=counts, rows=int(len(p)), games=int(p["game_id"].nunique()),
                last_game=f"{p['start_utc'].max():%Y-%m-%d}" if len(p) else None)


def _table(rows: pd.DataFrame) -> list:
    """Una línea por mercado y, debajo, los grupos: puntos y sus cuatro combinadas comparten piezas y cuentan como UN resultado."""
    lines = [f"{'mercado':40s} {'filas':>6s} {'part.':>5s}  {'log loss hoy':>12s} {'nuevo':>7s} {'dif. (90 %)':>27s}   "
             f"{'Brier hoy':>9s} {'nuevo':>7s} {'dif. (90 %)':>27s}   {'media simple':>12s} {'posición':>8s}"]
    groups = [(NAMES[s], (s,)) for s in NAMES] + [(POOLS[0][0], POOLS[0][1]), (f"{POOLS[1][0]} (un solo resultado)", POOLS[1][1]),
                                                  ("los ocho mercados", tuple(NAMES))]
    for name, stats in groups:
        d = rows[rows["stat"].isin(stats)]
        c = compare(d)
        if not c["n"]:
            continue
        both = d[d["p_new"].notna() & d["p_prod"].notna()]
        simple = log_loss(both["p_simple"], both["over"]).mean() if both["p_simple"].notna().all() else float("nan")
        ref = both[both["p_pos"].notna()]
        trivial = f"{log_loss(ref['p_pos'], ref['over']).mean():8.4f}" if len(ref) and len(stats) == 1 else f"{'':8s}"
        lines.append(f"{name:40s} {c['n']:6d} {c['games']:5d}  {c['ll_old']:12.4f} {c['ll_new']:7.4f} "
                     f"{c['ll_diff']:+8.4f} ({c['ll_lo']:+.4f} a {c['ll_hi']:+.4f})   {c['br_old']:9.4f} {c['br_new']:7.4f} "
                     f"{c['br_diff']:+8.4f} ({c['br_lo']:+.4f} a {c['br_hi']:+.4f})   {simple:12.4f} {trivial}")
    return lines


def _zone_text(z: dict) -> str:
    if not z["n"]:
        return "0 filas"
    return (f"{z['n']} filas, dice {z['says']:.3f}, pasa {z['happens']:.3f}, diferencia {z['gap']:+.3f} "
            f"({z['lo']:+.3f} a {z['hi']:+.3f})")


def _diff_text(c: dict) -> str:
    return f"{c['ll_old']:.4f} -> {c['ll_new']:.4f}  {c['ll_diff']:+.4f} ({c['ll_lo']:+.4f} a {c['ll_hi']:+.4f})"


def _span_report(d: pd.DataFrame, rungs: pd.DataFrame) -> list:
    out = _table(d)
    both = d[d["p_new"].notna() & d["p_prod"].notna()]
    out.append(f"cobertura: hoy da probabilidad en {d['p_prod'].notna().mean():.1%} de las filas; el motor en "
               f"{d['p_new'].notna().mean():.1%}; los dos en {len(both)}. Líneas de la casa: {(d['kind'] == 'house').sum()} "
               f"filas de {d[d['kind'] == 'house']['game_id'].nunique()} partidos.")
    mins = d.drop_duplicates(["game_id", "player_id"]).dropna(subset=["min_prod", "min_new"])
    if len(mins):
        out.append(f"minutos ({len(mins)} jugador-partido): error medio hoy {(mins['min_real'] - mins['min_prod']).abs().mean():.3f}"
                   f", motor {(mins['min_real'] - mins['min_new']).abs().mean():.3f}")
    listed = against_average(d)
    if listed:
        out.append("-- contra la media de la temporada del jugador (log loss de la media -> modelo, diferencia con 90 %; "
                   "negativo: el modelo predice mejor que la media)")
        out += [f"   {c['label']:62s} {c['new']['n']:6d} filas  motor {_diff_text(c['new'])}  |  hoy {_diff_text(c['old'])}"
                for c in listed]
    for side, title in (("over", "«más de» (lo único que ofrece la app)"), ("under", "«menos de» (referencia)")):
        out.append(f"-- {title}: lo que promete cada modelo contra lo que pasa (diferencia positiva: promete de más)")
        for c in overs(d, side):
            if c["old"]["n"] or c["new"]["n"]:
                out.append(f"   {c['label']:74s} hoy {_zone_text(c['old'])}  |  motor {_zone_text(c['new'])}")
    for label, stats in POOLS:
        part = both[both["stat"].isin(stats)]
        if part.empty:
            continue
        mae = part.drop_duplicates(["game_id", "player_id", "stat"]).dropna(subset=["mean_prod", "mean_new"])
        out.append(f"-- {label}: error medio de la media, hoy {(mae['y'] - mae['mean_prod']).abs().mean():.3f}, motor "
                   f"{(mae['y'] - mae['mean_new']).abs().mean():.3f}")
        for name, column in (("hoy", "p_prod"), ("motor", "p_new")):
            cal = calibration(part[column], part["over"])
            out.append(f"   calibración {name:5s}: " + "  ".join(f"{r.tramo} dice {r.dice:.3f} pasa {r.pasa:.3f} (n={r.n})"
                                                                 for r in cal.itertuples()))
    listed = cuts(d)
    if listed:
        out.append("-- cortes de lectura (no se usaron para elegir): log loss hoy -> motor, diferencia (90 %)")
        out += [f"   {c['label']:62s} {c['n']:6d} filas  {_diff_text(c)}" for c in listed]
    only = d[d["p_new"].notna() & d["p_prod"].isna()]
    if len(only):
        out.append(f"-- solo el motor da probabilidad en {len(only)} filas de {only.groupby(['game_id', 'player_id']).ngroups} "
                   f"jugador-partido (el modelo de hoy se abstiene); «más de» en la zona {BET_ZONE[0]:.0%}-{BET_ZONE[1]:.0%}: "
                   + _zone_text(side_gap(only, "p_new", "over")))
    steps = ladder_summary(rungs)
    if steps:
        out.append(f"-- escalones «N o más» de la casa en que el motor o el modelo de hoy dicen entre {BANDS[0][0]:.0%} y "
                   f"{BANDS[-1][1]:.0%} (los ocho mercados): log loss hoy -> motor, diferencia (90 %), y por tramo de lo que dice "
                   "cada uno: filas, dice, pasa, diferencia")
        for c in steps:
            out.append(f"   {c['label']:32s} {c['n']:6d} filas de {c['games']} partidos  {_diff_text(c)}")
            for name, column in (("hoy", "p_prod"), ("motor", "p_new")):
                out.append(f"      {name:5s} " + "  ".join(f"[{b['band']}: {_zone_text(b)}]" for b in c["bands"][column]))
    return out


def report(rows: pd.DataFrame, cut=DEFAULT_CUT, only_selection: bool = False) -> str:
    """Tabla antes/después por tramo de tiempo: selección (antes del corte), prueba (después) y todo. Con
    `only_selection` solo se imprime la selección: para elegir variantes sin mirar los partidos de prueba."""
    cut = pd.Timestamp(cut)
    ladder = rows["kind"] == "ladder"
    spans = (("SELECCIÓN (antes del corte: aquí se eligió todo)", rows["start_utc"] < cut),
             ("PRUEBA (después del corte: partidos no vistos al elegir)", rows["start_utc"] >= cut),
             ("TODO (recorrido completo)", rows["start_utc"].notna()))[:1 if only_selection else 3]
    out = [f"Corte: {cut}. Filas: jugador que jugó x mercado x línea. Menos log loss y menos Brier es mejor."]
    for title, inside in spans:
        d = rows[inside & ~ladder]
        if d.empty:
            continue
        out += ["", f"== {title}: {d['game_id'].nunique()} partidos, {d.groupby(['game_id', 'player_id']).ngroups} "
                    f"jugador-partido, {len(d)} filas =="]
        out += _span_report(d, rows[inside & ladder])
    return "\n".join(out)


def typical_report(values: dict) -> str:
    out = [f"Valores típicos con {values['rows']} filas de jugador de {values['games']} partidos anteriores al corte.",
           f"typical_cut = \"{values['last_game']}\"   # día (UTC) del último partido que entró"]
    for pos, row in values["priors"].items():
        out.append(f"[prior.{pos}]  # {row['rows']} filas\n" + "\n".join(f"{k} = {v:.4f}" for k, v in row.items() if k != "rows"))
    out.append(f"nodes (filas por tramo {values['node_rows']}):")
    out += ["    [" + ", ".join(f"{x:.3f}" for x in row) + "]," for row in values["nodes"]]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, help="carpeta con gold.db (y silver.db, odds.db si están); solo se lee")
    ap.add_argument("--cut", default=DEFAULT_CUT, help="fecha UTC que separa selección de prueba")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--cache", default=None, help="carpeta donde guardar las filas de producción (lo lento)")
    ap.add_argument("--scenario", choices=("strict", "absences", "lineup"), default="strict")
    ap.add_argument("--max-games", type=int, default=0, help="otro tope de partidos hacia atrás (0 = el del archivo)")
    ap.add_argument("--limit", type=int, default=0, help="solo los últimos N partidos elegibles (prueba rápida)")
    ap.add_argument("--out", default=None, help="guardar la tabla de predicciones (.csv o .pkl)")
    ap.add_argument("--typical", action="store_true", help="imprimir los valores típicos medidos antes del corte y salir")
    ap.add_argument("--only-selection", action="store_true", help="imprimir solo los partidos anteriores al corte")
    ap.add_argument("--params", default=None, help="otro archivo de parámetros (para repetir una medición con sus valores)")
    args = ap.parse_args()
    params = pe.load_params(args.params)
    if args.max_games:
        params = replace(params, max_games=int(args.max_games))
    if args.typical:
        tables = load_tables(args.data)
        print(typical_report(typical_values(tables["tg"], tables["pg"], tables["positions"], params, args.cut)))
        return 0
    rows = run(args.data, jobs=args.jobs, cache=args.cache, scenario=args.scenario, params=params, limit=args.limit)
    if args.out:
        if str(args.out).endswith(".pkl"):
            rows.to_pickle(args.out)
        else:
            with open(args.out, "w", encoding="utf-8", newline="") as fh:
                rows.to_csv(fh, index=False, lineterminator="\n")
    if args.scenario != "strict":
        print(f"ESCENARIO '{args.scenario}': al motor se le dice quién no juega. En estos datos eso se supo después del partido: "
              "es un techo, no una medida de uso real.")
    print(report(rows, args.cut, only_selection=args.only_selection))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
