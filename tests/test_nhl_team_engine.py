"""Motor de equipos de NHL: tiros a puerta, márgenes del partido, periodos y entorno para el motor de jugadores."""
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
    assert params["model"]["name"] == "nhl-equipos-v1" and params["model"]["min_games"] == 15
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
    for family, scope, side, line in (("moneyline", "game", "home", None), ("match_3way", "regulation", "draw", None),
                                      ("total", "game", "over", 5.5), ("spread", "game", "home", -1.5)):
        assert goal_prob(result, family, scope, side, line) == pytest.approx(market_prob(expected, family, scope, side, line))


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
    assert home.model == "nhl-equipos-v1" and 0 < home.over(27.5) < 1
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
    assert r.environment()["status"] == "muestra_insuficiente" and r.environment()["shots"] is None


def test_each_statistic_needs_its_own_15_games(data, cfg, params):
    """Un equipo puede tener 40 partidos y solo 10 con jugada a jugada: los intentos no salen de 10 partidos."""
    from sports.hockey.team_engine import predict

    tg, pg = data
    thin = tg.copy()
    old = thin["start_utc"] < _as_of(tg) - pd.Timedelta(days=11)
    thin.loc[old, ["att", "opp_att"]] = np.nan                           # solo quedan intentos en los últimos 10 partidos
    r = predict(cfg, params, thin, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert r.status == "ok" and r.shots["home"].mean > 0 and r.shots["home"].n >= 15
    for side in ("home", "away"):
        assert r.attempts[side].mean is None and r.attempts[side].n == 10
        assert "menos de 15 partidos" in r.attempts[side].note


def test_missing_play_by_play_leaves_attempts_empty_and_says_so(data, cfg, params):
    from sports.hockey.team_engine import predict

    tg, pg = data
    bare = tg.drop(columns=["att", "opp_att", "sog_p1", "sog_p2", "sog_p3", "opp_sog_p1", "opp_sog_p2", "opp_sog_p3", "en_for", "opp_en_for"])
    r = predict(cfg, params, bare, pg, 10, 1, _as_of(tg), walk=pd.DataFrame())
    assert r.status == "ok" and r.shots["home"].mean > 0
    assert r.attempts["home"].mean is None and "jugada a jugada" in r.attempts["home"].note
    assert r.period_shots == {}


def test_environment_is_one_object_for_the_skater_engine(result):
    env = result.environment()
    assert env["status"] == "ok" and env["model"] == "nhl-equipos-v1"
    for block in ("shots", "attempts", "pp_chances"):
        for side in ("home", "away"):
            item = env[block][side]
            assert item["mean"] > 0 and item["sd"] > 0 and item["n"] >= 15
    assert set(env["rest"]) == {"home_b2b", "away_b2b"} and env["goals"]["home"] == pytest.approx(result.goals.mu_h)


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
