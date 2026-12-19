# analysis/odds_raw.py
"""Respuesta completa de las casas en cada consulta (JSON comprimido con gzip), para repetir una prueba aunque el
partido ya haya terminado. Se guarda en la base del registro (Neon si está configurada)."""
from __future__ import annotations

import gzip
import json
from datetime import datetime, timezone
from typing import List

import pandas as pd
from sqlalchemy import text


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


def save_raw(sport: str, match_id, odds) -> int:
    """Guarda una fila por casa con la respuesta completa (`odds.raw`). Devuelve filas guardadas (0 sin cuotas)."""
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


def save_raw_safe(sport: str, match_id, odds) -> int:
    """`save_raw` que nunca rompe la pantalla ni el análisis (0 ante cualquier fallo)."""
    try:
        return save_raw(sport, match_id, odds)
    except Exception:  # noqa: BLE001
        return 0
