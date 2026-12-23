# tests/test_nba_player_engine.py
"""Motor de jugadores NBA: de los últimos partidos de los dos equipos a media, distribución y probabilidad por jugador."""
import numpy as np
import pandas as pd
import pytest

from sports.basketball import player_math as pm
from sports.basketball.player_engine import (PARAMS_PATH, GameContext, PlayerParams, default_context, load_params,
                                             project_game)

START = pd.Timestamp("2026-12-20 00:00:00")
# jugador: (minutos, rebotes, asistencias, triples intentados, triples, dobles, libres); los minutos suman 240
LINES = {1: (36, 9, 6, 8, 3, 5, 4), 2: (34, 4, 8, 6, 2, 4, 3), 3: (32, 6, 3, 5, 2, 3, 2), 4: (30, 8, 2, 2, 1, 4, 2),
         5: (28, 5, 2, 4, 1, 3, 1), 6: (26, 3, 3, 3, 1, 2, 1), 7: (22, 4, 1, 2, 1, 2, 1), 8: (18, 2, 2, 2, 0, 2, 0),
         9: (14, 2, 1, 1, 0, 1, 1)}
PRIORS = {"all": dict(reb=0.17, ast=0.10, fg3a=0.15, fg2m=0.12, ftm=0.07, fg3_pct=0.35),
          "PG": dict(reb=0.12, ast=0.18, fg3a=0.17, fg2m=0.11, ftm=0.07, fg3_pct=0.35)}


def params(**over) -> PlayerParams:
    base = dict(model="prueba", max_games=40, min_games=15, candidate_games=5, half_life=2.0, recent_weight=0.7, ceiling=42.0,
                edges=(20.0,), nodes=((0.5, 1.0, 1.5), (0.8, 1.0, 1.2)),
                k=dict(reb=120.0, ast=60.0, fg3a=30.0, fg2m=60.0, ftm=60.0), fg3_pct_k=200.0, rival_ridge=300.0,
                rival_columns={}, priors=PRIORS)
    base.update(over)
    return PlayerParams(**base)


def league(n=20, conceded_by_away=36.0):
    """Equipos 1 (local) y 2 (visitante), `n` partidos cada uno contra otros; jugadores 101..109 y 201..209 con números fijos."""
    team_rows, player_rows = [], []
    for g in range(n):
        day = pd.Timestamp("2026-11-01") + pd.Timedelta(days=g)
        for team, opp_base, gid, opp_tries in ((1, 10, 100 + g, 36.0), (2, 20, 200 + g, conceded_by_away)):
            opp = opp_base + g % 4
            common = dict(game_id=gid, start_utc=day, in_model=1, minutes=240.0, pts=110.0, opp_pts=110.0, poss=100.0)
            team_rows.append(dict(common, team_id=team, opp_id=opp, is_home=g % 2, fg3a=36.0))
            team_rows.append(dict(common, team_id=opp, opp_id=team, is_home=1 - g % 2, fg3a=opp_tries))
            for number, (minutes, reb, ast, fg3a, fg3m, fg2m, ftm) in LINES.items():
                player_rows.append(dict(game_id=gid, team_id=team, player_id=100 * team + number, name=f"J{100 * team + number}",
                                        start_utc=day, in_model=1, seconds=60.0 * minutes, reb=float(reb), ast=float(ast),
                                        fg3a=float(fg3a), fg3m=float(fg3m), fgm=float(fg3m + fg2m), ftm=float(ftm),
                                        pts=float(3 * fg3m + 2 * fg2m + ftm), started=int(minutes >= 28)))
    return pd.DataFrame(player_rows), pd.DataFrame(team_rows)


def context(**over) -> GameContext:
    return GameContext(home_id=1, away_id=2, start_utc=START, **over)


def project(pg, tg, ctx=None, par=None, positions=None):
    return {p.player_id: p for p in project_game(pg, tg, ctx or context(), par or params(), positions)}


def spread(pmf):
    k = np.arange(len(pmf))
    return float((pmf * k ** 2).sum() - (pmf * k).sum() ** 2)


def test_mean_is_shrunk_rate_times_expected_minutes():
    pg, tg = league()
    player = project(pg, tg, positions={101: "PG"})[101]
    reb = player.stats["reb"]
    assert player.status == "ok" and player.games == 20 and player.minutes == pytest.approx(36.0)
    assert reb.mean == pytest.approx((180 + 120 * 0.12) / (720 + 120) * 36.0)
    assert reb.pmf.sum() == pytest.approx(1.0, abs=1e-8)
    assert (reb.pmf * np.arange(len(reb.pmf))).sum() == pytest.approx(reb.mean, abs=1e-6)
    assert reb.model == "prueba" and reb.games == 20
    assert "base" in reb.why and "20 partidos" in reb.why


def test_probability_interval_and_error_margin_come_from_the_distribution():
    pg, tg = league()
    reb = project(pg, tg)[101].stats["reb"]
    assert reb.prob_over(8.5) == pytest.approx(reb.pmf[9:].sum())
    assert reb.prob_under(8.5) == pytest.approx(1.0 - reb.prob_over(8.5))
    assert reb.prob_over(8.0) + reb.prob_under(8.0) == pytest.approx(1.0 - reb.pmf[8])
    low, high = reb.interval
    assert low < reb.mean < high and reb.pmf[low:high + 1].sum() >= 0.90
    assert reb.mean_interval[0] < reb.mean < reb.mean_interval[1]


def test_fewer_than_15_games_gives_no_probability():
    pg, tg = league(n=10)
    player = project(pg, tg)[101]
    reb = player.stats["reb"]
    assert player.status == "muestra_insuficiente" and player.games == 10
    assert reb.mean is not None and reb.pmf is None and reb.prob_over(8.5) is None and reb.interval is None
    assert "menos de 15" in reb.why
    assert player.sample(10, np.random.default_rng(1)) is None


def test_only_earlier_games_are_used():
    pg, tg = league()
    later_p = pg[pg["game_id"] == 119].assign(game_id=999, start_utc=START, reb=40.0, seconds=60.0)
    later_t = tg[tg["game_id"] == 119].assign(game_id=999, start_utc=START)
    before = project(pg, tg)[101]
    after = project(pd.concat([pg, later_p]), pd.concat([tg, later_t]))[101]
    assert after.stats["reb"].mean == pytest.approx(before.stats["reb"].mean)
    assert after.minutes == pytest.approx(before.minutes) and after.games == 20


def test_window_is_capped_at_the_last_games():
    pg, tg = league(n=30)
    pg.loc[(pg["player_id"] == 101) & (pg["game_id"] < 110), "reb"] = 30.0       # los 10 más viejos, muy distintos
    capped = project(pg, tg, par=params(max_games=20))[101]
    whole = project(pg, tg, par=params(max_games=40))[101]
    assert capped.games == 20 and whole.games == 30
    assert capped.stats["reb"].mean == pytest.approx((180 + 120 * 0.17) / (720 + 120) * 36.0)
    assert whole.stats["reb"].mean > capped.stats["reb"].mean


def test_threes_are_attempts_times_shrunk_accuracy():
    pg, tg = league()
    pg.loc[pg["player_id"] == 109, "fg3m"] = 1.0                                 # 20 de 20 en triples: racha
    pg.loc[pg["player_id"] == 109, "fgm"] = 2.0
    out = project(pg, tg)
    star, hot = out[101].stats["fg3m"], out[109].stats["fg3m"]
    tries = (160 + 30 * 0.15) / (720 + 30)
    assert star.mean == pytest.approx(tries * (60 + 200 * 0.35) / (160 + 200) * 36.0)
    assert hot.mean == pytest.approx((20 + 30 * 0.15) / (280 + 30) * (20 + 200 * 0.35) / (20 + 200) * 14.0)
    assert hot.mean < 0.5 * 1.0                                                  # lejos de "un triple por partido"
    assert "acierto" in star.why


def test_points_and_combinations_add_up_and_share_the_minutes():
    pg, tg = league()
    stats = project(pg, tg)[101].stats
    parts = {s: stats[s].mean for s in ("reb", "ast", "pts")}
    assert stats["pts"].mean > 3 * stats["fg3m"].mean
    assert stats["pra"].mean == pytest.approx(sum(parts.values()))
    assert stats["pr"].mean == pytest.approx(parts["pts"] + parts["reb"])
    assert stats["pa"].mean == pytest.approx(parts["pts"] + parts["ast"])
    assert stats["ra"].mean == pytest.approx(parts["reb"] + parts["ast"])
    assert (stats["pra"].pmf * np.arange(len(stats["pra"].pmf))).sum() == pytest.approx(stats["pra"].mean, abs=1e-5)
    apart = sum(spread(stats[s].pmf) for s in ("reb", "ast", "pts"))
    assert spread(stats["pra"].pmf) > apart                                      # los minutos comunes los mueven juntos
    assert "triples, dobles y libres" in stats["pts"].why


def test_unknown_position_uses_the_league_average_and_says_so():
    pg, tg = league()
    known = project(pg, tg, positions={101: "PG"})[101].stats["ast"]
    unknown = project(pg, tg)[101].stats["ast"]
    assert unknown.mean == pytest.approx((120 + 60 * 0.10) / (720 + 60) * 36.0)
    assert known.mean > unknown.mean
    assert "posición desconocida" in unknown.why


def test_missing_stat_is_null_not_zero():
    pg, tg = league()
    pg.loc[(pg["player_id"] == 101) & (pg["game_id"] == 105), "ast"] = np.nan
    stats = project(pg, tg)[101].stats
    for name in ("ast", "pra", "pa", "ra"):
        assert stats[name].mean is None and stats[name].pmf is None and stats[name].prob_over(3.5) is None
        assert "falta" in stats[name].why
    assert stats["reb"].mean is not None and stats["pts"].pmf is not None


def test_confirmed_absence_removes_the_player_and_shares_his_minutes():
    pg, tg = league()
    usual = project(pg, tg)
    short = project(pg, tg, ctx=context(absent=frozenset({101})))
    assert 101 not in short and 201 in short
    home = [p for p in short.values() if p.team_id == 1]
    assert sum(p.minutes for p in home) == pytest.approx(240.0)
    assert all(p.minutes > usual[p.player_id].minutes for p in home)
    assert short[201].minutes == pytest.approx(usual[201].minutes)              # al otro equipo no le cambia nada
    assert "ausencias" in short[102].stats["reb"].why
    assert short[102].stats["reb"].mean > usual[102].stats["reb"].mean


def test_full_list_of_who_plays_fills_the_240_minutes():
    pg, tg = league()
    usual = project(pg, tg)
    everyone = project(pg, tg, ctx=context(playing={1: frozenset(range(101, 110))}))
    assert everyone[105].minutes == pytest.approx(usual[105].minutes)           # juegan todos: nada que repartir
    pg = pg[~((pg["player_id"] == 101) & (pg["game_id"] % 2 == 0))]              # el 101 se pierde la mitad de los partidos
    by_list = project(pg, tg, ctx=context(playing={1: frozenset(range(102, 110))}))
    by_absence = project(pg, tg, ctx=context(absent=frozenset({101})))
    assert sorted(p for p in by_list if p < 200) == list(range(102, 110))
    assert sum(p.minutes for p in by_list.values() if p.team_id == 1) == pytest.approx(240.0)
    # solo "el 101 es baja": se reparte lo que venía jugando contando sus ausencias (menos de 36), no hasta llenar 240
    shared = sum(p.minutes for p in by_absence.values() if p.team_id == 1) - 204.0
    assert 10.0 < shared < 30.0
    assert "lista confirmada" in by_list[102].stats["reb"].why and "ausencias" in by_absence[102].stats["reb"].why


def test_player_not_seen_in_the_last_team_games_is_not_projected():
    pg, tg = league()
    pg = pg[~((pg["player_id"] == 109) & (pg["game_id"] >= 114))]                # no juega los últimos 6
    assert 109 not in project(pg, tg) and 108 in project(pg, tg)
    assert 109 in project(pg, tg, par=params(candidate_games=7))


def test_rival_that_concedes_more_threes_raises_threes_only():
    pg, tg = league(conceded_by_away=45.0)
    plain = project(pg, tg)[101].stats
    adjusted = project(pg, tg, par=params(rival_columns={"fg3m": "fg3a"}))[101].stats
    assert adjusted["fg3m"].mean > 1.05 * plain["fg3m"].mean
    assert adjusted["reb"].mean == pytest.approx(plain["reb"].mean)
    assert adjusted["pts"].mean > plain["pts"].mean
    assert "rival" in adjusted["fg3m"].why and "rival" not in adjusted["reb"].why


def test_team_engine_factor_from_the_context_replaces_the_rival_adjustment():
    pg, tg = league(conceded_by_away=45.0)
    plain = project(pg, tg)[101].stats
    ctx = context(team_factors={(1, "reb"): 1.10, (1, "fg3m"): 0.90})
    fed = project(pg, tg, ctx=ctx, par=params(rival_columns={"fg3m": "fg3a"}))[101].stats
    assert fed["reb"].mean == pytest.approx(1.10 * plain["reb"].mean)
    assert fed["fg3m"].mean == pytest.approx(0.90 * plain["fg3m"].mean)
    assert "motor de equipos" in fed["reb"].why


def test_sampler_reproduces_the_distribution_and_is_seeded():
    pg, tg = league()
    player = project(pg, tg)[101]
    draws = player.sample(40000, np.random.default_rng(7))
    again = player.sample(40000, np.random.default_rng(7))
    assert np.array_equal(draws["pra"], again["pra"])
    assert draws["reb"].mean() == pytest.approx(player.stats["reb"].mean, abs=0.08)
    assert (draws["pra"] > 37.5).mean() == pytest.approx(player.stats["pra"].prob_over(37.5), abs=0.012)
    assert np.array_equal(draws["pts"], 3 * draws["fg3m"] + 2 * draws["fg2m"] + draws["ftm"])
    assert draws["min"].mean() == pytest.approx(36.0, abs=0.1)


def test_default_context_reads_the_stored_games():
    pg, tg = league()
    ctx = default_context(tg, 1, 2, START, game_id=5, absent=[101])
    assert (ctx.home_id, ctx.away_id, ctx.game_id) == (1, 2, 5)
    assert ctx.rest_days == {1: 30, 2: 30} and ctx.b2b == {1: False, 2: False}
    assert ctx.possessions == pytest.approx(100.0) and ctx.team_points[1] == pytest.approx(110.0)
    assert ctx.home_margin == pytest.approx(0.0) and ctx.blowout_prob is None
    assert ctx.absent == frozenset({101}) and "datos guardados" in ctx.source
    assert 101 not in project(pg, tg, ctx=ctx)


def test_repository_parameters_load_and_are_consistent():
    par = load_params()
    assert par.model == "nba-jugadores-v1" and par.min_games == 15 and 20 <= par.max_games <= 40
    assert len(par.nodes) == len(par.edges) + 1
    for row in par.nodes:
        assert np.mean(row) == pytest.approx(1.0, abs=1e-3) and min(row) >= 0.0
    for position in ("all", "PG", "SG", "SF", "PF", "C"):
        assert set(par.priors[position]) >= {"reb", "ast", "fg3a", "fg2m", "ftm", "fg3_pct"}
    assert set(par.k) == {"reb", "ast", "fg3a", "fg2m", "ftm"}
    assert set(par.rival_columns) <= {"reb", "ast", "fg3m", "fg2m", "ftm"}
    pg, tg = league()
    assert project_game(pg, tg, context())[0].stats["reb"].model == "nba-jugadores-v1"     # sin parámetros: los del repositorio


# ----------------------------------------------------------------------------- roturas que antes no se notaban

def test_minutes_scenarios_come_from_the_bucket_of_the_expected_minutes():
    pg, tg = league()
    pg.loc[pg["player_id"] == 107, "seconds"] = 60.0 * 20                        # justo en el corte de 20 minutos
    out = project(pg, tg)
    assert out[101].minutes_nodes == pytest.approx(36.0 * np.array([0.8, 1.0, 1.2]))      # tramo de los que juegan mucho
    assert out[109].minutes_nodes == pytest.approx(14.0 * np.array([0.5, 1.0, 1.5]))      # tramo de los que juegan poco
    assert out[107].minutes_nodes == pytest.approx(20.0 * np.array([0.8, 1.0, 1.2]))      # el corte cae en el tramo de arriba
    assert spread(out[109].stats["reb"].pmf) > spread(out[101].stats["reb"].pmf) * out[109].stats["reb"].mean / out[101].stats["reb"].mean


def test_points_mean_counts_each_basket_once():
    pg, tg = league()
    stats = project(pg, tg)[101].stats                                           # 20 partidos: 720 minutos
    threes = (160 + 30 * 0.15) / (720 + 30) * (60 + 200 * 0.35) / (160 + 200)    # intentos por acierto
    twos = (100 + 60 * 0.12) / (720 + 60)                                        # dobles = canastas menos triples
    free = (80 + 60 * 0.07) / (720 + 60)
    assert stats["pts"].mean == pytest.approx(36.0 * (3 * threes + 2 * twos + free))
    assert stats["pts"].mean == pytest.approx(3 * stats["fg3m"].mean + 36.0 * (2 * twos + free))


def test_recent_games_weigh_more_in_the_expected_minutes():
    pg, tg = league()
    pg.loc[(pg["player_id"] == 101) & (pg["game_id"] >= 117), "seconds"] = 60.0 * 20     # sus 3 últimos: 20 minutos
    player = project(pg, tg)[101]
    assert player.minutes == pytest.approx(pm.expected_minutes(np.array([36.0] * 17 + [20.0] * 3), 2.0, 0.7))
    assert player.minutes < 33.6 < pm.expected_minutes(np.array([20.0] * 3 + [36.0] * 17), 2.0, 0.7)     # 33.6: media simple


def test_probability_starts_exactly_at_15_games():
    for games, status in ((14, "muestra_insuficiente"), (15, "ok")):
        pg, tg = league(n=games)
        player = project(pg, tg)[101]
        assert player.status == status and player.games == games
        assert (player.stats["reb"].pmf is not None) == (status == "ok")


def test_overtime_game_does_not_inflate_the_expected_minutes():
    pg, tg = league()
    pg.loc[pg["game_id"] == 119, "seconds"] *= 265.0 / 240.0                     # el último fue a prórroga: todos juegan más
    tg.loc[tg["game_id"] == 119, "minutes"] = 265.0
    player = project(pg, tg)[101]
    assert player.minutes == pytest.approx(36.0)                                 # en escala de 48 minutos sigue en 36
    assert player.stats["reb"].mean == pytest.approx((180 + 120 * 0.17) / (720 + 36 * 25 / 240 + 120) * 36.0)


def test_games_outside_the_model_are_ignored():
    pg, tg = league()
    day = pd.Timestamp("2026-12-10")
    friendly_p = pg[pg["game_id"] == 119].assign(game_id=950, start_utc=day, in_model=0, reb=40.0, seconds=60.0 * 5)
    friendly_t = tg[tg["game_id"] == 119].assign(game_id=950, start_utc=day, in_model=0)
    before = project(pg, tg)[101]
    after = project(pd.concat([pg, friendly_p]), pd.concat([tg, friendly_t]))[101]
    assert after.games == 20 and after.minutes == pytest.approx(before.minutes)
    assert after.stats["reb"].mean == pytest.approx(before.stats["reb"].mean)


# ----------------------------------------------------------------------------- segunda ronda: lo que pidió la revisión

def test_rival_adjustment_is_switched_off_in_the_repository_parameters(tmp_path):
    assert load_params().rival_columns == {}
    pg, tg = league(conceded_by_away=45.0)
    stats = {p.player_id: p for p in project_game(pg, tg, context())}[101].stats
    assert "rival" not in stats["fg3m"].why and "rival" not in stats["pts"].why
    text = PARAMS_PATH.read_text(encoding="utf-8")
    assert text.count("enabled = false") == 1
    switched = tmp_path / "on.toml"
    switched.write_text(text.replace("enabled = false", "enabled = true"), encoding="utf-8")
    assert load_params(switched).rival_columns == {"fg3m": "fg3a", "fg2m": "pts", "ftm": "pts"}     # el código sigue ahí


def test_explanations_use_plain_names_not_column_names():
    pg, tg = league(conceded_by_away=45.0)
    pg.loc[(pg["player_id"] == 102) & (pg["game_id"] == 105), "ftm"] = np.nan
    ctx = context(team_factors={(1, "fg2m"): 1.10})
    out = project(pg, tg, ctx=ctx, par=params(rival_columns={"fg3m": "fg3a"}), positions={101: "PG"})
    texts = [s.why for p in (out[101], out[102]) for s in p.stats.values()]
    for raw in ("fg3a", "fg3m", "fg2m", "ftm", "pts", "PG"):
        assert not any(raw in text for text in texts), raw
    assert "en dobles" in out[101].stats["pts"].why                              # ajuste del motor de equipos
    assert "triples intentados" in out[101].stats["fg3m"].why                    # ajuste por rival
    assert "tiros libres" in out[102].stats["pts"].why                           # dato que falta
    assert "base" in out[101].stats["reb"].why


def test_back_from_a_long_absence_gives_no_probability_until_15_games():
    pg, tg = league()
    away_p = pg[~((pg["player_id"] == 101) & pg["game_id"].between(110, 113))]   # el 101 se perdió 4 partidos del equipo
    out = project(away_p, tg)
    back, mate = out[101], out[102]
    assert back.status == "muestra_insuficiente" and back.games == 16            # 16 partidos, pero solo 6 desde que volvió
    reb = back.stats["reb"]
    assert reb.mean is not None and reb.pmf is None and reb.prob_over(8.5) is None and reb.at_least(9) is None
    assert "volvió tras 4 partidos" in reb.why and "lleva 6" in reb.why and "sin probabilidad" in reb.why
    assert mate.status == "ok" and mate.stats["reb"].pmf is not None
    assert back.sample(5, np.random.default_rng(1)) is None


def test_role_change_gives_no_probability():
    pg, tg = league()
    pg.loc[(pg["player_id"] == 108) & (pg["game_id"] >= 115), "started"] = 1     # suplente que pasa a titular
    out = project(pg, tg)
    assert out[108].status == "muestra_insuficiente" and out[108].games == 20
    assert "cambió de rol" in out[108].stats["ast"].why and "sin probabilidad" in out[108].stats["ast"].why
    assert out[101].status == "ok"
    no_column = project(pg.drop(columns="started"), tg)                          # sin el dato de titular no se mira el rol
    assert no_column[108].status == "ok"


def test_a_team_game_without_player_rows_is_not_an_absence():
    pg, tg = league()
    hole = pg[~pg["game_id"].between(110, 113) | (pg["team_id"] != 1)]           # 4 partidos del equipo 1 sin filas de nadie
    player = project(hole, tg)[101]
    assert player.status == "ok" and player.games == 16


def test_at_least_n_is_over_n_minus_a_half():
    pg, tg = league()
    reb = project(pg, tg)[101].stats["reb"]
    assert reb.at_least(10) == pytest.approx(reb.pmf[10:].sum())
    assert reb.at_least(10) == reb.prob_over(9.5)
    assert reb.at_least(10) != reb.prob_over(10.5) and reb.at_least(10) != reb.prob_over(10)
    assert reb.at_least(10) - reb.prob_over(10) == pytest.approx(reb.pmf[10])     # "10 o más" incluye el 10 justo
    assert reb.at_least(0) == pytest.approx(1.0)


def test_two_teams_player_rows_give_the_same_as_the_whole_league():
    pg, tg = league()
    rival_of = tg[tg["team_id"].isin([1, 2])].set_index("game_id")["opp_id"]     # los rivales también tienen jugadores
    others = pg.assign(team_id=pg["game_id"].map(rival_of), reb=pg["reb"] * 3, seconds=pg["seconds"] * 0.5)
    others["player_id"] = 100 * others["team_id"] + others["player_id"] % 100
    whole = pd.concat([pg, others], ignore_index=True)
    par = params(rival_columns={"fg3m": "fg3a", "fg2m": "pts"})
    two = project_game(pg, tg, context(), par, {101: "PG"})                      # producción: jugadores de los dos equipos
    league_wide = project_game(whole, tg, context(), par, {101: "PG"})           # la herramienta de medición: todos
    assert [p.player_id for p in two] == [p.player_id for p in league_wide] and len(two) == 18
    for a, b in zip(two, league_wide):
        assert a.minutes == b.minutes and a.status == b.status
        for stat in a.stats:
            assert a.stats[stat].mean == b.stats[stat].mean and a.stats[stat].why == b.stats[stat].why
            assert np.array_equal(a.stats[stat].pmf, b.stats[stat].pmf)


def test_position_can_come_from_a_column_of_the_player_rows():
    pg, tg = league()
    pg["position_role"] = np.where(pg["player_id"] == 101, "PG", None)
    pg.loc[pg["player_id"] == 102, "position_role"] = "Base"                     # un valor que no es PG, SG, SF, PF ni C
    by_map = project(pg, tg, positions={101: "PG"})[101]
    by_column = project(pg, tg, par=params(position_column="position_role"))
    assert by_column[101].position == "PG" and by_column[101].stats["reb"].mean == by_map.stats["reb"].mean
    assert by_column[102].position is None and "posición desconocida" in by_column[102].stats["reb"].why
    assert by_column[103].position is None
    assert project(pg, tg, par=params(position_column="position_role"), positions={101: "C"})[101].position is None   # manda lo que se pasa
    assert project(pg, tg, par=params(position_column="no_existe"))[101].position is None
    assert load_params().position_column == "position_role"


def test_probability_interval_moves_the_mean_to_the_ends_of_its_error_margin():
    pg, tg = league()
    player = project(pg, tg)[101]
    reb = player.stats["reb"]
    low, high = player.prob_interval("reb", 8.5)
    assert low < reb.prob_over(8.5) < high
    by_hand = pm.poisson_by_node(player.node_means["reb"] * reb.mean_interval[0] / reb.mean, 60).mean(axis=0)
    assert low == pytest.approx(pm.prob_over(by_hand, 8.5), abs=1e-9)
    for stat, line in (("pts", 22.5), ("pra", 38.5), ("pa", 28.5), ("ra", 14.5), ("fg3m", 2.5)):
        ends = player.prob_interval(stat, line)
        assert ends[0] < player.stats[stat].prob_over(line) < ends[1]
    few = league(n=10)
    assert project(*few)[101].prob_interval("reb", 8.5) is None                  # sin probabilidad no hay intervalo


def test_probability_interval_of_many_lines_builds_the_two_distributions_once(monkeypatch):
    # la casa vende decenas de escalones por jugador y mercado: los dos extremos se arman una vez, no una por línea
    from sports.basketball import player_engine as engine

    pg, tg = league()
    player, fresh = project(pg, tg)[101], project(pg, tg)[101]
    calls, real = [], engine._stat_pmfs
    monkeypatch.setattr(engine, "_stat_pmfs", lambda node_means: calls.append(1) or real(node_means))
    rungs = [player.prob_interval("pts", n - 0.5) for n in range(10, 40, 2)]
    assert len(calls) == 2                                                   # un extremo y el otro del margen de la media
    assert [player.prob_interval("reb", n - 0.5) for n in (6, 8)] and len(calls) == 4       # otro mercado: otras dos
    monkeypatch.setattr(engine, "_stat_pmfs", real)
    assert rungs == [fresh.prob_interval("pts", n - 0.5) for n in range(10, 40, 2)]        # y da lo mismo que armándolas
    assert rungs[0][1] > rungs[-1][1] and all(low <= high for low, high in rungs)


def test_parameters_carry_the_date_of_their_typical_values(tmp_path):
    """`typical_cut`: día del último partido con que se midieron los valores típicos; un archivo viejo sin él sigue leyéndose."""
    cut = load_params().typical_cut
    assert isinstance(cut, str) and pd.Timestamp(cut) == pd.Timestamp(cut).normalize()
    undated = tmp_path / "sin_fecha.toml"
    undated.write_text("\n".join(ln for ln in PARAMS_PATH.read_text(encoding="utf-8").splitlines() if not ln.startswith("typical_cut")),
                       encoding="utf-8")
    assert load_params(undated).typical_cut is None
