# ui/page_home.py
"""Pantalla de inicio: un botón por deporte."""
from __future__ import annotations

from typing import Optional

import streamlit as st

SPORT_BUTTONS = (
    ("futbol", "Fútbol", ":material/sports_soccer:", "Cartelera mundial, modelo de goles, cuotas y paquete IA."),
    ("nba", "Baloncesto", ":material/sports_basketball:", "NBA: partidos del día, bajas y datos de los equipos."),
    ("nhl", "Hockey", ":material/sports_hockey:", "NHL: partidos del día, bajas y datos de los equipos."),
)


def render_home() -> Optional[str]:
    """Dibuja los tres botones y devuelve el deporte elegido en este rerun (o None)."""
    st.markdown("<div class='fx-head'><h2>¿Qué deporte quieres analizar?</h2>"
                "<p>Elige uno para ver los partidos del día.</p></div>", unsafe_allow_html=True)
    chosen = None
    cols = st.columns(len(SPORT_BUTTONS))
    for col, (key, label, icon, help_text) in zip(cols, SPORT_BUTTONS):
        with col:
            if st.button(label, key=f"home_{key}", icon=icon, width="stretch", type="primary", help=help_text):
                chosen = key
            st.caption(help_text)
    return chosen
