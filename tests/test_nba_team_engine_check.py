"""Herramienta que mide el motor de equipos NBA en partidos ya jugados (`tools/nba_team_check.py`)."""
import dataclasses
import re

import numpy as np
import pandas as pd
import pytest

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


def test_lines_sit_on_half_points_around_what_today_model_expects():
    assert check.ladder(224.3, "game", "total").tolist() == [214.5, 219.5, 224.5, 229.5, 234.5]
    assert check.ladder(-3.7, "h1", "margin").tolist() == [-7.5, -5.5, -3.5, -1.5, 0.5]
    assert check.ladder(27.9, "q1", "home").tolist() == [24.5, 26.5, 27.5, 29.5, 30.5]


def test_comparison_uses_the_same_games_and_gives_an_interval():
    """Un modelo que pierde 0,2 por mercado contra otro que pierde 0,7: la diferencia es −0,5 y el intervalo no cruza 0."""
    rows = pd.DataFrame([dict(game_id=i // 2, logloss_a=0.7, logloss_b=0.2) for i in range(40)])
    r = check.compare(rows, "a", "b", "logloss")
    assert (r["games"], r["a"], r["b"]) == (20, pytest.approx(0.7), pytest.approx(0.2))
    assert r["diff"] == pytest.approx(-0.5) and r["low"] == pytest.approx(-0.5) and r["high"] == pytest.approx(-0.5)
    noisy = pd.DataFrame({"game_id": np.arange(200) // 2, "logloss_a": 0.69,
                          "logloss_b": 0.69 + np.random.default_rng(1).normal(0.0, 0.1, 200)})
    r = check.compare(noisy, "a", "b", "logloss")
    assert r["low"] < 0.0 < r["high"] and r["low"] < r["diff"] < r["high"]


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
    assert len(markets) == len(games) * 7 * 4 and len(lines) == len(markets) * 5
    assert set(lines["scope"]) == set(check.SCOPES) and set(lines["variable"]) == {"total", "margin", "home", "away"}
    g = games.iloc[-1]
    mine = lines[lines["game_id"] == g["game_id"]].set_index(["scope", "variable"]).sort_index()
    assert (mine.loc[("game", "total"), "y"] == g["pts"] + g["opp_pts"]).all()
    assert (mine.loc[("q1", "margin"), "y"] == g["q1"] - g["opp_q1"]).all()
    assert (mine.loc[("h2", "home"), "y"] == g["q3"] + g["q4"]).all() and (mine.loc[("h2", "home"), "team_id"] == g["home_id"]).all()
    assert (mine.loc[("q3", "away"), "team_id"] == g["away_id"]).all() and mine.loc[("q3", "total"), "team_id"].isna().all()
    assert ((lines["line"] * 2) % 2 == 1).all() and (lines["hit"] == (lines["y"] > lines["line"])).all()
    for model in ("liga", "hoy_repartido", "motor"):
        assert lines[f"p_{model}"].between(0.0, 1.0).all() and lines[f"mean_{model}"].notna().all()
    assert lines.loc[lines["scope"] != "game", "p_hoy"].isna().all() and lines.loc[lines["scope"] == "game", "p_hoy"].notna().all()
    for model in ("liga", "hoy_repartido", "motor"):
        assert (markets[[f"logloss_{model}", f"brier_{model}", f"crps_{model}", f"abs_{model}"]] >= 0).all().all()
    middle = lines.groupby(["game_id", "scope", "variable"])["p_hoy_repartido"].apply(lambda s: s.iloc[2])
    assert middle.between(0.38, 0.62).all()                              # las líneas van centradas en lo que espera el modelo de hoy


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
    assert abs(total["line"].iloc[2] - total["mean_hoy"].iloc[0]) <= 0.5


def test_the_distribution_of_a_day_comes_from_earlier_days(season, result):
    changed = season.copy()
    late = changed["start_utc"] >= CHANGE
    for col in ("q4", "opp_q4"):                                          # últimos cuartos enormes, pero después
        changed.loc[late, col] += 30.0
    changed.loc[late, ["pts", "pts_reg", "opp_pts", "opp_pts_reg"]] += 30.0
    again = check.run(changed, PARAMS, jobs=1, **SMALL)
    seen = result["lines"]["start_utc"] < pd.Timestamp(CHANGE) + pd.Timedelta(days=1)
    cols = ["game_id", "scope", "variable", "line", "p_liga", "p_hoy", "p_hoy_repartido", "p_motor"]
    assert result["lines"].loc[seen, cols].equals(again["lines"].loc[seen, cols]) and seen.sum() == 7 * 4 * 28 * 5
    after = (~seen) & (result["lines"]["scope"] == "q4") & (result["lines"]["variable"] == "total")
    assert (again["lines"].loc[after, "mean_motor"].to_numpy() > result["lines"].loc[after, "mean_motor"].to_numpy()).all()


def test_report_gives_every_family_with_its_interval(result, monkeypatch):
    monkeypatch.setattr(check, "RESAMPLES", 200)
    text = check.report(result, pd.Timestamp("2026-11-12"))
    for word in ("selección", "prueba", "todo", "cuartos: total", "mitades: margen", "partido: total por equipo", "ganador",
                 "paliza", "posesiones", "calibración", "hoy repartido", "motor"):
        assert word in text, word
    assert text.count("[") > 40 and not re.search(r"\bnan\b", text)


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
