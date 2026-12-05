# ui/page_export.py
"""Exportación: dossier IA (Markdown, JSON, ZIP) y utilidad manual para comparar con una cuota."""
from __future__ import annotations

import json

import streamlit as st

from analysis.dossier import build_json, build_markdown, build_zip, dossier_filenames
from analysis.probabilities import calculate_fair_odd
from ui import components


def render_export(result) -> None:
    names = dossier_filenames(result)
    md = build_markdown(result)
    payload = json.dumps(build_json(result), ensure_ascii=False, indent=2, default=str)
    components.section("Dossier para una IA", help="Todo con nombres, sin códigos. El Markdown trae un prompt sugerido al inicio para pegarlo directo en una IA. El ZIP incluye los CSV, el Markdown y el JSON.")
    c1, c2, c3 = st.columns(3)
    with c1:
        st.download_button("Markdown", md.encode("utf-8"), file_name=names["md"], mime="text/markdown", width="stretch", icon=":material/description:")
    with c2:
        st.download_button("JSON", payload.encode("utf-8"), file_name=names["json"], mime="application/json", width="stretch", icon=":material/data_object:")
    with c3:
        st.download_button("ZIP con CSV", build_zip(result), file_name=names["zip"], mime="application/zip", width="stretch", icon=":material/folder_zip:")

    with st.expander("Ver el Markdown para copiar y pegar"):
        st.code(md, language="markdown")

    components.section("Comparar con una cuota que tengas", help="Esta app no obtiene cuotas de casas. Si tienes una, ingrésala para ver si paga más que la cuota justa del modelo.")
    default_prob = float(result.signals["prob"].iloc[0]) if result.signals is not None and not result.signals.empty else 0.6
    col1, col2, col3 = st.columns(3)
    with col1:
        user_odd = st.number_input("Cuota de la casa", min_value=1.01, max_value=100.0, value=round(max(1.01, 1 / default_prob), 2), step=0.05, key="ev_odd")
    with col2:
        user_prob = st.number_input("Probabilidad del modelo (%)", min_value=0.1, max_value=100.0, value=round(default_prob * 100, 1), step=0.5, key="ev_prob")
    with col3:
        bank = st.number_input("Banca total", min_value=1.0, value=1000.0, step=50.0, key="ev_bank")
    p = user_prob / 100.0
    ev = p * user_odd - 1.0
    edge = p - 1.0 / user_odd
    b = user_odd - 1.0
    kelly = max((b * p - (1 - p)) / b, 0.0) if b > 0 else 0.0
    if ev > 0:
        st.success(f"La cuota paga más que la justa ({calculate_fair_odd(p)}): valor esperado {ev * 100:+.1f}%, ventaja {edge * 100:+.1f} puntos. "
                   f"Un cuarto de Kelly sugiere {kelly * 25:.1f}% de la banca ({bank * kelly * 0.25:.2f}).")
    else:
        st.error(f"La cuota paga menos que la justa ({calculate_fair_odd(p)}): valor esperado {ev * 100:+.1f}%. Sin ventaja.")
