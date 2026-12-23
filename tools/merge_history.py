# tools/merge_history.py
"""Copia historial de una base a otra sin borrar ni pisar nada: solo agrega las filas que falten en el destino.

Origen: `--source local` (Gold de este PC) o el nombre de una variable de `.env.local` (p. ej. OLD_DATABASE_URL).
Destino: siempre DATABASE_URL. En los registros de predicciones y selecciones, una fila que el destino tiene sin
resultado toma el del origen si allí ya está liquidada. No imprime nada de las conexiones.

Con `--backup` va al revés: agrega a `data/backups/historial.db` lo que haya en DATABASE_URL (copia fuera de Neon).

Uso: python -m tools.merge_history --source OLD_DATABASE_URL [--dry-run]
     python -m tools.merge_history --backup"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Dict, Optional, Tuple

import pandas as pd
from sqlalchemy import Column, DateTime, MetaData, Table, create_engine, inspect, text
from sqlalchemy.engine import Engine

KEYS: Dict[str, Tuple[str, ...]] = {
    "prediction_log": ("match_id", "market_key"),
    "selection_log": ("match_id", "model_version", "market_key"),
    "odds_snapshot": ("match_id", "house", "market_key", "fetched_at"),
    "odds_raw": ("sport", "match_id", "house", "fetched_at"),
    "football_referee_match": ("match_id",),
    "sport_update_log": ("sport", "ran_at", "source"),
}
for _s in ("nba", "nhl"):
    KEYS.update({f"{_s}_team_game": ("game_id", "team_id"), f"{_s}_player_game": ("game_id", "player_id"),
                 f"{_s}_team": ("team_id",), f"{_s}_availability": ("game_id", "player_id", "fetched_at"),
                 f"{_s}_prediction_log": ("created_at", "game_id", "family", "scope", "side", "line"),
                 f"{_s}_player_prediction_log": ("created_at", "game_id", "player_id", "family", "side", "line"),
                 f"{_s}_odds_snapshot": ("fetched_at", "game_id", "house", "offer_id", "family", "scope", "side", "line",
                                         "participant")})
SETTLED = ("prediction_log", "selection_log")
CHUNK = 500
DATE_TIME = re.compile(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:?\d\d)?$")


def _norm(v):
    """Mismo valor en las dos bases aunque el tipo cambie: 1 y 1.0; la fecha, que Postgres da como Timestamp y SQLite
    como texto, siempre en UTC y con microsegundos."""
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    if hasattr(v, "strftime") or (isinstance(v, str) and DATE_TIME.match(v)):
        t = pd.Timestamp(v)
        return (t.tz_convert("UTC") if t.tzinfo else t).strftime("%Y-%m-%d %H:%M:%S.%f")
    if isinstance(v, (int, float)) or hasattr(v, "item"):
        return round(float(v), 6)
    return str(v)


def _keys(df: pd.DataFrame, cols) -> list:
    return [tuple(_norm(v) for v in row) for row in df[list(cols)].itertuples(index=False, name=None)]


def _native(v, as_date: bool = False):
    if as_date and isinstance(v, str):                       # SQLite guarda la fecha como texto
        v = pd.Timestamp(v)
    if v is None or (not isinstance(v, (str, bytes)) and pd.isna(v)):
        return None
    return v.to_pydatetime() if isinstance(v, pd.Timestamp) else v.item() if hasattr(v, "item") else v


def merge_table(source: Engine, target: Engine, table: str, dry_run: bool = False) -> Optional[dict]:
    """{"source", "added", "settled"}; None si la tabla no está en el origen."""
    if not inspect(source).has_table(table):
        return None
    key = KEYS[table]
    src = pd.read_sql(text(f'SELECT * FROM "{table}"'), source).drop(columns=["id"], errors="ignore")
    src["_k"] = _keys(src, key)
    src = src.drop_duplicates("_k", keep="last")
    exists = inspect(target).has_table(table)
    cols = [*key, *(["settled_at"] if table in SETTLED else [])]
    have = (pd.read_sql(text(f'SELECT {", ".join(chr(34) + c + chr(34) for c in cols)} FROM "{table}"'), target) if exists
            else pd.DataFrame(columns=cols))
    have_keys = set(_keys(have, key))
    new = src[~src["_k"].isin(have_keys)]
    out = {"source": len(src), "added": len(new), "settled": 0}
    pending = src.iloc[0:0]
    if table in SETTLED and len(have):
        open_keys = set(_keys(have[have["settled_at"].isna()], key))
        pending = src[src["_k"].isin(open_keys) & src["settled_at"].notna()]
        out["settled"] = len(pending)
    if dry_run:
        return out
    if not exists:
        Table(table, MetaData(), *[Column(c.name, c.type.as_generic()) for c in _reflect(source, table).columns if c.name != "id"]).create(target)
    t = _reflect(target, table)
    names = [c.name for c in t.columns if c.name in src.columns]
    dates = {c.name for c in t.columns if isinstance(c.type, DateTime)}
    with target.begin() as conn:
        rows = [{c: _native(v, c in dates) for c, v in zip(names, r)} for r in new[names].itertuples(index=False, name=None)]
        for i in range(0, len(rows), CHUNK):
            conn.execute(t.insert(), rows[i:i + CHUNK])
        where = " AND ".join(f'"{c}" = :{c}' for c in key)
        for r in pending.to_dict("records"):
            conn.execute(text(f'UPDATE "{table}" SET outcome = :outcome, settled_at = :settled_at '
                              f"WHERE {where} AND settled_at IS NULL"),
                         {c: _native(r[c], c in dates) for c in (*key, "outcome", "settled_at")})
    return out


def _reflect(engine: Engine, table: str) -> Table:
    return Table(table, MetaData(), autoload_with=engine)


def merge_all(source: Engine, target: Engine, dry_run: bool = False) -> Dict[str, dict]:
    out = {t: merge_table(source, target, t, dry_run) for t in KEYS}
    return {t: r for t, r in out.items() if r is not None}


def main(argv=None) -> int:
    from db import database, migrations

    ap = argparse.ArgumentParser(description=__doc__)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--source")
    what.add_argument("--backup", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    migrations.ensure_schema()
    if not database.TRACKING_IS_EXTERNAL:
        print("Sin base de destino:", database.TRACKING_ERROR or "falta DATABASE_URL")
        return 1
    target = database.engine_tracking
    if a.backup:
        folder = Path(database.DATA_DIR) / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        source, target = target, create_engine(f"sqlite:///{(folder / 'historial.db').as_posix()}")
    elif a.source == "local":
        source = database.engine_gold
    else:
        url = database._tracking_url(a.source)
        if not url:
            print(f"No existe {a.source}.")
            return 1
        source = create_engine(url, connect_args=database._PG_ARGS)
    try:
        for table, r in merge_all(source, target, a.dry_run).items():
            print(f"{table}: {r['source']} en el origen, {r['added']} agregadas, {r['settled']} liquidadas")
    except Exception as exc:  # noqa: BLE001 - el error original trae servidor y usuario
        print(f"No se pudo copiar ({type(exc).__name__}): {database.tracking_reason(exc)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
