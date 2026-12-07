# ui/page_overview.py
"""Resumen: tile héroe con la señal más firme, cuatro tiles secundarios, ranking de señales con intervalo."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ui import charts, components, theme

FAMILY_LABEL = {
    "resultado": "Resultado", "goles": "Goles", "equipo": "Goles por equipo", "mitades": "Mitades",
    "tiros": "Tiros", "corners": "Córners", "faltas": "Faltas", "tarjetas": "Tarjetas",
}
SIGNALS_HELP = (
    "Solo mercados con probabilidad entre 55% y 92%: lo demás es trivial, no señal. La barra es la probabilidad del "
    "modelo; la línea negra, el intervalo del 90% por bootstrap; el color, el nivel de confianza (Alta, Media, Baja). "
    "Orden: límite inferior del intervalo. No hay cuotas de casas: esto mide certeza estadística, no valor."
)


def _market(result, key: str):
    mk = result.markets
    row = mk[(mk["market_key"] == key) & (mk["variant"] == "mezcla")]
    return None if row.empty else row.iloc[0]


def _tiles(result, mode: str) -> None:
    t = theme.tokens(mode)
    e = components.esc
    sig = result.signals
    if sig is not None and not sig.empty:
        top = sig.iloc[0]
        hero = components.hero_tile(
            "Señal más firme", theme.fmt_pct(top.prob),
            f"{e(top.label)} · {e(top.period)} · intervalo {theme.fmt_band(top.p05, top.p95)} · {components.tier_badge(top.tier, mode)}",
            accent=t["tier"].get(top.tier, t["home"]),
        )
    else:
        hero = components.hero_tile("Señal más firme", None, "Ningún mercado entre 55% y 92% con esta muestra")

    lam = result.aux["lambdas"]["ft"]["mezcla"]
    minis = [components.mini_tile("Goles esperados", theme.fmt_num(lam["lam_home"] + lam["lam_away"]),
                                  f"{e(result.home.name)} {theme.fmt_num(lam['lam_home'])} · {e(result.away.name)} {theme.fmt_num(lam['lam_away'])}")]
    btts = _market(result, "ft.btts.yes")
    minis.append(components.mini_tile("Ambos marcan", theme.fmt_pct(btts.prob) if btts is not None else None,
                                      f"{theme.fmt_band(btts.p05, btts.p95)} · {components.tier_badge(btts.tier, mode)}" if btts is not None else ""))
    ranked = result.markets[(result.markets["variant"] == "mezcla") & (result.markets["ranked"])]
    if ranked.empty:
        minis.append(components.mini_tile("Confianza", None))
    else:
        counts = ranked["tier"].value_counts()
        order = ["Alta", "Media", "Baja"]
        dominant = max(order, key=lambda k: counts.get(k, 0))
        minis.append(components.mini_tile("Confianza típica", dominant, " · ".join(f"{k} {int(counts.get(k, 0))}" for k in order)))
    minis.append(components.mini_tile("Muestra", f"{result.home.n_available} y {result.away.n_available}",
                                      f"partidos · n efectivo {theme.fmt_num(result.home.n_kish, 1)} y {theme.fmt_num(result.away.n_kish, 1)}"))
    components.tiles_row(hero, minis)


def render_overview(result) -> None:
    mode = theme.current_mode()
    _tiles(result, mode)
    components.warning_list(result.warnings)

    components.section("Señales: dónde hay probabilidad firme", help=SIGNALS_HELP)
    sig = result.signals
    if sig is None or sig.empty:
        st.info("Con esta muestra ningún mercado entra en la ventana de utilidad. Las tablas completas están en 'Goles y resultado'.")
        return
    c1, c2 = st.columns([1, 2])
    with c1:
        tiers = st.pills("Nivel", ["Alta", "Media", "Baja"], selection_mode="multi", default=["Alta", "Media", "Baja"], key="ov_tiers")
    with c2:
        fams = sorted(sig["family"].unique().tolist())
        fam_sel = st.multiselect("Familia de mercado", fams, default=fams, format_func=lambda f: FAMILY_LABEL.get(f, f), key="ov_fams")
    view = sig[sig["tier"].isin(tiers or []) & sig["family"].isin(fam_sel)]
    components.plot(charts.fig_market_bars(view, mode))

    with st.expander("Ver como tabla"):
        table = view.assign(
            Probabilidad=view["prob"].map(theme.fmt_pct),
            **{"Intervalo 90%": [theme.fmt_band(a, b) for a, b in zip(view["p05"], view["p95"])]},
            **{"Cuota justa": view["prob"].map(theme.fmt_odd)},
            Familia=view["family"].map(lambda f: FAMILY_LABEL.get(f, f)),
        )
        components.names_table(table, {"label": "Mercado", "period": "Período", "Probabilidad": "Probabilidad", "Intervalo 90%": "Intervalo 90%",
                                       "Cuota justa": "Cuota justa", "tier": "Nivel", "Familia": "Familia"})
