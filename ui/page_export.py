# ui/page_export.py
"""Exportación: paquete IA (Markdown completo), JSON, ZIP con CSV y utilidad manual para comparar con una cuota."""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from analysis import jornada
from analysis.export_md import build_export
from analysis.dossier import build_zip, dossier_filenames
from core.template import PROMPT
from analysis.sample_guard import blocked_text, football_reasons, started_reason
from ui import components


def _render_ai_export(result) -> None:
    """B4: un .md (≤ 66 KB) en el orden acordado, con el prompt al inicio, y datos_completos.json con todo lo demás."""
    components.section(
        "Archivo para la IA",
        help="Orden: prompt, partido y alineaciones, alertas, bajas, selecciones que pasan, las que fallan un solo filtro, "
             "comparación de equipos, últimos 10 partidos, jugadores, árbitro y calibración. Máximo 66 KB. Todo lo demás "
             "va en datos_completos.json: súbelo junto al .md.",
    )
    try:
        out = build_export(result)
    except Exception as exc:  # noqa: BLE001 - mostrar la causa en vez de una pantalla rota
        st.error(f"No se pudo generar el archivo para la IA: {type(exc).__name__}: {exc}.")
        st.exception(exc)
        return
    md = out["md"]
    payload = json.dumps(out["json"], ensure_ascii=False, indent=1, default=str)
    c1, c2 = st.columns(2)
    with c1:
        st.download_button("Descargar archivo para la IA (.md)", md.encode("utf-8"), file_name=out["filenames"]["md"],
                           mime="text/markdown", width="stretch", type="primary", icon=":material/smart_toy:",
                           key="ai_md")
    with c2:
        st.download_button("Descargar datos_completos.json", payload.encode("utf-8"), file_name=out["filenames"]["json"],
                           mime="application/json", width="stretch", icon=":material/data_object:", key="ai_json")
    st.caption(f"Archivo para la IA: {len(md.encode('utf-8')) // 1024} KB · datos_completos.json: "
               f"{len(payload.encode('utf-8')) // 1024} KB. Versión del modelo: "
               f"{out['json'].get('meta', {}).get('model_version') or 'sin versión'}.")
    with st.expander("Ver y copiar el archivo para la IA", expanded=False):
        st.code(md, language="markdown")


def stored_export(sport: str, match_id, made_at) -> None:
    """Ofrece la versión recalculada sola (alineación oficial) si es más nueva que la que está en pantalla."""
    from core import exports

    new = exports.latest(sport, int(match_id)) if match_id else None
    made = pd.to_datetime(made_at, utc=True, errors="coerce")
    if new is None or (not pd.isna(made) and pd.Timestamp(new["created_at"]) <= made):
        return
    at = pd.Timestamp(new["created_at"]).tz_convert("America/Bogota").strftime("%H:%M")
    st.success(f"Hay una versión recalculada a las {at} (alineación {new['lineup'] or 'sin publicar'}).", icon=":material/update:")
    c1, c2 = st.columns(2)
    c1.download_button("Archivo recalculado (.md)", new["md"].encode("utf-8"), file_name=new["filenames"]["md"], mime="text/markdown",
                       width="stretch", key=f"new_md_{sport}")
    c2.download_button("datos_completos.json recalculado", new["json"].encode("utf-8"), file_name=new["filenames"]["json"],
                       mime="application/json", width="stretch", key=f"new_json_{sport}")


def render_export(result) -> None:
    reasons = football_reasons(result)
    if reasons:
        st.error(blocked_text(reasons), icon=":material/block:")
        _render_odd_calculator(result)
        return
    names = dossier_filenames(result)
    odds = getattr(result, "odds", None)
    stored_export("football", (getattr(result, "aux", None) or {}).get("match_id"), getattr(odds, "fetched_at", None))
    _render_ai_export(result)
    components.section("Otros formatos", help="ZIP con los CSV (partidos, jugadores, tiros, eventos, mercados, señales, "
                                               "rivales, cuotas, valor, historial).")
    st.download_button("ZIP con CSV", build_zip(result), file_name=names["zip"], mime="application/zip", width="stretch",
                       icon=":material/folder_zip:")

    _render_jornada(result)
    _render_odd_calculator(result)


def _render_odd_calculator(result) -> None:
    components.section("Comparar con una cuota que tengas", help="Para cuotas de otras casas o mercados que Rushbet y BetPlay no ofrecen: ingrésala para ver si paga más que la cuota justa del modelo.")
    default_prob = float(result.signals["prob"].iloc[0]) if result.signals is not None and not result.signals.empty else 0.6
    col1, col2 = st.columns(2)
    with col1:
        user_odd = st.number_input("Cuota de la casa", min_value=1.01, max_value=100.0, value=round(max(1.01, 1 / default_prob), 2), step=0.05, key="ev_odd")
    with col2:
        user_prob = st.number_input("Probabilidad del modelo (%)", min_value=0.1, max_value=100.0, value=round(default_prob * 100, 1), step=0.5, key="ev_prob")
    kind, text = ev_message(user_odd, user_prob / 100.0)
    {"success": st.success, "error": st.error, "info": st.info}[kind](text)


EV_EQUAL = 0.005  # |EV| menor que medio punto: la cuota es prácticamente la justa


NO_STAKE = ("Aquí no se sugiere monto: solo lo hay, en la pestaña «Cuotas y valor», para familias de mercado que han pasado la "
            "prueba frente al mercado.")


def ev_message(user_odd: float, p: float):
    """(tipo, texto) de la calculadora. La cuota justa se muestra con 3 decimales para que no parezca igual a la de la
    casa cuando solo lo es al redondear. Compara con el modelo solo y no sabe de qué familia es el mercado: no sugiere
    monto (la regla de `core.validation.gate`: sin familia aprobada no hay monto)."""
    fair = 1.0 / p if p > 0 else float("inf")
    ev = p * user_odd - 1.0
    edge = p - 1.0 / user_odd
    if abs(ev) < EV_EQUAL:
        return "info", (f"La cuota ({user_odd:.2f}) es prácticamente igual a la justa ({fair:.3f}): valor esperado "
                        f"{ev * 100:+.1f}%, sin ventaja real.")
    if ev > 0:
        return "success", (f"La cuota ({user_odd:.2f}) paga más que la justa ({fair:.3f}): valor esperado {ev * 100:+.1f}%, "
                           f"ventaja {edge * 100:+.1f} puntos según el modelo solo. " + NO_STAKE)
    return "error", f"La cuota ({user_odd:.2f}) paga menos que la justa ({fair:.3f}): valor esperado {ev * 100:+.1f}%. Sin ventaja."


def _with_zone(start):
    import pandas as pd

    t = pd.to_datetime(start, errors="coerce") if start else pd.NaT
    return None if pd.isna(t) else t.tz_localize("America/Bogota") if t.tzinfo is None else t


def _render_jornada(result) -> None:
    """Archivo de jornada: junta las candidatas de los partidos analizados en esta sesión y arma dobles entre ellos."""
    components.section("Archivo de jornada", help="Cada partido que analizas en esta sesión se suma aquí con sus mejores candidatas. "
                       "El archivo trae las candidatas de todos y las dobles entre partidos con cuota, probabilidad y costo acumulado.")
    store = st.session_state.setdefault("jornada_entries", {})
    try:
        entry = jornada.entry_from_result(result)
        store[entry["key"]] = entry
    except Exception as exc:  # noqa: BLE001 - la jornada nunca rompe la exportación del partido
        st.warning(f"No se pudo sumar este partido a la jornada: {type(exc).__name__}: {exc}")
    entries = [e for e in store.values() if not started_reason(_with_zone(e.get("start")))]     # los ya empezados no salen
    if not entries:
        st.caption("Aún no hay partidos en la jornada.")
        return
    with_cand = sum(1 for e in entries if e["n_candidates"] > 0)
    st.caption(f"{len(entries)} partidos en la jornada ({with_cand} con candidatas): " + " · ".join(e["match"] for e in entries)
               + ". Analiza otro partido y vuelve a esta pestaña para sumarlo.")
    md = jornada.build_jornada_markdown(entries, prompt=PROMPT)
    c1, c2 = st.columns([3, 1])
    with c1:
        st.download_button("Descargar archivo de jornada (Markdown)", md.encode("utf-8"), file_name=jornada.jornada_filename(entries),
                           mime="text/markdown", width="stretch", icon=":material/calendar_month:")
    with c2:
        if st.button("Vaciar jornada", width="stretch"):
            st.session_state["jornada_entries"] = {}
            st.rerun()
