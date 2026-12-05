# ui/page_props.py
"""Tiros, remates, córners, faltas y tarjetas (Binomial Negativa / Poisson)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ui import components, theme

FAMILY_ORDER = ["sot", "shots", "corners", "fouls", "cards"]
KIND_LABEL = {"nb": "Binomial Negativa (sobredispersión)", "poisson": "Poisson", "none": "sin datos"}


def _rows(result, prefix: str) -> pd.DataFrame:
    mk = result.markets
    sub = mk[(mk["variant"] == "mezcla") & (mk["market_key"].str.startswith(prefix))]
    if sub.empty:
        return pd.DataFrame()
    over = sub[sub["market_key"].str.endswith(".over")].copy()
    under = sub[sub["market_key"].str.endswith(".under")].set_index(sub[sub["market_key"].str.endswith(".under")]["market_key"].str.replace(".under", "", regex=False))
    rows = []
    for r in over.itertuples(index=False):
        base = r.market_key.replace(".over", "")
        line = base.split(".")[-1]
        u = under.loc[base] if base in under.index else None
        rows.append({
            "Línea": line,
            "Más de": theme.fmt_pct(r.prob), "IC más de": theme.fmt_band(r.p05, r.p95), "Cuota más de": theme.fmt_odd(r.prob),
            "Menos de": theme.fmt_pct(u["prob"]) if u is not None else "—", "Cuota menos de": theme.fmt_odd(u["prob"]) if u is not None else "—",
            "Nivel": r.tier if pd.notna(r.p05) else "—",
        })
    return pd.DataFrame(rows)


def _family_block(result, family: str, d: dict, period: str) -> None:
    home, away = result.home.name, result.away.name
    suffix = "" if period == "ft" else "_ht"
    q = d["quantiles_total"]
    st.markdown(f"**{d['label']}{' (1T)' if period == 'ht' else ''}** · media total {theme.fmt_num(d['total']['mean'], 1)} · "
                f"P05 {q[0.05]} · mediana {q[0.5]} · P95 {q[0.95]} · modelo: {KIND_LABEL.get(d['home']['kind'], d['home']['kind'])} / {KIND_LABEL.get(d['away']['kind'], d['away']['kind'])}")
    c1, c2, c3 = st.columns(3)
    with c1:
        st.caption(f"Total del partido (media {theme.fmt_num(d['total']['mean'], 1)})")
        components.names_table(_rows(result, f"count.{family}_total{suffix}."))
    with c2:
        st.caption(f"{home} (media {theme.fmt_num(d['home']['mean'], 1)})")
        components.names_table(_rows(result, f"count.{family}_home{suffix}."))
    with c3:
        st.caption(f"{away} (media {theme.fmt_num(d['away']['mean'], 1)})")
        components.names_table(_rows(result, f"count.{family}_away{suffix}."))


def render_props(result) -> None:
    st.caption("Media y varianza ponderadas por partido. Si la varianza supera 1.1 × media se usa Binomial Negativa; si no, Poisson. "
               "El total del partido es la convolución de ambos equipos. Los partidos sin estadísticas de la API pesan 0 aquí.")
    counts_ft = result.aux["counts"].get("ft", {})
    counts_ht = result.aux["counts"].get("ht", {})
    if not counts_ft:
        st.info("Sin estadísticas de conteo en la muestra.")
        return
    for family in FAMILY_ORDER:
        if family in counts_ft:
            _family_block(result, family, counts_ft[family], "ft")
            st.divider()
    if counts_ht:
        st.markdown("#### Primer tiempo")
        for family in FAMILY_ORDER:
            if family in counts_ht:
                _family_block(result, family, counts_ht[family], "ht")
                st.divider()
    else:
        st.caption("Sin mercados de 1T para conteos: hacen falta al menos 4 partidos con estadísticas de primer tiempo por equipo.")

    red = result.aux.get("red_card")
    st.markdown("#### Expulsión")
    st.write(f"Probabilidad de al menos una tarjeta roja en el partido: **{theme.fmt_pct(red)}** (cuota justa {theme.fmt_odd(red)}). "
             f"Estimada con los partidos de la muestra y suavizada hacia el promedio de liga (17%).")
