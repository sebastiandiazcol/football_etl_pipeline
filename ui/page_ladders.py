# ui/page_ladders.py
"""Mercados: una sola vista por selección (familia × período × ámbito) con un gráfico y una tabla.

Reemplaza las antiguas pestañas de goles/resultado y de tiros/córners/faltas/tarjetas: en vez de apilar tablas, el
usuario elige qué escalera ver. Resultado incluye la matriz de marcadores y el acuerdo entre modelos; Mitades,
Descanso/Final y ambas mitades.
"""
from __future__ import annotations

from typing import List, Optional

import numpy as np
import pandas as pd
import streamlit as st

from analysis.parlays import parse_key
from ui import charts, components, theme

FAMILIES = ["Resultado", "Goles", "Hándicap", "Mitades", "Córners", "Tiros a puerta", "Remates", "Faltas", "Tarjetas"]
COUNT_FAMILY = {"Córners": "corners", "Tiros a puerta": "sot", "Remates": "shots", "Faltas": "fouls", "Tarjetas": "cards"}
PERIODS = {"Completo": "ft", "1T": "ht", "2T": "2h"}
SUFFIX = {"ft": "", "ht": "_ht", "2h": "_2h"}
PERIOD_TEXT = {"ft": "partido completo", "ht": "primer tiempo", "2h": "segundo tiempo"}
VARIANT_LABEL = {"mezcla": "Mezcla (titular)", "goles": "Solo goles", "xg": "Solo xG", "empirico": "Observado"}
KIND_LABEL = {"nb": "Binomial Negativa", "poisson": "Poisson", "none": "sin datos"}
FLAG_SIDE_HIDE = {"Sin valor", ""}
COUNT_HELP = (
    "Remates, tiros a puerta y córners en partidos de liga: regresión con los últimos partidos de los dos equipos, que "
    "descuenta la fuerza de cada rival. Lo demás: media ponderada por partido de lo que hace un equipo y lo que recibe el "
    "otro. Binomial Negativa (más cola) cuando los datos varían más que Poisson. Los partidos sin estadísticas de la API no cuentan."
)
LADDER_HELP = (
    "Línea azul: probabilidad del modelo de superar cada línea; banda: su intervalo del 90% (bootstrap), solo donde "
    "existe. Rombos naranjas: probabilidad de la casa sin margen (la mejor cuota entre Rushbet y BetPlay). Donde el "
    "rombo queda por debajo de la línea, el modelo ve más probable el 'más de' que la casa."
)


# ----------------------------------------------------------------------------
# Datos
# ----------------------------------------------------------------------------
def _mezcla(result) -> pd.DataFrame:
    mk = result.markets
    return mk[mk["variant"] == "mezcla"].drop_duplicates("market_key").set_index("market_key")


def _value(result) -> pd.DataFrame:
    v = getattr(result, "value", None)
    if v is None or v.empty:
        return pd.DataFrame(columns=["market_key"]).set_index("market_key")
    return v.drop_duplicates("market_key").set_index("market_key")


def has_odds(result) -> bool:
    return getattr(result, "value", None) is not None and not result.value.empty


def _num(row, col) -> float:
    if row is None:
        return np.nan
    v = pd.to_numeric(row.get(col, np.nan), errors="coerce")
    return float(v) if pd.notna(v) else np.nan


def market_table(result, keys: list) -> pd.DataFrame:
    """Filas de mercados sueltos (sin escalera): probabilidad, intervalo, cuota justa y, si hay, cuota de la casa."""
    mez, val = _mezcla(result), _value(result)
    rows = []
    for k in keys:
        if k not in mez.index:
            continue
        r = mez.loc[k]
        v = val.loc[k] if k in val.index else None
        has_band = pd.notna(r.get("p05"))
        rows.append({
            "Mercado": r["label"], "Probabilidad": _num(r, "prob") * 100,
            "Intervalo 90%": theme.fmt_band(r.get("p05"), r.get("p95")) if has_band else "—",
            "Cuota justa": conf_fair(_num(r, "prob")),
            "Cuota casa": _num(v, "odd"), "Casa": (v["house"] if v is not None else "—"),
            "Ventaja": _num(v, "edge") * 100, "Bandera": (v["flag"] if v is not None else "Sin cuota"),
            "Nivel": r.get("tier") if has_band else "—",
        })
    return pd.DataFrame(rows)


def conf_fair(prob: float) -> float:
    return float(min(1.0 / prob, 100.0)) if prob and np.isfinite(prob) and prob > 0 else np.nan


SIDE_WORDS = {"over": "más", "under": "menos", "home": "local", "away": "visitante"}


def line_table(result, prefix: str, side_a: str = "over", side_b: str = "under",
               a_label: str = "Más de", b_label: str = "Menos de") -> pd.DataFrame:
    """Una fila por línea: probabilidad del lado A (con intervalo), lado B, cuotas de la casa y el lado con más valor.

    Columnas numéricas (`line`, `prob`, `p05`, `p95`, `fair_a`, `market_prob`, `market_house`, `market_odd`) para el
    gráfico, y columnas de presentación para la tabla."""
    mez, val = _mezcla(result), _value(result)
    keys_a = [k for k in mez.index if k.startswith(prefix) and k.endswith(f".{side_a}")]
    rows = []
    for ka in keys_a:
        line = parse_key(ka)["line"]
        if line is None:
            continue
        kb = ka[: -len(side_a)] + side_b
        ra = mez.loc[ka]
        rb = mez.loc[kb] if kb in mez.index else None
        va = val.loc[ka] if ka in val.index else None
        vb = val.loc[kb] if kb in val.index else None
        # lado con más valor: mayor EV pesimista (o EV si no hay intervalo)
        best, best_side = None, ""
        for side, v in (("a", va), ("b", vb)):
            if v is None:
                continue
            score = _num(v, "ev_low")
            score = score if np.isfinite(score) else _num(v, "ev")
            if best is None or (np.isfinite(score) and score > best[0]):
                best, best_side = (score if np.isfinite(score) else -np.inf, v), side
        flag = best[1]["flag"] if best else "Sin cuota"
        side_word = SIDE_WORDS.get(side_a if best_side == "a" else side_b, "")
        flag_text = flag if flag in FLAG_SIDE_HIDE or flag == "Sin cuota" else f"{flag} ({side_word})"
        fair_a = _num(va, "fair_market")
        if not np.isfinite(fair_a) and np.isfinite(_num(vb, "fair_market")):
            fair_a = 1.0 - _num(vb, "fair_market")
        has_band = pd.notna(ra.get("p05"))
        push = _num(ra, "push")
        rows.append({
            "line": float(line), "prob": _num(ra, "prob"), "p05": _num(ra, "p05"), "p95": _num(ra, "p95"),
            # si solo hay cuota del lado B (menos de / visitante), el punto usa su casa y su cuota y lo dice
            "market_prob": fair_a,
            "market_house": (va["house"] if va is not None else (f"{vb['house']} ({b_label.lower()})" if vb is not None else "")),
            "market_odd": _num(va, "odd") if va is not None else _num(vb, "odd"),
            "Línea": (f"{line:+g}" if line else "0") if side_a == "home" else f"{line:g}",
            a_label: _num(ra, "prob") * 100,
            "Intervalo 90%": theme.fmt_band(ra.get("p05"), ra.get("p95")) if has_band else "—",
            "Cuota justa": conf_fair(_num(ra, "prob")),
            "Cuota casa": _num(va, "odd"), "Casa": va["house"] if va is not None else "—",
            b_label: _num(rb, "prob") * 100 if rb is not None else np.nan,
            "Cuota casa B": _num(vb, "odd"),
            "Nula": push * 100 if np.isfinite(push) and push > 1e-9 else np.nan,
            "Ventaja": _num(best[1], "edge") * 100 if best else np.nan,
            "Bandera": flag_text,
            "Nivel": ra.get("tier") if has_band else "—",
        })
    return pd.DataFrame(rows).sort_values("line").reset_index(drop=True) if rows else pd.DataFrame()


# ----------------------------------------------------------------------------
# Presentación
# ----------------------------------------------------------------------------
def _flag_help() -> str:
    return ("Bandera del lado con más valor. Valor firme: EV pesimista > 0. Valor posible: EV mezclando modelo y "
            "mercado > 2%. Sin intervalo: ventaja aparente, sin intervalo para confirmarla. Revisar: el modelo contradice "
            "mucho al mercado (le falta información). " + components.SIN_PRUEBA_NOTE + " " + components.FIRM_NOTE)


def _odds_config(odds: bool) -> dict:
    if not odds:
        return {}
    cfg = {
        "Cuota casa": components.odd_col("Cuota casa", help="Mejor cuota entre Rushbet y BetPlay."),
        "Casa": components.text_col("Casa"),
    }
    cfg["Ventaja"] = components.points_col("Ventaja", help="Probabilidad del modelo menos la de la casa sin margen, en el lado con más valor.")
    cfg["Bandera"] = components.text_col("Bandera", help=_flag_help())
    return cfg


def _show_market_table(df: pd.DataFrame, odds: bool) -> None:
    cfg = {
        "Mercado": components.text_col("Mercado"),
        "Probabilidad": components.pct_col("Probabilidad"),
        "Intervalo 90%": components.text_col("Intervalo 90%"),
        "Cuota justa": components.odd_col("Cuota justa", help="1 / probabilidad del modelo."),
    }
    cfg.update(_odds_config(odds))
    cfg["Nivel"] = components.text_col("Nivel")
    components.data_table(df, cfg)


def _show_line_table(df: pd.DataFrame, odds: bool, a_label: str, b_label: str, b_odd_label: str = "Cuota casa menos de") -> None:
    cfg = {
        "Línea": components.text_col("Línea", pinned=True),
        a_label: components.pct_col(a_label),
        "Intervalo 90%": components.text_col("Intervalo 90%", help=f"Intervalo del 90% de '{a_label}'."),
        "Cuota justa": components.odd_col("Cuota justa", help=f"1 / probabilidad de '{a_label}'."),
    }
    if odds:
        cfg["Cuota casa"] = components.odd_col("Cuota casa", help=f"Mejor cuota de '{a_label}' entre Rushbet y BetPlay.")
        cfg["Casa"] = components.text_col("Casa")
    cfg[b_label] = components.pct_col(b_label)
    if odds:
        cfg["Cuota casa B"] = components.odd_col(b_odd_label, help=f"Mejor cuota de '{b_label}' entre Rushbet y BetPlay.")
    if "Nula" in df.columns and df["Nula"].notna().any():
        cfg["Nula"] = components.pct_col("Nula", help="Línea entera: probabilidad de que se devuelva la apuesta.")
    if odds:
        cfg["Ventaja"] = components.points_col("Ventaja", help="Modelo menos casa sin margen, en el lado con más valor.")
        cfg["Bandera"] = components.text_col("Bandera", help=_flag_help())
    cfg["Nivel"] = components.text_col("Nivel")
    components.data_table(df, cfg, height=min(38 + 35 * len(df), 560))


def _ladder_block(result, prefix: str, mode: str, a_label: str = "Más de", b_label: str = "Menos de",
                  side_a: str = "over", side_b: str = "under", y_title: str = "Probabilidad de 'más de'",
                  x_title: str = "Línea", b_odd_label: str = "Cuota casa menos de", approx_note: bool = False) -> None:
    df = line_table(result, prefix, side_a, side_b, a_label, b_label)
    if df.empty:
        st.info("Sin líneas para esta selección.")
        return
    odds = has_odds(result) and bool(df["Cuota casa"].notna().any() or df["Cuota casa B"].notna().any())
    points = df[["line", "market_prob", "market_house", "market_odd"]].rename(
        columns={"market_prob": "prob", "market_house": "house", "market_odd": "odd"})
    components.plot(charts.fig_ladder(df[["line", "prob", "p05", "p95"]], points if odds else None, mode,
                                      y_title=y_title, x_title=x_title))
    if not odds:
        st.caption("Rushbet y BetPlay no ofrecen cuotas para esta selección: la tabla muestra solo el modelo."
                   if has_odds(result) else "Sin cuotas de la casa para este partido: la tabla muestra solo el modelo.")
    elif approx_note:
        st.caption(components.APPROX_NOTE)
    _show_line_table(df, odds, a_label, b_label, b_odd_label)


def _keys(result, prefix: str) -> List[str]:
    return [k for k in _mezcla(result).index if k.startswith(prefix)]


def _periods(result, family: str) -> List[str]:
    mez = _mezcla(result)
    keys = pd.Series(mez.index)
    out = []
    for name, p in PERIODS.items():
        if family == "Resultado":
            ok = keys.str.startswith(f"{p}.1x2.").any()
        elif family == "Goles":
            ok = keys.str.startswith(f"{p}.ou.").any()
        elif family == "Hándicap":
            ok = keys.str.startswith(f"{p}.ah.").any()
        elif family in COUNT_FAMILY:
            ok = COUNT_FAMILY[family] in ((result.aux.get("counts") or {}).get(p) or {})
        else:
            ok = p == "ft"
        if ok:
            out.append(name)
    return out


def _agreement_table(result) -> pd.DataFrame:
    mk = result.markets
    ranked_keys = set(mk[(mk["variant"] == "mezcla") & (mk["ranked"].eq(True)) & (mk["market_key"].str.startswith("ft."))]["market_key"])
    sub = mk[mk["market_key"].isin(ranked_keys)]
    if sub.empty:
        return pd.DataFrame()
    piv = sub.pivot_table(index="market_key", columns="variant", values="prob", aggfunc="first")
    mez = sub[sub["variant"] == "mezcla"].drop_duplicates("market_key").set_index("market_key")
    out = pd.DataFrame({"Mercado": mez["label"].reindex(piv.index)})
    for v in ("mezcla", "goles", "xg", "empirico"):
        if v in piv.columns:
            out[VARIANT_LABEL[v]] = piv[v] * 100
    out["Mayor diferencia"] = mez["agreement_gap"].reindex(piv.index) * 100
    return out.reset_index(drop=True)


def _scope_prefix(result, family: str, p: str, key: str) -> tuple:
    home, away = result.home.name, result.away.name
    scope = st.segmented_control("Ámbito", ["Total", home, away], default="Total", required=True, key=key) or "Total"
    if family == "Goles":
        fam = {"Total": "ou", home: "home_totals", away: "away_totals"}[scope]
        return scope, f"{p}.{fam}."
    code = COUNT_FAMILY[family]
    side = {"Total": "total", home: "home", away: "away"}[scope]
    return scope, f"count.{code}_{side}{SUFFIX[p]}."


def _render_resultado(result, p: str, mode: str) -> None:
    home, away = result.home.name, result.away.name
    keys = [f"{p}.1x2.1", f"{p}.1x2.X", f"{p}.1x2.2", f"{p}.dc.1X", f"{p}.dc.12", f"{p}.dc.X2", f"{p}.dnb.1", f"{p}.dnb.2"]
    components.section(f"1X2, doble oportunidad y empate anula · {PERIOD_TEXT[p]}",
                       help="Matriz Dixon-Coles con los goles esperados de arriba. Cuota justa = 1 / probabilidad.")
    _show_market_table(market_table(result, keys), has_odds(result))
    mat = (result.aux.get("mats") or {}).get(p)
    if mat is None:
        return
    with components.pair("res"):
        c1, c2 = st.columns(2)
    with c1:
        components.section("Marcadores más probables", help="Probabilidad (%) de cada marcador exacto (local en filas, visitante en columnas).")
        components.plot(charts.fig_score_matrix(mat, home, away, mode=mode))
    with c2:
        components.section("Los 8 marcadores más probables")
        m = np.asarray(mat)
        flat = [(i, j, float(m[i, j])) for i in range(m.shape[0]) for j in range(m.shape[1])]
        top = sorted(flat, key=lambda x: -x[2])[:8]
        components.data_table(pd.DataFrame({
            "Marcador": [f"{home} {i} - {j} {away}" for i, j, _ in top],
            "Probabilidad": [pr * 100 for _, _, pr in top],
            "Cuota justa": [conf_fair(pr) for _, _, pr in top],
        }), {"Marcador": components.text_col("Marcador", width="medium"), "Probabilidad": components.pct_col("Probabilidad"),
             "Cuota justa": components.odd_col("Cuota justa")})
    if p == "ft":
        with st.expander("Acuerdo entre modelos: mezcla, solo goles, solo xG y lo observado"):
            agr = _agreement_table(result)
            cfg = {"Mercado": components.text_col("Mercado", width="medium")}
            for v in VARIANT_LABEL.values():
                cfg[v] = components.pct_col(v)
            cfg["Mayor diferencia"] = st.column_config.NumberColumn("Mayor diferencia", format="%.1f pts")
            components.data_table(agr, cfg, empty="Sin variantes disponibles.")


def _render_mitades(result) -> None:
    home, away = result.home.name, result.away.name
    order = sorted(_keys(result, "htft.ht_ft."), key=lambda k: -float(_mezcla(result).loc[k, "prob"]))
    components.section("Descanso / Final", help=(
        "Sale de la distribución conjunta primer tiempo × segundo tiempo; su marginal de tiempo completo puede diferir "
        "levemente del modelo directo. El 1X2 y los goles de cada mitad están en Resultado y Goles con el período 1T o 2T."))
    _show_market_table(market_table(result, order), has_odds(result))
    components.section("Ambas mitades")
    _show_market_table(market_table(result, ["htft.both_halves.home", "htft.both_halves.away", "htft.goal_both_halves.yes",
                                               "htft.goal_both_halves.no"]),
                       has_odds(result))


def _count_help(result, code: str, p: str) -> str:
    d = ((result.aux.get("counts") or {}).get(p) or {}).get(code)
    if not d:
        return COUNT_HELP
    q = d.get("quantiles_total") or {}
    home, away = result.home.name, result.away.name
    return (f"Media total {theme.fmt_num(d['total']['mean'], 1)} ({home} {theme.fmt_num(d['home']['mean'], 1)}, "
            f"{away} {theme.fmt_num(d['away']['mean'], 1)}). Cuantiles del total: P05 {q.get(0.05, '—')}, mediana "
            f"{q.get(0.5, '—')}, P95 {q.get(0.95, '—')}. Distribución: {KIND_LABEL.get(d['home']['kind'], d['home']['kind'])} / "
            f"{KIND_LABEL.get(d['away']['kind'], d['away']['kind'])}. Cálculo: {d.get('source', 'promedio')}. " + COUNT_HELP)


def render_ladders(result) -> None:
    mode = theme.current_mode()
    home, away = result.home.name, result.away.name
    # Familia a todo el ancho (nueve opciones no caben junto a otro control en 1024 px); período debajo.
    family = st.segmented_control("Mercado", FAMILIES, default="Goles", required=True, key="lad_family") or "Goles"
    periods = _periods(result, family)
    if family == "Mitades" or len(periods) <= 1:
        period_name = periods[0] if periods else "Completo"
    else:
        period_name = st.segmented_control("Período", periods, default=periods[0], required=True,
                                           key=f"lad_period_{family}") or periods[0]
    p = PERIODS.get(period_name, "ft")
    if family in COUNT_FAMILY and len(periods) < 3:
        st.caption("Períodos sin datos ocultos: para 1T y 2T hacen falta al menos 4 partidos con estadísticas de esa mitad por equipo.")

    if family in ("Resultado", "Goles", "Hándicap"):
        lam = result.aux["lambdas"][p]["mezcla"]
        st.caption(f"Goles esperados ({PERIOD_TEXT[p]}): {home} {theme.fmt_num(lam['lam_home'])} · {away} {theme.fmt_num(lam['lam_away'])}.")

    if family == "Resultado":
        _render_resultado(result, p, mode)
    elif family == "Mitades":
        _render_mitades(result)
    elif family == "Goles":
        scope, prefix = _scope_prefix(result, family, p, key=f"lad_scope_goles")
        who = "del partido" if scope == "Total" else f"de {scope}"
        components.section(f"Goles {who} · {PERIOD_TEXT[p]}", help=LADDER_HELP)
        _ladder_block(result, prefix, mode, y_title="Probabilidad de 'más de'", x_title="Goles (línea)")
        extra = [f"{p}.btts.yes", f"{p}.btts.no", f"{p}.clean_sheet.home", f"{p}.clean_sheet.away",
                 f"{p}.win_to_nil.home", f"{p}.win_to_nil.away"]
        with st.expander("Ambos marcan, portería a cero y gana sin recibir"):
            _show_market_table(market_table(result, extra), has_odds(result))
    elif family == "Hándicap":
        components.section(f"Hándicap asiático · {PERIOD_TEXT[p]}", help=(
            "Línea desde el local: −1.5 significa que el local debe ganar por 2 o más. En líneas enteras la apuesta se "
            "devuelve si el resultado ajustado es empate (columna Nula) y la probabilidad mostrada excluye ese caso. "
            + LADDER_HELP.replace("'más de'", "que el local cubra")))
        _ladder_block(result, f"{p}.ah.", mode, a_label=f"{home} cubre", b_label=f"{away} cubre", side_a="home", side_b="away",
                      y_title="Probabilidad de que el local cubra", x_title=f"Hándicap de {charts._short(home, 20)}",
                      b_odd_label="Cuota casa visitante")
        if p == "ft":
            h3w = sorted(_keys(result, "ft.h3w."), key=lambda k: (parse_key(k)["line"], k[-1]))
            with st.expander("Hándicap a 3 vías (el empate ajustado es un resultado aparte)"):
                _show_market_table(market_table(result, h3w), has_odds(result))
    else:
        code = COUNT_FAMILY[family]
        scope, prefix = _scope_prefix(result, family, p, key=f"lad_scope_{code}")
        noun = family.lower()
        who = "del partido" if scope == "Total" else f"de {scope}"
        title = "Tarjetas amarillas" if code == "cards" else family
        components.section(f"{title} {who} · {PERIOD_TEXT[p]}", help=_count_help(result, code, p) + " " + LADDER_HELP)
        _ladder_block(result, prefix, mode, y_title="Probabilidad de 'más de'", x_title=f"{title} (línea)",
                      approx_note=code == "cards")
        most = [f"count.{code}_1x2{SUFFIX[p]}.1", f"count.{code}_1x2{SUFFIX[p]}.X", f"count.{code}_1x2{SUFFIX[p]}.2"]
        if code == "cards" and p == "ft":
            most += ["count.red_card.yes", "count.red_card.no"]
        label = f"Quién tiene más {noun}" + (" y expulsión" if code == "cards" and p == "ft" else "")
        with st.expander(label):
            _show_market_table(market_table(result, most), has_odds(result))
