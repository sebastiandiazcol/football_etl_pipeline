"""Humo de páginas Streamlit con AppTest: las nueve pestañas corren sin excepciones con y sin cuotas."""
from datetime import datetime, timezone

import pytest
from streamlit.testing.v1 import AppTest

from tests._apptest_state import STATE
from tests.test_silver_to_gold import _gold

PAGES = [
    ("ui.page_overview", "render_overview"),
    ("ui.page_value", "render_value"),
    ("ui.page_ladders", "render_ladders"),
    ("ui.page_players", "render_players"),
    ("ui.page_form", "render_form"),
    ("ui.page_context", "render_context"),
    ("ui.page_parlays", "render_parlays"),
    ("ui.page_history", "render_history"),
    ("ui.page_export", "render_export"),
]
SCENARIOS = ["con_cuotas", "sin_cuotas", "sin_partido"]
CANDIDATES = [{"event_id": 1028946550, "name": "Real Sociedad - Real Madrid", "start": "2026-12-06T18:00:00Z", "score": 0.6},
              {"event_id": 5, "name": "Real Sociedad B - Real Madrid Castilla", "start": "2026-12-06T15:00:00Z", "score": 0.5}]


def _kambi_odds(fixture_json):
    """Cuotas reales de la fixture de Kambi (otro partido): las claves no dependen de los nombres, así que se unen
    con los mercados del modelo en casi todas las familias."""
    from analysis import odds

    event = fixture_json("kambi_event_1028946550.json")
    df = odds.parse_offers(event["betOffers"], "Bayer Leverkusen", "Beşiktaş", "Rushbet")
    return odds.OddsResult(odds.STATUS_OK, event_id=1028946550, event_name="Real Sociedad - Real Madrid", match_score=0.9,
                           odds=df, fetched_at=datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc))


def _result(fixture_json, fresh_dbs, scenario: str = "sin_cuotas"):
    _gold(fixture_json, fresh_dbs)
    from analysis import odds
    from analysis.pipeline import AnalysisSettings, run_analysis

    kwargs = {}
    if scenario == "con_cuotas":
        kwargs = dict(odds_fetcher=lambda *a, **k: _kambi_odds(fixture_json), is_scheduled=True, match_id=4732607,
                      competition_name="España, LaLiga")
    elif scenario == "sin_partido":
        kwargs = dict(odds_fetcher=lambda *a, **k: odds.OddsResult(odds.STATUS_NO_MATCH, match_score=0.6, candidates=CANDIDATES),
                      is_scheduled=True)
    return run_analysis(
        154, 131, "Real Sociedad", "Real Madrid",
        AnalysisSettings(bootstrap_b=20),
        game_json=fixture_json("game_4732607_scheduled.json"),
        strength_fetcher=lambda tid: [], **kwargs,
    )


def _script():
    import importlib
    import streamlit as st

    from tests._apptest_state import STATE

    page, fn = STATE["page"]
    func = getattr(importlib.import_module(page), fn)
    func() if fn == "render_history" else func(STATE["result"])
    st.write("render ok")


def _run_page(page, fn, state=None):
    STATE["page"] = (page, fn)
    at = AppTest.from_function(_script, default_timeout=90)
    for k, v in (state or {}).items():
        at.session_state[k] = v
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("page,fn", PAGES)
def test_page_renders_without_exception(page, fn, scenario, fixture_json, fresh_dbs):
    STATE["result"] = _result(fixture_json, fresh_dbs, scenario)
    _run_page(page, fn)


def test_export_offers_new_ai_file_first(fixture_json, fresh_dbs):
    """B4: el archivo nuevo para la IA y datos_completos.json van primero; los formatos anteriores siguen disponibles."""
    STATE["result"] = _result(fixture_json, fresh_dbs, "con_cuotas")
    at = _run_page("ui.page_export", "render_export")
    assert any(c.value.startswith("Archivo para la IA:") for c in at.caption)
    assert any("datos_completos.json" in c.value for c in at.caption)


def test_export_old_package_formats_removed(fixture_json, fresh_dbs):
    """19/12: el usuario pidió dejar solo el archivo nuevo para la IA (sin Completo / Candidatas / Compacto)."""
    STATE["result"] = _result(fixture_json, fresh_dbs, "con_cuotas")
    at = _run_page("ui.page_export", "render_export")
    assert not [r for r in at.radio if r.key == "pkg_size"]
    assert not any(c.value.startswith("Archivo completo:") for c in at.caption)


def test_value_rows_join_many_families(fixture_json, fresh_dbs):
    res = _result(fixture_json, fresh_dbs, "con_cuotas")
    assert len(res.value) > 50
    assert {"resultado", "goles", "handicap", "corners", "tarjetas"} <= set(res.value["family"])


def test_history_renders_with_empty_log(fresh_dbs):
    at = _run_page("ui.page_history", "render_history")
    text = " ".join(i.value for i in at.info)
    assert "Todavía no hay predicciones" in text
    assert any("efímero" in c.value for c in at.caption)


@pytest.mark.parametrize("family", ["Resultado", "Goles", "Hándicap", "Mitades", "Córners", "Tiros a puerta", "Remates",
                                    "Faltas", "Tarjetas"])
def test_ladders_every_family(family, fixture_json, fresh_dbs):
    STATE["result"] = _result(fixture_json, fresh_dbs, "con_cuotas")
    at = _run_page("ui.page_ladders", "render_ladders", {"lad_family": family})
    assert any("render ok" in m.value for m in at.markdown)


def test_value_tab_manual_event_choice_sets_session(fixture_json, fresh_dbs):
    STATE["result"] = _result(fixture_json, fresh_dbs, "sin_partido")
    at = _run_page("ui.page_value", "render_value")
    box = at.selectbox(key="val_event_pick")
    assert box.value is None
    box.set_value(CANDIDATES[0]).run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["odds_event_id"] == 1028946550


# ----------------------------------------------------------------------------- M-13: contenido, no solo "sin excepción"

def test_value_page_shows_guard_stake_and_flags(fixture_json, fresh_dbs):
    res = _result(fixture_json, fresh_dbs, "con_cuotas")
    res.value.loc[res.value["market_key"] == "ft.1x2.1", "fair_market"] = 0.02  # fuerza el aviso de distancia al mercado
    STATE["result"] = res
    at = _run_page("ui.page_value", "render_value")
    assert any("puntos por" in w.value and "misma opinión" in w.value for w in at.warning)
    md = " ".join(m.value for m in at.markdown)
    assert "sin intervalo" in md and ("opiniones con valor" in md or "opinión con valor" in md)
    df = at.dataframe[0].value
    assert {"Bandera", "Apuesta", "Opinión"} <= set(df.columns)
    assert list(df.columns[:3]) == ["Mercado", "Bandera", "Cuota"]
    assert any("una sola apuesta" in c.value for c in at.caption)


def test_overview_signals_window_and_presets_text(fixture_json, fresh_dbs):
    res = _result(fixture_json, fresh_dbs, "con_cuotas")
    STATE["result"] = res
    at = _run_page("ui.page_overview", "render_overview")
    assert not at.exception
    if not res.signals.empty:
        assert res.signals["prob"].between(0.55, 0.85).all()
    if not res.blue_oceans.empty:
        assert res.blue_oceans["opinion"].is_unique
