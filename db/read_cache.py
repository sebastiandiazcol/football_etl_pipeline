# db/read_cache.py
"""Lecturas de tablas grandes de la base externa: se bajan una vez y se repiten solo si la tabla cambió.

Cada clic de la app vuelve a ejecutar todas las pestañas; el registro completo se bajaba varias veces por clic y agotó
los 5 GB mensuales de transferencia. Ahora cada lectura empieza por una firma (una fila: cuántas y la más nueva) y solo
baja la tabla si la firma cambió o si pasó `ttl_s`."""
from __future__ import annotations

import threading
import time
from typing import Dict, Optional

import pandas as pd
from sqlalchemy import text

TTL_S = 3600.0
_CACHE: Dict[tuple, tuple] = {}
_LOCK = threading.Lock()


def clear() -> None:
    with _LOCK:
        _CACHE.clear()


def read(engine, sql: str, signature_sql: str, params: Optional[dict] = None, ttl_s: float = TTL_S) -> pd.DataFrame:
    """`sql` con caché en memoria; se vuelve a leer si cambia el resultado de `signature_sql`. Devuelve una copia."""
    key = (id(engine), str(engine.url), sql, tuple(sorted((params or {}).items())))
    with engine.connect() as conn:
        signature = tuple(conn.execute(text(signature_sql), params or {}).fetchone())
    with _LOCK:
        hit = _CACHE.get(key)
    if hit and hit[0] == signature and time.monotonic() - hit[1] < ttl_s:
        return hit[2].copy()
    df = pd.read_sql(text(sql), engine, params=params or {})
    with _LOCK:
        _CACHE[key] = (signature, time.monotonic(), df)
    return df.copy()
