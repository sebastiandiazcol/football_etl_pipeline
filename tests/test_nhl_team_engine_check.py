"""Herramienta que mide el motor de equipos de NHL partido a partido (tools/nhl_team_check.py)."""
import sqlite3

import numpy as np
import pandas as pd
import pytest

from tests.test_nhl_team_engine import synthetic


@pytest.fixture(scope="module")
def data():
    return synthetic(days=26, seed=11)


@pytest.fixture(scope="module")
def setup(data):
    from sports.config import load_sport
    from sports.hockey.team_engine import load_params
    from tools import nhl_team_check as chk

    tg, pg = data
    return chk, load_sport("nhl"), load_params(), tg, pg, chk.evaluable_games(tg)


def test_evaluable_games_need_15_earlier_games_and_split_by_time(setup):
    chk, _, _, tg, _, games = setup
    ev = games[games["evaluable"]]
    assert len(ev) and (ev["prior_home"] >= 15).all() and (ev["prior_away"] >= 15).all()
    assert set(games["part"]) == {"train", "selection", "test"}
    assert ev.loc[ev["part"] == "selection", "start_utc"].max() < ev.loc[ev["part"] == "test", "start_utc"].min()
    assert 0.5 < (ev["part"] == "selection").mean() < 0.7                      # cerca de 60 % para elegir, 40 % para el veredicto
    first = tg.groupby((pd.to_datetime(tg["start_utc"]) - pd.Timedelta(hours=5)).dt.date)["start_utc"].min()
    assert set(ev["block"]) <= set(pd.to_datetime(first))                     # cada partido se predice desde el inicio de su jornada


def test_game_rows_cover_every_market_with_probabilities_and_what_happened(setup):
    chk, cfg, params, tg, pg, games = setup
    game = games[games["evaluable"]].iloc[0]
    rows = pd.DataFrame(chk.game_rows(cfg, params, tg, pg, pd.DataFrame(), game))
    assert set(rows["market"]) >= {"tiros a puerta", "intentos de tiro", "superioridades", "goles por periodo",
                                   "tiros por periodo", "goles del partido"}
    assert "atajadas" not in set(rows["market"])                             # segunda ronda: el motor ya no da atajadas
    assert rows["p_new"].between(0, 1).all() and rows["p_ref"].between(0, 1).all() and set(rows["hit"]) <= {0.0, 1.0}
    shots = rows[rows["market"] == "tiros a puerta"]
    assert len(shots) == 6 and (shots["hit"] == (shots["real"] > shots["line"]).astype(float)).all()
    assert set(shots["team_id"]) == {game.home_id, game.away_id} and shots["player_id"].isna().all()
    goals = rows[rows["market"] == "goles del partido"]
    assert (goals["ref"] == "liga").all() and {"moneyline", "match_3way", "total", "spread"} <= set(goals["family"])
    # puntaje de la curva entera en lo que pasó (no depende de las líneas): el mismo en las tres líneas de un equipo
    one = shots[shots["side"] == "home"]
    assert one["ls_new"].nunique() == 1 and one["ls_new"].iloc[0] > 0 and one["ls_ref"].iloc[0] > 0
    assert goals["ls_new"].isna().all()


def test_game_rows_do_not_look_at_the_game_being_predicted(setup):
    chk, cfg, params, tg, pg, games = setup
    game = games[games["evaluable"]].iloc[3]
    changed = tg.copy()
    mine = changed["game_id"] == game.game_id
    changed.loc[mine, ["sog", "opp_sog", "att", "opp_att", "pp_opps", "opp_pp_opps", "goals_reg", "opp_goals_reg"]] += 7
    a = pd.DataFrame(chk.game_rows(cfg, params, tg, pg, pd.DataFrame(), game))
    b = pd.DataFrame(chk.game_rows(cfg, params, changed, pg, pd.DataFrame(), game))
    assert np.allclose(a["p_new"], b["p_new"]) and np.allclose(a["p_ref"], b["p_ref"]) and np.allclose(a["mu_new"], b["mu_new"], equal_nan=True)
    assert not np.allclose(a["real"], b["real"], equal_nan=True)


def _rows(n_games=60, seed=1):
    rng = np.random.default_rng(seed)
    hit = (rng.random(n_games * 2) < 0.5).astype(float)
    return pd.DataFrame(dict(game_id=np.repeat(np.arange(n_games), 2), part="test", market="tiros a puerta", hit=hit,
                             p_new=np.where(hit == 1, 0.7, 0.3), p_ref=0.5))


def test_summary_gives_losses_and_an_interval_by_whole_games():
    from tools import nhl_team_check as chk

    t = chk.summary(_rows(), resamples=500).set_index("mercado").loc["tiros a puerta"]
    assert t["partidos"] == 60 and t["filas"] == 120
    assert t["ll_ref"] == pytest.approx(np.log(2)) and t["ll_nuevo"] == pytest.approx(-np.log(0.7))
    assert t["ll_dif"] == pytest.approx(-np.log(0.7) - np.log(2)) and t["ll_lo"] <= t["ll_dif"] <= t["ll_hi"] < 0
    assert t["brier_ref"] == pytest.approx(0.25) and t["brier_nuevo"] == pytest.approx(0.09)
    again = chk.summary(_rows(), resamples=500).set_index("mercado").loc["tiros a puerta"]
    assert again["ll_lo"] == t["ll_lo"] and again["ll_hi"] == t["ll_hi"]                 # misma semilla, mismo intervalo


def test_boot_resamples_games_not_rows():
    from tools import nhl_team_check as chk

    games = np.repeat(np.arange(40), 5)
    per_game = np.random.default_rng(0).normal(0.0, 1.0, 40)
    mean, lo, hi, n = chk.boot(games, np.repeat(per_game, 5), resamples=2000)
    assert n == 40 and mean == pytest.approx(per_game.mean())
    width_by_games = 2 * 1.645 * per_game.std(ddof=1) / np.sqrt(40)
    assert (hi - lo) == pytest.approx(width_by_games, rel=0.2)              # con filas sueltas saldría ~2,2 veces más estrecho


def test_calibration_bins_compare_said_and_happened():
    from tools import nhl_team_check as chk

    c = chk.calibration(_rows(), "p_new")
    assert c["n"].sum() == 120 and set(c["dice"].round(1)) == {0.3, 0.7}
    assert c.loc[c["dice"].round(1) == 0.7, "pasa"].iloc[0] == 1.0


def test_run_walks_every_evaluable_game_and_reuses_the_cache(setup, tmp_path):
    chk, cfg, params, tg, pg, games = setup
    few = games[games["evaluable"]].head(4)
    rows = chk.run(cfg, params, tg, pg, few, jobs=1, cache=str(tmp_path), key="k1")
    assert set(rows["game_id"]) == set(few["game_id"]) and {"part", "start_utc", "p_new", "p_ref", "real"} <= set(rows.columns)
    assert len(list(tmp_path.glob("*.pkl"))) == 1
    again = chk.run(cfg, params, tg.assign(sog=0.0), pg, few, jobs=1, cache=str(tmp_path), key="k1")    # con la misma clave no recalcula
    pd.testing.assert_frame_equal(rows, again)


def test_load_tables_reads_gold_and_silver_and_adds_features(data, tmp_path):
    from tools import nhl_team_check as chk

    tg, pg = data
    folder = tmp_path / "nhl"
    folder.mkdir()
    raw = tg[["game_id", "team_id", "opp_id", "is_home", "start_utc", "in_model", "season_num", "goals_final", "opp_goals_final",
              "goals_reg", "opp_goals_reg", "sog", "pp_opps", "opp_pp_opps", "p1", "p2", "p3", "opp_p1", "opp_p2", "opp_p3", "b2b"]]
    with sqlite3.connect(folder / "gold.db") as con:
        raw.to_sql("team_game", con, index=False)
        pg.to_sql("player_game", con, index=False)
    pbp = pd.DataFrame([dict(game_id=int(raw["game_id"].iloc[0]), seq=1, period="1", clock="19:00", type_name="Shot", type_id=1,
                             competitor_num=1, comment="")])
    with sqlite3.connect(folder / "silver.db") as con:
        pbp.to_sql("pbp_event", con, index=False)
    t, g = chk.load_tables(str(tmp_path))
    assert len(t) == len(raw) and len(g) == len(pg) and {"att", "opp_sog", "sog_p1", "opp_en_for"} <= set(t.columns)
    assert t["att"].notna().sum() == 2 and pd.api.types.is_datetime64_any_dtype(t["start_utc"])


def test_curve_summary_measures_mean_error_and_whole_curve_score_once_per_case():
    from tools import nhl_team_check as chk

    rows = []
    for game in range(30):
        for side, real in (("home", 30.0), ("away", 20.0)):
            for line in (25.5, 27.5, 29.5):                                    # tres líneas del mismo caso: cuenta una vez
                rows.append(dict(game_id=game, market="tiros a puerta", period=None, side=side, line=line, real=real,
                                 mu_new=real - 1.0, mu_ref=25.0, ls_new=2.0, ls_ref=2.5))
    t = chk.curve_summary(pd.DataFrame(rows), resamples=300).set_index("mercado").loc["tiros a puerta"]
    assert t["partidos"] == 30 and t["casos"] == 60
    assert t["mae_ref"] == pytest.approx(5.0) and t["mae_nuevo"] == pytest.approx(1.0)
    assert t["curva_ref"] == pytest.approx(2.5) and t["curva_nuevo"] == pytest.approx(2.0)
    assert t["curva_dif"] == pytest.approx(-0.5) and t["curva_lo"] <= -0.5 <= t["curva_hi"]


def test_band_compares_what_the_likelier_side_says_with_what_happens():
    """La banda en la que apuesta el usuario (62 % a 77 %, cuotas 1.30 a 1.60): lado más probable de cada línea."""
    from tools import nhl_team_check as chk

    rows = []
    for game in range(40):
        # dice 30 % al «más»: el lado probable es «menos» con 70 %, y acierta 3 de cada 4 veces
        rows.append(dict(game_id=game, market="tiros a puerta", p_new=0.30, hit=1.0 if game % 4 == 0 else 0.0))
        rows.append(dict(game_id=game, market="tiros a puerta", p_new=0.55, hit=1.0))            # fuera de la banda
        rows.append(dict(game_id=game, market="intentos de tiro", p_new=0.65, hit=1.0 if game % 2 == 0 else 0.0))
    t = chk.band(pd.DataFrame(rows), resamples=300).set_index("mercado")
    assert t.loc["tiros a puerta", "selecciones"] == 40 and t.loc["tiros a puerta", "partidos"] == 40
    assert t.loc["tiros a puerta", "dice"] == pytest.approx(0.70) and t.loc["tiros a puerta", "pasa"] == pytest.approx(0.75)
    assert t.loc["intentos de tiro", "dice"] == pytest.approx(0.65) and t.loc["intentos de tiro", "pasa"] == pytest.approx(0.50)
    assert t.loc["intentos de tiro", "dif"] == pytest.approx(-0.15) and t.loc["intentos de tiro", "dif_lo"] <= -0.15 <= t.loc["intentos de tiro", "dif_hi"] < 0


def test_report_pools_the_periods_by_kind_of_bet_and_shows_the_band(setup):
    chk, cfg, params, tg, pg, games = setup
    text = chk.report(chk.run(cfg, params, tg, pg, games[games["evaluable"]].head(8)), "all", resamples=200)
    pooled = text.split("Goles por periodo, los tres periodos juntos")[1].split("\n\n")[0]
    assert all(f"goles por periodo · {family}" in pooled for family in ("total", "team_total", "match_3way"))
    assert "· P1" not in pooled
    band = text.split("SELECCIONES ENTRE 62 % Y 77 %")[1]
    assert "tiros a puerta" in band and "dice" in band and "pasa" in band


def test_cache_key_follows_the_data_and_every_piece_of_code_and_parameters_behind_the_numbers(tmp_path):
    """Una caché vieja no puede pasar por resultado nuevo: la clave cambia si cambia el contenido de cualquier archivo
    de código o de parámetros del que salen los números (también el modelo de producción), o los datos."""
    from tools import nhl_team_check as chk

    (tmp_path / "nhl").mkdir()
    for name in ("gold.db", "silver.db"):
        (tmp_path / "nhl" / name).write_bytes(b"datos")
    code = tmp_path / "modelo.py"
    code.write_text("k = 20\n", encoding="utf-8")
    first = chk.cache_key(str(tmp_path), None, code=[code])
    assert first == chk.cache_key(str(tmp_path), None, code=[code])              # nada cambió: la misma clave
    code.write_text("k = 10\n", encoding="utf-8")                               # mismo tamaño, otro contenido
    changed = chk.cache_key(str(tmp_path), None, code=[code])
    assert changed != first
    (tmp_path / "nhl" / "gold.db").write_bytes(b"datos nuevos")
    assert chk.cache_key(str(tmp_path), None, code=[code]) != changed
    watched = {f.name for f in chk.code_files()}
    assert {"simple_model.py", "compare.py", "reference_odds.py", "goalies.py", "team_engine.py", "team_features.py", "nhl.toml",
            "nhl_team.toml", "nhl_team_check.py"} <= watched
