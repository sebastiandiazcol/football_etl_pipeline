# analysis/sample_guard.py
"""Bloqueo de la exportación: base del historial caída, muestra que baja sin explicación o partido ya empezado.

- `history_problem`: si hay base externa configurada y no responde, el historial NO es «cero»: es desconocido.
- `record_shortfall`: el récord que publica 365Scores (victorias + derrotas) dice cuántos partidos debería haber guardados.
- `check_drop`: recuerda la muestra más alta vista de cada equipo, árbitro o registro; si ahora hay menos, lo dice.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional

import pandas as pd
from sqlalchemy import bindparam, text

TABLE = "sample_log"
_DDL = (f"CREATE TABLE IF NOT EXISTS {TABLE} (sport VARCHAR(16) NOT NULL, season VARCHAR(16) NOT NULL, "
        "item VARCHAR(120) NOT NULL, n INTEGER NOT NULL, checked_at VARCHAR(32) NOT NULL, "
        "PRIMARY KEY (sport, season, item))")
RECORD_TOLERANCE = 1      # el récord puede actualizarse antes de que el detalle del partido esté disponible


def started_reason(start, now=None, status_group: Optional[int] = None) -> Optional[str]:
    """Motivo si el partido ya empezó (por la hora o por el estado de la API) o si no se conoce la hora de inicio."""
    from analysis.dossier import bogota_text

    if status_group is not None and int(status_group) != 2:
        return "el partido ya empezó o terminó, según 365Scores"
    t = pd.to_datetime(start, errors="coerce", utc=True) if start is not None else pd.NaT
    if pd.isna(t):
        return "no se conoce la hora de inicio, así que no se puede comprobar que el partido no haya empezado"
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    now = now.tz_localize("UTC") if now.tzinfo is None else now
    return f"el partido ya empezó: inicio {bogota_text(t)}" if now >= t else None


def history_problem() -> Optional[str]:
    """Motivo si la base externa está configurada y no responde; None si responde o si no se usa base externa."""
    from db import database

    if database.TRACKING_ERROR:
        return database.TRACKING_ERROR
    if not database.TRACKING_IS_EXTERNAL:
        return None
    try:
        with database.engine_tracking.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - cualquier fallo deja el historial en «desconocido»
        return database.tracking_reason(exc)
    return None


def expected_games(record: Optional[str]) -> Optional[int]:
    """«20-14-2» (victorias, derrotas, prórroga perdida) son 36 partidos."""
    try:
        return sum(int(x) for x in str(record).split("-")) if record else None
    except ValueError:
        return None


def record_shortfall(name: str, record: Optional[str], stored: int, known_missing: int = 0) -> Optional[str]:
    """Motivo si hay menos partidos guardados que los del récord y la diferencia no son los que ya se sabe que faltan."""
    want = expected_games(record)
    if want is None or want - int(stored) - int(known_missing) <= RECORD_TOLERANCE:
        return None
    return f"{name}: {stored} partidos guardados y su récord ({record}) dice {want}"


def check_drop(engine, sport: str, season, samples: Dict[str, int], labels: Optional[Dict[str, str]] = None,
               now=None) -> List[str]:
    """Compara cada muestra con la más alta vista antes. Devuelve los que bajaron; si subió, guarda el nuevo máximo."""
    samples = {str(k): int(v) for k, v in samples.items() if v is not None}
    if not samples:
        return []
    season, stamp = str(season), pd.Timestamp(now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    key = {"s": sport, "t": season}
    with engine.begin() as conn:
        conn.execute(text(_DDL))
        rows = conn.execute(text(f"SELECT item, n FROM {TABLE} WHERE sport = :s AND season = :t AND item IN :i")
                            .bindparams(bindparam("i", expanding=True)), {**key, "i": list(samples)}).all()
        seen = {r[0]: int(r[1]) for r in rows}
        for item, n in samples.items():
            if n > seen.get(item, -1):
                conn.execute(text(f"INSERT INTO {TABLE} (sport, season, item, n, checked_at) VALUES (:s, :t, :i, :n, :c) "
                                  "ON CONFLICT (sport, season, item) DO UPDATE SET n = excluded.n, "
                                  "checked_at = excluded.checked_at"), {**key, "i": item, "n": n, "c": stamp})
    return [f"{(labels or {}).get(i, i)}: la muestra bajó de {seen[i]} a {n} sin explicación"
            for i, n in samples.items() if i in seen and n < seen[i]]


def football_reasons(result, now=None) -> List[str]:
    """Motivos para no exportar nada de un partido de fútbol (empezó o no hay historial); lista vacía si se puede."""
    info = getattr(result, "match_info", None) or {}
    start = info.get("start_time")
    if not start and getattr(result, "fixture_date", None) is not None:      # hora local de la cartelera, sin zona
        start = pd.Timestamp(result.fixture_date)
        start = start.tz_localize("America/Bogota") if start.tzinfo is None else start
    started = started_reason(start, now)
    if started:
        return [started]
    problem = history_problem()
    return [problem] if problem else []


def football_drops(result, now=None) -> List[str]:
    """Muestra que bajó sin explicación: el archivo sale, pero sin selecciones y con el motivo arriba (`core.quality`)."""
    from analysis import tracking
    from db import database

    try:
        log = tracking.load_log()
        samples, labels = {"liquidadas": int(log["settled_at"].notna().sum())}, {"liquidadas": "Predicciones liquidadas"}
        prof = (getattr(result, "referee", None) or {}).get("profile")
        if prof:
            key = f"arbitro:{prof['name']}"[:120]
            samples[key], labels[key] = int(prof["matches"]), f"Árbitro {prof['name']}"
        return check_drop(database.engine_tracking, "football", "todas", samples, labels, now)
    except Exception as exc:  # noqa: BLE001 - sin poder comprobar la muestra no se exporta
        return [f"no se pudo comprobar el historial: {database.tracking_reason(exc)}"]


def blocked_text(reasons: List[str]) -> str:
    return "Exportación bloqueada: " + "; ".join(reasons) + "."
