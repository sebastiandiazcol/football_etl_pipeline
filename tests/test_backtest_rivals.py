"""Fuerza del rival en la prueba retrospectiva (`tools/backtest.py`): solo con suficientes partidos guardados antes del día."""
import pandas as pd
import pytest
from sqlalchemy import text

from analysis import strength as st
from tools import backtest as bt

DAY = pd.Timestamp("2026-12-01")
LEAGUE_RIVALS = (1, 2, 3, 4, 5)
CUP_RIVAL = 900


def _store(db, rows):
    """Guarda en Gold partidos vistos desde un equipo: (partido, equipo, rival, es local, goles a favor, en contra, día)."""
    with db.engine_gold.begin() as conn:
        for match_id, team, rival, home, scored, conceded, day in rows:
            conn.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against, date_key) "
                              "VALUES (:m, :t, :o, :h, :gf, :ga, :d)"),
                         dict(m=match_id, t=team, o=rival, h=home, gf=scored, ga=conceded, d=day))


def _matches(team: int, scores: list, first_day: int = 20261101) -> list:
    """Un partido por día desde `first_day`, alternando local y visitante, contra un rival cualquiera."""
    return [(team * 1000 + i, team, 50, i % 2, scored, conceded, first_day + i) for i, (scored, conceded) in enumerate(scores)]


def test_rival_known_through_two_heavy_defeats_does_not_raise_the_reference(fresh_dbs):
    """Cinco rivales de liga que reciben 1 gol por partido y uno de copa del que solo se guardan dos goleadas en contra:
    lo marcado a los de liga no se infla por culpa del sexto."""
    rows = [m for team in LEAGUE_RIVALS for m in _matches(team, [(1, 1)] * 6)]
    _store(fresh_dbs, rows + _matches(CUP_RIVAL, [(0, 5), (0, 6)]))
    strengths = st.get_opponent_strengths([*LEAGUE_RIVALS, CUP_RIVAL], {}, use_cache=False, fetcher=bt.db_strength_fetcher(DAY))
    sample = pd.DataFrame({"opponent_id": [*LEAGUE_RIVALS, CUP_RIVAL], "goals_for": [2.0] * 6, "goals_against": [1.0] * 6,
                           "xg_for": [1.5] * 6, "xg_against": [1.0] * 6, "competition_tier": [1, 1, 1, 1, 1, 2]})
    out = st.adjust_for_opponent(sample, strengths)
    assert out["gf_adj"].tolist() == pytest.approx([2.0] * 6) and out["xg_adj"].tolist() == pytest.approx([1.5] * 6)
    assert sorted(strengths["team_id"]) == list(LEAGUE_RIVALS)


def test_strength_needs_enough_stored_matches_with_score_before_the_day(fresh_dbs):
    """En el límite: los partidos justos dan fuerza; uno menos, no. No cuentan el partido del mismo día ni uno sin marcador."""
    enough, short = bt.MIN_STORED_MATCHES, bt.MIN_STORED_MATCHES - 1
    assert enough > 2
    day = int(DAY.strftime("%Y%m%d"))
    _store(fresh_dbs, _matches(7, [(2, 0)] * enough) + _matches(8, [(2, 0)] * short) + [(8999, 8, 50, 1, 3, 0, day)]
           + _matches(9, [(2, 0)] * short) + [(9999, 9, 50, 1, None, None, 20261120)])
    fetch = bt.db_strength_fetcher(DAY)
    assert len(fetch(7)) == enough and fetch(8) == [] and fetch(9) == [] and fetch(12345) == []


def test_the_minimum_is_the_one_that_was_measured():
    """Cinco: con ese mínimo el factor por rival de la prueba promedia 1,06, como el de la app (1,058); con uno promedia 1,17.
    Cambiarlo pide volver a medir ese factor (docs/superpowers/reports/2026-12-23-futbol-mitades-medicion.md)."""
    assert bt.MIN_STORED_MATCHES == 5


def test_fetcher_keeps_the_format_of_the_results_api(fresh_dbs):
    """Lo que devuelve se resume igual que una respuesta de la API: desde el equipo, sea local o visitante."""
    _store(fresh_dbs, _matches(7, [(3, 0), (1, 1), (0, 2), (2, 1), (4, 2), (1, 0)]))
    games = bt.db_strength_fetcher(DAY)(7)
    assert st.summarize_strength(games, 7) == {"matches_n": 6, "ppg": 2.167, "gf_pg": 1.833, "ga_pg": 1.0, "gd_pg": 0.833}
    assert {g["statusGroup"] for g in games} == {4}
    assert sorted(g["id"] for g in st.results_before(games, pd.Timestamp("2026-11-04"))) == [7000, 7001, 7002]


def test_the_minimum_can_be_lowered_on_purpose(fresh_dbs):
    """Con `min_matches=1` se obtiene lo de antes: cualquier rival con un partido guardado tiene fuerza."""
    _store(fresh_dbs, _matches(CUP_RIVAL, [(0, 5), (0, 6)]))
    games = bt.db_strength_fetcher(DAY, min_matches=1)(CUP_RIVAL)
    assert st.summarize_strength(games, CUP_RIVAL)["ga_pg"] == 5.5
