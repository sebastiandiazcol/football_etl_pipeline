# ui/components.py
"""Componentes Streamlit reutilizables: tiles honestos, badges de nivel, tablas con nombres."""
from __future__ import annotations

import re
from typing import Dict, List, Optional

import pandas as pd
import streamlit as st

from ui import theme

_ID_PATTERN = re.compile(r"(_id$|^id$|^date_key$)")

CSS = """
<style>
.block-container { padding-top: 1.2rem; padding-bottom: 3rem; }
.kpi-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin: 8px 0 18px 0; }
.kpi-card { background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 10px; padding: 12px 14px; border-top: 3px solid var(--accent, #94A3B8); }
.kpi-label { font-size: 0.72rem; font-weight: 700; text-transform: uppercase; color: #64748B; letter-spacing: 0.05em; margin-bottom: 4px; }
.kpi-value { font-size: 1.45rem; font-weight: 800; color: #0F172A; line-height: 1.1; }
.kpi-value.empty { font-size: 0.95rem; font-weight: 600; color: #94A3B8; }
.kpi-sub { font-size: 0.8rem; color: #475569; margin-top: 4px; }
.tier { display: inline-block; padding: 2px 8px; border-radius: 6px; font-size: 0.72rem; font-weight: 700; color: white; }
.match-card { background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 12px; padding: 16px 20px; margin: 10px 0 18px 0; }
.team-title { font-size: 1.35rem; font-weight: 800; color: #0F172A; }
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def kpi_tile(label: str, value: Optional[str], sub: str = "", accent: str = theme.NEUTRAL) -> str:
    """Devuelve el HTML de un tile. `value=None` → 'Sin datos suficientes' (nunca un valor inventado)."""
    if value is None:
        return (f"<div class='kpi-card' style='--accent:{theme.NEUTRAL}'><div class='kpi-label'>{label}</div>"
                f"<div class='kpi-value empty'>Sin datos suficientes</div><div class='kpi-sub'>{sub}</div></div>")
    return (f"<div class='kpi-card' style='--accent:{accent}'><div class='kpi-label'>{label}</div>"
            f"<div class='kpi-value'>{value}</div><div class='kpi-sub'>{sub}</div></div>")


def kpi_grid(tiles: List[str]) -> None:
    st.markdown("<div class='kpi-grid'>" + "".join(tiles) + "</div>", unsafe_allow_html=True)


def tier_badge(tier: Optional[str]) -> str:
    tier = tier if tier in theme.TIER_COLORS else "—"
    color = theme.TIER_COLORS.get(tier, theme.NEUTRAL)
    return f"<span class='tier' style='background:{color}'>{tier}</span>"


def names_table(df: pd.DataFrame, columns: Optional[Dict[str, str]] = None, height: Optional[int] = None) -> None:
    """Muestra un DataFrame ocultando columnas de IDs y renombrando las que se indiquen."""
    if df is None or df.empty:
        st.info("Sin datos para mostrar.")
        return
    view = df[[c for c in df.columns if not _ID_PATTERN.search(str(c)) and not str(c).startswith("_")]].copy()
    if columns:
        view = view[[c for c in columns if c in view.columns]].rename(columns=columns)
    for col in view.columns:
        if view[col].dtype == object and view[col].map(lambda v: isinstance(v, (list, tuple, set))).any():
            view[col] = view[col].map(lambda v: "; ".join(map(str, v)) if isinstance(v, (list, tuple, set)) else v)
    kwargs = {"height": int(height)} if height else {}
    st.dataframe(view, hide_index=True, width="stretch", **kwargs)


def warning_list(warnings: List[str]) -> None:
    if not warnings:
        return
    st.warning("**Advertencias de la muestra**\n\n" + "\n".join(f"- {w}" for w in warnings))


def section_note(text: str) -> None:
    st.caption(text)
