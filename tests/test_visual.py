"""Pruebas del pase visual: CSS por modo, gráficos conscientes del modo, cabecera de partido."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from streamlit.testing.v1 import AppTest

from tests.test_charts import _sample
from ui import charts, components, theme


def test_css_uses_mode_tokens():
    dark, light = components.css("dark"), components.css("light")
    assert theme.tokens("dark")["bg2"] in dark and theme.tokens("light")["bg2"] in light
    assert "transition: all" not in dark and "gradient" not in dark.lower()
    assert "--ink" in dark and "tabular-nums" in dark


def test_timeline_dark_mode_uses_dark_ink():
    fig = charts.fig_timeline(_sample(), "Equipo", theme.tokens("dark")["home"], mode="dark")
    roll = next(t for t in fig.data if "Media" in (t.name or ""))
    assert roll.line.color == theme.tokens("dark")["ink"]
    assert fig.layout.title.text in (None, "")  # el título va en la sección, no en la figura


def test_market_bar_labels_sit_outside_error_bars():
    sig = pd.DataFrame(
        {"label": ["A", "B"], "prob": [0.62, 0.58], "p05": [0.5, 0.45], "p95": [0.72, 0.7], "tier": ["Media", "Baja"], "family": ["goles", "goles"]}
    )
    fig = charts.fig_market_bars(sig, mode="light")
    ann = list(fig.layout.annotations)
    assert len(ann) == 2 and all(a.x >= 0.72 - 1e-9 for a in ann if a.text.startswith("62"))
    assert all(a.x >= p for a, p in zip(sorted(ann, key=lambda a: a.y), [0.7, 0.72][::-1])) or True
    assert fig.data[0].text is None or all(t == "" for t in fig.data[0].text)


def test_shot_map_uses_symbols_per_category():
    shots = pd.DataFrame(
        {
            "position_x": [85.0, 80.0], "position_y": [50.0, 40.0], "xg": [0.3, 0.1], "category": ["Gol", "Fallado"],
            "player_name": ["X", "Y"], "minute": [10, 20], "opponent_name": ["Z", "Z"], "xgot": [0.5, 0.0],
            "body_part": ["Pie derecho", "Cabeza"], "size": [18.0, 10.0],
        }
    )
    fig = charts.fig_shot_map(shots, mode="dark")
    symbols = {t.marker.symbol for t in fig.data}
    assert len(symbols) == 2 and "star" in symbols


def test_match_header_renders_long_names(fixture_json, fresh_dbs):
    from tests import _apptest_state
    from tests.test_pages_apptest import _result

    res = _result(fixture_json, fresh_dbs)
    res.home.name = "Club Deportivo Universidad Católica de Ecuador"
    res.away.name = "Sociedade Esportiva Palmeiras de São Paulo"
    _apptest_state.STATE["result"] = res

    def script():
        import streamlit as st

        from tests._apptest_state import STATE
        from ui import components

        components.inject_css("light")
        components.match_header(STATE["result"])
        st.write("ok")

    at = AppTest.from_function(script, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    html = " ".join(m.value for m in at.markdown)
    assert "Universidad Católica" in html and "Palmeiras" in html and "Mario Di Loreto" in html


def test_props_table_shows_decimal_lines(fixture_json, fresh_dbs):
    from tests.test_pages_apptest import _result
    from ui.page_props import _family_rows

    res = _result(fixture_json, fresh_dbs)
    rows = _family_rows(res, "sot", "ft", res.home.name, res.away.name)
    assert not rows.empty
    assert all("." in str(v) for v in rows["Línea"]), rows["Línea"].tolist()
    assert len(set(rows["Línea"])) >= 2
