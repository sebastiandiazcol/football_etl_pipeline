# ui/page_form.py
"""Rendimiento: timelines por equipo, minuto de goles, distribuciones, radar y atípicos detectados."""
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
TIMELINE_HELP = (
    "Arriba, goles: a favor hacia arriba y en contra hacia abajo; la línea es la media móvil de 3 partidos ponderada "
    "por el peso de contexto. Abajo, xG a favor y en contra del mismo partido. Partido atípico (roja temprana, "
    "goleada, tiempo extra o competición menor): su nombre en el eje va en rojo y sus barras llevan borde rojo. "
    "'@' delante del rival: se jugó de visita. El detalle de cada partido aparece al pasar el cursor."
)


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
            vh, va = vh + 1.0, va + 1.0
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
    mode = theme.current_mode()
    t = theme.tokens(mode)
    components.section(f"{result.home.name}: goles y xG por partido", help=TIMELINE_HELP)
    components.plot(charts.fig_timeline(result.home.sample, result.home.name, t["home"], mode))
    components.section(f"{result.away.name}: goles y xG por partido", help=TIMELINE_HELP)
    components.plot(charts.fig_timeline(result.away.sample, result.away.name, t["away"], mode))

    components.section("Minuto de los goles", help="Goles marcados y recibidos por tramo de 15 minutos en los partidos de la muestra.")
    with components.pair("minutes"):
        c_m1, c_m2 = st.columns(2)
    with c_m1:
        st.caption(result.home.name)
        components.plot(charts.fig_goal_minutes(result.events, result.home.team_id, result.home.name,
                                                match_ids=result.home.sample["match_id"].tolist(), color=t["home"], mode=mode))
    with c_m2:
        st.caption(result.away.name)
        components.plot(charts.fig_goal_minutes(result.events, result.away.team_id, result.away.name,
                                                match_ids=result.away.sample["match_id"].tolist(), color=t["away"], mode=mode))

    components.section("Distribución por partido", help="Cada punto es un partido. Caja: cuartiles. Círculo rojo hueco: valor o partido atípico.")
    components.plot(charts.fig_distributions(result.home.sample, result.away.sample, result.home.name, result.away.name, mode))

    # El radar necesita poco ancho; la tabla de atípicos tiene muchas columnas y va a todo el ancho debajo.
    with components.pair("profile"):
        c1, c2 = st.columns([1, 1])
    with c1:
        components.section("Perfil comparado", help="Escala 0 a 100 relativa entre los dos equipos: 100 es el mejor de los dos en ese eje.")
        hs, as_ = radar_stats(result.home.sample, result.away.sample)
        components.plot(charts.fig_radar(hs, as_, result.home.name, result.away.name, mode))
    with c2:
        components.section("Cómo leer el perfil")
        st.markdown("Cada eje va de 0 a 100 y compara solo a estos dos equipos: 100 es el mejor de los dos en ese aspecto "
                    "y 0 el peor. Defensa y disciplina están invertidas (menos goles en contra y menos faltas puntúan más). "
                    "No mide nivel absoluto frente a la liga.")
    components.section("Partidos atípicos detectados",
                       help=f"Modo actual: {result.settings.outlier_mode}. Marcar: pesan 1.0. Atenuar: 0.3. Excluir: 0. Siempre se señalan en rojo en los gráficos.")
    for name, table in ((result.home.name, result.outliers_home), (result.away.name, result.outliers_away)):
        st.caption(name)
        if table.empty:
            st.caption("Sin partidos atípicos.")
        else:
            components.names_table(table)
