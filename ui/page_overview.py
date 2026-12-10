# ui/page_overview.py
"""Resumen: tile héroe con la señal más firme, cuatro tiles secundarios, estado de cuotas, ranking de señales
con intervalo (filtros por familia, período y nivel; variado por defecto) y océanos azules cuando hay cuotas."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from analysis.confidence import rank_signals
from ui import charts, components, theme

FAMILY_LABEL = components.FAMILY_LABEL
PER_FAMILY_DEFAULT = 3
TOP_SIGNALS = 15
SIGNALS_HELP = (
    "Solo mercados con probabilidad entre 55% y 92%: lo demás es trivial, no señal. La barra es la probabilidad del "
    "modelo; la línea negra, el intervalo del 90% por bootstrap; el color, el nivel de confianza (Alta, Media, Baja). "
    "Orden: límite inferior del intervalo. Esto mide certeza estadística, no valor: el valor frente a la casa está en "
    "'Cuotas y valor'."
)
BLUE_HELP = (
    "Mercados nicho (córners, tarjetas, faltas, tiros, mitades, goles por equipo, hándicap, jugadores) donde el modelo "
    "ve valor firme o posible frente a la mejor cuota de Rushbet o BetPlay. Orden: EV pesimista."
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
            f"{e(top.label)}{'' if str(top.label).startswith(str(top.period)) else ' · ' + e(components.PERIOD_LABEL.get(top.period, top.period))} · intervalo {theme.fmt_band(top.p05, top.p95)} · {components.tier_badge(top.tier, mode)}",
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


def signal_pool(result) -> pd.DataFrame:
    """Ranking amplio (misma ventana 55–92% y un lado por mercado) para poder filtrar sin quedarse sin filas."""
    try:
        pool = rank_signals(result.markets, top=10_000)
    except Exception:  # noqa: BLE001 - si el ranking falla se muestra el de la tubería
        pool = result.signals
    return pool if pool is not None else pd.DataFrame()


def cap_per_family(df: pd.DataFrame, cap: int) -> pd.DataFrame:
    if df.empty or not cap:
        return df
    return df[df.groupby("family").cumcount() < int(cap)]


def _blue_oceans(result) -> None:
    odds = result.odds
    if odds is None or odds.status != "ok":
        return
    components.section("Océanos azules: valor en mercados nicho", help=BLUE_HELP)
    blue = result.blue_oceans
    if blue is None or blue.empty:
        st.caption("Con estas cuotas no hay valor firme ni posible en mercados nicho.")
        return
    top = blue.head(5)
    view = pd.DataFrame({
        "Mercado": top["label"], "Período": top["period"].map(lambda p: components.PERIOD_LABEL.get(p, p)),
        "Modelo": components.x100(top["prob"]), "Cuota": pd.to_numeric(top["odd"], errors="coerce"), "Casa": top["house"],
        "EV pesimista": components.x100(top["ev_low"]), "Bandera": top["flag"],
    })
    components.data_table(view, {
        "Mercado": components.text_col("Mercado", width="large"), "Período": components.text_col("Período"),
        "Modelo": components.pct_col("Modelo"), "Cuota": components.odd_col("Cuota"), "Casa": components.text_col("Casa"),
        "EV pesimista": components.signed_pct_col("EV pesimista"), "Bandera": components.text_col("Bandera"),
    })
    if top["approx"].astype(bool).any():
        st.caption(components.APPROX_NOTE)


def render_overview(result) -> None:
    mode = theme.current_mode()
    _tiles(result, mode)
    st.caption(components.odds_status_text(result))
    components.warning_list(result.warnings)
    _blue_oceans(result)

    components.section("Señales: dónde hay probabilidad firme", help=SIGNALS_HELP)
    pool = signal_pool(result)
    if pool.empty:
        st.info("Con esta muestra ningún mercado entra en la ventana de utilidad. Las escaleras completas están en 'Mercados'.")
        return
    fams = [f for f in FAMILY_LABEL if f in set(pool["family"])]
    periods = [p for p in ("FT", "1T", "2T") if p in set(pool["period"])]
    c1, c2, c3 = st.columns([2.2, 1.2, 1.4])
    with c1:
        fam_sel = st.multiselect("Familia de mercado", fams, format_func=lambda f: FAMILY_LABEL.get(f, f), key="ov_fams",
                                 placeholder="Todas las familias")
    with c2:
        per_sel = st.pills("Período", periods, selection_mode="multi", default=periods,
                           format_func=lambda p: components.PERIOD_LABEL.get(p, p), key="ov_periods")
    with c3:
        tiers = st.pills("Nivel", ["Alta", "Media", "Baja"], selection_mode="multi", default=["Alta", "Media", "Baja"], key="ov_tiers")
    view = pool[pool["tier"].isin(tiers or []) & pool["period"].isin(per_sel or [])]
    if fam_sel:
        view = view[view["family"].isin(fam_sel)]
    varied = st.toggle(f"Variedad: como mucho {PER_FAMILY_DEFAULT} por familia", value=True, key="ov_varied",
                       help="Evita que una sola familia (por ejemplo tiros) ocupe todo el ranking.")
    if varied:
        view = cap_per_family(view, PER_FAMILY_DEFAULT)
    view = view.head(TOP_SIGNALS)
    if view.empty:
        st.caption("Ninguna señal con esos filtros.")
        return
    components.plot(charts.fig_market_bars(view, mode))

    with st.expander("Ver como tabla"):
        table = pd.DataFrame({
            "Mercado": view["label"], "Período": view["period"].map(lambda p: components.PERIOD_LABEL.get(p, p)),
            "Probabilidad": components.x100(view["prob"]),
            "Intervalo 90%": [theme.fmt_band(a, b) for a, b in zip(view["p05"], view["p95"])],
            "Cuota justa": 1.0 / pd.to_numeric(view["prob"], errors="coerce"),
            "Nivel": view["tier"], "Familia": view["family"].map(lambda f: FAMILY_LABEL.get(f, f)),
        })
        components.data_table(table, {
            "Mercado": components.text_col("Mercado", width="large"), "Período": components.text_col("Período"),
            "Probabilidad": components.pct_col("Probabilidad"), "Intervalo 90%": components.text_col("Intervalo 90%"),
            "Cuota justa": components.odd_col("Cuota justa"), "Nivel": components.text_col("Nivel"),
            "Familia": components.text_col("Familia"),
        })
