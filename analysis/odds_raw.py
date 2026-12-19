# analysis/odds_raw.py
"""Respuesta completa de las casas en cada consulta (JSON comprimido con gzip), para repetir una prueba aunque el
partido ya haya terminado. Se guarda en la base del registro (Neon si está configurada)."""
from __future__ import annotations

import gzip
import json
from datetime import datetime, timezone
from typing import List

import pandas as pd
from sqlalchemy import bindparam, text


def _engine():
    from db import database
    from db.models.gold_models import OddsRaw

    eng = database.engine_tracking
    database.BaseGold.metadata.create_all(bind=eng, tables=[OddsRaw.__table__])
    return eng


def _iso(ts) -> str:
    t = pd.Timestamp(ts or datetime.now(timezone.utc))
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def keep_days(sport: str) -> int:
    """Días que se conserva el JSON completo (`[odds_raw] keep_days` del archivo del deporte; 30 si falta)."""
    import tomllib
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / "config" / "sports" / f"{sport}.toml"
    try:
        return int(tomllib.loads(path.read_text(encoding="utf-8")).get("odds_raw", {}).get("keep_days", 30))
    except (OSError, ValueError):
        return 30


def _prune(conn, sport: str, match_id, house: str, kickoff_utc) -> None:
    """Por partido y casa deja solo la primera consulta y la última antes del inicio (sin inicio: la más nueva)."""
    rows = conn.execute(text("SELECT id, fetched_at FROM odds_raw WHERE sport = :s AND match_id = :m AND house = :h "
                             "ORDER BY fetched_at, id"), {"s": sport, "m": int(match_id), "h": house}).fetchall()
    if len(rows) <= 1:
        return
    keep = {rows[0][0]}
    if kickoff_utc is None:
        keep.add(rows[-1][0])
    else:
        kick = _iso(kickoff_utc)
        before = [r for r in rows if r[1] < kick]
        if before:
            keep.add(before[-1][0])
    drop = [r[0] for r in rows if r[0] not in keep]
    if drop:
        conn.execute(text("DELETE FROM odds_raw WHERE id IN :ids").bindparams(bindparam("ids", expanding=True)),
                     {"ids": drop})


def purge_old(sport: str, now=None) -> int:
    """Borra el JSON completo con más de `keep_days` días. Las cuotas ya extraídas (odds_snapshot y las tablas de
    cada deporte) no se tocan. Devuelve filas borradas."""
    cutoff = _iso(pd.Timestamp(now or datetime.now(timezone.utc)) - pd.Timedelta(days=keep_days(sport)))
    with _engine().begin() as conn:
        return conn.execute(text("DELETE FROM odds_raw WHERE sport = :s AND fetched_at < :c"),
                            {"s": sport, "c": cutoff}).rowcount


def save_raw(sport: str, match_id, odds, kickoff_utc=None, now=None) -> int:
    """Guarda una fila por casa con la respuesta completa (`odds.raw`); por partido conserva la primera consulta y la
    última antes del inicio, y borra lo de más de `keep_days` días. Devuelve filas guardadas (0 sin cuotas)."""
    raw = getattr(odds, "raw", None) or {}
    responses = raw.get("responses") or {}
    if getattr(odds, "status", None) != "ok" or not responses:
        return 0
    event = raw.get("event") or {}
    at = _iso(getattr(odds, "fetched_at", None))
    rows = [{"sport": sport, "match_id": None if match_id is None else int(match_id), "house": house,
             "event_id": event.get("id") or getattr(odds, "event_id", None), "kind": "event", "fetched_at": at,
             "payload": gzip.compress(json.dumps({"event": event, "response": resp,
                                                  "player_names": raw.get("player_names") or []},
                                                 ensure_ascii=False).encode("utf-8"))}
            for house, resp in responses.items()]
    with _engine().begin() as conn:
        conn.execute(text("INSERT INTO odds_raw (sport, match_id, house, event_id, kind, fetched_at, payload) "
                          "VALUES (:sport, :match_id, :house, :event_id, :kind, :fetched_at, :payload)"), rows)
        if match_id is not None:
            for r in rows:
                _prune(conn, sport, match_id, r["house"], kickoff_utc)
    purge_old(sport, now)
    return len(rows)


def load_raw(sport: str, match_id) -> List[dict]:
    """Consultas guardadas del partido, de la más antigua a la más nueva:
    [{"fetched_at", "raw": {"event", "responses": {casa: JSON}, "player_names"}}]."""
    with _engine().connect() as conn:
        df = pd.read_sql(text("SELECT house, fetched_at, payload FROM odds_raw WHERE sport = :s AND match_id = :m "
                              "ORDER BY fetched_at, id"), conn, params={"s": sport, "m": int(match_id)})
    out: dict = {}
    for r in df.itertuples(index=False):
        body = json.loads(gzip.decompress(bytes(r.payload)).decode("utf-8"))
        q = out.setdefault(r.fetched_at, {"fetched_at": pd.Timestamp(r.fetched_at).to_pydatetime(),
                                           "raw": {"event": body.get("event") or {}, "responses": {},
                                                   "player_names": body.get("player_names") or []}})
        q["raw"]["responses"][r.house] = body.get("response") or {}
    return list(out.values())


def replay_football(stored: dict):
    """Rehace el `OddsResult` de fútbol de una consulta guardada (mismo análisis de ofertas, sin red)."""
    from analysis import odds as od

    raw = stored["raw"]
    event = raw["event"]
    by_op = {op: raw["responses"].get(house, {}) for op, house in od.HOUSES.items()}
    res = od.get_odds(event.get("homeName"), event.get("awayName"), None, event_id=event.get("id"),
                      player_names=raw.get("player_names") or None,
                      list_fetcher=lambda op: [event], offers_fetcher=lambda op, i: by_op.get(op) or {})
    res.fetched_at = stored["fetched_at"]
    return res


def save_raw_safe(sport: str, match_id, odds, kickoff_utc=None) -> int:
    """`save_raw` que nunca rompe la pantalla ni el análisis (0 ante cualquier fallo)."""
    try:
        return save_raw(sport, match_id, odds, kickoff_utc)
    except Exception:  # noqa: BLE001
        return 0
