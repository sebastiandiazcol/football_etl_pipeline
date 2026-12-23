"""Paso 1: mercados de equipo NBA alrededor de las medias del modelo publicado (`sports/basketball/team_markets.py`)."""
import dataclasses

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from sports.basketball import team_engine as TE
from sports.basketball import team_markets as TM
from sports.config import load_sport
from sports.simple_model import Projection, market_prob, project
from tests.test_nba_team_engine import AS_OF, PARAMS, league

SETTINGS = TM.Published(params=PARAMS, means_model="nba-simple-v3", shown_scopes=("h1", "q1"), games=300, k=5.0,
                        half_life=10.0)


def published(mu_h=114.0, mu_a=110.0, status="ok") -> Projection:
    """Lo que entrega el modelo publicado: dos medias en tiempo reglamentario y su propia dispersión."""
    return Projection(status, "normal", mu_h, mu_a, 1.6, 1.7, 30, 30, 300, 0.5, 22.0, 14.0, 19.0, 10.0, 5.0, 15)


def step_one(**kw) -> TE.TeamProjection:
    return TM.around(published(**kw), league(), 1, 2, AS_OF, SETTINGS, version="nba-simple-v3")


# ----------------------------------------------------------------------------- magnitudes

def test_known_means_give_known_first_half_and_first_quarter_numbers():
    """114 a 110 del modelo publicado; la liga mete el 25 % de los puntos en el 1.er cuarto y el 50 % en la 1.ª mitad; el
    total de un cuarto falla ± 8, el de una mitad ± 11,66 (varianza 2·64 + 2·4)."""
    p = step_one()
    assert p.status == "ok" and (p.mu_home, p.mu_away) == (114.0, 110.0) and (p.se_home, p.se_away) == (1.6, 1.7)
    assert p.moments("h1", "total") == pytest.approx((112.0, 11.662), abs=1e-3)
    assert p.prob_over("h1", "total", 110.5) == pytest.approx(0.551, abs=5e-4)
    assert p.moments("q1", "total") == pytest.approx((56.0, 8.0)) and p.prob_over("q1", "total", 57.5) == pytest.approx(0.426, abs=5e-4)
    assert p.moments("q1", "home") == pytest.approx((28.5, 5.723), abs=1e-3)
    assert p.prob_over("q1", "home", 30.5) == pytest.approx(0.363, abs=5e-4)
    assert TM.market_prob(p, "spread", "h1", "home", -1.5, SETTINGS) == pytest.approx(0.518, abs=5e-4)
    assert TM.market_prob(p, "team_total_home", "h1", "over", 56.5, SETTINGS) == pytest.approx(0.5245, abs=5e-4)
    assert TM.market_prob(p, "team_total_away", "q1", "under", 27.5, SETTINGS) == pytest.approx(0.5, abs=1e-9)
    assert TM.market_prob(p, "total", "q1", "under", 57.5, SETTINGS) == pytest.approx(1 - 0.426, abs=5e-4)


def test_the_whole_game_stays_with_the_published_model_team_totals_included():
    """Lo decidido el 23/12/2026: el total de cada equipo del partido sigue con la cuenta publicada (empata en log loss y ya
    está). El motor conserva su número (± 11,58, lo medido), que es lo que mide `tools/nba_team_check.py`."""
    p = step_one()
    assert p.moments("regulation", "home") == pytest.approx((114.0, 11.576), abs=1e-3)
    assert p.market_prob("team_total_home", "game", "over", 113.5) == pytest.approx(0.528, abs=5e-4)
    for family, side, line in (("team_total_home", "over", 113.5), ("team_total_away", "under", 109.5)):
        assert not TM.covers(family, "game", SETTINGS) and TM.market_prob(p, family, "game", side, line, SETTINGS) is None
        assert TM.source(p, family, "game", SETTINGS) is None
        assert all(np.isnan(x) for x in TM.market_interval(p, family, "game", side, line, SETTINGS))
    listed = dataclasses.replace(SETTINGS, shown_scopes=("game", "regulation", "h1"))       # ni aunque alguien lo ponga en la lista
    assert not TM.covers("team_total_home", "game", listed) and not TM.covers("total", "regulation", listed)
    assert TM.market_prob(p, "team_total_home", "game", "over", 113.5, listed) is None


def test_interval_moves_the_published_means_by_their_error_as_the_published_model_does():
    """El total de la 1.ª mitad se mueve como mucho la mitad de 1,645 × √(1,6² + 1,7²) = 1,92 puntos alrededor de 112."""
    p = step_one()
    low, high = TM.market_interval(p, "total", "h1", "over", 110.5, SETTINGS)
    move = 0.5 * 1.645 * np.hypot(1.6, 1.7)
    assert (low, high) == pytest.approx((norm.sf((110.5 - 112.0 + move) / 11.662), norm.sf((110.5 - 112.0 - move) / 11.662)), abs=1e-4)
    assert (low, high) == pytest.approx((0.486, 0.615), abs=5e-4) and low < TM.market_prob(p, "total", "h1", "over", 110.5, SETTINGS) < high
    low, high = TM.market_interval(p, "team_total_home", "h1", "under", 56.5, SETTINGS)       # solo se mueve la media del local
    spread = np.sqrt(66.0)                                                 # (136 del total + 128 del margen) / 4
    assert low < 1 - 0.5245 < high and high - low == pytest.approx(2 * 1.645 * 1.6 * 0.5 * norm.pdf(0.5 / spread) / spread, rel=0.03)
    assert all(np.isnan(x) for x in TM.market_interval(p, "total", "game", "over", 224.5, SETTINGS))      # no es del paso 1
    assert all(np.isnan(x) for x in TM.market_interval(step_one(status="sin_datos"), "total", "h1", "over", 110.5, SETTINGS))


def test_whole_number_lines_are_read_as_the_published_model_reads_them():
    """Los puntos son enteros: con línea entera se gana desde línea + 0,5, se pierde hasta línea − 0,5 y, si cae justo, la
    casa devuelve. Se da la probabilidad de ganar entre lo que no se devuelve; los dos lados suman 1."""
    p = step_one()                                                         # 1.ª mitad: total 112 ± 11,662; margen 2 ± 11,314
    assert TM.market_prob(p, "total", "h1", "over", 112.0, SETTINGS) == pytest.approx(0.5, abs=1e-9)
    win, lose = norm.sf((110.5 - 112.0) / 11.662), norm.cdf((109.5 - 112.0) / 11.662)
    over = TM.market_prob(p, "total", "h1", "over", 110.0, SETTINGS)
    assert over == pytest.approx(win / (win + lose), abs=1e-4) and over == pytest.approx(0.5704, abs=5e-4)
    assert TM.market_prob(p, "total", "h1", "under", 110.0, SETTINGS) == pytest.approx(1 - over, abs=1e-12)
    same = Projection("ok", "normal", 57.0, 55.0, 1.6, 1.7, 30, 30, 300, 0.5, 22.0, 11.314, 11.662, 10.0, 5.0, 15)
    assert over == pytest.approx(market_prob(same, "total", "regulation", "over", 110.0), abs=1e-4)      # la misma lectura
    assert TM.market_prob(p, "spread", "h1", "home", -2.0, SETTINGS) == pytest.approx(0.5, abs=1e-9)
    win, lose = norm.sf((1.5 - 2.0) / np.sqrt(128.0)), norm.cdf((0.5 - 2.0) / np.sqrt(128.0))
    home = TM.market_prob(p, "spread", "h1", "home", -1.0, SETTINGS)
    assert home == pytest.approx(win / (win + lose), abs=1e-4) and home == pytest.approx(0.5364, abs=5e-4)
    assert home == pytest.approx(market_prob(same, "spread", "regulation", "home", -1.0), abs=1e-4)
    assert TM.market_prob(p, "spread", "h1", "away", 1.0, SETTINGS) == pytest.approx(1 - home, abs=1e-12)
    lose = norm.cdf((26.5 - 27.5) / p.moments("q1", "away")[1])            # el visitante espera 27,5 en el cuarto: gana con 28+
    assert TM.market_prob(p, "team_total_away", "q1", "over", 27.0, SETTINGS) == pytest.approx(0.5 / (0.5 + lose), abs=1e-4)
    assert TM.market_prob(p, "team_total_away", "q1", "over", 27.0, SETTINGS) == pytest.approx(0.5372, abs=5e-4)
    low, high = TM.market_interval(p, "total", "h1", "over", 110.0, SETTINGS)
    assert low < over < high and high - low == pytest.approx(0.615 - 0.486, abs=0.01)


# ----------------------------------------------------------------------------- una sola fuente de medias

def test_the_means_are_the_published_model_s_own_called_like_the_dossier_calls_it():
    t = league(attack={1: 0.08}, defence={2: 0.06}, rng=np.random.default_rng(3))
    cfg = load_sport("nba")
    d = cfg.raw["dossier"]
    direct = project(cfg, t, 1, 2, AS_OF, float(d["half_life_games"]), float(d["k"]), features=tuple(d.get("features", [])),
                     min_games=int(d["min_games_publish"]))
    found, version = TM.published_projection(t, 1, 2, AS_OF)
    assert version == d["model_version"] and found.status == direct.status == "ok"
    assert (found.mu_h, found.mu_a, found.sd_total, found.sd_margin) == (direct.mu_h, direct.mu_a, direct.sd_total, direct.sd_margin)
    from sports.dossier import _b2b

    assert (found.b2b_h, found.b2b_a) == (_b2b(cfg, t, 1, AS_OF), _b2b(cfg, t, 2, AS_OF)) and found.b2b_h is not None      # como el dossier
    late = pd.Timestamp(t["start_utc"].max()) + pd.Timedelta(days=1)       # al día siguiente: el 1 jugó ayer y al 2 se le quita ese partido
    rested = t[t["game_id"] != t[t["team_id"] == 2].sort_values("start_utc")["game_id"].iloc[-1]]
    flags = TM.published_projection(rested, 1, 2, late)[0]
    assert (flags.b2b_h, flags.b2b_a) == (True, False) == (_b2b(cfg, rested, 1, late), _b2b(cfg, rested, 2, late))
    p = TM.around(found, t, 1, 2, AS_OF, dataclasses.replace(SETTINGS, means_model=version, k=found.k, half_life=found.half_life),
                  version=version)
    assert p.ok and (p.mu_home, p.mu_away) == (direct.mu_h, direct.mu_a) and p.model == f"{version}+{TE.MODEL}"
    own = TE.project(t, 1, 2, AS_OF, PARAMS)
    assert abs(own.mu_home - p.mu_home) > 0.05 and p.pace == own.pace       # las medias no son las del motor; el ritmo sí
    assert p.moments("h1", "total")[0] == pytest.approx(0.5 * (direct.mu_h + direct.mu_a))
    env = p.environment()
    assert env["points"] == {"home": direct.mu_h, "away": direct.mu_a} and env["model"] == p.model


def test_fewer_than_fifteen_games_of_a_team_give_no_probability_as_in_the_dossier():
    """Con 10 partidos por equipo el modelo publicado no publica (el dossier pide 15); el paso 1 tampoco."""
    t = league(rounds=10, rng=np.random.default_rng(5))
    late = pd.Timestamp(t["start_utc"].max()) + pd.Timedelta(days=2)
    found, version = TM.published_projection(t, 1, 2, late)
    assert found.status == "muestra_insuficiente" and (found.n_h, found.n_a, found.min_prior) == (10, 10, 15)
    p = TM.around(found, t, 1, 2, late, SETTINGS, version=version)
    assert p.status == "muestra_insuficiente" and "no da medias" in p.reason
    assert TM.market_prob(p, "total", "h1", "over", 110.5, SETTINGS) is None


def test_step_one_leaves_winner_handicap_and_total_of_the_game_to_the_published_model():
    p = step_one()
    for family, side, line in (("moneyline", "home", None), ("spread", "home", -3.5), ("total", "over", 224.5)):
        assert not TM.covers(family, "game", SETTINGS) and TM.market_prob(p, family, "game", side, line, SETTINGS) is None
        assert p.market_prob(family, "game", side, line) is not None            # el motor lo calcula; el paso 1 no lo publica
    assert TM.SHOWN_FAMILIES == ("spread", "total", "team_total_home", "team_total_away")
    for family in TM.SHOWN_FAMILIES:
        assert TM.covers(family, "h1", SETTINGS) and TM.covers(family, "q1", SETTINGS)
    assert not TM.covers("moneyline", "h1", SETTINGS) and not TM.covers("player_points", "q1", SETTINGS)


def test_period_winner_and_draw_no_bet_wait_until_the_house_s_labels_and_settlement_are_read():
    """El motor los calcula (y la herramienta los mide), pero el paso 1 no los publica: cómo los rotula y los liquida la
    casa no está en ninguna respuesta guardada y no se adivina."""
    p = step_one()
    assert p.market_prob("match_3way", "q1", "draw", None) == pytest.approx(0.048, abs=5e-4)
    assert p.market_prob("draw_no_bet", "q1", "home", None) == pytest.approx(0.551, abs=5e-4)
    for family, side in (("match_3way", "home"), ("match_3way", "draw"), ("draw_no_bet", "home"), ("draw_no_bet", "away")):
        for scope in ("h1", "q1"):
            assert not TM.covers(family, scope, SETTINGS) and TM.market_prob(p, family, scope, side, None, SETTINGS) is None
            assert TM.source(p, family, scope, SETTINGS) is None
            assert all(np.isnan(x) for x in TM.market_interval(p, family, scope, side, None, SETTINGS))


def test_scopes_the_house_does_not_sell_are_computed_but_not_shown():
    p = step_one()
    for scope in ("h2", "q2", "q3", "q4", "regulation"):
        assert not TM.covers("total", scope, SETTINGS) and TM.market_prob(p, "total", scope, "over", 55.5, SETTINGS) is None
        assert 0.0 < p.prob_over(scope, "total", 55.5) <= 1.0
    everything = dataclasses.replace(SETTINGS, shown_scopes=("h1", "h2", "q1", "q2", "q3", "q4"))
    assert TM.market_prob(p, "total", "q3", "over", 57.5, everything) == pytest.approx(p.prob_over("q3", "total", 57.5))


# ----------------------------------------------------------------------------- cuando no se puede

def test_without_published_means_there_is_no_probability():
    p = step_one(status="muestra_insuficiente")
    assert p.status == "muestra_insuficiente" and "modelo publicado" in p.reason and p.prob_over("h1", "total", 110.5) is None
    assert TM.market_prob(p, "total", "h1", "over", 110.5, SETTINGS) is None and TM.source(p, "total", "h1", SETTINGS) is None
    few = TM.around(published(), league(rounds=10), 1, 2, AS_OF, SETTINGS, version="nba-simple-v3")
    assert few.status == "muestra_insuficiente" and "15" in few.reason and (few.n_home, few.n_away) == (10, 10)
    assert few.model == f"nba-simple-v3+{TE.MODEL}" and few.environment()["possessions"] is None
    empty = TM.around(published(status="sin_datos"), league().assign(in_model=0), 1, 2, AS_OF, SETTINGS)
    assert empty.status == "sin_datos" and empty.market_prob("total", "q1", "over", 55.5) is None


def test_another_version_of_the_published_model_needs_a_new_measurement():
    """La dispersión se midió con los errores de una versión; con otra (por ejemplo, otro freno) ya no vale."""
    p = TM.around(published(), league(), 1, 2, AS_OF, SETTINGS, version="nba-simple-v4")
    assert p.status == "sin_modelo" and "nba-simple-v3" in p.reason and "nba-simple-v4" in p.reason
    assert p.prob_over("q1", "total", 55.5) is None and TM.market_prob(p, "total", "q1", "over", 55.5, SETTINGS) is None
    assert TM.around(published(), league(), 1, 2, AS_OF, SETTINGS).ok          # sin decir la versión no se comprueba


def test_another_k_or_half_life_of_the_published_model_needs_a_new_measurement_too():
    """Aunque nadie cambie el nombre de la versión: la proyección trae su freno y su vida media, y se miran."""
    for change, said in ((dict(k=20.0), "k = 20"), (dict(half_life=20.0), "vida media 20")):
        p = TM.around(dataclasses.replace(published(), **change), league(), 1, 2, AS_OF, SETTINGS, version="nba-simple-v3")
        assert p.status == "sin_modelo" and "k = 5" in p.reason and said in p.reason and "--typical" in p.reason
        assert p.prob_over("q1", "total", 55.5) is None and TM.market_prob(p, "total", "h1", "over", 110.5, SETTINGS) is None


def test_pace_falls_back_to_the_level_of_the_league_and_says_so(monkeypatch):
    def broken(*a, **k):
        raise TE.CountFitError("sin converger")
    monkeypatch.setattr(TE, "fit_counts", broken)
    p = step_one()
    assert p.status == "ok" and p.pace == pytest.approx(100.0, rel=1e-6) and "ritmo de la liga" in p.reason
    assert p.prob_over("h1", "total", 110.5) == pytest.approx(0.551, abs=5e-4) and np.isnan(p.pace_se)


# ----------------------------------------------------------------------------- textos y archivo

def test_each_market_says_where_its_number_comes_from():
    """Con punto decimal, como el resto del dossier."""
    p = step_one()
    half = TM.source(p, "total", "h1", SETTINGS)
    assert "nba-simple-v3" in half and "1.ª mitad" in half and "50.0 %" in half and "300 partidos" in half
    assert "1.er cuarto" in TM.source(p, "team_total_away", "q1", SETTINGS) and "25.0 %" in TM.source(p, "spread", "q1", SETTINGS)
    assert f"nba-simple-v3+{TE.MODEL}" in half and "," not in half.replace(", ", "")
    assert TM.source(p, "total", "game", SETTINGS) is None and TM.source(p, "total", "q3", SETTINGS) is None
    assert "nba-simple-v3" in p.reason and TE.MODEL in p.model


# ----------------------------------------------------------------------------- lo que recibe el dossier

def for_dossier(**kw):
    return TM.PeriodMarkets(step_one(**kw), SETTINGS)


def test_a_row_carries_probability_band_model_name_where_it_comes_from_and_what_was_measured():
    m = for_dossier()
    row = m.row("total", "h1", "over", 110.5)
    assert set(row) == {"model", "ci90", "model_name", "source", "note"}
    assert row["model"] == pytest.approx(0.551, abs=5e-4) and row["ci90"] == pytest.approx((0.486, 0.615), abs=5e-4)
    assert row["model_name"] == f"nba-simple-v3+{TE.MODEL}" and row["source"] == TM.source(m.projection, "total", "h1", SETTINGS)
    assert "promedio de la liga" in row["note"] and "peor" not in row["note"]
    quarter = m.row("total", "q1", "under", 57.5)
    assert quarter["model"] == pytest.approx(1 - 0.426, abs=5e-4) and "promedio de la liga" in quarter["note"]
    assert "peor" in quarter["note"] and "82" in quarter["note"] and "+0.027" in quarter["note"]
    for scope, said, happened in (("h1", "3.2 %", "4.7 %"), ("q1", "4.3 %", "5.8 %")):
        note = m.row("spread", scope, "home", -0.5)["note"]
        assert "empates" in note and "1.5 puntos" in note and said in note and happened in note
    assert m.row("team_total_home", "h1", "over", 56.5)["note"] is None and m.row("team_total_away", "q1", "under", 27.5)["note"] is None
    assert m.row("spread", "h1", "away", 1.0)["model"] == pytest.approx(1 - 0.5364, abs=5e-4)          # línea entera: sin devolución


def test_a_market_that_is_not_of_step_one_or_has_no_probability_gets_no_row():
    """`None`: la fila queda como hoy (la del partido, con el modelo publicado; las demás, «sin modelo»)."""
    m = for_dossier()
    for family, scope, side, line in (("total", "game", "over", 224.5), ("team_total_home", "game", "over", 113.5),
                                      ("moneyline", "game", "home", None), ("match_3way", "h1", "draw", None),
                                      ("draw_no_bet", "q1", "home", None), ("total", "h2", "over", 110.5),
                                      ("total", "p1", "over", 1.5), ("total", "h1", "yes", 110.5), ("total", "h1", "over", None)):
        assert m.row(family, scope, side, line) is None, (family, scope, side, line)
    assert for_dossier(status="muestra_insuficiente").row("total", "h1", "over", 110.5) is None


def test_the_text_gives_one_line_per_scope_with_what_is_expected_and_its_spread():
    lines = for_dossier().text("Local FC", "Visita FC")
    half = next(line for line in lines if line.startswith("- 1.ª mitad:"))
    assert "total esperado 112.0 ± 11.7" in half and "Local FC 57.0 ± 8.1" in half and "Visita FC 55.0 ± 8.1" in half
    assert "Local FC menos Visita FC +2.0 ± 11.3" in half
    quarter = next(line for line in lines if line.startswith("- 1.er cuarto:"))
    assert "total esperado 56.0 ± 8.0" in quarter and "Local FC 28.5 ± 5.7" in quarter and "Visita FC 27.5 ± 5.7" in quarter
    assert "Local FC menos Visita FC +1.0 ± 8.2" in quarter
    assert sum(line.startswith(("- 1.ª mitad:", "- 1.er cuarto:")) for line in lines) == 2 and all(line.startswith("- ") for line in lines)
    whole = "\n".join(lines)
    assert "nba-simple-v3" in whole and f"nba-simple-v3+{TE.MODEL}" in whole and "300 partidos" in whole
    assert "1.ª mitad 50.0 %" in whole and "1.er cuarto 25.0 %" in whole
    assert "desviación" in whole                                           # dice qué es el ±
    assert "promedio de la liga" in whole and "82" in whole and "+0.027" in whole           # totales: lo medido
    assert "1.5 puntos" in whole and "3.2 %" in whole and "4.7 %" in whole and "4.3 %" in whole and "5.8 %" in whole      # empates
    away_favourite = for_dossier(mu_h=108.0, mu_a=114.0).text("A", "B")
    assert "A menos B -3.0 ± 11.3" in next(line for line in away_favourite if line.startswith("- 1.ª mitad:"))


def test_without_probability_the_text_says_so_and_why():
    lines = for_dossier(status="muestra_insuficiente").text("Local FC", "Visita FC")
    assert len(lines) == 1 and "sin probabilidad" in lines[0] and "modelo publicado no da medias" in lines[0]
    other = TM.PeriodMarkets(TM.around(published(), league(), 1, 2, AS_OF, SETTINGS, version="nba-simple-v4"), SETTINGS)
    assert len(other.text("A", "B")) == 1 and "--typical" in other.text("A", "B")[0]


def test_the_summary_for_the_json_has_the_numbers_of_the_text():
    s = for_dossier().summary()
    assert s["model"] == f"nba-simple-v3+{TE.MODEL}" and s["status"] == "ok" and "modelo publicado" in s["reason"]
    assert s["families"] == list(TM.SHOWN_FAMILIES) and list(s["scopes"]) == ["h1", "q1"] and s["games"] == 300
    half, quarter = s["scopes"]["h1"], s["scopes"]["q1"]
    assert half["label"] == "1.ª mitad" and half["share"] == pytest.approx(0.50) and quarter["share"] == pytest.approx(0.25)
    assert (half["total"]["mean"], half["total"]["sd"]) == pytest.approx((112.0, 11.662), abs=1e-3)
    assert (half["margin"]["mean"], half["margin"]["sd"]) == pytest.approx((2.0, 11.314), abs=1e-3)
    assert (quarter["home"]["mean"], quarter["home"]["sd"]) == pytest.approx((28.5, 5.723), abs=1e-3)
    assert (quarter["away"]["mean"], quarter["away"]["sd"]) == pytest.approx((27.5, 5.723), abs=1e-3)
    assert len(s["notes"]) >= 2 and any("promedio de la liga" in n for n in s["notes"]) and any("empates" in n.lower() for n in s["notes"])
    none = for_dossier(status="sin_datos").summary()
    assert none["status"] == "sin_datos" and none["scopes"] == {} and "modelo publicado" in none["reason"]


def test_the_dossier_gets_step_one_around_its_own_projection_with_the_values_of_the_file():
    t = league(attack={1: 0.05}, rng=np.random.default_rng(11))
    found, version = TM.published_projection(t, 1, 2, AS_OF)
    m = TM.period_markets(found, t, 1, 2, AS_OF, version)
    assert isinstance(m, TM.PeriodMarkets) and m.settings is TM.load_published() and m.projection.ok
    assert (m.projection.mu_home, m.projection.mu_away) == (found.mu_h, found.mu_a)                  # una sola fuente de medias
    row = m.row("total", "h1", "over", 110.5)
    assert row["model"] == pytest.approx(TM.market_prob(m.projection, "total", "h1", "over", 110.5)) and 0.0 < row["model"] < 1.0
    assert row["model_name"] == f"{version}+{TE.MODEL}"
    assert TM.period_markets(found, t, 1, 2, AS_OF, "otra-version").row("total", "h1", "over", 110.5) is None


def test_for_the_dossier_a_failure_of_the_step_is_said_never_raised(monkeypatch):
    """`period_markets` es la puerta del dossier: si el cálculo revienta, devuelve «sin probabilidad» con el motivo. Quien
    mide llama a `around`, que sí deja ver el error."""
    t = league(rng=np.random.default_rng(11))
    found, version = TM.published_projection(t, 1, 2, AS_OF)

    def broken(*a, **k):
        raise KeyError("poss")

    monkeypatch.setattr(TM, "around", broken)
    m = TM.period_markets(found, t, 1, 2, AS_OF, version)
    assert not m.projection.ok and m.projection.status == "sin_modelo"
    assert m.row("total", "h1", "over", 110.5) is None
    assert m.text("Local", "Visita") == ["- Mitad y cuarto: sin probabilidad: el cálculo falló (KeyError: 'poss')."]
    s = m.summary()
    assert (s["status"], s["scopes"], s["notes"]) == ("sin_modelo", {}, []) and "KeyError" in s["reason"]
    with pytest.raises(KeyError):
        TM.around(found, t, 1, 2, AS_OF)


def test_file_has_the_block_measured_around_the_published_means():
    s = TM.load_published()
    assert s.shown_scopes == ("h1", "q1") and s.games > 200
    d = load_sport("nba").raw["dossier"]
    assert (s.means_model, s.k, s.half_life) == (d["model_version"], float(d["k"]), float(d["half_life_games"])), (
        "el modelo publicado cambió: hay que medir otra vez el bloque [published] (tools/nba_team_check.py --typical)")
    base = TE.load_params()
    for cov in (s.params.cov_total, s.params.cov_margin):
        assert cov.shape == (4, 4) and np.allclose(cov, cov.T) and (np.linalg.eigvalsh(cov) > 0).all()
    assert not np.array_equal(s.params.cov_total, base.cov_total) and np.array_equal(s.params.shares, base.shares)
    assert s.params.ot_tie_ratio >= 1.0 and (s.params.ot_ties, s.params.ot_games) == (base.ot_ties, base.ot_games)
    assert 15.0 < np.sqrt(s.params.cov_total.sum()) < 21.0 and 11.0 < np.sqrt(s.params.cov_margin.sum()) < 17.0
    joint = np.block([[s.params.cov_total, s.params.pace_cov_total[:, None]],
                      [s.params.pace_cov_total[None, :], np.array([[s.params.pace_sd ** 2]])]])
    assert (np.linalg.eigvalsh(joint) > 0).all()                                    # se pueden sortear partidos enteros
    t = league(attack={1: 0.05})
    found, version = TM.published_projection(t, 1, 2, AS_OF)
    p = TM.around(found, t, 1, 2, AS_OF, version=version)                           # sin ajustes: los del archivo
    assert p.ok and p.draw(100, seed=1)["home_final"].shape == (100,)
    assert TM.market_prob(p, "total", "h1", "over", 110.5) == pytest.approx(norm.sf(
        (110.5 - base.shares[:2].sum() * (found.mu_h + found.mu_a)) / np.sqrt(s.params.cov_total[:2, :2].sum())))


FILE_BLOCK = """
[published]
model = "otro-v9"
shown_scopes = ["game", "q1"]
games = 123
cov_total = [[51.0, 1.0, 2.0, 3.0], [1.0, 52.0, 4.0, 5.0], [2.0, 4.0, 53.0, 6.0], [3.0, 5.0, 6.0, 54.0]]
cov_margin = [[81.0, -1.0, -2.0, -3.0], [-1.0, 82.0, -4.0, -5.0], [-2.0, -4.0, 83.0, -6.0], [-3.0, -5.0, -6.0, 84.0]]
possessions_cov_total = [1.1, 1.2, 1.3, 1.4]
tie_ratio = 1.35
k = 7.5
half_life_games = 12.5
"""


def test_each_value_of_the_published_block_reaches_its_own_field(tmp_path):
    from tests.test_nba_team_engine import FILE

    path = tmp_path / "team.toml"
    path.write_text(FILE + FILE_BLOCK, encoding="utf-8")
    s = TM.load_published(str(path))
    assert (s.means_model, s.shown_scopes, s.games, s.k, s.half_life) == ("otro-v9", ("game", "q1"), 123, 7.5, 12.5)
    assert list(np.diag(s.params.cov_total)) == [51.0, 52.0, 53.0, 54.0] and s.params.cov_total[0, 3] == 3.0
    assert list(np.diag(s.params.cov_margin)) == [81.0, 82.0, 83.0, 84.0] and s.params.cov_margin[0, 3] == -3.0
    assert list(s.params.pace_cov_total) == [1.1, 1.2, 1.3, 1.4] and s.params.ot_tie_ratio == 1.35
    assert (s.params.pace_sd, s.params.ot_ties, s.params.ot_games, s.params.last_n) == (3.3, 9, 250, 31)       # lo demás, del motor
    assert list(s.params.shares) == [0.21, 0.22, 0.27, 0.30] and s.params.ot_points == 23.5
