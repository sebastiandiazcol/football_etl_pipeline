# sports/update_log.py
"""Registro de cada actualización ligera de datos (la diaria de GitHub Actions o el botón «Actualizar datos»), para
mostrar en la app cuándo fue la última. Vive en la base del registro (Neon si está configurada; si no, Gold local)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import pandas as pd
from sqlalchemy import text

TABLE = "sport_update_log"
_DDL = (f"CREATE TABLE IF NOT EXISTS {TABLE} (sport VARCHAR(16) NOT NULL, ran_at VARCHAR(32) NOT NULL, "
        "source VARCHAR(16) NOT NULL, days INTEGER, missing INTEGER, downloaded INTEGER, failed INTEGER, "
        "stopped VARCHAR(200))")


def _engine():
    from db import database
    from sports import remote

    return remote.remote_engine() or database.engine_tracking


def record_update(cfg, result: dict, source: str, now=None) -> None:
    """Guarda una actualización. `result` es lo que devuelve `freshness.update_recent`; `source` 'diaria' o 'botón'."""
    now = pd.Timestamp(now or datetime.now(timezone.utc)).tz_convert("UTC")
    stopped = result.get("stopped")
    row = {"sport": cfg.key, "ran_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": source,
           "days": result.get("days"), "missing": result.get("missing"), "downloaded": result.get("downloaded"),
           "failed": result.get("failed"), "stopped": None if stopped in (None, "") else str(stopped)[:200]}
    with _engine().begin() as conn:
        conn.execute(text(_DDL))
        conn.execute(text(f"INSERT INTO {TABLE} (sport, ran_at, source, days, missing, downloaded, failed, stopped) "
                          "VALUES (:sport, :ran_at, :source, :days, :missing, :downloaded, :failed, :stopped)"), row)


def last_update(cfg) -> Optional[dict]:
    """La actualización más reciente del deporte; None si nunca hubo o la tabla no existe."""
    try:
        with _engine().connect() as conn:
            row = conn.execute(text(f"SELECT sport, ran_at, source, days, missing, downloaded, failed, stopped "
                                    f"FROM {TABLE} WHERE sport = :s ORDER BY ran_at DESC LIMIT 1"),
                               {"s": cfg.key}).mappings().first()
    except Exception:  # noqa: BLE001 - tabla aún no creada o base caída: sin registro
        return None
    return dict(row) if row else None


def caption(cfg, info: Optional[dict]) -> str:
    """Texto para la app: fecha y hora local del deporte, origen y partidos bajados."""
    if not info:
        return "Última actualización de datos: sin registro todavía."
    when = pd.Timestamp(info["ran_at"]).tz_convert(cfg.timezone).strftime("%d/%m/%Y %H:%M")
    out = f"Última actualización de datos: {when} (hora local), {info['source']}"
    if info.get("downloaded") is not None:
        out += f", {info['downloaded']} partidos bajados"
    if info.get("stopped"):
        out += ", detenida antes de terminar"
    return out + "."
