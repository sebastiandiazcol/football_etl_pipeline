"""End-to-end de app.py con AppTest: sesión autenticada, partido confirmado, red simulada con fixtures."""
import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from tests.test_silver_to_gold import _gold

ROOT = Path(__file__).resolve().parent.parent


def test_app_runs_full_analysis_without_exception(fixture_json, fresh_dbs, monkeypatch):
    _gold(fixture_json, fresh_dbs)
    import streamlit as st

    st.cache_data.clear()
    import main
    from analysis import match_info, strength

    games = fixture_json("results_team_131.json")["games"]
    monkeypatch.setattr(strength, "fetch_team_results", lambda team_id, timeout=8.0: games)
    monkeypatch.setattr(main, "run_full_pipeline", lambda match_id: None)
    monkeypatch.setattr(match_info, "fetch_game_detail", lambda game_id, timeout=12.0: fixture_json("game_4732607_scheduled.json"))

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.session_state["authenticated"] = True
    at.session_state["current_user"] = "tester"
    at.session_state["reprocess_checked"] = True
    at.session_state["selected_match"] = {
        "game_id": 4732607, "home_id": 154, "away_id": 131, "home_name": "Real Sociedad", "away_name": "Real Madrid",
        "competition": "LaLiga", "Hora": "13:00", "Estado": "Prog.", "Categoría": "Programado", "start_time": "2026-12-06T13:00:00-05:00",
    }
    at.session_state["analysis_confirmed"] = True
    at.session_state["n_history"] = 10
    at.session_state["force_redownload"] = False
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert "analysis_cache" in at.session_state
    html = " ".join(m.value for m in at.markdown)
    assert "class='mh'" in html and "Real Sociedad" in html and "Real Madrid" in html  # cabecera de partido


def test_app_finished_match_excludes_itself_and_fails_honestly(fixture_json, fresh_dbs, monkeypatch):
    """Review Focus 1 + 2: partido ya jugado → se excluye de la muestra; sin otros partidos → mensaje honesto."""
    _gold(fixture_json, fresh_dbs)
    import streamlit as st

    st.cache_data.clear()
    import main
    from analysis import match_info, strength

    games = fixture_json("results_team_131.json")["games"]
    monkeypatch.setattr(strength, "fetch_team_results", lambda team_id, timeout=8.0: games)
    monkeypatch.setattr(main, "run_full_pipeline", lambda match_id: None)
    monkeypatch.setattr(match_info, "fetch_game_detail", lambda game_id, timeout=12.0: fixture_json("game_4750685_general.json"))

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.session_state["authenticated"] = True
    at.session_state["current_user"] = "tester"
    at.session_state["reprocess_checked"] = True
    at.session_state["selected_match"] = {
        "game_id": 4750685, "home_id": 154, "away_id": 131, "home_name": "Real Sociedad", "away_name": "Real Madrid",
        "competition": "LaLiga", "Hora": "13:00", "Estado": "Final", "Categoría": "Finalizado", "start_time": "2026-12-02T13:00:00-05:00",
    }
    at.session_state["analysis_confirmed"] = True
    at.session_state["n_history"] = 10
    at.session_state["force_redownload"] = False
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Sin partidos disponibles para Real Sociedad" in e.value for e in at.error)
    assert "analysis_cache" not in at.session_state
