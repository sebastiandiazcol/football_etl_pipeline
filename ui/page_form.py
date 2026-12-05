# ui/page_form.py
"""Rendimiento: timelines por equipo, distribuciones, radar y atípicos detectados."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from analysis.models import weighted_mean
from ui import charts, components, theme

RADAR_AXES = [
    ("Ataque (xG a favor)", "xg_for", False),
    ("Finalización (goles − xG)", "_finish", False),
    ("Defensa (menos goles en contra)", "goals_against", True),
    ("Tiros a puerta", "shots_on_target_for", False),
    ("Córners", "corners_for", False),
    ("Disciplina (menos faltas)", "fouls_for", True),
    ("Posesión", "possession_for", False),
]


def _team_means(sample: pd.DataFrame) -> dict:
    w = sample.get("w", pd.Series(1.0, index=sample.index))
    wc = sample.get("w_counts", w)
    out = {}
    for _label, col, _inv in RADAR_AXES:
        if col == "_finish":
            gf = weighted_mean(sample["goals_for"], w)
            xg = weighted_mean(sample["xg_for"], w) if "xg_for" in sample.columns else np.nan
            out[col] = (gf - xg) if np.isfinite(xg) else np.nan
        elif col in sample.columns:
            out[col] = weighted_mean(sample[col], wc if col in ("shots_on_target_for", "corners_for", "fouls_for", "possession_for") else w)
        else:
            out[col] = np.nan
    return out


def radar_stats(home: pd.DataFrame, away: pd.DataFrame) -> tuple:
    """Escala 0–100 relativa entre ambos equipos (100 = el mejor de los dos en ese eje)."""
    h, a = _team_means(home), _team_means(away)
    hs, as_ = {}, {}
    for label, col, invert in RADAR_AXES:
        vh, va = h.get(col, np.nan), a.get(col, np.nan)
        if not (np.isfinite(vh) and np.isfinite(va)):
            hs[label], as_[label] = 0.0, 0.0
            continue
        if col == "_finish":
            vh, va = vh + 1.0, va + 1.0  # desplazar para que no haya negativos
        if invert:
            lo = min(vh, va)
            hs[label] = 100.0 * lo / vh if vh > 0 else 100.0
            as_[label] = 100.0 * lo / va if va > 0 else 100.0
        else:
            hi = max(vh, va)
            hs[label] = 100.0 * vh / hi if hi > 0 else 0.0
            as_[label] = 100.0 * va / hi if hi > 0 else 0.0
    return hs, as_


def render_form(result) -> None:
    st.caption(f"Modo de atípicos actual: **{result.settings.outlier_mode}**. Los partidos atípicos siempre se marcan en rojo; según el modo pesan 1.0 (marcar), 0.3 (atenuar) o 0 (excluir).")
    st.plotly_chart(charts.fig_timeline(result.home.sample, result.home.name, theme.HOME), width="stretch")
    st.plotly_chart(charts.fig_timeline(result.away.sample, result.away.name, theme.AWAY), width="stretch")

    st.markdown("#### Minuto de los goles")
    c_m1, c_m2 = st.columns(2)
    with c_m1:
        st.plotly_chart(charts.fig_goal_minutes(result.events, result.home.team_id, result.home.name,
                                                match_ids=result.home.sample["match_id"].tolist()), width="stretch")
    with c_m2:
        st.plotly_chart(charts.fig_goal_minutes(result.events, result.away.team_id, result.away.name,
                                                match_ids=result.away.sample["match_id"].tolist()), width="stretch")

    st.markdown("#### Distribución de métricas por partido")
    st.plotly_chart(charts.fig_distributions(result.home.sample, result.away.sample, result.home.name, result.away.name), width="stretch")

    c1, c2 = st.columns([1, 1])
    with c1:
        hs, as_ = radar_stats(result.home.sample, result.away.sample)
        st.plotly_chart(charts.fig_radar(hs, as_, result.home.name, result.away.name), width="stretch")
    with c2:
        st.markdown("#### Partidos atípicos detectados")
        for name, table in ((result.home.name, result.outliers_home), (result.away.name, result.outliers_away)):
            st.markdown(f"**{name}**")
            if table.empty:
                st.caption("Sin partidos atípicos.")
            else:
                components.names_table(table)
