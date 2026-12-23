"""Valores típicos del motor de equipos NBA, medidos con partidos anteriores (`sports/basketball/team_typical.py`)."""
import dataclasses
import tomllib

import numpy as np
import pandas as pd
import pytest

from sports.basketball import team_engine as TE
from sports.basketball import team_typical as TT
from tests.test_nba_team_engine import AS_OF, PARAMS, league, table


def test_spread_between_teams_and_noise_come_out_of_the_games():
    """20 equipos que se separan 4 % en ataque, 3 % en defensa y 2 % en ritmo, con ventaja de local de 3 %."""
    rng = np.random.default_rng(11)
    attack, defence, pace = (dict(zip(range(1, 21), rng.normal(0.0, sd, 20))) for sd in (0.04, 0.03, 0.02))
    t = league(teams=20, rounds=57, attack=attack, defence=defence, pace=pace, edge=0.03, rng=rng)
    m = TT.measure_strength(TE.season_rows(t, AS_OF))
    assert set(m) == {"pace_tau", "pace_phi", "eff_edge", "eff_tau_attack", "eff_tau_defence", "eff_phi"}
    real = lambda effects: float(np.std(list(effects.values())))  # noqa: E731 - lo que de verdad se separaron los 20
    assert m["eff_tau_attack"] == pytest.approx(real(attack), abs=0.008) and 0.025 < m["eff_tau_attack"] < 0.055
    assert m["eff_tau_defence"] == pytest.approx(real(defence), abs=0.008) and m["pace_tau"] == pytest.approx(real(pace), abs=0.004)
    assert m["eff_edge"] == pytest.approx(0.03, abs=0.012)
    assert m["eff_phi"] == pytest.approx(1.0, abs=0.15) and m["pace_phi"] == pytest.approx(0.2, abs=0.05)


def test_equal_teams_get_almost_no_spread():
    m = TT.measure_strength(TE.season_rows(league(teams=20, rounds=38, rng=np.random.default_rng(3)), AS_OF))
    assert m["eff_tau_attack"] < 0.012 and m["eff_tau_defence"] < 0.012 and m["pace_tau"] < 0.004


def _pool():
    """Tres partidos: lo que el motor esperaba y lo que pasó, cuarto a cuarto."""
    t = table([(0, 1, 2, 100.0, 100.0, 98.0), (1, 3, 4, 100.0, 100.0, 104.0), (2, 1, 3, 100.0, 100.0, 100.0)])
    home = {1000: (30, 20, 25, 25), 1001: (25, 25, 30, 30), 1002: (20, 30, 25, 25)}
    away = {1000: (20, 30, 25, 25), 1001: (25, 25, 20, 20), 1002: (25, 25, 25, 15)}
    for game in home:
        for mine, theirs, mask in ((home, away, (t["game_id"] == game) & (t["is_home"] == 1)),
                                   (away, home, (t["game_id"] == game) & (t["is_home"] == 0))):
            t.loc[mask, list(TE.QUARTERS)] = mine[game]
            t.loc[mask, [f"opp_{q}" for q in TE.QUARTERS]] = theirs[game]
            t.loc[mask, ["pts", "pts_reg"]] = sum(mine[game])
            t.loc[mask, ["opp_pts", "opp_pts_reg"]] = sum(theirs[game])
    pool = pd.DataFrame({"game_id": [1000, 1001, 1002], "mu_home": [100.0, 104.0, 98.0], "mu_away": [100.0, 96.0, 102.0],
                         "pace": [100.0, 100.0, 100.0]})
    return TE.season_rows(t, AS_OF), pool


def test_distribution_is_what_the_engine_missed_in_earlier_games():
    rows, pool = _pool()
    m = TT.measure_distribution(pool, rows, PARAMS)
    assert m["shares"] == pytest.approx(np.array([145, 155, 150, 140]) / 590.0)
    totals = np.array([[50, 50, 50, 50], [50, 50, 50, 50], [45, 55, 50, 40]], float) - 200.0 * m["shares"]
    margins = np.array([[10, -10, 0, 0], [0, 0, 10, 10], [-5, 5, 0, 10]], float) - np.array([[0.0], [8.0], [-4.0]]) * m["shares"]
    assert m["cov_total"] == pytest.approx(totals.T @ totals / 3) and m["cov_margin"] == pytest.approx(margins.T @ margins / 3)
    assert m["pace_sd"] == pytest.approx(np.sqrt((4.0 + 16.0 + 0.0) / 3))
    assert m["pace_cov_total"] == pytest.approx(totals.T @ np.array([-2.0, 4.0, 0.0]) / 3)
    assert set(m) == {"shares", "cov_total", "cov_margin", "pace_sd", "pace_cov_total", "ot_points", "ot_points_sd",
                      "ot_margin_sd", "ot_home_win"}


def test_columns_that_gold_also_has_do_not_get_in_the_way():
    """Gold trae su propia columna `pace` (y muchas más): no se confunde con el ritmo que esperaba el motor."""
    rows, pool = _pool()
    plain = TT.measure_distribution(pool, rows, PARAMS)
    gold = TT.measure_distribution(pool, rows.assign(pace=0.0, mu_home=1.0, mu_away=2.0), PARAMS)
    assert gold["pace_sd"] == plain["pace_sd"] and np.array_equal(gold["pace_cov_total"], plain["pace_cov_total"])
    assert np.array_equal(gold["cov_total"], plain["cov_total"]) and np.array_equal(gold["cov_margin"], plain["cov_margin"])


def test_overtime_values_need_enough_tied_games():
    rows, pool = _pool()                                     # un solo empate a 100 (el primero): se quedan los de antes
    few = TT.measure_distribution(pool, rows, PARAMS)
    assert (few["ot_points"], few["ot_points_sd"], few["ot_margin_sd"]) == (24.0, 8.0, 6.0)
    assert few["ot_home_win"] == pytest.approx((0 + 10.0) / (1 + 20.0))            # empató y no ganó el local
    t = league(rounds=10)                                    # todos los partidos de equipos iguales, empatados a propósito
    tied = t["game_id"] % 5 == 0
    t.loc[tied, ["pts_reg", "opp_pts_reg"]] = 110.0
    t.loc[tied & (t["is_home"] == 1), ["pts", "opp_pts"]] = [122.0, 118.0]
    t.loc[tied & (t["is_home"] == 0), ["pts", "opp_pts"]] = [118.0, 122.0]
    rows = TE.season_rows(t, AS_OF)
    pool = pd.DataFrame({"game_id": rows["game_id"].unique(), "mu_home": 110.0, "mu_away": 110.0, "pace": 100.0})
    m = TT.measure_distribution(pool, rows, PARAMS)
    assert (m["ot_points"], m["ot_points_sd"], m["ot_margin_sd"]) == pytest.approx((20.0, 0.0, 4.0))
    assert m["ot_home_win"] == pytest.approx((8 + 10.0) / (8 + 20.0))


def test_typical_values_plug_into_the_engine_and_into_the_file():
    rng = np.random.default_rng(5)
    t = league(teams=10, rounds=36, attack={1: 0.05}, rng=rng)
    rows = TE.season_rows(t, AS_OF)
    pool = pd.DataFrame({"game_id": rows["game_id"].unique(), "mu_home": 111.0, "mu_away": 109.5, "pace": 100.0})
    params = TT.typical(PARAMS, rows, pool)
    assert params.last_n == PARAMS.last_n and params.eff_tau_attack != PARAMS.eff_tau_attack
    assert params.cov_total.shape == (4, 4) and (np.linalg.eigvalsh(params.cov_margin) > 0).all()
    assert TE.project(t, 1, 2, AS_OF, params).status == "ok"
    back = tomllib.loads(TT.to_toml(params))
    assert back["efficiency"]["tau_attack"] == pytest.approx(params.eff_tau_attack, abs=1e-4)
    assert back["efficiency"]["home_edge"] == pytest.approx(params.eff_edge, abs=1e-4)
    assert np.array(back["quarters"]["cov_margin"]) == pytest.approx(params.cov_margin, abs=0.01)
    assert back["quarters"]["shares"] == pytest.approx(list(params.shares), abs=1e-4)
    assert back["possessions"]["sd"] == pytest.approx(params.pace_sd, abs=0.01) and set(back["overtime"]) == {
        "points", "points_sd", "margin_sd", "home_win"}
