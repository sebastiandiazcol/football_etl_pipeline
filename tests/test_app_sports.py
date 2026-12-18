"""Inicio por deporte: botones Fútbol / Baloncesto / Hockey, cartelera NBA/NHL y vista del partido (sin red)."""
import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
SPORTS_FIX = ROOT / "tests" / "fixtures" / "sports"


def _fix(name):
    return json.loads((SPORTS_FIX / name).read_text(encoding="utf-8"))


def _patch(monkeypatch):
    import streamlit as st

    st.cache_data.clear()
    from analysis.match_info import parse_fixtures
    from sports import service

    def fake_fixtures(cfg, date_str, client):
        name = "allscores_nba.json" if cfg.key == "nba" else "allscores_nhl.json"
        return parse_fixtures(_fix(name), sport_id=cfg.sport_id, competition_ids=set(cfg.competition_ids))

    monkeypatch.setattr(service, "day_fixtures", fake_fixtures)
    monkeypatch.setattr(service, "fetch_game", lambda cfg, game_id, client: _fix("NBA_4812554_game.json"))

    def no_download(*a, **k):
        raise AssertionError("la vista no descarga nada sin que el usuario lo pida")

    monkeypatch.setattr(service, "ensure_teams_history", no_download)


def _app():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["authenticated"] = True
    at.session_state["reprocess_checked"] = True
    return at


def _labels(at):
    return [b.label for b in at.button]


def test_home_shows_three_sports(fresh_dbs, sport_dbs, monkeypatch):
    _patch(monkeypatch)
    at = _app()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert {"Fútbol", "Baloncesto", "Hockey"} <= set(_labels(at))


def test_basketball_button_opens_nba_fixtures(fresh_dbs, sport_dbs, monkeypatch):
    _patch(monkeypatch)
    at = _app()
    at.run()
    at.button(key="home_nba").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["sport"] == "nba"
    assert any(b.key and b.key.startswith("fxrow_") for b in at.button)


def test_sport_match_view_shows_injuries(fresh_dbs, sport_dbs, monkeypatch):
    _patch(monkeypatch)
    at = _app()
    at.session_state["sport"] = "nba"
    at.session_state["sport_match"] = {"game_id": 4812554, "home_id": 1311, "away_id": 1326, "home_name": "Charlotte Hornets",
                                       "away_name": "Los Angeles Clippers", "Torneo": "NBA", "Hora": "19:00",
                                       "Estado": "Finalizado", "Categoría": "Finalizado", "start_time": "2026-12-16T19:00:00-05:00"}
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    tables = " ".join(df.value.to_string() for df in at.dataframe)
    assert "Bradley Beal" in tables and "Baja" in tables
    assert "Descargar datos de ambos equipos" in _labels(at)


def test_inicio_button_returns_home(fresh_dbs, sport_dbs, monkeypatch):
    _patch(monkeypatch)
    at = _app()
    at.session_state["sport"] = "nhl"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    at.button(key="go_home").click().run()
    assert {"Fútbol", "Baloncesto", "Hockey"} <= set(_labels(at))
    assert at.session_state["sport"] is None
