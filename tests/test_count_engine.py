"""Motor de conteos de fútbol: regresión con los últimos partidos de los dos equipos (`analysis/count_engine.py`)."""
import copy

import numpy as np
import pandas as pd
import pytest

from analysis import count_engine as CE

LEAGUE, CUP = 1, 2


def sample(team, rivals, shots, allowed, first_match=0, home=None, **extra):
    """Muestra de un equipo como la de `loaders.load_team_sample`: del partido más viejo al más nuevo."""
    n = len(rivals)
    d = pd.DataFrame({
        "match_id": np.arange(n) + first_match, "team_id": team, "opponent_id": rivals, "competition_tier": LEAGUE,
        "is_home": [i % 2 for i in range(n)] if home is None else home, "rank_recent": np.arange(n)[::-1], "stats_missing": 0,
        "total_shots_for": np.broadcast_to(np.asarray(shots, float), n), "total_shots_against": np.broadcast_to(np.asarray(allowed, float), n)})
    for base, part in (("shots_on_target", 0.35), ("corners", 0.4)):
        for side in ("for", "against"):
            d[f"{base}_{side}"] = (d[f"total_shots_{side}"] * part).round()
    return d.assign(**extra)


@pytest.fixture
def pair():
    """El local remata 18 y recibe 8; el visitante remata 10 y recibe 14. Rivales distintos."""
    return sample(1, range(10, 22), 18, 8), sample(2, range(30, 42), 10, 14, first_match=100)


def mean(engine, side, family="shots", period="ft"):
    return engine.moments(family, period)[side][0]


def test_expected_counts_follow_both_teams(pair):
    e = CE.build(*pair, LEAGUE)
    assert not e.skipped and e.note() is None
    assert 18.0 < mean(e, "home") < 22.0 and 6.5 < mean(e, "away") < 10.0       # de local, y contra quien deja rematar 14
    assert e.own_mean["shots"] == pytest.approx((18.0, 10.0))
    for family in ("sot", "corners"):
        assert mean(e, "home", family) > mean(e, "away", family)


def test_home_edge_shows_up_when_both_teams_are_equal():
    same = (sample(1, range(10, 22), 12, 12), sample(2, range(30, 42), 12, 12, first_match=100))
    e = CE.build(*same, LEAGUE)
    assert mean(e, "home") / mean(e, "away") == pytest.approx(np.exp(CE.config()["home_edge"]), rel=0.01)


def test_shared_weak_rivals_take_merit_away():
    """El local remata 18 contra equipos que también dejan rematar 18 al visitante: su mérito es menor que si no se supiera."""
    away = sample(2, [10, 11, 12, 13, 14, 15, 50, 51, 52, 53, 54, 55], [18] * 6 + [8] * 6, 12, first_match=100)
    known = CE.build(sample(1, [10, 11, 12, 13, 14, 15] * 2, 18, 12), away, LEAGUE)
    unknown = CE.build(sample(1, range(20, 32), 18, 12), away, LEAGUE)
    assert mean(known, "home") < mean(unknown, "home") - 0.3


def test_match_between_both_teams_counts_once(pair):
    home, away = pair
    home.loc[11, ["match_id", "opponent_id", "is_home"]] = [500, 2, 1]
    away.loc[11, ["match_id", "opponent_id", "is_home", "total_shots_for", "total_shots_against"]] = [500, 1, 0, 8, 18]
    away["shots_on_target_for"], away["shots_on_target_against"] = home["shots_on_target_against"], home["shots_on_target_for"]
    away["corners_for"], away["corners_against"] = home["corners_against"], home["corners_for"]
    both, once = CE.build(home, away, LEAGUE), CE.build(home, away.iloc[:11], LEAGUE)
    assert both.log_means["shots"] == pytest.approx(once.log_means["shots"], abs=1e-9)


@pytest.mark.parametrize("how", ["sin dato", "sin estadísticas"])
def test_unknown_stats_are_left_out_instead_of_counting_as_zero(pair, how):
    home, away = pair
    broken = home.copy()
    if how == "sin dato":
        broken.loc[11, ["total_shots_for", "total_shots_against"]] = np.nan
    else:
        broken.loc[11, "stats_missing"] = 1
        broken.loc[11, ["total_shots_for", "total_shots_against"]] = 0
    assert CE.build(broken, away, LEAGUE).log_means["shots"] == pytest.approx(
        CE.build(home.iloc[:11], away, LEAGUE).log_means["shots"], abs=1e-9)


def test_rival_without_id_does_not_break_it(pair):
    home, away = pair
    home["opponent_id"] = home["opponent_id"].astype(float)
    home.loc[3, "opponent_id"] = np.nan
    assert not CE.build(home, away, LEAGUE).skipped


def test_when_it_does_not_apply_it_says_why(pair, monkeypatch):
    home, away = pair
    assert all("liga" in why for why in CE.build(home, away, CUP).skipped.values())
    few = CE.build(home.tail(7), away, LEAGUE)
    assert set(few.skipped) == set(CE.FAMILIES) and "8 partidos" in few.skipped["shots"]
    assert few.moments("shots") is None and few.note() == "Remates, tiros a puerta y córners con el promedio de siempre: menos de 8 partidos con el dato"
    home["corners_for"] = np.nan                                    # solo falta una familia: las otras siguen
    partial = CE.build(home, away, LEAGUE)
    assert set(partial.skipped) == {"corners"} and partial.note().startswith("Córners con el promedio de siempre")
    off = copy.deepcopy(CE.config())
    off["enabled"] = False
    monkeypatch.setattr(CE, "config", lambda: off)
    assert set(CE.build(home, away, LEAGUE).skipped) == set(CE.FAMILIES)


def test_unreliable_fit_is_skipped_not_raised(pair, monkeypatch, caplog):
    """El aviso al usuario va en palabras llanas; el motivo técnico queda en el registro."""
    def broken(*a, **k):
        raise CE.CountFitError("matriz mal condicionada (3e+14)")
    monkeypatch.setattr(CE, "fit_counts", broken)
    with caplog.at_level("WARNING"):
        why = CE.build(*pair, LEAGUE).skipped["shots"]
    assert why == "el cálculo nuevo no dio un resultado estable con estos partidos"
    assert "mal condicionada" in caplog.text and "shots" in caplog.text


def test_recent_matches_count_more():
    """Los mismos 20 partidos del local, 8 con 20 remates y 12 con 8: si los de 20 son los últimos, se espera más."""
    away = sample(2, range(40, 60), 10, 10, first_match=100)
    counts = [8] * 12 + [20] * 8                                    # del más viejo al más nuevo
    lately_high = CE.build(sample(1, range(10, 30), counts, 10), away, LEAGUE)
    lately_low = CE.build(sample(1, range(10, 30), counts[::-1], 10), away, LEAGUE)
    assert mean(lately_high, "home") > mean(lately_low, "home") + 1.0


def test_own_average_counts_recent_matches_more():
    """El promedio propio de cada equipo (reparte los remates entre sus jugadores) también pesa más lo último."""
    away = sample(2, range(40, 60), 10, 10, first_match=100)
    counts = [8] * 12 + [20] * 8                                    # del más viejo al más nuevo; la media simple es 12,8
    lately_high = CE.build(sample(1, range(10, 30), counts, 10), away, LEAGUE)
    lately_low = CE.build(sample(1, range(10, 30), counts[::-1], 10), away, LEAGUE)
    assert lately_high.own_mean["shots"][0] > 12.8 + 1.0 and lately_low.own_mean["shots"][0] < 12.8 - 1.0
    assert lately_high.own_mean["shots"][1] == pytest.approx(10.0)  # el visitante remató siempre 10


def test_minor_tournament_matches_count_less():
    """La mitad de los partidos del local, repartidos en el tiempo, son de torneo menor y ahí remató 20 en vez de 10."""
    away = sample(2, range(40, 60), 10, 10, first_match=100)
    minor = np.array([0, 0, 1, 1] * 5, bool)
    home = sample(1, range(10, 30), np.where(minor, 20, 10), 10)
    all_league = CE.build(home, away, LEAGUE)
    with_minor = CE.build(home.assign(competition_tier=np.where(minor, 4, LEAGUE)), away, LEAGUE)
    assert mean(with_minor, "home") < mean(all_league, "home") - 0.5


@pytest.mark.parametrize("family", list(CE.FAMILIES))
def test_halves_add_up_and_the_total_has_its_own_spread(pair, family):
    e = CE.build(*pair, LEAGUE)
    ft, ht, h2 = (e.moments(family, p) for p in ("ft", "ht", "2h"))
    for scope in ("home", "away", "total"):
        assert ht[scope][0] + h2[scope][0] == pytest.approx(ft[scope][0])
    assert ft["total"][0] == pytest.approx(ft["home"][0] + ft["away"][0]) and ft["total"][1] == ft["total"][0]     # Poisson
    d = CE.config()[family]["dispersion"]["ft"]
    assert ft["home"][1] == pytest.approx(ft["home"][0] + d * ft["home"][0] ** 2)


def test_draws_move_around_the_estimate_and_repeat_with_the_same_seed():
    noise = np.random.default_rng(2)
    e = CE.build(sample(1, range(10, 22), noise.poisson(15, 12), noise.poisson(10, 12)),
                 sample(2, range(30, 42), noise.poisson(10, 12), noise.poisson(14, 12), first_match=100), LEAGUE)
    rng = np.random.default_rng(5)
    x = np.array([mean(e.draw(rng), "home") for _ in range(600)])
    assert x.std() / mean(e, "home") == pytest.approx(np.sqrt(e.covariance["shots"][0, 0]), rel=0.15)
    assert np.median(x) == pytest.approx(mean(e, "home"), rel=0.03) and 0.02 < x.std() / x.mean() < 0.25
    a, b = (mean(e.draw(np.random.default_rng(9)), "away", "corners") for _ in range(2))
    assert a == b != mean(e, "away", "corners")


def test_config_has_a_typical_value_for_every_market():
    c = CE.config()
    assert (c["half_life"], c["ridge"], c["min_matches"], c["tiers"]) == (12, 25.0, 8, [1])
    assert 0.1 < c["home_edge"] < 0.3 and 0.44 < c["first_half"] < 0.47
    for family in CE.FAMILIES:
        assert set(c[family]["dispersion"]) == {"ft", "ht", "2h"} and all(0 <= v < 0.5 for v in c[family]["dispersion"].values())
