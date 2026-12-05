# ui/page_markets.py
"""Goles y resultado: FT, mitades, matriz de marcadores y HT/FT correcto."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from ui import charts, components, theme

VARIANT_LABEL = {"mezcla": "Mezcla (titular)", "goles": "Solo goles", "xg": "Solo xG", "empirico": "Empírico"}


def _mezcla(result) -> pd.DataFrame:
    mk = result.markets
    return mk[mk["variant"] == "mezcla"].copy()


def market_table(result, keys: list, with_tier: bool = True) -> pd.DataFrame:
    mez = _mezcla(result).set_index("market_key")
    rows = []
    for k in keys:
        if k not in mez.index:
            continue
        r = mez.loc[k]
        rows.append({
            "Mercado": r["label"], "Probabilidad": theme.fmt_pct(r["prob"]),
            "IC 90%": theme.fmt_band(r.get("p05"), r.get("p95")), "Cuota justa": theme.fmt_odd(r["prob"]),
            "Nivel": r["tier"] if (with_tier and pd.notna(r.get("p05"))) else "—",
        })
    return pd.DataFrame(rows)


def _keys(result, prefix: str) -> list:
    mez = _mezcla(result)
    return [k for k in mez["market_key"] if k.startswith(prefix)]


def _agreement_table(result) -> pd.DataFrame:
    mk = result.markets
    ranked_keys = set(mk[(mk["variant"] == "mezcla") & (mk["ranked"]) & (mk["market_key"].str.startswith("ft."))]["market_key"])
    sub = mk[mk["market_key"].isin(ranked_keys)]
    if sub.empty:
        return pd.DataFrame()
    piv = sub.pivot_table(index="market_key", columns="variant", values="prob", aggfunc="first")
    labels = sub[sub["variant"] == "mezcla"].set_index("market_key")["label"]
    out = pd.DataFrame({"Mercado": labels.reindex(piv.index)})
    for v in ("mezcla", "goles", "xg", "empirico"):
        if v in piv.columns:
            out[VARIANT_LABEL[v]] = piv[v].map(theme.fmt_pct)
    gap = sub[sub["variant"] == "mezcla"].set_index("market_key")["agreement_gap"].reindex(piv.index)
    out["Mayor diferencia"] = gap.map(lambda g: f"{g * 100:.1f} pts")
    return out.reset_index(drop=True)


def render_markets(result) -> None:
    home, away = result.home.name, result.away.name
    lam = result.aux["lambdas"]
    st.caption(
        f"Goles esperados (mezcla): FT {home} {theme.fmt_num(lam['ft']['mezcla']['lam_home'])} - {theme.fmt_num(lam['ft']['mezcla']['lam_away'])} {away} · "
        f"1T {theme.fmt_num(lam['ht']['mezcla']['lam_home'])} - {theme.fmt_num(lam['ht']['mezcla']['lam_away'])} · "
        f"2T {theme.fmt_num(lam['2h']['mezcla']['lam_home'])} - {theme.fmt_num(lam['2h']['mezcla']['lam_away'])}. Cuotas = 1 / probabilidad, sin margen de casa."
    )
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Resultado**")
        components.names_table(market_table(result, ["ft.1x2.1", "ft.1x2.X", "ft.1x2.2", "ft.dc.1X", "ft.dc.12", "ft.dc.X2", "ft.dnb.1", "ft.dnb.2"]))
    with c2:
        st.markdown("**Ambos marcan y portería a cero**")
        components.names_table(market_table(result, ["ft.btts.yes", "ft.btts.no", "ft.clean_sheet.home", "ft.clean_sheet.away", "ft.win_to_nil.home", "ft.win_to_nil.away"]))
    with c3:
        st.markdown("**Goles totales**")
        components.names_table(market_table(result, _keys(result, "ft.ou.")))

    c4, c5 = st.columns(2)
    with c4:
        st.markdown(f"**Goles de {home}**")
        components.names_table(market_table(result, _keys(result, "ft.home_totals.")))
    with c5:
        st.markdown(f"**Goles de {away}**")
        components.names_table(market_table(result, _keys(result, "ft.away_totals.")))

    with st.expander("Acuerdo entre modelos (mezcla vs solo goles vs solo xG vs frecuencias observadas)"):
        agr = _agreement_table(result)
        if agr.empty:
            st.caption("Sin variantes disponibles.")
        else:
            components.names_table(agr)

    st.markdown("#### Mitades")
    c6, c7 = st.columns(2)
    with c6:
        st.markdown("**Primer tiempo**")
        components.names_table(market_table(result, ["ht.1x2.1", "ht.1x2.X", "ht.1x2.2", "ht.btts.yes"] + _keys(result, "ht.ou.")))
    with c7:
        st.markdown("**Segundo tiempo**")
        components.names_table(market_table(result, ["2h.1x2.1", "2h.1x2.X", "2h.1x2.2", "2h.btts.yes"] + _keys(result, "2h.ou.")))

    c8, c9 = st.columns([1.3, 1])
    with c8:
        st.plotly_chart(charts.fig_score_matrix(result.aux["mats"]["ft"], home, away), width="stretch")
    with c9:
        st.markdown("**Descanso / Final**")
        htft = result.aux["ht_ft"]["ht_ft"]
        names = {"1": home, "X": "Empate", "2": away}
        rows = [{"Descanso": names[c.split('/')[0]], "Final": names[c.split('/')[1]], "Probabilidad": theme.fmt_pct(p), "Cuota justa": theme.fmt_odd(p)}
                for c, p in sorted(htft.items(), key=lambda kv: -kv[1])]
        components.names_table(pd.DataFrame(rows))
        j = result.aux["ht_ft"]
        st.caption(
            f"{home} gana ambas mitades {theme.fmt_pct(j['home_wins_both_halves'])} · {away} gana ambas mitades {theme.fmt_pct(j['away_wins_both_halves'])} · "
            f"gol en ambas mitades {theme.fmt_pct(j['goal_in_both_halves'])}. Esta tabla sale de la distribución conjunta 1T × 2T; "
            f"su marginal de tiempo completo puede diferir levemente del modelo FT directo."
        )
