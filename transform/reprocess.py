# transform/reprocess.py
"""Reprocesa todo desde Bronze (JSON crudo) hacia Silver y Gold.

Se usa cuando el esquema Gold/Silver gana columnas nuevas: Bronze conserva el
JSON original de cada partido, así que las capas superiores se reconstruyen
completas sin volver a llamar a la API.
"""
from __future__ import annotations

import json
from typing import Callable, Optional, Tuple

from sqlalchemy import text

from db import database
from db.migrations import SCHEMA_VERSION, ensure_schema, get_meta, set_meta
from db.models.bronze_models import RawMatchData
from transform.bronze_to_silver import BronzeToSilverETL
from transform.silver_to_gold import (
    SilverToGoldETL,
    compute_competition_tiers,
    compute_dim_referee,
    compute_rolling_averages,
    generate_dim_date,
)
from utils.logger import setup_logger

logger = setup_logger("Reprocess")

ProgressCb = Optional[Callable[[int, int, str], None]]


def _bronze_count() -> int:
    with database.engine_bronze.connect() as conn:
        return int(conn.execute(text("SELECT COUNT(*) FROM raw_match_data")).scalar() or 0)


def needs_reprocess() -> bool:
    """True si la versión guardada es menor que la del código y hay datos en Bronze."""
    ensure_schema()
    if _bronze_count() == 0:
        # Nada que reprocesar: fijar la versión evita un reproceso fantasma en la siguiente sesión
        # (Streamlit Cloud: disco efímero, primera descarga crea Bronze ya con el esquema nuevo).
        if get_meta("schema_version") != str(SCHEMA_VERSION):
            set_meta("schema_version", str(SCHEMA_VERSION))
        return False
    stored = get_meta("schema_version")
    try:
        return stored is None or int(stored) < SCHEMA_VERSION
    except ValueError:
        return True


def _stored_match(row: RawMatchData) -> Optional[Tuple[dict, dict]]:
    """(general, stats) del JSON guardado; None si no se puede leer o no trae el partido."""
    try:
        payload = json.loads(row.raw_json)
    except (TypeError, ValueError):
        logger.warning(f"[{row.match_id}] JSON ilegible en Bronze; se omite.")
        return None
    general = payload.get("general") or {}
    if not general.get("game"):
        logger.warning(f"[{row.match_id}] Bronze sin nodo 'game'; se omite.")
        return None
    return general, payload.get("stats") or {}


def _to_gold(match_id: int, general: dict, stats: dict, db_silver, db_gold) -> bool:
    """False si falla un paso: el partido queda fuera de Gold, aunque Silver conserve la versión anterior."""
    gold = SilverToGoldETL(db_silver, db_gold)
    with database.GOLD_WRITE:
        if BronzeToSilverETL(db_silver).process_match(json.dumps(general), json.dumps(stats)):
            return gold.process_match_to_gold(match_id)
        gold.remove_match(match_id)
        return False


def reprocess_match(match_id: int) -> bool:
    """Silver y Gold de un partido desde Bronze, sin pedir nada a la API. False si no está guardado, no se puede leer o falla
    al construirse."""
    db_bronze, db_silver, db_gold = database.SessionBronze(), database.SessionSilver(), database.SessionGold()
    try:
        row = db_bronze.query(RawMatchData).filter_by(match_id=str(int(match_id))).first()
        match = _stored_match(row) if row is not None else None
        if match is None:
            return False
        return _to_gold(int(match_id), *match, db_silver, db_gold)
    finally:
        db_bronze.close()
        db_silver.close()
        db_gold.close()


def reprocess_all_from_bronze(progress_cb: ProgressCb = None) -> int:
    """Reconstruye Silver y Gold para cada partido guardado en Bronze. Devuelve cuántos procesó."""
    ensure_schema()
    db_bronze = database.SessionBronze()
    db_silver = database.SessionSilver()
    db_gold = database.SessionGold()
    processed = 0
    try:
        rows = db_bronze.query(RawMatchData).order_by(RawMatchData.match_id).all()
        total = len(rows)
        for i, row in enumerate(rows, 1):
            match = _stored_match(row)
            if match is None:
                continue
            game = match[0]["game"]
            home = (game.get("homeCompetitor") or {}).get("name", "Local")
            away = (game.get("awayCompetitor") or {}).get("name", "Visitante")
            if progress_cb:
                progress_cb(i, total, f"{home} vs {away}")
            processed += _to_gold(int(row.match_id), *match, db_silver, db_gold)
    finally:
        db_bronze.close()
        db_silver.close()
        db_gold.close()

    compute_rolling_averages()
    compute_dim_referee()
    compute_competition_tiers()
    generate_dim_date()
    set_meta("schema_version", str(SCHEMA_VERSION))
    logger.info(f"Reprocesamiento completo: {processed} partidos. schema_version={SCHEMA_VERSION}")
    return processed
