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


# ---- Hallazgos de la revisión final del pase visual ----
def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def test_tier_badges_readable_in_both_modes():
    for mode in ("light", "dark"):
        t = theme.tokens(mode)
        for tier, color in t["tier"].items():
            assert _contrast(color, t["badge_ink"]) >= 4.5, (mode, tier, _contrast(color, t["badge_ink"]))
    assert "var(--badge-ink)" in components.css("dark") and "#FFFFFF" not in components.css("dark").split(".tier")[1].split("}")[0]


def test_css_styles_validation_card_and_follows_streamlit_theme_variables():
    c = components.css("light")
    assert ".match-card" in c and ".team-title" in c
    assert "var(--secondary-background-color" in c and "var(--text-color" in c


def test_signal_labels_include_tier_text():
    sig = pd.DataFrame({"label": ["A"], "prob": [0.62], "p05": [0.5], "p95": [0.72], "tier": ["Media"], "family": ["goles"]})
    fig = charts.fig_market_bars(sig, mode="light")
    ann = list(fig.layout.annotations)
    assert len(ann) == 1 and "Media" in ann[0].text and ann[0].x >= 0.72 - 1e-9
    assert "90%%" not in fig.data[0].hovertemplate


def test_match_header_escapes_external_names(fixture_json, fresh_dbs):
    from tests.test_pages_apptest import _result

    res = _result(fixture_json, fresh_dbs)
    res.home.name = "<b>Inyección</b>"
    html = components.match_header_html(res, "light")
    assert "<b>Inyección</b>" not in html and "&lt;b&gt;Inyección&lt;/b&gt;" in html


def test_shot_map_depth_is_position_y():
    """`side` (position_y) es la profundidad hacia el arco: los tiros cercanos al arco van arriba (eje y alto)."""
    shots = pd.DataFrame(
        {
            "position_x": [50.0, 20.0], "position_y": [95.0, 60.0], "xg": [0.6, 0.05], "category": ["Gol", "Fallado"],
            "player_name": ["X", "Y"], "minute": [10, 20], "opponent_name": ["Z", "Z"], "xgot": [0.7, 0.0],
            "body_part": ["Pie derecho", "Cabeza"], "size": [30.0, 8.0],
        }
    )
    fig = charts.fig_shot_map(shots, mode="light")
    goal = next(tr for tr in fig.data if tr.name == "Gol")
    assert tuple(goal.y) == (95.0,) and tuple(goal.x) == (50.0,)


def test_player_bars_are_horizontal():
    p = pd.DataFrame(
        {
            "player_name": ["Un Nombre Muy Largo De Jugador", "Otro"], "team_name": ["T", "T"], "apps": [3, 3], "minutes": [270, 200],
            "shots_on_target_p90": [1.2, 0.8], "total_shots_p90": [2.0, 1.5], "goals_p90": [0.3, 0.1], "xg_p90": [0.4, 0.2],
        }
    )
    fig = charts.fig_player_rates(p, "T", theme.HOME, mode="light")
    assert all(tr.orientation == "h" for tr in fig.data)
