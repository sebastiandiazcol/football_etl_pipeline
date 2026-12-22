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
    monkeypatch.setattr(main, "run_full_pipeline", lambda match_id, client=None: None)
    monkeypatch.setattr(match_info, "fetch_game_detail", lambda game_id, timeout=12.0: fixture_json("game_4732607_scheduled.json"))
    from analysis import odds

    odds_calls = []

    def fake_odds(home, away, start_utc, ops=("rsico", "betplay"), event_id=None, player_names=None, **kw):
        odds_calls.append({"home": home, "away": away, "start": start_utc, "event_id": event_id})
        return odds.OddsResult(odds.STATUS_NO_MATCH, candidates=[{"event_id": 5, "name": "A - B", "start": None, "score": 0.5}])

    from analysis import reference_football

    monkeypatch.setattr(reference_football, "fetch", lambda *a, **k: None)      # sin red
    from analysis import league_table
    from core import history_job

    leagues = []
    monkeypatch.setattr(league_table, "sync_if_due",
                        lambda cid, force=False, progress=None: leagues.append((cid, force)) or (0, "HTTP 429: espera 15 min"))
    jobs = []
    monkeypatch.setattr(history_job, "start", jobs.append)
    monkeypatch.setattr(history_job, "status_text", lambda teams: "Completando en segundo plano")
    monkeypatch.setattr(odds, "get_odds", fake_odds)

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.session_state["authenticated"] = True
    at.session_state["current_user"] = "tester"
    at.session_state["reprocess_checked"] = True
    at.session_state["odds_event_id"] = 5  # elección manual del partido de la casa (la hace la pestaña de cuotas)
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
    # barra lateral: interruptores nuevos y cuotas pedidas una vez, en UTC y con la elección manual
    toggles = {t.label for t in at.sidebar.toggle}
    assert {"Usar promedio de la liga", "Corregir ligas distintas", "Ajustar por árbitro",
            "Buscar cuotas (Rushbet / BetPlay)"} <= toggles
    assert "Árbitro (manual)" in {t.label for t in at.sidebar.text_input}
    assert "Tarjetas por partido del árbitro" in {n.label for n in at.sidebar.number_input}
    assert "Actualizar cuotas" in {b.label for b in at.sidebar.button}
    # el análisis usa la muestra pedida; los 40 oficiales se completan después, en segundo plano
    assert jobs == [[(154, "Real Sociedad"), (131, "Real Madrid")]]
    assert next(s for s in at.sidebar.slider if s.label.startswith("Últimos N partidos")).max == 40
    assert any("en segundo plano" in c.value for c in at.sidebar.caption)
    assert leagues == [(17, False)] and any("Liga sin actualizar: HTTP 429" in c.value for c in at.sidebar.caption)
    assert len(odds_calls) == 1 and odds_calls[0]["event_id"] == 5
    assert odds_calls[0]["start"].isoformat() == "2026-12-06T18:00:00+00:00"
    result = at.session_state["analysis_cache"]["result"]
    assert result.is_scheduled is True and result.competition_name == "Italia, Serie A"  # del detalle del partido
    assert result.odds is not None and result.odds.status == "sin_partido"
    # un resultado que no es "ok" no se queda en la caché de 5 minutos: el siguiente análisis vuelve a consultar
    at.session_state["analysis_cache"] = None
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(odds_calls) == 2
    # desactivar cuotas no vuelve a consultar las casas
    next(t for t in at.sidebar.toggle if t.label == "Buscar cuotas (Rushbet / BetPlay)").set_value(False).run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(odds_calls) == 2 and at.session_state["analysis_cache"]["result"].odds is None


def test_app_finished_match_excludes_itself_and_fails_honestly(fixture_json, fresh_dbs, monkeypatch):
    """Review Focus 1 + 2: partido ya jugado → se excluye de la muestra; sin otros partidos → mensaje honesto."""
    _gold(fixture_json, fresh_dbs)
    import streamlit as st

    st.cache_data.clear()
    import main
    from analysis import match_info, strength

    games = fixture_json("results_team_131.json")["games"]
    monkeypatch.setattr(strength, "fetch_team_results", lambda team_id, timeout=8.0: games)
    monkeypatch.setattr(main, "run_full_pipeline", lambda match_id, client=None: None)
    monkeypatch.setattr(match_info, "fetch_game_detail", lambda game_id, timeout=12.0: fixture_json("game_4750685_general.json"))
    from analysis import odds

    def no_odds(*a, **k):
        raise AssertionError("un partido finalizado no pide cuotas")

    monkeypatch.setattr(odds, "get_odds", no_odds)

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


def test_no_history_says_why_and_is_not_cached(fixture_json, fresh_dbs, monkeypatch):
    """19/12 (Osasuna): si 365Scores falla al dar el historial, el mensaje dice la causa y la lista vacía no queda en
    caché: al volver a intentar se consulta de nuevo."""
    import streamlit as st

    st.cache_data.clear()
    import main
    from analysis import match_info, strength

    calls = []

    def failing(team_id, timeout=8.0):
        calls.append(team_id)
        strength._PROBLEMS[int(team_id)] = "HTTP 429: 365Scores limitó las consultas"
        return []
    monkeypatch.setattr(strength, "fetch_team_results", failing)
    monkeypatch.setattr(main, "run_full_pipeline", lambda match_id, client=None: None)
    monkeypatch.setattr(match_info, "fetch_game_detail", lambda game_id, timeout=12.0: fixture_json("game_4750685_general.json"))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.session_state["authenticated"] = True
    at.session_state["current_user"] = "tester"
    at.session_state["reprocess_checked"] = True
    at.session_state["selected_match"] = {
        "game_id": 4750745, "home_id": 143, "away_id": 133, "home_name": "Osasuna", "away_name": "Villarreal CF",
        "competition": "LaLiga", "Hora": "12:30", "Estado": "Prog.", "Categoría": "Programado",
        "start_time": "2026-12-19T12:30:00-05:00"}
    at.session_state["analysis_confirmed"] = True
    at.session_state["n_history"] = 10
    at.session_state["force_redownload"] = False
    at.session_state["sb_odds"] = False
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    msg = " ".join(e.value for e in at.error)
    assert "Sin partidos disponibles para Osasuna" in msg and "429" in msg and "Actualizar los N partidos" in msg, msg
    first = len(calls)
    at.run()
    assert len(calls) > first          # la falla no quedó en caché


def test_shared_base_down_is_said_and_nothing_is_downloaded(fixture_json, fresh_dbs, monkeypatch):
    """Nube recién reiniciada y la base compartida caída: se dice, y no se piden otra vez a la API los partidos que ya están allá."""
    import sqlite3

    import streamlit as st
    from sqlalchemy import create_engine

    st.cache_data.clear()
    import main
    from analysis import match_info, strength
    from db import football_store

    def refuse():
        raise sqlite3.OperationalError("connection failed: host=ep-secreto.neon.tech user=dueno")

    downloads = []
    monkeypatch.setattr(football_store, "RETRY_PAUSE_S", 0.0)
    monkeypatch.setattr(strength, "fetch_team_results", lambda team_id, timeout=8.0: fixture_json("results_team_131.json")["games"])
    monkeypatch.setattr(main, "run_full_pipeline", lambda match_id, client=None: downloads.append(match_id))
    monkeypatch.setattr(match_info, "fetch_game_detail", lambda game_id, timeout=12.0: fixture_json("game_4732607_scheduled.json"))
    football_store.set_store_engine(create_engine("sqlite://", creator=refuse))
    try:
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
        at.session_state["authenticated"] = True
        at.session_state["current_user"] = "tester"
        at.session_state["reprocess_checked"] = True
        at.session_state["selected_match"] = {
            "game_id": 4732607, "home_id": 154, "away_id": 131, "home_name": "Real Sociedad", "away_name": "Real Madrid",
            "competition": "LaLiga", "Hora": "13:00", "Estado": "Prog.", "Categoría": "Programado",
            "start_time": "2026-12-06T13:00:00-05:00"}
        at.session_state["analysis_confirmed"] = True
        at.session_state["n_history"] = 10
        at.session_state["force_redownload"] = False
        at.session_state["sb_odds"] = False
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        said = " ".join(e.value for e in at.error)
        assert "La base compartida no responde" in said and "Actualizar los N partidos" in said and "365Scores" not in said, said
        assert any("no queda compartido entre el PC y la nube" in c.value for c in at.sidebar.caption) and downloads == []
        assert "secreto" not in said + " ".join(c.value for c in at.sidebar.caption)
        at.session_state["force_redownload"] = True                 # el botón: se descarga de todos modos
        at.run()
        assert len(downloads) > 0
    finally:
        football_store.set_store_engine(None)


def test_blocked_download_does_not_recompute_on_every_click(fixture_json, fresh_dbs, monkeypatch):
    """Con la descarga limitada (429) se analiza con lo guardado, y otro clic no repite el análisis si no llegó nada."""
    _gold(fixture_json, fresh_dbs)
    import streamlit as st

    st.cache_data.clear()
    import main
    from analysis import match_info, reference_football, strength
    from sports.http import StopRun

    def blocked(match_id, client=None):
        raise StopRun("HTTP 429: 365Scores limitó las consultas")

    monkeypatch.setattr(strength, "fetch_team_results",
                        lambda team_id, timeout=8.0: fixture_json("results_team_131.json")["games"])
    monkeypatch.setattr(main, "run_full_pipeline", blocked)
    monkeypatch.setattr(match_info, "fetch_game_detail", lambda game_id, timeout=12.0: fixture_json("game_4732607_scheduled.json"))
    monkeypatch.setattr(reference_football, "fetch", lambda *a, **k: None)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.session_state["authenticated"] = True
    at.session_state["current_user"] = "tester"
    at.session_state["reprocess_checked"] = True
    at.session_state["selected_match"] = {
        "game_id": 4732607, "home_id": 154, "away_id": 131, "home_name": "Real Sociedad", "away_name": "Real Madrid",
        "competition": "LaLiga", "Hora": "13:00", "Estado": "Prog.", "Categoría": "Programado", "start_time": "2026-12-06T13:00:00-05:00"}
    at.session_state["analysis_confirmed"] = True
    at.session_state["n_history"] = 10
    at.session_state["force_redownload"] = False
    at.session_state["sb_odds"] = False
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    first = at.session_state["analysis_cache"]["result"]
    assert "429" in at.session_state["data_problems"][131]
    assert any("Real Madrid sin actualizar" in c.value and "429" in c.value for c in at.sidebar.caption)
    at.run()
    assert at.session_state["analysis_cache"]["result"] is first


def _open_match(monkeypatch, fixture_json, detail):
    """La app con Real Sociedad - Real Madrid elegido, sin cuotas y sin red; `detail(game_id)` es la ficha del partido."""
    import streamlit as st

    st.cache_data.clear()
    import main
    from analysis import match_info, reference_football, strength

    monkeypatch.setattr(strength, "fetch_team_results",
                        lambda team_id, timeout=8.0: fixture_json("results_team_131.json")["games"])
    monkeypatch.setattr(main, "run_full_pipeline", lambda match_id, client=None: None)
    monkeypatch.setattr(match_info, "fetch_game_detail", detail)
    monkeypatch.setattr(reference_football, "fetch", lambda *a, **k: None)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.session_state["authenticated"] = True
    at.session_state["current_user"] = "tester"
    at.session_state["reprocess_checked"] = True
    at.session_state["selected_match"] = {
        "game_id": 4732607, "home_id": 154, "away_id": 131, "home_name": "Real Sociedad", "away_name": "Real Madrid",
        "competition": "LaLiga", "Hora": "13:00", "Estado": "Prog.", "Categoría": "Programado", "start_time": "2026-12-06T13:00:00-05:00"}
    at.session_state["analysis_confirmed"] = True
    at.session_state["n_history"] = 10
    at.session_state["force_redownload"] = False
    at.session_state["sb_odds"] = False
    return at


def test_missing_match_page_is_asked_again(fixture_json, fresh_dbs, monkeypatch):
    """Si la ficha del partido no llega (corte o 429), la respuesta vacía no se recuerda media hora: el siguiente análisis la
    vuelve a pedir y ya trae árbitro, bajas y alineación."""
    _gold(fixture_json, fresh_dbs)
    asked = []

    def detail(game_id, timeout=12.0):
        asked.append(game_id)
        return None if len(asked) == 1 else fixture_json("game_4732607_scheduled.json")

    at = _open_match(monkeypatch, fixture_json, detail)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["analysis_cache"]["result"].match_info is None
    at.session_state["analysis_cache"] = None
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(asked) == 2 and at.session_state["analysis_cache"]["result"].match_info["referee"] == "Mario Di Loreto"
    at.session_state["analysis_cache"] = None
    at.run()
    assert len(asked) == 2                                       # la que sí llegó se recuerda


def test_export_is_ready_before_settling_old_matches(fixture_json, fresh_dbs, monkeypatch):
    """El historial liquida partidos ya jugados (los descarga, más de un minuto): el archivo no espera a eso."""
    _gold(fixture_json, fresh_dbs)
    from ui import page_export, page_history

    drawn = []
    monkeypatch.setattr(page_history, "render_history", lambda downloader=None: drawn.append("historial"))
    monkeypatch.setattr(page_export, "render_export", lambda result: drawn.append("exportar"))
    at = _open_match(monkeypatch, fixture_json, lambda game_id, timeout=12.0: fixture_json("game_4732607_scheduled.json"))
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert drawn == ["exportar", "historial"]
