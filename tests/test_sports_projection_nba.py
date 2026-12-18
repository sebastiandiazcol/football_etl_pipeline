"""Proyección NBA para la vista del partido (sin red)."""
from datetime import datetime, timedelta

import pandas as pd
import pytest

from tests.test_sports_model_nba import synthetic


def _with(monkeypatch, frame):
    from sports import remote

    monkeypatch.setattr(remote, "read_all_team_games", lambda cfg: frame)


def test_project_game_probabilities(monkeypatch):
    from sports.config import load_sport
    from sports.service import project_game

    tg = synthetic(days=40)
    _with(monkeypatch, tg)
    start = tg["start_utc"].max() + timedelta(days=2)
    p = project_game(load_sport("nba"), 10, 1, start)
    assert p["status"] == "ok"
    assert p["p_home"] + p["p_away"] == pytest.approx(1.0)
    assert p["p_home"] > 0.6                                          # el 10 es el mejor equipo sintético
    assert p["spread_line"] % 1 == 0.5 and p["total_line"] % 1 == 0.5
    assert 0.3 < p["p_cover"] < 0.7 and 0.3 < p["p_over"] < 0.7     # líneas en la mediana del modelo
    assert p["exp_home"] > p["exp_away"] and p["simulations"] == 20000
    assert p["home_b2b"] is False and p["away_b2b"] is False


def test_project_game_flags_back_to_back(monkeypatch):
    from sports.config import load_sport
    from sports.service import project_game

    tg = synthetic(days=40)
    tg["start_local"] = (tg["start_utc"] - timedelta(hours=5)).dt.strftime("%Y-%m-%dT%H:%M:%S-05:00")
    _with(monkeypatch, tg)
    last = tg[tg["team_id"] == 10]["start_utc"].max()
    p = project_game(load_sport("nba"), 10, 1, last + timedelta(days=1))
    assert p["home_b2b"] is True


def test_project_game_without_enough_data(monkeypatch):
    from sports.config import load_sport
    from sports.service import project_game

    _with(monkeypatch, pd.DataFrame())
    assert project_game(load_sport("nba"), 10, 1, datetime(2026, 12, 20))["status"] == "sin_datos"
    tg = synthetic(days=2)
    _with(monkeypatch, tg)
    assert project_game(load_sport("nba"), 10, 1, datetime(2027, 1, 1))["status"] == "pocos_datos"


def test_project_game_needs_league_wide_data(monkeypatch):
    """Solo los partidos de los dos equipos (caso típico en la nube) no alcanzan para proyectar."""
    from sports.config import load_sport
    from sports.service import project_game

    tg = synthetic(days=40)
    games = tg[tg["team_id"].isin([1, 10])]["game_id"].unique()[:12]
    _with(monkeypatch, tg[tg["game_id"].isin(games)])
    p = project_game(load_sport("nba"), 10, 1, tg["start_utc"].max() + timedelta(days=1))
    assert p["status"] == "pocos_datos"
