"""Faltas y tarjetas por equipo: regresión con los últimos partidos de los dos y el árbitro (`analysis/discipline_engine.py`)."""
import numpy as np
import pandas as pd
import pytest

from analysis import discipline_engine as DE

LEAGUE, CUP, FRIENDLY = 1, 2, 4


def sample(team, rivals, fouls, drawn, yellow=2.0, yellow_against=2.0, first_match=0, tier=LEAGUE, **extra):
    """Muestra de un equipo como la de `loaders.load_team_sample`: del partido más viejo al más nuevo."""
    n = len(rivals)
    full = lambda v: np.broadcast_to(np.asarray(v, float), n).copy()  # noqa: E731
    d = pd.DataFrame({
        "match_id": np.arange(n) + first_match, "team_id": team, "opponent_id": list(rivals), "competition_tier": tier,
        "is_home": [i % 2 for i in range(n)], "rank_recent": np.arange(n)[::-1], "stats_missing": 0, "extra_time": 0,
        "fouls_for": full(fouls), "fouls_against": full(drawn), "yellow_cards_for": full(yellow),
        "yellow_cards_against": full(yellow_against), "red_cards_for": 0.0, "red_cards_against": 0.0})
    return d.assign(**extra)


def referee_rows(name, matches, yellows, fouls=24.0, reds=0.0, others=40, competition="España, LaLiga"):
    """Partidos guardados con árbitro (como `referee_store`): `others` partidos de otros árbitros con 4 amarillas y 24 faltas."""
    mine = pd.DataFrame({"referee_name": name, "competition_name": competition, "yellows": float(yellows), "fouls": float(fouls),
                         "reds": float(reds)}, index=range(matches))
    rest = pd.DataFrame({"referee_name": [f"otro {i % 8}" for i in range(others)], "competition_name": "España, LaLiga",
                         "yellows": 4.0, "fouls": 24.0, "reds": 0.2})
    return pd.concat([mine, rest], ignore_index=True)


@pytest.fixture
def pair():
    """El local comete 14 y le cometen 10; el visitante comete 9 y le cometen 13. Rivales distintos."""
    return sample(1, range(10, 22), 14, 10, yellow=3.0, yellow_against=1.5), sample(2, range(30, 42), 9, 13, first_match=100)


def test_expected_fouls_follow_both_teams(pair):
    e = DE.build(*pair, LEAGUE)
    assert not e.skipped and e.note() is None
    m = e.mean("fouls")
    assert 13.0 < m["home"] < 15.5 and 8.0 < m["away"] < 10.5            # lo que comete uno y lo que le cometen al otro
    assert m["total"] == pytest.approx(m["home"] + m["away"])
    assert e.own_mean["fouls"] == pytest.approx((14.0, 9.0)) and e.drawn_mean["fouls"] == pytest.approx((10.0, 13.0))
    assert e.known["fouls"] == (12, 12)


def test_cards_are_points_and_yellow_is_its_own_family(pair):
    home, away = pair
    home = home.assign(red_cards_for=[1.0] + [0.0] * 11)
    e = DE.build(home, away, LEAGUE)
    assert e.own_mean["yellow"][0] == pytest.approx(3.0)
    assert e.own_mean["cards"][0] > 3.0                                   # amarilla 1, roja 2
    assert e.mean("cards")["home"] > e.mean("yellow")["home"]


def test_halves_split_the_match(pair):
    e = DE.build(*pair, LEAGUE)
    for family in DE.FAMILIES:
        share = e.typical[family]["first_half"]
        ft, ht, sh = (e.mean(family, p) for p in ("ft", "ht", "2h"))
        assert ht["home"] == pytest.approx(share * ft["home"]) and ht["total"] + sh["total"] == pytest.approx(ft["total"])
    assert e.mean("yellow", "ht")["home"] < e.mean("yellow", "2h")["home"]  # las tarjetas caen más en el 2T


def test_distribution_matches_the_mean_and_the_line(pair):
    e = DE.build(*pair, LEAGUE)
    k = np.arange(DE.SUPPORT + 1)
    for family in DE.FAMILIES:
        for period in ("ft", "ht", "2h"):
            for scope in ("home", "away", "total"):
                pmf = e.pmf(family, period, scope)
                assert pmf.sum() == pytest.approx(1.0) and (pmf >= 0).all()
                assert pmf @ k == pytest.approx(e.mean(family, period)[scope], rel=1e-3)
    total = e.pmf("fouls", "ft", "total")
    assert e.prob_over("fouls", 22.5) == pytest.approx(total[23:].sum())
    assert e.prob_over("fouls", 22.5, scope="home") < 0.05 < 0.85 < e.prob_over("fouls", 9.5, scope="home")


def test_narrower_than_poisson_where_configured():
    k = np.arange(DE.SUPPORT + 1)
    wide, narrow = DE.count_pmf(2.0), DE.count_pmf(2.0, 1.3)
    assert wide @ k == pytest.approx(2.0, rel=1e-6) and narrow @ k == pytest.approx(2.0, rel=1e-4)
    var = lambda p: p @ k ** 2 - (p @ k) ** 2  # noqa: E731
    assert var(wide) == pytest.approx(2.0, rel=1e-4) and var(narrow) < 0.9 * var(wide)
    assert DE.count_pmf(0.0)[0] == pytest.approx(1.0)


def test_who_has_more_adds_to_one(pair):
    most = DE.build(*pair, LEAGUE).most("fouls")
    assert most["home"] + most["draw"] + most["away"] == pytest.approx(1.0)
    assert most["home"] > 0.6 > most["away"]


def test_referee_moves_cards_and_shrinks_with_few_matches(pair):
    plain = DE.build(*pair, LEAGUE).mean("yellow")["total"]
    strict_long = DE.build(*pair, LEAGUE, "Estricto", referee_rows("Estricto", 30, yellows=8.0))
    strict_short = DE.build(*pair, LEAGUE, "Estricto", referee_rows("Estricto", 2, yellows=8.0))
    long, short = strict_long.referee["yellow"], strict_short.referee["yellow"]
    assert long[1] == 30 and short[1] == 2
    assert 1.0 < short[0] < 1.25 < long[0] < 2.0                          # con 2 partidos casi no se mueve; con 30, bastante
    assert strict_long.mean("yellow")["total"] == pytest.approx(plain * long[0])
    assert DE.build(*pair, LEAGUE, "Nadie", referee_rows("Estricto", 30, 8.0)).referee["yellow"] == (1.0, 0)
    assert "Estricto" in strict_long.model("yellow") and "30" in strict_long.model("yellow")
    assert "sin árbitro" in DE.build(*pair, LEAGUE).model("yellow")


def test_referee_weighs_less_in_fouls(pair):
    rows = referee_rows("Pitador", 10, yellows=6.0, fouls=36.0)
    e = DE.build(*pair, LEAGUE, "Pitador", rows)
    assert 1.0 < e.referee["fouls"][0] < e.referee["yellow"][0]            # mismo exceso (50 %), menos peso en faltas


def test_cup_referee_is_compared_with_cup_level(pair):
    """Un árbitro que solo pitó copa, con las tarjetas típicas de copa, es un árbitro medio."""
    level = DE.config()["yellow"]["level"]["cup"]
    rows = referee_rows("Copero", 20, yellows=4.0 * level, competition="España, Copa del Rey")
    assert DE.build(*pair, LEAGUE, "Copero", rows).referee["yellow"][0] == pytest.approx(1.0, abs=0.01)


def test_cup_matches_count_at_league_level():
    """En copa hay menos tarjetas con los mismos equipos: un partido de copa de la muestra vale como uno de liga con más."""
    level = DE.config()["yellow"]["level"]["cup"]
    tiers = [LEAGUE] * 6 + [CUP] * 6
    yellow = [2.0] * 6 + [2.0 * level] * 6
    home = sample(1, range(10, 22), 12, 12, yellow=yellow, yellow_against=yellow, tier=tiers)
    away = sample(2, range(30, 42), 12, 12, yellow=yellow, yellow_against=yellow, first_match=100, tier=tiers)
    league, cup = DE.build(home, away, LEAGUE).mean("yellow"), DE.build(home, away, CUP).mean("yellow")
    assert league["home"] == pytest.approx(2.0 * np.exp(DE.config()["yellow"]["home_edge"] / 2), rel=0.03)
    assert cup["total"] == pytest.approx(level * league["total"])
    assert DE.build(home, away, LEAGUE).mean("fouls")["total"] == pytest.approx(DE.build(home, away, CUP).mean("fouls")["total"])


def test_thin_sample_is_skipped_with_its_reason(pair):
    home, away = pair
    e = DE.build(home.tail(5).assign(rank_recent=np.arange(5)[::-1]), away, LEAGUE)
    assert set(e.skipped) == set(DE.FAMILIES) and "menos de" in e.note()
    assert e.mean("fouls") is None and e.pmf("fouls") is None and e.prob_over("fouls", 20.5) is None and e.most("fouls") is None
    assert "menos de" in e.model("fouls")
    assert DE.build(home.tail(5).assign(rank_recent=np.arange(5)[::-1]), away, LEAGUE, settings={"min_matches": 4}).mean("fouls")


def test_missing_statistic_is_not_zero(pair):
    home, away = pair
    lost = home.assign(fouls_for=[np.nan] * 3 + [14.0] * 9)
    flagged = home.assign(fouls_for=[0.0] * 3 + [14.0] * 9, stats_missing=[1] * 3 + [0] * 9)
    extra = home.assign(fouls_for=[30.0] * 2 + [14.0] * 10, extra_time=[1] * 2 + [0] * 10)
    for changed in (lost, flagged, extra):
        e = DE.build(changed, away, LEAGUE)
        assert e.own_mean["fouls"][0] == pytest.approx(14.0) and e.mean("fouls")["home"] > 13.0
    assert DE.build(lost, away, LEAGUE).known["fouls"] == (9, 12)


def test_same_match_in_both_samples_counts_once():
    home = sample(1, [2] + list(range(10, 21)), 14, 10)
    away = sample(2, [1] + list(range(30, 41)), 10, 14).assign(is_home=[1] + [i % 2 for i in range(1, 12)])
    home = home.assign(is_home=[0] + [i % 2 for i in range(1, 12)])
    rows = DE._rows(home, away)
    assert len(rows) == 2 * 23 and DE.build(home, away, LEAGUE).mean("fouls")


def test_who_has_more_leaves_ties_apart(pair):
    e = DE.build(*pair, LEAGUE)
    home, away, most = e.pmf("fouls", "ft", "home"), e.pmf("fouls", "ft", "away"), e.most("fouls")
    assert most["draw"] == pytest.approx(float(home @ away))
    assert most["home"] == pytest.approx(sum(home[k] * away[:k].sum() for k in range(len(home))))


def test_shape_is_read_per_period_and_scope(pair):
    fouls = {**DE.config()["fouls"], "narrow": {"ht_total": 1.5, "ft_team": 1.3}}
    e = DE.build(*pair, LEAGUE, settings={"fouls": fouls})
    k = np.arange(DE.SUPPORT + 1)
    spread = lambda p: (p @ k ** 2 - (p @ k) ** 2) / (p @ k)  # noqa: E731  (varianza / media: 1 en Poisson)
    assert spread(e.pmf("fouls", "ht", "total")) < 0.9 and spread(e.pmf("fouls", "ht", "home")) == pytest.approx(1.0, abs=1e-3)
    assert spread(e.pmf("fouls", "ft", "home")) < 0.9 and spread(e.pmf("fouls", "ft", "total")) == pytest.approx(1.0, abs=1e-3)


def test_rows_give_each_side_its_venue_and_its_count(pair):
    rows = DE._rows(*pair)
    match = rows[rows["match"] == 1]                                      # el equipo 1 jugó en casa contra el 11
    mine, rival = match[match["team"] == 1].iloc[0], match[match["team"] == 11].iloc[0]
    assert bool(mine["home"]) and not bool(rival["home"])
    assert mine["fouls"] == 14.0 and rival["fouls"] == 10.0 and mine["rival"] == 11 and rival["rival"] == 1


def test_recent_matches_weigh_more():
    away = sample(2, range(30, 42), 12, 12, first_match=100)
    rising = DE.build(sample(1, range(10, 22), [8.0] * 6 + [16.0] * 6, 12), away, LEAGUE)
    falling = DE.build(sample(1, range(10, 22), [16.0] * 6 + [8.0] * 6, 12), away, LEAGUE)
    assert rising.own_mean["fouls"][0] > 12.5 > 11.5 > falling.own_mean["fouls"][0]
    assert rising.mean("fouls")["home"] > falling.mean("fouls")["home"] + 0.2


def test_friendlies_weigh_less_than_league_matches():
    away = sample(2, range(30, 42), 12, 12, first_match=100)
    fouls = [10.0, 20.0] * 6
    league = DE.build(sample(1, range(10, 22), fouls, 12), away, LEAGUE)
    mixed = DE.build(sample(1, range(10, 22), fouls, 12, tier=[LEAGUE, FRIENDLY] * 6), away, LEAGUE)   # los de 20 son amistosos
    assert mixed.own_mean["fouls"][0] < league.own_mean["fouls"][0] - 0.5
    assert mixed.mean("fouls")["home"] < league.mean("fouls")["home"] - 0.2


def test_referee_ignores_friendlies():
    cfg = {"referee_matches": 8.0, "level": {}}
    friendly = referee_rows("Amistoso", 10, yellows=1.0, competition="Amistosos de clubes", others=0)
    assert DE.referee_factor(friendly, "Amistoso", "yellow", cfg) == (1.0, 0)          # solo pitó amistosos: no se sabe nada de él
    mixed = pd.concat([referee_rows("Liguero", 10, yellows=4.0), friendly], ignore_index=True)
    assert DE.referee_factor(mixed, "Liguero", "yellow", cfg) == (pytest.approx(1.0), 10)   # los amistosos no bajan el promedio


def test_referee_card_points_count_a_red_twice():
    rows = referee_rows("Rojo", 10, yellows=4.0, reds=1.0)               # los otros 40 partidos: 4 amarillas y 0.2 rojas
    overall = (10 * 6.0 + 40 * 4.4) / 50
    factor, matches = DE.referee_factor(rows, "Rojo", "cards", {"referee_matches": 8.0, "level": {}})
    assert matches == 10 and factor == pytest.approx((10 * 6.0 + 8 * overall) / (10 * overall + 8 * overall))


def test_red_card_probability_follows_referee(pair):
    rate = DE.config()["red"]["rate"]
    assert DE.build(*pair, LEAGUE).red_card() == pytest.approx(1.0 - np.exp(-2.0 * rate))
    harsh = DE.build(*pair, LEAGUE, "Rojo", referee_rows("Rojo", 30, yellows=4.0, reds=1.0))
    assert harsh.red_card() > DE.build(*pair, LEAGUE).red_card() and harsh.referee["red"][1] == 30


def test_player_context_gives_today_and_usual_by_team(pair):
    """Va por identificador de equipo (el local de la prueba es el 1 y el visitante el 2): así lo busca el cálculo de jugadores."""
    e = DE.build(*pair, LEAGUE)
    ctx = e.player_context()
    assert set(ctx) == {1, 2} and e.teams == (1, 2)
    assert ctx[1]["fouls_today"] == pytest.approx(e.mean("fouls")["home"]) and ctx[1]["fouls_usual"] == pytest.approx(14.0)
    assert ctx[2]["fouls_drawn_today"] == pytest.approx(e.mean("fouls")["home"])
    assert ctx[2]["fouls_drawn_usual"] == pytest.approx(13.0)
    assert ctx[1]["yellow_today"] == pytest.approx(e.mean("yellow")["home"])
    thin = DE.build(pair[0].tail(3).assign(rank_recent=[2, 1, 0]), pair[1], LEAGUE).player_context()
    assert thin[1]["fouls_today"] is None and thin[2]["yellow_today"] is None


def test_config_has_every_parameter():
    c = DE.config()
    assert c["min_matches"] >= 8 and c["half_life"] > 0
    for family in DE.FAMILIES:
        f = c[family]
        assert f["ridge"] > 0 and 0 < f["first_half"] < 1 and f["referee_matches"] > 0
        assert set(f["level"]) == {"cup", "international", "friendly"}
    assert 0 < c["red"]["rate"] < 0.5
