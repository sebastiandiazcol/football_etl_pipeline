# tests/test_nba_player_engine_check.py
"""Herramienta que mide el motor de jugadores NBA contra el modelo de hoy (`tools/nba_player_check.py`)."""
import sqlite3
import types

import numpy as np
import pandas as pd
import pytest
from scipy.stats import poisson

from sports.basketball.player_engine import GameContext
from tests.test_nba_player_engine import LINES, league, params, project
from tools import nba_player_check as check


def with_final_game(n=20):
    """La liga de prueba más un partido 1 contra 2 al final: el único en que los dos equipos tienen historia."""
    pg, tg = league(n)
    day = pd.Timestamp("2026-12-19 23:00:00")
    extra_t = [dict(game_id=900, start_utc=day, in_model=1, minutes=240.0, pts=110.0, opp_pts=110.0, poss=100.0, team_id=a,
                    opp_id=b, is_home=home, fg3a=36.0) for a, b, home in ((1, 2, 1), (2, 1, 0))]
    extra_p = pg[pg["game_id"].isin([119, 219])].assign(game_id=900, start_utc=day)
    tg, pg = pd.concat([tg, pd.DataFrame(extra_t)], ignore_index=True), pd.concat([pg, extra_p], ignore_index=True)
    tg["day"], pg["day"] = check.local_day(tg["start_utc"]), check.local_day(pg["start_utc"])
    return pg, tg


def test_central_line_is_where_todays_model_is_closest_to_even():
    assert check.central_line(4.2, normal=False) == 4.5       # Poisson 4.2: P(más de 4.5) = 0.41, P(más de 3.5) = 0.60
    assert check.central_line(23.7, normal=True) == 23.5
    assert check.median_line([1, 2, 2, 3, 9]) == 2.5


def test_eligible_games_need_history_of_both_teams():
    pg, tg = with_final_game()
    games = check.eligible_games(tg, 15)
    assert games["game_id"].tolist() == [900]
    assert (int(games["home_id"].iloc[0]), int(games["away_id"].iloc[0])) == (1, 2)
    assert check.eligible_games(tg, 21).empty


def scored(p_new, p_old, over, games):
    return pd.DataFrame(dict(p_new=p_new, p_prod=p_old, over=over, game_id=games))


def test_compare_reports_the_difference_with_an_interval_by_games():
    rng = np.random.default_rng(3)
    truth = rng.uniform(0.2, 0.8, 600)
    over = (rng.uniform(size=600) < truth).astype(float)
    rows = scored(truth, np.full(600, 0.5), over, np.repeat(np.arange(60), 10))
    out = check.compare(rows)
    assert out["n"] == 600 and out["games"] == 60
    assert out["ll_diff"] == pytest.approx(out["ll_new"] - out["ll_old"])
    assert out["ll_lo"] < out["ll_diff"] < out["ll_hi"] < 0.0 and out["br_hi"] < 0.0
    same = check.compare(scored(truth, truth, over, np.repeat(np.arange(60), 10)))
    assert same["ll_diff"] == 0.0 and same["ll_lo"] == 0.0 and same["ll_hi"] == 0.0


def test_compare_skips_rows_without_both_probabilities_and_resamples_whole_games():
    rows = scored([0.7, 0.6, None, 0.4], [0.5, None, 0.5, 0.5], [1.0, 1.0, 0.0, 0.0], [1, 1, 1, 1])
    out = check.compare(rows)
    assert out["n"] == 2 and out["games"] == 1
    assert out["ll_lo"] == pytest.approx(out["ll_diff"]) and out["ll_hi"] == pytest.approx(out["ll_diff"])   # un solo partido
    assert check.compare(scored([None], [0.5], [1.0], [1]))["n"] == 0


def test_calibration_and_bet_zone_compare_what_is_said_with_what_happens():
    cal = check.calibration([0.15, 0.15, 0.65, 0.65], [0.0, 1.0, 1.0, 1.0])
    assert cal["tramo"].tolist() == ["0.1-0.2", "0.6-0.7"] and cal["pasa"].tolist() == [0.5, 1.0]
    n, says, happens = check.bet_zone([0.70, 0.30, 0.55, 0.90], [1.0, 1.0, 1.0, 1.0])
    assert n == 2 and says == pytest.approx(0.70) and happens == pytest.approx(0.5)       # 0.30 es "menos de" al 70 %: falló


def test_typical_values_use_only_games_before_the_cut():
    pg, tg = with_final_game()
    par = params()
    values = check.typical_values(tg, pg, {101: "PG"}, par, "2026-11-11")       # 10 días: 20 partidos de 40
    minutes = sum(m for m, *_ in LINES.values())
    assert values["games"] == 20 and values["rows"] == 20 * 9
    assert values["priors"]["all"]["reb"] == pytest.approx(sum(v[1] for v in LINES.values()) / minutes)
    assert values["priors"]["PG"]["ast"] == pytest.approx(6 / 36) and values["priors"]["PG"]["rows"] == 10
    assert values["priors"]["all"]["fg3_pct"] == pytest.approx(sum(v[4] for v in LINES.values()) / sum(v[3] for v in LINES.values()))
    assert values["priors"]["all"]["fg2m"] == pytest.approx(sum(v[5] for v in LINES.values()) / minutes)
    assert sum(values["node_rows"]) == 0                                         # nadie llega a 15 partidos antes del corte
    late = check.typical_values(tg, pg, {}, par, "2026-12-01")
    assert sum(late["node_rows"]) == 18 * 5 and len(late["nodes"]) == len(par.edges) + 1
    assert all(len(row) == check.NODE_COUNT and np.mean(row) == pytest.approx(1.0) for row in late["nodes"])


def test_minutes_history_expects_from_earlier_games_only():
    pg, tg = league()
    pg.loc[(pg["player_id"] == 101) & (pg["game_id"] == 119), "seconds"] = 60.0 * 10       # el último partido, raro
    history = check.minutes_history(tg, pg, params())
    last = history[(history["real"] == 10.0)]
    assert len(last) == 1 and last["expected"].iloc[0] == pytest.approx(36.0)   # lo esperado no vio ese partido


def test_scenarios_decide_what_the_engine_is_told_about_who_plays():
    game = types.SimpleNamespace(game_id=900, home_id=1, away_id=2)
    actual = pd.DataFrame(dict(team_id=[1, 1, 2]), index=[101, 102, 201])
    listed = {900: {103, 205}, 901: {101}}
    assert check.scenario_inputs("strict", game, actual, listed) == (frozenset(), None)        # nada del partido
    assert check.scenario_inputs("absences", game, actual, listed) == (frozenset({103, 205}), None)
    assert check.scenario_inputs("absences", types.SimpleNamespace(game_id=7, home_id=1, away_id=2), actual, listed)[0] == frozenset()
    absent, playing = check.scenario_inputs("lineup", game, actual, listed)
    assert absent == frozenset() and playing == {1: frozenset({101, 102}), 2: frozenset({201})}
    with pytest.raises(ValueError):
        check.scenario_inputs("otra", game, actual, listed)


def test_engine_rows_score_the_same_lines_and_know_the_absences_only_when_told():
    pg, tg = with_final_game()
    game = types.SimpleNamespace(game_id=900, home_id=1, away_id=2, start_utc=pd.Timestamp("2026-12-19 23:00:00"))
    tg_prev, pg_prev = tg[tg["game_id"] != 900], pg[pg["game_id"] != 900]
    rows = [dict(player_id=101, stat="reb", line=8.5), dict(player_id=102, stat="pra", line=30.5),
            dict(player_id=999, stat="reb", line=3.5)]
    played = set(pg[pg["game_id"] == 900]["player_id"])
    strict = check.engine_rows(rows, game, tg_prev, pg_prev, {101: "PG"}, params())
    expected = project(pg_prev, tg_prev, ctx=GameContext(home_id=1, away_id=2, start_utc=game.start_utc), positions={101: "PG"})
    assert strict[0]["p_new"] == pytest.approx(expected[101].stats["reb"].prob_over(8.5))
    assert strict[0]["mean_new"] == pytest.approx(expected[101].stats["reb"].mean) and strict[0]["model_new"] == "prueba"
    assert 0.0 < strict[0]["p_pos"] < 1.0 and strict[1]["p_pos"] is None
    assert strict[2]["p_new"] is None                                           # jugador que el motor no proyecta
    short = check.engine_rows(rows, game, tg_prev, pg_prev, {}, params(), absent=frozenset({103}))
    assert short[0]["min_new"] > strict[0]["min_new"] and strict[0]["min_new"] == pytest.approx(36.0)
    lineup = check.engine_rows(rows, game, tg_prev, pg_prev, {}, params(), playing={1: frozenset(played - {103})})
    assert lineup[0]["min_new"] == pytest.approx(short[0]["min_new"])           # en esta liga de prueba las dos reglas coinciden


def test_report_shows_both_windows_and_the_coverage():
    rng = np.random.default_rng(5)
    n = 240
    over = (rng.uniform(size=n) < 0.5).astype(float)
    rows = pd.DataFrame(dict(game_id=np.repeat(np.arange(24), 10), player_id=np.tile(np.arange(10), 24), stat="reb",
                             line=4.5, kind="mid", y=over * 6.0, over=over, p_prod=0.5, p_new=0.45 + 0.1 * over, p_simple=0.5,
                             p_pos=0.5, mean_prod=4.0, mean_new=4.5, min_prod=30.0, min_new=31.0, min_real=32.0,
                             start_utc=pd.Timestamp("2026-12-01") + pd.to_timedelta(np.repeat(np.arange(24), 10), unit="D")))
    text = check.report(rows, cut="2026-12-13")
    assert "SELECCIÓN" in text and "PRUEBA" in text and "TODO" in text
    assert "12 partidos" in text and "cobertura" in text and "error medio hoy 2.000, motor 1.000" in text
    alone = check.report(rows, cut="2026-12-13", only_selection=True)
    assert "SELECCIÓN" in alone and "PRUEBA" not in alone and "TODO" not in alone


def test_zone_gap_is_what_is_said_minus_what_happens_with_an_interval_by_games():
    rng = np.random.default_rng(11)
    over = (rng.uniform(size=800) < 0.60).astype(float)
    rows = pd.DataFrame(dict(game_id=np.repeat(np.arange(80), 10), over=over, p_new=0.70, p_prod=0.55))
    out = check.zone_gap(rows, "p_new")
    assert out["n"] == 800 and out["says"] == pytest.approx(0.70) and out["happens"] == pytest.approx(over.mean())
    assert out["gap"] == pytest.approx(0.70 - over.mean()) and 0.0 < out["lo"] < out["gap"] < out["hi"]   # promete de más
    assert check.zone_gap(rows, "p_prod")["n"] == 0                          # 55 % queda fuera de la zona
    under = check.zone_gap(rows.assign(p_new=0.30), "p_new")                 # 30 % de "más de" es 70 % de "menos de"
    assert under["says"] == pytest.approx(0.70) and under["happens"] == pytest.approx(1.0 - over.mean())
    one = check.zone_gap(rows[rows["game_id"] == 0], "p_new")                # un solo partido: se remuestrean partidos enteros
    assert one["lo"] == pytest.approx(one["gap"]) and one["hi"] == pytest.approx(one["gap"])
    assert check.zone_gap(rows.assign(p_new=np.nan), "p_new")["n"] == 0


def cut_rows():
    rng = np.random.default_rng(12)
    n = 1200
    truth = rng.uniform(0.25, 0.75, n)
    bench = np.tile(np.arange(20) >= 10, 60)                                 # en cada partido, 10 filas de suplentes
    rows = pd.DataFrame(dict(game_id=np.repeat(np.arange(60), 20), player_id=np.tile(np.arange(20), 60),
                             over=(rng.uniform(size=n) < truth).astype(float), stat=np.tile(["reb", "pts"], n // 2),
                             p_prod=0.5, p_new=np.where(bench, truth, 0.5),  # el motor solo sabe más de los suplentes
                             min_prod=np.where(bench, 12.0, 30.0)))
    rows.loc[rows.index[:40], "p_prod"] = np.nan                             # dos partidos sin probabilidad de hoy
    return rows


def test_cuts_separate_regulars_from_bench_players_and_join_markets():
    out = {c["label"]: c for c in check.cuts(cut_rows())}
    regular, low = out["20 minutos o más: los ocho"], out["menos de 20 minutos: los ocho"]
    assert regular["n"] == 580 and low["n"] == 580 and regular["games"] == 58      # sin las 40 filas que hoy no cubre
    assert regular["ll_diff"] == 0.0 and low["ll_hi"] < 0.0
    assert out["20 minutos o más: reb"]["n"] + out["20 minutos o más: pts"]["n"] == regular["n"]
    assert out["20 minutos o más: rebotes, asistencias y triples"]["n"] == out["20 minutos o más: reb"]["n"]
    assert out["menos de 20 minutos: puntos y combinadas"]["n"] == out["menos de 20 minutos: pts"]["n"]
    assert out["todos: los ocho"]["n"] == 1160
    assert "20 minutos o más: ast" not in out                                 # sin filas no hay renglón


def test_report_shows_the_cuts_and_the_rows_only_the_engine_covers():
    rows = cut_rows().assign(line=4.5, kind="mid", y=5.0, p_simple=0.5, p_pos=0.5, mean_prod=4.0, mean_new=4.5, min_new=20.0,
                             min_real=21.0, start_utc=pd.Timestamp("2026-12-01"))
    rows.loc[rows.index[:40], "p_new"] = 0.70                                 # ahí solo el motor da probabilidad
    text = check.report(rows, cut="2026-12-13", only_selection=True)
    assert "20 minutos o más: los ocho" in text and "menos de 20 minutos: reb" in text
    assert "solo el motor da probabilidad en 40 filas de 40 jugador-partido" in text
    assert "diferencia +" in text or "diferencia -" in text


# ----------------------------------------------------------------------------- producción de verdad, tandas y recorrido

def varied(finals=1):
    """La liga de prueba con números que cambian de un partido a otro (el modelo de hoy necesita varianza) y uno o dos
    partidos finales 1 contra 2, en días seguidos."""
    pg, tg = with_final_game()
    if finals == 2:
        day = pd.Timestamp("2026-12-20 23:00:00")
        tg = pd.concat([tg, tg[tg["game_id"] == 900].assign(game_id=901, start_utc=day)], ignore_index=True)
        pg = pd.concat([pg, pg[pg["game_id"] == 900].assign(game_id=901, start_utc=day)], ignore_index=True)
        tg["day"], pg["day"] = check.local_day(tg["start_utc"]), check.local_day(pg["start_utc"])
    even = (pg["game_id"] % 2 == 0).astype(float)
    pg["reb"], pg["ast"], pg["fgm"], pg["pts"] = pg["reb"] + 2 * even, pg["ast"] + even, pg["fgm"] + even, pg["pts"] + 2 * even
    return pg, tg


def final_game(tg, game_id=900):
    row = tg[(tg["game_id"] == game_id) & (tg["is_home"] == 1)].iloc[0]
    return types.SimpleNamespace(game_id=game_id, home_id=int(row["team_id"]), away_id=int(row["opp_id"]),
                                 start_utc=row["start_utc"], day=row["day"])


def data_folder(tmp_path, pg, tg):
    """Carpeta con un `gold.db` como el del proyecto, hecho con la liga de prueba."""
    with sqlite3.connect(tmp_path / "gold.db") as gold:
        tg.drop(columns="day").to_sql("team_game", gold, index=False)
        pg.drop(columns="day").to_sql("player_game", gold, index=False)
    return tmp_path


def test_production_rows_score_todays_real_model_on_the_lines_around_its_centre():
    pg, tg = varied()
    game = final_game(tg)
    tg_prev, pg_prev = tg[tg["day"] < game.day], pg[pg["day"] < game.day]
    actual = pg[(pg["game_id"] == 900) & (pg["player_id"] != 109)].set_index("player_id")      # el 109 no jugó
    house = pd.DataFrame([dict(game_id=900, participant="J101", family="player_rebounds", line=7.5)])
    rows = pd.DataFrame(check.production_rows(game, tg_prev, pg_prev, actual, {}, house))
    assert 109 not in set(rows["player_id"]) and {101, 108, 201, 209} <= set(rows["player_id"])   # sin jugar no hay apuesta
    assert set(rows["stat"]) == {"reb", "ast", "fg3m", "pts", "pra", "pr", "pa", "ra"}
    own = rows[rows["player_id"] == 101].set_index(["stat", "kind"])
    for stat, normal in (("ast", False), ("fg3m", False), ("pts", True), ("ra", True)):
        centre = check.central_line(own.loc[(stat, "mid"), "mean_prod"], normal)
        assert [own.loc[(stat, kind), "line"] for kind in ("lo", "mid", "hi")] == [centre - 1, centre, centre + 1]
        said = [own.loc[(stat, kind), "p_prod"] for kind in ("lo", "mid", "hi")]
        assert said[0] > said[1] > said[2] and abs(said[1] - 0.5) == min(abs(p - 0.5) for p in said)
    assert own.loc[("reb", "house"), "line"] == 7.5 and own.loc[("reb", "mid"), "line"] == 9.5    # la de la casa, además
    for kind in ("house", "lo", "mid", "hi"):                                    # conteos: Poisson de la media de hoy
        row = own.loc[("reb", kind)]
        assert row["p_prod"] == pytest.approx(poisson.sf(np.floor(row["line"]), row["mean_prod"]))
    hi = own.loc[("ast", "hi")]
    assert (hi["y"], hi["line"], hi["over"]) == (7.0, 7.5, 0.0)                  # 7 asistencias no pasan de 7.5
    assert own.loc[("ast", "mid"), "over"] == 1.0 and own.loc[("pra", "mid"), "y"] == 25.0 + 11.0 + 7.0
    assert (rows["over"] == (rows["y"] > rows["line"]).astype(float)).all()
    assert own["games_prod"].eq(15).all() and own["discarded"].isna().all()
    assert own["min_prod"].iloc[0] == pytest.approx(36.0) and own["min_real"].iloc[0] == pytest.approx(36.0)


def test_shard_gives_both_models_only_earlier_days_and_only_the_two_teams_players(tmp_path, monkeypatch):
    pg, tg = varied()
    folder = data_folder(tmp_path, pg, tg)
    seen = {}

    def fake_production(game, tg_prev, pg_prev, actual, names, house):
        seen.update(game=game, tg=tg_prev, pg=pg_prev, actual=actual)
        return [dict(game_id=900, start_utc=game.start_utc, team_id=1, player_id=101, stat="reb", family="player_rebounds",
                     line=8.5, kind="mid", y=9.0, over=1.0, p_prod=0.5, mean_prod=9.0, games_prod=15, discarded=None,
                     p_simple=0.5, min_prod=36.0, min_real=36.0)]

    monkeypatch.setattr(check, "production_rows", fake_production)
    out = check._shard((str(folder), [900], None, "strict", params()))
    day = seen["game"].day
    assert seen["tg"]["day"].max() < day and seen["pg"]["day"].max() < day       # ni el partido ni nada de su día
    assert len(seen["tg"]) == 80 and set(seen["tg"]["team_id"]) > {1, 2}         # equipos: toda la liga
    assert set(seen["pg"]["team_id"]) == {1, 2} and len(seen["pg"]) == 2 * 20 * 9   # jugadores: solo los dos equipos
    assert set(seen["actual"].index) == set(pg[pg["game_id"] == 900]["player_id"])
    assert len(out) == 1 and out[0]["p_prod"] == 0.5 and out[0]["games_new"] == 20
    assert out[0]["p_new"] == pytest.approx(project(pg[pg["game_id"] != 900], tg[tg["game_id"] != 900])[101].stats["reb"].prob_over(8.5))


def test_run_gives_the_same_table_with_one_or_two_processes_and_reuses_the_cache(tmp_path, monkeypatch):
    pg, tg = varied(finals=2)
    folder, cache = data_folder(tmp_path, pg, tg), tmp_path / "cache"
    one = check.run(folder, jobs=1, cache=cache, params=params())
    assert sorted(one["game_id"].unique()) == [900, 901] and one["p_prod"].notna().all() and one["p_new"].notna().all()
    order = one[["start_utc", "game_id", "player_id", "stat", "line"]]
    assert order.equals(order.sort_values(["start_utc", "game_id", "player_id", "stat", "line"]).reset_index(drop=True))
    assert len(list(cache.glob("prod_*.pkl"))) == 2
    two = check.run(folder, jobs=2, params=params())                             # dos procesos, sin guardar nada
    pd.testing.assert_frame_equal(one, two)

    def broken(*args, **kwargs):
        raise AssertionError("con las filas guardadas no se vuelve a llamar a producción")

    monkeypatch.setattr(check, "production_rows", broken)
    pd.testing.assert_frame_equal(one, check.run(folder, jobs=1, cache=cache, params=params()))
    last = check.run(folder, jobs=1, cache=cache, params=params(), limit=1)
    assert sorted(last["game_id"].unique()) == [901] and len(last) == (one["game_id"] == 901).sum()
