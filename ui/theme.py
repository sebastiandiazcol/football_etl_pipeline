# ui/theme.py
"""Tokens de color por modo (claro / oscuro), layout base de Plotly y formateadores.

Las paletas categóricas se validaron con el validador CVD del skill dataviz:
claro local/visitante #2563EB/#EA580C; tiros #047857/#2563EB/#EA580C/#7C3AED;
oscuro local/visitante #3B82F6/#EA580C; tiros #059669/#3B82F6/#EA580C/#8B5CF6.
Los colores de nivel (Alta/Media/Baja) son de estado y van siempre con su etiqueta.
"""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import plotly.graph_objects as go

from analysis.text import plural  # noqa: F401 - reexportado para la UI

_TOKENS: Dict[str, dict] = {
    "light": {
        "bg": "#FAFAF9", "bg2": "#F4F4F5", "ink": "#1C1917", "ink2": "#57534E", "border": "#E7E5E4", "grid": "#ECEAE8",
        "home": "#2563EB", "away": "#EA580C", "neutral": "#A1A1AA", "outlier": "#DC2626",
        "badge_ink": "#FFFFFF",
        "tier": {"Alta": "#15803D", "Media": "#B45309", "Baja": "#71717A"},
        "shots": {"Gol": "#047857", "Atajado": "#2563EB", "Fallado": "#EA580C", "Poste": "#7C3AED", "Bloqueado": "#A1A1AA", "Otro": "#78716C"},
        "heat": "Blues",
    },
    "dark": {
        "bg": "#0F1115", "bg2": "#171A21", "ink": "#E7E5E4", "ink2": "#A8A29E", "border": "#2A2E37", "grid": "#23262E",
        "home": "#3B82F6", "away": "#EA580C", "neutral": "#71717A", "outlier": "#F87171",
        "badge_ink": "#0F1115",
        "tier": {"Alta": "#4ADE80", "Media": "#FBBF24", "Baja": "#A1A1AA"},
        "shots": {"Gol": "#059669", "Atajado": "#3B82F6", "Fallado": "#EA580C", "Poste": "#8B5CF6", "Bloqueado": "#71717A", "Otro": "#A8A29E"},
        "heat": "Blues",
    },
}

SHOT_SYMBOLS = {"Gol": "star", "Atajado": "circle", "Fallado": "x", "Poste": "diamond", "Bloqueado": "square", "Otro": "circle-open"}
TIER_SYMBOLS = {1: "circle", 2: "diamond", 3: "square", 4: "x"}

# Alias del modo claro (compatibilidad con código que importa constantes)
HOME = _TOKENS["light"]["home"]
AWAY = _TOKENS["light"]["away"]
OUTLIER = _TOKENS["light"]["outlier"]
NEUTRAL = _TOKENS["light"]["neutral"]
INK = _TOKENS["light"]["ink"]
MUTED = _TOKENS["light"]["ink2"]
GRID = _TOKENS["light"]["grid"]
TIER_COLORS = _TOKENS["light"]["tier"]
SHOT_COLORS = _TOKENS["light"]["shots"]

FONT_FAMILY = "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif"


def tokens(mode: Optional[str]) -> dict:
    """Tokens del modo pedido; cualquier valor desconocido devuelve el modo claro."""
    return _TOKENS.get(mode or "light", _TOKENS["light"])


def current_mode() -> str:
    """'light' o 'dark' según el tema activo de Streamlit; 'light' si no se puede saber."""
    try:
        import streamlit as st

        kind = getattr(getattr(st, "context", None), "theme", None)
        mode = getattr(kind, "type", None)
        return mode if mode in ("light", "dark") else "light"
    except Exception:
        return "light"


def base_layout(fig: go.Figure, height: int = 340, mode: Optional[str] = None) -> go.Figure:
    t = tokens(mode or current_mode())
    fig.update_layout(
        height=height,
        margin=dict(l=24, r=16, t=24, b=24),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT_FAMILY, size=12, color=t["ink"]),
        title=dict(font=dict(size=14, color=t["ink2"]), x=0, xanchor="left"),
        # Leyenda debajo del área de datos (dentro de Streamlit la posición "arriba" cae sobre los datos)
        legend=dict(orientation="h", yanchor="top", y=-0.18, xanchor="left", x=0,
                    font=dict(size=11, color=t["ink2"]), bgcolor="rgba(0,0,0,0)", itemsizing="constant"),
        hoverlabel=dict(bgcolor=t["bg2"], bordercolor=t["border"], font=dict(size=12, color=t["ink"], family=FONT_FAMILY)),
        hovermode="closest",
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor=t["border"], tickfont=dict(color=t["ink2"]), title_font=dict(color=t["ink2"]), automargin=True)
    fig.update_yaxes(gridcolor=t["grid"], gridwidth=1, zeroline=False, tickfont=dict(color=t["ink2"]), title_font=dict(color=t["ink2"]), automargin=True)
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
