# ui/page_export.py
"""Exportación: paquete IA (Markdown completo), JSON, ZIP con CSV y utilidad manual para comparar con una cuota."""
from __future__ import annotations

import json

import streamlit as st

from analysis import jornada
from analysis.export_md import build_export
from analysis.dossier import build_json, build_markdown, build_zip, dossier_filenames, package_stats, suggested_prompt
from ui import components


def _render_ai_export(result) -> None:
    """B4: un .md (≤ 60 KB) en el orden acordado, con el prompt al inicio, y datos_completos.json con todo lo demás."""
    components.section(
        "Archivo para la IA",
        help="Orden: prompt, partido y alineaciones, alertas, bajas, selecciones que pasan, las que fallan un solo filtro, "
             "comparación de equipos, últimos 10 partidos, jugadores, árbitro y calibración. Máximo 60 KB. Todo lo demás "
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


def render_export(result) -> None:
    names = dossier_filenames(result)
    _render_ai_export(result)
    components.section(
        "Formatos anteriores (paquete IA)",
        help="Un solo archivo Markdown con todo el contexto: resumen ejecutivo, índice, partido y ajustes, bajas, cuotas y valor, "
             "océanos azules, señales, últimos partidos por mitad, H2H, splits, impacto de bajas, rendimiento vs xG, árbitro, liga y "
             "corrección entre ligas, rivales, atípicos, metodología, lambdas, mercados con intervalo, escaleras de líneas, marcadores, "
             "conteos, jugadores, tiros por jugador, otras cuotas de la casa, movimiento de cuota, calibración histórica, advertencias y glosario. "
             "Nombres reales, sin identificadores. Pégalo directo en una IA: el prompt sugerido va al inicio.",
    )
    size_label = st.radio("Archivo", ["Completo", "Candidatas", "Compacto"], horizontal=True, key="pkg_size",
                          help="Completo (por defecto): el anexo con todas las tablas, escaleras y otras cuotas. Candidatas: resumen, bajas, "
                               "candidatas filtradas por tu perfil y contexto de los dos equipos. Compacto: vista intermedia anterior.")
    include_json = st.checkbox("Incluir apéndice con los datos en JSON dentro del Markdown (más pesado, más exacto)", value=False, key="pkg_json")
    size = size_label.lower()
    try:
        md = build_markdown(result, include_json=include_json, size=size)
    except Exception as exc:  # noqa: BLE001 - mostrar la causa en vez de una pantalla rota
        st.error(f"No se pudo generar el archivo {size}: {type(exc).__name__}: {exc}. "
                 "Prueba otro archivo y comparte este mensaje para corregirlo.")
        st.exception(exc)
        return
    stats = package_stats(md)
    file_name = names["md_candidatas"] if size == "candidatas" else names["md"]
    st.download_button(f"Descargar {size_label.lower()} (Markdown)", md.encode("utf-8"), file_name=file_name, mime="text/markdown",
                       width="stretch", type="primary", icon=":material/smart_toy:")
    st.caption(f"Archivo {size}: {stats['kb']} KB · unos {stats['tokens']:,} tokens. "
               f"Abajo puedes copiarlo con un clic (botón en la esquina del bloque).".replace(",", "."))

    with st.expander("Ver y copiar el paquete", expanded=False):
        st.code(md, language="markdown")

    components.section("Otros formatos", help="JSON estructurado para programas; ZIP con los CSV (partidos, jugadores, tiros, eventos, mercados, señales, rivales, cuotas, valor, historial) más el Markdown y el JSON.")
    payload = json.dumps(build_json(result), ensure_ascii=False, indent=2, default=str)
    c1, c2 = st.columns(2)
    with c1:
        st.download_button("JSON", payload.encode("utf-8"), file_name=names["json"], mime="application/json", width="stretch", icon=":material/data_object:")
    with c2:
        st.download_button("ZIP con CSV", build_zip(result), file_name=names["zip"], mime="application/zip", width="stretch", icon=":material/folder_zip:")

    _render_jornada(result)

    components.section("Comparar con una cuota que tengas", help="Para cuotas de otras casas o mercados que Rushbet y BetPlay no ofrecen: ingrésala para ver si paga más que la cuota justa del modelo.")
    default_prob = float(result.signals["prob"].iloc[0]) if result.signals is not None and not result.signals.empty else 0.6
    col1, col2, col3 = st.columns(3)
    with col1:
        user_odd = st.number_input("Cuota de la casa", min_value=1.01, max_value=100.0, value=round(max(1.01, 1 / default_prob), 2), step=0.05, key="ev_odd")
    with col2:
        user_prob = st.number_input("Probabilidad del modelo (%)", min_value=0.1, max_value=100.0, value=round(default_prob * 100, 1), step=0.5, key="ev_prob")
    with col3:
        bank = st.number_input("Banca total", min_value=1.0, value=1000.0, step=50.0, key="ev_bank")
    kind, text = ev_message(user_odd, user_prob / 100.0, bank)
    {"success": st.success, "error": st.error, "info": st.info}[kind](text)


EV_EQUAL = 0.005  # |EV| menor que medio punto: la cuota es prácticamente la justa


def ev_message(user_odd: float, p: float, bank: float):
    """(tipo, texto) de la calculadora. La cuota justa se muestra con 3 decimales para que no parezca igual a la de la
    casa cuando solo lo es al redondear."""
    fair = 1.0 / p if p > 0 else float("inf")
    ev = p * user_odd - 1.0
    edge = p - 1.0 / user_odd
    b = user_odd - 1.0
    kelly = max((b * p - (1 - p)) / b, 0.0) if b > 0 else 0.0
    if abs(ev) < EV_EQUAL:
        return "info", (f"La cuota ({user_odd:.2f}) es prácticamente igual a la justa ({fair:.3f}): valor esperado "
                        f"{ev * 100:+.1f}%, sin ventaja real.")
    if ev > 0:
        return "success", (f"La cuota ({user_odd:.2f}) paga más que la justa ({fair:.3f}): valor esperado {ev * 100:+.1f}%, "
                           f"ventaja {edge * 100:+.1f} puntos. Un cuarto de Kelly sugiere {kelly * 25:.1f}% de la banca "
                           f"({bank * kelly * 0.25:.2f}).")
    return "error", f"La cuota ({user_odd:.2f}) paga menos que la justa ({fair:.3f}): valor esperado {ev * 100:+.1f}%. Sin ventaja."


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
    entries = list(store.values())
    if not entries:
        st.caption("Aún no hay partidos en la jornada.")
        return
    with_cand = sum(1 for e in entries if e["n_candidates"] > 0)
    st.caption(f"{len(entries)} partidos en la jornada ({with_cand} con candidatas): " + " · ".join(e["match"] for e in entries)
               + ". Analiza otro partido y vuelve a esta pestaña para sumarlo.")
    md = jornada.build_jornada_markdown(entries, prompt=suggested_prompt())
    c1, c2 = st.columns([3, 1])
    with c1:
        st.download_button("Descargar archivo de jornada (Markdown)", md.encode("utf-8"), file_name=jornada.jornada_filename(entries),
                           mime="text/markdown", width="stretch", icon=":material/calendar_month:")
    with c2:
        if st.button("Vaciar jornada", width="stretch"):
            st.session_state["jornada_entries"] = {}
            st.rerun()
