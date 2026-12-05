# ui/page_parlays.py
"""Combinadas: presets con probabilidad conjunta exacta y constructor manual."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from analysis import parlays as pl
from ui import components, theme


def _count_probs(result) -> dict:
    mk = result.markets
    non_goal = mk[(mk["variant"] == "mezcla") & (~mk["market_key"].str.split(".").str[0].isin(pl.GOAL_PERIODS))]
    return dict(zip(non_goal["market_key"], non_goal["prob"]))


def _ticket_card(title: str, ticket: dict | None) -> None:
    st.markdown(f"**{title}**")
    if not ticket:
        st.caption("No hay suficientes señales de familias distintas para armarla.")
        return
    for leg in ticket["legs"]:
        st.markdown(f"- {leg['label']} ({leg['period']}) · {theme.fmt_pct(leg['prob'])} · {components.tier_badge(leg['tier'])}", unsafe_allow_html=True)
    exact_txt = "probabilidad conjunta exacta (misma matriz de marcadores)" if ticket["exact"] else "independencia asumida entre patas"
    st.write(f"Probabilidad conjunta **{theme.fmt_pct(ticket['prob'])}** · cuota justa **{theme.fmt_odd(ticket['prob'])}** · nivel {components.tier_badge(ticket['tier'])} · {exact_txt}", unsafe_allow_html=True)


def render_parlays(result) -> None:
    st.caption("Las patas de goles del mismo período se combinan con la distribución conjunta de marcadores, así Más de 2.5 y Ambos marcan "
               "no se multiplican como si fueran independientes. Las patas de tiros, córners, faltas o tarjetas sí asumen independencia y se avisa.")
    c1, c2 = st.columns(2)
    with c1:
        _ticket_card("Conservadora (2 patas, familias distintas)", result.parlays.get("conservadora"))
    with c2:
        _ticket_card("Equilibrada (3 patas, familias distintas)", result.parlays.get("equilibrada"))

    st.markdown("#### Constructor manual")
    mk = result.markets
    pool = mk[(mk["variant"] == "mezcla") & (mk["ranked"])].copy()
    if pool.empty:
        st.info("Sin mercados disponibles.")
        return
    pool["option"] = pool["label"] + " (" + pool["period"] + ") · " + pool["prob"].map(theme.fmt_pct)
    options = dict(zip(pool["option"], pool["market_key"]))
    chosen = st.multiselect("Elige 2 o más patas", list(options.keys()), key="parlay_legs")
    stake = st.number_input("Monto a apostar", min_value=1.0, value=10.0, step=5.0, key="parlay_stake")
    if len(chosen) < 2:
        st.caption("Selecciona al menos dos patas.")
        return
    keys = [options[c] for c in chosen]
    prob, exact = pl.joint_probability(keys, result.aux["mats"], _count_probs(result))
    tiers = pool.set_index("market_key").loc[keys, "tier"].tolist()
    worst = min(tiers, key=lambda t: pl.TIER_RANK.get(t, 0)) if tiers else "Baja"
    fair = (1.0 / prob) if prob > 0 else None
    st.write(f"Probabilidad conjunta **{theme.fmt_pct(prob)}** · cuota justa **{theme.fmt_odd(prob)}** · nivel {components.tier_badge(worst)} · "
             f"{'conjunta exacta' if exact else 'independencia asumida en al menos una pata'}", unsafe_allow_html=True)
    if fair:
        st.caption(f"A cuota justa, {stake:.2f} devolverían {stake * fair:.2f}. Una casa pagará menos: compara con su cuota en 'Exportar'.")
