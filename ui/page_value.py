# ui/page_value.py
"""Cuotas y valor: modelo frente a Rushbet / BetPlay en una tabla única con filtros y un gráfico.

Sin cuotas explica por qué (partido no programado, búsqueda desactivada, casa sin respuesta, partido no encontrado)
y, si el partido no se encontró, ofrece elegirlo a mano entre los candidatos del mismo día.
"""
from __future__ import annotations

from typing import Callable, Optional

import pandas as pd
import streamlit as st

from analysis.odds import missing_text
from analysis.value import unmapped_offers, value_guard
from ui import charts, components, theme

ODDS_EVENT_KEY = "odds_event_id"
VALUE_HELP = (
    "Una fila por mercado con cuota: la mejor entre Rushbet y BetPlay. Ventaja = probabilidad del modelo menos la de la "
    "casa sin margen. EV = probabilidad × cuota − 1. EV pesimista usa el límite inferior del intervalo del 90%. "
    "Valor firme: EV pesimista > 0 y nivel distinto de Baja. Valor posible: EV con la probabilidad mezclada (modelo + "
    "mercado) > 2%. Sin intervalo: ventaja aparente, sin intervalo para confirmarla. Revisar: el modelo contradice mucho "
    "al mercado. " + components.SIN_PRUEBA_NOTE + " " + components.FIRM_NOTE + " Opinión: la idea de fondo de la fila; " + components.STAKE_NOTE
)
CHART_HELP = (
    "Punto azul: probabilidad del modelo con su intervalo del 90%. Rombo naranja: probabilidad de la casa sin margen. "
    "Se muestran las 20 filas filtradas con mejor EV pesimista, de arriba abajo."
)


def _default_refresh() -> None:
    st.session_state.pop("analysis_cache", None)


def _refresh_button(on_refresh: Optional[Callable[[], None]], key: str) -> None:
    if st.button("Actualizar cuotas", key=key, icon=":material/refresh:"):
        (on_refresh or _default_refresh)()
        st.rerun()


def _choose_event(candidates: list) -> None:
    """Selector manual del partido en la casa: fija `odds_event_id` y el análisis se recalcula con él."""
    options = [c for c in candidates if c.get("event_id") is not None]
    if not options:
        st.caption("Las casas no tienen partidos parecidos ese día.")
        return

    def _pick() -> None:
        chosen = st.session_state.get("val_event_pick")
        if chosen is not None:
            st.session_state[ODDS_EVENT_KEY] = chosen["event_id"]
            st.session_state.pop("analysis_cache", None)

    st.selectbox("Partido en la casa", options, index=None, format_func=components.candidate_label, key="val_event_pick",
                 placeholder="Elige el partido correcto", on_change=_pick)


def _no_odds(result, on_refresh) -> bool:
    """Muestra el motivo cuando no hay cuotas utilizables. Devuelve True si no hay nada más que mostrar."""
    odds = result.odds
    if odds is None:
        if not result.is_scheduled:
            st.info("Las cuotas solo se buscan para partidos programados. Este partido ya empezó o terminó, así que no "
                    "hay cuotas que comparar.")
        elif not result.settings.fetch_odds:
            st.info("La búsqueda de cuotas está desactivada en la barra lateral ('Buscar cuotas').")
        else:
            st.warning("Rushbet y BetPlay no respondieron. Prueba de nuevo en un momento.")
            _refresh_button(on_refresh, "val_refresh_none")
        return True
    if odds.status == "sin_partido":
        st.warning("No se encontró este partido en Rushbet ni en BetPlay con la fecha y los nombres de los equipos. "
                   "Si está en la lista, elígelo a mano.")
        _choose_event(odds.candidates or [])
        return True
    if odds.status != "ok":
        detail = missing_text(odds) or "el servicio de cuotas no contestó"
        st.warning(f"Rushbet y BetPlay no respondieron ({detail}). Prueba de nuevo en un momento.")
        _refresh_button(on_refresh, "val_refresh_fail")
        return True
    return False


def _status_row(result, on_refresh) -> None:
    c1, c2 = st.columns([4, 1])
    with c1:
        st.caption(components.odds_status_text(result))
    with c2:
        if st.session_state.get(ODDS_EVENT_KEY) is not None:
            if st.button("Emparejar automáticamente", key="val_auto", width="stretch"):
                st.session_state.pop(ODDS_EVENT_KEY, None)
                st.session_state.pop("analysis_cache", None)
                st.rerun()
        else:
            _refresh_button(on_refresh, "val_refresh_ok")


def value_view(value: pd.DataFrame) -> pd.DataFrame:
    """Tabla de presentación (porcentajes × 100) ordenada por bandera y EV pesimista."""
    v = value.assign(_f=value["flag"].map(lambda f: components.FLAGS.index(f) if f in components.FLAGS else len(components.FLAGS)))
    v = v.sort_values(["_f", "ev_low"], ascending=[True, False], na_position="last", kind="stable").reset_index(drop=True)
    fair = pd.to_numeric(v["fair_market"], errors="coerce")
    stake = pd.to_numeric(v["stake_quarter_kelly"], errors="coerce") if "stake_quarter_kelly" in v.columns else pd.Series(0.0, index=v.index)
    return pd.DataFrame({
        "Mercado": v["label"],
        "Bandera": v["flag"].map(lambda f: components.FLAG_SHORT.get(f, f)),
        "Cuota": pd.to_numeric(v["odd"], errors="coerce"),
        "Modelo": components.x100(v["prob"]),
        "Casa sin margen": components.x100(fair),
        "Ventaja": components.x100(v["edge"]),
        "EV pesimista": components.x100(v["ev_low"]),
        "Apuesta": components.x100(stake.where(stake > 0)),  # vacía en las filas que no llevan monto
        "Opinión": v["opinion"] if "opinion" in v.columns else "—",
        "EV": components.x100(v["ev"]),
        "Intervalo 90%": [theme.fmt_band(a, b) for a, b in zip(v["p05"], v["p95"])],
        "Casa": v["house"],
        "Nivel": v["tier"],
        "Exige": components.x100(_col(v, "required_prob")),
        "Costo": components.x100(_col(v, "cost")),
        "Observado": [_observed(r) for r in v.to_dict("records")],
        "Acuerdo": [_agreement(r) for r in v.to_dict("records")],
    })


def _col(v: pd.DataFrame, name: str) -> pd.Series:
    return pd.to_numeric(v[name], errors="coerce") if name in v.columns else pd.Series(float("nan"), index=v.index)


def _observed(r: dict) -> str:
    """Aciertos en partidos oficiales, local + visitante: «12 de 17 · 9 de 15»."""
    parts = []
    for side in ("home", "away"):
        n = pd.to_numeric(r.get(f"obs_{side}_n"), errors="coerce")
        parts.append(f"{int(r.get(f'obs_{side}_hits') or 0)} de {int(n)}" if pd.notna(n) and n > 0 else "—")
    return " · ".join(parts) if any(p != "—" for p in parts) else "—"


def _agreement(r: dict) -> str:
    of = pd.to_numeric(r.get("agreement_of"), errors="coerce")
    return f"{int(r.get('agreement') or 0)} de {int(of)}" if pd.notna(of) and of > 0 else "—"


# Orden pensado para 1024 px: el mercado queda fijo a la izquierda y lo decisivo (bandera, cuota, modelo, mercado,
# ventaja, EV pesimista, apuesta) va primero; opinión, EV, intervalo, casa y nivel quedan a la derecha.
VALUE_CONFIG = {
    "Mercado": components.text_col("Mercado", width=240, help="Los mercados de una mitad llevan delante 1T: o 2T:.", pinned=True),
    "Bandera": components.text_col("Bandera", width=104, help="Firme, Posible, Sin prueba, Sin intervalo, Revisar o Sin valor. " + components.FIRM_NOTE),
    "Cuota": components.odd_col("Cuota", help="Mejor cuota entre Rushbet y BetPlay."),
    "Modelo": components.pct_col("Modelo", help="Probabilidad del modelo."),
    "Casa sin margen": components.pct_col("Prob. casa", help="Probabilidad de la casa quitando su margen. Vacío si la oferta es de un solo lado."),
    "Ventaja": components.points_col("Ventaja", help="Modelo menos casa sin margen."),
    "EV pesimista": components.signed_pct_col("EV pesim.", help="EV con el límite inferior del intervalo del 90%."),
    "Apuesta": components.pct_col(components.STAKE_LABEL, help=components.STAKE_LABEL + ". " + components.STAKE_NOTE, width=150),
    "Opinión": components.text_col("Opinión", help="La idea de fondo de la fila. Filas con la misma opinión son una sola apuesta."),
    "EV": components.signed_pct_col("EV", help="Valor esperado por unidad apostada con la probabilidad del modelo."),
    "Intervalo 90%": components.text_col("Intervalo 90%"),
    "Casa": components.text_col("Casa"),
    "Nivel": components.text_col("Nivel"),
    "Exige": components.pct_col("Exige", help="Probabilidad que exige la cuota para no perder a la larga: 1 / cuota."),
    "Costo": components.signed_pct_col("Costo", help="Prob. de la casa sin margen × cuota − 1: lo que cuesta apostar si la casa tiene razón. "
                                                     "−3% es barato, −10% es caro."),
    "Observado": components.text_col("Observado", help="Partidos oficiales de la muestra en los que se habría cumplido: local · visitante."),
    "Acuerdo": components.text_col("Acuerdo", help="Cuántas fuentes (modelo, casa sin margen, observado) superan lo que exige la cuota."),
}


_ORDER = ["Mercado", "Bandera", "Cuota", "Exige", "Modelo", "Casa sin margen", "Observado", "Acuerdo", "Costo"]
VALUE_CONFIG = {k: VALUE_CONFIG[k] for k in _ORDER + [k for k in VALUE_CONFIG if k not in _ORDER]}


def _compact_config() -> dict:
    """Celular: mercado estrecho y, justo al lado, lo que decide (cuota, EV pesimista, bandera); el resto, deslizando."""
    first = ["Mercado", "Cuota", "Costo", "Acuerdo", "EV pesimista", "Bandera", "Modelo", "Casa sin margen", "Ventaja", "Apuesta"]
    cfg = {k: VALUE_CONFIG[k] for k in first + [k for k in VALUE_CONFIG if k not in first]}
    cfg["Mercado"] = components.text_col("Mercado", width=150, help="Los mercados de una mitad llevan delante 1T: o 2T:.", pinned=True)
    cfg["Bandera"] = components.text_col("Bandera", width=96)
    return cfg


def _filters(value: pd.DataFrame) -> pd.DataFrame:
    fams = [f for f in components.FAMILY_LABEL if f in set(value["family"])]
    periods = [p for p in ("FT", "1T", "2T") if p in set(value["period"])]
    houses = sorted(set(value["house"].dropna()))
    c1, c2, c3 = st.columns([2, 1.2, 1.2])
    with c1:
        fam_sel = st.multiselect("Familia", fams, format_func=lambda f: components.FAMILY_LABEL.get(f, f), key="val_fam",
                                 placeholder="Todas las familias")
    with c2:
        per_sel = st.pills("Período", periods, selection_mode="multi", default=periods,
                           format_func=lambda p: components.PERIOD_LABEL.get(p, p), key="val_period")
    with c3:
        house = st.selectbox("Casa con la mejor cuota", ["Cualquiera"] + houses, key="val_house")
    c4, c5 = st.columns([3, 1.2])
    with c4:
        flags = st.pills("Bandera", components.FLAGS, selection_mode="multi", default=components.FLAGS, key="val_flags")
    with c5:
        niche = st.toggle("Solo mercados nicho", value=False, key="val_niche",
                          help="Córners, tarjetas, faltas, tiros, mitades, goles por equipo, hándicap y jugadores.")
        leads = st.toggle("Una fila por opinión", value=False, key="val_leads",
                          help="Muestra solo la mejor fila de cada opinión con valor (la que lleva el monto).")
    view = value
    if fam_sel:
        view = view[view["family"].isin(fam_sel)]
    view = view[view["period"].isin(per_sel or [])]
    if house != "Cualquiera":
        view = view[view["house"] == house]
    view = view[view["flag"].isin(flags or [])]
    if niche:
        view = view[view["niche"].astype(bool)]
    if leads and "opinion_lead" in view.columns:
        view = view[view["opinion_lead"].astype(bool)]
    return view


def counts_line(value: pd.DataFrame) -> str:
    """'**2** valor firme · **1** valor posible · … · 12 mercados con cuota · 3 opiniones con valor'."""
    counts = value["flag"].value_counts()
    parts = [f"**{int(counts.get(f, 0))}** {f.lower()}" for f in components.FLAGS]
    parts.append(theme.plural(len(value), "mercado con cuota", "mercados con cuota"))
    if "opinion_lead" in value.columns:
        parts.append(theme.plural(int(value["opinion_lead"].astype(bool).sum()), "opinión con valor", "opiniones con valor"))
    return " · ".join(parts)


def render_value(result, on_refresh: Optional[Callable[[], None]] = None) -> None:
    mode = theme.current_mode()
    if _no_odds(result, on_refresh):
        return
    _status_row(result, on_refresh)
    value = result.value
    if value is None or value.empty:
        st.info("La casa publica cuotas para este partido, pero ninguna coincide con un mercado del modelo.")
    else:
        for w in value_guard(value)["warnings"]:
            st.warning(w, icon=":material/warning:")
        st.markdown(counts_line(value))
        components.section("Modelo frente a la casa", help=VALUE_HELP)
        view = _filters(value)
        if view.empty:
            st.caption("Ningún mercado con esos filtros.")
        else:
            components.data_table(value_view(view), _compact_config() if components.is_compact() else VALUE_CONFIG,
                                  height=min(38 + 35 * len(view), 520))
            notes = [components.STAKE_NOTE]
            if view["flag"].isin(["Valor firme", "Valor posible"]).any():
                notes.append(components.FIRM_NOTE)
            if (view["flag"] == "Sin prueba").any():
                notes.append(components.SIN_PRUEBA_NOTE)
            if (view["flag"] == "Sin intervalo").any():
                notes.append(components.SIN_INTERVALO_NOTE)
            if view["approx"].astype(bool).any():
                notes.append(components.APPROX_NOTE)
            if (view["flag"] == "Revisar").any():
                notes.append(components.REVISAR_NOTE)
            for n in notes:
                st.caption(n)
            components.section(f"Modelo y casa: {theme.plural(min(len(view), 20), 'mercado', 'mercados')} con mejor EV pesimista",
                               help=CHART_HELP)
            components.plot(charts.fig_model_vs_market(view, mode, compact=components.is_compact()))

    movement = getattr(result, "odds_movement", None)
    if movement is not None and not movement.empty:
        with st.expander("Movimiento de cuota entre análisis"):
            labels = result.markets.drop_duplicates("market_key").set_index("market_key")["label"]
            mv = movement.assign(Mercado=movement["market_key"].map(labels).fillna(movement["market_key"]),
                                 Cambio=pd.to_numeric(movement["change_pct"], errors="coerce"))  # ya en %
            components.data_table(mv.rename(columns={"house": "Casa", "first_odd": "Primera", "last_odd": "Última"}), {
                "Mercado": components.text_col("Mercado", width="large"), "Casa": components.text_col("Casa"),
                "Primera": components.odd_col("Primera cuota"), "Última": components.odd_col("Última cuota"),
                "Cambio": components.signed_pct_col("Cambio"),
            })
    other = unmapped_offers(result.odds.odds)
    if not other.empty:
        with st.expander(f"Otras cuotas de la casa que el modelo no cubre ({len(other)})"):
            components.data_table(other.rename(columns={"house": "Casa", "criterion": "Mercado", "odd": "Cuota"}), {
                "Mercado": components.text_col("Mercado", width="large"), "Casa": components.text_col("Casa"),
                "Cuota": components.odd_col("Cuota"),
            }, height=360)
