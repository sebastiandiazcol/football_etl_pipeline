"""Historial de cuotas NBA/NHL: cada consulta se guarda con su hora (base externa si existe; si no, SQLite local).

Una captura cuenta como «cuota de cierre» solo si se tomó dentro de `closing_window_minutes` antes del inicio;
si no, es «última cuota guardada». Nunca se llama cierre a un precio tomado lejos del inicio.

Cada fila lleva casa (`house`), mercado (`family` + `scope`, el período), línea (`line`), lado y hora (`fetched_at`).
`last_before_start` saca de ese historial «la última previa» de cada mercado.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Optional

import pandas as pd
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

from sports.remote import remote_engine, remote_table

LOCAL_TABLE = "odds_snapshot"
COLUMNS = ["fetched_at", "game_id", "start_utc", "event_id", "house", "offer_id", "family", "scope", "includes_ot",
           "includes_so", "side", "line", "odds", "fair", "overround", "participant", "label_en"]
MARKET_KEY = ["game_id", "house", "family", "scope", "side", "line", "participant"]   # un precio = una de estas combinaciones
OPENING_SUFFIX = ":apertura"   # «casa» de la cuota de apertura de la referencia: lleva la hora de la consulta, no la suya
_LOCAL: dict = {}


def _local_engine(cfg) -> Engine:
    if cfg.key not in _LOCAL:
        from sports.storage import _data_dir

        folder = os.path.join(_data_dir(), cfg.key)
        os.makedirs(folder, exist_ok=True)
        _LOCAL[cfg.key] = create_engine("sqlite:///" + os.path.join(folder, "odds.db").replace("\\", "/"))
    return _LOCAL[cfg.key]


def _target(cfg):
    eng = remote_engine()
    return (eng, remote_table(cfg, LOCAL_TABLE)) if eng is not None else (_local_engine(cfg), LOCAL_TABLE)


def _iso(value) -> Optional[str]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    ts = pd.Timestamp(value)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def save_snapshot(cfg, game_id: int, start_utc, odds) -> int:
    """Guarda las cuotas por casa de una consulta. Devuelve filas guardadas (0 si la consulta no trajo cuotas)."""
    if odds is None or odds.status != "ok" or odds.by_house is None or odds.by_house.empty:
        return 0
    df = odds.by_house.copy()
    ref = getattr(odds, "reference", None)
    if ref is not None and not ref.empty:              # NBA y NHL: ganador, hándicap y total incluyen prórroga
        now = ref.assign(event_id=int(game_id), includes_ot=True, includes_so=cfg.key == "nhl", label_en="365Scores")
        opening = now.dropna(subset=["opening"]).assign(house=lambda d: d["house"] + OPENING_SUFFIX, odds=lambda d: d["opening"],
                                                        fair=None, overround=None, label_en="365Scores · apertura sin hora")
        df = pd.concat([df, now[df.columns.intersection(now.columns)], opening[df.columns.intersection(opening.columns)]],
                       ignore_index=True)
    df["fetched_at"] = _iso(odds.fetched_at)
    df["game_id"] = int(game_id)
    df["start_utc"] = _iso(start_utc)
    df["includes_ot"] = df["includes_ot"].astype(int)
    df["includes_so"] = df["includes_so"].astype(int)
    df = df[COLUMNS]
    eng, table = _target(cfg)
    df.to_sql(table, eng, if_exists="append", index=False)
    return len(df)


def read_snapshots(cfg, game_id: int) -> pd.DataFrame:
    """Todas las consultas guardadas de un partido (vacío si no hay)."""
    eng, table = _target(cfg)
    if not inspect(eng).has_table(table):
        return pd.DataFrame(columns=COLUMNS)
    with eng.connect() as conn:
        return pd.read_sql(text(f'SELECT * FROM "{table}" WHERE game_id = :g ORDER BY fetched_at'), conn,
                           params={"g": int(game_id)})


def price_label(fetched_at, start_utc, window_minutes: float) -> str:
    """«cuota de cierre» si la captura está a `window_minutes` o menos antes del inicio; si no, «última cuota guardada»."""
    if fetched_at is None:
        return "sin cuota guardada"
    gap = (pd.Timestamp(_iso(start_utc)) - pd.Timestamp(_iso(fetched_at))).total_seconds() / 60.0
    return "cuota de cierre" if 0 <= gap <= float(window_minutes) else "última cuota guardada"



def last_before_start(snapshots: pd.DataFrame, closing_window_minutes: Optional[float] = None) -> pd.DataFrame:
    """«La última previa»: de cada partido, casa, mercado (familia y período), lado, línea y jugador, la última cuota
    guardada ANTES del inicio. Añade `minutes_before` (minutos que faltaban) y, si se da la ventana, `is_closing`
    (dentro de la ventana de cierre). Lo capturado con el partido empezado (o justo al empezar) o sin hora de inicio no
    cuenta. Tampoco la cuota de apertura que se guarda con cada consulta (casa «…:apertura»): su hora es la de la
    consulta, no la del precio. Una línea que la casa retiró conserva su último precio: `minutes_before` dice de cuándo es."""
    out_cols = list(snapshots.columns) + ["minutes_before"] + (["is_closing"] if closing_window_minutes is not None else [])
    if snapshots.empty:
        return pd.DataFrame(columns=out_cols)
    df = snapshots.copy()
    fetched = pd.to_datetime(df["fetched_at"], utc=True, errors="coerce")
    start = pd.to_datetime(df["start_utc"], utc=True, errors="coerce")
    df["minutes_before"], df["_at"] = (start - fetched).dt.total_seconds() / 60.0, fetched
    df = df[df["minutes_before"] > 0]
    if "house" in df.columns:
        df = df[~df["house"].astype(str).str.endswith(OPENING_SUFFIX)]
    if df.empty:
        return pd.DataFrame(columns=out_cols)
    keys = [c for c in MARKET_KEY if c in df.columns]
    last = df.sort_values("_at", kind="stable").groupby(keys, dropna=False, sort=False).tail(1)
    if closing_window_minutes is not None:
        last = last.assign(is_closing=last["minutes_before"] <= float(closing_window_minutes))
    return last.drop(columns="_at").sort_values(keys, na_position="first").reset_index(drop=True)
