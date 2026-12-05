"""Humo de páginas Streamlit con AppTest: cada render_* corre sin excepciones sobre un resultado real."""
import json

import pytest
from streamlit.testing.v1 import AppTest

from tests.test_silver_to_gold import _gold

PAGES = [
    ("ui.page_overview", "render_overview"),
    ("ui.page_form", "render_form"),
    ("ui.page_context", "render_context"),
    ("ui.page_markets", "render_markets"),
    ("ui.page_props", "render_props"),
    ("ui.page_players", "render_players"),
    ("ui.page_parlays", "render_parlays"),
    ("ui.page_export", "render_export"),
]

from tests._apptest_state import STATE


def _result(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.pipeline import AnalysisSettings, run_analysis

    return run_analysis(
        154, 131, "Real Sociedad", "Real Madrid",
        AnalysisSettings(bootstrap_b=20),
        game_json=fixture_json("game_4732607_scheduled.json"),
        strength_fetcher=lambda tid: [],
    )


def _script():
    import importlib
    import streamlit as st

    from tests._apptest_state import STATE

    page, fn = STATE["page"]
    getattr(importlib.import_module(page), fn)(STATE["result"])
    st.write("render ok")


@pytest.mark.parametrize("page,fn", PAGES)
def test_page_renders_without_exception(page, fn, fixture_json, fresh_dbs):
    STATE["result"] = _result(fixture_json, fresh_dbs)
    STATE["page"] = (page, fn)
    at = AppTest.from_function(_script, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
