# analysis/shot_profile.py
"""B2 (informativo, no entra al modelo): perfil de remates de cada equipo desde el mapa de tiros de 365Scores.

`chartEvents.events` trae un remate por fila con su xG. Penalti = subtipo 9 (xG fijo 0,79 en los 543 partidos
revisados); gol en propia puerta = subtipo 10 (sin xG). Estado 6 = primer tiempo, 8 = segundo; prórroga y tanda de penaltis no cuentan. Un partido sin mapa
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


def in_regulation(event: dict) -> bool:
    """El mapa de tiros trae también la prórroga (172, 174) y la tanda de penaltis (11); las estadísticas del partido solo
    cuentan los 90 minutos. Sin estado se da por bueno."""
    return event.get("status") in (None, FIRST_HALF, SECOND_HALF)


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
        if sub == OWN_GOAL or xg is None or not in_regulation(e):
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


HALF_METRICS = [(f"{label} {h}", (lambda col, hk, nd: lambda d, s: _mean(d, f"{col}_{hk}_{s}", nd))(col, hk, nd))
                for label, col, nd in (("Goles", "goals", 2), ("Remates", "total_shots", 1),
                                       ("Tiros a puerta", "shots_on_target", 1), ("Córners", "corners", 1))
                for h, hk in (("1T", "ht"), ("2T", "2h"))]
DISCIPLINE = [("Faltas cometidas", "fouls_for", 1), ("Faltas recibidas", "fouls_against", 1),
              ("Amarillas del equipo", "yellow_cards_for", 2), ("Amarillas del rival", "yellow_cards_against", 2),
              ("Rojas del equipo", "red_cards_for", 2), ("Rojas del rival", "red_cards_against", 2)]


def profile_cells(sample: pd.DataFrame, venue_is_home: bool, metrics=None) -> Dict[str, Dict[str, str]]:
    """{métrica a favor / en contra: {ventana: texto con n}}. Ventanas: últimos 5, últimos 10 y, dentro de esos 10,
    los partidos en la sede de hoy. `sample` ordenada o no: se ordena por fecha."""
    df = sample.sort_values("match_date", na_position="first") if "match_date" in sample.columns else sample
    last10 = df.tail(10)
    home = pd.to_numeric(last10.get("is_home", pd.Series(np.nan, index=last10.index)), errors="coerce")
    windows = {"últimos 5": df.tail(5), "últimos 10": last10,
               "en su sede": last10[home == (1 if venue_is_home else 0)]}
    out: Dict[str, Dict[str, str]] = {}
    for name, fn in (METRICS if metrics is None else metrics):
        for side, word in (("for", "a favor"), ("against", "en contra")):
            out[f"{name} {word}"] = {w: fn(d, side) for w, d in windows.items()}
    if metrics is HALF_METRICS:                       # faltas y tarjetas: ya dicen de quién son
        for name, col, nd in DISCIPLINE:
            out[name] = {w: _mean(d, col, nd) for w, d in windows.items()}
    return out


# ----------------------------------------------------------------------------- según el marcador (B2 paso 2)

STATES = (("ganando", "Ganando"), ("empatando", "Empatando"), ("perdiendo", "Perdiendo"))
ON_TARGET = {0, 2}            # resultado del remate: 0 = Gol, 2 = Atajado (1 Fallado, 3 Poste, 4 Bloqueado)
REGULATION = 90.0


def _shot_minute(t) -> Optional[float]:
    """"45+2'" → 45.02 (para ordenar); "-" o vacío → None."""
    txt = str(t or "").replace("'", "").strip()
    base, _, added = txt.partition("+")
    try:
        return float(base) + (float(added) / 100 if added else 0.0)
    except ValueError:
        return None


def state_stats(raw: dict, is_home: bool) -> Optional[dict]:
    """Por estado del marcador (visto desde el equipo): minutos, goles, xG (con penaltis), remates y tiros a puerta,
    a favor y en contra. Estado de cada remate o gol = el marcador justo antes (un remate en el mismo minuto de un gol
    cuenta con el marcador anterior al gol). Minutos sobre 90 (el añadido se cuenta en el minuto 45 o 90). None si no
    hay mapa de tiros o si los goles de los eventos no reproducen el marcador final."""
    g = _game(raw)
    shots = ((g.get("chartEvents") or {}).get("events")) or []
    hc, ac = g.get("homeCompetitor") or {}, g.get("awayCompetitor") or {}
    if not shots or hc.get("score") is None or ac.get("score") is None:
        return None
    goals = []
    for e in g.get("events") or []:
        if (e.get("eventType") or {}).get("id") != 1 or e.get("gameTime") is None:
            continue
        side = "h" if e.get("competitorId") == hc.get("id") else "a" if e.get("competitorId") == ac.get("id") else None
        if side is None:
            return None
        goals.append((float(e["gameTime"]) + float(e.get("addedTime") or 0) / 100, side))
    goals.sort()
    if (sum(s == "h" for _, s in goals), sum(s == "a" for _, s in goals)) != (int(hc["score"]), int(ac["score"])):
        return None
    me = "h" if is_home else "a"

    def state(at: float) -> str:
        mine = sum(1 for t, s in goals if t < at and s == me)
        theirs = sum(1 for t, s in goals if t < at and s != me)
        return "ganando" if mine > theirs else "perdiendo" if mine < theirs else "empatando"

    out = {k: {"minutes": 0.0, **{f"{m}_{s}": 0 for m in ("goals", "xg", "shots", "sot") for s in ("for", "against")}}
           for k, _ in STATES}
    start, mine, theirs = 0.0, 0, 0
    for t, s in goals + [(REGULATION, None)]:
        end = min(float(int(t)), REGULATION)
        now = "ganando" if mine > theirs else "perdiendo" if mine < theirs else "empatando"
        out[now]["minutes"] += max(0.0, end - start)
        start = max(start, end)
        if s == me:
            mine += 1
        elif s is not None:
            theirs += 1
    for t, s in goals:
        out[state(t)][f"goals_{'for' if s == me else 'against'}"] += 1
    for e in shots:
        if e.get("status") not in (FIRST_HALF, SECOND_HALF) or e.get("subType") == OWN_GOAL:
            continue
        t = _shot_minute(e.get("time"))
        if t is None:
            continue
        side = "for" if e.get("competitorNum") == (1 if is_home else 2) else "against"
        bucket = out[state(t)]
        bucket[f"shots_{side}"] += 1
        bucket[f"xg_{side}"] += _xg(e.get("xg")) or 0.0
        if (e.get("outcome") or {}).get("id") in ON_TARGET:
            bucket[f"sot_{side}"] += 1
    return out


def state_rows(per_match) -> list:
    """Tabla por estado sumando los partidos con dato: minutos totales (n partidos) y tasas por 90 minutos en ese
    estado. 0 minutos en un estado = «sin dato» (nunca 0)."""
    games = [m for m in per_match if m]
    rows = []
    for key, label in STATES:
        mins = sum(m[key]["minutes"] for m in games)
        row = {"Estado": label, "Minutos (n)": f"{mins:.0f} (n={len(games)})" if games else "sin dato"}
        for col, field in (("Goles", "goals"), ("xG", "xg"), ("Remates", "shots"), ("A puerta", "sot")):
            for side, word in (("for", "a favor"), ("against", "en contra")):
                tot = sum(m[key][f"{field}_{side}"] for m in games)
                row[f"{col} {word} /90"] = f"{tot / mins * 90:.2f}" if mins > 0 else "sin dato"
        rows.append(row)
    return rows


def state_rows_for(sample: pd.DataFrame) -> list:
    """`state_rows` de los últimos 10 partidos de la muestra, leídos del Bronze guardado."""
    df = sample.sort_values("match_date", na_position="first") if "match_date" in sample.columns else sample
    per = []
    for mid, home in zip(df.tail(10).get("match_id", []), df.tail(10).get("is_home", [])):
        try:
            raw = _raw_from_bronze(int(mid)) if pd.notna(mid) else None
            per.append(state_stats(raw, bool(int(home))) if raw is not None and pd.notna(home) else None)
        except Exception:  # noqa: BLE001 - informativo
            per.append(None)
    return state_rows(per)
