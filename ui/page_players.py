# ui/page_players.py
"""Jugadores: tasas por 90 minutos, props, disponibilidad, mapa de tiros y rendimiento vs xG."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from analysis import player_discipline as pdis
from analysis.players import MIN_APPS_FOR_PROPS
from ui import charts, components, theme

PROP_COLUMNS = {
    "player_name": "Jugador", "team_name": "Equipo", "position": "Pos.", "apps": "PJ", "starts": "Titular", "minutes": "Min",
    "total_shots_p90": "Remates/90", "shots_on_target_p90": "Tiros a puerta/90", "goals_p90": "Goles/90", "xg_p90": "xG/90",
    "key_passes_p90": "Pases clave/90", "fouls_committed_p90": "Faltas/90", "yellow_cards_p90": "Amarillas/90",
    "P(≥1 remate)": "P(≥1 remate)", "P(≥2 remates)": "P(≥2 remates)", "P(≥3 remates)": "P(≥3 remates)",
    "P(≥1 tiro a puerta)": "P(≥1 tiro a puerta)", "P(≥2 tiros a puerta)": "P(≥2 tiros a puerta)", "P(gol)": "P(gol)",
    "P(≥1 falta)": "P(≥1 falta)", "P(≥2 faltas)": "P(≥2 faltas)", "P(amarilla)": "P(amarilla)",
    "P(≥1 falta recibida)": "P(≥1 falta recibida)", "P(≥2 faltas recibidas)": "P(≥2 faltas recibidas)",
    pdis.MODEL_COLUMN: pdis.MODEL_COLUMN, "Estado": "Estado",
}
HELP = (
    "Tasas cada 90 minutos ponderadas por recencia. Gol y faltas cometidas: Poisson con los minutos esperados del jugador en "
    f"sus últimas apariciones. Remates y tiros a puerta: promedio sobre los minutos que suele jugar en su papel de hoy. Con menos de {MIN_APPS_FOR_PROPS} partidos en la muestra no se da probabilidad. Las bajas "
    "reportadas por la API quedan como 'No disponible'. " + pdis.MODEL_LEGEND
)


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
    for k in (1, 2, 3):
        out[f"P(≥{k} {'remate' if k == 1 else 'remates'})"] = out[f"p_shot_{k}"].map(theme.fmt_pct)
    out["P(≥1 tiro a puerta)"] = out["p_sot_1"].map(theme.fmt_pct)
    out["P(≥2 tiros a puerta)"] = out["p_sot_2"].map(theme.fmt_pct)
    out["P(gol)"] = out["p_goal"].map(theme.fmt_pct)
    out["P(≥1 falta)"] = out["p_foul_1"].map(theme.fmt_pct)
    out["P(≥2 faltas)"] = out["p_foul_2"].map(theme.fmt_pct)
    out["P(amarilla)"] = out["p_card"].map(theme.fmt_pct)
    for k, name in ((1, "P(≥1 falta recibida)"), (2, "P(≥2 faltas recibidas)")):
        out[name] = out[f"p_fouled_{k}"].map(theme.fmt_pct) if f"p_fouled_{k}" in out.columns else "—"
    out[pdis.MODEL_COLUMN] = [pdis.model_text(r) for r in p.itertuples(index=False)]
    out["Estado"] = [_status(r) for r in p.itertuples(index=False)]
    return out


def render_players(result) -> None:
    mode = theme.current_mode()
    t = theme.tokens(mode)
    p = result.players
    if p is None or p.empty:
        st.info("Sin datos de jugadores en la muestra.")
        return
    components.section("Tasas por 90 minutos y props", help=HELP)
    team = st.segmented_control("Equipo", ["Ambos", result.home.name, result.away.name], default="Ambos", key="pl_team")
    view = p if team in (None, "Ambos") else p[p["team_name"] == team]
    components.names_table(_format_players(view), PROP_COLUMNS, height=420)

    with components.pair("players"):
        c1, c2 = st.columns(2)
    with c1:
        components.section(f"{result.home.name}: quién remata", help="Top 8 por tiros a puerta cada 90 minutos (mínimo 2 apariciones).")
        components.plot(charts.fig_player_rates(p, result.home.name, t["home"], mode))
        components.section(f"{result.home.name}: goles frente a xG", help="Goles reales contra xG acumulado en la muestra: quién sobre o sub rinde.")
        components.plot(charts.fig_player_goals_xg(p, result.home.name, t["home"], mode))
    with c2:
        components.section(f"{result.away.name}: quién remata", help="Top 8 por tiros a puerta cada 90 minutos (mínimo 2 apariciones).")
        components.plot(charts.fig_player_rates(p, result.away.name, t["away"], mode))
        components.section(f"{result.away.name}: goles frente a xG", help="Goles reales contra xG acumulado en la muestra: quién sobre o sub rinde.")
        components.plot(charts.fig_player_goals_xg(p, result.away.name, t["away"], mode))

    components.section("Mapa de tiros", help="Media cancha de ataque. Tamaño = xG. Símbolo y color = resultado del tiro: estrella gol, círculo atajado, equis fallado, rombo poste, cuadrado bloqueado.")
    shots = result.shots
    if shots is None or shots.empty:
        st.caption("Sin tiros con coordenadas en la muestra.")
        return
    c3, c4 = st.columns(2)
    with c3:
        team_shot = st.segmented_control("Equipo", [result.home.name, result.away.name], default=result.home.name, key="shot_team") or result.home.name
    sub = shots[shots["team_name"] == team_shot]
    with c4:
        players = ["Todos"] + sorted(sub["player_name"].dropna().unique().tolist())
        player = st.selectbox("Jugador", players, key="shot_player")
    if player != "Todos":
        sub = sub[sub["player_name"] == player]
    components.plot(charts.fig_shot_map(sub, mode))
    st.caption(f"{theme.plural(len(sub), 'tiro', 'tiros')} · goles {int(sub['is_goal'].sum()) if 'is_goal' in sub.columns else '—'} · xG total {theme.fmt_num(pd.to_numeric(sub['xg'], errors='coerce').sum())}")
