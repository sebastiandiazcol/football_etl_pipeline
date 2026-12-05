# ui/page_overview.py
"""Resumen: tiles honestos, ranking de señales con intervalo y advertencias."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ui import charts, components, theme

FAMILY_LABEL = {
    "resultado": "Resultado", "goles": "Goles", "equipo": "Goles por equipo", "mitades": "Mitades",
    "tiros": "Tiros", "corners": "Córners", "faltas": "Faltas", "tarjetas": "Tarjetas",
}


def _market(result, key: str):
    mk = result.markets
    row = mk[(mk["market_key"] == key) & (mk["variant"] == "mezcla")]
    return None if row.empty else row.iloc[0]


def _tiles(result) -> list:
    sig = result.signals
    tiles = []
    if sig is not None and not sig.empty:
        top = sig.iloc[0]
        tiles.append(components.kpi_tile("Señal más firme", theme.fmt_pct(top.prob),
                                         f"{top.label} · IC {theme.fmt_band(top.p05, top.p95)} · {components.tier_badge(top.tier)}",
                                         theme.TIER_COLORS.get(top.tier, theme.NEUTRAL)))
    else:
        tiles.append(components.kpi_tile("Señal más firme", None, "Ningún mercado entre 55% y 92%"))

    lam = result.aux["lambdas"]["ft"]["mezcla"]
    tiles.append(components.kpi_tile("Goles esperados (FT)", theme.fmt_num(lam["lam_home"] + lam["lam_away"]),
                                     f"{result.home.name} {theme.fmt_num(lam['lam_home'])} · {result.away.name} {theme.fmt_num(lam['lam_away'])}", theme.HOME))

    btts = _market(result, "ft.btts.yes")
    if btts is not None:
        tiles.append(components.kpi_tile("Ambos marcan", theme.fmt_pct(btts.prob), f"IC {theme.fmt_band(btts.p05, btts.p95)} · {components.tier_badge(btts.tier)}", theme.AWAY))
    else:
        tiles.append(components.kpi_tile("Ambos marcan", None))

    ranked = result.markets[(result.markets["variant"] == "mezcla") & (result.markets["ranked"])]
    if ranked.empty:
        tiles.append(components.kpi_tile("Confianza general", None))
    else:
        counts = ranked["tier"].value_counts()
        order = ["Alta", "Media", "Baja"]
        dominant = max(order, key=lambda t: counts.get(t, 0))
        tiles.append(components.kpi_tile("Confianza general", dominant,
                                         " · ".join(f"{t}: {int(counts.get(t, 0))}" for t in order), theme.TIER_COLORS[dominant]))

    tiles.append(components.kpi_tile("Muestra", f"{result.home.n_available} y {result.away.n_available} partidos",
                                     f"Peso efectivo {theme.fmt_num(result.home.n_eff, 1)} y {theme.fmt_num(result.away.n_eff, 1)} · modo atípicos: {result.settings.outlier_mode}", theme.NEUTRAL))
    return tiles


def render_overview(result) -> None:
    components.kpi_grid(_tiles(result))
    components.warning_list(result.warnings)

    st.markdown("#### Señales: dónde hay probabilidad firme")
    st.caption("Solo mercados entre 55% y 92%. Barra = probabilidad del modelo; línea = intervalo del 90% (bootstrap). Color = nivel de confianza. Sin cuotas de casas: aquí no hay 'valor', hay certeza estadística.")
    sig = result.signals
    if sig is None or sig.empty:
        st.info("Con esta muestra ningún mercado entra en la ventana de utilidad. Revisa las tablas completas en 'Goles y resultado'.")
        return
    c1, c2 = st.columns([1, 1])
    with c1:
        tiers = st.multiselect("Nivel", ["Alta", "Media", "Baja"], default=["Alta", "Media", "Baja"], key="ov_tiers")
    with c2:
        fams = sorted(sig["family"].unique().tolist())
        fam_sel = st.multiselect("Familia", fams, default=fams, format_func=lambda f: FAMILY_LABEL.get(f, f), key="ov_fams")
    view = sig[sig["tier"].isin(tiers) & sig["family"].isin(fam_sel)]
    st.plotly_chart(charts.fig_market_bars(view), width="stretch")

    table = view.assign(
        Probabilidad=view["prob"].map(theme.fmt_pct),
        **{"IC 90%": [theme.fmt_band(a, b) for a, b in zip(view["p05"], view["p95"])]},
        **{"Cuota justa": view["prob"].map(theme.fmt_odd)},
        Familia=view["family"].map(lambda f: FAMILY_LABEL.get(f, f)),
    )
    components.names_table(table, {"label": "Mercado", "period": "Período", "Probabilidad": "Probabilidad", "IC 90%": "IC 90%",
                                   "Cuota justa": "Cuota justa", "tier": "Nivel", "Familia": "Familia"})
