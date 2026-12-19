# analysis/shot_profile.py
"""B2 (informativo, no entra al modelo): perfil de remates de cada equipo desde el mapa de tiros de 365Scores.

`chartEvents.events` trae un remate por fila con su xG. Penalti = subtipo 9 (xG fijo 0,79 en los 543 partidos
revisados); gol en propia puerta = subtipo 10 (sin xG). Estado 6 = primer tiempo, 8 = segundo. Un partido sin mapa
de tiros no aporta nada (nulo), nunca ceros. Cada cifra va con su n (partidos con el dato).
"""
from __future__ import annotations

import json
from typing import Dict, Optional

import numpy as np
import pandas as pd

PENALTY, OWN_GOAL = 9, 10
FIRST_HALF, SECOND_HALF = 6, 8
WINDOWS = ("últimos 5", "últimos 10", "en su sede")


def _game(raw: dict) -> dict:
    return (raw.get("general") or {}).get("game") or raw.get("game") or {}


def _xg(v) -> Optional[float]:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(x) else x


def match_stats(raw: dict, is_home: bool) -> Optional[dict]:
    """Cifras de un partido para el equipo (local si `is_home`). None si el partido no trae mapa de tiros."""
    events = ((_game(raw).get("chartEvents") or {}).get("events")) or []
    if not events:
        return None
    me = 1 if is_home else 2
    out = {f"{k}_{s}": 0.0 for k in ("npxg", "xg_ht", "xg_2h") for s in ("for", "against")}
    out.update({f"{k}_{s}": 0 for k in ("np_shots", "penalties") for s in ("for", "against")})
    for e in events:
        side = "for" if e.get("competitorNum") == me else "against"
        sub, xg = e.get("subType"), _xg(e.get("xg"))
        if sub == OWN_GOAL or xg is None:
            continue
        if sub == PENALTY:
            out[f"penalties_{side}"] += 1
        else:
            out[f"npxg_{side}"] += xg
            out[f"np_shots_{side}"] += 1
        if e.get("status") == FIRST_HALF:
            out[f"xg_ht_{side}"] += xg
        elif e.get("status") == SECOND_HALF:
            out[f"xg_2h_{side}"] += xg
    return {k: round(v, 4) if isinstance(v, float) else v for k, v in out.items()}


def _raw_from_bronze(match_id: int) -> Optional[dict]:
    from sqlalchemy import text

    from db.database import engine_bronze

    with engine_bronze.connect() as conn:
        row = conn.execute(text("SELECT raw_json FROM raw_match_data WHERE match_id = :m "
                                "AND endpoint_source = 'general_and_stats_all_periods' ORDER BY id DESC LIMIT 1"),
                           {"m": int(match_id)}).fetchone()
    return json.loads(row[0]) if row else None


def add_shot_stats(sample: pd.DataFrame) -> pd.DataFrame:
    """Las columnas de `match_stats` para cada partido de la muestra (leídas del Bronze guardado); nulo si falta."""
    df = sample.copy()
    rows = []
    for mid, home in zip(df.get("match_id", pd.Series(dtype=float)), df.get("is_home", pd.Series(dtype=float))):
        st = None
        try:
            raw = _raw_from_bronze(int(mid)) if pd.notna(mid) else None
            st = match_stats(raw, bool(int(home))) if raw is not None and pd.notna(home) else None
        except Exception:  # noqa: BLE001 - un dato informativo nunca rompe el análisis
            st = None
        rows.append(st or {})
    extra = pd.DataFrame(rows, index=df.index)
    for col in extra.columns:
        df[col] = extra[col]
    return df


def _mean(df: pd.DataFrame, col: str, nd: int = 2) -> str:
    if col not in df.columns:
        return "sin dato"
    v = pd.to_numeric(df[col], errors="coerce").dropna()
    return "sin dato" if v.empty else f"{v.mean():.{nd}f} (n={len(v)})"


def _ratio(df: pd.DataFrame, num: str, den: str, pct: bool = False) -> str:
    if num not in df.columns or den not in df.columns:
        return "sin dato"
    a, b = pd.to_numeric(df[num], errors="coerce"), pd.to_numeric(df[den], errors="coerce")
    ok = a.notna() & b.notna() & (b > 0)
    if not ok.any():
        return "sin dato"
    r = a[ok].sum() / b[ok].sum()
    return f"{r * 100:.0f} % (n={int(ok.sum())})" if pct else f"{r:.2f} (n={int(ok.sum())})"


METRICS = [
    ("xG sin penaltis", lambda d, s: _mean(d, f"npxg_{s}")),
    ("xG por remate (sin penaltis)", lambda d, s: _ratio(d, f"npxg_{s}", f"np_shots_{s}")),
    ("xG 1T", lambda d, s: _mean(d, f"xg_ht_{s}")),
    ("xG 2T", lambda d, s: _mean(d, f"xg_2h_{s}")),
    ("% remates en el área", lambda d, s: _ratio(d, f"shots_inside_box_{s}", f"total_shots_{s}", pct=True)),
    ("Ocasiones claras", lambda d, s: _mean(d, f"big_chances_{s}", 1)),
]


def profile_cells(sample: pd.DataFrame, venue_is_home: bool) -> Dict[str, Dict[str, str]]:
    """{métrica a favor / en contra: {ventana: texto con n}}. Ventanas: últimos 5, últimos 10 y, dentro de esos 10,
    los partidos en la sede de hoy. `sample` ordenada o no: se ordena por fecha."""
    df = sample.sort_values("match_date", na_position="first") if "match_date" in sample.columns else sample
    last10 = df.tail(10)
    home = pd.to_numeric(last10.get("is_home", pd.Series(np.nan, index=last10.index)), errors="coerce")
    windows = {"últimos 5": df.tail(5), "últimos 10": last10,
               "en su sede": last10[home == (1 if venue_is_home else 0)]}
    out: Dict[str, Dict[str, str]] = {}
    for name, fn in METRICS:
        for side, word in (("for", "a favor"), ("against", "en contra")):
            out[f"{name} {word}"] = {w: fn(d, side) for w, d in windows.items()}
    return out
