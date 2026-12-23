# tools/nhl_team_check.py
"""Motor de equipos de NHL (`sports/hockey/team_engine.py`) medido partido a partido con datos ya descargados.

Uso:  python tools/nhl_team_check.py [--data DIR] [--part selection|test|new|all] [--jobs 2] [--cache DIR]
                                     [--out predicciones.csv] [--bwin RUTA]

Cada partido se predice solo con lo jugado antes del inicio de su jornada (los dos equipos con 15 o más partidos
previos) y sin llamar a ninguna API. Partes, con fechas fijas para que los partidos nuevos no muevan la frontera:
- `selection`: hasta el 2026-12-03 (hora UTC). Con estos se elige todo.
- `test`: del 2026-12-04 al 2026-12-21. Ya se miraron varias veces: se enseñan, pero no son veredicto.
- `new`: los que se jueguen después. El próximo veredicto honesto sale de aquí.

Imprime, por mercado, el error del motor contra la referencia (menos es mejor) con intervalo 90 % remuestreando
partidos enteros, y cuánto acierta lo que dice.

Referencia de los conteos (tiros, intentos, superioridades, tiros por periodo): el promedio de la liga con ventaja de
local, con su propia dispersión ajustada en los mismos partidos que la del motor. Las líneas no dependen del motor:
una escalera fija y tres líneas alrededor de la media de la liga. Los goles del partido son los del modelo publicado
(referencia: la liga y, con `--bwin`, el precio sin margen de la casa). Los márgenes del partido (hándicap, «gana por
uno exacto») se comparan con la tabla del modelo publicado y con la casa. Al final, el entorno que recibe el motor de
patinadores: lo esperado contra lo habitual del equipo.
"""
from __future__ import annotations

import argparse
import dataclasses
import gzip
import hashlib
import json
import math
import os
import sqlite3
import sys
import warnings
from multiprocessing import Pool
from pathlib import Path
from typing import List, Optional

import numpy as np
import pandas as pd

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
warnings.filterwarnings("ignore")

from sports.compare import walk_simple  # noqa: E402
from sports.config import load_sport  # noqa: E402
from sports.hockey import team_engine as te  # noqa: E402
from sports.hockey.team_features import add_team_features, pbp_team_features  # noqa: E402
from sports.simple_model import market_prob  # noqa: E402

MIN_PRIOR = 15                       # partidos previos de cada equipo para que el partido cuente
SELECTION_SHARE = 0.6                # sin fechas: primera parte (en el tiempo) para elegir
SELECTION_UNTIL = "2026-12-04"       # temporada medida: antes de esta fecha (UTC) = para elegir
SEEN_UNTIL = "2026-12-21 12:00"      # hasta aquí llegan los partidos ya mirados; de aquí en adelante = partidos nuevos
RESAMPLES, SEED = 4000, 7
# Dispersión de la referencia «liga» en cada conteo: máxima verosimilitud alrededor de la media de la liga en los mismos
# 362 partidos anteriores al 2026-12-04 con los que se ajustó la del motor (724 filas equipo-partido). Las superioridades
# llevan la misma forma que el motor (binomial de 12 ocasiones): así solo se compara lo esperado.
LEAGUE_DISPERSION = {"sog": 0.0118, "att": 0.0168, "pp_opps": -0.0833, "sog_p1": 0.0143, "sog_p2": 0.0355, "sog_p3": 0.0437}
# Líneas que no dependen del motor: una escalera fija por conteo y tres alrededor de la media de la liga (± AROUND).
LADDERS = {"sog": (24.5, 26.5, 28.5, 30.5, 32.5), "att": (48.5, 52.5, 56.5, 60.5, 64.5), "pp_opps": (1.5, 2.5, 3.5, 4.5),
           "sog_p1": (6.5, 8.5, 10.5, 12.5), "sog_p2": (6.5, 8.5, 10.5, 12.5), "sog_p3": (6.5, 8.5, 10.5, 12.5)}
AROUND = {"sog": 2, "att": 4, "sog_p1": 2, "sog_p2": 2, "sog_p3": 2}
GOAL_TOTALS, TEAM_GOALS, HANDICAPS = (4.5, 5.5, 6.5, 7.5), (1.5, 2.5, 3.5, 4.5), (-1.5, -2.5)
PERIOD_TOTALS, PERIOD_TEAM = (0.5, 1.5, 2.5), (0.5, 1.5)
SIDES = (("home", "home_id", 1), ("away", "away_id", 0))
BAND = (0.62, 0.77)                  # probabilidades de las cuotas 1.30 a 1.60, donde apuesta el usuario
ENV_COLUMNS = {"sog": "sog", "attempts": "att", "goals": "goals_reg", "pp_chances": "pp_opps"}     # clave del entorno -> lo que pasó


# ----------------------------------------------------------------------------- datos

def _read(path, sql: str) -> pd.DataFrame:
    con = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    try:
        return pd.read_sql(sql, con)
    finally:
        con.close()


def load_tables(data_dir: str):
    """(`team_game` con las columnas de la jugada a jugada, filas de porteros) desde `<data_dir>/nhl`, solo lectura."""
    folder = Path(data_dir) / "nhl"
    tg = _read(folder / "gold.db", "select * from team_game")
    pg = _read(folder / "gold.db", "select * from player_game where is_goalie = 1")
    pbp = _read(folder / "silver.db", "select game_id, seq, period, clock, type_name, type_id, competitor_num, comment from pbp_event")
    tg["start_utc"], pg["start_utc"] = pd.to_datetime(tg["start_utc"]), pd.to_datetime(pg["start_utc"])
    return add_team_features(tg, pbp_team_features(pbp)), pg


def load_bwin(path: str, cfg) -> dict:
    """Por partido, las líneas de la casa de referencia ya leídas (`sports.reference_odds.parse_lines`)."""
    from sports.reference_odds import parse_lines

    con = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    try:
        stored = con.execute("select game_id, payload from bwin_lines where sport = 'nhl' and n_lines > 0").fetchall()
    finally:
        con.close()
    out = {}
    for game_id, payload in stored:
        lines = parse_lines(cfg, json.loads(gzip.decompress(payload)))
        if not lines.empty:
            out[int(game_id)] = lines[["family", "scope", "side", "line", "fair"]]
    return out


def evaluable_games(tg: pd.DataFrame, min_prior: int = MIN_PRIOR, share: float = SELECTION_SHARE, cut=None,
                    seen_until=None) -> pd.DataFrame:
    """Un partido por fila con su jornada (`block` = primer inicio del día local), los partidos previos de cada equipo
    y la parte: `train` (no se evalúa), `selection` (para elegir), `test` (ya mirados) o `new` (de `seen_until` en
    adelante). `cut`: fecha fija que separa selección de lo demás; sin ella, el primer `share` de los evaluables."""
    m = tg[pd.to_numeric(tg["in_model"], errors="coerce") == 1]
    g = m[m["is_home"] == 1][["game_id", "start_utc", "team_id", "opp_id"]].rename(columns={"team_id": "home_id", "opp_id": "away_id"})
    g["start_utc"] = pd.to_datetime(g["start_utc"])
    g["block"] = g.groupby((g["start_utc"] - pd.Timedelta(hours=5)).dt.date)["start_utc"].transform("min")
    g = g.sort_values(["start_utc", "game_id"]).reset_index(drop=True)
    starts = {int(team): np.sort(pd.to_datetime(d["start_utc"]).to_numpy()) for team, d in m.groupby("team_id")}
    for side in ("home", "away"):
        g[f"prior_{side}"] = [int(np.searchsorted(starts[int(team)], np.datetime64(block), side="left"))
                              for team, block in zip(g[f"{side}_id"], g["block"])]
    g["evaluable"] = (g["prior_home"] >= min_prior) & (g["prior_away"] >= min_prior)
    ev = g[g["evaluable"]]
    if ev.empty:
        return g.assign(part="train")
    cut = pd.Timestamp(cut) if cut is not None else ev["start_utc"].iloc[min(int(len(ev) * share), len(ev) - 1)]
    part = np.where(g["start_utc"] < cut, "selection", "test")
    if seen_until is not None:
        part = np.where(g["start_utc"] >= pd.Timestamp(seen_until), "new", part)
    g["part"] = np.where(~g["evaluable"], "train", part)
    return g


# ----------------------------------------------------------------------------- un partido

def _league(played: pd.DataFrame, col: str) -> tuple:
    """Promedio de la liga (local, visitante) de una columna con los partidos anteriores."""
    if col not in played.columns:
        return float("nan"), float("nan")
    return float(played.loc[played["is_home"] == 1, col].mean()), float(played.loc[played["is_home"] == 0, col].mean())


def game_rows(cfg, params: dict, tg: pd.DataFrame, pg: pd.DataFrame, walk: pd.DataFrame, game, bwin: Optional[dict] = None) -> List[dict]:
    """Todas las filas de un partido: por mercado y línea, lo que pasó y la probabilidad del motor y de la referencia."""
    block = pd.Timestamp(game.block)
    mine = tg[tg["game_id"] == game.game_id].set_index("is_home")
    home, away = mine.loc[1], mine.loc[0]
    res = te.predict(cfg, params, tg, pg, game.home_id, game.away_id, block, start=game.start_utc, walk=walk)  # el motor lo corta en `block`
    if res.status != "ok":
        return []
    played = te.counted(tg[pd.to_datetime(tg["start_utc"]) < block])
    rows: List[dict] = []

    def put(market, family, stat, side, real, line=None, hit=np.nan, p_new=np.nan, mu_new=None, p_ref=np.nan, mu_ref=None, period=None,
            scope="game", lines=None, p_prod=None, p_bwin=None, ls_new=None, ls_ref=None, mu_usual=None):
        team = game.home_id if side == "home" else game.away_id if side == "away" else None
        rows.append(dict(game_id=int(game.game_id), market=market, family=family, scope=scope, period=period, side=side, team_id=team,
                         stat=stat, line=line, lines=lines, real=float(real), hit=float(hit), p_new=float(p_new), mu_new=mu_new,
                         p_ref=float(p_ref), mu_ref=mu_ref, ref="liga", p_prod=p_prod, p_bwin=p_bwin, ls_new=ls_new, ls_ref=ls_ref,
                         mu_usual=mu_usual))

    def add(market, family, stat, side, line, real, hit, p_new, p_ref, **more):
        if p_new is None or p_ref is None or pd.isna(real) or pd.isna(p_ref):
            return
        put(market, family, stat, side, real, line=line, hit=hit, p_new=p_new, p_ref=p_ref, **more)

    def counts(market, stat, dist, real, league_mean, side, period=None):
        if dist is None or dist.mean is None or real is None or pd.isna(real) or pd.isna(league_mean):
            return
        theirs = lambda line: te.count_over(league_mean, LEAGUE_DISPERSION[stat], line)  # noqa: E731
        # puntaje de la curva entera: −log de la probabilidad que cada modelo daba a lo que pasó (no depende de las líneas)
        score = lambda f: -math.log(max(f(real - 0.5) - f(real + 0.5), 1e-12))  # noqa: E731
        ls_new, ls_ref = score(dist.over), score(theirs)
        kinds = [("fijas", LADDERS[stat])]
        if stat in AROUND:
            middle = math.floor(league_mean) + 0.5
            kinds.append(("liga", (middle - AROUND[stat], middle, middle + AROUND[stat])))
        for kind, ladder in kinds:
            for line in ladder:
                add(market, "over", stat, side, line, real, real > line, dist.over(line), theirs(line), mu_new=dist.mean,
                    mu_ref=league_mean, period=period, lines=kind, ls_new=ls_new, ls_ref=ls_ref)

    for side, _, is_home in SIDES:
        me = home if is_home else away
        i = 0 if is_home else 1
        counts("tiros a puerta", "sog", res.shots[side], me["sog"], _league(played, "sog")[i], side)
        counts("intentos de tiro", "att", res.attempts[side], me.get("att"), _league(played, "att")[i], side)
        counts("superioridades", "pp_opps", res.pp_chances[side], me.get("pp_opps"), _league(played, "pp_opps")[i], side)
        for p in te.PERIODS:
            counts("tiros por periodo", f"sog_p{p}", res.period_shots.get(p, {}).get(side), me.get(f"sog_p{p}"),
                   _league(played, f"sog_p{p}")[i], side, period=p)

    # entorno para el motor de patinadores: lo esperado, lo habitual del equipo y lo que pasó
    env = res.environment()
    for side, col, is_home in SIDES:
        me, ctx = (home if is_home else away), env[int(getattr(game, col))]
        for key, expected in ctx["expected"].items():
            real = me.get(ENV_COLUMNS[key])
            if real is not None and pd.notna(real):
                put("entorno", "mean", key, side, real, mu_new=expected, mu_ref=_league(played, ENV_COLUMNS[key])[0 if is_home else 1],
                    mu_usual=ctx["usual"][key])

    # goles por periodo: reparto del gol esperado del partido contra el promedio de la liga en ese periodo
    league_periods = {p: (_league(played, f"p{p}")[0], _league(played, f"p{p}")[1]) for p in te.PERIODS}
    ref = dataclasses.replace(res, period_goals=league_periods)
    for p in te.PERIODS:
        scope = f"p{p}"
        hp, ap = home.get(f"p{p}"), away.get(f"p{p}")
        if pd.isna(hp) or pd.isna(ap) or p not in res.period_goals:
            continue
        both = lambda family, side, line=None: (te.goal_prob(res, family, scope, side, line), te.goal_prob(ref, family, scope, side, line))  # noqa: E731
        for line in PERIOD_TOTALS:
            new, old = both("total", "over", line)
            add("goles por periodo", "total", "goals", None, line, hp + ap, hp + ap > line, new, old, mu_new=sum(res.period_goals[p]),
                mu_ref=sum(league_periods[p]), period=p, scope=scope)
        for side, family, real, k in (("home", "team_total_home", hp, 0), ("away", "team_total_away", ap, 1)):
            for line in PERIOD_TEAM:
                new, old = both(family, "over", line)
                add("goles por periodo", "team_total", "goals", side, line, real, real > line, new, old, mu_new=res.period_goals[p][k],
                    mu_ref=league_periods[p][k], period=p, scope=scope)
        for side, hit in (("home", hp > ap), ("draw", hp == ap), ("away", hp < ap)):
            new, old = both("match_3way", side)
            add("goles por periodo", "match_3way", "goals", side, None, hp - ap, hit, new, old, period=p, scope=scope)

    # goles del partido: los del modelo publicado; referencia = liga; y la casa si hay precio
    hr, ar, hf, af = (float(home[c]) for c in ("goals_reg", "opp_goals_reg", "goals_final", "opp_goals_final"))
    tie = hr == ar
    margin_game = hr - ar if not tie else (1.0 if hf > af else -1.0)       # el desempate se gana por un gol
    lh, la = _league(played, "goals_reg")
    league = dataclasses.replace(res.goals, mu_h=lh, mu_a=la, tie_ratio=1.0, q_ot_home=0.5)
    offered = bwin.get(int(game.game_id)) if bwin else None

    def house(family, side, line=None):
        if offered is None:
            return None
        o = offered[(offered["family"] == family) & (offered["side"] == side)]
        if line is not None:
            o = o[np.isclose(o["line"].astype(float), line)]
        return float(o["fair"].iloc[0]) if len(o) and pd.notna(o["fair"].iloc[0]) else None

    def goal(family, scope, side, line, real, hit):
        add("goles del partido", family, "goals", side, line, real, hit, te.goal_prob(res, family, scope, side, line),
            market_prob(league, family, scope, side, line), scope=scope, p_prod=market_prob(res.goals, family, scope, side, line),
            p_bwin=house(family, side, line) if scope == "game" else None)

    goal("moneyline", "game", "home", None, hf - af, hf > af)
    for side, hit in (("home", hr > ar), ("draw", tie), ("away", hr < ar)):
        goal("match_3way", "regulation", side, None, hr - ar, hit)
    for line in GOAL_TOTALS:
        goal("total", "regulation", "over", line, hr + ar, hr + ar > line)
    for line in TEAM_GOALS:
        goal("team_total_home", "regulation", "over", line, hr, hr > line)
        goal("team_total_away", "regulation", "over", line, ar, ar > line)
    if offered is not None:                       # totales de la casa (con prórroga), solo las líneas x,5: sin devolución
        totals = offered[(offered["family"] == "total") & (offered["side"] == "over")]
        total_game = hr + ar + (1.0 if tie else 0.0)
        for line in sorted({float(x) for x in totals["line"] if abs(float(x) % 1 - 0.5) < 1e-9}):
            goal("total", "game", "over", line, total_game, total_game > line)

    # márgenes del partido (prórroga y penaltis incluidos): motor contra la tabla del modelo publicado, la liga y la casa
    if res.margins is not None:
        before = played[played["is_home"] == 1]
        reg = (before["goals_reg"] - before["opp_goals_reg"]).to_numpy(float)
        final = np.where(reg != 0, reg, np.where(before["goals_final"].to_numpy(float) > before["opp_goals_final"].to_numpy(float), 1.0, -1.0))
        seen = lambda mask: (float(mask.sum()) + 1.0) / (len(final) + 4.0)  # noqa: E731  (frecuencia en la liga, suavizada)
        win_home = market_prob(res.goals, "moneyline", "game", "home", None)
        published_one = {}
        for side, sign, wins in (("home", 1.0, win_home), ("away", -1.0, 1.0 - win_home)):
            other = "away" if side == "home" else "home"
            for line in HANDICAPS:
                direct, across = house("spread", side, line), house("spread", other, -line)
                add("márgenes del partido", "spread", "goals", side, line, margin_game * sign, margin_game * sign + line > 0,
                    res.margins.cover(side, line), seen(final * sign + line > 0), p_prod=market_prob(res.goals, "spread", "game", side, line),
                    p_bwin=direct if direct is not None else (None if across is None else 1.0 - across))
            published_one[side] = wins - market_prob(res.goals, "spread", "game", side, -1.5)
            add("márgenes del partido", "by_one", "goals", side, None, margin_game * sign, margin_game * sign == 1,
                res.margins.by_exactly(side), seen(final * sign == 1), p_prod=published_one[side])
        add("márgenes del partido", "one_goal", "goals", None, None, abs(margin_game), abs(margin_game) == 1, res.margins.one_goal_game(),
            seen(np.abs(final) == 1), p_prod=published_one["home"] + published_one["away"])
    return rows


# ----------------------------------------------------------------------------- recorrido

_CTX: dict = {}


def _init(sport: str, params: dict, tg: pd.DataFrame, pg: pd.DataFrame, walk: pd.DataFrame, bwin: Optional[dict]) -> None:
    _CTX.update(cfg=load_sport(sport), params=params, tg=tg, pg=pg, walk=walk, bwin=bwin)


def _work(game: dict) -> List[dict]:
    c = _CTX
    return game_rows(c["cfg"], c["params"], c["tg"], c["pg"], c["walk"], argparse.Namespace(**game), c["bwin"])


def run(cfg, params: dict, tg: pd.DataFrame, pg: pd.DataFrame, games: pd.DataFrame, jobs: int = 1, cache: Optional[str] = None,
        key: Optional[str] = None, bwin: Optional[dict] = None) -> pd.DataFrame:
    """Recorre los partidos evaluables de `games` y devuelve todas las filas. Con `cache` y `key`, guarda y reutiliza."""
    path = Path(cache) / f"nhl_team_check_{key}.pkl" if cache and key else None
    if path is not None and path.exists():
        return pd.read_pickle(path)
    d = cfg.raw["dossier"]
    walk = walk_simple(cfg, tg, float(d["half_life_games"]), float(d["k"]), features=tuple(d["features"]))
    todo = games[games["evaluable"]][["game_id", "start_utc", "block", "home_id", "away_id", "part"]].to_dict("records")
    if jobs > 1 and len(todo) > 1:
        with Pool(jobs, initializer=_init, initargs=(cfg.key, params, tg, pg, walk, bwin)) as pool:
            parts = pool.map(_work, todo, chunksize=max(1, len(todo) // (jobs * 4)))
    else:
        _init(cfg.key, params, tg, pg, walk, bwin)
        parts = [_work(g) for g in todo]
    rows = pd.DataFrame([r for part in parts for r in part])
    if len(rows):
        rows = rows.merge(games[["game_id", "start_utc", "part"]], on="game_id", how="left")
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        rows.to_pickle(path)
    return rows


# ----------------------------------------------------------------------------- medidas

def losses(p, hit):
    """(pérdida logarítmica, Brier) de cada fila."""
    p, hit = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6), np.asarray(hit, float)
    return -(hit * np.log(p) + (1 - hit) * np.log(1 - p)), (p - hit) ** 2


def boot(game_ids, values, resamples: int = RESAMPLES, seed: int = SEED) -> tuple:
    """(media por fila, 5 %, 95 %, partidos) remuestreando partidos enteros: las filas de un partido van juntas."""
    by = pd.DataFrame({"g": np.asarray(game_ids), "v": np.asarray(values, float)}).groupby("g")["v"].agg(["sum", "count"])
    s, n = by["sum"].to_numpy(), by["count"].to_numpy()
    pick = np.random.default_rng(seed).integers(0, len(n), (resamples, len(n)))
    draws = s[pick].sum(axis=1) / n[pick].sum(axis=1)
    return float(s.sum() / n.sum()), float(np.quantile(draws, 0.05)), float(np.quantile(draws, 0.95)), int(len(n))


def summary(rows: pd.DataFrame, by: str = "market", new: str = "p_new", ref: str = "p_ref", resamples: int = RESAMPLES) -> pd.DataFrame:
    """Por mercado: error de la referencia y del motor y la diferencia (motor − referencia) con su intervalo 90 %."""
    out = []
    for name, d in rows.groupby(by, sort=False):
        ll_new, br_new = losses(d[new], d["hit"])
        ll_ref, br_ref = losses(d[ref], d["hit"])
        ll = boot(d["game_id"], ll_new - ll_ref, resamples)
        br = boot(d["game_id"], br_new - br_ref, resamples)
        out.append(dict(mercado=name, partidos=ll[3], filas=len(d), ll_ref=float(ll_ref.mean()), ll_nuevo=float(ll_new.mean()),
                        ll_dif=ll[0], ll_lo=ll[1], ll_hi=ll[2], brier_ref=float(br_ref.mean()), brier_nuevo=float(br_new.mean()),
                        brier_dif=br[0], brier_lo=br[1], brier_hi=br[2]))
    return pd.DataFrame(out)


def curve_summary(rows: pd.DataFrame, resamples: int = RESAMPLES, by: str = "market") -> pd.DataFrame:
    """Medidas que no dependen de las líneas, una vez por caso (equipo y partido): error medio de lo esperado y puntaje
    de la curva entera (−log de la probabilidad dada a lo que pasó); diferencia motor − referencia con intervalo."""
    d = rows[rows["ls_new"].notna()].drop_duplicates(["game_id", "market", "period", "side"])
    out = []
    for name, x in d.groupby(by, sort=False):
        err_new, err_ref = (x["real"] - x["mu_new"]).abs(), (x["real"] - x["mu_ref"]).abs()
        mae = boot(x["game_id"], err_new - err_ref, resamples)
        curve = boot(x["game_id"], x["ls_new"] - x["ls_ref"], resamples)
        out.append(dict(mercado=name, partidos=mae[3], casos=len(x), mae_ref=float(err_ref.mean()), mae_nuevo=float(err_new.mean()),
                        mae_dif=mae[0], mae_lo=mae[1], mae_hi=mae[2], curva_ref=float(x["ls_ref"].mean()), curva_nuevo=float(x["ls_new"].mean()),
                        curva_dif=curve[0], curva_lo=curve[1], curva_hi=curve[2]))
    return pd.DataFrame(out)


def environment_summary(rows: pd.DataFrame, resamples: int = RESAMPLES) -> pd.DataFrame:
    """Entorno para el motor de patinadores, por clave: error medio de lo esperado por el motor, de lo habitual del
    equipo (lo que ese motor usaría sin entorno) y de la media de la liga; diferencia esperado − habitual con intervalo."""
    d = rows[rows["market"] == "entorno"]
    out = []
    for key, x in d.groupby("stat", sort=False):
        e_new, e_usual, e_ref = ((x["real"] - x[c]).abs() for c in ("mu_new", "mu_usual", "mu_ref"))
        gap = boot(x["game_id"], e_new - e_usual, resamples)
        out.append(dict(clave=key, partidos=gap[3], casos=len(x), mae_esperado=float(e_new.mean()), mae_habitual=float(e_usual.mean()),
                        mae_liga=float(e_ref.mean()), dif=gap[0], dif_lo=gap[1], dif_hi=gap[2]))
    return pd.DataFrame(out)


def calibration(rows: pd.DataFrame, col: str = "p_new", bins=(0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0001)) -> pd.DataFrame:
    """Por tramo de probabilidad: cuántas filas, lo que dice el modelo en promedio y cuántas veces pasa."""
    cut = pd.cut(rows[col].astype(float), list(bins), right=False)
    return (pd.DataFrame({"tramo": cut, "p": rows[col].astype(float), "hit": rows["hit"].astype(float)})
            .groupby("tramo", observed=True).agg(n=("p", "size"), dice=("p", "mean"), pasa=("hit", "mean")).reset_index())


def band(rows: pd.DataFrame, col: str = "p_new", lo: float = BAND[0], hi: float = BAND[1], resamples: int = RESAMPLES,
         by: str = "market") -> pd.DataFrame:
    """Selecciones del lado más probable de cada línea con probabilidad entre `lo` y `hi`: lo que dice el modelo, lo
    que pasa y la diferencia (pasa − dice) con su intervalo 90 % remuestreando partidos enteros."""
    p, hit = rows[col].to_numpy(float), rows["hit"].to_numpy(float)
    d = pd.DataFrame({"game_id": rows["game_id"].to_numpy(), "mercado": rows[by].to_numpy(),
                      "dice": np.where(p >= 0.5, p, 1.0 - p), "pasa": np.where(p >= 0.5, hit, 1.0 - hit)})
    d = d[(d["dice"] >= lo) & (d["dice"] <= hi)]
    out = []
    for name, x in d.groupby("mercado", sort=False):
        gap = boot(x["game_id"], x["pasa"] - x["dice"], resamples)
        out.append(dict(mercado=name, selecciones=len(x), partidos=gap[3], dice=float(x["dice"].mean()), pasa=float(x["pasa"].mean()),
                        dif=gap[0], dif_lo=gap[1], dif_hi=gap[2]))
    return pd.DataFrame(out)


# ----------------------------------------------------------------------------- salida

def _fmt(t: pd.DataFrame) -> str:
    lines = []
    for r in t.itertuples():
        lines.append(f"  {r.mercado:<34} partidos {r.partidos:>4} filas {r.filas:>5} | log loss {r.ll_ref:.4f} -> {r.ll_nuevo:.4f} "
                     f"({r.ll_dif:+.4f} [{r.ll_lo:+.4f}, {r.ll_hi:+.4f}]) | Brier {r.brier_ref:.4f} -> {r.brier_nuevo:.4f} "
                     f"({r.brier_dif:+.4f} [{r.brier_lo:+.4f}, {r.brier_hi:+.4f}])")
    return "\n".join(lines)


def code_files() -> List[Path]:
    """Código y parámetros de los que salen los números: el motor, el modelo de producción al que llama, los dos TOML
    y esta herramienta."""
    root = Path(__file__).resolve().parent.parent
    return sorted({*(root / "sports").glob("*.py"), *(root / "sports" / "hockey").glob("*.py"), root / "config" / "sports" / "nhl.toml",
                   Path(te.PARAMS_FILE).resolve(), Path(__file__).resolve()})


def cache_key(data_dir: str, bwin: Optional[str], code: Optional[List[Path]] = None) -> str:
    """Clave de la caché. Cambia con los datos (tamaño y fecha de cada base) y con el contenido del código y de los
    parámetros (`code_files`): una caché hecha con otro motor o con otro modelo de producción no se reutiliza."""
    h = hashlib.sha1()
    for f in [Path(data_dir) / "nhl" / "gold.db", Path(data_dir) / "nhl" / "silver.db"] + ([Path(bwin)] if bwin else []):
        st = f.stat()
        h.update(f"{f.name}:{st.st_size}:{int(st.st_mtime)}".encode())
    for f in code_files() if code is None else code:
        h.update(Path(f).name.encode() + hashlib.sha1(Path(f).read_bytes()).digest())
    return h.hexdigest()[:16]


PARTS = {"selection": "selección (para elegir)", "test": "partidos ya vistos varias veces: no es veredicto",
         "new": "partidos nuevos (veredicto)", "all": "todos los evaluables, vistos y nuevos"}


def report(rows: pd.DataFrame, part: str, resamples: int = RESAMPLES) -> str:
    d = rows if part == "all" else rows[rows["part"] == part]
    if d.empty:
        return f"No hay partidos en la parte «{PARTS[part]}»."
    out = [f"Partidos: {d['game_id'].nunique()} · parte: {PARTS[part]} · del {d['start_utc'].min():%Y-%m-%d} al {d['start_utc'].max():%Y-%m-%d}",
           "Referencia -> motor (diferencia motor − referencia [intervalo 90 %]); menos es mejor.", ""]
    counts = d[d["lines"].notna()]
    case = counts["market"] + np.where(counts["period"].notna(), " P" + counts["period"].fillna(0).astype(int).astype(str), "")
    counts = counts.assign(caso=case, detalle=case + " · líneas " + counts["lines"].map({"fijas": "fijas", "liga": "de la liga"}))
    out += ["CONTEOS (referencia: promedio de la liga con ventaja de local; líneas fijas o alrededor de la media de la liga)",
            _fmt(summary(counts, by="detalle", resamples=resamples)), ""]
    out.append("Sin líneas: error medio de lo esperado y puntaje de la curva entera")
    for r in curve_summary(counts, resamples, by="caso").itertuples():
        out.append(f"  {r.mercado:<22} casos {r.casos:>4} | error medio {r.mae_ref:.3f} -> {r.mae_nuevo:.3f} ({r.mae_dif:+.3f} [{r.mae_lo:+.3f}, "
                   f"{r.mae_hi:+.3f}]) | curva {r.curva_ref:.4f} -> {r.curva_nuevo:.4f} ({r.curva_dif:+.4f} [{r.curva_lo:+.4f}, {r.curva_hi:+.4f}])")
    out.append("")
    per = d[d["market"] == "goles por periodo"]
    if len(per):
        by_period = per.assign(detalle=per["market"] + " · " + per["family"] + " · P" + per["period"].astype(int).astype(str))
        out += ["Goles por periodo y tipo", _fmt(summary(by_period, by="detalle", resamples=resamples)), ""]
        pooled = per.assign(detalle=per["market"] + " · " + per["family"])
        out += ["Goles por periodo, los tres periodos juntos", _fmt(summary(pooled, by="detalle", resamples=resamples)), ""]
    goals = d[d["market"] == "goles del partido"]
    goals = goals.assign(detalle=goals["family"] + " · " + goals["scope"])
    out += ["GOLES DEL PARTIDO (son los del modelo publicado; referencia: liga)", _fmt(summary(goals, by="detalle", resamples=resamples)), ""]
    priced = goals[goals["p_bwin"].notna()]
    if len(priced):
        out += ["Modelo publicado contra el precio sin margen de la casa de referencia (referencia = casa; positivo = la casa predice mejor)",
                _fmt(summary(priced, by="detalle", ref="p_bwin", resamples=resamples)), ""]
    m = d[d["market"] == "márgenes del partido"]
    if len(m):
        kind = np.where(m["family"] == "spread", "hándicap ±" + m["line"].abs().map("{:.1f}".format).str.replace(".", ","),
                        np.where(m["family"] == "by_one", "gana por uno exacto", "partido de un gol"))
        m = m.assign(detalle=kind)
        out += ["MÁRGENES DEL PARTIDO, con prórroga y penaltis (referencia: tabla del modelo publicado; negativo = el motor predice mejor)",
                _fmt(summary(m, by="detalle", ref="p_prod", resamples=resamples))]
        for name, x in m.groupby("detalle", sort=False):
            out.append(f"  {name:<34} pasa {x['hit'].mean():.3f} | motor dice {x['p_new'].mean():.3f} | publicado {x['p_prod'].mean():.3f} "
                       f"| liga {x['p_ref'].mean():.3f}")
        out.append("")
        priced = m[m["p_bwin"].notna()]
        if len(priced):
            out += ["Hándicap contra el precio sin margen de la casa de referencia (referencia = casa; positivo = la casa predice mejor)",
                    "  motor:", _fmt(summary(priced, by="detalle", ref="p_bwin", resamples=resamples)),
                    "  modelo publicado:", _fmt(summary(priced, by="detalle", new="p_prod", ref="p_bwin", resamples=resamples)), ""]
    out.append("LO QUE DICE EL MOTOR CONTRA LO QUE PASA (tramo: dice -> pasa, filas)")
    for name, x in counts.groupby("caso", sort=False):
        c = calibration(x)
        out.append(f"  {name:<22} " + "  ".join(f"[{r.dice:.2f} -> {r.pasa:.2f} n{r.n}]" for r in c.itertuples()))
    out += ["", f"SELECCIONES ENTRE {BAND[0]:.0%} Y {BAND[1]:.0%} (cuotas 1.30 a 1.60), lado más probable de cada línea".replace("%", " %")]
    line = lambda r, who: (f"  {r.mercado:<40} {who:<10} selecciones {r.selecciones:>5} en {r.partidos:>3} partidos | dice {r.dice:.3f} "  # noqa: E731
                           f"pasa {r.pasa:.3f} | pasa − dice {r.dif:+.3f} [{r.dif_lo:+.3f}, {r.dif_hi:+.3f}]")
    for who, col in (("motor", "p_new"), ("liga", "p_ref")):
        out += [line(r, who) for r in band(counts, col, resamples=resamples, by="detalle").itertuples()]
    plus = m[m["family"] == "spread"] if len(m) else m             # el lado más probable de «−1,5» es el rival con +1,5
    if len(plus):
        plus = plus.assign(detalle="hándicap +" + plus["line"].abs().map("{:.1f}".format).str.replace(".", ","))
        for who, col in (("motor", "p_new"), ("publicado", "p_prod")):
            out += [line(r, who) for r in band(plus, col, resamples=resamples, by="detalle").itertuples()]
    env = environment_summary(d, resamples)
    if len(env):
        out += ["", "ENTORNO PARA EL MOTOR DE PATINADORES: error medio de lo habitual del equipo -> de lo esperado por el motor "
                    "(negativo = lo esperado se acerca más a lo que pasó)"]
        for r in env.itertuples():
            out.append(f"  {r.clave:<12} casos {r.casos:>4} | habitual {r.mae_habitual:.3f} -> esperado {r.mae_esperado:.3f} ({r.dif:+.3f} "
                       f"[{r.dif_lo:+.3f}, {r.dif_hi:+.3f}]) | media de la liga {r.mae_liga:.3f}")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=os.environ.get("FOOTBALL_DATA_DIR", "data"), help="carpeta de datos (contiene nhl/gold.db y nhl/silver.db)")
    ap.add_argument("--part", default="selection", choices=tuple(PARTS))
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--cache", default=None, help="carpeta para guardar el recorrido y no repetirlo")
    ap.add_argument("--out", default=None, help="CSV con todas las filas (todas las partes)")
    ap.add_argument("--bwin", default=None, help="ruta a bwin_history.db para comparar goles y hándicap con la casa")
    ap.add_argument("--resamples", type=int, default=RESAMPLES)
    ap.add_argument("--cut", default=SELECTION_UNTIL, help="fecha UTC que separa los partidos para elegir de los demás")
    ap.add_argument("--seen-until", default=SEEN_UNTIL, help="fecha UTC desde la que los partidos cuentan como nuevos")
    a = ap.parse_args(argv)
    cfg, params = load_sport("nhl"), te.load_params()
    tg, pg = load_tables(a.data)
    games = evaluable_games(tg, cut=a.cut, seen_until=a.seen_until)
    bwin = load_bwin(a.bwin, cfg) if a.bwin else None
    rows = run(cfg, params, tg, pg, games, jobs=a.jobs, cache=a.cache, key=cache_key(a.data, a.bwin) if a.cache else None, bwin=bwin)
    if rows.empty:
        print("No hay partidos evaluables (hacen falta 15 partidos previos de cada equipo).")
        return 1
    n = games.loc[games["evaluable"], "part"].value_counts()
    print(f"Motor {params['model']['name']} · partidos en el modelo {int(games['evaluable'].count())} · evaluables "
          f"{int(games['evaluable'].sum())} (para elegir {int(n.get('selection', 0))}, ya vistos {int(n.get('test', 0))}, "
          f"nuevos {int(n.get('new', 0))})")
    print(report(rows, a.part, a.resamples))
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="") as fh:
            rows.to_csv(fh, index=False, lineterminator="\n")
        print(f"\nFilas guardadas en {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
