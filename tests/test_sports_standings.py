"""Tabla de posiciones, promedios de la liga y últimos partidos tal como estaban antes de un partido (sin mirar adelante)."""
import numpy as np
import pandas as pd
import pytest


def _game(game_id, start, home, away, home_score, away_score, in_model=1, went_ot=0, score=("pts", "opp_pts"), **extra):
    """Las dos filas (local y visitante) de un partido en `team_game`."""
    base = dict(game_id=game_id, start_utc=pd.Timestamp(start), in_model=in_model, went_ot=went_ot, season_num=1)
    rows = [dict(base, team_id=home, opp_id=away, is_home=1, **{score[0]: home_score, score[1]: away_score}),
            dict(base, team_id=away, opp_id=home, is_home=0, **{score[0]: away_score, score[1]: home_score})]
    for row in rows:
        row.update({k: (v[0] if row["is_home"] else v[1]) for k, v in extra.items()})
    return rows


def _nba():
    rows = (_game(1, "2026-11-01 23:00", 10, 20, 110, 100, fga=(90, 80))
            + _game(2, "2026-11-02 23:00", 20, 30, 95, 105, fga=(85, np.nan))
            + _game(3, "2026-11-03 23:00", 30, 10, 120, 118, went_ot=1, fga=(100, 96))
            + _game(4, "2026-10-10 23:00", 10, 30, 99, 80, in_model=0, fga=(70, 70))          # pretemporada
            + _game(5, "2026-11-04 23:00", 10, 20, np.nan, np.nan, fga=(np.nan, np.nan))      # sin marcador
            + _game(6, "2026-11-05 22:00", 20, 10, 101, 99, fga=(88, 91)))
    return pd.DataFrame(rows)


def test_standings_use_only_official_games_already_over():
    """Cuentan los partidos oficiales con marcador que empezaron al menos `settle_hours` antes: a esa hora ya terminaron.
    El partido 6 empezó a las 22:00; a las 23:30 del mismo día sigue en juego y no entra."""
    from sports.standings import standings_before

    table = standings_before(_nba(), "2026-11-05 23:30", settle_hours=4.0).set_index("team_id")
    assert table.played.to_dict() == {10: 2, 20: 2, 30: 2}
    assert (table.wins.to_dict(), table.losses.to_dict()) == ({10: 1, 20: 0, 30: 2}, {10: 1, 20: 2, 30: 0})
    assert table.loc[30, "pct"] == 1.0 and table.loc[10, "pct"] == 0.5 and table["rank"].to_dict() == {30: 1, 10: 2, 20: 3}
    assert table.loc[10, "scored_pg"] == pytest.approx((110 + 118) / 2) and table.loc[10, "allowed_pg"] == pytest.approx((100 + 120) / 2)
    later = standings_before(_nba(), "2026-11-06 02:00", settle_hours=4.0).set_index("team_id")
    assert later.played.to_dict() == {10: 3, 20: 3, 30: 2} and later.loc[20, "wins"] == 1


def test_standings_before_the_first_game_are_empty():
    from sports.standings import standings_before

    assert standings_before(_nba(), "2026-11-01 23:00").empty


def test_nhl_overtime_loss_is_worth_a_point():
    """NHL: victoria 2 puntos (también en prórroga o penales), derrota en prórroga o penales 1 punto, derrota a 60 minutos 0."""
    from sports.standings import standings_before

    score = ("goals_final", "opp_goals_final")
    tg = pd.DataFrame(_game(1, "2026-10-01 23:00", 1, 2, 3, 2, went_ot=1, score=score) + _game(2, "2026-10-03 23:00", 2, 3, 1, 4, score=score)
                      + _game(3, "2026-10-05 23:00", 3, 1, 2, 3, score=score))
    table = standings_before(tg, "2026-10-10", score=score, overtime_loss_point=True).set_index("team_id")
    assert table.loc[1, ["wins", "losses", "otl", "points"]].tolist() == [2, 0, 0, 4]
    assert table.loc[2, ["wins", "losses", "otl", "points"]].tolist() == [0, 1, 1, 1]
    assert table.loc[3, ["wins", "losses", "otl", "points"]].tolist() == [1, 1, 0, 2]
    assert table.loc[2, "pct"] == pytest.approx(1 / 4) and table["rank"].to_dict() == {1: 1, 3: 2, 2: 3}


def test_league_averages_before_ignore_missing_values_and_later_games():
    """Promedio por equipo y partido de lo jugado antes; un dato faltante no cuenta como 0 y se dice con cuántos se hizo."""
    from sports.standings import league_averages_before

    avg = league_averages_before(_nba(), "2026-11-05 23:30", ["pts", "fga"]).set_index("stat")
    assert avg.loc["pts", "n"] == 6 and avg.loc["pts", "mean"] == pytest.approx((110 + 100 + 95 + 105 + 120 + 118) / 6)
    assert avg.loc["fga", "n"] == 5 and avg.loc["fga", "mean"] == pytest.approx((90 + 80 + 85 + 100 + 96) / 5)
    assert league_averages_before(_nba(), "2026-11-01 23:00", ["pts"]).set_index("stat").loc["pts", "n"] == 0


def test_last_games_of_a_team():
    """Los últimos N partidos oficiales del equipo antes del partido, del más antiguo al más reciente."""
    from sports.standings import games_before, last_games

    tg = _nba()
    assert last_games(tg, 10, "2026-11-06 12:00", n=40).game_id.tolist() == [1, 3, 6]
    assert last_games(tg, 10, "2026-11-06 12:00", n=2).game_id.tolist() == [3, 6]
    assert last_games(tg, 10, "2026-11-03 23:00", n=40).game_id.tolist() == [1]            # el propio partido 3 no entra
    assert last_games(tg, 10, "2026-11-03 23:00", n=40, settle_hours=0.0).game_id.tolist() == [1]   # ni sin espera
    assert games_before(tg, "2026-11-06 12:00").to_dict() == {10: 3, 20: 3, 30: 2}


def test_window_comes_from_the_config():
    """`[data] last_games` del TOML: 40 partidos (configurable), y la regla de puntos de cada deporte."""
    from sports.config import load_sport
    from sports.standings import settings

    nba, nhl = settings(load_sport("nba")), settings(load_sport("nhl"))
    assert nba["last_games"] == 40 and nhl["last_games"] == 40
    assert nba["score"] == ("pts", "opp_pts") and nhl["score"] == ("goals_final", "opp_goals_final")
    assert nba["overtime_loss_point"] is False and nhl["overtime_loss_point"] is True and nba["settle_hours"] == 4.0
