"""Motor de equipos NBA: ritmo y eficiencia con los últimos partidos de los dos equipos (`sports/basketball/team_engine.py`)."""
import dataclasses

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from sports.basketball import team_engine as TE

LEVEL, PACE, EDGE = 1.10, 100.0, 0.011
AS_OF = pd.Timestamp("2027-06-01")
SHARES = (0.25, 0.25, 0.26, 0.24)
COV_TOTAL = 60.0 * np.eye(4) + 4.0                       # total del partido: varianza 4·60 + 16·4 = 304
COV_MARGIN = 70.0 * np.eye(4) - 3.0                      # margen del partido: varianza 4·70 − 16·3 = 232
PARAMS = TE.TeamParams(
    last_n=40, half_life_games=15.0, min_games=15, pace_level_half_life_days=14.0, timezone="America/Bogota",
    pace_tau=0.014, pace_phi=0.17, eff_edge=EDGE, eff_tau_attack=0.02, eff_tau_defence=0.028, eff_phi=1.0,
    shares=np.array(SHARES), cov_total=COV_TOTAL, cov_margin=COV_MARGIN, pace_sd=4.0,
    pace_cov_total=np.array([8.0, 8.0, 8.0, 8.0]), ot_points=24.0, ot_points_sd=8.0, ot_margin_sd=6.0, ot_home_win=0.5,
    blowout_threshold=15.0)


def table(games, rng=None) -> pd.DataFrame:
    """Tabla como `team_game` de Gold (dos filas por partido) a partir de (día, local, visitante, puntos local, puntos
    visitante, posesiones). Los puntos se reparten por cuartos según `SHARES`; con `rng`, al azar."""
    rows = []
    for i, (day, home, away, hp, ap, poss) in enumerate(games):
        start = pd.Timestamp("2026-10-20 23:00") + pd.Timedelta(days=int(day))
        split = (lambda pts: rng.multinomial(int(pts), SHARES)) if rng is not None else (lambda pts: pts * np.array(SHARES))
        hq, aq = split(hp), split(ap)
        for team, rival, is_home, pts, opp, mine, theirs in ((home, away, 1, hp, ap, hq, aq), (away, home, 0, ap, hp, aq, hq)):
            row = dict(game_id=1000 + i, season_num=1, in_model=1, start_utc=start.strftime("%Y-%m-%d %H:%M:%S"),
                       team_id=team, opp_id=rival, is_home=is_home, pts=float(pts), opp_pts=float(opp), pts_reg=float(pts),
                       opp_pts_reg=float(opp), minutes=240.0, poss=float(poss), opp_poss=float(poss))
            for k, q in enumerate(TE.QUARTERS):
                row[q], row[f"opp_{q}"] = float(mine[k]), float(theirs[k])
            rows.append(row)
    return pd.DataFrame(rows)


def league(teams=8, rounds=24, attack=None, defence=None, pace=None, edge=EDGE, rng=None):
    """Todos contra todos, un partido por equipo y día. `attack`/`defence`/`pace`: efecto (en log) por equipo; cada uno puede
    ser una función del día para equipos que cambian. Con `rng`, los puntos y las posesiones llevan ruido."""
    effect = lambda table_, team, day: (lambda v: v(day) if callable(v) else v)((table_ or {}).get(team, 0.0))  # noqa: E731
    ids, games = list(range(1, teams + 1)), []
    for day in range(rounds):
        k = day % (teams - 1)
        order = [ids[0]] + ids[1:][k:] + ids[1:][:k]
        for i in range(teams // 2):
            a, b = order[i], order[teams - 1 - i]
            home, away = (a, b) if (day + i) % 2 == 0 else (b, a)
            poss = PACE * np.exp(effect(pace, home, day) + effect(pace, away, day))
            hp = poss * LEVEL * np.exp(effect(attack, home, day) + effect(defence, away, day) + edge / 2)
            ap = poss * LEVEL * np.exp(effect(attack, away, day) + effect(defence, home, day) - edge / 2)
            if rng is not None:                                   # posesiones con poco ruido, puntos como un conteo
                noisy = rng.normal(poss, np.sqrt(0.2 * poss))
                hp, ap, poss = rng.poisson(hp * noisy / poss), rng.poisson(ap * noisy / poss), noisy
            games.append((day, home, away, hp, ap, poss))
    return table(games, rng)


def projection(mu_home=114.0, mu_away=110.0, **changes) -> TE.TeamProjection:
    """Una proyección ya hecha, para probar la distribución sin ajustar nada."""
    return TE.TeamProjection(status="ok", reason="", home_id=1, away_id=2, n_home=30, n_away=30, n_games=55, pace=100.0,
                             pace_se=0.8, ppp_home=mu_home / 100.0, ppp_away=mu_away / 100.0, mu_home=mu_home, mu_away=mu_away,
                             se_home=2.0, se_away=2.0, params=dataclasses.replace(PARAMS, **changes))


# ----------------------------------------------------------------------------- lo que se espera de cada equipo

def test_expected_points_follow_both_teams_and_shrink_towards_the_league():
    """El 1 ataca 8 % mejor y el 2 defiende 6 % peor: el 1 de local queda entre la liga (110,6) y lo que hizo (127,2)."""
    p = TE.project(league(attack={1: 0.08}, defence={2: 0.06}), 1, 2, AS_OF, PARAMS)
    assert p.status == "ok" and p.model == TE.MODEL and (p.n_home, p.n_away) == (24, 24)
    assert 113.0 < p.mu_home < 126.0 and 108.0 < p.mu_away < 111.0
    assert p.pace == pytest.approx(PACE, rel=1e-3) and p.mu_home == pytest.approx(p.pace * p.ppp_home)
    assert 0.3 < p.se_home < 6.0 and p.pace_se == pytest.approx(0.0, abs=1e-6)      # todos jugaron a 100: del ritmo no hay duda


def test_home_edge_shows_up_when_both_teams_are_equal():
    p = TE.project(league(), 3, 4, AS_OF, PARAMS)
    assert p.mu_home / p.mu_away == pytest.approx(np.exp(EDGE), rel=1e-3)
    assert p.mu_home + p.mu_away == pytest.approx(2 * PACE * LEVEL, rel=1e-3)


def test_only_games_before_the_start_count():
    past = league()
    future = league(rounds=30, attack={1: 0.5}).query("start_utc >= '2026-11-13'").assign(game_id=lambda d: d["game_id"] + 5000)
    as_of = pd.Timestamp("2026-11-13 00:00")
    a, b = TE.project(past, 1, 2, as_of, PARAMS), TE.project(pd.concat([past, future]), 1, 2, as_of, PARAMS)
    assert (a.mu_home, a.mu_away, a.pace) == (b.mu_home, b.mu_away, b.pace) and a.n_home == 24


def test_recent_games_weigh_more():
    late = TE.project(league(rounds=30, attack={1: lambda day: 0.10 if day >= 22 else 0.0}), 1, 2, AS_OF, PARAMS)
    early = TE.project(league(rounds=30, attack={1: lambda day: 0.10 if day < 8 else 0.0}), 1, 2, AS_OF, PARAMS)
    assert late.mu_home > early.mu_home + 1.0


def test_points_against_weak_defences_are_less_merit():
    """El 1 y el 9 anotan 121 siempre. Los rivales del 9 reciben 121 también del 6; los del 1, solo 110: mérito del 1."""
    games = []
    for k in range(16):
        games.append((k, 1, 2 + k % 4, 121.0, 110.0, PACE))
        games.append((k, 9, 10 + k % 4, 121.0, 110.0, PACE))
        rival = (2 if k % 2 == 0 else 10) + (k + 1) % 4
        games.append((k, 6, rival, 110.0 if k % 2 == 0 else 121.0, 110.0, PACE))
    t, loose = table(games), dataclasses.replace(PARAMS, eff_tau_attack=0.06, eff_tau_defence=0.06)
    earned, flattered = TE.project(t, 1, 6, AS_OF, loose), TE.project(t, 9, 6, AS_OF, loose)
    assert earned.status == flattered.status == "ok" and earned.mu_home > flattered.mu_home + 1.0
    assert TE.project(t, 1, 6, AS_OF, PARAMS).mu_home > TE.project(t, 9, 6, AS_OF, PARAMS).mu_home     # con el freno medido, igual sentido


def test_pace_follows_the_level_of_the_league_around_each_date():
    """La liga jugó a 106 posesiones los 10 primeros días y a 100 después: se espera cerca de 100, no del promedio."""
    t = league(rounds=30, pace={team: (lambda day: np.log(1.06) / 2 if day < 10 else 0.0) for team in range(1, 9)})
    by_date = TE.project(t, 1, 2, AS_OF, PARAMS)
    flat = TE.project(t, 1, 2, AS_OF, dataclasses.replace(PARAMS, pace_level_half_life_days=0.0))
    assert abs(by_date.pace - 100.0) < abs(flat.pace - 100.0) - 0.3 and by_date.pace < 100.8


def test_the_sample_is_the_last_games_of_both_teams_and_their_meetings_count_once():
    t = league(rounds=30)
    meetings = len(t[(t["team_id"] == 1) & (t["opp_id"] == 2)])
    assert meetings >= 3 and TE.project(t, 1, 2, AS_OF, PARAMS).n_games == 60 - meetings
    short = TE.project(t, 1, 2, AS_OF, dataclasses.replace(PARAMS, last_n=20))
    recent = t[t["start_utc"] >= "2026-10-30"]                     # los 20 últimos días: los mismos 20 partidos de cada uno
    assert short.n_games == 40 - len(recent[(recent["team_id"] == 1) & (recent["opp_id"] == 2)]) and short.n_home == 30


# ----------------------------------------------------------------------------- cuando no se puede

def test_fewer_than_15_games_gives_no_probability_and_says_why():
    p = TE.project(league(rounds=10), 1, 2, AS_OF, PARAMS)
    assert p.status == "muestra_insuficiente" and "15" in p.reason and (p.n_home, p.n_away) == (10, 10)
    assert p.prob_over("game", "total", 220.5) is None and p.market_prob("moneyline", "game", "home", None) is None
    assert p.moments("q1", "total") is None and p.blowout() is None and p.draw(10, seed=1) is None
    env = p.environment()
    assert env["status"] == "muestra_insuficiente" and env["possessions"] is None and env["blowout"] is None
    assert TE.project(league(rounds=10), 1, 2, AS_OF, PARAMS, min_games=8).status == "ok"       # la herramienta de medición


def test_unknown_data_is_left_out_instead_of_counting_as_zero():
    t = league()
    last = t[t["team_id"] == 1]["game_id"].max()
    broken = t.copy()
    broken.loc[broken["game_id"] == last, ["poss", "opp_poss"]] = np.nan
    a, b = TE.project(broken, 1, 2, AS_OF, PARAMS), TE.project(t[t["game_id"] != last], 1, 2, AS_OF, PARAMS)
    assert a.n_home == 23 and (a.mu_home, a.mu_away) == pytest.approx((b.mu_home, b.mu_away), abs=1e-9)
    empty = TE.project(t.assign(in_model=0), 1, 2, AS_OF, PARAMS)
    assert empty.status == "sin_datos" and empty.prob_over("h1", "total", 110.5) is None


def test_unreliable_fit_is_reported_not_raised(monkeypatch):
    def broken(*a, **k):
        raise TE.CountFitError("sin converger")
    monkeypatch.setattr(TE, "fit_counts", broken)
    p = TE.project(league(), 1, 2, AS_OF, PARAMS)
    assert p.status == "sin_modelo" and "sin converger" in p.reason and p.prob_over("game", "total", 220.5) is None


def test_only_the_current_season_is_used():
    old = league(attack={1: 0.4}).assign(season_num=0, game_id=lambda d: d["game_id"] + 9000,
                                         start_utc=lambda d: (pd.to_datetime(d["start_utc"]) - pd.Timedelta(days=365)).astype(str))
    t = league()
    a, b = TE.project(pd.concat([old, t]), 1, 2, AS_OF, PARAMS), TE.project(t, 1, 2, AS_OF, PARAMS)
    assert a.mu_home == pytest.approx(b.mu_home, abs=1e-9) and a.n_home == 24


# ----------------------------------------------------------------------------- la distribución

def test_quarters_and_halves_add_up_to_the_game():
    p = projection()
    for variable in TE.VARIABLES:
        quarters = [p.moments(q, variable)[0] for q in TE.QUARTERS]
        halves = [p.moments(h, variable)[0] for h in ("h1", "h2")]
        assert sum(quarters) == pytest.approx(p.moments("regulation", variable)[0]) == pytest.approx(sum(halves))
    assert p.moments("q3", "home") == pytest.approx((0.26 * 114.0, np.sqrt((64.0 + 67.0) / 4)))
    assert p.moments("h1", "total") == pytest.approx((0.5 * 224.0, np.sqrt(2 * 64.0 + 2 * 4.0)))
    assert p.moments("h2", "margin") == pytest.approx((0.5 * 4.0, np.sqrt(2 * 67.0 - 2 * 3.0)))
    assert p.moments("regulation", "total")[1] == pytest.approx(np.sqrt(304.0))
    assert p.moments("regulation", "margin")[1] == pytest.approx(np.sqrt(232.0))
    assert p.moments("regulation", "away") == pytest.approx((110.0, np.sqrt((304.0 + 232.0) / 4)))      # no sd_total/√2


def test_probabilities_come_from_the_normal_of_each_market():
    p = projection()
    assert p.prob_over("h1", "total", 112.0) == pytest.approx(0.5)
    assert p.prob_over("q1", "home", 30.5) == pytest.approx(norm.sf((30.5 - 28.5) / np.sqrt(131.0 / 4)))
    assert p.prob_over("regulation", "margin", 4.5) < 0.5 < p.prob_over("regulation", "margin", 3.5)
    lines = [p.prob_over("h2", "away", x) for x in (45.5, 50.5, 55.5, 60.5)]
    assert lines == sorted(lines, reverse=True) and 0.0 < lines[-1] < lines[0] < 1.0
    with pytest.raises(ValueError):
        p.prob_over("q5", "total", 50.5)
    for scope, variable in (("game", "margin"), ("game", "total"), ("game", "away"), ("q2", "home")):      # muchas líneas de una vez
        many = np.array([-3.5, -0.5, 0.5, 4.5, 28.5, 110.5, 224.5])
        assert p.prob_over(scope, variable, many) == pytest.approx([p.prob_over(scope, variable, x) for x in many], abs=1e-12)


def test_overtime_counts_only_where_the_market_includes_it():
    p = projection(mu_home=110.0, mu_away=110.0)
    sd_m, sd_t = np.sqrt(232.0), np.sqrt(304.0)
    tie = norm.cdf(0.5 / sd_m) - norm.cdf(-0.5 / sd_m)
    assert p.tie_prob() == pytest.approx(tie)
    over = (1 - tie) * norm.sf((225.5 - 220.0) / sd_t) + tie * norm.sf((225.5 - 244.0) / np.sqrt(304.0 + 64.0))
    assert p.prob_over("game", "total", 225.5) == pytest.approx(over) and over > p.prob_over("regulation", "total", 225.5)
    assert p.prob_over("game", "home", 112.5) > p.prob_over("regulation", "home", 112.5)
    assert p.moments("game", "total")[0] == pytest.approx(220.0 + tie * 24.0)
    assert p.moments("game", "home")[0] == pytest.approx(110.0 + tie * 12.0)
    assert p.prob_over("h2", "total", 110.5) == pytest.approx(norm.sf(0.5 / np.sqrt(136.0)))     # la 2.ª mitad no la incluye
    assert p.prob_over("game", "margin", 0.5) == pytest.approx(norm.sf(0.5 / sd_m) + tie * 0.5) == pytest.approx(0.5)
    assert p.prob_over("game", "margin", 20.5) == pytest.approx(norm.sf(20.5 / sd_m), abs=2e-4)   # lejos, la prórroga no pesa
    assert p.prob_over("game", "margin", -0.5) == pytest.approx(p.prob_over("game", "margin", 0.5))  # nadie acaba empatado


def test_market_prob_speaks_the_same_language_as_the_simple_model():
    p = projection()
    home = p.market_prob("moneyline", "game", "home", None)
    assert home == pytest.approx(p.prob_over("game", "margin", 0.5)) and home > 0.5
    assert home + p.market_prob("moneyline", "game", "away", None) == pytest.approx(1.0)
    assert p.market_prob("spread", "game", "home", -4.5) == pytest.approx(p.prob_over("game", "margin", 4.5))
    assert p.market_prob("spread", "h1", "away", 2.5) == pytest.approx(1 - p.prob_over("h1", "margin", 2.5))
    assert p.market_prob("total", "q1", "under", 55.5) == pytest.approx(1 - p.prob_over("q1", "total", 55.5))
    assert p.market_prob("team_total_home", "h1", "over", 56.5) == pytest.approx(p.prob_over("h1", "home", 56.5))
    assert p.market_prob("team_total_away", "game", "over", 109.5) == pytest.approx(p.prob_over("game", "away", 109.5))
    assert p.market_prob("moneyline", "h1", "home", None) is None            # ganador por mitad o cuarto: sin medir
    assert p.market_prob("player_points", "game", "over", 20.5) is None and p.market_prob("total", "p1", "over", 5.5) is None
    assert p.market_prob("total", "game", "over", None) is None


def test_blowout_is_the_margin_after_three_quarters():
    even, uneven = projection(110.0, 110.0), projection(122.0, 106.0)
    sd3 = np.sqrt(3 * 70.0 - 9 * 3.0)
    b = even.blowout()
    assert b["threshold"] == 15.0 and b["after"] == "q3"
    assert b["home"] == pytest.approx(norm.sf(14.5 / sd3)) == pytest.approx(b["away"]) and b["any"] == pytest.approx(2 * b["home"])
    u = uneven.blowout()
    assert u["home"] == pytest.approx(norm.sf((14.5 - 0.76 * 16.0) / sd3)) and u["any"] > b["any"] and u["away"] < b["away"]
    assert uneven.blowout(20.0)["any"] < u["any"] and uneven.blowout(20.0)["threshold"] == 20.0


def test_draws_are_whole_games_that_add_up_and_repeat_with_the_same_seed():
    p = projection(113.0, 110.0)
    d = p.draw(40000, seed=4)
    again = p.draw(40000, seed=4)
    assert all(np.array_equal(d[k], again[k]) for k in d) and not np.array_equal(d["home_final"], p.draw(40000, seed=5)["home_final"])
    assert d["home_quarters"].shape == (40000, 4) and (d["home_quarters"] == np.rint(d["home_quarters"])).all()
    reg_home, reg_away = d["home_quarters"].sum(1), d["away_quarters"].sum(1)
    assert reg_home.mean() == pytest.approx(113.0, abs=0.3) and reg_away.mean() == pytest.approx(110.0, abs=0.3)
    assert (reg_home + reg_away).std() == pytest.approx(np.sqrt(304.0), rel=0.03)
    assert (reg_home - reg_away).std() == pytest.approx(np.sqrt(232.0), rel=0.03)
    assert d["home_quarters"][:, 2].mean() == pytest.approx(0.26 * 113.0, abs=0.15)
    tied = reg_home == reg_away
    assert np.array_equal(tied, d["overtime"]) and tied.mean() == pytest.approx(p.tie_prob(), abs=0.004)
    assert (d["home_final"] != d["away_final"]).all() and (d["home_final"][~tied] == reg_home[~tied]).all()
    assert ((d["home_final"] + d["away_final"])[tied] - (reg_home + reg_away)[tied]).mean() == pytest.approx(24.0, abs=1.5)
    assert d["possessions"].mean() == pytest.approx(100.0, abs=0.1) and d["possessions"].std() == pytest.approx(4.0, rel=0.03)
    assert np.corrcoef(d["possessions"], reg_home + reg_away)[0, 1] == pytest.approx(32.0 / (4.0 * np.sqrt(304.0)), abs=0.03)
    assert (d["home_final"] > d["away_final"]).mean() == pytest.approx(p.market_prob("moneyline", "game", "home", None), abs=0.01)


def test_environment_has_what_the_player_engine_needs():
    p = TE.project(league(attack={1: 0.08}, defence={2: 0.06}), 1, 2, AS_OF, PARAMS)
    env = p.environment()
    assert env["model"] == TE.MODEL and env["status"] == "ok" and env["games"] == {"home": 24, "away": 24}
    assert env["possessions"] == pytest.approx(p.pace) and env["possessions_sd"] == 4.0
    assert env["points"] == {"home": pytest.approx(p.mu_home), "away": pytest.approx(p.mu_away)}
    assert env["margin"]["mean"] == pytest.approx(p.mu_home - p.mu_away) and env["margin"]["sd"] == pytest.approx(np.sqrt(232.0))
    assert env["total"]["sd"] == pytest.approx(np.sqrt(304.0)) and env["points_sd"] == pytest.approx(np.sqrt(134.0))
    assert env["blowout"] == p.blowout() and env["blowout"]["home"] > env["blowout"]["away"]
    assert env["home_win"] == pytest.approx(p.market_prob("moneyline", "game", "home", None)) and 0 < env["overtime"] < 0.05
    assert set(env["rest"]) == {"home", "away"} and set(env["rest"]["home"]) == {"rest_days", "b2b", "three_in_four"}


def test_rest_flags_look_only_backwards_in_local_days():
    t = league()                                                    # último partido: 2026-11-12 23:00 UTC = 18:00 en Bogotá
    next_day = TE.rest_flags(t, 1, pd.Timestamp("2026-11-14 00:30"), "America/Bogota")      # 13 de noviembre, 19:30
    assert next_day == {"rest_days": 0, "b2b": True, "three_in_four": True}
    later = TE.rest_flags(t, 1, pd.Timestamp("2026-11-16 00:30"), "America/Bogota")
    assert later == {"rest_days": 2, "b2b": False, "three_in_four": False}
    assert TE.rest_flags(t, 99, AS_OF, "America/Bogota") == {"rest_days": None, "b2b": None, "three_in_four": None}
    assert TE.project(t, 1, 2, pd.Timestamp("2026-11-14 00:30"), PARAMS).rest["home"]["b2b"] is True


# ----------------------------------------------------------------------------- los valores típicos del archivo

def test_config_has_every_typical_value_and_they_make_sense():
    c = TE.load_params()
    assert (c.last_n, c.half_life_games, c.min_games, c.blowout_threshold) == (40, 15.0, 15, 15.0)
    assert c.shares.shape == (4,) and c.shares.sum() == pytest.approx(1.0, abs=1e-3) and (c.shares > 0.2).all()
    for cov in (c.cov_total, c.cov_margin):
        assert cov.shape == (4, 4) and np.allclose(cov, cov.T) and (np.linalg.eigvalsh(cov) > 0).all()
    assert 15.0 < np.sqrt(c.cov_total.sum()) < 21.0 and 11.0 < np.sqrt(c.cov_margin.sum()) < 17.0
    assert 0.005 < c.pace_tau < 0.05 and 0.005 < c.eff_tau_attack < 0.06 and 0.005 < c.eff_tau_defence < 0.06
    assert 0.0 < c.eff_edge < 0.04 and 2.0 < c.pace_sd < 6.0 and 15.0 < c.ot_points < 30.0 and 0.3 < c.ot_home_win < 0.7
    assert TE.project(league(), 1, 2, AS_OF).status == "ok"                     # sin parámetros: los del archivo
