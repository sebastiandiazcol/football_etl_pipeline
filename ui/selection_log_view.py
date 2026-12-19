# ui/selection_log_view.py
"""Historial: registro de las selecciones CON VALOR y DIVERSIÓN, liquidadas con 365Scores, con informe por mercado,
tramo de cuota y columna. En tiros, tiros a puerta y faltas: enlace a Opta y «Corregir resultado» para los casos dudosos
(Opta no se descarga ni se copia: el usuario lo mira y corrige a mano)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from analysis import selection_log as SL
from ui import components, theme

HELP = ("Cada análisis de un partido por jugar guarda sus selecciones CON VALOR y DIVERSIÓN (las anteriores del mismo "
        "partido se reemplazan hasta el inicio). Cuando el partido está jugado en la base, se marcan solas como acertada "
        "o fallada con las estadísticas de 365Scores. Un dato que falta queda nulo, nunca como fallo.")
OPTA_NOTE = ("Opta: los mercados de tiros, tiros a puerta y faltas los liquida la casa con datos de Opta (columna "
             "«Resuelto con Opta», según el texto de Kambi). Si el resultado de 365Scores parece dudoso, ábrelo en Opta "
             "y corrígelo abajo.")
OUTCOMES = {"Acertada": 1, "Fallada": 0, "Nula": None}


def _settle_once() -> None:
    if "sel_settled" not in st.session_state:
        try:
            st.session_state["sel_settled"] = SL.settle_pending()
        except Exception:  # noqa: BLE001 - la liquidación nunca rompe la página
            st.session_state["sel_settled"] = None


def _result_text(row) -> str:
    if pd.isna(row["settled_at"]):
        return "pendiente"
    text = {1: "acertada", 0: "fallada"}.get(None if pd.isna(row["outcome"]) else int(row["outcome"]), "nula / sin dato")
    return text + (" (corregida)" if row.get("manual") == 1 else "")


def _view(log: pd.DataFrame) -> pd.DataFrame:
    df = log.copy()
    df["Fecha"] = df["kickoff_utc"].map(components._local_time)
    df["Partido"] = df["home_name"] + " – " + df["away_name"]
    df["Resultado"] = df.apply(_result_text, axis=1)
    df["Resuelto con Opta"] = df["opta_settled"].map(lambda v: "sin dato" if pd.isna(v) else ("sí" if int(v) else "no"))
    df["Opta"] = df["market_key"].map(lambda k: SL.OPTA_URL if SL.needs_opta_check(k) else None)
    df["Valor"] = pd.to_numeric(df["value"], errors="coerce") * 100
    return df.rename(columns={"label": "Selección", "column": "Columna", "odds": "Cuota", "house": "Casa",
                              "last_odds": "Última cuota", "note": "Nota"})


def _report(log: pd.DataFrame) -> None:
    rep = SL.report(log)
    tabs = st.tabs(list(rep))
    for tab, (title, df) in zip(tabs, rep.items()):
        with tab:
            d = df.copy()
            d["% acierto"] = pd.to_numeric(d["% acierto"], errors="coerce") * 100
            d["Retorno"] = pd.to_numeric(d["Retorno"], errors="coerce") * 100
            components.data_table(d, {
                "Grupo": components.text_col(title), "Apuestas": st.column_config.NumberColumn("Liquidadas"),
                "Aciertos": st.column_config.NumberColumn("Aciertos"), "% acierto": components.pct_col("% acierto"),
                "Retorno": components.signed_pct_col("Retorno", help="Ganancia media por apuesta de 1 a la cuota registrada"),
                "Pendientes o nulas": st.column_config.NumberColumn("Pendientes o nulas"),
            })


def _correction(log: pd.DataFrame) -> None:
    cand = log[log["market_key"].map(SL.needs_opta_check)]
    if cand.empty:
        return
    st.markdown("**Corregir resultado** (tiros, tiros a puerta y faltas)")
    rows = cand.to_dict("records")
    keys = [(r["match_id"], r["model_version"], r["market_key"]) for r in rows]
    labels = [f"{r['home_name']} – {r['away_name']} · {r['label']} @ {r['odds']:.2f} · {_result_text(r)}" for r in rows]
    choice = st.selectbox("Selección", labels, key="sel_fix_pick")
    outcome = st.radio("Resultado según Opta", list(OUTCOMES), horizontal=True, key="sel_fix_outcome")
    note = st.text_input("Nota (opcional)", key="sel_fix_note", placeholder="Ej.: Opta cuenta 13 faltas, 365Scores 11")
    st.link_button("Abrir Opta", SL.OPTA_URL, icon=":material/open_in_new:")
    if st.button("Corregir resultado", key="sel_fix_btn", icon=":material/edit:"):
        mid, ver, key = keys[labels.index(choice)]
        SL.correct_result(int(mid), str(ver), str(key), OUTCOMES[outcome], note)
        st.toast("Resultado corregido a mano. No se vuelve a liquidar solo.")
        st.rerun()


def render_selection_log() -> None:
    _settle_once()
    components.section("Registro de selecciones (CON VALOR y DIVERSIÓN)", help=HELP)
    try:
        log = SL.load_log()
    except Exception as e:  # noqa: BLE001
        st.error(f"No se pudo leer el registro de selecciones: {e}")
        return
    if log.empty:
        st.caption("Todavía no hay selecciones registradas. " + HELP)
        return
    done = log[log["settled_at"].notna() & log["outcome"].notna()]
    hits = int(pd.to_numeric(done["outcome"]).sum()) if len(done) else 0
    profit = ((pd.to_numeric(done["odds"]) - 1).where(pd.to_numeric(done["outcome"]) == 1, -1.0)).mean() if len(done) else None
    components.kpi_grid([
        components.mini_tile("Selecciones", f"{len(log)}", theme.plural(log["match_id"].nunique(), "partido", "partidos")),
        components.mini_tile("Liquidadas", f"{len(done)}", f"{len(log) - len(done)} pendientes o nulas"),
        components.mini_tile("Acierto", f"{hits / len(done):.0%}" if len(done) else None, f"{hits} de {len(done)}"),
        components.mini_tile("Retorno", f"{profit:+.1%}" if profit is not None else None, "por apuesta de 1"),
    ])
    st.caption(OPTA_NOTE)
    _report(log)
    components.data_table(_view(log), {
        "Fecha": components.text_col("Fecha"), "Partido": components.text_col("Partido", width="medium"),
        "Selección": components.text_col("Selección", width="large"), "Columna": components.text_col("Columna"),
        "Cuota": components.odd_col("Cuota"), "Casa": components.text_col("Casa"),
        "Última cuota": components.odd_col("Última cuota", help="Última cuota guardada antes del inicio (misma casa)"),
        "Valor": components.signed_pct_col("Valor"), "Resultado": components.text_col("Resultado"),
        "Resuelto con Opta": components.text_col("Resuelto con Opta"),
        "Opta": st.column_config.LinkColumn("Opta", display_text="Ver en Opta"),
        "Nota": components.text_col("Nota"),
    }, height=380)
    _correction(log)
