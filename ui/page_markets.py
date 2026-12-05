# ui/page_markets.py
"""Goles y resultado: FT, mitades, matriz de marcadores y Descanso/Final."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ui import charts, components, theme

VARIANT_LABEL = {"mezcla": "Mezcla (titular)", "goles": "Solo goles", "xg": "Solo xG", "empirico": "Observado"}


def _mezcla(result) -> pd.DataFrame:
    mk = result.markets
    return mk[mk["variant"] == "mezcla"].copy()


def market_table(result, keys: list) -> pd.DataFrame:
    mez = _mezcla(result).set_index("market_key")
    rows = []
    for k in keys:
        if k not in mez.index:
            continue
        r = mez.loc[k]
        has_band = pd.notna(r.get("p05"))
        rows.append({
            "Mercado": r["label"], "Probabilidad": theme.fmt_pct(r["prob"]),
            "Intervalo 90%": theme.fmt_band(r.get("p05"), r.get("p95")) if has_band else "—",
            "Cuota justa": theme.fmt_odd(r["prob"]), "Nivel": r["tier"] if has_band else "—",
        })
    return pd.DataFrame(rows)


def _keys(result, prefix: str) -> list:
    return [k for k in _mezcla(result)["market_key"] if k.startswith(prefix)]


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


def _table(result, title: str, keys: list, help: str | None = None) -> None:
    components.section(title, help=help)
    components.names_table(market_table(result, keys))


def render_markets(result) -> None:
    mode = theme.current_mode()
    home, away = result.home.name, result.away.name
    lam = result.aux["lambdas"]
    st.caption(
        f"Goles esperados · tiempo completo {home} {theme.fmt_num(lam['ft']['mezcla']['lam_home'])} - {theme.fmt_num(lam['ft']['mezcla']['lam_away'])} {away} · "
        f"primer tiempo {theme.fmt_num(lam['ht']['mezcla']['lam_home'])} - {theme.fmt_num(lam['ht']['mezcla']['lam_away'])} · "
        f"segundo tiempo {theme.fmt_num(lam['2h']['mezcla']['lam_home'])} - {theme.fmt_num(lam['2h']['mezcla']['lam_away'])}. Cuota justa = 1 / probabilidad."
    )
    c1, c2 = st.columns(2)
    with c1:
        _table(result, "Resultado", ["ft.1x2.1", "ft.1x2.X", "ft.1x2.2", "ft.dc.1X", "ft.dc.12", "ft.dc.X2", "ft.dnb.1", "ft.dnb.2"],
               help="1X2, doble oportunidad y empate anula. Matriz Dixon-Coles con las lambdas de arriba.")
        _table(result, "Ambos marcan y portería a cero", ["ft.btts.yes", "ft.btts.no", "ft.clean_sheet.home", "ft.clean_sheet.away", "ft.win_to_nil.home", "ft.win_to_nil.away"])
    with c2:
        _table(result, "Goles totales", _keys(result, "ft.ou."), help="Más y menos de cada línea de goles en el partido.")
        _table(result, f"Goles de {home}", _keys(result, "ft.home_totals."))
        _table(result, f"Goles de {away}", _keys(result, "ft.away_totals."))

    with st.expander("Acuerdo entre modelos: mezcla, solo goles, solo xG y lo observado"):
        agr = _agreement_table(result)
        if agr.empty:
            st.caption("Sin variantes disponibles.")
        else:
            components.names_table(agr)

    c3, c4 = st.columns(2)
    with c3:
        _table(result, "Primer tiempo", ["ht.1x2.1", "ht.1x2.X", "ht.1x2.2", "ht.btts.yes"] + _keys(result, "ht.ou."))
    with c4:
        _table(result, "Segundo tiempo", ["2h.1x2.1", "2h.1x2.X", "2h.1x2.2", "2h.btts.yes"] + _keys(result, "2h.ou."))

    c5, c6 = st.columns([1.2, 1])
    with c5:
        components.section("Marcadores más probables", help="Probabilidad (%) de cada marcador exacto según Dixon-Coles.")
        st.plotly_chart(charts.fig_score_matrix(result.aux["mats"]["ft"], home, away, mode=mode), width="stretch")
    with c6:
        j = result.aux["ht_ft"]
        components.section("Descanso / Final", help=(
            "Sale de la distribución conjunta primer tiempo × segundo tiempo; su marginal de tiempo completo puede diferir levemente del modelo directo. "
            f"{home} gana ambas mitades {theme.fmt_pct(j['home_wins_both_halves'])} · {away} gana ambas mitades {theme.fmt_pct(j['away_wins_both_halves'])} · "
            f"gol en ambas mitades {theme.fmt_pct(j['goal_in_both_halves'])}."))
        names = {"1": home, "X": "Empate", "2": away}
        rows = [{"Descanso": names[c.split('/')[0]], "Final": names[c.split('/')[1]], "Probabilidad": theme.fmt_pct(p), "Cuota justa": theme.fmt_odd(p)}
                for c, p in sorted(j["ht_ft"].items(), key=lambda kv: -kv[1])]
        components.names_table(pd.DataFrame(rows))
