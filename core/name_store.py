# core/name_store.py
"""Equivalencias de nombres guardadas (casa de apuestas a jugador), con ID, confianza y fecha, en la base del historial.

También guarda lo que se excluyó y por qué. Una equivalencia guardada solo se reutiliza si el jugador sigue en una de las
dos plantillas y sigue siendo el único candidato (`core.names.resolve`)."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Dict, Iterable, Optional

from sqlalchemy import text

from core import names as N

log = logging.getLogger(__name__)
TABLE = "player_name_map"
_DDL = (f"CREATE TABLE IF NOT EXISTS {TABLE} (sport VARCHAR(16) NOT NULL, house_key VARCHAR(120) NOT NULL, "
        "teams VARCHAR(40) NOT NULL, house_name VARCHAR(160), player_id BIGINT, player_name VARCHAR(160), team_id BIGINT, "
        "confidence REAL, method VARCHAR(80), reason VARCHAR(200), participant_id BIGINT, first_seen VARCHAR(32), "
        "last_seen VARCHAR(32), PRIMARY KEY (sport, house_key, teams))")


def _engine(engine):
    if engine is not None:
        return engine
    from db import database

    return database.engine_tracking


def _teams(team_ids: Iterable[int]) -> str:
    return "-".join(str(t) for t in sorted({int(t) for t in team_ids}))


def load(sport: str, team_ids: Iterable[int], engine=None) -> Dict[str, dict]:
    """{nombre normalizado de la casa: {"player_id", "team_id", ...}} de los dos equipos, sean o no del mismo partido."""
    ids = [int(t) for t in team_ids]
    try:
        with _engine(engine).begin() as conn:
            conn.execute(text(_DDL))
            rows = conn.execute(text(f"SELECT house_key, player_id, team_id, confidence, last_seen FROM {TABLE} WHERE sport = :s "
                                     "AND reason IS NULL AND player_id IS NOT NULL AND team_id IN (:a, :b) ORDER BY last_seen"),
                                {"s": sport, "a": ids[0], "b": ids[-1]}).mappings().all()
    except Exception as exc:  # noqa: BLE001 - sin equivalencias guardadas se resuelve de nuevo
        log.warning("No se leyeron las equivalencias de nombres: %s", type(exc).__name__)
        return {}
    return {r["house_key"]: dict(r) for r in rows}


def save(sport: str, team_ids: Iterable[int], matches: Iterable[N.Match], engine=None, now: Optional[datetime] = None) -> int:
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [dict(sport=sport, house_key=N.key(m.house_name)[:120], teams=_teams(team_ids), house_name=m.house_name[:160],
                 player_id=m.player_id, player_name=m.player_name, team_id=m.team_id, confidence=m.confidence, method=m.method,
                 reason=None if m.ok else m.reason[:200], participant_id=m.participant_id, stamp=stamp) for m in matches]
    rows = list({r["house_key"]: r for r in rows}.values())
    if not rows:
        return 0
    cols = "house_name, player_id, player_name, team_id, confidence, method, reason, participant_id".split(", ")
    try:
        with _engine(engine).begin() as conn:
            conn.execute(text(_DDL))
            conn.execute(text(f"INSERT INTO {TABLE} (sport, house_key, teams, {', '.join(cols)}, first_seen, last_seen) VALUES "
                              f"(:sport, :house_key, :teams, {', '.join(':' + c for c in cols)}, :stamp, :stamp) "
                              "ON CONFLICT (sport, house_key, teams) DO UPDATE SET "
                              + ", ".join(f"{c} = excluded.{c}" for c in cols) + ", last_seen = excluded.last_seen"), rows)
    except Exception as exc:  # noqa: BLE001 - el archivo se arma igual; se resolverá otra vez la próxima
        log.warning("No se guardaron las equivalencias de nombres: %s", type(exc).__name__)
        return 0
    return len(rows)
