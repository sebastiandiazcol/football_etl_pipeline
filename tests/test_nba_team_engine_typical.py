"""Valores típicos del motor de equipos NBA, medidos con partidos anteriores (`sports/basketball/team_typical.py`)."""
import dataclasses
import tomllib

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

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
                      "ot_margin_sd", "ot_home_win", "ot_tie_ratio", "ot_ties", "ot_games"}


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


def test_tie_ratio_is_the_ties_seen_over_the_ties_of_the_curve_with_its_count():
    """30 partidos predichos a 100-100: 6 acabaron empatados y los otros 24 por 12 o por 20. Con esa dispersión la curva
    normal espera menos de un empate: el cociente lleva 10 empates «de liga» en cada lado para no fiarse de tan poco."""
    scores = [(100.0, 100.0)] * 6 + [(106.0, 94.0), (94.0, 106.0), (110.0, 90.0), (90.0, 110.0)] * 6
    rows = TE.season_rows(table([(day, 1 + day % 4, 5 + day % 3, hp, ap, 100.0) for day, (hp, ap) in enumerate(scores)]), AS_OF)
    pool = pd.DataFrame({"game_id": rows["game_id"].unique(), "mu_home": 100.0, "mu_away": 100.0, "pace": 100.0})
    m = TT.measure_distribution(pool, rows, PARAMS)
    sd = np.sqrt(24 * (144.0 + 400.0) / 2 / 30)
    assert np.sqrt(m["cov_margin"].sum()) == pytest.approx(sd)
    curve = 30 * (norm.cdf(0.5 / sd) - norm.cdf(-0.5 / sd))
    assert (m["ot_ties"], m["ot_games"]) == (6, 30) and 0.7 < curve < 0.9
    assert m["ot_tie_ratio"] == pytest.approx((6 + 10.0) / (curve + 10.0)) == pytest.approx(1.479, abs=1e-3)
    late = TT.measure_distribution(pool.iloc[10:], rows, PARAMS)          # sin predicción: el partido cuenta con la media de la liga
    wider = np.sqrt(20 * (144.0 + 400.0) / 2 / 20)
    assert (late["ot_ties"], late["ot_games"]) == (6, 30) and np.sqrt(late["cov_margin"].sum()) == pytest.approx(wider)
    assert late["ot_tie_ratio"] == pytest.approx((6 + 10.0) / (30 * (norm.cdf(0.5 / wider) - norm.cdf(-0.5 / wider)) + 10.0))
    lopsided = TT.measure_distribution(pool.assign(mu_home=130.0, mu_away=70.0), rows, PARAMS)      # se esperaban palizas por 60
    far = np.sqrt(24 * (144.0 + 400.0) / 2 / 30 + 3600.0)
    assert np.sqrt(lopsided["cov_margin"].sum()) == pytest.approx(far)
    assert lopsided["ot_tie_ratio"] == pytest.approx(
        (6 + 10.0) / (30 * (norm.cdf(-59.5 / far) - norm.cdf(-60.5 / far)) + 10.0))        # la curva mira el margen esperado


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
        "points", "points_sd", "margin_sd", "home_win", "tie_ratio", "ties", "games"}
    assert back["overtime"]["tie_ratio"] == pytest.approx(params.ot_tie_ratio, abs=1e-3)
    assert (back["overtime"]["ties"], back["overtime"]["games"]) == (params.ot_ties, params.ot_games) and params.ot_games == 180


def test_step_one_block_goes_to_the_file_and_comes_back(tmp_path):
    """Lo que imprime la herramienta para el paso 1 se pega en el archivo y `team_markets.load_published` lo lee."""
    from sports.basketball import team_markets as TM

    t = league(teams=10, rounds=36, rng=np.random.default_rng(6))
    rows = TE.season_rows(t, AS_OF)
    games = rows["game_id"].unique()
    engine = TT.typical(PARAMS, rows, pd.DataFrame({"game_id": games, "mu_home": 111.0, "mu_away": 109.5, "pace": 100.0}))
    other = TT.measure_distribution(pd.DataFrame({"game_id": games, "mu_home": 118.0, "mu_away": 104.0, "pace": 100.0}), rows, PARAMS)
    step_one = dataclasses.replace(engine, **other)
    text = TT.published_to_toml(step_one, "otro-v2", 123, ("game", "h1"), 7.0, 12.0)
    assert text.splitlines()[0] == "[published]" and set(tomllib.loads(text)["published"]) == {
        "model", "k", "half_life_games", "shown_scopes", "games", "cov_total", "cov_margin", "possessions_cov_total", "tie_ratio"}
    head = ('[model]\nname = "x"\nlast_n = 40\nhalf_life_games = 15.0\nmin_games = 15\npace_level_half_life_days = 14.0\n'
            'timezone = "UTC"\n\n')
    path = tmp_path / "team.toml"
    path.write_text(head + TT.to_toml(engine) + "\n[blowout]\nthreshold = 15.0\n\n" + text, encoding="utf-8")
    s = TM.load_published(str(path))
    assert (s.means_model, s.games, s.shown_scopes, s.k, s.half_life) == ("otro-v2", 123, ("game", "h1"), 7.0, 12.0)
    assert s.params.cov_total == pytest.approx(step_one.cov_total, abs=0.006)
    assert s.params.cov_margin == pytest.approx(step_one.cov_margin, abs=0.006)
    assert not np.allclose(s.params.cov_margin, engine.cov_margin, atol=1.0)        # la del paso 1, no la del motor
    assert s.params.pace_cov_total == pytest.approx(step_one.pace_cov_total, abs=0.006)
    assert s.params.ot_tie_ratio == pytest.approx(step_one.ot_tie_ratio, abs=6e-4)
    assert s.params.shares == pytest.approx(engine.shares, abs=6e-5) and s.params.ot_games == 180
