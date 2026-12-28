# ui/page_parlays.py
"""Combinadas: sugeridas y constructor manual, con la probabilidad de que todas las patas se cumplan juntas."""
from __future__ import annotations

import streamlit as st

from analysis import parlays as pl
from ui import components, theme

HELP = (
    "Las patas de un mismo partido no son independientes: si un equipo remata mucho, sus jugadores también. Las de goles del "
    "mismo período se leen de la tabla de marcadores; las demás, de 20.000 partidos simulados. Si una pata no está en "
    "la simulación se multiplica y se avisa. En las de jugador se supone que juega."
)
HOW = {"exacta": "conjunta exacta", "vueltas": "leída de 20.000 partidos simulados",
       "multiplicada": "multiplicada: alguna pata no está en la simulación"}


def _pool(result):
    """Patas para armar: los mercados del ranking y los de jugador (que no entran al ranking de señales)."""
    mk = result.markets
    return mk[(mk["variant"] == "mezcla") & (mk["ranked"].eq(True) | mk["market_key"].str.startswith("player."))].copy()


def _ticket_card(title: str, ticket: dict | None, mode: str) -> None:
    with st.container(border=True):
        st.markdown(f"**{title}**")
        if not ticket:
            st.caption("No hay suficientes señales de familias distintas para armarla.")
            return
        for leg in ticket["legs"]:
            st.markdown(f"- {components.esc(leg['label'])} ({components.esc(leg['period'])}) · {theme.fmt_pct(leg['prob'])} · {components.tier_badge(leg['tier'], mode)}", unsafe_allow_html=True)
        st.markdown(
            f"<div class='tile' style='margin-top:8px'><div class='label'>Probabilidad conjunta</div><div class='value'>{theme.fmt_pct(ticket['prob'])}</div>"
            f"<div class='sub'>cuota justa {theme.fmt_odd(ticket['prob'])} · nivel {components.tier_badge(ticket['tier'], mode)} · {HOW[ticket["how"]]}</div></div>",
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

    components.section("Arma la tuya", help="Elige dos o más mercados, de equipo o de jugador. La probabilidad conjunta se calcula con la misma lógica que arriba.")
    pool = _pool(result)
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
    prob, how = pl.joint(keys, result.aux["mats"], dict(zip(pool["market_key"], pool["prob"])), result.aux.get("same_match"))
    plain = float(pool.drop_duplicates("market_key").set_index("market_key").loc[keys, "prob"].astype(float).prod())
    tiers = pool.set_index("market_key").loc[keys, "tier"].tolist()
    worst = min(tiers, key=lambda tier: pl.TIER_RANK.get(tier, 0)) if tiers else "Baja"
    fair = (1.0 / prob) if prob > 0 else None
    st.markdown(
        f"<div class='tile hero'><div class='label'>Tu combinada</div><div class='value'>{theme.fmt_pct(prob)}</div>"
        f"<div class='sub'>cuota justa {theme.fmt_odd(prob)} · nivel {components.tier_badge(worst, mode)} · "
        f"{HOW[how]} · multiplicando a secas daría {theme.fmt_pct(plain)}"
        + (f" · a cuota justa, {stake:.2f} devolverían {stake * fair:.2f}" if fair else "") + "</div></div>",
        unsafe_allow_html=True,
    )
