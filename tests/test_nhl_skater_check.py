"""Herramienta que mide el motor de patinadores NHL contra el modelo de hoy (`tools/nhl_skater_check.py`)."""
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from scipy.stats import poisson

from sports.config import load_sport
from sports.dossier import players
from sports.hockey import skater_engine as SE
from tools import nhl_skater_check as check

PARAMS = replace(SE.load_params(), min_players=5, min_minutes=50.0, min_teams=4)   # liga pequeña: que el conjunto se pueda estimar
ROUNDS = (((1, 2), (3, 4)), ((1, 3), (2, 4)), ((1, 4), (2, 3)))


def gold(days=40, seed=0):
    """Gold inventado: 4 equipos que juegan todos los días, 6 patinadores y un portero cada uno. Como en la API, los
    ceros de tiros, golpes, bloqueos y robos vienen vacíos y los totales del equipo cuadran con la caja."""
    rng = np.random.default_rng(seed)
    level = {(team, j): rng.gamma(6.0, 1.0 / 6.0) for team in range(1, 5) for j in range(6)}
    tg, pg = [], []
    for d in range(days):
        for k, (home, away) in enumerate(ROUNDS[d % 3]):
            game, start = 100 * d + k, pd.Timestamp("2026-10-01 23:00") + pd.Timedelta(days=d, minutes=30 * k)
            box = {}
            for team in (home, away):
                rows = []
                for j in range(6):
                    minutes = 14.0 + 2.0 * j + rng.normal(0, 1.5)
                    lam = minutes * level[(team, j)]
                    r = dict(game_id=game, team_id=team, player_id=team * 10 + j, name=f"J{team}{j}", start_utc=start, in_model=1,
                             position="Defenseman" if j >= 4 else "Center", is_goalie=0, started=1, toi_s=60.0 * minutes,
                             goals=float(rng.poisson(0.012 * lam)), assists=float(rng.poisson(0.02 * lam)), points=np.nan,
                             sog=float(rng.poisson(0.10 * lam)), hits=float(rng.poisson(0.08 * minutes)),
                             blocks=float(rng.poisson(0.05 * minutes)), takeaways=float(rng.poisson(0.02 * minutes)))
                    rows.append(r)
                rows.append(dict(game_id=game, team_id=team, player_id=team * 10 + 9, name=f"P{team}", start_utc=start, in_model=1,
                                 position="Goalie", is_goalie=1, started=1, toi_s=3600.0, goals=0.0, assists=0.0, points=np.nan,
                                 sog=np.nan, hits=np.nan, blocks=np.nan, takeaways=np.nan))
                box[team] = rows
            for team, opp, is_home in ((home, away, 1), (away, home, 0)):
                total = {c: sum(r[c] for r in box[team] if r[c] == r[c]) for c in ("sog", "hits", "blocks", "takeaways", "goals")}
                rival = sum(r["goals"] for r in box[opp])
                tg.append(dict(game_id=game, season_num=1, in_model=1, start_utc=start, team_id=team, opp_id=opp, is_home=is_home,
                               goals_final=total["goals"], opp_goals_final=rival, goals_reg=total["goals"], opp_goals_reg=rival,
                               sog=total["sog"], hits=total["hits"], blocks=total["blocks"], takeaways=total["takeaways"], pp_opps=3.0))
            for rows in box.values():
                for r in rows:
                    for c in ("sog", "hits", "blocks", "takeaways"):
                        r[c] = np.nan if r[c] == 0 else r[c]                 # la API calla los ceros
                    pg.append(r)
    return pd.DataFrame(tg), pd.DataFrame(pg)


@pytest.fixture(scope="module")
def world():
    cfg = load_sport("nhl")
    tg, pg = gold()
    games, table, tg, pg = check.prepare(cfg, tg, pg, None, None, PARAMS.min_games)
    ok = check.evaluable_games(table, games)
    prod = check.production(cfg, pg, tg, games, ok)
    walk = check.engine_walk(table, tg, games, ok, PARAMS)
    return dict(cfg=cfg, tg=tg, pg=pg, games=games, table=table, ok=ok, prod=prod, walk=walk,
                units=check.assemble(table, prod, walk, PARAMS.min_games))


# ----------------------------------------------------------------------------- métricas

def test_lines_are_the_ones_near_the_player_level():
    u = pd.DataFrame({"game_id": [1, 1], "player_id": [7, 8], "m0": [1.6, 0.2], "y": [2.0, 0.0], "hoy": [1.6, 0.2], "alpha": 0.0})
    rows = check.line_rows(u, (1.5, 2.5, 3.5), ("hoy",))
    seven = rows[rows["player_id"] == 7]
    assert list(seven["line"]) == [1.5, 2.5] and list(seven["main"]) == [True, False] and list(seven["y"]) == [1.0, 0.0]
    assert seven["hoy"].iloc[0] == pytest.approx(poisson.sf(1, 1.6))
    assert rows[rows["player_id"] == 8].empty                                 # con 0,2 por partido ninguna línea es realista


def test_interval_resamples_whole_games_and_repeats_exactly():
    diff, games = np.r_[np.full(50, -0.1), np.full(50, 0.3)], np.repeat([1, 2], 50)
    mean, lo, hi = check.boot(diff, games, n=500)
    assert mean == pytest.approx(0.1) and (lo, hi) == (-0.1, 0.3)             # con dos partidos, o sale uno o el otro
    assert check.boot(diff, games, n=500) == (mean, lo, hi)
    rng = np.random.default_rng(1)
    many = check.boot(rng.normal(-0.05, 0.1, 4000), np.repeat(np.arange(200), 20))
    assert many[1] < many[0] < many[2] < 0


def test_a_perfect_model_beats_a_coin_and_the_interval_excludes_zero():
    y = np.tile([1.0, 0.0], 100)
    rows = pd.DataFrame({"game_id": np.repeat(np.arange(20), 10), "y": y, "hoy": 0.5, "completo": np.where(y == 1, 0.999, 0.001)})
    t = check.compare(rows, ("hoy", "completo")).set_index("model")
    assert t.loc["hoy", "brier"] == pytest.approx(0.25) and t.loc["completo", "d_br"] == pytest.approx(-0.25, abs=1e-3)
    assert t.loc["completo", "ll_hi"] < 0 and np.isnan(t.loc["hoy", "d_ll"]) and t.loc["hoy", "games"] == 20


def test_calibration_and_count_interval_coverage():
    rng = np.random.default_rng(2)
    p = rng.uniform(0.05, 0.95, 20000)
    cal = check.calibration(pd.DataFrame({"y": (rng.random(20000) < p).astype(float), "completo": p}), "completo")
    assert len(cal) == 10 and np.abs(cal["says"] - cal["happens"]).max() < 0.04
    mu = rng.uniform(0.5, 4.0, 20000)
    u = pd.DataFrame({"y": rng.poisson(mu).astype(float), "completo": mu, "alpha": 0.0})
    assert 0.90 <= check.interval_coverage(u) <= 0.97                         # conteos enteros: cubre algo más del 90 %


def test_dispersion_is_proposed_only_when_it_clearly_helps():
    rng = np.random.default_rng(3)
    mu = rng.uniform(0.5, 4.0, 8000)
    u = pd.DataFrame({"stat": np.repeat(["blocks", "sog"], 4000), "pos": "F", "game_id": np.tile(np.arange(400), 20),
                      "conjunto+entorno": mu, "y": np.r_[rng.negative_binomial(1 / 0.3, 1 / (1 + 0.3 * mu[:4000])), rng.poisson(mu[4000:])]})
    t = check.dispersion_table(u).set_index("stat")
    assert t.loc["blocks", "proposed"] == pytest.approx(0.3, abs=0.07) and t.loc["blocks", "gain"] > t.loc["blocks", "error"]
    assert t.loc["sog", "proposed"] == 0.0


# ----------------------------------------------------------------------------- de punta a punta, con datos inventados

def test_units_need_15_earlier_games_and_split_60_40_in_time(world):
    t, games = world["table"], world["games"]
    assert len(games) == 80 and len(world["ok"]) == 50                        # 15 días sin evaluar, 25 con dos partidos
    assert set(t.loc[t["game_id"] < 1500, "fold"]) == {"previo"} and t["gp_prior"].max() == 39
    order = t[t["game_ok"]].drop_duplicates("game_id").sort_values("start_utc")["fold"].tolist()
    assert order == ["validacion"] * 30 + ["prueba"] * 20
    assert not t["is_home"].isna().any() and (t["pos"] == "D").sum() == 2 * 4 * 40
    first = t[(t["player_id"] == 10)].sort_values("start_utc")
    assert np.isnan(first["m0_sog"].iloc[0]) and first["m0_sog"].iloc[2] == pytest.approx(first["sog"].iloc[:2].mean())


def test_gold_as_it_is_gives_what_the_measurement_used(world):
    """Con la pretemporada guardada delante (como en Gold), la tabla de patinadores y la cuenta de partidos de cada
    equipo que hacen los módulos por sí solos son las de la medición, que quita la pretemporada antes."""
    tg, pg = gold()
    pre_tg, pre_pg = gold(days=5, seed=9)
    for d in (pre_tg, pre_pg):
        d["game_id"], d["in_model"], d["start_utc"] = d["game_id"] + 900000, 0, d["start_utc"] - pd.Timedelta(days=10)
    raw_tg, raw_pg = pd.concat([pre_tg, tg], ignore_index=True), pd.concat([pre_pg, pg], ignore_index=True)
    table = world["table"]
    as_it_is = check.SF.skater_table(world["cfg"], raw_pg, raw_tg)
    pd.testing.assert_frame_equal(as_it_is, table[list(as_it_is.columns)])
    first = world["games"].groupby("day")["start_utc"].min()
    for game in (world["ok"].iloc[0], world["ok"].iloc[-1]):                  # el primer partido evaluable y el último
        before = raw_tg[raw_tg["start_utc"] < first[game["day"]]]
        ctx = SE.default_context(before, int(game["home_id"]), int(game["away_id"]), True, PARAMS)
        counted = table[(table["game_id"] == game["game_id"]) & (table["team_id"] == game["home_id"])].iloc[0]
        assert (ctx.team_games, ctx.opponent_games) == (counted["team_prior"], counted["opp_prior"])
    assert world["ok"].iloc[0]["game_id"] == 1500 and ctx.team_games == 39    # 15 y 39 de temporada, nunca 20 ni 44


def test_today_is_the_real_dossier_called_with_earlier_games_only(world):
    cfg, tg, pg, games, prod = (world[k] for k in ("cfg", "tg", "pg", "games", "prod"))
    game = world["ok"].iloc[-1]
    start = games.loc[games["day"] == game["day"], "start_utc"].min()
    real = {p["player_id"]: p for p in players(cfg, pg[pg["start_utc"] < start], tg[tg["start_utc"] < start], int(game["home_id"]), "x")}
    mine = prod[(prod["game_id"] == game["game_id"]) & (prod["team_id"] == game["home_id"])]
    sog = mine[mine["stat"] == "sog"].set_index("player_id")["prod"]
    assert len(sog) == 7 and all(sog[pid] == pytest.approx(real[pid]["stats"]["sog"]["proj"]) for pid in sog.index if pid % 10 != 9)
    assert mine.loc[(mine["stat"] == "blocks") & (mine["player_id"] % 10 != 9), "prod"].notna().all()   # método de hoy ampliado
    assert check.verify_production(cfg, pg, tg, games, world["ok"], team_games=2) > 0


def test_walk_never_uses_the_day_it_predicts_or_later(world):
    table, changed_from = world["table"].copy(), 3700
    table.loc[table["game_id"] >= changed_from, ["sog", "minutes"]] *= 3.0
    again = check.engine_walk(table, world["tg"], world["games"], world["ok"], PARAMS)
    cols = ["simple", "conjunto", "caja", "mult", "posición"]
    key = ["game_id", "team_id", "player_id", "stat"]
    a, b = world["walk"].set_index(key)[cols], again.set_index(key)[cols]
    seen = a.index.get_level_values("game_id") <= changed_from + 99           # hasta el día cambiado, lo cambiado no se ha visto
    pd.testing.assert_frame_equal(a[seen], b[seen])
    later = a.index.get_level_values("game_id") >= changed_from + 100
    assert not np.allclose(a.loc[later, "conjunto"], b.loc[later, "conjunto"])


def test_game_context_never_uses_the_day_it_predicts_or_later(world):
    """El entorno del partido sale de la tabla de EQUIPOS: cambiar ahí un día y los siguientes no puede mover nada
    de lo que se predijo hasta ese día (la prueba de arriba solo cambia la tabla de jugadores y no lo vería)."""
    tg, changed_from = world["tg"].copy(), 3700
    tg.loc[tg["game_id"] >= changed_from, ["goals_final", "blocks"]] *= 3.0   # lo que mueve el entorno: goles y bloqueos
    again = check.engine_walk(world["table"], tg, world["games"], world["ok"], PARAMS)
    key = ["game_id", "team_id", "player_id", "stat"]
    a, b = world["walk"].set_index(key)["mult"], again.set_index(key)["mult"]
    assert a.ne(1.0).any()                                                    # el entorno mueve algo: la prueba mira algo real
    seen = a.index.get_level_values("game_id") <= changed_from + 99           # hasta el día cambiado, lo cambiado no se ha visto
    pd.testing.assert_series_equal(a[seen], b[seen])
    later = a.index.get_level_values("game_id") >= changed_from + 100
    moved = a.index.get_level_values("stat").isin(["points", "assists", "goals", "blocks"])
    assert not np.allclose(a[later & moved], b[later & moved])


def test_every_model_is_measured_on_the_same_units_and_the_report_names_each_market(world):
    u = world["units"]
    assert set(check.MODELS) <= set(u.columns) and u["y"].notna().all() and (u["fold"] != "previo").all()
    assert u.loc[u["stat"] == "blocks", "mult"].ne(1.0).any() and u.loc[u["stat"] == "sog", "mult"].eq(1.0).all()
    assert u["model"].str.endswith("conjunto-caja").all()                     # sin jugada a jugada se dice
    text = check.report(u, PARAMS, "validacion") + check.report(u, PARAMS, "prueba")
    assert all(label in text for label in check.LABELS.values()) and "30 partidos" in text and "20 partidos" in text
    assert "| completo |" in text and "calibración" in text


def test_staleness_says_how_far_an_old_league_reference_moves_the_main_line_probability(world):
    """Se le pasan las unidades SIN la columna de lo que pasó: la cuenta no mira resultados."""
    units = world["units"].drop(columns=["y"])
    t = check.staleness(world["table"], world["games"], world["ok"], units, PARAMS, ages=(1, 5), fold="prueba")
    assert list(t.columns) == ["stat", "age_days", "units", "mean_abs", "max_abs", "over_1_point"]
    assert list(t["stat"]) == ["sog"] * 3 + ["points"] * 3 + ["assists"] * 3 and list(t["age_days"]) == [0, 1, 5] * 3
    fresh, old = t[t["age_days"] == 0], t[t["age_days"] == 5]
    assert (fresh["max_abs"] < 1e-9).all()        # dos equipos + referencia del día = lo medido con la liga entera
    assert (old["mean_abs"] > 0).all() and (old["max_abs"] >= old["mean_abs"]).all() and (old["max_abs"] < 0.25).all()
    points = units[(units["fold"] == "prueba") & (units["stat"] == "points") & units["hoy"].notna()]
    own = poisson.sf(0, np.clip(points["m0"].to_numpy(float), 1e-6, None))    # la línea 0,5 con su media propia anterior
    assert t.loc[t["stat"] == "points", "units"].iloc[0] == int(((own >= 0.15) & (own <= 0.85)).sum()) > 0


def test_prediction_table_has_the_agreed_columns(world):
    pred = check.predictions(world["units"], PARAMS)
    assert list(pred.columns) == check.PREDICTION_COLUMNS
    assert set(pred["stat"]) == set(SE.STATS) and pred["prob_new"].between(0, 1).all()
    one = pred[(pred["stat"] == "sog") & pred["mean_today"].notna()].iloc[0]
    assert one["prob_today"] == pytest.approx(poisson.sf(int(one["line"]), one["mean_today"]))
    assert set(pred.loc[pred["stat"] == "sog", "line"]) == {1.5, 2.5, 3.5} and pred.groupby(["game_id", "player_id", "stat"])["main"].sum().eq(1).all()
