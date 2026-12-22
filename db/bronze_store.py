# db/bronze_store.py
"""Qué partidos hay en Bronze y cuáles hay que pedir: un partido terminado y completo no se vuelve a descargar."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, Optional, Tuple

from sqlalchemy.orm import defer

from db import database
from db.models.bronze_models import RawMatchData, _utcnow
from extract.api_client import is_finished

STATS_PERIODS = {"Partido_Completo": None, "Primer_Tiempo": 6, "Segundo_Tiempo": 8}      # periodo -> filterId de la API
SOURCE = "general_and_stats_all_periods"
MAX_ATTEMPTS = 2     # la descarga y un reintento
LATE_H = 48          # bajado más de 48 h después del partido, lo que falta ya no va a llegar: no se reintenta


@dataclass(frozen=True)
class BronzeInfo:
    match_id: int
    complete: Optional[bool]               # None: lo guardado no es un partido terminado
    attempts: int
    scraped_at: datetime                   # UTC
    kickoff: Optional[datetime] = None     # UTC


def _filled(period: Optional[dict]) -> bool:
    return bool((period or {}).get("statistics"))


def is_complete(payload: dict) -> bool:
    """Trae el partido y las estadísticas del total y de cada mitad."""
    stats = payload.get("stats") or {}
    return bool((payload.get("general") or {}).get("game")) and all(_filled(stats.get(p)) for p in STATS_PERIODS)


def _load(raw_json: Optional[str]) -> dict:
    try:
        payload = json.loads(raw_json or "{}")
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _describe(payload: dict) -> Tuple[Optional[int], Optional[datetime]]:
    """(completo, hora de inicio en UTC); (None, None) si no es un partido terminado."""
    game = (payload.get("general") or {}).get("game")
    if not is_finished(game):
        return None, None
    try:
        start = datetime.fromisoformat(game["startTime"])
    except (KeyError, TypeError, ValueError):
        start = None
    known = start is not None and start.tzinfo is not None
    return int(is_complete(payload)), start.astimezone(timezone.utc).replace(tzinfo=None) if known else None


def stored(match_ids: Iterable[int]) -> Dict[int, BronzeInfo]:
    """Lo guardado de esos partidos. A una fila de una versión anterior se le calcula lo que le falta desde su JSON."""
    out: Dict[int, BronzeInfo] = {}
    session = database.SessionBronze()
    try:
        rows = session.query(RawMatchData).options(defer(RawMatchData.raw_json)).filter(
            RawMatchData.match_id.in_([str(int(m)) for m in match_ids])).all()
        for row in rows:
            if row.complete is None:
                row.complete, row.kickoff = _describe(_load(row.raw_json))
            out[int(row.match_id)] = BronzeInfo(int(row.match_id), None if row.complete is None else bool(row.complete),
                                                row.attempts or 1, row.scraped_at, row.kickoff)
        session.commit()
    finally:
        session.close()
    return out


def needs_download(info: Optional[BronzeInfo], now: datetime, retry_after_h: float = 6) -> bool:
    """Se pide lo que no está o no había terminado. Si terminó pero le faltan estadísticas, un único reintento pasadas
    `retry_after_h` horas, y solo si se bajó poco después del partido."""
    if info is None or info.complete is None:
        return True
    if info.complete or info.attempts >= MAX_ATTEMPTS:
        return False
    if info.kickoff is not None and info.scraped_at - info.kickoff > timedelta(hours=LATE_H):
        return False
    return now - info.scraped_at >= timedelta(hours=retry_after_h)


def save(session, match_id: int, general: dict, stats: Dict[str, dict], counts: bool = True) -> dict:
    """Guarda un partido terminado y devuelve lo que quedó guardado. Si ya estaba, es un reintento: suma el intento (salvo
    `counts=False`: faltó una respuesta de la API) y conserva las estadísticas que esta vez no llegaron."""
    row = session.query(RawMatchData).filter_by(match_id=str(match_id)).first()
    old = _load(row.raw_json) if row is not None else {}
    retry = is_finished((old.get("general") or {}).get("game"))
    if retry:
        kept = old.get("stats") or {}
        stats = {p: stats.get(p) if _filled(stats.get(p)) else kept.get(p) or {} for p in STATS_PERIODS}
    if row is None:
        row = RawMatchData(match_id=str(match_id), endpoint_source=SOURCE)
        session.add(row)
    payload = {"general": general, "stats": stats}
    row.raw_json, row.scraped_at = json.dumps(payload), _utcnow()
    row.attempts = (row.attempts or 1) + int(counts) if retry else 1
    row.complete, row.kickoff = _describe(payload)
    session.commit()
    return payload


def raw_json(match_ids: Iterable[int]) -> Dict[int, str]:
    """El JSON guardado de esos partidos, tal cual."""
    session = database.SessionBronze()
    try:
        rows = session.query(RawMatchData.match_id, RawMatchData.raw_json).filter(
            RawMatchData.match_id.in_([str(int(m)) for m in match_ids])).all()
        return {int(match_id): raw for match_id, raw in rows}
    finally:
        session.close()


def put(match_id: int, raw: str, scraped_at: datetime, attempts: int) -> None:
    """Guarda un partido tal como lo bajó otra máquina, en lugar del que hubiera."""
    session = database.SessionBronze()
    try:
        row = session.query(RawMatchData).filter_by(match_id=str(match_id)).first()
        if row is None:
            row = RawMatchData(match_id=str(match_id), endpoint_source=SOURCE)
            session.add(row)
        row.raw_json, row.scraped_at, row.attempts = raw, scraped_at, attempts
        row.complete, row.kickoff = _describe(_load(raw))
        session.commit()
    finally:
        session.close()


def count_attempt(session, match_id: int) -> None:
    """Anota un reintento que no trajo el partido, para no repetirlo en cada visita."""
    row = session.query(RawMatchData).filter_by(match_id=str(match_id)).first()
    if row is not None:
        row.attempts = (row.attempts or 1) + 1
        session.commit()
