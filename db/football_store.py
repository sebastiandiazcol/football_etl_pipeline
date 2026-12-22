# db/football_store.py
"""Datos de fútbol compartidos entre el PC y la nube, en una base aparte de la del registro (`FOOTBALL_STORE_URL`).

Lo que baja una máquina queda aquí y la otra lo trae en vez de pedirlo otra vez a 365Scores: el JSON de cada partido
terminado, comprimido (unos 20 KB), y los resultados de las ligas sin huecos. Silver y Gold no se comparten: cada máquina los
rehace con sus propios controles. De dos copias vale la más nueva. Sin `FOOTBALL_STORE_URL` no hace nada.
"""
from __future__ import annotations

import gzip
import json
import logging
import time
from typing import Callable, Iterable, List, Optional

from sqlalchemy import (BigInteger, Boolean, Column, DateTime, Integer, LargeBinary, MetaData, Table, Text, create_engine, func,
                        select)
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from db import bronze_store, database
from db.models.gold_models import LeagueResult
from extract.api_client import StopRun

log = logging.getLogger(__name__)

NAME = "la base compartida"
RETRY_PAUSE_S = 1.0      # Neon tarda en despertar: un segundo intento después de esta espera
RETRY_S = 30.0           # tras un fallo no se vuelve a probar antes

_META = MetaData()
MATCHES = Table(
    "football_bronze", _META,
    Column("match_id", BigInteger, primary_key=True, autoincrement=False),
    Column("home_id", BigInteger), Column("away_id", BigInteger), Column("competition_id", BigInteger), Column("start_utc", Text),
    Column("payload", LargeBinary, nullable=False),          # gzip del JSON de Bronze
    Column("complete", Boolean, nullable=False), Column("attempts", Integer, nullable=False),
    Column("scraped_at", DateTime, nullable=False))
LEAGUE = Table("football_league_result", _META, *[
    Column(c.name, c.type, primary_key=c.primary_key, autoincrement=False, nullable=c.nullable) for c in LeagueResult.__table__.columns])

_engine: Optional[Engine] = None
_configured = False                    # ya se buscó la dirección
_ready = False                         # ya se crearon las tablas
_problem: Optional[str] = None
_failed_at = 0.0


class StoreUnavailable(StopRun):
    """La base compartida está configurada y no responde. Lo que hay allá es desconocido, no «nada»: descargarlo todo otra vez
    sería pedir a la API lo que ya se pidió. El texto no trae nada de la conexión."""


def set_store_engine(engine: Optional[Engine]) -> None:
    """Pruebas y simulaciones: usar esa base; con None, ninguna."""
    global _engine, _configured, _ready, _problem
    _engine, _configured, _ready, _problem = engine, True, False, None


def store_engine() -> Optional[Engine]:
    """La base compartida; None si no está configurada."""
    if not _configured:
        url = database._tracking_url("FOOTBALL_STORE_URL")
        try:
            engine = create_engine(url, pool_pre_ping=True, pool_recycle=300,
                                   connect_args={**database._PG_ARGS, "connect_timeout": 10}) if url else None
        except (SQLAlchemyError, ValueError):
            engine = None
        if url and engine is None:
            raise StoreUnavailable("FOOTBALL_STORE_URL no es una dirección válida")
        set_store_engine(engine)
    return _engine


def problem() -> Optional[str]:
    """Por qué falló la última consulta; None si respondió o si no se ha usado."""
    return _problem


def _ask(work: Callable):
    """`work(conexión)` en una transacción de la base compartida, con un segundo intento."""
    global _ready, _problem, _failed_at
    if _problem and time.monotonic() - _failed_at < RETRY_S:
        raise StoreUnavailable(_problem)
    engine, reason = store_engine(), ""
    for attempt in (1, 2):
        try:
            with engine.begin() as conn:
                if not _ready:
                    _META.create_all(conn)
                out = work(conn)
            _ready, _problem = True, None
            return out
        except (SQLAlchemyError, OSError) as exc:
            reason = database.tracking_reason(exc, NAME)
            log.warning("Intento %d: %s (%s)", attempt, reason, type(exc).__name__)
        if attempt == 1:
            time.sleep(RETRY_PAUSE_S)
    _problem, _failed_at = reason, time.monotonic()
    raise StoreUnavailable(reason)


def _upsert(table: Table, rows: List[dict], stamp: str) -> None:
    """Agrega o reemplaza. Una copia más vieja no pisa la que otra máquina haya subido mientras tanto."""
    def work(conn):
        insert = (postgresql if conn.dialect.name == "postgresql" else sqlite).insert(table)
        new = insert.excluded
        conn.execute(insert.on_conflict_do_update(index_elements=["match_id"], where=new[stamp] > table.c[stamp],
                                                  set_={c.name: new[c.name] for c in table.columns if not c.primary_key}), rows)
    if rows:
        _ask(work)


# ----------------------------------------------------------------------------
# Partidos
# ----------------------------------------------------------------------------
def _match_row(info: bronze_store.BronzeInfo, raw_json: str) -> dict:
    game = json.loads(raw_json)["general"]["game"]
    return {"match_id": info.match_id, "home_id": (game.get("homeCompetitor") or {}).get("id"),
            "away_id": (game.get("awayCompetitor") or {}).get("id"), "competition_id": game.get("competitionId"),
            "start_utc": info.kickoff.isoformat() if info.kickoff else None, "payload": gzip.compress(raw_json.encode("utf-8")),
            "complete": info.complete, "attempts": info.attempts, "scraped_at": info.scraped_at}


def push_matches(match_ids: Iterable[int]) -> int:
    """Sube del Bronze local esos partidos terminados, salvo los que allá tienen una copia igual o más nueva. Devuelve cuántos."""
    if store_engine() is None:
        return 0
    here = {m: info for m, info in bronze_store.stored(match_ids).items() if info.complete is not None}
    if not here:
        return 0
    there = {m: at for m, at in _ask(lambda conn: conn.execute(
        select(MATCHES.c.match_id, MATCHES.c.scraped_at).where(MATCHES.c.match_id.in_(list(here)))).all())}
    newer = [m for m, info in here.items() if m not in there or info.scraped_at > there[m]]
    rows = [_match_row(here[m], raw) for m, raw in bronze_store.raw_json(newer).items()]
    _upsert(MATCHES, rows, "scraped_at")
    return len(rows)


def pull_matches(match_ids: Iterable[int]) -> List[int]:
    """Trae a Bronze local los partidos que aquí no están o de los que allá hay una copia más nueva. Devuelve cuáles."""
    ids = [int(m) for m in match_ids]
    if not ids or store_engine() is None:
        return []
    rows = _ask(lambda conn: conn.execute(
        select(MATCHES.c.match_id, MATCHES.c.payload, MATCHES.c.scraped_at, MATCHES.c.attempts).where(MATCHES.c.match_id.in_(ids))).all())
    here = bronze_store.stored(ids)
    new = [r for r in rows if r.match_id not in here or r.scraped_at > here[r.match_id].scraped_at]
    for r in new:
        bronze_store.put(r.match_id, gzip.decompress(r.payload).decode("utf-8"), r.scraped_at, r.attempts)
    return [r.match_id for r in new]


# ----------------------------------------------------------------------------
# Ligas: allá solo hay ligas sin huecos
# ----------------------------------------------------------------------------
def push_league_results(competition_id: int) -> int:
    """Sube los resultados de la liga que allá falten o estén más viejos. Una liga con huecos no se sube: la otra máquina la
    daría por completa. Devuelve cuántos."""
    from analysis.league_table import league_ready

    if store_engine() is None or not league_ready(competition_id):
        return 0
    there = {m: at for m, at in _ask(lambda conn: conn.execute(
        select(LEAGUE.c.match_id, LEAGUE.c.fetched_at).where(LEAGUE.c.competition_id == int(competition_id))).all())}
    with database.engine_gold.connect() as conn:
        here = conn.execute(select(LeagueResult.__table__).where(LeagueResult.competition_id == int(competition_id))).mappings().all()
    rows = [dict(r) for r in here if r["match_id"] not in there or r["fetched_at"] > there[r["match_id"]]]
    _upsert(LEAGUE, rows, "fetched_at")
    return len(rows)


def pull_league_results(competition_id: int, after: Optional[str] = None) -> List[dict]:
    """Los resultados de la liga que hay allá; ninguno si todos se consultaron a la hora `after` o antes."""
    if store_engine() is None:
        return []

    def work(conn) -> List[dict]:
        same = LEAGUE.c.competition_id == int(competition_id)
        last = conn.execute(select(func.max(LEAGUE.c.fetched_at)).where(same)).scalar()
        if last is None or (after is not None and last <= after):
            return []
        return [dict(r) for r in conn.execute(select(LEAGUE).where(same)).mappings()]
    return _ask(work)


def size() -> tuple:
    """(partidos, megas de partidos, resultados de liga) que hay allá."""
    def work(conn) -> tuple:
        n, weight = conn.execute(select(func.count(), func.sum(func.length(MATCHES.c.payload))).select_from(MATCHES)).one()
        return n, float(weight or 0) / 1e6, conn.execute(select(func.count()).select_from(LEAGUE)).scalar()
    return _ask(work)
