# ui/theme.py
"""Paleta, layout base de Plotly y formateadores. Sin Streamlit."""
from __future__ import annotations

import numpy as np
import plotly.graph_objects as go

HOME = "#2563EB"
AWAY = "#EA580C"
OUTLIER = "#DC2626"
NEUTRAL = "#94A3B8"
INK = "#0F172A"
MUTED = "#64748B"
GRID = "#E2E8F0"
TIER_COLORS = {"Alta": "#15803D", "Media": "#CA8A04", "Baja": "#94A3B8"}
SHOT_COLORS = {"Gol": "#15803D", "Atajado": "#2563EB", "Bloqueado": "#94A3B8", "Fallado": "#DC2626", "Poste": "#CA8A04", "Otro": "#64748B"}
TIER_SYMBOLS = {1: "circle", 2: "diamond", 3: "square", 4: "x"}


def base_layout(fig: go.Figure, height: int = 340) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=20, r=20, t=44, b=20),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, system-ui, sans-serif", size=12, color=INK),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(size=11)),
        hoverlabel=dict(bgcolor="white", font_size=12),
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor=GRID)
    fig.update_yaxes(gridcolor=GRID, zeroline=False)
    return fig


def _is_nan(x) -> bool:
    try:
        return x is None or (isinstance(x, float) and not np.isfinite(x))
    except TypeError:
        return True


def fmt_pct(p) -> str:
    if _is_nan(p):
        return "—"
    return f"{float(p) * 100:.1f}%"


def fmt_odd(p) -> str:
    if _is_nan(p) or float(p) <= 0:
        return "—"
    return f"{min(1.0 / float(p), 100.0):.2f}"


def fmt_num(x, nd: int = 2) -> str:
    if _is_nan(x):
        return "—"
    return f"{float(x):.{nd}f}"


def fmt_band(p05, p95) -> str:
    if _is_nan(p05) or _is_nan(p95):
        return "—"
    return f"{fmt_pct(p05)} a {fmt_pct(p95)}"
