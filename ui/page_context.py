# ui/page_context.py
"""Contexto: bajas y alineación probable, árbitro, rivales y su fuerza, descanso."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from ui import charts, components, theme


def _lineup_block(block: dict) -> None:
    st.markdown(f"**{block.get('name', '')}**")
    if block.get("starting"):
        tag = "probable" if block.get("is_probable") else "confirmada"
        st.caption(f"Alineación {tag} ({block.get('formation') or 'sin formación'}): " + ", ".join(block["starting"]))
    for title, rows in (("Bajas", block.get("missing", [])), ("Dudas", block.get("doubtful", []))):
        st.markdown(f"*{title}*")
        if not rows:
            st.caption("Ninguna reportada.")
        else:
            df = pd.DataFrame(rows).rename(columns={"name": "Jugador", "position": "Posición", "reason": "Motivo", "expected_return": "Retorno esperado"})
            components.names_table(df[["Jugador", "Posición", "Motivo", "Retorno esperado"]].fillna("—"))


def _rivals_table(sample: pd.DataFrame, strengths: pd.DataFrame) -> pd.DataFrame:
    st_map = strengths.set_index("team_id")["gd_pg"] if strengths is not None and not strengths.empty else pd.Series(dtype=float)
    s = sample.sort_values("match_date", na_position="last")
    dates = pd.to_datetime(s["match_date"], errors="coerce")
    return pd.DataFrame(
        {
            "Fecha": dates.dt.strftime("%Y-%m-%d").fillna("sin fecha"),
            "Rival": s["opponent_name"],
            "Competición": s["competition_short"],
            "Sede": np.where(s["is_home"].astype(int) == 1, "Local", "Visitante"),
            "Resultado": s["goals_for"].astype(int).astype(str) + " - " + s["goals_against"].astype(int).astype(str),
            "Fuerza del rival": pd.to_numeric(s["opponent_id"], errors="coerce").map(st_map).map(lambda v: theme.fmt_num(v)),
            "Descanso (días)": pd.to_numeric(s.get("rest_days", np.nan), errors="coerce").map(lambda v: "—" if pd.isna(v) else str(int(v))),
            "Peso": s.get("w", pd.Series(np.nan, index=s.index)).map(lambda v: theme.fmt_num(v)),
            "Atípico": s.get("flag_reasons", "").replace("", "—"),
        }
    )


def render_context(result) -> None:
    st.markdown("#### Bajas, dudas y alineación probable")
    info = result.match_info
    if not info or not info.get("has_lineups"):
        st.info("La API no trae todavía bajas ni alineación para este partido. Suele aparecer entre 1 y 3 días antes en ligas grandes.")
    else:
        c1, c2 = st.columns(2)
        with c1:
            _lineup_block(info["home"])
        with c2:
            _lineup_block(info["away"])

    st.markdown("#### Árbitro")
    ref = (info or {}).get("referee")
    if not ref:
        st.caption("Sin árbitro asignado en la API.")
    elif result.referee_history:
        h = result.referee_history
        st.write(f"**{ref}** · en la base: {h['matches_refereed']} partidos, {theme.fmt_num(h['avg_yellow_cards'])} amarillas y {theme.fmt_num(h['avg_red_cards'])} rojas por equipo y partido.")
    else:
        st.write(f"**{ref}** · sin historial en la base todavía.")

    st.markdown("#### Rivales y su fuerza")
    if result.strength_used:
        st.caption(f"Ajuste por fuerza del rival aplicado al modelo titular (cobertura {result.strength_coverage:.0%}).")
    elif result.settings.adjust_strength:
        st.caption(f"Ajuste por fuerza del rival NO aplicado: cobertura {result.strength_coverage:.0%}, se exige 70%.")
    else:
        st.caption("Ajuste por fuerza del rival desactivado en la barra lateral.")
    st.plotly_chart(charts.fig_opponent_scatter(result.home.sample, result.away.sample, result.strengths, result.home.name, result.away.name), width="stretch")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(f"**{result.home.name}**")
        components.names_table(_rivals_table(result.home.sample, result.strengths))
    with c2:
        st.markdown(f"**{result.away.name}**")
        components.names_table(_rivals_table(result.away.sample, result.strengths))

    st.markdown("#### Descanso")
    if result.days_to_fixture:
        parts = [f"{n}: {d} días desde su último partido" for n, d in result.days_to_fixture.items() if d is not None]
        if parts:
            st.caption(" · ".join(parts))
    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(charts.fig_rest_days(result.home.sample, result.home.name, theme.HOME), width="stretch")
    with c2:
        st.plotly_chart(charts.fig_rest_days(result.away.sample, result.away.name, theme.AWAY), width="stretch")
