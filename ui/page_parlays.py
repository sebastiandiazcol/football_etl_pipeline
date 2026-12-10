# ui/page_parlays.py
"""Combinadas: presets con probabilidad conjunta exacta y constructor manual."""
from __future__ import annotations

import streamlit as st

from analysis import parlays as pl
from ui import components, theme

HELP = (
    "Las patas de goles del mismo período se combinan con la distribución conjunta de marcadores, así 'Más de 2.5' y "
    "'Ambos marcan' no se multiplican como si fueran independientes. Las patas de tiros, córners, faltas o tarjetas sí "
    "asumen independencia y se avisa."
)


def _count_probs(result) -> dict:
    mk = result.markets
    non_goal = mk[(mk["variant"] == "mezcla") & (~mk["market_key"].str.split(".").str[0].isin(pl.GOAL_PERIODS))]
    return dict(zip(non_goal["market_key"], non_goal["prob"]))


def _ticket_card(title: str, ticket: dict | None, mode: str) -> None:
    with st.container(border=True):
        st.markdown(f"**{title}**")
        if not ticket:
            st.caption("No hay suficientes señales de familias distintas para armarla.")
            return
        for leg in ticket["legs"]:
            st.markdown(f"- {components.esc(leg['label'])} ({components.esc(leg['period'])}) · {theme.fmt_pct(leg['prob'])} · {components.tier_badge(leg['tier'], mode)}", unsafe_allow_html=True)
        exact_txt = "conjunta exacta" if ticket["exact"] else "independencia asumida entre patas"
        st.markdown(
            f"<div class='tile' style='margin-top:8px'><div class='label'>Probabilidad conjunta</div><div class='value'>{theme.fmt_pct(ticket['prob'])}</div>"
            f"<div class='sub'>cuota justa {theme.fmt_odd(ticket['prob'])} · nivel {components.tier_badge(ticket['tier'], mode)} · {exact_txt}</div></div>",
            unsafe_allow_html=True,
        )


def render_parlays(result) -> None:
    mode = theme.current_mode()
    components.section("Combinadas sugeridas", help=HELP)
    with components.pair("tickets"):
        c1, c2 = st.columns(2)
    with c1:
        _ticket_card("Conservadora · 2 patas de familias distintas", result.parlays.get("conservadora"), mode)
    with c2:
        _ticket_card("Equilibrada · 3 patas de familias distintas", result.parlays.get("equilibrada"), mode)

    components.section("Arma la tuya", help="Elige dos o más mercados del ranking. La probabilidad conjunta se calcula con la misma lógica que arriba.")
    mk = result.markets
    pool = mk[(mk["variant"] == "mezcla") & (mk["ranked"])].copy()
    if pool.empty:
        st.info("Sin mercados disponibles.")
        return
    pool["option"] = pool["label"] + " (" + pool["period"] + ") · " + pool["prob"].map(theme.fmt_pct)
    options = dict(zip(pool["option"], pool["market_key"]))
    chosen = st.multiselect("Patas", list(options.keys()), key="parlay_legs", placeholder="Elige 2 o más mercados")
    stake = st.number_input("Monto a apostar", min_value=1.0, value=10.0, step=5.0, key="parlay_stake")
    if len(chosen) < 2:
        st.caption("Selecciona al menos dos patas.")
        return
    keys = [options[c] for c in chosen]
    prob, exact = pl.joint_probability(keys, result.aux["mats"], _count_probs(result))
    tiers = pool.set_index("market_key").loc[keys, "tier"].tolist()
    worst = min(tiers, key=lambda tier: pl.TIER_RANK.get(tier, 0)) if tiers else "Baja"
    fair = (1.0 / prob) if prob > 0 else None
    st.markdown(
        f"<div class='tile hero'><div class='label'>Tu combinada</div><div class='value'>{theme.fmt_pct(prob)}</div>"
        f"<div class='sub'>cuota justa {theme.fmt_odd(prob)} · nivel {components.tier_badge(worst, mode)} · "
        f"{'conjunta exacta' if exact else 'independencia asumida en al menos una pata'}"
        + (f" · a cuota justa, {stake:.2f} devolverían {stake * fair:.2f}" if fair else "") + "</div></div>",
        unsafe_allow_html=True,
    )
