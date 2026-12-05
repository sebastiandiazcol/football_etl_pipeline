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


def test_timeline_marks_outliers():
    fig = charts.fig_timeline(_sample(), "Equipo", theme.HOME)
    assert isinstance(fig, go.Figure) and len(fig.data) >= 4
    outl = [t for t in fig.data if getattr(t, "name", "") == "Atípico"]
    assert outl and len(outl[0].x) == 1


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
