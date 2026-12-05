# ui/page_players.py
"""Jugadores: tasas por 90 minutos, props, disponibilidad, mapa de tiros y rendimiento vs xG."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ui import charts, components, theme

PROP_COLUMNS = {
    "player_name": "Jugador", "team_name": "Equipo", "position": "Pos.", "apps": "PJ", "starts": "Titular", "minutes": "Min",
    "total_shots_p90": "Remates/90", "shots_on_target_p90": "Tiros a puerta/90", "goals_p90": "Goles/90", "xg_p90": "xG/90",
    "key_passes_p90": "Pases clave/90", "fouls_committed_p90": "Faltas/90", "yellow_cards_p90": "Amarillas/90",
    "P(≥1 tiro a puerta)": "P(≥1 tiro a puerta)", "P(≥2 tiros a puerta)": "P(≥2 tiros a puerta)", "P(gol)": "P(gol)",
    "P(≥1 falta)": "P(≥1 falta)", "P(≥2 faltas)": "P(≥2 faltas)", "P(amarilla)": "P(amarilla)", "Estado": "Estado",
}


def _status(r) -> str:
    if not r.available:
        return "No disponible (baja)"
    if r.probable_starter:
        return "Probable titular"
    if r.recent_absent:
        return "Ausente en los últimos 2"
    return "Disponible"


def _format_players(p: pd.DataFrame) -> pd.DataFrame:
    out = p.copy()
    for col in [c for c in out.columns if c.endswith("_p90")]:
        out[col] = out[col].map(lambda v: theme.fmt_num(v))
    out["P(≥1 tiro a puerta)"] = out["p_sot_1"].map(theme.fmt_pct)
    out["P(≥2 tiros a puerta)"] = out["p_sot_2"].map(theme.fmt_pct)
    out["P(gol)"] = out["p_goal"].map(theme.fmt_pct)
    out["P(≥1 falta)"] = out["p_foul_1"].map(theme.fmt_pct)
    out["P(≥2 faltas)"] = out["p_foul_2"].map(theme.fmt_pct)
    out["P(amarilla)"] = out["p_card"].map(theme.fmt_pct)
    out["Estado"] = [_status(r) for r in p.itertuples(index=False)]
    return out


def _bar_top(p: pd.DataFrame, team_name: str, color: str) -> go.Figure:
    sub = p[(p["team_name"] == team_name) & (p["apps"] >= 2)].sort_values("shots_on_target_p90", ascending=False).head(8)
    fig = go.Figure()
    fig.add_bar(x=sub["player_name"], y=sub["shots_on_target_p90"], name="Tiros a puerta / 90", marker_color=color)
    fig.add_bar(x=sub["player_name"], y=sub["total_shots_p90"], name="Remates / 90", marker_color=theme.NEUTRAL, opacity=0.7)
    fig.update_layout(barmode="group", title=f"{team_name}: top 8 por tiros a puerta cada 90 minutos")
    return theme.base_layout(fig, 320)


def _bar_goals_xg(p: pd.DataFrame, team_name: str, color: str) -> go.Figure:
    sub = p[(p["team_name"] == team_name) & (p["apps"] >= 2)].copy()
    sub["goals_total"] = sub["goals_p90"] * sub["minutes"] / 90.0
    sub["xg_total"] = sub["xg_p90"] * sub["minutes"] / 90.0
    sub = sub.sort_values("xg_total", ascending=False).head(8)
    fig = go.Figure()
    fig.add_bar(x=sub["player_name"], y=sub["goals_total"], name="Goles", marker_color=color)
    fig.add_bar(x=sub["player_name"], y=sub["xg_total"], name="xG acumulado", marker_color=theme.NEUTRAL, opacity=0.7)
    fig.update_layout(barmode="group", title=f"{team_name}: goles vs xG en la muestra (quién sobre o sub rinde)")
    return theme.base_layout(fig, 320)


def render_players(result) -> None:
    p = result.players
    if p is None or p.empty:
        st.info("Sin datos de jugadores en la muestra.")
        return
    st.caption("Tasas cada 90 minutos ponderadas por recencia. Props con Poisson usando los minutos esperados del jugador. "
               "Se exigen al menos 2 apariciones. Las bajas reportadas por la API quedan como 'No disponible'.")
    team = st.selectbox("Equipo", ["Ambos", result.home.name, result.away.name], key="pl_team")
    view = p if team == "Ambos" else p[p["team_name"] == team]
    components.names_table(_format_players(view), PROP_COLUMNS, height=420)

    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(_bar_top(p, result.home.name, theme.HOME), width="stretch")
        st.plotly_chart(_bar_goals_xg(p, result.home.name, theme.HOME), width="stretch")
    with c2:
        st.plotly_chart(_bar_top(p, result.away.name, theme.AWAY), width="stretch")
        st.plotly_chart(_bar_goals_xg(p, result.away.name, theme.AWAY), width="stretch")

    st.markdown("#### Mapa de tiros")
    shots = result.shots
    if shots is None or shots.empty:
        st.caption("Sin tiros con coordenadas en la muestra.")
        return
    c3, c4 = st.columns(2)
    with c3:
        team_shot = st.selectbox("Equipo", [result.home.name, result.away.name], key="shot_team")
    sub = shots[shots["team_name"] == team_shot]
    with c4:
        players = ["Todos"] + sorted(sub["player_name"].dropna().unique().tolist())
        player = st.selectbox("Jugador", players, key="shot_player")
    if player != "Todos":
        sub = sub[sub["player_name"] == player]
    st.plotly_chart(charts.fig_shot_map(sub), width="stretch")
    st.caption(f"{len(sub)} tiros · goles {int(sub['is_goal'].sum()) if 'is_goal' in sub.columns else '—'} · xG total {theme.fmt_num(pd.to_numeric(sub['xg'], errors='coerce').sum())}")
