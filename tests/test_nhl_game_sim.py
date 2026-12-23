"""Simulación conjunta de un partido de NHL (`sports/hockey/game_sim.py`): lo publicado no se mueve y todo cuadra en
cada simulación. Datos inventados, sin red."""
import numpy as np
import pytest

from sports.hockey import game_sim as GS
from sports.simple_model import Projection, market_prob

SHARES = (0.30, 0.35, 0.35)
MEANS = [(3.1, 3.0), (3.9, 2.4), (2.2, 3.7), (2.5, 2.5), (4.3, 3.6)]
TOLERANCE = 5e-4                                     # 0,05 puntos porcentuales


def proj(mu_h=3.2, mu_a=2.9, **more):
    base = dict(q_ot_home=0.53, tie_ratio=1.1, n_h=30, n_a=30, se_h=0.2, se_a=0.2, margin_shift=0.408, margin_games=384,
                margin_until="2026-12-20")
    return Projection("ok", "poisson", mu_h, mu_a, **{**base, **more})


@pytest.fixture(scope="module")
def sim():
    return GS.simulate(proj(), SHARES, seed=4774905)


def full_game_markets():
    yield from (("moneyline", "game", s, None) for s in ("home", "away"))
    yield from (("match_3way", "regulation", s, None) for s in ("home", "draw", "away"))
    for scope in ("game", "regulation"):
        yield from (("spread", scope, s, x) for s in ("home", "away") for x in (-2.5, -2.0, -1.5, -1.0, 1.0, 1.5, 2.0, 2.5))
        yield from (("total", scope, s, x) for s in ("over", "under") for x in (3.5, 4.5, 5.5, 6.0, 6.5, 7.5, 8.5))
        yield from ((f, scope, s, x) for f in ("team_total_home", "team_total_away") for s in ("over", "under")
                    for x in (0.5, 1.5, 2.5, 3.0, 3.5, 4.5))


@pytest.mark.parametrize("means", MEANS)
@pytest.mark.parametrize("shift", [None, 0.408])
def test_the_runs_reproduce_every_published_full_game_market(means, shift):
    p = proj(*means, margin_shift=shift)
    s = GS.simulate(p, SHARES, seed=1)
    for market in full_game_markets():
        assert s.prob(*market) == pytest.approx(market_prob(p, *market), abs=TOLERANCE), market


def test_a_game_is_the_sum_of_its_periods_and_ties_are_broken_by_one_goal(sim):
    assert sim.runs == GS.RUNS == 20000
    assert sim.home.shape == sim.away.shape == (20000, 3) and (sim.home >= 0).all() and (sim.away >= 0).all()
    reg_h, reg_a = sim.goals("home", "regulation"), sim.goals("away", "regulation")
    assert (reg_h == sim.home.sum(axis=1)).all() and (reg_a == sim.away.sum(axis=1)).all()
    tied = reg_h == reg_a
    assert (sim.tiebreak[tied] != 0).all() and (sim.tiebreak[~tied] == 0).all()
    margin = sim.goals("home", "game") - sim.goals("away", "game")
    assert (np.abs(margin[tied]) == 1).all() and (margin[~tied] == (reg_h - reg_a)[~tied]).all()
    assert (sim.goals("home", "game") + sim.goals("away", "game") == reg_h + reg_a + tied).all()


def test_periods_keep_the_league_shares_and_the_empty_net_goals_fall_in_the_third(sim):
    goals = (sim.home + sim.away).sum(axis=0)
    assert goals / goals.sum() == pytest.approx(SHARES, abs=0.003)
    margin = sim.goals("home", "regulation") - sim.goals("away", "regulation")
    assert (sim.empty_net["home"] <= sim.home[:, 2]).all() and (sim.empty_net["away"] <= sim.away[:, 2]).all()
    assert not sim.empty_net["home"][margin <= 0].any() and not sim.empty_net["away"][margin >= 0].any()
    assert sim.empty_net["home"][margin == 2].mean() == pytest.approx(GS.EMPTY_NET[2], abs=0.02)


def test_same_inputs_same_numbers_and_another_game_other_runs():
    a, b, c = (GS.simulate(proj(), SHARES, seed=s) for s in (5, 5, 6))
    assert (a.home == b.home).all() and (a.away == b.away).all() and (a.tiebreak == b.tiebreak).all()
    assert (a.home != c.home).any()


def test_period_readers_count_runs(sim):
    h, a = sim.home[:, 0], sim.away[:, 0]
    assert sim.prob("total", "p1", "over", 1.5) == pytest.approx((h + a > 1.5).mean())
    assert sim.prob("team_total_away", "p1", "under", 0.5) == pytest.approx((a < 0.5).mean())
    assert sim.prob("spread", "p1", "away", 0.5) == pytest.approx((a + 0.5 > h).mean())
    assert sum(sim.prob("match_3way", "p1", s) for s in ("home", "draw", "away")) == pytest.approx(1.0)
    push = (h + a == 1).mean()                         # línea entera: gana entre los casos en que no se devuelve
    assert sim.prob("total", "p1", "over", 1.0) == pytest.approx((h + a > 1).mean() / (1 - push))


def test_what_nobody_modelled_has_no_probability(sim):
    assert sim.prob("moneyline", "p1", "home") is None           # con empate no se sabe cómo liquida la casa
    assert sim.prob("total", "h1", "over", 1.5) is None
    assert sim.prob("total", "p1", "over", None) is None
    assert sim.prob("player_sog", "game", "over", 2.5) is None


def test_without_a_usable_projection_there_is_no_simulation():
    assert GS.simulate(Projection("muestra_insuficiente", "poisson"), SHARES, seed=1) is None
    assert GS.simulate(Projection("ok", "normal", 110.0, 108.0), SHARES, seed=1) is None
