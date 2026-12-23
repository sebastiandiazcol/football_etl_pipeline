"""Herramienta que mide el motor de equipos NBA en partidos ya jugados (`tools/nba_team_check.py`)."""
import dataclasses
import re

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from sports.basketball import team_markets as TM
from tests.test_nba_team_engine import PARAMS, league
from tools import nba_team_check as check

SMALL = dict(min_league_games=20, pool_min_games=8, min_pool=20)        # liga de juguete: se pide menos muestra para todo
CHANGE = "2026-11-10"                                                   # día 21 de la liga de juguete (24 días, 4 partidos por día)


def _season(rounds=24):
    rng = np.random.default_rng(8)
    return league(teams=8, rounds=rounds, attack=dict(zip(range(1, 9), rng.normal(0.0, 0.04, 8))),
                  defence={1: 0.05, 2: -0.05}, rng=rng)


@pytest.fixture(scope="module", autouse=True)
def quick():
    """Para que el archivo corra en segundos: menos líneas para el CRPS y menos vueltas al medir la separación entre equipos
    (lo que aquí se prueba es la herramienta; esas dos cuentas tienen sus propias pruebas)."""
    before = check.GRID, check.TT.ITERATIONS
    check.GRID, check.TT.ITERATIONS = np.arange(-8.0, 9.0, 4.0), 5
    yield before
    check.GRID, check.TT.ITERATIONS = before


@pytest.fixture(scope="module")
def season():
    return _season()


@pytest.fixture(scope="module")
def kept(tmp_path_factory):
    return tmp_path_factory.mktemp("guardado")


@pytest.fixture(scope="module")
def result(season, kept):
    return check.run(season, PARAMS, jobs=1, cache=kept, **SMALL)


def test_lines_sit_on_half_points_around_a_centre_or_on_quantiles_of_earlier_games():
    assert check.ladder(224.3, "game", "total").tolist() == [214.5, 219.5, 224.5, 229.5, 234.5]
    assert check.ladder(-3.7, "h1", "margin").tolist() == [-7.5, -5.5, -3.5, -1.5, 0.5]
    assert check.ladder(27.9, "q1", "home").tolist() == [24.5, 26.5, 27.5, 29.5, 30.5]
    earlier = np.arange(200.0, 241.0)                                     # 41 totales anteriores: 200, 201, ..., 240
    assert check.quantile_lines(earlier, (0.3, 0.4, 0.5, 0.6, 0.7)).tolist() == [212.5, 216.5, 220.5, 224.5, 228.5]
    assert check.quantile_lines(np.array([3.0, 3.0, 3.0, 4.0]), (0.3, 0.5, 0.7)).tolist() == [3.5]      # las repetidas, una vez
    assert check.LADDERS == ("liga", "cuantiles")                         # las dos justas, por defecto


def test_comparison_uses_the_same_games_and_gives_an_interval():
    """Un modelo que pierde 0,2 por mercado contra otro que pierde 0,7: la diferencia es −0,5 y el intervalo no cruza 0."""
    rows = pd.DataFrame([dict(game_id=i // 2, logloss_a=0.7, logloss_b=0.2) for i in range(40)])
    r = check.compare(rows, "a", "b", "logloss")
    assert (r["games"], r["a"], r["b"]) == (20, pytest.approx(0.7), pytest.approx(0.2))
    assert r["diff"] == pytest.approx(-0.5) and r["low"] == pytest.approx(-0.5) and r["high"] == pytest.approx(-0.5)
    assert r["verdict"] == "mejor" and r["low_error"] == pytest.approx(0.0, abs=1e-12)
    noisy = pd.DataFrame({"game_id": np.arange(200) // 2, "logloss_a": 0.69,
                          "logloss_b": 0.69 + np.random.default_rng(1).normal(0.0, 0.1, 200)})
    r = check.compare(noisy, "a", "b", "logloss")
    assert r["low"] < 0.0 < r["high"] and r["low"] < r["diff"] < r["high"] and r["verdict"] == "sin diferencia"
    assert check.compare(noisy, "b", "a", "logloss")["diff"] == pytest.approx(-r["diff"])
    assert check.compare(rows, "b", "a", "logloss")["verdict"] == "peor"


def test_no_conclusion_hangs_on_the_seed_of_the_resampling():
    """Cada extremo del intervalo lleva su error de Monte Carlo; si el extremo queda a menos de 3 errores de 0, la
    comparación es «al filo» y no se concluye nada. Con otra semilla el extremo se mueve lo que dice ese error."""
    assert check.RESAMPLES >= 20000
    rng = np.random.default_rng(4)
    rows = pd.DataFrame({"game_id": np.arange(160) // 2, "logloss_a": 0.0, "logloss_b": rng.normal(0.0, 0.1, 160)})
    first = check.compare(rows, "a", "b", "logloss", seed=7)
    assert 0.0005 < first["high"] - first["low"] < 0.1 and 0.0 < first["high_error"] < (first["high"] - first["low"]) / 50
    per_game = rows.groupby("game_id")["logloss_b"].mean().to_numpy()
    width = 2 * 1.645 * per_game.std() / np.sqrt(len(per_game))          # 90 %: la media ± 1,645 errores estándar
    assert first["high"] - first["low"] == pytest.approx(width, rel=0.05)
    ends = np.array([check.compare(rows, "a", "b", "logloss", seed=k)["high"] for k in range(8)])
    assert ends.std() < 3 * first["high_error"] and ends.std() > first["high_error"] / 3     # el error dicho es el que se ve
    on_the_edge = rows.assign(logloss_b=rows["logloss_b"] - first["high"] - 0.5 * first["high_error"])   # extremo alto: −0,5 errores
    edge = check.compare(on_the_edge, "a", "b", "logloss", seed=7)
    assert edge["high"] < 0.0 and edge["verdict"] == "al filo"
    other = [check.compare(on_the_edge, "a", "b", "logloss", seed=k) for k in range(8)]
    assert {o["verdict"] for o in other} == {"al filo"}                  # con otra semilla puede cruzar el 0: no se concluye
    clear = check.compare(rows.assign(logloss_b=rows["logloss_b"] - first["high"] - 10 * first["high_error"]), "a", "b", "logloss")
    assert clear["verdict"] == "mejor"
    worse = rows.assign(logloss_b=rows["logloss_b"] - first["low"] + 0.5 * first["low_error"])           # extremo bajo: +0,5 errores
    edge = check.compare(worse, "a", "b", "logloss", seed=7)
    assert edge["low"] > 0.0 and edge["verdict"] == "al filo"            # tampoco se dice «peor» por medio error
    clear = check.compare(rows.assign(logloss_b=rows["logloss_b"] - first["low"] + 10 * first["low_error"]), "a", "b", "logloss")
    assert clear["verdict"] == "peor"
    text = check._gap(on_the_edge, "a", "b", "logloss")
    assert "±" in text and "al filo" in text and "±" not in check._gap(rows.assign(logloss_b=rows["logloss_b"] - 1.0), "a", "b", "logloss")


def test_each_game_is_predicted_only_with_earlier_games(season, result):
    sizes = {k: SMALL[k] for k in ("min_league_games", "pool_min_games")}
    means = result["means"]
    assert means["start_utc"].min() == pd.Timestamp("2026-10-28 23:00") and len(means) == 16 * 4      # desde el 9.º partido de cada uno
    assert (means[["n_home", "n_away"]].min(axis=1) >= 8).all() and means["day_start"].le(means["start_utc"]).all()
    changed = season.copy()
    late = changed["start_utc"] >= CHANGE
    changed.loc[late, ["pts", "pts_reg", "opp_pts", "opp_pts_reg"]] *= 1.3
    again = check.walk(changed, PARAMS, jobs=1, **sizes)
    cols = ["game_id", "pace", "mu_home", "mu_away"]
    seen = means["start_utc"] < pd.Timestamp(CHANGE) + pd.Timedelta(days=1)                    # los del día 21 no vieron nada
    assert means.loc[seen, cols].equals(again.loc[seen, cols]) and seen.sum() == 14 * 4
    assert (again.loc[~seen, "mu_home"].to_numpy() > means.loc[~seen, "mu_home"].to_numpy()).all()


def test_several_jobs_give_the_same_walk(quick, monkeypatch):
    monkeypatch.setattr(check.TT, "ITERATIONS", quick[1])                 # los otros procesos no ven el atajo de este archivo
    short = _season(rounds=12)
    sizes = dict(min_league_games=20, pool_min_games=8)
    one, two = check.walk(short, PARAMS, jobs=1, **sizes), check.walk(short, PARAMS, jobs=2, **sizes)
    assert len(one) == 16 and one.equals(two)


def test_rows_hold_every_market_the_same_lines_and_what_happened(season, result):
    lines, markets, games = result["lines"], result["markets"], result["games"]
    assert len(games) == 9 * 4 and games["start_utc"].min() == pd.Timestamp("2026-11-04 23:00")      # 15 previos y 28 ya predichos
    assert set(markets["ladder"]) == {"liga", "cuantiles"} and set(lines["ladder"]) == {"liga", "cuantiles", "apuestas"}
    assert len(markets) == len(games) * 7 * 4 * 2 and (lines["ladder"] == "liga").sum() == len(games) * 7 * 4 * 5
    assert set(lines["scope"]) == set(check.SCOPES) and set(lines["variable"]) == {"total", "margin", "home", "away"}
    g = games.iloc[-1]
    centred = lines[lines["ladder"] == "liga"]
    mine = centred[centred["game_id"] == g["game_id"]].set_index(["scope", "variable"]).sort_index()
    assert (mine.loc[("game", "total"), "y"] == g["pts"] + g["opp_pts"]).all()
    assert (mine.loc[("q1", "margin"), "y"] == g["q1"] - g["opp_q1"]).all()
    assert (mine.loc[("h2", "home"), "y"] == g["q3"] + g["q4"]).all() and (mine.loc[("h2", "home"), "team_id"] == g["home_id"]).all()
    assert (mine.loc[("q3", "away"), "team_id"] == g["away_id"]).all() and mine.loc[("q3", "total"), "team_id"].isna().all()
    assert ((lines["line"] * 2) % 2 == 1).all() and (lines["hit"] == (lines["y"] > lines["line"])).all()
    for model in check.MODELS:
        assert lines[f"p_{model}"].between(0.0, 1.0).all() and lines[f"mean_{model}"].notna().all()
        assert (markets[[f"logloss_{model}", f"brier_{model}", f"crps_{model}", f"abs_{model}"]] >= 0).all().all()
    middle = centred.groupby(["game_id", "scope", "variable"])[["line", "mean_liga"]].apply(lambda d: d.iloc[2])
    assert (middle["line"] - middle["mean_liga"]).abs().max() <= 0.5      # las líneas van centradas en lo que espera la liga...
    off = centred.groupby(["game_id", "scope", "variable"])[["line", "mean_hoy"]].apply(lambda d: d.iloc[2])
    assert (off["line"] - off["mean_hoy"]).abs().max() > 2.0              # ...y no en lo que espera el modelo de hoy
    both = markets.pivot_table(index=["game_id", "scope", "variable"], columns="ladder", values=["crps_motor", "abs_paso1"])
    assert (both["crps_motor"]["liga"] == both["crps_motor"]["cuantiles"]).all()        # sin líneas: igual en las dos escaleras


def test_quantile_lines_are_the_same_for_a_whole_day_and_come_from_earlier_games(season, result):
    lines, games = result["lines"], result["games"]
    last_day = games[games["day_start"] == games["day_start"].max()]
    earlier = check.game_list(season, PARAMS.timezone)
    earlier = earlier[earlier["start_utc"] < last_day["day_start"].iloc[0]]
    for ladder, steps in (("cuantiles", (0.3, 0.4, 0.5, 0.6, 0.7)), ("apuestas", (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8))):
        mine = lines[(lines["ladder"] == ladder) & lines["game_id"].isin(last_day["game_id"])]
        h1 = mine[(mine["scope"] == "h1") & (mine["variable"] == "total")]
        real = (earlier["q1"] + earlier["q2"] + earlier["opp_q1"] + earlier["opp_q2"]).to_numpy(float)
        expected = np.unique(np.floor(np.quantile(real, steps)) + 0.5).tolist()
        assert len(last_day) == 4 and all(h1[h1["game_id"] == g]["line"].tolist() == expected for g in last_day["game_id"])
        margin = mine[(mine["scope"] == "game") & (mine["variable"] == "margin")]
        real = (earlier["pts"] - earlier["opp_pts"]).to_numpy(float)
        assert margin[margin["game_id"] == last_day["game_id"].iloc[0]]["line"].tolist() == np.unique(
            np.floor(np.quantile(real, steps)) + 0.5).tolist()


def test_what_happened_in_the_whole_game_counts_overtime(result):
    """La casa paga el partido entero con prórroga; mitades y cuartos, sin ella."""
    g = result["games"].iloc[0].copy()
    g["pts"], g["opp_pts"] = g["pts_reg"] + 14.0, g["opp_pts_reg"] + 9.0
    game = next(pd.DataFrame([g]).itertuples(index=False))
    assert check._actual(game, "game", "total") == g["pts_reg"] + g["opp_pts_reg"] + 23.0
    assert check._actual(game, "game", "margin") == g["pts_reg"] - g["opp_pts_reg"] + 5.0
    assert check._actual(game, "game", "home") == g["pts_reg"] + 14.0 and check._actual(game, "game", "away") == g["opp_pts_reg"] + 9.0
    assert check._actual(game, "h2", "total") == g["q3"] + g["q4"] + g["opp_q3"] + g["opp_q4"]
    assert check._actual(game, "q4", "home") == g["q4"]


def test_today_model_is_the_real_production_code(season, result):
    from sports.compare import walk_simple
    from sports.config import load_sport
    from sports.simple_model import market_prob, project

    cfg = load_sport("nba")
    d = cfg.raw["dossier"]
    g = result["games"].iloc[-1]
    before = season[pd.to_datetime(season["start_utc"]) < g["day_start"]]
    hl, k = float(d["half_life_games"]), float(d["k"])
    p = project(cfg, before, int(g["home_id"]), int(g["away_id"]), g["start_utc"], hl, k, walk=walk_simple(cfg, before, hl, k),
                features=tuple(d.get("features", [])), min_games=int(d["min_games_publish"]))
    mine = result["lines"][result["lines"]["game_id"] == g["game_id"]]
    for variable, family, side, sign in (("total", "total", "over", 1), ("margin", "spread", "home", -1),
                                         ("home", "team_total_home", "over", 1), ("away", "team_total_away", "over", 1)):
        rows = mine[(mine["scope"] == "game") & (mine["variable"] == variable)]
        assert rows["p_hoy"].tolist() == pytest.approx([market_prob(p, family, "game", side, sign * x) for x in rows["line"]])
    winner = result["winner"].set_index("game_id").loc[g["game_id"], "p_hoy"]
    assert winner == pytest.approx(market_prob(p, "moneyline", "game", "home", None))
    total = mine[(mine["scope"] == "game") & (mine["variable"] == "total")]
    assert total["mean_hoy"].iloc[0] == pytest.approx(p.mu_h + p.mu_a, abs=1.5)
    # mitades y cuartos: hoy no tiene modelo; la referencia son sus medias y sus desviaciones cortadas a partes iguales
    for scope, part in (("h1", 0.5), ("q3", 0.25)):
        for variable, mean, sd in (("total", p.mu_h + p.mu_a, p.sd_total), ("margin", p.mu_h - p.mu_a, p.sd_margin),
                                   ("away", p.mu_a, p.sd_total / np.sqrt(2))):
            rows = mine[(mine["scope"] == scope) & (mine["variable"] == variable)]
            assert rows["mean_hoy"].iloc[0] == pytest.approx(part * mean) and len(rows) >= 5
            assert rows["p_hoy"].tolist() == pytest.approx(norm.sf((rows["line"] - part * mean) / (sd * np.sqrt(part))).tolist())


def test_step_one_in_the_tool_is_the_entry_point_of_the_app(season, result):
    """«paso 1» = las medias del modelo de hoy con la distribución del motor medida con lo anterior: lo mismo que entrega
    `team_markets.around` con esos valores."""
    g = result["games"].iloc[-1]
    gid = int(g["game_id"])
    hoy, paso1, motor = (result["projections"][name][gid] for name in ("hoy", "paso1", "motor"))
    assert (paso1.mu_home, paso1.mu_away) == (hoy.mu_h, hoy.mu_a) and paso1.pace == motor.pace
    assert (motor.mu_home, motor.mu_away) != (hoy.mu_h, hoy.mu_a)
    before = season[pd.to_datetime(season["start_utc"]) < g["day_start"]]
    settings = TM.Published(dataclasses.replace(paso1.params, **{k: getattr(motor.params, k) for k in check.STRENGTH}), "x", ("h1",), 1,
                            hoy.k, hoy.half_life)
    again = TM.around(hoy, before, int(g["home_id"]), int(g["away_id"]), g["day_start"], settings)
    assert again.ok and again.pace == pytest.approx(paso1.pace) and (again.mu_home, again.mu_away) == (hoy.mu_h, hoy.mu_a)
    for scope, variable, line in (("h1", "total", 110.5), ("q1", "margin", -1.5), ("game", "home", 112.5), ("q1", "away", 27.5)):
        assert again.prob_over(scope, variable, line) == pytest.approx(paso1.prob_over(scope, variable, line))
    assert not np.array_equal(paso1.params.cov_total, motor.params.cov_total)          # cada uno con sus propios errores
    main = result["lines"][(result["lines"]["scope"] == "game") & result["lines"]["variable"].isin(["total", "margin"])]
    assert (main["p_paso1"] == main["p_hoy"]).all() and (result["winner"]["p_paso1"] == result["winner"]["p_hoy"]).all()
    team = result["lines"][(result["lines"]["scope"] == "game") & (result["lines"]["variable"] == "home")]
    assert (team["p_paso1"] != team["p_hoy"]).any()                      # el total, el hándicap y el ganador no los toca


def test_the_distribution_of_a_day_comes_from_earlier_days(season, result):
    changed = season.copy()
    late = changed["start_utc"] >= CHANGE
    for col in ("q4", "opp_q4"):                                          # últimos cuartos enormes, pero después
        changed.loc[late, col] += 30.0
    changed.loc[late, ["pts", "pts_reg", "opp_pts", "opp_pts_reg"]] += 30.0
    again = check.run(changed, PARAMS, jobs=1, **SMALL)
    cols = ["game_id", "scope", "variable", "ladder", "line", "p_liga", "p_hoy", "p_paso1", "p_motor"]
    seen = lambda d: d.loc[d["start_utc"] < pd.Timestamp(CHANGE) + pd.Timedelta(days=1), cols].reset_index(drop=True)  # noqa: E731
    assert seen(result["lines"]).equals(seen(again["lines"]))            # ni las líneas ni las probabilidades
    assert (seen(result["lines"])["ladder"] == "liga").sum() == 7 * 4 * 28 * 5
    centred = lambda d: d[d["ladder"] == "liga"].reset_index(drop=True)  # noqa: E731
    a, b = centred(result["lines"]), centred(again["lines"])
    after = (a["start_utc"] >= pd.Timestamp(CHANGE) + pd.Timedelta(days=1)) & (a["scope"] == "q4") & (a["variable"] == "total")
    assert (b.loc[after, "mean_motor"].to_numpy() > a.loc[after, "mean_motor"].to_numpy()).all()
    periods = ["game_id", "scope", "p_home_paso1", "p_draw_paso1", "p_draw_liga", "p_home_hoy"]
    early = result["periods"]["start_utc"] < pd.Timestamp(CHANGE) + pd.Timedelta(days=1)
    assert result["periods"].loc[early, periods].equals(again["periods"].loc[early, periods]) and early.sum() == 28 * 6


def test_period_winner_rows_follow_the_engine_and_what_happened(result):
    periods, games = result["periods"], result["games"].set_index("game_id")
    assert len(periods) == len(games) * 6 and set(periods["scope"]) == {"h1", "h2", "q1", "q2", "q3", "q4"}
    r = periods[periods["scope"] == "q1"].iloc[-1]
    g, p = games.loc[r["game_id"]], result["projections"]["paso1"][r["game_id"]]
    assert r["outcome"] == ("home" if g["q1"] > g["opp_q1"] else "away" if g["q1"] < g["opp_q1"] else "draw")
    for side in ("home", "draw", "away"):
        assert r[f"p_{side}_paso1"] == pytest.approx(p.market_prob("match_3way", "q1", side, None))
    assert r["logloss_paso1"] == pytest.approx(-np.log(r[f"p_{r['outcome']}_paso1"]))
    won = r["outcome"] == "home"
    expected = np.nan if r["outcome"] == "draw" else -np.log(p.market_prob("draw_no_bet", "q1", "home" if won else "away", None))
    assert (np.isnan(r["dnb_paso1"]) and np.isnan(expected)) or r["dnb_paso1"] == pytest.approx(expected)
    tied = periods["outcome"] == "draw"                               # en «empate no apuesta» el empate se devuelve: ni acierto ni fallo
    refunds = periods[[f"dnb_{model}" for model in check.MODELS]]
    assert 0 < tied.sum() < len(periods) and refunds[tied].isna().all().all() and refunds[~tied].notna().all().all()
    for model in check.MODELS:
        assert (periods[[f"p_home_{model}", f"p_draw_{model}", f"p_away_{model}"]].sum(axis=1) - 1.0).abs().max() < 1e-9
    hoy = result["projections"]["hoy"][r["game_id"]]                    # hoy, a partes iguales: un cuarto del margen y la mitad de su desviación
    assert r["p_home_hoy"] == pytest.approx(norm.sf((0.5 - 0.25 * (hoy.mu_h - hoy.mu_a)) / (hoy.sd_margin * 0.5)))


def test_where_the_user_bets_is_what_each_model_gives_70_or_more():
    """Dos líneas de un partido y una de otro. El modelo da 80 % a «más de» en la primera (y pasó), 25 % en la segunda (da
    75 % a «menos de», y fue más) y 60 % en la tercera (no entra: ningún lado llega a 70 %)."""
    lines = pd.DataFrame([
        dict(game_id=1, ladder="apuestas", scope="h1", variable="total", p_paso1=0.80, hit=True),
        dict(game_id=1, ladder="apuestas", scope="h1", variable="total", p_paso1=0.25, hit=True),
        dict(game_id=2, ladder="apuestas", scope="q1", variable="home", p_paso1=0.60, hit=False),
        dict(game_id=2, ladder="cuantiles", scope="q1", variable="home", p_paso1=0.99, hit=False)])      # otra escalera: no cuenta
    b = check.user_bets(lines, "paso1", ("h1", "q1"), ("total", "home"))
    assert (b["n"], b["games"]) == (2, 1) and b["says"] == pytest.approx(0.775) and b["happens"] == pytest.approx(0.5)
    assert b["low"] == pytest.approx(-0.275) and b["high"] == pytest.approx(-0.275)      # un solo partido: no hay con qué remuestrear
    other = lines.assign(game_id=lines["game_id"] + 10, hit=[True, False, False, False])       # otro partido: acierta las dos
    b = check.user_bets(pd.concat([lines, other], ignore_index=True), "paso1", ("h1", "q1"), ("total", "home"))
    assert (b["n"], b["games"]) == (4, 2) and b["says"] == pytest.approx(0.775) and b["happens"] == pytest.approx(0.75)
    assert b["low"] == pytest.approx(-0.275) and b["high"] == pytest.approx(0.225)       # de fallar las dos a acertar las dos
    assert check.user_bets(lines, "paso1", ("q1",), ("home",))["n"] == 0


def test_where_the_user_bets_is_also_told_market_by_market():
    """Juntos, un mercado que se queda corto tapa a otro que se pasa: la 1.ª mitad y el 1.er cuarto salen también por
    mercado (total, margen y total por equipo), que es como los vende la casa."""
    lines = pd.DataFrame([
        dict(game_id=1, ladder="apuestas", scope="h1", variable="total", p_paso1=0.80, hit=True),      # acierta
        dict(game_id=1, ladder="apuestas", scope="h1", variable="margin", p_paso1=0.10, hit=True),     # 90 % a «menos de»: falla
        dict(game_id=1, ladder="apuestas", scope="q1", variable="away", p_paso1=0.75, hit=True),
        dict(game_id=1, ladder="apuestas", scope="q1", variable="home", p_paso1=0.25, hit=True),
        dict(game_id=1, ladder="apuestas", scope="q2", variable="total", p_paso1=0.99, hit=False)])    # el 2.º cuarto no se vende
    lines = lines.assign(p_hoy=0.5, p_motor=0.5, p_liga=0.5)
    periods = pd.DataFrame(columns=["game_id", "scope", "outcome", "p_home_paso1", "p_away_paso1", "p_home_motor", "p_away_motor"])
    text = check._bets(lines, periods)
    row = lambda label: next(line for line in text if line.startswith(f"    {label:36s}paso 1"))  # noqa: E731
    assert "n     1 en   1 partidos   dice 0.800   pasa 1.000" in row("1.ª mitad: total")
    assert "n     1 en   1 partidos   dice 0.900   pasa 0.000" in row("1.ª mitad: margen")
    assert "nunca llega" in row("1.ª mitad: total por equipo") and "nunca llega" in row("1.er cuarto: total")
    assert "nunca llega" in row("1.er cuarto: margen")
    assert "n     2 en   1 partidos   dice 0.750   pasa 0.500" in row("1.er cuarto: total por equipo")
    assert "n     2 en   1 partidos   dice 0.850   pasa 0.500" in row("1.ª mitad")                  # juntos: uno tapa al otro
    assert sum(line.startswith("    1.") and "hoy" in line and "nunca llega" in line for line in text) == 9      # 3 juntas + 6 mercados


def test_report_gives_every_family_with_its_interval(result, monkeypatch):
    monkeypatch.setattr(check, "RESAMPLES", 200)
    text = check.report(result, pd.Timestamp("2026-11-12"))
    for word in ("selección", "prueba", "todo", "cuartos: total", "mitades: margen", "partido: total por equipo", "ganador",
                 "paliza", "posesiones", "calibración", "paso 1", "motor", "escalera centrada en la liga",
                 "escalera de cuantiles", "donde apuesta el usuario", "empate no apuesta", "1.ª mitad", "1.er cuarto",
                 "paso 1 − liga", "paso 1 − hoy", "paso 1 − motor", "motor − hoy", "hoy − liga"):
        assert word in text, word
    assert text.count("[") > 150 and not re.search(r"\bnan\b", text)
    # lo que vende la casa por periodo, mercado a mercado: 1.ª mitad y 1.er cuarto, cada uno con total, margen y equipos
    assert check.FAMILIES["1.ª mitad: total"] == (("h1",), ("total",)) and check.FAMILIES["1.er cuarto: margen"] == (("q1",), ("margin",))
    assert check.FAMILIES["1.ª mitad: total por equipo"] == (("h1",), check.TEAMS)
    assert {"1.ª mitad: margen", "1.er cuarto: total", "1.er cuarto: total por equipo"} <= set(check.FAMILIES)
    m = result["markets"]
    own = m[(m["scope"] == "h1") & (m["variable"] == "total") & (m["ladder"] == "liga")]
    numbers = r"\s+\d\.\d{4}\s+\d\.\d{4}\s+"                             # liga y hoy; después viene el paso 1
    assert re.search(r"1\.ª mitad: total" + numbers + re.escape(f"{own['logloss_paso1'].mean():.4f}"), text)
    assert "hoy repartido" not in text and "ya mirados" in text           # todo lo de la tabla son partidos ya vistos


def test_games_played_after_the_last_look_get_their_own_part(result, monkeypatch):
    """Los partidos que nadie había mirado se informan aparte y salen de la prueba, que queda con los ya mirados."""
    monkeypatch.setattr(check, "RESAMPLES", 200)
    heads = lambda text: [line for line in text.splitlines() if line.startswith("===")]  # noqa: E731
    cut = pd.Timestamp("2026-11-09")
    split = heads(check.report(result, cut, pd.Timestamp("2026-11-12")))
    assert len(split) == 4
    assert "selección" in split[0] and ": 20 partidos, del 2026-11-04 al 2026-11-08 " in split[0]
    assert "prueba" in split[1] and "ya mirados" in split[1] and ": 12 partidos, del 2026-11-09 al 2026-11-11 " in split[1]
    assert "nuevos" in split[2] and "veredicto nuevo" in split[2] and ": 4 partidos, del 2026-11-12 al 2026-11-12 " in split[2]
    assert "todo" in split[3] and ": 36 partidos, del 2026-11-04 al 2026-11-12 " in split[3]
    whole = heads(check.report(result, cut))                              # sin esa fecha, la prueba llega hasta el final
    assert len(whole) == 3 and ": 16 partidos, del 2026-11-09 al 2026-11-12 " in whole[1] and "nuevos" not in " ".join(whole)
    nothing_new = heads(check.report(result, cut, pd.Timestamp("2026-11-13")))     # todavía no se ha jugado nada después
    assert nothing_new == whole


def test_the_slow_parts_are_kept_between_runs(season, result, kept, monkeypatch):
    assert len(list(kept.iterdir())) == 2                                 # las medias del motor y el modelo de hoy

    def forbidden(*a, **k):
        raise AssertionError("se volvió a calcular")
    monkeypatch.setattr(check.TE, "project", forbidden)
    monkeypatch.setattr(check, "today", forbidden)
    assert check.run(season, PARAMS, jobs=1, cache=kept, **SMALL)["markets"].equals(result["markets"])
    other = season.copy()
    other.loc[0, "pts"] += 1.0                                            # otros datos: no vale lo guardado
    with pytest.raises(AssertionError, match="se volvió a calcular"):
        check.run(other, PARAMS, jobs=1, cache=kept, **SMALL)
    with pytest.raises(AssertionError, match="se volvió a calcular"):     # ni con otros parámetros
        check.run(season, dataclasses.replace(PARAMS, half_life_games=9.0), jobs=1, cache=kept, **SMALL)


def test_house_lines_are_scored_at_the_house_line_and_pushes_are_left_out(result):
    g = result["games"].iloc[-1]
    margin, total = g["pts"] - g["opp_pts"], g["pts"] + g["opp_pts"]
    gid = int(g["game_id"])
    house = pd.DataFrame([
        dict(game_id=gid, family="moneyline", side="home", line=np.nan, fair=0.60),
        dict(game_id=gid, family="moneyline", side="away", line=np.nan, fair=0.40),
        dict(game_id=gid, family="spread", side="home", line=-margin, fair=0.50),             # empata con la línea: fuera
        dict(game_id=gid, family="spread", side="home", line=-4.5, fair=0.48),
        dict(game_id=gid, family="spread", side="away", line=4.5, fair=0.52),
        dict(game_id=gid, family="total", side="over", line=total - 0.5, fair=0.51),
        dict(game_id=gid, family="total", side="under", line=total - 0.5, fair=0.49),
        dict(game_id=-1, family="total", side="over", line=200.5, fair=0.5)])                 # partido que no se evaluó
    h = check.house_rows(result, house).set_index("family")
    assert len(h) == 3 and h.loc["moneyline", "p_casa"] == 0.60 and h.loc["moneyline", "y"] == float(margin > 0)
    motor = result["projections"]["motor"][gid]
    assert h.loc["spread", "y"] == float(margin > 4.5)
    assert h.loc["spread", "p_motor"] == pytest.approx(motor.market_prob("spread", "game", "home", -4.5))
    assert h.loc["total", "y"] == 1.0 and h.loc["total", "p_motor"] == pytest.approx(motor.market_prob("total", "game", "over", total - 0.5))
    from sports.simple_model import market_prob

    assert h.loc["total", "p_hoy"] == pytest.approx(market_prob(result["projections"]["hoy"][gid], "total", "game", "over", total - 0.5))
    table = check.house_report(check.house_rows(result, house))
    assert "casa" in table and "ganador" in table


def test_typical_values_come_for_the_engine_and_for_step_one(season, result):
    import tomllib

    engine, step_one = check.typical_values(season, result["means"], result["projections"]["hoy_all"], PARAMS)
    assert engine.ot_games == 96 and step_one.ot_games == 96 and not np.array_equal(engine.cov_margin, step_one.cov_margin)
    assert np.array_equal(engine.shares, step_one.shares) and engine.pace_sd == step_one.pace_sd
    hoy = next(iter(result["projections"]["hoy"].values()))
    text = check.typical_text(engine, step_one, "nba-simple-v3", len(result["means"]), ("game", "q1"), hoy.k, hoy.half_life)
    back = tomllib.loads(text)
    assert (back["published"]["k"], back["published"]["half_life_games"]) == (5.0, 10.0)
    assert back["published"]["model"] == "nba-simple-v3" and back["published"]["games"] == len(result["means"]) == 64
    assert np.array(back["published"]["cov_margin"]) == pytest.approx(step_one.cov_margin, abs=0.01)
    assert np.array(back["quarters"]["cov_margin"]) == pytest.approx(engine.cov_margin, abs=0.01)
    assert back["published"]["possessions_cov_total"] == pytest.approx(list(step_one.pace_cov_total), abs=0.01)
    assert back["published"]["tie_ratio"] == pytest.approx(step_one.ot_tie_ratio, abs=1e-3)
    assert back["overtime"]["tie_ratio"] == pytest.approx(engine.ot_tie_ratio, abs=1e-3)
    assert back["published"]["shown_scopes"] == ["game", "q1"]


def test_house_main_line_is_read_as_what_the_house_expects(result):
    g = result["games"].iloc[0]
    gid = int(g["game_id"])
    house = pd.DataFrame([
        dict(game_id=gid, family="total", side="over", line=219.5, fair=0.56),
        dict(game_id=gid, family="total", side="over", line=221.5, fair=0.49),               # la más pareja: la principal
        dict(game_id=gid, family="total", side="under", line=221.5, fair=0.51),
        dict(game_id=gid, family="total", side="over", line=223.5, fair=0.41),
        dict(game_id=gid, family="spread", side="home", line=-3.5, fair=0.52),               # la principal: local favorito por 3,5
        dict(game_id=gid, family="spread", side="away", line=3.5, fair=0.48),
        dict(game_id=gid, family="spread", side="home", line=-5.5, fair=0.44),
        dict(game_id=gid, family="moneyline", side="home", line=np.nan, fair=0.6)])
    e = check.house_environment(result, house).set_index("target")
    assert e["casa"].to_dict() == {"total": 221.5, "margen": 3.5, "puntos del local": 112.5, "puntos del visitante": 109.0}
    assert e.loc["total", "real"] == g["pts"] + g["opp_pts"] and e.loc["puntos del visitante", "real"] == g["opp_pts"]
    motor = result["projections"]["motor"][gid]
    assert e.loc["margen", "motor"] == pytest.approx(motor.mu_home - motor.mu_away)
    assert e.loc["total", "motor"] > motor.mu_home + motor.mu_away                    # con la parte de la prórroga
    assert e.loc["margen", "abs_casa"] == abs(3.5 - (g["pts"] - g["opp_pts"]))
    only_total = check.house_environment(result, house[house["family"] == "total"])
    assert only_total["target"].tolist() == ["total"]
    assert "total" in check.house_environment_report(e.reset_index())
