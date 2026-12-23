"""Motor de equipos de NHL: tiros a puerta, márgenes del partido, periodos y entorno para el motor de jugadores."""
import dataclasses
from typing import Mapping, Optional, Tuple

import numpy as np
import pandas as pd
import pytest
from scipy.stats import nbinom, poisson

from tests.test_sports_compare import NHL_TEAMS, nhl_synthetic

SHOT_STR = {t: (t - 5.5) * 0.03 for t in NHL_TEAMS}            # el equipo 10 tira más y concede menos tiros


def synthetic(days=40, seed=5):
    """Temporada inventada: `team_game` con lo que usa el motor y filas de porteros (dos por equipo)."""
    rng = np.random.default_rng(seed)
    tg = nhl_synthetic(days=days, seed=seed)
    n = len(tg)
    tg["sog"] = rng.poisson(28 * np.exp(tg["team_id"].map(SHOT_STR) - tg["opp_id"].map(SHOT_STR))).astype(float)
    tg["pp_opps"] = rng.poisson(3.0, n).astype(float)
    split = np.array([rng.multinomial(int(g), [0.3, 0.35, 0.35]) for g in tg["goals_reg"]])
    tg["p1"], tg["p2"], tg["p3"] = split[:, 0].astype(float), split[:, 1].astype(float), split[:, 2].astype(float)
    shots = np.array([rng.multinomial(int(s), [0.33, 0.34, 0.33]) for s in tg["sog"]])
    tg["sog_p1"], tg["sog_p2"], tg["sog_p3"] = shots[:, 0].astype(float), shots[:, 1].astype(float), shots[:, 2].astype(float)
    tg["miss"], tg["blk_own"] = rng.poisson(14, n).astype(float), rng.poisson(15, n).astype(float)
    tg["en_for"] = (rng.random(n) < 0.15).astype(float)
    tg["att"] = tg["sog"] + tg["miss"] + tg["blk_own"]
    tg["b2b"] = 0.0
    own = ["sog", "att", "pp_opps", "p1", "p2", "p3", "sog_p1", "sog_p2", "sog_p3", "en_for"]
    rival = tg[["game_id", "team_id", *own]].rename(columns={"team_id": "opp_id", **{c: f"opp_{c}" for c in own}})
    tg = tg.merge(rival, on=["game_id", "opp_id"])
    rows = []
    for r in tg.itertuples():
        first, second = r.team_id * 100 + 1, r.team_id * 100 + 2
        starter, backup = (first, second) if rng.random() < 0.7 else (second, first)
        faced = r.opp_sog - r.opp_en_for
        conceded = min(r.opp_goals_reg - r.opp_en_for, faced)
        kept = faced if rng.random() > 0.1 else float(int(faced / 2))                 # 10 %: lo cambian a mitad de partido
        saves = max(kept - conceded, 0.0)
        rows.append(dict(game_id=r.game_id, team_id=r.team_id, player_id=starter, name=f"P{starter}", is_goalie=1, started=1,
                         saves=saves, shots_against=kept, in_model=1, start_utc=r.start_utc))
        if kept < faced:
            rows.append(dict(game_id=r.game_id, team_id=r.team_id, player_id=backup, name=f"P{backup}", is_goalie=1, started=0,
                             saves=faced - kept, shots_against=faced - kept, in_model=1, start_utc=r.start_utc))
    return tg, pd.DataFrame(rows)


@pytest.fixture(scope="module")
def data():
    return synthetic()


@pytest.fixture(scope="module")
def cfg():
    from sports.config import load_sport

    return load_sport("nhl")


@pytest.fixture(scope="module")
def params():
    from sports.hockey.team_engine import load_params

    return load_params()


def _as_of(tg):
    return pd.Timestamp(tg["start_utc"].max()) + pd.Timedelta(days=1)


@pytest.fixture(scope="module")
def result(data, cfg, params):
    from sports.hockey.team_engine import predict

    tg, pg = data
    return predict(cfg, params, tg, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())


# ----------------------------------------------------------------------------- distribuciones

def test_count_over_is_poisson_without_dispersion_and_negative_binomial_with_it():
    from sports.hockey.team_engine import count_over

    assert count_over(27.3, 0.0, 27.5) == pytest.approx(poisson.sf(27, 27.3))
    d = 0.02
    assert count_over(27.3, d, 31.5) == pytest.approx(nbinom.sf(31, 1 / d, 1 / (1 + d * 27.3)))
    assert count_over(27.3, d, 35.5) > count_over(27.3, 0.0, 35.5)          # más dispersión: cola más gruesa
    assert count_over(27.3, d, 24.5) > count_over(27.3, d, 26.5) > count_over(27.3, d, 28.5)


def test_negative_dispersion_is_a_binomial_for_counts_tighter_than_poisson():
    from scipy.stats import binom

    from sports.hockey.team_engine import CountDist, count_over

    d = -1.0 / 12.0                                                # 12 «ocasiones»: varianza = media × (1 − media / 12)
    assert count_over(3.0, d, 4.5) == pytest.approx(binom.sf(4, 12, 3.0 / 12))
    assert count_over(3.0, d, 4.5) < count_over(3.0, 0.0, 4.5)             # menos cola que Poisson
    assert count_over(30.0, d, 4.5) == pytest.approx(1.0)                  # media mayor que las ocasiones: no revienta
    assert CountDist(3.0, d, 20, "x").sd == pytest.approx(np.sqrt(3.0 * (1 - 3.0 / 12)))


def test_count_dist_without_mean_gives_no_probability():
    from sports.hockey.team_engine import CountDist

    empty = CountDist(None, 0.0, 3, "sin dato", "faltan partidos")
    assert empty.over(27.5) is None and empty.sd is None
    full = CountDist(28.0, 0.01, 30, "x")
    assert full.sd == pytest.approx(np.sqrt(28.0 + 0.01 * 28.0 ** 2)) and 0 < full.over(27.5) < 1


def test_the_predictive_spread_adds_the_uncertainty_of_the_mean_to_the_game_to_game_spread():
    from sports.hockey.team_engine import CountDist

    sure, unsure = CountDist(28.0, 0.005, 30, "x"), CountDist(28.0, 0.005, 30, "x", mean_se=1.5)
    wider = 0.005 + (1.5 / 28.0) ** 2                                   # la media también puede estar equivocada
    assert unsure.sd == pytest.approx(np.sqrt(28.0 + 0.005 * 28.0 ** 2 + 1.5 ** 2))
    assert unsure.over(31.5) == pytest.approx(nbinom.sf(31, 1 / wider, 1 / (1 + wider * 28.0)))
    assert unsure.over(31.5) > sure.over(31.5) and unsure.over(24.5) < sure.over(24.5)      # promete menos a los dos lados
    assert sure.over(31.5) == pytest.approx(nbinom.sf(31, 1 / 0.005, 1 / (1 + 0.005 * 28.0)))
    assert unsure.summary()["mean_se"] == 1.5 and sure.summary()["mean_se"] == 0.0


def test_params_come_from_the_toml_with_every_block(params):
    assert params["model"]["name"] == "nhl-equipos-v2" and params["model"]["min_games"] == 15
    assert params["environment"]["usual_window_games"] == 40 and params["play_by_play"]["recent_games"] >= 5
    assert 0 <= params["play_by_play"]["max_missing"] < params["play_by_play"]["recent_games"]
    assert set(params["dispersion"]) >= {"sog", "attempts", "pp_chances", "sog_p1", "sog_p2", "sog_p3"}
    assert all(v >= 0 for k, v in params["dispersion"].items() if k != "pp_chances") and params["dispersion"]["pp_chances"] < 0
    assert params["pp_chances"]["level_window_days"] == 30
    assert params["margins"]["shift_prior_sd"] > 0 and params["margins"]["shift_min_games"] >= 30


# ----------------------------------------------------------------------------- goles: los de producción, sin cambios

def test_goals_are_the_production_projection_untouched(data, cfg, params, result):
    from sports.hockey.team_engine import goal_prob
    from sports.simple_model import market_prob, project

    tg, _ = data
    d = cfg.raw["dossier"]
    expected = project(cfg, tg, 10, 1, _as_of(tg), float(d["half_life_games"]), float(d["k"]), walk=pd.DataFrame(),
                       features=tuple(d["features"]), b2b_h=result.rest["home"], b2b_a=result.rest["away"], min_games=15)
    assert result.status == "ok" and result.goals.mu_h == pytest.approx(expected.mu_h) and result.goals.mu_a == pytest.approx(expected.mu_a)
    published = dataclasses.replace(expected, margin_shift=None, margin_games=0, margin_until=None)
    for family, scope, side, line in (("moneyline", "game", "home", None), ("match_3way", "regulation", "draw", None),
                                      ("total", "game", "over", 5.5), ("spread", "game", "home", -1.5)):
        assert goal_prob(result, family, scope, side, line) == pytest.approx(market_prob(published, family, scope, side, line))


def test_the_engine_keeps_the_published_goals_whatever_league_value_the_config_carries(cfg, result):
    """El valor de liga de la configuración es para el dossier. El motor aprende el suyo de los partidos anteriores
    (así se mide sin mirar adelante) y su proyección de goles queda como la publicada, sin corregir."""
    assert cfg.raw["dossier"]["handicap_margins"]["shift"] > 0                        # la configuración sí lo trae
    assert (result.goals.margin_shift, result.goals.margin_games, result.goals.margin_until) == (None, 0, None)


# ----------------------------------------------------------------------------- por cuántos goles se gana

@pytest.fixture(scope="module")
def season_walk(data, cfg):
    from sports.compare import walk_simple

    d = cfg.raw["dossier"]
    return walk_simple(cfg, data[0], float(d["half_life_games"]), float(d["k"]), features=tuple(d["features"]))


def test_margins_keep_the_published_winner_and_learn_by_how_many_from_earlier_games(data, cfg, params, season_walk):
    from sports.hockey.team_engine import goal_prob, predict
    from sports.hockey.team_margins import learn_shift
    from sports.simple_model import market_prob

    tg, pg = data
    cut = pd.Timestamp(tg["start_utc"].min()) + pd.Timedelta(days=34)
    earlier = season_walk[season_walk["start_utc"] < cut]
    r = predict(cfg, params, tg, pg, 10, 1, cut, walk=earlier)
    shift, games = learn_shift(earlier, params["margins"]["shift_prior_sd"])
    assert games >= params["margins"]["shift_min_games"] and shift != 0.0
    assert (r.margins.shift, r.margins.games) == (pytest.approx(shift), games) and r.margins.model == params["model"]["name"]
    assert r.margins.cover("home", -0.5) == pytest.approx(market_prob(r.goals, "moneyline", "game", "home", None))
    assert r.margins.cover("home", -1.5) != pytest.approx(market_prob(r.goals, "spread", "game", "home", -1.5), abs=1e-6)
    for side, line, scope in (("home", -1.5, "game"), ("away", -1.5, "game"), ("home", 1.5, "game"), ("home", -1.5, "regulation")):
        assert goal_prob(r, "spread", scope, side, line) == pytest.approx(r.margins.cover(side, line, scope))


def test_the_engine_handicap_on_a_whole_line_keeps_the_refund(data, cfg, params, season_walk):
    """Línea −1: ganar por uno justo devuelve la apuesta. El motor pasa por el cálculo publicado con su corrección."""
    from sports.hockey.team_engine import goal_prob, predict

    tg, pg = data
    cut = pd.Timestamp(tg["start_utc"].min()) + pd.Timedelta(days=34)
    r = predict(cfg, params, tg, pg, 10, 1, cut, walk=season_walk[season_walk["start_utc"] < cut])
    assert r.margins.shift != 0.0
    final, regulation = r.margins.final(), r.margins.regulation
    win, push = sum(p for m, p in final.items() if m >= 2), final[1]
    assert goal_prob(r, "spread", "game", "home", -1.0) == pytest.approx(win / (1.0 - push))
    assert goal_prob(r, "spread", "game", "home", -1.0) + goal_prob(r, "spread", "game", "away", 1.0) == pytest.approx(1.0)
    assert goal_prob(r, "spread", "regulation", "home", -1.0) == pytest.approx(win / (1.0 - regulation[1]))
    assert goal_prob(r, "spread", "game", "away", -0.5) == pytest.approx(goal_prob(r, "moneyline", "game", "away"))


def test_margins_never_learn_from_games_of_the_walk_played_from_as_of_on(data, cfg, params, season_walk):
    from sports.hockey.team_engine import predict

    tg, pg = data
    cut = pd.Timestamp(tg["start_utc"].min()) + pd.Timedelta(days=34)
    assert (season_walk["start_utc"] >= cut).sum() > 10
    whole = predict(cfg, params, tg, pg, 10, 1, cut, walk=season_walk)                   # recorrido entero: el motor lo corta
    earlier = predict(cfg, params, tg, pg, 10, 1, cut, walk=season_walk[season_walk["start_utc"] < cut])
    assert whole.margins.games == earlier.margins.games and whole.margins.shift == pytest.approx(earlier.margins.shift)
    assert whole.goals.tie_ratio == pytest.approx(earlier.goals.tie_ratio)


def test_without_a_walk_the_engine_makes_the_same_one_as_production(data, cfg, params, season_walk):
    from sports.hockey.team_engine import predict
    from sports.simple_model import project

    tg, pg = data
    cut = pd.Timestamp(tg["start_utc"].min()) + pd.Timedelta(days=34)
    d = cfg.raw["dossier"]
    alone = predict(cfg, params, tg, pg, 10, 1, cut)
    given = predict(cfg, params, tg, pg, 10, 1, cut, walk=season_walk)
    published = project(cfg, tg, 10, 1, cut, float(d["half_life_games"]), float(d["k"]), features=tuple(d["features"]),
                        b2b_h=alone.rest["home"], b2b_a=alone.rest["away"], min_games=15)
    assert alone.goals.tie_ratio == pytest.approx(published.tie_ratio) and alone.goals.mu_h == pytest.approx(published.mu_h)
    assert alone.margins.shift == pytest.approx(given.margins.shift) and alone.margins.games == given.margins.games


def test_with_few_earlier_games_the_margins_are_the_published_ones_and_the_note_says_so(result):
    from sports.simple_model import market_prob

    assert result.margins.shift == 0.0 and "modelo publicado" in result.margins.note      # `result` usa un recorrido vacío
    assert result.margins.cover("away", -1.5) == pytest.approx(market_prob(result.goals, "spread", "game", "away", -1.5))


def test_rest_days_count_from_the_previous_game_never_from_the_one_being_played(data):
    from sports.hockey.team_engine import rest_days

    tg, _ = data
    mine = tg[tg["team_id"] == 10].sort_values("start_utc")["start_utc"]
    today, before = pd.Timestamp(mine.iloc[-1]), pd.Timestamp(mine.iloc[-2])
    gap = (today - before).total_seconds() / 86400.0
    assert gap > 0 and rest_days(tg, 10, today) == pytest.approx(gap)
    assert rest_days(tg, 10, pd.Timestamp(mine.iloc[0])) is None and rest_days(tg, 999, today) is None


def test_rest_flag_follows_the_production_rule(data, cfg):
    from sports.dossier import _b2b
    from sports.hockey.team_engine import rest_flag

    tg, _ = data
    last = pd.Timestamp(tg["start_utc"].max())
    for start in (last + pd.Timedelta(hours=20), last + pd.Timedelta(days=3)):
        assert rest_flag(cfg, tg, 10, start) == _b2b(cfg, tg, 10, start)
    assert rest_flag(cfg, tg, 999, last) is None


# ----------------------------------------------------------------------------- tiros, intentos, superioridades

def test_shots_follow_team_strength_and_carry_model_and_sample(result, params):
    home, away = result.shots["home"], result.shots["away"]
    assert home.mean > 28 > away.mean                                # el 10 tira más que el 1
    assert home.n >= 15 and away.n >= 15 and home.dispersion == params["dispersion"]["sog"]
    assert params["dispersion"]["attempts"] != params["dispersion"]["sog"] != params["dispersion"]["pp_chances"]
    for side in ("home", "away"):                                       # cada mercado, su propia forma de abrirse
        assert result.attempts[side].dispersion == params["dispersion"]["attempts"]
        assert result.pp_chances[side].dispersion == params["dispersion"]["pp_chances"]
    assert home.model == "nhl-equipos-v2" and 0 < home.over(27.5) < 1
    assert result.attempts["home"].mean > home.mean and result.pp_chances["home"].mean == pytest.approx(3.0, abs=0.5)


def test_shots_and_attempts_carry_the_standard_error_of_their_mean(data, cfg, params, result):
    """El error estándar es el del método publicado aplicado a esa columna; con él la probabilidad promete menos."""
    from sports.hockey.team_engine import CountDist, _stat_cfg
    from sports.simple_model import project

    tg, _ = data
    m = params["model"]
    for block, own, rival in ((result.shots, "sog", "opp_sog"), (result.attempts, "att", "opp_att")):
        plain = project(_stat_cfg(cfg, own, rival), tg, 10, 1, _as_of(tg), float(m["half_life_games"]), float(m["k"]),
                        walk=pd.DataFrame(), features=("b2b",), b2b_h=result.rest["home"], b2b_a=result.rest["away"], min_games=15)
        assert block["home"].mean_se == pytest.approx(plain.se_h) and block["away"].mean_se == pytest.approx(plain.se_a)
        assert block["home"].mean_se > 0.5
    home = result.shots["home"]
    line = float(np.floor(home.mean)) - 2.5
    assert home.over(line) < CountDist(home.mean, home.dispersion, home.n, home.model).over(line)
    assert result.pp_chances["home"].mean_se == 0.0                      # superioridades: curva binomial tal como se midió


def test_power_play_chances_without_the_level_window_are_the_plain_shrunk_mean(data, cfg, params):
    """Con la ventana en 0 no hay ajuste de nivel: queda el promedio encogido de producción, con forma binomial."""
    from sports.hockey.team_engine import _stat_cfg, predict
    from sports.simple_model import project

    tg, pg = data
    m = params["model"]
    off = predict(cfg, {**params, "pp_chances": {"level_window_days": 0}}, tg, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    plain = project(_stat_cfg(cfg, "pp_opps", "opp_pp_opps"), tg, 10, 1, _as_of(tg), float(m["half_life_games"]), float(m["k"]),
                    walk=pd.DataFrame(), features=("b2b",), b2b_h=off.rest["home"], b2b_a=off.rest["away"], min_games=15)
    assert off.pp_chances["home"].mean == pytest.approx(plain.mu_h) and off.pp_chances["away"].mean == pytest.approx(plain.mu_a)
    assert off.pp_chances["home"].dispersion < 0 and off.pp_chances["home"].note == ""
    assert off.pp_chances["home"].sd < np.sqrt(off.pp_chances["home"].mean)                # más cerrado que Poisson


def test_power_play_chances_follow_the_recent_level_of_the_league(data, cfg, params):
    """Las superioridades bajan a lo largo de la temporada: el nivel sale de los últimos días, no de toda la temporada."""
    from sports.hockey.team_engine import predict

    tg, pg = data
    recent = pd.to_datetime(tg["start_utc"]) >= _as_of(tg) - pd.Timedelta(days=int(params["pp_chances"]["level_window_days"]))
    lower = tg.copy()
    lower.loc[recent, ["pp_opps", "opp_pp_opps"]] = lower.loc[recent, ["pp_opps", "opp_pp_opps"]] * 0.5
    r = predict(cfg, params, lower, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    off = {**params, "pp_chances": {"level_window_days": 0}}
    plain = predict(cfg, off, lower, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    level_recent, level_all = lower.loc[recent, "pp_opps"].mean(), lower["pp_opps"].mean()
    assert level_recent < level_all
    for side in ("home", "away"):
        assert r.pp_chances[side].mean == pytest.approx(plain.pp_chances[side].mean * level_recent / level_all)
        assert "nivel" in r.pp_chances[side].note and plain.pp_chances[side].note == ""


def test_the_level_window_needs_enough_recent_games(data, cfg, params):
    """Con muy pocos partidos en la ventana (parón, comienzo de temporada) no se ajusta el nivel."""
    from sports.hockey.team_engine import predict

    tg, pg = data
    short = predict(cfg, {**params, "pp_chances": {"level_window_days": 1}}, tg, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    off = predict(cfg, {**params, "pp_chances": {"level_window_days": 0}}, tg, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert short.pp_chances["home"].mean == pytest.approx(off.pp_chances["home"].mean) and short.pp_chances["home"].note == ""


def test_only_games_before_as_of_are_used(data, cfg, params):
    from sports.hockey.team_engine import predict

    tg, pg = data
    cut = pd.Timestamp(tg["start_utc"].min()) + pd.Timedelta(days=25)
    later = tg.copy()
    after = later["start_utc"] >= cut
    seen = ["sog", "att", "pp_opps", "p1", "p2", "p3", "sog_p1", "sog_p2", "sog_p3", "goals_reg", "goals_final"]
    later.loc[after, seen + [f"opp_{c}" for c in seen]] = 99.0          # todo lo que el motor lee, cambiado después del corte
    a = predict(cfg, params, tg, pg, 10, 1, cut, walk=pd.DataFrame())
    b = predict(cfg, params, later, pg, 10, 1, cut, walk=pd.DataFrame())
    assert a.shots["home"].mean == pytest.approx(b.shots["home"].mean) and a.goals.mu_a == pytest.approx(b.goals.mu_a)
    assert a.attempts["away"].mean == pytest.approx(b.attempts["away"].mean)
    assert all(a.period_goals[p] == pytest.approx(b.period_goals[p]) for p in (1, 2, 3))
    for side in ("home", "away"):
        assert "nivel" in a.pp_chances[side].note                       # el nivel reciente de la liga está en uso…
        assert a.pp_chances[side].mean == pytest.approx(b.pp_chances[side].mean)           # …y no mira el futuro
        for period in (1, 2, 3):
            assert a.period_shots[period][side].mean == pytest.approx(b.period_shots[period][side].mean)


def test_fewer_than_15_games_means_no_probability(data, cfg, params):
    from sports.hockey.team_engine import goal_prob, predict

    tg, pg = data
    early = pd.Timestamp(tg["start_utc"].min()) + pd.Timedelta(days=9)
    r = predict(cfg, params, tg, pg, 10, 1, early, walk=pd.DataFrame())
    assert r.status == "muestra_insuficiente" and "15" in r.reason
    assert r.shots == {} and r.margins is None and goal_prob(r, "total", "p1", "over", 1.5) is None
    env = r.environment()                                               # los partidos de cada uno sí viajan: el otro motor
    assert set(env) == {10, 1} and env[10]["team_games"] == 9 == env[1]["opponent_games"]     # aplica su propia regla
    assert env[10]["usual"] == {} and env[10]["expected"] == {} and env[1]["expected"] == {}


def test_each_statistic_needs_its_own_15_games(data, cfg, params):
    """Un equipo puede tener 40 partidos y solo 10 con jugada a jugada: los intentos no salen de esos 10 partidos."""
    from sports.hockey.team_engine import predict

    tg, pg = data
    thin = tg.copy()
    old = thin["start_utc"] < _as_of(tg) - pd.Timedelta(days=11)
    thin.loc[old, ["att", "opp_att"]] = np.nan                           # solo quedan intentos en los últimos 10 partidos
    r = predict(cfg, params, thin, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    full = predict(cfg, params, tg, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert r.status == "ok" and r.shots["home"].mean == pytest.approx(full.shots["home"].mean) and r.shots["home"].n >= 15
    known = thin.dropna(subset=["att"])
    ratio = known["att"].sum() / known["sog"].sum()                      # intentos por tiro a puerta en la liga
    for side in ("home", "away"):
        x = r.attempts[side]                                             # el siguiente modelo más simple, y lo dice
        assert x.mean == pytest.approx(r.shots[side].mean * ratio) and x.mean != pytest.approx(full.attempts[side].mean, abs=0.05)
        assert "menos de 15 partidos" in x.note and "tiros a puerta" in x.note and x.model != full.attempts[side].model


def test_recent_play_by_play_missing_means_the_simpler_model_and_a_note(data, cfg, params):
    """La nube no tiene la jugada a jugada reciente: no se usa a escondidas la media de hace semanas."""
    from sports.hockey.team_engine import predict

    tg, pg = data
    window, allowed = params["play_by_play"]["recent_games"], params["play_by_play"]["max_missing"]
    full = predict(cfg, params, tg, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    pbp = ["att", "opp_att", "sog_p1", "sog_p2", "sog_p3", "opp_sog_p1", "opp_sog_p2", "opp_sog_p3"]

    def without_last(days):
        t = tg.copy()
        t.loc[t["start_utc"] >= _as_of(tg) - pd.Timedelta(days=days + 1), pbp] = np.nan
        return t

    few = predict(cfg, params, without_last(allowed), pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert few.attempts["home"].model == full.attempts["home"].model                 # faltan pocos: sigue el modelo de intentos…
    assert str(allowed) in few.attempts["home"].note and "jugada a jugada" in few.attempts["home"].note     # …y aun así lo dice
    stale = without_last(allowed + 1)
    r = predict(cfg, params, stale, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    known = stale.dropna(subset=["att"])
    ratio = known["att"].sum() / known["sog"].sum()
    for side in ("home", "away"):
        x = r.attempts[side]
        assert x.mean == pytest.approx(r.shots[side].mean * ratio) and x.mean_se == pytest.approx(r.shots[side].mean_se * ratio)
        assert x.model != full.attempts[side].model and "tiros a puerta" in x.model
        assert f"{allowed + 1} de los últimos {window}" in x.note and "jugada a jugada" in x.note
        assert "jugada a jugada" in r.period_shots[1][side].note                     # el reparto por periodo es de partidos viejos
        assert full.attempts[side].note == "" and full.period_shots[1][side].note == ""
    env = r.environment()
    stub = GameContextStub(**env[10])
    assert stub.multiplier("attempts") == pytest.approx(stub.multiplier("sog"))     # mismo respaldo en lo habitual y lo esperado
    assert "jugada a jugada" in stub.source
    one = tg.copy()                                                     # basta con que le falte a UNO de los dos equipos
    one.loc[(one["start_utc"] >= _as_of(tg) - pd.Timedelta(days=allowed + 2)) & (one["team_id"] == 1), ["att", "opp_att"]] = np.nan
    only_away = predict(cfg, params, one, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert "tiros a puerta" in only_away.attempts["home"].model and f"{allowed + 1} de los últimos" in only_away.attempts["away"].note


def test_missing_play_by_play_leaves_attempts_empty_and_says_so(data, cfg, params):
    from sports.hockey.team_engine import predict

    tg, pg = data
    bare = tg.drop(columns=["att", "opp_att", "sog_p1", "sog_p2", "sog_p3", "opp_sog_p1", "opp_sog_p2", "opp_sog_p3", "en_for", "opp_en_for"])
    r = predict(cfg, params, bare, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert r.status == "ok" and r.shots["home"].mean > 0
    assert r.attempts["home"].mean is None and "jugada a jugada" in r.attempts["home"].note
    assert r.period_shots == {}


def test_period_shots_need_enough_league_rows_with_play_by_play_and_say_why_when_missing(data, cfg, params, result):
    """El reparto por periodo es el de la liga: con la jugada a jugada de unos pocos partidos (la nube acaba de bajar
    dos o tres y nada más) no hay reparto del que fiarse, y el resultado dice por qué no lo da."""
    from sports.hockey.team_engine import MIN_LEVEL_ROWS, predict

    tg, pg = data
    periods = ["sog_p1", "sog_p2", "sog_p3", "opp_sog_p1", "opp_sog_p2", "opp_sog_p3"]

    def keeping_last(rows):
        t = tg.copy()
        t.loc[~t.index.isin(t.sort_values("start_utc").index[-rows:]), periods] = np.nan
        return predict(cfg, params, t, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())

    few, enough = keeping_last(MIN_LEVEL_ROWS - 2), keeping_last(MIN_LEVEL_ROWS)
    assert few.shots["home"].mean is not None and few.period_shots == {}
    assert f"solo {MIN_LEVEL_ROWS - 2} " in few.period_shots_note and str(MIN_LEVEL_ROWS) in few.period_shots_note
    assert enough.period_shots[1]["home"].mean > 0 and enough.period_shots_note == "" and result.period_shots_note == ""
    bare = predict(cfg, params, tg.drop(columns=periods), pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert bare.period_shots == {} and bare.period_shots_note == "sin jugada a jugada: falta este dato"
    assert few.period_goals == result.period_goals                 # los goles por periodo vienen de la planilla: no cambian
    no_shots = predict(cfg, params, tg.drop(columns=["sog", "opp_sog"]), pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert no_shots.shots["home"].mean is None and no_shots.period_shots == {}
    assert no_shots.period_shots_note == no_shots.shots["home"].note == "faltan los tiros a puerta en los datos"


@dataclasses.dataclass(frozen=True)
class GameContextStub:
    """Copia del contrato que consume el motor de patinadores (`sports/hockey/skater_engine.py::GameContext`, rama
    nhl-jugadores): mismos campos, mismos valores por defecto y la misma cuenta. Si `environment()` da una clave de más
    o de menos, construirlo falla."""
    team_id: int
    opponent_id: int
    is_home: bool
    team_games: int
    opponent_games: int
    usual: Mapping[str, float]
    expected: Mapping[str, float]
    rest_days: Optional[float] = None
    back_to_back: Optional[bool] = None
    absent_player_ids: Tuple[int, ...] = ()
    source: str = "a mano"

    def multiplier(self, driver: str) -> float:
        usual, expected = self.usual.get(driver), self.expected.get(driver)
        if usual is None or expected is None or not (np.isfinite(usual) and np.isfinite(expected)) or usual <= 0:
            return 1.0
        return float(expected) / float(usual)


SKATER_KEYS = {"sog", "attempts", "goals", "blocks", "hits", "pp_chances"}        # las claves que entiende ese motor


def test_without_enough_games_the_environment_carries_no_values_even_if_the_result_has_them(result):
    """La regla de los 15 partidos también vale para el entorno: sin muestra solo viajan los partidos de cada equipo."""
    thin = dataclasses.replace(result, status="muestra_insuficiente", reason="menos de 15 partidos")
    env = thin.environment()
    assert thin.usual["home"] and thin.shots["home"].mean is not None        # los números están, pero no deben salir
    assert env[10]["usual"] == {} and env[10]["expected"] == {} and env[1]["usual"] == {} and env[1]["expected"] == {}
    assert env[10]["team_games"] == result.environment()[10]["team_games"]


def test_the_fallback_ratio_of_the_league_uses_only_games_before_as_of(data, cfg, params):
    from sports.hockey.team_engine import predict

    tg, pg = data
    cut = pd.Timestamp(tg["start_utc"].min()) + pd.Timedelta(days=25)
    stale = tg.copy()
    recent = (stale["start_utc"] < cut) & (stale["start_utc"] >= cut - pd.Timedelta(days=params["play_by_play"]["max_missing"] + 2))
    stale.loc[recent, ["att", "opp_att"]] = np.nan                      # falta lo reciente: entra el respaldo
    later = stale.copy()
    later.loc[later["start_utc"] >= cut, ["att", "opp_att"]] = 500.0      # el futuro trae otra relación intentos / tiros
    a = predict(cfg, params, stale, pg, 10, 1, cut, walk=pd.DataFrame())
    b = predict(cfg, params, later, pg, 10, 1, cut, walk=pd.DataFrame())
    assert "tiros a puerta" in a.attempts["home"].model
    for side in ("home", "away"):
        assert a.attempts[side].mean == pytest.approx(b.attempts[side].mean) and a.attempts[side].note == b.attempts[side].note
        assert a.usual[side] == pytest.approx(b.usual[side])


def test_the_fallback_needs_enough_league_rows_with_play_by_play(data, cfg, params):
    """Con muy pocas filas con jugada a jugada en la liga no hay relación de la que fiarse: los intentos quedan vacíos."""
    from sports.hockey.team_engine import MIN_LEVEL_ROWS, predict

    tg, pg = data
    few = tg.copy()
    keep = few.sort_values("start_utc").index[: MIN_LEVEL_ROWS - 2]         # solo las primeras filas conservan los intentos
    few.loc[~few.index.isin(keep), ["att", "opp_att"]] = np.nan
    r = predict(cfg, params, few, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert r.shots["home"].mean is not None
    for side in ("home", "away"):
        assert r.attempts[side].mean is None and "partidos con este dato" in r.attempts[side].note
    env = r.environment()
    assert "attempts" not in env[10]["expected"] and "attempts" not in env[10]["usual"] and "sog" in env[10]["expected"]


def test_environment_is_what_the_skater_engine_consumes(data, cfg, params):
    from sports.hockey.team_engine import predict

    tg, pg = data
    first_week = tg["start_utc"] < pd.Timestamp(tg["start_utc"].min()) + pd.Timedelta(days=7)
    tg = tg[~(first_week & ((tg["team_id"] == 1) | (tg["opp_id"] == 1)))]            # al equipo 1 le faltan sus 7 primeros partidos
    params = {**params, "environment": {"usual_window_games": 25}}       # ventana más corta que la temporada inventada
    result = predict(cfg, params, tg, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    env = result.environment()
    assert set(env) == {10, 1}                                          # un entorno por equipo, con el id del equipo
    home, away = GameContextStub(**env[10]), GameContextStub(**env[1])
    assert (home.team_id, home.opponent_id, home.is_home) == (10, 1, True) and (away.team_id, away.opponent_id, away.is_home) == (1, 10, False)
    assert home.team_games == away.opponent_games == int((tg["team_id"] == 10).sum()) >= 15
    assert home.opponent_games == away.team_games == int((tg["team_id"] == 1).sum()) == 33 < home.team_games
    assert set(home.usual) == set(home.expected) == {"sog", "attempts", "goals", "pp_chances"} <= SKATER_KEYS
    last = tg[tg["team_id"] == 10].sort_values("start_utc").tail(25)
    assert len(last) == 25 < home.team_games and last["sog"].mean() != pytest.approx(tg.loc[tg["team_id"] == 10, "sog"].mean())
    for key, col in (("sog", "sog"), ("attempts", "att"), ("goals", "goals_reg"), ("pp_chances", "pp_opps")):
        assert home.usual[key] == pytest.approx(last[col].mean())
    wanted = {"sog": result.shots, "attempts": result.attempts, "pp_chances": result.pp_chances}
    for key, block in wanted.items():
        assert home.expected[key] == pytest.approx(block["home"].mean) and away.expected[key] == pytest.approx(block["away"].mean)
        assert home.multiplier(key) == pytest.approx(block["home"].mean / last[{"sog": "sog", "attempts": "att", "pp_chances": "pp_opps"}[key]].mean())
    assert home.expected["goals"] == pytest.approx(result.goals.mu_h) and away.expected["goals"] == pytest.approx(result.goals.mu_a)
    assert home.multiplier("blocks") == 1.0 and home.multiplier("hits") == 1.0       # lo que el motor no da no cambia nada
    since = (_as_of(tg) - last["start_utc"].max()).total_seconds() / 86400.0
    assert home.back_to_back is result.rest["home"] and home.rest_days == pytest.approx(since) and home.absent_player_ids == ()
    assert 1.0 <= since < 1.5
    assert home.source == params["model"]["name"]


def test_environment_leaves_out_what_the_engine_does_not_have(data, cfg, params):
    from sports.hockey.team_engine import predict

    tg, pg = data
    bare = tg.drop(columns=[c for c in tg.columns if c.startswith("opp_") and c not in ("opp_id", "opp_goals_reg", "opp_goals_final")]
                   + ["att", "sog_p1", "sog_p2", "sog_p3", "en_for", "miss", "blk_own"]).assign(shots_against=tg["opp_sog"])
    r = predict(cfg, params, bare, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    home = GameContextStub(**r.environment()[10])
    assert set(home.usual) == set(home.expected) == {"sog", "goals", "pp_chances"}           # sin intentos: la clave no viaja
    assert home.multiplier("attempts") == 1.0 and home.multiplier("sog") != 1.0


def test_power_play_chances_need_no_play_by_play(data, cfg, params, result):
    """Las superioridades del rival salen de la propia tabla de partidos (la fila del otro equipo)."""
    from sports.hockey.team_engine import predict

    tg, pg = data
    r = predict(cfg, params, tg.drop(columns=["opp_pp_opps"]), pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    for side in ("home", "away"):
        assert r.pp_chances[side].mean == pytest.approx(result.pp_chances[side].mean)


def test_league_shares_and_levels_use_only_the_current_season(data, cfg, params, result):
    """Como producción (`sports.compare.season_games`): una temporada anterior guardada no mueve nada."""
    from sports.hockey.team_engine import predict

    tg, pg = data
    past = tg.copy()
    past["game_id"] += 500000
    past["season_num"] = 117
    past["start_utc"] = past["start_utc"] - pd.Timedelta(days=365)
    past[["p1", "opp_p1", "sog_p1", "opp_sog_p1"]] *= 3.0
    past[["pp_opps", "opp_pp_opps", "att", "opp_att"]] *= 2.0
    r = predict(cfg, params, pd.concat([past, tg], ignore_index=True), pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert all(r.period_goals[p] == pytest.approx(result.period_goals[p]) for p in (1, 2, 3))
    env, base = r.environment(), result.environment()
    for side, team in (("home", 10), ("away", 1)):
        assert r.pp_chances[side].mean == pytest.approx(result.pp_chances[side].mean)
        assert r.attempts[side].mean == pytest.approx(result.attempts[side].mean)
        assert r.period_shots[1][side].mean == pytest.approx(result.period_shots[1][side].mean)
        assert env[team]["usual"] == pytest.approx(base[team]["usual"]) and env[team]["team_games"] == base[team]["team_games"]


def test_a_confirmed_goalie_moves_the_goals_like_production_and_an_odd_one_gets_a_note(data, cfg, params, result):
    from sports.hockey import goalies as G
    from sports.hockey.team_engine import predict

    tg, pg = data
    k = float(cfg.raw["dossier"]["goalie_k_shots"])
    go = lambda gid: predict(cfg, params, tg, pg, 10, 1, _as_of(tg), walk=pd.DataFrame(), starters=(gid, None))  # noqa: E731
    own = go(1002)
    assert G.factor(pg, 10, 1002, _as_of(tg), k) != 1.0 and own.notes == ()
    assert own.goals.mu_a == pytest.approx(result.goals.mu_a * G.factor(pg, 10, 1002, _as_of(tg), k))
    other = go(101)                                                     # portero del equipo 1 puesto en el equipo 10
    assert other.goals.mu_a == pytest.approx(result.goals.mu_a * G.factor(pg, 10, 101, _as_of(tg), k))        # como producción…
    assert len(other.notes) == 1 and "101" in other.notes[0] and "otro equipo" in other.notes[0]              # …pero avisando
    assert "101" in other.environment()[10]["source"]
    unknown = go(777)
    assert unknown.goals.mu_a == pytest.approx(result.goals.mu_a) and "777" in unknown.notes[0] and "sin ajuste" in unknown.notes[0]


# ----------------------------------------------------------------------------- atajadas: fuera del motor

def test_the_engine_gives_no_saves(result, params):
    """Segunda ronda: el modelo propio de atajadas perdía contra el método directo y nada lo usa. Se quitó entero."""
    import dataclasses

    import sports.hockey.team_engine as te

    fields = {f.name for f in dataclasses.fields(result)}
    assert not fields & {"saves", "league_save_pct", "empty_net_rate"} and "saves" not in params
    assert not hasattr(te, "SaveScenario") and not hasattr(te, "replacement_profile")


# ----------------------------------------------------------------------------- periodos

def test_period_goals_split_the_game_mean_by_league_shares(result):
    total_home = sum(result.period_goals[p][0] for p in (1, 2, 3))
    assert total_home == pytest.approx(result.goals.mu_h, rel=1e-6)
    assert result.period_goals[1][0] < result.period_goals[2][0]            # 30 % contra 35 % en los datos inventados


def test_each_period_gets_its_own_share_of_the_goals(data, cfg, params):
    from sports.hockey.team_engine import predict

    tg, pg = data
    rng = np.random.default_rng(3)
    uneven = tg.copy()                                                   # 15 %, 30 % y 55 % de los goles en cada periodo
    split = {int(g): rng.multinomial(int(d["goals_reg"].sum()), [0.15, 0.30, 0.55]) for g, d in uneven.groupby("game_id")}
    for i, col in enumerate(("p1", "p2", "p3")):
        uneven[col] = uneven["game_id"].map(lambda g, i=i: float(split[int(g)][i])) / 2.0
    r = predict(cfg, params, uneven, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    share = [float(uneven[c].sum() / uneven["goals_reg"].sum()) for c in ("p1", "p2", "p3")]
    assert share[0] < 0.2 < share[1] < 0.4 < share[2]
    for i, p in enumerate((1, 2, 3)):
        assert r.period_goals[p] == pytest.approx((r.goals.mu_h * share[i], r.goals.mu_a * share[i]))


def test_league_shares_and_levels_ignore_games_outside_the_model(data, cfg, params):
    """La pretemporada está guardada con `in_model` 0: no entra en las partes por periodo ni en el nivel de la liga."""
    from sports.hockey.team_engine import predict

    tg, pg = data
    friendly = tg[tg["start_utc"] >= _as_of(tg) - pd.Timedelta(days=10)].copy()         # amistosos recientes, fuera del modelo
    friendly["game_id"] += 100000
    friendly["in_model"] = 0
    friendly[["p1", "opp_p1", "sog_p1", "opp_sog_p1"]] = 50.0
    friendly[["pp_opps", "opp_pp_opps"]] = 20.0
    both = pd.concat([tg, friendly], ignore_index=True)
    a = predict(cfg, params, tg, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    b = predict(cfg, params, both, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert all(a.period_goals[p] == pytest.approx(b.period_goals[p]) for p in (1, 2, 3))
    for side in ("home", "away"):
        assert a.pp_chances[side].mean == pytest.approx(b.pp_chances[side].mean)
        assert a.period_shots[1][side].mean == pytest.approx(b.period_shots[1][side].mean)


def test_period_markets_have_probabilities_where_production_has_none(result):
    from sports.hockey.team_engine import goal_prob
    from sports.simple_model import market_prob

    assert market_prob(result.goals, "total", "p1", "over", 1.5) is None
    three = [goal_prob(result, "match_3way", "p2", side) for side in ("home", "draw", "away")]
    assert sum(three) == pytest.approx(1.0) and three[0] > three[2]
    over = [goal_prob(result, "total", "p3", "over", line) for line in (0.5, 1.5, 2.5)]
    assert over[0] > over[1] > over[2] > 0
    assert goal_prob(result, "total", "p3", "over", 1.5) + goal_prob(result, "total", "p3", "under", 1.5) == pytest.approx(1.0)
    mean_home = result.period_goals[1][0]
    assert goal_prob(result, "team_total_home", "p1", "over", 0.5) == pytest.approx(1 - np.exp(-mean_home), abs=1e-6)
    assert goal_prob(result, "spread", "p1", "home", 0.5) == pytest.approx(three_way(result, 1)[0] + three_way(result, 1)[1])


def three_way(result, period):
    from sports.hockey.team_engine import goal_prob

    return [goal_prob(result, "match_3way", f"p{period}", side) for side in ("home", "draw", "away")]


def test_period_shots_are_a_share_of_the_game_shots(result, params):
    parts = [result.period_shots[p]["home"] for p in (1, 2, 3)]
    assert sum(x.mean for x in parts) == pytest.approx(result.shots["home"].mean, rel=1e-6)
    assert 0 < parts[0].over(8.5) < 1
    assert len({params["dispersion"][f"sog_p{p}"] for p in (1, 2, 3)}) == 3
    for side in ("home", "away"):
        for p in (1, 2, 3):                                             # cada periodo con su propia dispersión
            assert result.period_shots[p][side].dispersion == params["dispersion"][f"sog_p{p}"]
    game = result.shots["home"]
    for x in parts:                                                     # el error de la media se reparte igual que la media
        assert x.mean_se / x.mean == pytest.approx(game.mean_se / game.mean)
