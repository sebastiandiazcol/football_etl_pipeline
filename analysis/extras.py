# analysis/extras.py
"""Variables de contexto que se muestran y se exportan pero no alteran las lambdas: H2H, splits local/visitante,
impacto de bajas y rendimiento frente al xG. Sin Streamlit; ninguna salida lleva IDs.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

H2H_COLUMNS = ["Fecha", "Competición", "Local", "Marcador", "Visitante", "córners", "tarjetas"]
SPLIT_COLUMNS = ["Condición", "Partidos", "Goles a favor", "Goles en contra", "xG a favor", "xG en contra",
                 "Córners a favor", "Córners en contra", "Tarjetas", "% goles 1T", "% goles 2T"]
XG_NOTE_THRESHOLD = 2.0  # goles de diferencia acumulada para hablar de sobre/infra rendimiento

_H2H_SQL = """
SELECT f.date_key, f.goals_for, f.goals_against, f.corners_for, f.corners_against,
       f.yellow_cards_for, f.yellow_cards_against,
       t.team_name AS home_name, o.team_name AS away_name, c.competition_name AS competition_name
FROM fact_team_match f
LEFT JOIN dim_team t ON t.team_id = f.team_id
LEFT JOIN dim_team o ON o.team_id = f.opponent_id
LEFT JOIN dim_competition c ON c.competition_id = f.competition_id
WHERE f.is_home = 1 AND ((f.team_id = :a AND f.opponent_id = :b) OR (f.team_id = :b AND f.opponent_id = :a))
"""


def _num(value) -> Optional[float]:
    v = pd.to_numeric(value, errors="coerce")
    return None if pd.isna(v) else float(v)


def _sum_pair(a, b) -> Optional[int]:
    x, y = _num(a), _num(b)
    return None if x is None or y is None else int(x + y)


def head_to_head(home_id: int, away_id: int, before_date=None) -> pd.DataFrame:
    """Partidos entre ambos equipos presentes en Gold (cualquier localía), del más reciente al más antiguo."""
    from db.database import engine_gold

    try:
        df = pd.read_sql(text(_H2H_SQL), engine_gold, params={"a": int(home_id), "b": int(away_id)})
    except SQLAlchemyError:
        return pd.DataFrame(columns=H2H_COLUMNS)
    if df.empty:
        return pd.DataFrame(columns=H2H_COLUMNS)
    df["date"] = pd.to_datetime(df["date_key"].astype("Int64").astype("string"), format="%Y%m%d", errors="coerce")
    if before_date is not None:
        df = df[df["date"].notna() & (df["date"] < pd.Timestamp(before_date).normalize())]
    df = df.sort_values("date", ascending=False, na_position="last")
    rows = []
    for r in df.itertuples(index=False):
        gf, ga = _num(r.goals_for), _num(r.goals_against)
        rows.append({
            "Fecha": r.date.strftime("%Y-%m-%d") if pd.notna(r.date) else "—",
            "Competición": r.competition_name or "—",
            "Local": r.home_name or "—",
            "Marcador": f"{int(gf)} - {int(ga)}" if gf is not None and ga is not None else "—",
            "Visitante": r.away_name or "—",
            "córners": _sum_pair(r.corners_for, r.corners_against),
            "tarjetas": _sum_pair(r.yellow_cards_for, r.yellow_cards_against),
        })
    return pd.DataFrame(rows, columns=H2H_COLUMNS).reset_index(drop=True)


def _wmean(df: pd.DataFrame, w: np.ndarray, col: str) -> float:
    if col not in df.columns or df.empty:
        return float("nan")
    v = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
    ok = np.isfinite(v) & np.isfinite(w) & (w > 0)
    return float(np.sum(v[ok] * w[ok]) / np.sum(w[ok])) if ok.any() else float("nan")


def _wsum(df: pd.DataFrame, w: np.ndarray, col: str) -> float:
    if col not in df.columns or df.empty:
        return float("nan")
    v = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
    ok = np.isfinite(v) & np.isfinite(w) & (w > 0)
    return float(np.sum(v[ok] * w[ok])) if ok.any() else float("nan")


def _split_row(label: str, df: pd.DataFrame, w: np.ndarray) -> dict:
    ht, h2 = _wsum(df, w, "goals_ht_for"), _wsum(df, w, "goals_2h_for")
    halves = ht + h2 if np.isfinite(ht) and np.isfinite(h2) else float("nan")
    return {
        "Condición": label,
        "Partidos": int(len(df)),
        "Goles a favor": _wmean(df, w, "goals_for"),
        "Goles en contra": _wmean(df, w, "goals_against"),
        "xG a favor": _wmean(df, w, "xg_for"),
        "xG en contra": _wmean(df, w, "xg_against"),
        "Córners a favor": _wmean(df, w, "corners_for"),
        "Córners en contra": _wmean(df, w, "corners_against"),
        "Tarjetas": _wmean(df, w, "yellow_cards_for"),
        "% goles 1T": ht / halves if np.isfinite(halves) and halves > 0 else float("nan"),
        "% goles 2T": h2 / halves if np.isfinite(halves) and halves > 0 else float("nan"),
    }


def splits(sample: pd.DataFrame, w: pd.Series) -> pd.DataFrame:
    """Medias ponderadas como local, visitante y total (goles, xG, córners, tarjetas propias) y reparto de goles
    a favor entre 1T y 2T. `w` son los pesos del análisis (recencia × atípicos), alineados con `sample`. Solo partidos
    oficiales: los amistosos y competiciones menores (tier 4) no entran ni cuentan en «Partidos»."""
    if sample is None or sample.empty:
        return pd.DataFrame([{**{c: float("nan") for c in SPLIT_COLUMNS}, "Condición": lbl, "Partidos": 0}
                             for lbl in ("Local", "Visitante", "Total")], columns=SPLIT_COLUMNS)
    weights = np.asarray(w, dtype=float) if w is not None and len(w) == len(sample) else np.ones(len(sample))
    if "competition_tier" in sample.columns:     # sin amistosos ni competiciones menores (tier 4): ni peso ni conteo
        official = (pd.to_numeric(sample["competition_tier"], errors="coerce") != 4).to_numpy()
        sample, weights = sample[official], weights[official]
    home = pd.to_numeric(sample.get("is_home"), errors="coerce").fillna(0).to_numpy() == 1
    rows = [
        _split_row("Local", sample[home], weights[home]),
        _split_row("Visitante", sample[~home], weights[~home]),
        _split_row("Total", sample, weights),
    ]
    return pd.DataFrame(rows, columns=SPLIT_COLUMNS)


def absence_impact(players_raw: pd.DataFrame, unavailable_ids: set, team_id: int) -> dict:
    """Parte de los goles, xG y minutos del equipo en la muestra que aportan los jugadores marcados como baja."""
    out = {"players": [], "goals_share": None, "xg_share": None, "minutes_share": None}
    if players_raw is None or players_raw.empty or "team_id" not in players_raw.columns:
        return out
    team = players_raw[pd.to_numeric(players_raw["team_id"], errors="coerce") == int(team_id)]
    if "position_name" in team.columns:          # cuerpo técnico ("Dirección"): no son jugadores
        team = team[team["position_name"].astype(str) != "Dirección"]
    if team.empty:
        return out
    ids = {int(i) for i in (unavailable_ids or set())}
    is_out = pd.to_numeric(team["player_id"], errors="coerce").isin(ids)
    names = team.loc[is_out, "player_name"].dropna().drop_duplicates().tolist() if "player_name" in team.columns else []
    out["players"] = [str(n) for n in names]
    for col, key in (("goals", "goals_share"), ("xg", "xg_share"), ("minutes_played", "minutes_share")):
        if col not in team.columns:
            continue
        v = pd.to_numeric(team[col], errors="coerce").fillna(0.0)
        total = float(v.sum())
        out[key] = float(v[is_out].sum() / total) if total > 0 else 0.0
    return out


ABSENCE_LOSS = 0.5       # parte de la producción del ausente que el reemplazo no recupera
ABSENCE_MAX_CUT = 0.20   # recorte máximo de los goles esperados del equipo por bajas


def absence_lambda_factor(impact: dict) -> float:
    """Factor sobre los goles esperados de un equipo por sus bajas: 1 − 0.5 × (parte de goles y xG que aportaban),
    con un recorte máximo del 20%. Sin bajas o sin datos: 1.0."""
    shares = [float(impact[k]) for k in ("goals_share", "xg_share")
              if impact and impact.get(k) is not None and np.isfinite(float(impact[k]))]
    if not shares or not (impact.get("players") or []):
        return 1.0
    return float(1.0 - min(ABSENCE_MAX_CUT, ABSENCE_LOSS * float(np.mean(shares))))


def xg_performance(sample: pd.DataFrame) -> dict:
    """Goles − xG acumulado en los partidos con ambos datos (riesgo de regresión a la media)."""
    out = {"goals": None, "xg": None, "diff": None, "matches": 0,
           "note": "Sin xG en la muestra: no se puede comparar goles con xG."}
    if sample is None or sample.empty or "xg_for" not in sample.columns or "goals_for" not in sample.columns:
        return out
    g = pd.to_numeric(sample["goals_for"], errors="coerce")
    x = pd.to_numeric(sample["xg_for"], errors="coerce")
    ok = g.notna() & x.notna()
    if not ok.any():
        return out
    goals, xg = float(g[ok].sum()), float(x[ok].sum())
    diff = goals - xg
    if diff >= XG_NOTE_THRESHOLD:
        note = (f"Marca {diff:.1f} goles más de lo que genera (xG): sobre-rendimiento, "
                "riesgo de regresión a la baja.")
    elif diff <= -XG_NOTE_THRESHOLD:
        note = (f"Marca {abs(diff):.1f} goles por debajo de su xG: infra-rendimiento, "
                "podría mejorar si mantiene las ocasiones.")
    else:
        note = "Goles en línea con su xG."
    return {"goals": int(goals) if goals.is_integer() else goals, "xg": xg, "diff": diff,
            "matches": int(ok.sum()), "note": note}
