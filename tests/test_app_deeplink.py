"""Enlace directo: ?home=&away=&game=&n= abre el análisis; ids inválidos dan mensaje, no traza."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

from tests.test_silver_to_gold import _gold

ROOT = Path(__file__).resolve().parent.parent


def _patch_network(monkeypatch, fixture_json, detail):
    import streamlit as st

    st.cache_data.clear()  # la caché de Streamlit es global al proceso: sin esto una prueba contamina a la siguiente
    import main
    from analysis import match_info, strength

    games = fixture_json("results_team_131.json")["games"]
    monkeypatch.setattr(strength, "fetch_team_results", lambda team_id, timeout=8.0: games)
    monkeypatch.setattr(main, "run_full_pipeline", lambda match_id, client=None: None)
    monkeypatch.setattr(match_info, "fetch_game_detail", lambda game_id, timeout=12.0: detail)
    from analysis import odds

    from analysis import reference_football

    monkeypatch.setattr(reference_football, "fetch", lambda *a, **k: None)      # sin red
    monkeypatch.setattr(odds, "get_odds", lambda *a, **k: odds.OddsResult(odds.STATUS_NO_RESPONSE))  # sin red


def test_deeplink_opens_analysis(fixture_json, fresh_dbs, monkeypatch):
    _gold(fixture_json, fresh_dbs)
    detail = fixture_json("game_4732607_scheduled.json")
    detail["game"]["homeCompetitor"]["id"] = 154  # los ids del detalle mandan; en Gold hay datos de 154 y 131
    detail["game"]["awayCompetitor"]["id"] = 131
    _patch_network(monkeypatch, fixture_json, detail)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.session_state["authenticated"] = True
    at.session_state["reprocess_checked"] = True
    at.query_params["home"] = "154"
    at.query_params["away"] = "131"
    at.query_params["game"] = "4732607"
    at.query_params["n"] = "10"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert "analysis_cache" in at.session_state
    assert at.session_state["selected_match"]["home_name"] == "Genoa"  # nombres salen del detalle del partido


def test_deeplink_invalid_game_shows_message(fixture_json, fresh_dbs, monkeypatch):
    _gold(fixture_json, fresh_dbs)
    _patch_network(monkeypatch, fixture_json, None)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.session_state["authenticated"] = True
    at.session_state["reprocess_checked"] = True
    at.query_params["home"] = "1"
    at.query_params["away"] = "2"
    at.query_params["game"] = "0"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    messages = [e.value.lower() for e in list(at.error) + list(at.warning)]
    assert any("enlace" in m or "partido" in m for m in messages)


def test_deeplink_error_is_not_sticky(fixture_json, fresh_dbs, monkeypatch):
    _gold(fixture_json, fresh_dbs)
    _patch_network(monkeypatch, fixture_json, None)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.session_state["authenticated"] = True
    at.session_state["reprocess_checked"] = True
    at.query_params["home"] = "1"
    at.query_params["away"] = "2"
    at.query_params["game"] = "0"
    at.run()
    assert any("enlace" in e.value.lower() for e in list(at.error) + list(at.warning))
    at.run()  # el usuario sigue navegando: el mensaje no debe repetirse
    assert not any("enlace" in e.value.lower() for e in list(at.error) + list(at.warning))


def test_deeplink_uses_ids_from_match_detail(fixture_json, fresh_dbs, monkeypatch):
    _gold(fixture_json, fresh_dbs)
    detail = fixture_json("game_4732607_scheduled.json")
    detail["game"]["homeCompetitor"]["id"] = 154
    detail["game"]["awayCompetitor"]["id"] = 131
    _patch_network(monkeypatch, fixture_json, detail)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.session_state["authenticated"] = True
    at.session_state["reprocess_checked"] = True
    at.query_params["home"] = "1"      # ids equivocados en la URL
    at.query_params["away"] = "2"
    at.query_params["game"] = "4732607"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["selected_match"]["home_id"] == 154 and at.session_state["selected_match"]["away_id"] == 131
    assert any("ids" in w.value.lower() or "identificadores" in w.value.lower() for w in at.warning)
