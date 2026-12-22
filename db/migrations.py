# db/migrations.py
"""Migraciones aditivas para SQLite.

`create_all` crea tablas nuevas pero nunca agrega columnas a tablas existentes.
`ensure_schema()` completa esa parte con `ALTER TABLE ... ADD COLUMN` y expone
un par clave/valor (`meta_info`) para guardar la versión del esquema.
"""
from __future__ import annotations

import threading
from typing import List, Optional

from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError

from db import database

# Subir este número cada vez que Gold o Silver ganen columnas que requieran
# reprocesar desde Bronze.
SCHEMA_VERSION = 5   # 3: prórroga separada (goles y estadísticas a 90 minutos); 4: lo que la API no trae es NULL, no 0;
#                      5 (sección 1): minutos de adición, marcador/fecha/1T/jugadores sin ceros inventados y controles
#                      de datos (data_check)


_tracking_ready = None      # id del motor externo cuyo esquema ya se comprobó en este proceso
_migrating = threading.RLock()      # dos sesiones de la app abiertas a la vez migran por turnos
CREATE_TRIES = 5


def _create_tables(engine, base, tables=None) -> None:
    """`create_all` mira qué falta y luego lo crea: si entretanto otra máquina creó una tabla, se vuelve a mirar."""
    for left in reversed(range(CREATE_TRIES)):
        try:
            base.metadata.create_all(bind=engine, tables=tables)
            return
        except DBAPIError:
            if not left:
                raise


def _add_missing_columns(engine, base, only: Optional[set] = None) -> List[str]:
    """Agrega a cada tabla existente (o solo a las de `only`) las columnas del modelo que falten."""
    added: List[str] = []
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    for table in base.metadata.sorted_tables:
        if table.name not in existing_tables or (only and table.name not in only):
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table.name)}
        for col in table.columns:
            if col.name in existing_cols:
                continue
            col_type = col.type.compile(engine.dialect)
            ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col_type}'
            try:
                with engine.begin() as conn:
                    conn.execute(text(ddl))
            except DBAPIError:
                if col.name not in {c["name"] for c in inspect(engine).get_columns(table.name)}:
                    raise
                continue                    # la agregó otra máquina después de mirar
            added.append(f"{table.name}.{col.name}")
    return added


def ensure_schema() -> List[str]:
    """Crea tablas faltantes y agrega columnas faltantes. Devuelve lo agregado."""
    import db.models.bronze_models  # noqa: F401  (registra modelos)
    import db.models.silver_models  # noqa: F401
    import db.models.gold_models  # noqa: F401

    added: List[str] = []
    with _migrating:
        for engine, base in ((database.engine_bronze, database.BaseBronze), (database.engine_silver, database.BaseSilver),
                             (database.engine_gold, database.BaseGold)):
            _create_tables(engine, base)
            added += _add_missing_columns(engine, base)
        database.retry_external_tracking()
        if database.TRACKING_IS_EXTERNAL:
            ensure_tracking_schema()
    return added


def ensure_tracking_schema() -> None:
    """Crea prediction_log y odds_snapshot en la base externa (una vez por proceso). Si no responde, la app abre con
    Gold y queda anotado en `database.TRACKING_ERROR`."""
    import logging

    from db.models.gold_models import OddsRaw, OddsSnapshot, PredictionLog, SelectionLog

    global _tracking_ready
    if _tracking_ready == id(database.engine_tracking):
        return
    try:
        engine = database.tracking_schema_engine()
        _create_tables(engine, database.BaseGold, [PredictionLog.__table__, OddsSnapshot.__table__, SelectionLog.__table__,
                                                   OddsRaw.__table__])
        _add_missing_columns(engine, database.BaseGold, {PredictionLog.__tablename__, OddsSnapshot.__tablename__})
        if engine is not database.engine_tracking:
            engine.dispose()
        _tracking_ready = id(database.engine_tracking)
    except Exception as exc:  # noqa: BLE001 - la app debe abrir aunque la base externa falle
        reason = database.tracking_reason(exc)
        logging.getLogger(__name__).error("Base externa no disponible (%s): %s", type(exc).__name__, reason)
        database.use_local_tracking(reason)


def get_meta(key: str) -> str | None:
    with database.engine_gold.connect() as conn:
        row = conn.execute(
            text("SELECT meta_value FROM meta_info WHERE meta_key = :k"), {"k": key}
        ).fetchone()
    return None if row is None else row[0]


def set_meta(key: str, value: str) -> None:
    with database.engine_gold.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO meta_info (meta_key, meta_value) VALUES (:k, :v) "
                "ON CONFLICT(meta_key) DO UPDATE SET meta_value = excluded.meta_value"
            ),
            {"k": key, "v": value},
        )
