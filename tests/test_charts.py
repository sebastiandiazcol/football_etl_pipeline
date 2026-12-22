import numpy as np
import pandas as pd
import plotly.graph_objects as go

from ui import charts, theme


def _sample():
    return pd.DataFrame(
        {
            "match_date": pd.to_datetime(["2026-11-01", "2026-11-08", "2026-11-15"]),
            "opponent_name": ["A", "B", "C"],
            "competition_short": ["L", "L", "C"],
            "competition_tier": [1, 1, 2],
            "is_home": [1, 0, 1],
            "goals_for": [2, 0, 5],
            "goals_against": [1, 1, 0],
            "xg_for": [1.5, 0.8, 2.1],
            "xg_against": [1.0, 1.2, 0.4],
            "is_outlier_match": [False, False, True],
            "flag_reasons": ["", "", "Diferencia de 4 o más goles"],
            "w_ctx": [0.7, 0.85, 1.0],
            "rest_days": [np.nan, 7, 7],
        }
    )


def _rows_of(fig):
    """Fila de cada traza según su eje y (y -> 1, y2 -> 2)."""
    return [int((tr.yaxis or "y")[1:] or 1) for tr in fig.data]


def test_timeline_two_panels_and_outliers_on_axis():
    fig = charts.fig_timeline(_sample(), "Equipo", theme.HOME)
    assert isinstance(fig, go.Figure)
    rows = _rows_of(fig)
    assert set(rows) == {1, 2}
    assert all(rows.count(r) <= 3 for r in (1, 2))
    assert fig.layout.xaxis.matches == "x2" or fig.layout.xaxis2.matches == "x"  # eje x compartido
    # el atípico se marca en el eje (etiqueta) y con borde de barra, no con un marcador encima
    assert not any((tr.name or "") == "Atípico" for tr in fig.data)
    ticks = list(fig.layout.xaxis2.ticktext)
    assert sum("<span" in t for t in ticks) == 1 and "<span" in ticks[2]
    assert list(fig.data[0].marker.line.width) == [0, 0, 2.5]
    assert not fig.layout.annotations


def test_timeline_labels_short_and_rotated_when_many():
    s = pd.concat([_sample()] * 4, ignore_index=True)
    s["match_date"] = pd.date_range("2026-09-01", periods=len(s), freq="7D")
    s["opponent_name"] = ["Rival con un nombre muy largo"] * len(s)
    fig = charts.fig_timeline(s, "Equipo", theme.HOME)
    assert fig.layout.xaxis2.tickangle == -35
    import re
    assert all(len(re.sub(r"<[^>]+>", "", t)) <= 14 for t in fig.layout.xaxis2.ticktext)
    # leyenda debajo, anclada al pie del contenedor y con margen inferior reservado
    assert fig.layout.legend.yref == "container" and fig.layout.margin.b >= 60


def test_market_bars_and_shot_map():
    sig = pd.DataFrame(
        {
            "label": ["Gana H", "Over 2.5"], "prob": [0.62, 0.58], "p05": [0.5, 0.45], "p95": [0.72, 0.7],
            "tier": ["Media", "Baja"], "family": ["resultado", "goles"],
        }
    )
    fig = charts.fig_market_bars(sig)
    assert fig.data[0].error_x is not None
    shots = pd.DataFrame(
        {
            "position_x": [85.0], "position_y": [50.0], "xg": [0.3], "category": ["Gol"], "player_name": ["X"],
            "minute": [10], "opponent_name": ["Y"], "xgot": [0.5], "body_part": ["Pie derecho"], "size": [18.0],
        }
    )
    fig2 = charts.fig_shot_map(shots)
    assert len(fig2.layout.shapes) >= 4 and len(fig2.data) >= 1


def test_fmt():
    assert theme.fmt_pct(0.6134) == "61.3%" and theme.fmt_odd(0.5) == "2.00"


def _ladder_rows():
    return pd.DataFrame({"line": [0.5, 1.5, 2.5, 3.5], "prob": [0.93, 0.75, 0.5, 0.27],
                         "p05": [0.9, 0.7, np.nan, 0.2], "p95": [0.96, 0.8, np.nan, 0.33]})


def test_fig_ladder_empty_and_populated():
    empty = charts.fig_ladder(pd.DataFrame(), None, "light")
    assert isinstance(empty, go.Figure) and len(empty.data) == 0
    pts = pd.DataFrame({"line": [1.5, 2.5], "prob": [0.71, 0.52], "house": ["Rushbet", "BetPlay"], "odd": [1.35, 1.85]})
    fig = charts.fig_ladder(_ladder_rows(), pts, "dark")
    assert 1 <= len(fig.data) <= 3
    assert tuple(fig.layout.yaxis.range) == (0, 1)
    for tr in fig.data:
        ys = [y for y in tr.y if y is not None and np.isfinite(y)]
        assert all(0 <= y <= 1 for y in ys)
    band = fig.data[0]
    assert band.fill == "toself" and None in list(band.x)  # banda solo donde hay intervalo (tramos separados)
    assert not fig.layout.annotations


def _value_frame(n=3):
    from analysis.value import VALUE_COLUMNS

    rows = []
    for i in range(n):
        rows.append({c: np.nan for c in VALUE_COLUMNS} | {
            "market_key": f"ft.ou.{i}.5.over", "label": f"Más de {i}.5 goles", "family": "goles", "period": "FT",
            "prob": 0.6 - i * 0.1, "p05": 0.5 - i * 0.1, "p95": 0.7 - i * 0.1, "tier": "Media", "odd": 1.9, "house": "Rushbet",
            "implied": 0.52, "fair_market": 0.5, "edge": 0.1, "ev": 0.1, "ev_low": 0.05 - i * 0.1, "flag": "Valor posible",
            "approx": False, "niche": False})
    return pd.DataFrame(rows, columns=VALUE_COLUMNS)


def test_fig_model_vs_market_empty_and_populated():
    assert len(charts.fig_model_vs_market(pd.DataFrame(), "light").data) == 0
    fig = charts.fig_model_vs_market(_value_frame(3), "light")
    assert len(fig.data) == 2 and len(fig.data[0].x) == 3
    big = pd.concat([_value_frame(3)] * 10, ignore_index=True)
    assert len(charts.fig_model_vs_market(big, "light").data[0].x) == 20
    assert not fig.layout.annotations


def test_fig_calibration_empty_and_populated():
    assert len(charts.fig_calibration(pd.DataFrame(), "light").data) == 0
    bins = pd.DataFrame({"bin_low": [0.4, 0.6], "bin_high": [0.6, 0.8], "n": [10, 12], "expected": [0.5, 0.7], "observed": [0.4, 0.75]})
    fig = charts.fig_calibration(bins, "dark")
    assert len(fig.data) == 2 and tuple(fig.layout.yaxis.range) == (0, 1)


def test_market_bars_no_annotations_and_tier_series():
    sig = pd.DataFrame({"label": ["A", "B", "C"], "prob": [0.7, 0.6, 0.58], "p05": [0.6, 0.5, 0.4], "p95": [0.8, 0.7, 0.7],
                        "tier": ["Alta", "Media", "Media"], "family": ["goles"] * 3, "period": ["FT"] * 3})
    fig = charts.fig_market_bars(sig, "light")
    assert len(fig.data) == 2 and not fig.layout.annotations
    assert list(fig.layout.yaxis.ticktext) == ["A", "B", "C"]


def test_fig_ladder_isolated_intervals_are_whiskers():
    """Hándicap: solo las líneas .5 tienen intervalo; sin tramos contiguos se dibujan bigotes, no cajas."""
    rows = pd.DataFrame({"line": [-1.5, -1.0, -0.5, 0.0, 0.5], "prob": [0.2, 0.25, 0.4, 0.5, 0.6],
                         "p05": [0.15, np.nan, 0.33, np.nan, 0.52], "p95": [0.26, np.nan, 0.47, np.nan, 0.68]})
    fig = charts.fig_ladder(rows, None, "light", y_title="P(local cubre)")
    band = fig.data[0]
    assert band.fill in (None, "none") and band.error_y.array is not None and len(band.x) == 3
    assert len(fig.data) == 2


def test_wrap_splits_long_labels_in_two_lines():
    from ui import charts

    out = charts._wrap("2T: Tarjetas amarillas de Sevilla FC menos de 4.5", 20)
    lines = out.split("<br>")
    assert len(lines) == 2 and all(len(x) <= 20 for x in lines)
    assert charts._wrap("Más de 2.5 goles", 20) == "Más de 2.5 goles"


def test_compact_market_bars_use_wrapped_labels():
    import pandas as pd
    from ui import charts

    s = pd.DataFrame({"label": ["2T: Tarjetas amarillas de Sevilla FC menos de 4.5"], "prob": [0.8], "p05": [0.7], "p95": [0.9],
                      "tier": ["Alta"], "period": ["2T"]})
    wide = charts.fig_market_bars(s, "light")
    narrow = charts.fig_market_bars(s, "light", compact=True)
    assert "<br>" in narrow.layout.yaxis.ticktext[0] and "<br>" not in wide.layout.yaxis.ticktext[0]


def test_css_has_phone_breakpoint():
    from ui import components

    css = components.css("light")
    assert "@media (max-width: 760px)" in css and "grid-template-columns: repeat(2, minmax(0, 1fr)) !important" in css


def test_goal_minute_chart_leaves_out_goals_without_minute():
    import pandas as pd
    from ui import charts

    ev = pd.DataFrame({"match_id": [1, 1], "team_id": [131, 131], "is_goal": [1, 1], "minute": [None, 80.0]})
    fig = charts.fig_goal_minutes(ev, 131, "X")
    assert sum(fig.data[0].y) == 1 and fig.data[0].y[0] == 0
