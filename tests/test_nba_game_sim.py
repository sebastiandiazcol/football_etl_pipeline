"""Simulación conjunta de un partido NBA (`sports/basketball/game_sim.py`): lo que tiene que cumplirse en CADA partido
simulado (los minutos suman, los jugadores suman a su equipo, el partido es la suma de sus cuartos), que las mismas
entradas dan los mismos números y que las lecturas de jugador se parecen a las del motor de jugadores."""
import dataclasses

import numpy as np
import pytest

from sports.basketball import player_engine as pe
from sports.basketball import team_engine as TE
from sports.basketball import team_markets as TM
from tests.test_nba_player_bridge import NO_AST, SHORT, STAR, START, world

RUNS = 6000


def team(mu_home=113.0, mu_away=108.0):
    par = TM.load_published().params
    return TE.TeamProjection("ok", "prueba", home_id=10, away_id=1, n_home=30, n_away=30, pace=99.0, pace_se=1.0,
                             ppp_home=mu_home / 99, ppp_away=mu_away / 99, mu_home=mu_home, mu_away=mu_away, se_home=2.0,
                             se_away=2.0, params=par)


@pytest.fixture(scope="module")
def players():
    tg, pg = world()
    par = pe.load_params()
    ctx = pe.default_context(tg, 10, 1, START.replace(tzinfo=None), game_id=999, max_games=par.max_games)
    return pe.project_game(pg, tg, ctx, par)


@pytest.fixture(scope="module")
def sim(players):
    from sports.basketball import game_sim as gs

    return gs.simulate(team(), players, gs.seed_for(999, 10, 1, START), runs=RUNS)


def test_the_team_run_is_the_team_samplers_own(sim):
    from sports.basketball import game_sim as gs

    drawn = team().draw(RUNS, gs.seed_for(999, 10, 1, START))
    assert np.array_equal(sim.teams[10].points, drawn["home_final"]) and np.array_equal(sim.teams[1].points, drawn["away_final"])
    assert np.array_equal(sim.overtime, drawn["overtime"])


def test_every_run_adds_up(sim):
    for tid in (10, 1):
        t = sim.teams[tid]
        assert np.allclose(t.minutes.sum(axis=1), 240 + 25 * sim.overtime)
        assert (t.minutes >= 0).all() and (t.minutes <= 48 + 5 * sim.overtime[:, None] + 1e-9).all()
        assert np.array_equal(3 * t.made["fg3m"].sum(1) + 2 * t.made["fg2m"].sum(1) + t.made["ftm"].sum(1), t.points)
        assert np.array_equal(t.quarters.sum(axis=1)[~sim.overtime], t.points[~sim.overtime])
        assert (t.points[sim.overtime] >= t.quarters.sum(axis=1)[sim.overtime]).all()
        assert (t.made["ast"].sum(1) <= t.made["fg3m"].sum(1) + t.made["fg2m"].sum(1)).all()
        for counts in t.made.values():
            assert (counts >= 0).all() and (counts[~t.active] == 0).all()
        assert (t.minutes[~t.active] == 0).all() and (t.active.sum(axis=1) >= 8).all()
    assert (sim.teams[10].points != sim.teams[1].points).all()


def test_combined_markets_are_the_sum_of_their_parts_in_every_run(sim):
    pra = sim.counts(STAR, "pra")
    assert np.array_equal(pra, sim.counts(STAR, "pts") + sim.counts(STAR, "reb") + sim.counts(STAR, "ast"))
    assert np.array_equal(sim.counts(STAR, "pr") + sim.counts(STAR, "ast"), pra)


def test_same_inputs_same_numbers_and_the_seed_comes_from_the_game(players):
    from sports.basketball import game_sim as gs

    a, b = (gs.simulate(team(), players, gs.seed_for(999, 10, 1, START), runs=500) for _ in range(2))
    assert np.array_equal(a.counts(STAR, "pts"), b.counts(STAR, "pts"))
    assert gs.seed_for(999, 10, 1, START) != gs.seed_for(998, 10, 1, START)
    assert gs.seed_for(None, 10, 1, START) == gs.seed_for(0, 10, 1, START) != gs.seed_for(None, 1, 10, START)


def test_player_lines_stay_near_the_engine_when_the_team_scores_what_its_players_add_up_to(players):
    """Con los puntos del equipo iguales a lo que suman sus jugadores, la simulación no mueve la media de nadie más que un poco."""
    from sports.basketball import game_sim as gs

    bench = [next(p for p in players if p.player_id == t * 100 + 5) for t in (10, 1)]      # al equipo de mentira le faltan 36 minutos
    real = {p.player_id for p in players if p.status == "ok"}
    players = players + [dataclasses.replace(p, player_id=p.player_id + 50 * i, minutes=18.0, usual=18.0,
                                             minutes_nodes=p.minutes_nodes * 18.0 / p.minutes) for p in bench for i in (1, 2)]
    own = {t: sum(p.minutes * (3 * p.rates["fg3m"] + 2 * p.rates["fg2m"] + p.rates["ftm"]) for p in players if p.team_id == t)
           * 240 / sum(p.minutes for p in players if p.team_id == t) for t in (10, 1)}
    s = gs.simulate(team(own[10], own[1]), players, 5, runs=RUNS)
    for p in players:
        if p.player_id not in real:
            continue
        for stat in ("reb", "fg3m", "pts"):
            assert s.mean(p.player_id, stat) == pytest.approx(p.stats[stat].mean, rel=0.08, abs=0.15), (p.player_id, stat)


def test_a_blowout_cuts_the_starters_minutes(sim):
    t = sim.teams[10]
    gap = np.abs(t.quarters.sum(1) - sim.teams[1].quarters.sum(1))
    star = t.minutes[:, t.ids.index(STAR)]
    assert star[gap <= 5].mean() - star[gap >= 20].mean() > 1.0


def test_players_without_probability_or_without_a_piece_have_no_reading(sim):
    assert sim.prob_over(SHORT, "pts", 10.5) is None and sim.prob_over(NO_AST, "ast", 1.5) is None
    assert sim.prob_over(424242, "pts", 10.5) is None
    assert sim.prob_over(NO_AST, "pts", 1.5) is not None


def test_probability_counts_only_the_runs_in_which_he_plays(sim):
    t = sim.teams[10]
    j = t.ids.index(STAR)
    pts = 3 * t.made["fg3m"][:, j] + 2 * t.made["fg2m"][:, j] + t.made["ftm"][:, j]
    assert sim.prob_over(STAR, "pts", 20.5) == pytest.approx((pts[t.active[:, j]] > 20.5).mean())


def test_the_runs_agree_with_the_published_full_game_markets():
    """20.000 partidos contra las fórmulas de esos mismos mercados: a menos de 1,5 puntos porcentuales."""
    from sports.basketball import game_sim as gs

    p = team()
    d = p.draw(gs.load_params().runs, 7)
    margin, total = d["home_final"] - d["away_final"], d["home_final"] + d["away_final"]
    for got, asked in ((margin > 0, ("moneyline", "game", "home", None)), (margin > 5.5, ("spread", "game", "home", -5.5)),
                       (total > 221.5, ("total", "game", "over", 221.5)), (d["home_final"] > 112.5, ("team_total_home", "game", "over", 112.5)),
                       (d["away_final"] > 108.5, ("team_total_away", "game", "over", 108.5))):
        assert got.mean() == pytest.approx(p.market_prob(*asked), abs=0.015), asked


def test_no_team_projection_or_too_few_players_means_no_simulation(players):
    from sports.basketball import game_sim as gs

    bad = dataclasses.replace(team(), status="muestra_insuficiente")
    assert gs.simulate(bad, players, 1, runs=100) is None
    assert gs.simulate(team(), [p for p in players if p.team_id == 10], 1, runs=100) is None
