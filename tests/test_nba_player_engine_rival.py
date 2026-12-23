# tests/test_nba_player_engine_rival.py
"""Ajuste por rival del motor de jugadores NBA: lo que concede el rival, medido con los últimos partidos de los dos equipos."""
import numpy as np
import pandas as pd
import pytest

from sports.basketball.rival import rival_factors

START = pd.Timestamp("2026-12-20 00:00:00")


def team_games(n=20, conceded_by_away=45.0, usual=36.0):
    """Equipo 1 (local) y equipo 2 (visitante) con `n` partidos cada uno contra otros equipos. Todos intentan `usual`
    triples por partido, salvo los rivales del equipo 2, que le intentan `conceded_by_away`."""
    rows = []
    for g in range(n):
        day = pd.Timestamp("2026-11-01") + pd.Timedelta(days=g)
        for team, opp_base, gid, opp_tries in ((1, 10, 100 + g, usual), (2, 20, 200 + g, conceded_by_away)):
            opp = opp_base + g % 4
            rows.append(dict(game_id=gid, team_id=team, opp_id=opp, is_home=g % 2, start_utc=day, in_model=1, minutes=240.0,
                             fg3a=usual, pts=110.0))
            rows.append(dict(game_id=gid, team_id=opp, opp_id=team, is_home=1 - g % 2, start_utc=day, in_model=1, minutes=240.0,
                             fg3a=opp_tries, pts=110.0))
    return pd.DataFrame(rows)


def factors(tg, **over):
    args = dict(columns=("fg3a", "pts"), ridge=300.0, max_games=40, min_games=15)
    args.update(over)
    return rival_factors(tg, 1, 2, START, **args)


def test_players_get_more_when_the_rival_concedes_more():
    out = factors(team_games())
    assert 1.05 < out[(1, "fg3a")].value < 1.25          # el equipo 2 concede 25 % más triples: sube, encogido
    assert out[(2, "fg3a")].value == pytest.approx(1.0, abs=0.05)   # "lo normal" es el promedio de la muestra de los dos
    assert out[(1, "pts")].value == pytest.approx(1.0, abs=0.01)
    assert out[(1, "fg3a")].games == 20
    assert "20" in out[(1, "fg3a")].note


def test_more_brake_means_less_adjustment():
    soft = factors(team_games(), ridge=100.0)[(1, "fg3a")].value
    hard = factors(team_games(), ridge=3000.0)[(1, "fg3a")].value
    assert soft > hard > 1.0


def test_rival_with_few_games_gets_no_adjustment_and_says_so():
    out = factors(team_games(n=10))
    assert out[(1, "fg3a")].value == 1.0
    assert "menos de 15" in out[(1, "fg3a")].note


def test_only_games_before_the_start_count():
    tg = team_games()
    later = tg[tg["game_id"] == 219].assign(game_id=999, start_utc=START + pd.Timedelta(days=1), fg3a=90.0)
    assert factors(pd.concat([tg, later]))[(1, "fg3a")].value == pytest.approx(factors(tg)[(1, "fg3a")].value)


def test_only_the_last_games_count():
    old = team_games(n=30, conceded_by_away=36.0)
    old.loc[(old["start_utc"] < pd.Timestamp("2026-11-11")) & (old["opp_id"] == 2), "fg3a"] = 60.0    # viejos: muy distintos
    assert factors(old, max_games=20)[(1, "fg3a")].value == pytest.approx(1.0, abs=0.02)
    assert factors(old, max_games=40)[(1, "fg3a")].value > 1.05


def test_missing_values_are_not_zero():
    tg = team_games()
    tg.loc[tg["game_id"] >= 210, "fg3a"] = np.nan         # al rival le quedan 10 partidos con dato
    out = factors(tg)
    assert out[(1, "fg3a")].value == 1.0 and "menos de 15" in out[(1, "fg3a")].note
    assert out[(1, "pts")].games == 20


def test_notes_name_the_statistic_in_plain_spanish():
    out = factors(team_games())
    assert "triples intentados" in out[(1, "fg3a")].note and "fg3a" not in out[(1, "fg3a")].note
    assert "puntos" in out[(1, "pts")].note and "pts" not in out[(1, "pts")].note
