"""Herramienta que mide otro freno (`k`) para el modelo publicado de la NBA (`tools/nba_shrink_check.py`)."""
import numpy as np
import pandas as pd
import pytest

from sports.simple_model import Projection
from tests.test_nba_team_engine import PARAMS, league
from tools import nba_shrink_check as shrink
from tools import nba_team_check as check

SMALL = dict(min_league_games=20, pool_min_games=8, min_pool=20)        # liga de juguete: se pide menos muestra para todo
CUT = pd.Timestamp("2026-11-08")                                        # 16 partidos evaluables antes y 20 después
T0 = pd.Timestamp("2026-11-01")


@pytest.fixture(scope="module", autouse=True)
def quick():
    before = check.GRID, check.TT.ITERATIONS, check.RESAMPLES
    check.GRID, check.TT.ITERATIONS, check.RESAMPLES = np.arange(-8.0, 9.0, 4.0), 5, 400
    yield
    check.GRID, check.TT.ITERATIONS, check.RESAMPLES = before


@pytest.fixture(scope="module")
def season():
    """Ocho equipos iguales: lo que el modelo crea ver de distinto entre ellos es ruido, así que más freno es mejor."""
    return league(teams=8, rounds=24, rng=np.random.default_rng(8))


@pytest.fixture(scope="module")
def asked():
    return []


@pytest.fixture(scope="module")
def studied(season, asked):
    """El estudio con dos candidatos (el publicado y k = 20) y la mirada a la prueba; se apunta qué se le pidió al modelo."""
    real = check.today

    def recorded(table, means, jobs=1, k=None):
        asked.append((k, means["start_utc"].max()))
        return real(table, means, jobs, k=k)
    check.today = recorded
    try:
        return shrink.study(season, PARAMS, CUT, candidates=(5.0, 20.0), look=True, **SMALL)
    finally:
        check.today = real


def projection(mu_h, mu_a) -> Projection:
    return Projection("ok", "normal", mu_h, mu_a, 1.6, 1.7, 30, 30, 300, 0.5, 22.0, 14.0, 19.0, 10.0, 5.0, 15)


# ----------------------------------------------------------------------------- los candidatos

def test_a_candidate_is_the_published_model_with_another_k(season, studied):
    from sports.compare import walk_simple
    from sports.config import load_sport
    from sports.simple_model import project

    cfg = load_sport("nba")
    d = cfg.raw["dossier"]
    games = studied["result"]["games"]
    g = games[games["start_utc"] < CUT].iloc[-1]
    before = season[pd.to_datetime(season["start_utc"]) < g["day_start"]]
    half_life = float(d["half_life_games"])
    direct = project(cfg, before, int(g["home_id"]), int(g["away_id"]), g["start_utc"], half_life, 20.0,
                     walk=walk_simple(cfg, before, half_life, 20.0), features=tuple(d.get("features", [])),
                     min_games=int(d["min_games_publish"]))
    mine, published = studied["candidates"]["k20"][g["game_id"]], studied["candidates"]["k5"][g["game_id"]]
    assert (mine.mu_h, mine.mu_a, mine.sd_total, mine.sd_margin, mine.k) == (direct.mu_h, direct.mu_a, direct.sd_total, direct.sd_margin, 20.0)
    hoy = studied["result"]["projections"]["hoy"][g["game_id"]]
    assert (published.mu_h, published.mu_a, published.k) == (hoy.mu_h, hoy.mu_a, float(d["k"])) and float(d["k"]) == 5.0
    early = games[games["start_utc"] < CUT]["game_id"]
    margins = lambda name: np.array([studied["candidates"][name][i].mu_h - studied["candidates"][name][i].mu_a for i in early])  # noqa: E731
    assert margins("k20").std() < 0.8 * margins("k5").std()              # con más freno los equipos se parecen más


def test_the_winner_is_scored_with_what_each_candidate_gave_to_the_team_that_won(studied):
    from sports.simple_model import market_prob

    rows, games = studied["selection"], studied["result"]["games"].set_index("game_id")
    winner = rows[(rows["family"] == "ganador") & (rows["ladder"] == "cuantiles")]
    assert len(winner) == rows["game_id"].nunique() == 16 and 0.0 < winner["y"].mean() < 1.0      # ganan locales y visitantes
    for r in winner.itertuples(index=False):
        g, projected = games.loc[r.game_id], studied["candidates"]["k20"][r.game_id]
        home_won = bool(g["pts"] > g["opp_pts"])
        given = market_prob(projected, "moneyline", "game", "home" if home_won else "away", None)
        assert r.y == float(home_won) and r.logloss_k20 == pytest.approx(-np.log(given))
        assert r.brier_k20 == pytest.approx((1.0 - given) ** 2)


def test_other_candidates_never_see_the_test_games_before_the_choice(studied, asked):
    """Antes de elegir, a los candidatos solo se les piden partidos de selección; después, uno solo mira la prueba."""
    assert studied["best"] == "k20"
    assert [k for k, _ in asked] == [None, 20.0, 20.0]                   # el publicado (todo), k = 20 en selección y, elegido, entero
    assert asked[1][1] < CUT and asked[2][1] >= CUT
    assert set(studied["candidates"]["k20"]) < set(studied["candidates"]["k5"])
    assert studied["selection"]["start_utc"].max() < CUT


def test_without_the_look_the_test_games_stay_closed(season):
    seen = []
    real = check.today

    def recorded(table, means, jobs=1, k=None):
        seen.append((k, means["start_utc"].max()))
        return real(table, means, jobs, k=k)
    check.today = recorded
    try:
        s = shrink.study(season, PARAMS, CUT, candidates=(5.0, 20.0), look=False, **SMALL)
    finally:
        check.today = real
    assert [k for k, _ in seen] == [None, 20.0] and seen[1][1] < CUT and s["look"] is None
    text = shrink.report(s)
    assert "selección" in text and "prueba" not in text and "sin mirar" in text


# ----------------------------------------------------------------------------- el criterio y la elección

def rows_of(game_id, start, ladder, k5, k20) -> list:
    """Un partido: total, hándicap, los dos totales por equipo y el ganador, con la pérdida de cada candidato."""
    families = ("total", "hándicap", "total por equipo", "total por equipo", "ganador")
    return [dict(game_id=game_id, start_utc=start, ladder=ladder, family=f, logloss_k5=a, logloss_k20=b)
            for f, a, b in zip(families, k5, k20)]


def test_the_criterion_is_the_mean_of_the_four_families_each_weighing_the_same():
    rows = pd.DataFrame(rows_of(1, T0, "cuantiles", (0.70, 0.60, 0.66, 0.70, 0.50), (0.60, 0.62, 0.60, 0.64, 0.52)))
    c = shrink.criterion(rows)
    assert len(c) == 1 and c["logloss_k5"].iloc[0] == pytest.approx((0.70 + 0.60 + 0.68 + 0.50) / 4)      # 0,62
    assert c["logloss_k20"].iloc[0] == pytest.approx((0.60 + 0.62 + 0.62 + 0.52) / 4)                      # 0,59


def test_k_is_the_lowest_on_the_quantile_ladder_of_the_selection_games():
    good, bad = (0.60, 0.60, 0.60, 0.60, 0.60), (0.70, 0.70, 0.70, 0.70, 0.70)
    rows = pd.DataFrame(rows_of(1, T0, "cuantiles", bad, good) + rows_of(2, T0, "cuantiles", bad, good) +
                        rows_of(1, T0, "liga", good, bad) + rows_of(2, T0, "liga", good, bad))        # la otra escalera no elige
    best, table = shrink.choose(rows)
    assert best == "k20" and table.loc["k20", "cuantiles"] == pytest.approx(0.60) and table.loc["k5", "liga"] == pytest.approx(0.60)
    assert table.loc["k5", "total"] == pytest.approx(0.70) and table.loc["k20", "ganador"] == pytest.approx(0.60)
    assert shrink.choose(rows.rename(columns={"logloss_k5": "logloss_k20", "logloss_k20": "logloss_k5"}))[0] == "k5"


def test_it_holds_only_if_the_criterion_is_clearly_better_on_both_ladders_and_no_family_is_worse():
    better = {("criterio", "cuantiles"): "mejor", ("criterio", "liga"): "mejor", ("total", "cuantiles"): "sin diferencia",
              ("ganador", "liga"): "al filo"}
    assert shrink.holds(better)
    assert not shrink.holds({**better, ("criterio", "liga"): "al filo"})
    assert not shrink.holds({**better, ("criterio", "cuantiles"): "sin diferencia"})
    assert not shrink.holds({**better, ("hándicap", "liga"): "peor"})


# ----------------------------------------------------------------------------- lo que vería el usuario

def test_what_the_user_would_see_change_is_counted_in_points_and_picks():
    games = pd.DataFrame({"game_id": [1, 2, 3, 4], "pts": [120, 100, 125, 100], "opp_pts": [110, 104, 111, 110]})
    a = {1: projection(114.0, 110.0), 2: projection(109.0, 110.0), 3: projection(122.0, 110.0), 4: projection(108.0, 120.0)}   # k de hoy
    b = {1: projection(113.0, 111.0), 2: projection(110.5, 109.5), 3: projection(118.0, 112.0), 4: projection(111.0, 117.0)}   # más freno
    c = shrink.changes(games, a, b)
    assert c["total"].tolist() == [0.0, 1.0, -2.0, 0.0] and c["margin"].tolist() == [-2.0, 2.0, -6.0, 6.0]
    assert c["home"].tolist() == [-1.0, 1.5, -4.0, 3.0] and c["away"].tolist() == [1.0, -0.5, 2.0, -3.0]
    assert c["flip"].tolist() == [False, True, False, False]
    assert c["strong_a"].tolist() == [False, False, True, True]                  # el 4.º: favorito claro el visitante (80 %)
    assert not c["strong_b"].any() and c["hit_a"].tolist() == [True] * 4 and c["hit_b"].tolist() == [True, False, True, True]
    assert c["winner"].iloc[2] == pytest.approx(0.6658 - 0.8042, abs=2e-4)        # el local, de 80 % a 67 %
    assert c["winner"].iloc[3] == pytest.approx(0.8042 - 0.6658, abs=2e-4)        # y en el 4.º, de 20 % a 33 %
    text = "\n".join(shrink.changes_text(c, "k 5", "k 20"))
    assert "el favorito cambia en 1 de 4" in text and "70 % o más" in text
    assert "total esperado (puntos): cambia 0,75 de media" in text               # (0 + 1 + 2 + 0) / 4
    assert "margen esperado (puntos): cambia 4,00 de media" in text and "máximo 6,0" in text      # (2 + 2 + 6 + 6) / 4
    assert "puntos esperados de un equipo: cambia 2,00 de media" in text         # (1 + 1,5 + 4 + 3 + 1 + 0,5 + 2 + 3) / 8
    assert "k 5 da 2 (acertó 2); k 20 da 0 (acertó 0)" in text


# ----------------------------------------------------------------------------- el informe

def test_report_has_the_choice_the_one_look_and_what_changes(studied):
    text = shrink.report(studied)
    for word in ("selección", "elegido", "prueba", "ya mirados", "regla fijada antes", "total por equipo", "hándicap", "ganador",
                 "escalera de cuantiles", "escalera centrada en la liga", "lo que vería cambiar el usuario", "el favorito cambia",
                 "paso 1", "CRPS"):
        assert word in text, word
    assert ("SE SOSTIENE" in text) != ("NO SE MUESTRA" in text) and text.count("[") > 20
    assert studied["look"] is not None and len(studied["look"]["changes"]) == len(studied["result"]["games"]) == 36
