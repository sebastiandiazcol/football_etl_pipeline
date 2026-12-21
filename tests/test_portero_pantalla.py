"""Formulario del portero titular (NHL) en pantalla: elegir, confirmar y no releer la base en cada clic."""
from streamlit.testing.v1 import AppTest

VIEW = {"game_id": 5, "home": {"id": 1, "name": "Toronto"}, "away": {"id": 2, "name": "Washington"}, "start_utc": "2026-12-22T00:00:00+00:00"}


def _page():
    import streamlit as st

    from sports.config import load_sport
    from tests.test_portero_pantalla import VIEW
    from ui.page_sport import _goalie_inputs

    st.session_state["out"] = _goalie_inputs(load_sport("nhl"), VIEW)


def test_goalie_form_starts_without_data_and_reads_the_base_once(monkeypatch):
    import streamlit as st

    from sports import service

    st.cache_data.clear()
    reads = []

    def roster(cfg, view):
        reads.append(view["game_id"])
        return {"home": [{"player_id": 7, "name": "Titular", "starts": 20}], "away": []}

    monkeypatch.setattr(service, "goalie_roster", roster)
    at = AppTest.from_function(_page, default_timeout=60).run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["out"] == {"home": None, "away": None}          # nadie elegido: sin dato, no un supuesto
    assert [s.label for s in at.selectbox] == ["Portero de Toronto", "Portero de Washington"]
    assert all(r.disabled for r in at.radio)
    at.selectbox[0].set_value(7).run()
    assert at.session_state["out"]["home"] == {"player_id": 7, "status": "probable"}      # elegir no es confirmar
    at.radio[0].set_value("confirmado").run()
    assert at.session_state["out"] == {"home": {"player_id": 7, "status": "confirmado"}, "away": None}
    assert reads == [5]
