# core/exports.py
"""Última versión de cada archivo para la IA, recalculada sola cuando sale la alineación oficial (`tools/capture_odds.py`).

Se guarda en la base del historial para que la app la ofrezca aunque nadie la tuviera abierta. Se borra a los pocos días:
las selecciones y predicciones quedan en sus propias tablas."""
from __future__ import annotations

import gzip
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import LargeBinary, bindparam, text

log = logging.getLogger(__name__)
KEEP_DAYS = 3
_DDL = ("CREATE TABLE IF NOT EXISTS export_file (sport VARCHAR(16) NOT NULL, match_id BIGINT NOT NULL, created_at VARCHAR(32), "
        "kickoff_utc VARCHAR(32), lineup VARCHAR(16), md_name VARCHAR(200), json_name VARCHAR(200), md {blob}, payload {blob}, "
        "PRIMARY KEY (sport, match_id))")


def _engine(engine):
    if engine is not None:
        return engine
    from db import database

    return database.engine_tracking


def _iso(t) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def save(sport: str, match_id: int, kickoff: datetime, lineup: Optional[str], out: dict, engine=None, now: Optional[datetime] = None) -> bool:
    """`out` = {"md", "json", "filenames"}. Reemplaza la versión anterior del partido. False si no se pudo guardar."""
    now, engine = now or datetime.now(timezone.utc), _engine(engine)
    row = dict(s=sport, m=int(match_id), c=_iso(now), k=_iso(kickoff), l=lineup, mn=out["filenames"]["md"], jn=out["filenames"]["json"],
               md=gzip.compress(out["md"].encode("utf-8")),
               p=gzip.compress(json.dumps(out["json"], ensure_ascii=False, default=str).encode("utf-8")))
    try:
        with engine.begin() as conn:
            conn.execute(text(_DDL.format(blob="BYTEA" if engine.dialect.name == "postgresql" else "BLOB")))
            conn.execute(text("DELETE FROM export_file WHERE (sport = :s AND match_id = :m) OR kickoff_utc < :old"),
                         {"s": sport, "m": int(match_id), "old": _iso(now - timedelta(days=KEEP_DAYS))})
            conn.execute(text("INSERT INTO export_file VALUES (:s, :m, :c, :k, :l, :mn, :jn, :md, :p)").bindparams(
                bindparam("md", type_=LargeBinary), bindparam("p", type_=LargeBinary)), row)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("No se guardó la nueva versión del archivo: %s", type(exc).__name__)
        return False


def latest(sport: str, match_id: int, engine=None) -> Optional[dict]:
    """{"created_at", "lineup", "md", "json", "filenames"} o None."""
    try:
        with _engine(engine).connect() as conn:
            r = conn.execute(text("SELECT * FROM export_file WHERE sport = :s AND match_id = :m"), {"s": sport, "m": int(match_id)}).mappings().first()
    except Exception:  # noqa: BLE001 - la tabla aún no existe o la base no responde
        return None
    if r is None:
        return None
    return dict(created_at=r["created_at"], lineup=r["lineup"], filenames={"md": r["md_name"], "json": r["json_name"]},
                md=gzip.decompress(bytes(r["md"])).decode("utf-8"), json=gzip.decompress(bytes(r["payload"])).decode("utf-8"))
