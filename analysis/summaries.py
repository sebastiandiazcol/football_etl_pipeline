# analysis/summaries.py
"""Resúmenes tabulares puros (DataFrames) que alimentan el paquete IA y pueden reutilizar las páginas.

Sin Streamlit. Nombres legibles, nunca IDs.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional

import numpy as np
import pandas as pd

from analysis.text import plural

MINUTE_BINS = [(0, 15, "0-15"), (16, 30, "16-30"), (31, 45, "31-45"), (46, 60, "46-60"), (61, 75, "61-75"), (76, 200, "76-90+")]
INSIDE_BOX_DEPTH = 83.0  # profundidad (position_y) desde la que el tiro es dentro del área
KIND_LABEL = {"nb": "Binomial Negativa", "poisson": "Poisson", "none": "sin datos"}
PERIOD_LABEL = {"ft": "Tiempo completo", "ht": "Primer tiempo", "2h": "Segundo tiempo"}
VARIANT_LABEL = {"mezcla": "Mezcla (titular)", "goles": "Solo goles", "xg": "Solo xG"}


def goal_minutes(events: pd.DataFrame, team_id: int, match_ids: Optional[Iterable[int]] = None) -> pd.DataFrame:
    """Goles marcados y recibidos por tramo de 15 minutos. Un gol sin minuto conocido no entra en ningún tramo."""
    scored = [0] * len(MINUTE_BINS)
    conceded = [0] * len(MINUTE_BINS)
    if events is not None and not events.empty and "is_goal" in events.columns:
        ev = events[pd.to_numeric(events["is_goal"], errors="coerce").fillna(0).astype(int) == 1]
        if match_ids is not None:
            ev = ev[ev["match_id"].isin(list(match_ids))]
        for r in ev.itertuples(index=False):
            if pd.isna(r.minute):
                continue
            minute = float(r.minute)
            for i, (lo, hi, _label) in enumerate(MINUTE_BINS):
                if lo <= minute <= hi:
                    if int(r.team_id) == int(team_id):
                        scored[i] += 1
                    else:
                        conceded[i] += 1
                    break
    return pd.DataFrame({"Tramo": [b[2] for b in MINUTE_BINS], "Marcados": scored, "Recibidos": conceded})


def shots_by_player(shots: pd.DataFrame, min_shots: int = 3) -> pd.DataFrame:
    """Resumen de finalización por jugador: tiros, a puerta, goles, xG, xG por tiro y % dentro del área."""
    cols = ["Jugador", "Equipo", "Tiros", "A puerta", "Goles", "xG", "xG por tiro", "Dentro del área (%)"]
    if shots is None or shots.empty:
        return pd.DataFrame(columns=cols)
    s = shots.copy()
    s["xg"] = pd.to_numeric(s["xg"], errors="coerce").fillna(0.0)
    s["inside"] = pd.to_numeric(s["position_y"], errors="coerce") >= INSIDE_BOX_DEPTH
    g = s.groupby(["player_name", "team_name"], sort=False).agg(
        Tiros=("xg", "size"), **{"A puerta": ("is_on_target", "sum")}, Goles=("is_goal", "sum"), xG=("xg", "sum"), inside=("inside", "mean")
    ).reset_index()
    g = g[g["Tiros"] >= min_shots].copy()
    g["xG por tiro"] = (g["xG"] / g["Tiros"]).round(3)
    g["Dentro del área (%)"] = (g["inside"] * 100).round(1)
    g["xG"] = g["xG"].round(2)
    g = g.rename(columns={"player_name": "Jugador", "team_name": "Equipo"})
    for c in ("Tiros", "A puerta", "Goles"):
        g[c] = g[c].astype(int)
    return g.sort_values(["xG", "Tiros"], ascending=False)[cols].reset_index(drop=True)


def top_scores(mat: np.ndarray, home: str, away: str, n: int = 8) -> pd.DataFrame:
    flat = [(h, a, float(mat[h, a])) for h in range(mat.shape[0]) for a in range(mat.shape[1])]
    flat.sort(key=lambda t: t[2], reverse=True)
    rows = [{"Marcador": f"{home} {h} - {a} {away}", "Probabilidad": p, "Cuota justa": round(1.0 / p, 2) if p > 0 else None} for h, a, p in flat[:n]]
    return pd.DataFrame(rows)


def score_matrix_table(mat: np.ndarray, home: str, away: str, max_goals: int = 4) -> pd.DataFrame:
    n = min(max_goals + 1, mat.shape[0])
    rows = []
    for h in range(n):
        row = {f"{home} \\ {away}": str(h)}
        for a in range(n):
            row[str(a)] = f"{mat[h, a] * 100:.1f}%"
        rows.append(row)
    return pd.DataFrame(rows)


def count_summary(aux: dict, home: str, away: str) -> pd.DataFrame:
    """Medias, cuantiles y distribución elegida por familia de conteo y período."""
    rows = []
    for period, fams in (aux.get("counts") or {}).items():
        for _fam, d in fams.items():
            q = d.get("quantiles_total", {})
            rows.append({
                "Período": PERIOD_LABEL.get(period, period), "Métrica": d.get("label", _fam),
                "Media total": round(float(d["total"]["mean"]), 2),
                f"Media {home}": round(float(d["home"]["mean"]), 2), f"Media {away}": round(float(d["away"]["mean"]), 2),
                "P05 total": q.get(0.05), "P50 total": q.get(0.5), "P95 total": q.get(0.95),
                f"Distribución {home}": KIND_LABEL.get(d["home"].get("kind"), d["home"].get("kind")),
                f"Distribución {away}": KIND_LABEL.get(d["away"].get("kind"), d["away"].get("kind")),
            })
    cols = ["Período", "Métrica", "Media total", f"Media {home}", f"Media {away}", "P05 total", "P50 total", "P95 total",
            f"Distribución {home}", f"Distribución {away}"]
    return pd.DataFrame(rows, columns=cols)


def lambda_table(aux: dict, home: str, away: str) -> pd.DataFrame:
    rows = []
    for period, variants in (aux.get("lambdas") or {}).items():
        for variant, d in variants.items():
            rows.append({
                "Período": PERIOD_LABEL.get(period, period), "Variante": VARIANT_LABEL.get(variant, variant),
                f"λ {home}": round(float(d["lam_home"]), 2), f"λ {away}": round(float(d["lam_away"]), 2),
                "Peso efectivo (Σw)": round(float((d.get("n_eff_home", 0) + d.get("n_eff_away", 0)) / 2), 1),
                "Disponible": "sí" if d.get("available", True) else "no (prior)",
            })
    return pd.DataFrame(rows)


def executive_summary(result) -> Dict[str, object]:
    lam = result.aux["lambdas"]["ft"]["mezcla"]
    sig = result.signals
    top = [] if sig is None or sig.empty else sig.head(3).to_dict(orient="records")
    info = result.match_info or {}

    def _bajas(side: str) -> str:
        b = info.get(side) or {}
        if not info.get("has_lineups"):
            return "sin información"
        return f"{plural(len(b.get('missing', [])), 'baja', 'bajas')}, {plural(len(b.get('doubtful', [])), 'duda', 'dudas')}"

    return {
        "lam_home": float(lam["lam_home"]), "lam_away": float(lam["lam_away"]),
        "top_signals": top,
        "bajas_home": _bajas("home"), "bajas_away": _bajas("away"),
        "n_home": int(result.home.n_available), "n_away": int(result.away.n_available),
        "kish_home": float(result.home.n_kish), "kish_away": float(result.away.n_kish),
        "strength_used": bool(result.strength_used),
        "n_warnings": len(result.warnings),
        "outlier_mode": result.settings.outlier_mode,
    }
