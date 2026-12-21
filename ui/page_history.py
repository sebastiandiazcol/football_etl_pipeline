# ui/page_history.py
"""Historial: registro de predicciones, liquidación con resultados reales, calibración y exportar / importar (CSV)."""
from __future__ import annotations

import io
from datetime import datetime
from typing import Callable, Optional

import pandas as pd
import streamlit as st

from analysis import tracking
from ui import charts, components, theme
from ui.selection_log_view import render_selection_log

HOW_IT_FILLS = (
    "Cada análisis de un partido programado guarda sus predicciones: un lado por mercado (el más probable, o el que tiene "
    "valor frente a la casa) de los mercados del ranking y de los que tienen cuota. "
    "Cuando ese partido ya está en la base como jugado, cada predicción se liquida sola (acierto o fallo). Re-analizar "
    "un partido aún no jugado reemplaza lo guardado."
)
EPHEMERAL = ("En Streamlit Cloud el disco es efímero: el registro se borra cuando la app se reinicia. Descárgalo en CSV "
             "de vez en cuando y vuelve a importarlo.")
CALIBRATION_HELP = (
    "Las predicciones liquidadas se agrupan por la probabilidad que dio el modelo. Si el modelo está bien calibrado, "
    "cada par de barras mide lo mismo (lo que dijo frente a lo que pasó). Brier: error cuadrático medio (0 es perfecto, "
    "0.25 es lanzar una moneda)."
)


MAX_PER_VISIT = 5              # la tarea programada hace el resto


def _versions_table(log: pd.DataFrame) -> None:
    from analysis.pipeline import model_version

    t = tracking.by_version(log, model_version())
    components.section("Por versión del modelo", help="Cambiar de versión no borra lo anterior: cada versión se mide aparte.")
    components.data_table(pd.DataFrame({
        "Versión": [v + (" (actual)" if c else "") for v, c in zip(t["version"], t["current"])], "Partidos": t["matches"],
        "Predicciones": t["n"], "Liquidadas": t["settled"], "Con cuota": t["priced"], "Brier modelo": t["brier_model"],
        "Brier mercado": t["brier_market"]}), {
        "Brier modelo": st.column_config.NumberColumn("Brier modelo", format="%.3f"),
        "Brier mercado": st.column_config.NumberColumn("Brier mercado", format="%.3f")})


def _settle_once(downloader: Optional[Callable[[int], None]] = None) -> Optional[int]:
    if "hist_settled" not in st.session_state:
        try:
            if downloader is None:
                st.session_state["hist_settled"] = tracking.settle_pending()
            else:
                from core.settle import settle_football

                with st.spinner("Liquidando partidos terminados..."):
                    st.session_state["hist_settled"] = settle_football(limit=MAX_PER_VISIT, download=downloader).settled_rows
        except Exception:  # noqa: BLE001 - la liquidación nunca rompe la página
            st.session_state["hist_settled"] = None
    return st.session_state.get("hist_settled")


def _pending_past_matches(log: pd.DataFrame) -> list:
    if log.empty:
        return []
    pending = log[log["settled_at"].isna()]
    if pending.empty:
        return []
    dates = pd.to_datetime(pending["fixture_date"], errors="coerce")
    past = pending[dates.notna() & (dates < pd.Timestamp(datetime.now()))]
    return sorted({int(m) for m in past["match_id"].dropna()})


def _log_view(log: pd.DataFrame) -> pd.DataFrame:
    df = log.sort_values(["fixture_date", "market_key"], ascending=[False, True], na_position="last")
    outcome = pd.to_numeric(df["outcome"], errors="coerce")
    result = outcome.map({1.0: "Acierto", 0.0: "Fallo"})
    result = result.where(outcome.notna(), df["settled_at"].map(lambda s: "Nula o sin dato" if pd.notna(s) else "Pendiente"))
    # Orden para 1024 px: lo que se consulta (partido, resultado, modelo, cuota, bandera) antes que el detalle
    return pd.DataFrame({
        "Fecha": pd.to_datetime(df["fixture_date"], errors="coerce").dt.strftime("%Y-%m-%d").fillna("—"),
        "Partido": df["home_name"].fillna("?") + " - " + df["away_name"].fillna("?"),
        "Resultado": result,
        "Modelo": components.x100(df["prob"]),
        "Cuota": pd.to_numeric(df["odd"], errors="coerce"),
        "Bandera": df["flag"].fillna("Sin cuota").map(lambda f: components.FLAG_SHORT.get(f, f)),
        "Mercado": df["label"],
        "Casa": df["house"].fillna("—"),
        "Familia": df["family"].map(lambda f: components.FAMILY_LABEL.get(f, f)),
    })


def _family_table(cal: dict) -> None:
    fam = cal["by_family"].copy()
    if not fam.empty:
        fam["family"] = fam["family"].map(lambda f: components.FAMILY_LABEL.get(f, f))
        fam["hit_rate"] = fam["hit_rate"] * 100
        fam["avg_prob"] = fam["avg_prob"] * 100
        fam["roi"] = fam["roi"] * 100
        fam["gap"] = fam["gap"] * 100
    fam = fam[["family", "n", "avg_prob", "hit_rate", "gap", "brier", "brier_model_priced", "brier_market", "roi"]]
    components.section("Por familia", help="Acierto real frente a la probabilidad media que dio el modelo; ROI apostando 1 a la cuota registrada (solo filas con cuota).")
    components.data_table(fam, {
        "family": components.text_col("Familia"), "n": st.column_config.NumberColumn("Predicciones", format="%d"),
        "avg_prob": components.pct_col("Modelo (media)"), "hit_rate": components.pct_col("Acierto"),
        "gap": components.signed_pct_col("Diferencia"), "brier": st.column_config.NumberColumn("Brier", format="%.3f"),
        "brier_model_priced": st.column_config.NumberColumn("Brier modelo (con cuota)", format="%.3f"),
        "brier_market": st.column_config.NumberColumn("Brier mercado", format="%.3f"),
        "roi": components.signed_pct_col("ROI"),
    })


def _flag_table(cal: dict) -> None:
    flag = cal["by_flag"].copy()
    if not flag.empty:
        flag["hit_rate"] = flag["hit_rate"] * 100
        flag["roi"] = flag["roi"] * 100
    components.section("Por bandera", help="¿Las filas marcadas como valor ganaron dinero? ROI apostando 1 a la cuota registrada.")
    components.data_table(flag, {
        "flag": components.text_col("Bandera"), "n": st.column_config.NumberColumn("Predicciones", format="%d"),
        "hit_rate": components.pct_col("Acierto"), "roi": components.signed_pct_col("ROI"),
    })


def _export_import(log: pd.DataFrame) -> None:
    components.section("Exportar e importar", help=EPHEMERAL)
    st.caption(EPHEMERAL)
    c1, c2 = st.columns(2)
    with c1:
        st.download_button("Descargar registro (CSV)", log.to_csv(index=False).encode("utf-8"),
                           file_name="registro_predicciones.csv", mime="text/csv", width="stretch",
                           icon=":material/download:", disabled=log.empty, key="hist_export")
    with c2:
        up = st.file_uploader("Importar registro (CSV)", type=["csv"], key="hist_upload")
        if up is not None and st.button("Importar", key="hist_import", width="stretch"):
            try:
                n = tracking.import_log(pd.read_csv(io.BytesIO(up.getvalue())))
            except Exception as e:  # noqa: BLE001
                st.error(f"No se pudo leer el archivo: {e}")
            else:
                if n:
                    st.session_state.pop("hist_settled", None)
                    st.success(f"{theme.plural(n, 'fila importada', 'filas importadas')}.")
                else:
                    st.warning("El archivo no tiene las columnas del registro (match_id, market_key, prob).")


def calibration_caption(cal: dict) -> str:
    """'n predicciones en m partidos' con la advertencia de que las filas de un partido no son independientes."""
    return (f"{theme.plural(cal['n'], 'predicción liquidada', 'predicciones liquidadas')} en "
            f"{theme.plural(cal.get('n_matches', 0), 'partido', 'partidos')}. Las predicciones de un mismo partido no son "
            "independientes: el tamaño real de la muestra se parece más al número de partidos.")


def render_history(downloader: Optional[Callable[[int], None]] = None) -> None:
    """`downloader(match_id)` baja un partido jugado a la base (el pipeline ETL); si es None solo se liquida lo ya guardado."""
    settled_now = _settle_once(downloader)
    try:
        log = tracking.load_log()
    except Exception as e:  # noqa: BLE001
        st.error(f"No se pudo leer el registro de predicciones: {e}")
        return

    render_selection_log()
    components.section("Registro de predicciones", help=HOW_IT_FILLS)
    if log.empty:
        st.info("Todavía no hay predicciones registradas. " + HOW_IT_FILLS)
        _export_import(log)
        return

    settled = log["settled_at"].notna()
    cal = tracking.calibration(log)
    components.kpi_grid([
        components.mini_tile("Predicciones", f"{len(log)}", "en " + theme.plural(log['match_id'].nunique(), "partido", "partidos")),
        components.mini_tile("Liquidadas", f"{int(settled.sum())}", f"{int((~settled).sum())} pendientes"),
        components.mini_tile("Brier", theme.fmt_num(cal["brier"], 3) if cal["brier"] is not None else None, "0 es perfecto · 0.25 es azar"),
        components.mini_tile("Log loss", theme.fmt_num(cal["log_loss"], 3) if cal["log_loss"] is not None else None, "menor es mejor"),
        components.mini_tile("Con cuota", f"{int(log['odd'].notna().sum())}", "filas comparadas con la casa"),
    ])
    if settled_now:
        st.caption(f"Liquidadas ahora: {theme.plural(settled_now, 'predicción', 'predicciones')} con resultados que ya estaban en la base.")

    pending = _pending_past_matches(log)
    if pending:
        st.caption(f"{theme.plural(len(pending), 'partido ya jugado sigue pendiente', 'partidos ya jugados siguen pendientes')}: se descargan y "
                   "liquidan solos, unos pocos en cada visita, y los que fallan se reintentan después.")
    _versions_table(log)

    if cal["n"]:
        components.section("Calibración", help=CALIBRATION_HELP)
        st.caption(calibration_caption(cal))
        components.plot(charts.fig_calibration(cal["bins"], theme.current_mode()))
        with components.pair("hist_tables"):
            c1, c2 = st.columns(2)
            with c1:
                _family_table(cal)
            with c2:
                _flag_table(cal)
    else:
        st.caption("Aún no hay predicciones liquidadas: la calibración aparece cuando se jueguen los partidos registrados.")

    components.section("Todas las predicciones")
    components.data_table(_log_view(log), {
        "Fecha": components.text_col("Fecha"), "Partido": components.text_col("Partido", width="medium"),
        "Resultado": components.text_col("Resultado"), "Modelo": components.pct_col("Modelo"),
        "Cuota": components.odd_col("Cuota"), "Bandera": components.text_col("Bandera"),
        "Mercado": components.text_col("Mercado", width="medium"), "Casa": components.text_col("Casa"),
        "Familia": components.text_col("Familia"),
    }, height=420)
    _export_import(log)
