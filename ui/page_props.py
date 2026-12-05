# ui/page_props.py
"""Tiros, remates, córners, faltas y tarjetas: una tabla ancha por familia (total, local, visitante)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from analysis.parlays import parse_key
from ui import components, theme

FAMILY_ORDER = ["sot", "shots", "corners", "fouls", "cards"]
KIND_LABEL = {"nb": "Binomial Negativa", "poisson": "Poisson", "none": "sin datos"}
HELP = (
    "Media y varianza ponderadas por partido. Si la varianza supera 1.1 × media se usa Binomial Negativa (más cola), "
    "si no Poisson. El total del partido es la convolución de ambos equipos. Los partidos sin estadísticas de la API pesan 0 aquí."
)


def _family_rows(result, family: str, period: str, home: str, away: str) -> pd.DataFrame:
    mk = result.markets
    suffix = "" if period == "ft" else "_ht"
    rows = []
    for scope, who in (("total", "Total del partido"), ("home", home), ("away", away)):
        prefix = f"count.{family}_{scope}{suffix}."
        sub = mk[(mk["variant"] == "mezcla") & (mk["market_key"].str.startswith(prefix))]
        over = sub[sub["market_key"].str.endswith(".over")]
        under = sub[sub["market_key"].str.endswith(".under")].set_index(sub[sub["market_key"].str.endswith(".under")]["market_key"].str.replace(".under", "", regex=False))
        for r in over.itertuples(index=False):
            base = r.market_key.replace(".over", "")
            u = under.loc[base] if base in under.index else None
            line = parse_key(r.market_key)["line"]
            rows.append({
                "Ámbito": who, "Línea": f"{line:g}" if line is not None else "—",
                "Más de": theme.fmt_pct(r.prob), "Intervalo 90%": theme.fmt_band(r.p05, r.p95),
                "Cuota más de": theme.fmt_odd(r.prob),
                "Menos de": theme.fmt_pct(u["prob"]) if u is not None else "—",
                "Cuota menos de": theme.fmt_odd(u["prob"]) if u is not None else "—",
                "Nivel": r.tier if pd.notna(r.p05) else "—",
            })
    return pd.DataFrame(rows)


def _family_block(result, family: str, d: dict, period: str) -> None:
    home, away = result.home.name, result.away.name
    q = d["quantiles_total"]
    title = f"{d['label']}{' en el primer tiempo' if period == 'ht' else ''}"
    help_txt = (
        f"Media total {theme.fmt_num(d['total']['mean'], 1)} ({home} {theme.fmt_num(d['home']['mean'], 1)}, {away} {theme.fmt_num(d['away']['mean'], 1)}). "
        f"Cuantiles del total: P05 {q[0.05]}, mediana {q[0.5]}, P95 {q[0.95]}. "
        f"Distribución: {KIND_LABEL.get(d['home']['kind'], d['home']['kind'])} / {KIND_LABEL.get(d['away']['kind'], d['away']['kind'])}."
    )
    components.section(title, help=help_txt)
    components.names_table(_family_rows(result, family, period, home, away))


def render_props(result) -> None:
    st.caption(HELP)
    counts_ft = result.aux["counts"].get("ft", {})
    counts_ht = result.aux["counts"].get("ht", {})
    if not counts_ft:
        st.info("Sin estadísticas de conteo en la muestra.")
        return
    for family in FAMILY_ORDER:
        if family in counts_ft:
            _family_block(result, family, counts_ft[family], "ft")
    if counts_ht:
        for family in FAMILY_ORDER:
            if family in counts_ht:
                _family_block(result, family, counts_ht[family], "ht")
    else:
        st.caption("Sin mercados de primer tiempo para conteos: hacen falta al menos 4 partidos con estadísticas de primer tiempo por equipo.")

    red = result.aux.get("red_card")
    components.section("Expulsión", help="Proporción ponderada de partidos de la muestra con alguna roja, suavizada hacia el promedio de liga (17%).")
    st.write(f"Al menos una tarjeta roja en el partido: **{theme.fmt_pct(red)}** (cuota justa {theme.fmt_odd(red)}).")
