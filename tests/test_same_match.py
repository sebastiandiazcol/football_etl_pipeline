"""Combinadas del mismo partido leídas de las vueltas de la simulación, con los jugadores dentro (`analysis/same_match.py`)."""
import numpy as np
import pandas as pd
import pytest
from scipy.stats import poisson

from analysis import match_sim as sim
from analysis import models, parlays
from analysis import same_match as sm

HOME, AWAY = 10, 20
MEAN = {"shots": (14.0, 10.0), "sot": (5.0, 3.5), "corners": (5.5, 4.0), "fouls": (12.0, 13.0), "cards": (2.0, 2.4)}


def _player(name, team, shots, sot, goal, foul=1.0, card=0.15, **extra):
    tail = lambda mean, k: float(poisson.sf(k - 1, mean))  # noqa: E731
    return {"player_name": name, "team_id": team, "available": True, "p_goal": 1 - np.exp(-goal), "p_card": card,
            **{f"p_shot_{k}": tail(shots, k) for k in (1, 2, 3)}, **{f"p_sot_{k}": tail(sot, k) for k in (1, 2)},
            **{f"p_foul_{k}": tail(foul, k) for k in (1, 2)}, **extra}


PLAYERS = pd.DataFrame([_player("Nueve Uno", HOME, 3.0, 1.2, 0.45), _player("Diez Dos", HOME, 2.2, 0.8, 0.25),
                        _player("Rival Tres", AWAY, 2.5, 0.9, 0.30), _player("Lesionado", HOME, 2.0, 0.7, 0.2, available=False),
                        _player("Sin Numero", HOME, np.nan, np.nan, np.nan)])


@pytest.fixture(scope="module")
def match():
    pmf = lambda mean: poisson.pmf(np.arange(45), mean)  # noqa: E731
    counts = {f: sim.CountInputs(pmf(h), pmf(a)) for f, (h, a) in MEAN.items()}
    runs = sim.simulate(sim.MatchInputs(goal_table=models.dixon_coles_matrix(1.6, 1.1), counts=counts, seed=7))
    return sm.SameMatch(runs, PLAYERS, HOME, AWAY)


def _published(match, legs):
    out = {}
    for key in legs:
        leg = match._leg(key)
        out[key] = match.runs.prob(key) if leg is None else float(match._target(leg[0], leg[1])[leg[2]:].sum())
    return out


def _joint(match, *legs):
    probs = _published(match, legs)
    return match.joint(legs, probs), float(np.prod(list(probs.values())))


def test_single_probabilities_of_the_players_do_not_move(match):
    wanted = [(name, kind) for name in ("nueve uno", "diez dos", "rival tres") for kind in sm.ORDER]
    drawn = match._draw(wanted)
    for (name, kind), value in drawn.items():
        target = match._target(name, kind)
        seen = np.bincount(value, minlength=len(target)) / match.runs.n
        assert np.abs(seen - target).max() < 0.002, (name, kind)
    assert len(drawn) == len(wanted)


def test_players_never_have_more_than_their_team(match):
    drawn = match._draw([("nueve uno", "shots"), ("diez dos", "shots"), ("rival tres", "sot")])
    assert (drawn["nueve uno", "shots"] + drawn["diez dos", "shots"] <= match.runs._pair("shots", "ft")[sim.HOME]).all()
    assert (drawn["rival tres", "sot"] <= np.minimum(match.runs._pair("sot", "ft")[sim.AWAY], drawn["rival tres", "shots"])).all()


def test_two_teammates_share_the_same_shots():
    """Equipo que remata poco y dos jugadores que se llevan casi todo: lo que remata uno no lo remata el otro."""
    pmf = poisson.pmf(np.arange(30), 4.0)
    runs = sim.simulate(sim.MatchInputs(goal_table=models.dixon_coles_matrix(1.0, 1.0), counts={"shots": sim.CountInputs(pmf, pmf)}, seed=3))
    pair = pd.DataFrame([_player("Uno", HOME, 1.7, 0.5, 0.2), _player("Otro", HOME, 1.7, 0.5, 0.2), _player("Rival", AWAY, 1.7, 0.5, 0.2)])
    match = sm.SameMatch(runs, pair, HOME, AWAY)
    drawn = match._draw([("uno", "shots"), ("otro", "shots")])
    assert (drawn["uno", "shots"] + drawn["otro", "shots"] <= runs._pair("shots", "ft")[sim.HOME]).all()


def test_a_player_goes_with_his_own_team_and_not_with_the_rival(match):
    own, product = _joint(match, "player.shots.nueve uno.3", "count.shots_home.13.5.over")
    assert own.how == "vueltas" and own.prob > product * 1.10
    rival, product = _joint(match, "player.shots.nueve uno.3", "count.shots_away.9.5.over")
    assert rival.prob < product


def test_a_scorer_goes_with_his_shots_on_target_and_with_his_team_winning(match):
    scored = match._draw([("nueve uno", "goal")])
    assert (scored["nueve uno", "sot"][scored["nueve uno", "goal"] == 1] >= 1).mean() > 0.95
    both, product = _joint(match, "player.goal.nueve uno.1", "ft.1x2.1")
    assert both.prob > product * 1.10


def test_the_same_ticket_gives_the_same_number_in_any_order(match):
    legs = ["player.shots.nueve uno.2", "player.shots.diez dos.2", "count.shots_home.13.5.over"]
    probs = _published(match, legs)
    assert match.joint(legs, probs) == match.joint(legs[::-1], probs)


def test_published_probabilities_rule_and_the_result_stays_inside_the_possible(match):
    legs = ["player.shots.nueve uno.1", "count.shots_home.13.5.over"]
    probs = {legs[0]: 0.95, legs[1]: 0.40}
    got = match.joint(legs, probs).prob
    assert 0.35 <= got <= 0.40


def test_a_leg_the_runs_cannot_read_is_multiplied_and_says_so(match):
    legs = ["player.shots.nueve uno.2", "count.shots_home.13.5.over", "count.red_card.yes"]
    probs = {**_published(match, legs[:2]), legs[2]: 0.2}
    got = match.joint(legs, probs)
    assert got.how == "multiplicada"
    assert got.prob == pytest.approx(match.joint(legs[:2], probs).prob * 0.2)
    assert match.joint(legs[1:], probs) == sm.Joint(pytest.approx(probs[legs[1]] * 0.2), "multiplicada")


def test_legs_that_cannot_happen_together_give_zero(match):
    assert _joint(match, "count.shots_home.13.5.over", "count.shots_home.13.5.under")[0].prob == 0.0


def test_unavailable_players_and_players_without_a_number_are_not_read(match):
    assert "lesionado" not in match.players
    probs = {"player.shots.sin numero.1": 0.5, "ft.1x2.1": 0.5}
    assert match.joint(list(probs), probs) == sm.Joint(0.25, "multiplicada")


def test_parlays_keep_the_exact_table_for_goals_and_use_the_runs_for_the_rest(match):
    mats = {"ft": models.dixon_coles_matrix(1.6, 1.1)}
    goals = ["ft.1x2.1", "ft.ou.2.5.over"]
    assert parlays.joint(goals, mats, {}, match) == (parlays.joint_probability(goals, mats, {})[0], "exacta")
    legs = ["ft.1x2.1", "count.sot_home.4.5.over"]
    probs = _published(match, legs)
    assert parlays.joint(legs, mats, probs, match) == tuple(match.joint(legs, probs))
    assert parlays.joint(legs, mats, probs, None) == (parlays.joint_probability(legs, mats, probs)[0], "multiplicada")
