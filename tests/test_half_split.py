"""Goles por mitad: cada mitad es lo esperado del partido por su parte típica (`[goals] first_half_share`)."""
import pandas as pd
import pytest

from analysis import confidence as c
from analysis import league as lg
from analysis import models as m
from analysis.selection_football import football_cfg
from tests.test_confidence import _synthetic_team, _weights

HALVES = ("ht", "2h")
SIDES = ("lam_home", "lam_away")


def _markets(home, away, settings=None):
    return c.compute_all_markets(home, away, _weights(len(home)), _weights(len(away)), settings or c.MarketSettings(),
                                 home_name="Local", away_name="Visita")


def _all_goals_before_the_break(team):
    """Los mismos marcadores finales, con todos los goles en el primer tiempo."""
    return team.assign(goals_ht_for=team.goals_for, goals_ht_against=team.goals_against, goals_2h_for=0, goals_2h_against=0)


def _half_goal_probs(markets):
    rows = markets[markets.variant.isin(["mezcla", "goles"]) & markets.market_key.str.startswith(("ht.", "2h.", "htft."))]
    return rows.set_index(["market_key", "variant"]).prob.sort_index()


def test_the_share_is_one_number_in_the_config():
    share = football_cfg().raw["goals"]["first_half_share"]
    assert m.first_half_goal_share() == share
    assert 0.40 < share < 0.48                      # en las grandes ligas cae en el 1T entre el 42 % y el 46 % de los goles


def test_each_half_is_the_full_match_times_its_share():
    _table, aux = _markets(_synthetic_team(1), _synthetic_team(2))
    share, lam = m.first_half_goal_share(), aux["lambdas"]
    assert list(lam) == ["ft", "ht", "2h"] and all(list(lam[p]) == ["goles", "mezcla"] for p in HALVES)
    for variant in ("goles", "mezcla"):
        for who in SIDES:
            full = lam["ft"][variant][who]
            assert lam["ht"][variant][who] == pytest.approx(share * full)
            assert lam["2h"][variant][who] == pytest.approx((1 - share) * full)


def test_how_the_sample_split_its_goals_does_not_move_the_halves():
    """Entre equipos la parte del 1T no se distingue del azar: los mismos marcadores finales dan las mismas mitades."""
    home, away = _synthetic_team(1), _synthetic_team(2)
    usual, _aux = _markets(home, away)
    early, _aux = _markets(_all_goals_before_the_break(home), _all_goals_before_the_break(away))
    assert len(_half_goal_probs(usual)) > 100
    pd.testing.assert_series_equal(_half_goal_probs(usual), _half_goal_probs(early))


def test_halves_do_not_need_matches_with_half_data():
    home, away = _synthetic_team(1), _synthetic_team(2)
    _table, known = _markets(home, away)
    _table, unknown = _markets(home.assign(ht_available=0), away.assign(ht_available=0))
    for period in HALVES:
        for who in SIDES:
            assert unknown["lambdas"][period]["mezcla"][who] == pytest.approx(known["lambdas"][period]["mezcla"][who])
        assert unknown["lambdas"][period]["mezcla"]["available"]


def test_league_averages_and_fallbacks_read_the_same_share(monkeypatch):
    monkeypatch.setitem(football_cfg().raw["goals"], "first_half_share", 0.40)
    priors = lg.period_priors({"home": 1.5, "away": 1.0})
    assert priors["ht"] == pytest.approx((0.60, 0.40)) and priors["2h"] == pytest.approx((0.90, 0.60))
    first, second = m.rescale_halves((1.0, 2.0), (0.0, 0.0), (0.0, 0.0))        # sin goles por mitad en que apoyarse
    assert first == pytest.approx((0.40, 0.80)) and second == pytest.approx((0.60, 1.20))
    nothing = pd.DataFrame()
    assert m.first_half_share(nothing, [], nothing, []) == pytest.approx(0.40)
    _table, aux = _markets(_synthetic_team(1), _synthetic_team(2))
    assert aux["lambdas"]["ht"]["mezcla"]["lam_home"] == pytest.approx(0.40 * aux["lambdas"]["ft"]["mezcla"]["lam_home"])


def test_a_share_per_team_can_be_given(monkeypatch):
    """El remuestreo lo usa para mover la parte del 1T; el análisis normal no la pasa."""
    _table, aux = _markets(_synthetic_team(1), _synthetic_team(2), c.MarketSettings(first_half_share=(0.50, 0.30)))
    lam = aux["lambdas"]
    assert lam["ht"]["mezcla"]["lam_home"] == pytest.approx(0.50 * lam["ft"]["mezcla"]["lam_home"])
    assert lam["2h"]["mezcla"]["lam_away"] == pytest.approx(0.70 * lam["ft"]["mezcla"]["lam_away"])


def test_the_old_split_can_still_be_measured(monkeypatch):
    """«model» sigue estimando cada mitad con sus propios goles, para poder repetir la comparación."""
    monkeypatch.setattr(m, "HALF_SPLIT", "model")
    home, away = _synthetic_team(1), _synthetic_team(2)
    _table, usual = _markets(home, away)
    _table, early = _markets(_all_goals_before_the_break(home), _all_goals_before_the_break(away))
    lam = usual["lambdas"]
    assert early["lambdas"]["ht"]["mezcla"]["lam_home"] > lam["ht"]["mezcla"]["lam_home"]
    assert lam["ht"]["mezcla"]["lam_home"] + lam["2h"]["mezcla"]["lam_home"] == pytest.approx(lam["ft"]["mezcla"]["lam_home"])
    assert lam["ht"]["mezcla"]["lam_home"] != pytest.approx(m.first_half_goal_share() * lam["ft"]["mezcla"]["lam_home"])
