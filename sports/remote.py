# sports/remote.py
"""Gold de NBA/NHL en la base externa (Neon), para que sobreviva a los reinicios de Streamlit Cloud.

Solo sube lo que la app usa: `team_game` y `player_game` (Gold) con sus valores excluidos (`excluded_value`), los
equipos y el historial de bajas. Bronze y Silver
(el detalle completo, ~600 MB por dos temporadas) se quedan en SQLite local. Tablas remotas con prefijo del deporte
(`nba_team_game`, ...). Publicar es idempotente: borra por `game_id` (o `team_id`) e inserta, en una transacción; las
bajas solo se agregan si esa consulta no estaba. Sin base externa (pruebas, uso local sin Neon) no hace nada y la
lectura sale del Gold local."""
from __future__ import annotations

import logging
import math
import time
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Set

import pandas as pd
from sqlalchemy import Column, MetaData, Table, inspect, text
from sqlalchemy import types as sqltypes
from sqlalchemy.engine import Engine

from sports.config import SportConfig

log = logging.getLogger(__name__)

_UNSET = object()
_override = _UNSET
GOLD_TABLES = ("team_game", "player_game")
KEPT_TABLE = "excluded_value"     # valores originales de lo que los controles de calidad dejaron nulo (`sports/quality.py`)
RETRY_PAUSE_S = 1.0
CHUNK = 500
# Claves únicas remotas: dos sesiones publicando a la vez fallan en vez de duplicar filas.
UNIQUE_KEYS = {"team_game": ("game_id", "team_id"), "player_game": ("game_id", "player_id"), "team": ("team_id",),
               "availability": ("game_id", "player_id", "fetched_at"), KEPT_TABLE: ("game_id", "team_id", "player_id", "stat")}
LOCK_BASE = 365_000   # pg_advisory_xact_lock(LOCK_BASE + sport_id): una publicación por deporte a la vez


def set_remote_engine(engine: Optional[Engine]) -> None:
    """Pruebas: usar `engine` como base externa; None vuelve a la configuración normal."""
    global _override
    _override = _UNSET if engine is None else engine


def remote_engine() -> Optional[Engine]:
    """La base externa del registro (Neon) si está configurada; None si no."""
    if _override is not _UNSET:
        return _override
    from db import database

    return database.engine_tracking if database.TRACKING_IS_EXTERNAL else None


def remote_table(cfg: SportConfig, name: str) -> str:
    return f"{cfg.key}_{name}"


# ----------------------------------------------------------------------------- tipos

def _kind(col_type) -> str:
    try:
        aff = col_type._type_affinity
    except Exception:  # noqa: BLE001 - tipo raro: texto
        return "text"
    if aff is not None and issubclass(aff, sqltypes.Boolean):
        return "bool"
    if aff is not None and issubclass(aff, sqltypes.Integer):
        return "int"
    if aff is not None and issubclass(aff, (sqltypes.Float, sqltypes.Numeric)):
        return "float"
    if aff is not None and issubclass(aff, sqltypes.DateTime):
        return "datetime"
    return "text"


_GENERIC = {"bool": sqltypes.Boolean, "int": sqltypes.BigInteger, "float": sqltypes.Float,
            "datetime": sqltypes.DateTime, "text": sqltypes.Text}


def _missing(value) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    return isinstance(value, float) and math.isnan(value)


def _py(value, kind: str):
    """Valor de pandas → Python con el tipo de la columna remota; faltante → None."""
    if _missing(value):
        return None
    if kind == "bool":
        return bool(int(value)) if not isinstance(value, str) else value.strip().lower() in ("1", "true", "t")
    if kind == "int":
        return int(round(float(value)))
    if kind == "float":
        return float(value)
    if kind == "datetime":
        ts = pd.Timestamp(value)
        if ts.tzinfo is not None:
            ts = ts.tz_convert("UTC").tz_localize(None)
        return ts.to_pydatetime()
    return str(value)


def _local_kinds(engine: Engine, table: str) -> Dict[str, str]:
    return {c["name"]: _kind(c["type"]) for c in inspect(engine).get_columns(table)}


# ----------------------------------------------------------------------------- escritura

def _ensure_table(conn, name: str, kinds: Dict[str, str], key: str, unique: tuple, df: pd.DataFrame) -> Dict[str, str]:
    """Crea la tabla remota o le agrega las columnas que falten. Una columna que en este lote viene toda vacía no se
    crea todavía (su tipo local sería texto): se agrega cuando traiga valores. Devuelve los tipos remotos."""
    insp = inspect(conn)
    q = conn.dialect.identifier_preparer.quote
    has_values = {c for c in df.columns if df[c].notna().any()} | set(unique) | {key}
    wanted = {c: k for c, k in kinds.items() if c in has_values}
    if not insp.has_table(name):
        Table(name, MetaData(), *[Column(c, _GENERIC[k]()) for c, k in wanted.items()]).create(conn)
        conn.execute(text(f"CREATE INDEX IF NOT EXISTS {q('ix_' + name + '_' + key)} ON {q(name)} ({q(key)})"))
        remote = dict(wanted)
    else:
        remote = {c["name"]: _kind(c["type"]) for c in insp.get_columns(name)}
        for col, kind in wanted.items():
            if col not in remote:
                ddl = _GENERIC[kind]().compile(dialect=conn.dialect)
                conn.execute(text(f"ALTER TABLE {q(name)} ADD COLUMN {q(col)} {ddl}"))
                remote[col] = kind
            elif remote[col] != kind and kind != "text":
                log.warning("Tipo distinto en %s.%s: remoto %s, local %s", name, col, remote[col], kind)
    conn.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS {q('ux_' + name)} ON {q(name)} "
                      f"({', '.join(q(c) for c in unique)})"))
    return remote


def _insert(conn, name: str, df: pd.DataFrame, remote_kinds: Dict[str, str]) -> int:
    if df.empty:
        return 0
    cols = [c for c in df.columns if c in remote_kinds]
    table = Table(name, MetaData(), *[Column(c, _GENERIC[remote_kinds[c]]()) for c in cols])
    records = [{c: _py(v, remote_kinds[c]) for c, v in zip(cols, row)} for row in df[cols].itertuples(index=False, name=None)]
    for i in range(0, len(records), CHUNK):
        conn.execute(table.insert(), records[i:i + CHUNK])
    return len(records)


def _delete_keys(conn, name: str, key: str, values: List[int]) -> None:
    q = conn.dialect.identifier_preparer.quote
    for i in range(0, len(values), CHUNK):
        part = values[i:i + CHUNK]
        params = {f"k{j}": int(v) for j, v in enumerate(part)}
        conn.execute(text(f"DELETE FROM {q(name)} WHERE {q(key)} IN ({', '.join(':' + p for p in params)})"), params)


def _read_local(engine: Engine, table: str, game_ids: Optional[List[int]]) -> pd.DataFrame:
    if not inspect(engine).has_table(table):
        return pd.DataFrame()
    df = pd.read_sql(f"select * from {table}", engine)
    if game_ids is not None and "game_id" in df.columns:
        df = df[df["game_id"].isin(game_ids)]
    return df.reset_index(drop=True)


def _stamp(value) -> str:
    return "" if _missing(value) else pd.Timestamp(value).strftime("%Y-%m-%d %H:%M:%S")


def publish(cfg: SportConfig, game_ids: Optional[Iterable[int]] = None) -> Dict[str, int]:
    """Sube a la base externa el Gold local de `game_ids` (todo si es None), los equipos y las bajas de esos partidos.
    Devuelve filas subidas por tabla; {} si no hay base externa."""
    eng = remote_engine()
    if eng is None:
        return {}
    from sports.storage import ensure_sport_schema, get_engines

    ensure_sport_schema(cfg.key)
    local = get_engines(cfg.key)
    ids = None if game_ids is None else sorted({int(g) for g in game_ids})
    out: Dict[str, int] = {}
    sent: Set[int] = set()                # partidos cuyas filas de Gold se suben en esta llamada
    with eng.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK_BASE + int(cfg.sport_id)})
        for name in GOLD_TABLES:
            df = _read_local(local.gold, name, ids)
            if df.empty:
                continue
            remote = _ensure_table(conn, remote_table(cfg, name), _local_kinds(local.gold, name), "game_id",
                                   UNIQUE_KEYS[name], df)
            _delete_keys(conn, remote_table(cfg, name), "game_id", sorted(df["game_id"].dropna().astype(int).unique()))
            out[name] = _insert(conn, remote_table(cfg, name), df, remote)
            sent |= set(df["game_id"].dropna().astype(int))

        if sent and inspect(local.gold).has_table(KEPT_TABLE):
            # lo excluido de esos partidos viaja con ellos, en la misma transacción: la base externa nunca es el sitio
            # donde se perdió un valor. Se reemplaza por partido, así no queda nada viejo de un partido ya corregido.
            kept = _read_local(local.gold, KEPT_TABLE, sorted(sent))
            remote = _ensure_table(conn, remote_table(cfg, KEPT_TABLE), _local_kinds(local.gold, KEPT_TABLE), "game_id",
                                   UNIQUE_KEYS[KEPT_TABLE], kept)
            _delete_keys(conn, remote_table(cfg, KEPT_TABLE), "game_id", sorted(sent))
            out[KEPT_TABLE] = _insert(conn, remote_table(cfg, KEPT_TABLE), kept, remote)

        teams = _read_local(local.silver, "team", None)
        if not teams.empty:
            remote = _ensure_table(conn, remote_table(cfg, "team"), _local_kinds(local.silver, "team"), "team_id",
                                   UNIQUE_KEYS["team"], teams)
            _delete_keys(conn, remote_table(cfg, "team"), "team_id", sorted(teams["team_id"].astype(int).unique()))
            out["team"] = _insert(conn, remote_table(cfg, "team"), teams, remote)

        av = _read_local(local.silver, "availability", ids).drop(columns=["id"], errors="ignore")
        if not av.empty:
            kinds = {k: v for k, v in _local_kinds(local.silver, "availability").items() if k != "id"}
            name = remote_table(cfg, "availability")
            remote = _ensure_table(conn, name, kinds, "game_id", UNIQUE_KEYS["availability"], av)
            gids = sorted(av["game_id"].dropna().astype(int).unique())
            seen = set()
            for i in range(0, len(gids), CHUNK):
                part = gids[i:i + CHUNK]
                params = {f"k{j}": int(v) for j, v in enumerate(part)}
                rows = conn.execute(text(f"SELECT game_id, player_id, fetched_at FROM {name} WHERE game_id IN "
                                         f"({', '.join(':' + p for p in params)})"), params).all()
                seen |= {(int(g), None if _missing(p) else int(p), _stamp(f)) for g, p, f in rows}
            keys = [(int(g), None if _missing(p) else int(p), _stamp(f))
                    for g, p, f in zip(av["game_id"], av["player_id"], av["fetched_at"])]
            new = av[[k not in seen for k in keys]].drop_duplicates(["game_id", "player_id", "fetched_at"])
            out["availability"] = _insert(conn, name, new, remote)
    from db import read_cache

    read_cache.clear()                    # lo recién subido debe verse en la siguiente lectura
    return out


# ----------------------------------------------------------------------------- lectura

class RemoteUnavailable(RuntimeError):
    """La base externa está configurada y no se pudo leer: el historial es desconocido, no vacío."""


def problem() -> Optional[str]:
    """Motivo por el que la base externa configurada no se está usando; None si se usa o si no hay."""
    from db import database

    return None if _override is not _UNSET else database.TRACKING_ERROR


def _read_remote(cfg: SportConfig, table: str, sql: str, params: Optional[dict] = None,
                 strict: bool = False) -> Optional[pd.DataFrame]:
    """La consulta en la base externa (`{t}` = nombre de la tabla); None si no hay base o tabla. Reintenta una vez
    (Neon tarda en despertar). Si falla: con `strict` lanza `RemoteUnavailable`; si no, avisa y se usa lo local."""
    from db import database, read_cache

    if problem():
        if strict:
            raise RemoteUnavailable(problem())
        return None
    eng, name = remote_engine(), remote_table(cfg, table)
    if eng is None:
        return None
    for attempt in (1, 2):
        try:
            if not inspect(eng).has_table(name):
                return None
            where = sql.partition(" WHERE ")[2]
            key = "team_id" if table == "team" else "game_id"
            sig = f"SELECT COUNT(*), MAX({key}), SUM({key}) FROM {name}" + (f" WHERE {where}" if where else "")
            return read_cache.read(eng, sql.format(t=name), sig, params)
        except Exception as exc:  # noqa: BLE001 - base despertando, cortada o sin cuota
            reason = database.tracking_reason(exc)
            log.warning("Lectura fallida en la base externa (%s, intento %d): %s", name, attempt, reason)
            if attempt == 1:
                time.sleep(RETRY_PAUSE_S)
    if strict:
        raise RemoteUnavailable(reason)
    return None


def _merged(cfg: SportConfig, table: str, sql: str, params: Optional[dict], keys: List[str], strict: bool) -> pd.DataFrame:
    """Base externa más Gold local (gana la local si la fila está en ambas; así un partido que no se pudo subir se ve)."""
    from sports.storage import get_engines

    parts = [_read_remote(cfg, table, sql, params, strict)]
    local = get_engines(cfg.key).gold
    if inspect(local).has_table(table):
        parts.append(pd.read_sql(text(sql.format(t=table)), local, params=params or {}))
    parts = [p for p in parts if p is not None and not p.empty]
    if not parts:
        return pd.DataFrame()
    df = pd.concat(parts, ignore_index=True).drop_duplicates(keys, keep="last")
    df["start_utc"] = pd.to_datetime(df["start_utc"], errors="coerce")
    return df.reset_index(drop=True)


def local_gold_game_ids(cfg: SportConfig) -> Set[int]:
    from sports.storage import get_engines

    gold = get_engines(cfg.key).gold
    if not inspect(gold).has_table("team_game"):
        return set()
    with gold.connect() as c:
        return {int(r[0]) for r in c.execute(text("SELECT DISTINCT game_id FROM team_game")) if r[0] is not None}


def remote_game_ids(cfg: SportConfig) -> Set[int]:
    """Partidos que ya están completos (sus dos filas) en la base externa. Lanza `RemoteUnavailable` si no se puede
    leer: «no sé cuáles hay» no es «no hay ninguno»."""
    df = _read_remote(cfg, "team_game", "SELECT game_id FROM {t}", strict=True)
    if df is None or df.empty:
        return set()
    n = df["game_id"].dropna().astype(int).value_counts()
    return set(int(g) for g in n[n >= 2].index)


def read_team_games(cfg: SportConfig, team_id: int, strict: bool = False) -> pd.DataFrame:
    """Filas de `team_game` del equipo. `strict`: lanza `RemoteUnavailable` si la base externa no se pudo leer."""
    return _merged(cfg, "team_game", "SELECT * FROM {t} WHERE team_id = :t", {"t": int(team_id)},
                   ["game_id", "team_id"], strict)


def team_names(cfg: SportConfig) -> pd.Series:
    """team_id → nombre, de la base externa y del Silver local (gana el local si está en ambos)."""
    from sports.storage import get_engines

    parts = [_read_remote(cfg, "team", "SELECT team_id, name FROM {t}")]
    local = get_engines(cfg.key).silver
    if inspect(local).has_table("team"):
        parts.append(pd.read_sql(text("SELECT team_id, name FROM team"), local))
    parts = [p for p in parts if p is not None]
    if not parts:
        return pd.Series(dtype=object)
    df = pd.concat(parts).drop_duplicates("team_id", keep="last")
    return df.set_index("team_id")["name"]


def read_all_team_games(cfg: SportConfig, strict: bool = False) -> pd.DataFrame:
    """Todo `team_game`: base externa más Gold local."""
    return _merged(cfg, "team_game", "SELECT * FROM {t}", None, ["game_id", "team_id"], strict)


def read_player_games(cfg: SportConfig, team_ids: Iterable[int], strict: bool = False) -> pd.DataFrame:
    """Filas de `player_game` de los equipos: base externa más Gold local."""
    ids = sorted({int(t) for t in team_ids})
    if not ids:
        return pd.DataFrame()
    marks = ", ".join(f":t{i}" for i in range(len(ids)))
    return _merged(cfg, "player_game", f"SELECT * FROM {{t}} WHERE team_id IN ({marks})",
                   {f"t{i}": t for i, t in enumerate(ids)}, ["game_id", "player_id"], strict)


def read_all_player_games(cfg: SportConfig, columns: Optional[Iterable[str]] = None, strict: bool = False) -> pd.DataFrame:
    """Todo `player_game`: base externa más Gold local. Es la lectura grande de la tabla: para lo que necesita la liga
    entera (la referencia de la liga de NHL), no para cada análisis. Con `columns`, de la base externa solo se piden
    esas (más las claves y la fecha); una que el Gold local no tenga queda nula."""
    from sports.storage import get_engines

    names = None if columns is None else list(dict.fromkeys(["game_id", "player_id", "start_utc", *columns]))
    if names is not None and not all(str(c).isidentifier() for c in names):
        raise ValueError(f"nombres de columna no válidos: {names}")
    parts = [_read_remote(cfg, "player_game", f"SELECT {'*' if names is None else ', '.join(names)} FROM {{t}}", None, strict)]
    local = get_engines(cfg.key).gold
    if inspect(local).has_table("player_game"):
        df = pd.read_sql(text("SELECT * FROM player_game"), local)
        parts.append(df if names is None else df.reindex(columns=names))
    parts = [p for p in parts if p is not None and not p.empty]
    if not parts:
        return pd.DataFrame()
    df = pd.concat(parts, ignore_index=True).drop_duplicates(["game_id", "player_id"], keep="last")
    df["start_utc"] = pd.to_datetime(df["start_utc"], errors="coerce")
    return df.reset_index(drop=True)
