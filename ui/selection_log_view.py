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
    text += " (corregida)" if row.get("manual") == 1 else ""
    review = row.get("review")
    return text + (" · revisar tarjetas" if isinstance(review, str) and review.startswith("revisar") else "")


def _view(log: pd.DataFrame) -> pd.DataFrame:
    df = log.copy()
    df["Fecha"] = df["kickoff_utc"].map(components._local_time)
    df["Partido"] = df["home_name"] + " – " + df["away_name"]
    df["Resultado"] = df.apply(_result_text, axis=1)
    df["Resuelto con Opta"] = df["opta_settled"].map(lambda v: "sin dato" if pd.isna(v) else ("sí" if int(v) else "no"))
    df["Opta"] = df["market_key"].map(lambda k: SL.OPTA_URL if SL.needs_opta_check(k) else None)
    df["Valor"] = pd.to_numeric(df["value"], errors="coerce") * 100
    retro = pd.to_numeric(df["retro"], errors="coerce").fillna(0) == 1 if "retro" in df else False
    df["Tipo"] = "antes del inicio"
    df.loc[retro, "Tipo"] = "retrospectiva (no cuenta)"
    if "hidden" in df:
        hid = (pd.to_numeric(df["hidden"], errors="coerce").fillna(0) == 1) & ~retro
        df.loc[hid, "Tipo"] = "oculta (aparte): " + df.loc[hid, "hidden_reason"].fillna("sin motivo").astype(str)
    df["Aviso"] = df["review"].where(df["review"].astype(str).str.startswith("revisar"), None) if "review" in df else None
    return df.rename(columns={"label": "Selección", "column": "Columna", "odds": "Cuota", "house": "Casa",
                              "last_odds": "Última cuota", "note": "Nota"})


def _report_table(title: str, df: pd.DataFrame) -> None:
    d = df.copy()
    d["% acierto"] = pd.to_numeric(d["% acierto"], errors="coerce") * 100
    d["Retorno"] = pd.to_numeric(d["Retorno"], errors="coerce") * 100
    components.data_table(d, {
        "Grupo": components.text_col(title), "Partidos": st.column_config.NumberColumn("Partidos"),
        "Apuestas": st.column_config.NumberColumn("Selecciones liquidadas"),
        "Aciertos": st.column_config.NumberColumn("Aciertos"), "% acierto": components.pct_col("% acierto"),
        "Retorno": components.signed_pct_col("Retorno", help="Ganancia media por apuesta de 1 a la cuota registrada"),
        "Pendientes o nulas": st.column_config.NumberColumn("Pendientes o nulas"),
    })


def _report(log: pd.DataFrame, show_hidden: bool) -> None:
    rep = SL.report(log)
    names = list(rep) + (["Ocultas (aparte)"] if show_hidden else [])
    tabs = st.tabs(names)
    for tab, (title, df) in zip(tabs, rep.items()):
        with tab:
            _report_table(title, df)
    if show_hidden:
        with tabs[-1]:
            st.caption("Filas ocultas en el resumen (misma idea, misma opinión o topes de DIVERSIÓN): se liquidan igual "
                       "que las demás, pero su rendimiento va aquí, aparte.")
            hrep = SL.report(log, which="hidden")
            for title in ("Motivo", "Columna", "Mercado"):
                st.markdown(f"**Por {title.lower()}**")
                _report_table(title, hrep[title])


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
    ok = SL.counted(log)
    done = ok[ok["settled_at"].notna() & ok["outcome"].notna()]
    s = SL.summary(log)
    profit = ((pd.to_numeric(done["odds"]) - 1).where(pd.to_numeric(done["outcome"]) == 1, -1.0)).mean() if len(done) else None
    components.kpi_grid([
        components.mini_tile("Partidos", f"{s['settled_matches']} de {s['target_matches']}",
                             f"liquidados · {s['matches']} con selecciones antes del inicio"),
        components.mini_tile("Selecciones", f"{s['selections']}", f"{s['settled']} liquidadas"),
        components.mini_tile("Acierto", f"{s['hits'] / s['settled']:.0%}" if s["settled"] else None, f"{s['hits']} de {s['settled']}"),
        components.mini_tile("Retorno", f"{profit:+.1%}" if profit is not None else None, "por apuesta de 1"),
    ])
    if s["retro_selections"]:
        st.caption(f"Retrospectivas: {s['retro_selections']} selecciones de "
                   f"{theme.plural(s['retro_matches'], 'partido', 'partidos')}, recalculadas después con cuotas "
                   "guardadas. Se muestran en la tabla, pero no cuentan para el rendimiento ni para los "
                   f"{s['target_matches']} partidos.")
    if s["hidden_selections"]:
        acc = f"{s['hidden_hits'] / s['hidden_settled']:.0%}" if s["hidden_settled"] else "sin dato"
        ret = f"{s['hidden_return']:+.1%}" if s["hidden_return"] is not None else "sin dato"
        st.caption(f"Ocultas: {theme.plural(s['hidden_selections'], 'selección', 'selecciones')}, "
                   f"{s['hidden_settled']} liquidadas, acierto {acc}, retorno {ret}. Se guardan y liquidan igual, pero "
                   f"no suman al rendimiento de las visibles ni a los {s['target_matches']} partidos.")
    st.caption(OPTA_NOTE)
    _report(log, show_hidden=bool(s["hidden_selections"]))
    components.data_table(_view(log), {
        "Fecha": components.text_col("Fecha"), "Partido": components.text_col("Partido", width="medium"),
        "Selección": components.text_col("Selección", width="large"), "Columna": components.text_col("Columna"),
        "Cuota": components.odd_col("Cuota"), "Casa": components.text_col("Casa"),
        "Última cuota": components.odd_col("Última cuota", help="Última cuota guardada antes del inicio (misma casa)"),
        "Valor": components.signed_pct_col("Valor"), "Resultado": components.text_col("Resultado"),
        "Resuelto con Opta": components.text_col("Resuelto con Opta"), "Tipo": components.text_col("Tipo"),
        "Aviso": components.text_col("Aviso", width="medium",
                                     help="Tarjetas: eventos del partido frente a estadísticas de 365Scores "
                                          "(sin entrenadores ni suplentes que no jugaron). Se liquida con las estadísticas."),
        "Opta": st.column_config.LinkColumn("Opta", display_text="Ver en Opta"),
        "Nota": components.text_col("Nota"),
    }, height=380)
    _correction(log)
