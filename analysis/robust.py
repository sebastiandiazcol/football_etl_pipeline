# analysis/robust.py
"""Detección de atípicos a nivel partido (flags con razón) y a nivel métrica (z robusto)."""
from __future__ import annotations

from typing import List, Optional

import numpy as np
import pandas as pd

OUTLIER_MODES = ("marcar", "atenuar", "excluir")
MODE_WEIGHT = {"marcar": 1.0, "atenuar": 0.3, "excluir": 0.0}
Z_THRESHOLD = 3.5
MIN_N_FOR_Z = 5
EARLY_RED_MINUTE = 60
BLOWOUT_MARGIN = 4
EXTRA_TIME_MINUTE = 90

METRIC_COLUMNS = [
    "goals_for", "goals_against", "xg_for", "xg_against",
    "shots_on_target_for", "shots_on_target_against",
    "corners_for", "corners_against", "fouls_for", "yellow_cards_for", "possession_for",
]
COUNT_METRICS = [c for c in METRIC_COLUMNS if c not in ("goals_for", "goals_against", "xg_for", "xg_against")] + [
    "total_shots_for", "total_shots_against", "red_cards_for",
]

FLAG_REASONS = {
    "roja_temprana": "Roja antes del minuto 60",
    "goleada": "Diferencia de 4 o más goles (cuenta completa)",
    "tiempo_extra": "Partido con tiempo extra",
    "sin_stats": "La API no entregó estadísticas",
    "competicion_menor": "Competición menor (amistoso, juvenil o reserva)",
}
# 'sin_stats' tiene tratamiento propio (peso 0 en conteos) y no marca el partido como atípico.
# 'goleada' se marca y se muestra, pero NO baja el peso: un marcador abultado no vuelve atípicos sus tiros ni córners
# (decisión del usuario, 2026-12-18). Medido el 21/12/2026 en 69 455 partidos de liga: bajarle el peso empeora el 1X2 (Brier +0,0037
# con x0,3 y +0,0014 con x0,6) y no mejora los goles. Los valores extremos de cada métrica siguen cubiertos por el z robusto.
OUTLIER_FLAGS = {"roja_temprana", "tiempo_extra", "competicion_menor"}


def robust_z(values: np.ndarray) -> np.ndarray:
    """z robusto = 0.6745 (x − mediana) / MAD. Ceros si n < 5 o sin dispersión."""
    x = np.asarray(values, dtype=float)
    out = np.zeros_like(x)
    valid = ~np.isnan(x)
    if valid.sum() < MIN_N_FOR_Z:
        return out
    xv = x[valid]
    med = np.median(xv)
    mad = np.median(np.abs(xv - med))
    if mad > 0:
        scale = mad / 0.6745
    else:
        mean_abs_dev = np.mean(np.abs(xv - med))
        if mean_abs_dev <= 0:
            return out
        scale = mean_abs_dev * 1.2533
    out[valid] = (xv - med) / scale
    return out


def _col(df: pd.DataFrame, name: str, default=np.nan) -> pd.Series:
    if name in df.columns:
        return df[name]
    return pd.Series(default, index=df.index)


def flag_matches(df: pd.DataFrame, events: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Añade `match_flags` (lista), `flag_reasons` (texto) e `is_outlier_match` (bool)."""
    out = df.copy()
    if out.empty:
        out["match_flags"] = pd.Series(dtype=object)
        out["flag_reasons"] = pd.Series(dtype="string")
        out["is_outlier_match"] = pd.Series(dtype=bool)
        return out

    red_for = pd.to_numeric(_col(out, "first_red_for_minute"), errors="coerce")
    red_against = pd.to_numeric(_col(out, "first_red_against_minute"), errors="coerce")
    early_red = (red_for < EARLY_RED_MINUTE) | (red_against < EARLY_RED_MINUTE)

    margin = (pd.to_numeric(_col(out, "goals_for", 0), errors="coerce").fillna(0)
              - pd.to_numeric(_col(out, "goals_against", 0), errors="coerce").fillna(0)).abs()
    blowout = margin >= BLOWOUT_MARGIN

    extra_ids: set = set()
    if events is not None and not events.empty and {"match_id", "minute"} <= set(events.columns):
        minutes = pd.to_numeric(events["minute"], errors="coerce")
        extra_ids = set(events.loc[minutes > EXTRA_TIME_MINUTE, "match_id"].astype(int).tolist())
    extra_time = out["match_id"].astype(int).isin(extra_ids) if "match_id" in out.columns else pd.Series(False, index=out.index)

    sin_stats = pd.to_numeric(_col(out, "stats_missing", 0), errors="coerce").fillna(0).astype(int) == 1
    minor = pd.to_numeric(_col(out, "competition_tier"), errors="coerce") == 4

    flags: List[List[str]] = []
    for i in out.index:
        f = []
        if bool(early_red.loc[i]):
            f.append("roja_temprana")
        if bool(blowout.loc[i]):
            f.append("goleada")
        if bool(extra_time.loc[i]):
            f.append("tiempo_extra")
        if bool(sin_stats.loc[i]):
            f.append("sin_stats")
        if bool(minor.loc[i]):
            f.append("competicion_menor")
        flags.append(f)

    out["match_flags"] = pd.Series(flags, index=out.index, dtype=object)
    out["flag_reasons"] = ["; ".join(FLAG_REASONS[f] for f in fl) for fl in flags]
    out["is_outlier_match"] = np.array([any(f in OUTLIER_FLAGS for f in fl) for fl in flags], dtype=bool)
    return out


def flag_metric_outliers(df: pd.DataFrame) -> pd.DataFrame:
    """Añade `out_<col>` (bool) para cada métrica presente con |z robusto| > 3.5."""
    out = df.copy()
    for col in METRIC_COLUMNS:
        if col in out.columns:
            z = robust_z(pd.to_numeric(out[col], errors="coerce").to_numpy(dtype=float))
            out[f"out_{col}"] = np.abs(z) > Z_THRESHOLD
    return out


def outlier_weights(df: pd.DataFrame, mode: str) -> pd.Series:
    """Peso por fila según el modo: MODE_WEIGHT[mode] si la fila es atípica, 1.0 si no."""
    factor = MODE_WEIGHT.get(mode, 1.0)
    is_out = _col(df, "is_outlier_match", False).astype(bool)
    return pd.Series(np.where(is_out, factor, 1.0), index=df.index, name="w_out")


def metric_weight(df: pd.DataFrame, w: pd.Series, metric: str, mode: str) -> pd.Series:
    """Peso para una métrica: w × factor si el valor es atípico × 0 si es conteo sin stats."""
    factor = MODE_WEIGHT.get(mode, 1.0)
    weights = pd.Series(np.asarray(w, dtype=float), index=df.index)
    out_col = f"out_{metric}"
    if out_col in df.columns:
        weights = weights * np.where(df[out_col].astype(bool), factor, 1.0)
    if metric in COUNT_METRICS and "stats_missing" in df.columns:
        missing = pd.to_numeric(df["stats_missing"], errors="coerce").fillna(0).astype(int) == 1
        weights = weights * np.where(missing, 0.0, 1.0)
    return weights


def outlier_table(df: pd.DataFrame) -> pd.DataFrame:
    """Tabla legible de partidos con flags: Fecha, Rival, Competición, Sede, Resultado, Motivo."""
    if df.empty or "match_flags" not in df.columns:
        return pd.DataFrame(columns=["Fecha", "Rival", "Competición", "Sede", "Resultado", "Motivo"])
    flagged = df[df["match_flags"].map(lambda f: len(f) > 0)]
    if flagged.empty:
        return pd.DataFrame(columns=["Fecha", "Rival", "Competición", "Sede", "Resultado", "Motivo"])
    dates = pd.to_datetime(_col(flagged, "match_date"), errors="coerce")
    return pd.DataFrame(
        {
            "Fecha": dates.dt.strftime("%Y-%m-%d").fillna("sin fecha"),
            "Rival": _col(flagged, "opponent_name", "Desconocido"),
            "Competición": _col(flagged, "competition_short", "Desconocida"),
            "Sede": np.where(_col(flagged, "is_home", 0).astype(int) == 1, "Local", "Visitante"),
            "Resultado": (
                pd.to_numeric(_col(flagged, "goals_for", 0), errors="coerce").fillna(0).astype(int).astype(str)
                + " - "
                + pd.to_numeric(_col(flagged, "goals_against", 0), errors="coerce").fillna(0).astype(int).astype(str)
            ),
            "Motivo": flagged["flag_reasons"],
        }
    ).reset_index(drop=True)
