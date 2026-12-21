# analysis/freshness.py
"""¿Están frescas las cuotas y la alineación para la hora del partido?

Cuanto más cerca del inicio, más rápido envejece una consulta: las cuotas se mueven con las alineaciones y la
alineación probable pasa a confirmada cerca de una hora antes. `check` dice si conviene volver a consultar.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import pandas as pd

# (horas hasta el inicio como máximo, antigüedad máxima de la consulta en minutos)
MAX_AGE_BY_WINDOW = ((3.0, 30.0), (24.0, 360.0), (float("inf"), 1440.0))
LINEUP_CONFIRM_MINUTES = 75.0


def _utc(value) -> Optional[datetime]:
    if value is None:
        return None
    try:
        t = pd.Timestamp(value)
    except (ValueError, TypeError):
        return None
    if pd.isna(t):
        return None
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return t.to_pydatetime()


def max_age_minutes(hours_to_kickoff: Optional[float]) -> float:
    if hours_to_kickoff is None:
        return MAX_AGE_BY_WINDOW[-1][1]
    for limit, age in MAX_AGE_BY_WINDOW:
        if hours_to_kickoff <= limit:
            return age
    return MAX_AGE_BY_WINDOW[-1][1]


def check(fetched_at, kickoff, lineup_probable: Optional[bool] = None, now: Optional[datetime] = None) -> dict:
    """{age_min, to_kickoff_min, limit_min, stale, lineup_pending, message}. `message` vacío si todo está fresco.

    `lineup_probable`: True si la alineación aún es probable (no confirmada), None si no hay alineación.
    Un partido ya empezado no se marca como viejo (no hay nada que reconsultar antes del inicio).
    """
    now = now or datetime.now(timezone.utc)
    fetched, start = _utc(fetched_at), _utc(kickoff)
    age = (now - fetched).total_seconds() / 60.0 if fetched else None
    to_kick = (start - now).total_seconds() / 60.0 if start else None
    limit = max_age_minutes(None if to_kick is None else to_kick / 60.0)
    started = to_kick is not None and to_kick <= 0
    stale = bool(age is not None and not started and age > limit)
    lineup_pending = bool(lineup_probable and to_kick is not None and 0 < to_kick <= LINEUP_CONFIRM_MINUTES)
    parts = []
    if stale:
        when = f"faltan {_span(to_kick)} para el inicio" if to_kick is not None else "hora de inicio desconocida"
        parts.append(f"las cuotas se consultaron hace {_span(age)} ({when}; a esta distancia conviene que tengan menos de {_span(limit)})")
    if lineup_pending:
        parts.append(f"faltan {_span(to_kick)} y aún no está la alineación oficial, que suele salir una hora antes")
    message = ("Vuelve a consultar antes de apostar: " + "; ".join(parts) + ".") if parts else ""
    return {"age_min": age, "to_kickoff_min": to_kick, "limit_min": limit, "stale": stale, "lineup_pending": lineup_pending,
            "message": message}


def _span(minutes: Optional[float]) -> str:
    if minutes is None:
        return "tiempo desconocido"
    minutes = abs(float(minutes))
    if minutes < 90:
        return f"{minutes:.0f} min"
    if minutes < 48 * 60:
        return f"{minutes / 60:.1f} h"
    return f"{minutes / 1440:.1f} días"


def check_result(result, now: Optional[datetime] = None) -> dict:
    """`check` con los datos de un resultado de análisis."""
    info = getattr(result, "match_info", None) or {}
    odds = getattr(result, "odds", None)
    fetched = getattr(odds, "fetched_at", None) if odds is not None and getattr(odds, "status", None) == "ok" else None
    kickoff = info.get("start_time") or getattr(result, "fixture_date", None)
    probable = None
    if info:                                   # sin alineación publicada también está pendiente la oficial
        blocks = [info.get(s) or {} for s in ("home", "away")]
        probable = any(b.get("is_probable") for b in blocks) or not all(b.get("starting") for b in blocks)
    return check(fetched, kickoff, probable, now)
