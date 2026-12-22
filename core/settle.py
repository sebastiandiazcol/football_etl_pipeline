# core/settle.py
"""Liquidación automática y cuota de cierre, sin pedir nada a nadie.

Fútbol: las predicciones quedaban pendientes para siempre porque solo se liquidaban al abrir el Historial y solo si el
partido estaba en la base local, que en la nube se borra en cada reinicio. Aquí se baja cada partido terminado, se liquida
y, si algo falla, se anota el intento y se reintenta más tarde (`settle_attempts`). NBA y NHL se liquidan al leer, con los
partidos que sube la actualización diaria; de esos aquí solo se guarda el cierre.

Cierre (`closing_price`): la última cuota guardada antes del inicio de cada casa y la última de bwin, que 365Scores conserva
después del partido, así que existe aunque nadie haya consultado cuotas cerca del inicio.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional

import pandas as pd
from sqlalchemy import inspect, text

log = logging.getLogger(__name__)
GAME_LENGTH = timedelta(hours=3)
FIRST_WAIT_H, MAX_WAIT_H = 1.0, 168.0          # espera entre intentos: 1 h, 2 h, 4 h… hasta una semana; nunca se abandona
BOGOTA = "America/Bogota"
_ATTEMPTS = ("CREATE TABLE IF NOT EXISTS settle_attempts (sport VARCHAR(16) NOT NULL, match_id BIGINT NOT NULL, attempts INTEGER, "
             "last_at VARCHAR(32), next_at VARCHAR(32), reason VARCHAR(200), PRIMARY KEY (sport, match_id))")
_CLOSING = ("CREATE TABLE IF NOT EXISTS closing_price (sport VARCHAR(16) NOT NULL, match_id BIGINT NOT NULL, market_key VARCHAR(120) "
            "NOT NULL, house VARCHAR(40) NOT NULL, odd DOUBLE PRECISION, fair DOUBLE PRECISION, observed_at VARCHAR(32), "
            "minutes_before DOUBLE PRECISION, saved_at VARCHAR(32), PRIMARY KEY (sport, match_id, market_key, house))")


@dataclass
class Report:
    settled_matches: int = 0
    settled_rows: int = 0
    closing_rows: int = 0
    waiting: int = 0                                    # partidos con un intento fallido, a la espera del siguiente
    failed: Dict[int, str] = field(default_factory=dict)
    stopped: Optional[str] = None                       # la fuente pidió parar (403/429): el resto queda para otra corrida


def _iso(t) -> str:
    return pd.Timestamp(t).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def _kickoff(value) -> Optional[pd.Timestamp]:
    """Inicio en UTC. El registro guarda la hora de Bogotá sin zona; si solo hay fecha, se toma el final de ese día."""
    t = pd.to_datetime(value, errors="coerce")
    if pd.isna(t):
        return None
    if t.tzinfo is not None:
        return t.tz_convert("UTC")
    if len(str(value)) <= 10:
        t += pd.Timedelta(hours=23, minutes=59)
    return t.tz_localize(BOGOTA).tz_convert("UTC")


def ensure_tables(engine) -> None:
    with engine.begin() as conn:
        conn.execute(text(_ATTEMPTS))
        conn.execute(text(_CLOSING))


def due_football(engine, now) -> List[tuple]:
    """[(match_id, inicio UTC)] terminados y sin liquidar, del más viejo al más nuevo."""
    tables, found = set(inspect(engine).get_table_names()), {}
    with engine.connect() as conn:
        for table, col in (("prediction_log", "fixture_date"), ("selection_log", "kickoff_utc")):
            if table in tables:
                for mid, when in conn.execute(text(f"SELECT match_id, MAX({col}) FROM {table} WHERE settled_at IS NULL GROUP BY match_id")):
                    kick = _kickoff(when)
                    if kick is not None and kick + GAME_LENGTH <= now:
                        found.setdefault(int(mid), kick)
    return sorted(found.items(), key=lambda x: x[1])


def _attempts(engine, sport: str) -> Dict[int, dict]:
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT match_id, attempts, next_at FROM settle_attempts WHERE sport = :s"), {"s": sport}).mappings()
        return {int(r["match_id"]): dict(r) for r in rows}


def _mark(engine, sport: str, match_id: int, before: int, now, reason: Optional[str]) -> None:
    """Anota un fallo con su próxima hora; sin motivo, borra los intentos (ya se liquidó)."""
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM settle_attempts WHERE sport = :s AND match_id = :m"), {"s": sport, "m": match_id})
        if reason:
            wait = min(FIRST_WAIT_H * 2 ** before, MAX_WAIT_H)
            conn.execute(text("INSERT INTO settle_attempts VALUES (:s, :m, :n, :l, :x, :r)"),
                         {"s": sport, "m": match_id, "n": before + 1, "l": _iso(now), "x": _iso(now + timedelta(hours=wait)), "r": reason[:200]})


def _finished(detail: Optional[dict]) -> Optional[str]:
    """None si el partido terminó con marcador; si no, el motivo. «Aplazado» también llega con statusGroup 4."""
    game = (detail or {}).get("game")
    if not game:
        return "la fuente no respondió"
    score = pd.to_numeric((game.get("homeCompetitor") or {}).get("score"), errors="coerce")
    if game.get("statusGroup") != 4 or pd.isna(score) or score < 0:
        return f"sin resultado: {game.get('statusText') or 'no ha terminado'}"
    return None


def save_closing(engine, sport: str, rows: List[dict], now) -> int:
    if not rows:
        return 0
    ensure_tables(engine)
    rows = list({(r["match_id"], r["market_key"], r["house"]): {**r, "sport": sport, "saved_at": _iso(now)} for r in rows}.values())
    cols = ["sport", "match_id", "market_key", "house", "odd", "fair", "observed_at", "minutes_before", "saved_at"]
    with engine.begin() as conn:
        conn.execute(text(f"INSERT INTO closing_price ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)}) "
                          "ON CONFLICT (sport, match_id, market_key, house) DO UPDATE SET "
                          + ", ".join(f"{c} = excluded.{c}" for c in cols[4:])), rows)
    return len(rows)


def _last_before(snap: pd.DataFrame, kick, keys: str = "market_key") -> List[dict]:
    """Última cuota de cada casa y mercado antes del inicio, con los minutos que faltaban."""
    if snap.empty:
        return []
    at = pd.to_datetime(snap["fetched_at"], utc=True, errors="coerce")
    d = snap.assign(_at=at)[at <= kick].sort_values("_at").drop_duplicates(["house", keys], keep="last")
    return [dict(market_key=str(getattr(r, keys)), house=r.house, odd=float(r.odd), fair=None, observed_at=_iso(t),
                 minutes_before=round((kick - t).total_seconds() / 60, 1))
            for r, t in zip(d.itertuples(index=False), d["_at"])]


def football_closing(engine, match_id: int, kick, reference: Callable[[int], pd.DataFrame]) -> List[dict]:
    with engine.connect() as conn:
        keys = set(conn.execute(text("SELECT market_key FROM prediction_log WHERE match_id = :m AND odd IS NOT NULL"), {"m": match_id}).scalars())
        keys |= set(conn.execute(text("SELECT market_key FROM selection_log WHERE match_id = :m"), {"m": match_id}).scalars())
        snap = pd.read_sql(text("SELECT house, market_key, odd, fetched_at FROM odds_snapshot WHERE match_id = :m "
                                "AND house IN ('Rushbet', 'BetPlay')"), conn, params={"m": match_id})
    rows = _last_before(snap, kick)
    try:
        ref = reference(match_id)
    except Exception as exc:  # noqa: BLE001 - sin bwin queda el cierre propio
        log.warning("Sin cierre de bwin: %s", type(exc).__name__)
        ref = pd.DataFrame()
    if ref is not None and not ref.empty:
        rows += [dict(market_key=r.market_key, house="bwin", odd=float(r.odd), fair=float(r.fair), observed_at=None, minutes_before=None)
                 for r in ref.itertuples(index=False)]
    return [dict(r, match_id=match_id) for r in rows if r["market_key"] in keys]


def settle_football(engine=None, limit: int = 60, now: Optional[datetime] = None, detail: Optional[Callable] = None,
                    download: Optional[Callable] = None, reference: Optional[Callable] = None) -> Report:
    """Baja, liquida y guarda el cierre de hasta `limit` partidos terminados. Los que fallan se reintentan después."""
    from analysis import match_info, reference_football, selection_log, tracking

    engine = engine if engine is not None else tracking._tracking_engine()
    if download is None:
        from main import run_full_pipeline as download
    detail, reference = detail or match_info.fetch_game_detail, reference or reference_football.fetch
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    ensure_tables(engine)
    rep, tried, ready = Report(), _attempts(engine, "football"), {}
    due = due_football(engine, now)
    stored = set(selection_log._homes([m for m, _ in due]).index) if due else set()
    from extract.api_client import football_pacer
    from sports.http import StopRun

    for match_id, kick in due:
        blocked = football_pacer().blocked()
        if blocked:
            rep.stopped = blocked
            break
        old = tried.get(match_id)
        if old and pd.Timestamp(old["next_at"]) > now and match_id not in stored:
            rep.waiting += 1
            continue
        if len(ready) + len(rep.failed) >= limit:
            break
        reason = None
        if match_id not in stored:
            try:
                reason = _finished(detail(match_id))
                if reason is None:
                    download(match_id)
                    reason = None if match_id in selection_log._homes([match_id]).index else "se descargó, pero no quedó en la base"
            except StopRun as exc:                      # no es culpa del partido: no se anota intento
                rep.stopped = str(exc)
                break
            except Exception as exc:  # noqa: BLE001 - un partido no detiene a los demás
                reason = f"falló: {type(exc).__name__}"
        _mark(engine, "football", match_id, int(old["attempts"]) if old else 0, now, reason)
        if reason:
            rep.failed[match_id] = reason
        else:
            ready[match_id] = kick
    if ready:
        rep.settled_rows = tracking.settle_pending() + selection_log.settle_pending()
        rep.settled_matches = len(ready)
        for match_id, kick in ready.items():
            rep.closing_rows += save_closing(engine, "football", football_closing(engine, match_id, kick, reference), now)
    return rep


def us_key(family, scope, side, line) -> str:
    return f"{family}.{scope}.{side}." + ("" if line is None or pd.isna(line) else f"{float(line):g}")


def closing_us(cfg, client, limit: int = 60, now: Optional[datetime] = None, engine=None) -> int:
    """Cierre de los partidos de NBA/NHL ya jugados que tienen predicciones y aún no tienen cierre."""
    from sports import odds_store, prediction_log, reference_odds

    eng, table = prediction_log._target(cfg)
    engine = engine if engine is not None else eng
    if not inspect(eng).has_table(table):
        return 0
    ensure_tables(engine)
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    with eng.connect() as conn:
        games = conn.execute(text(f'SELECT game_id, MAX(start_utc) FROM "{table}" WHERE best_odds IS NOT NULL GROUP BY game_id')).all()
    with engine.connect() as conn:
        have = set(conn.execute(text("SELECT DISTINCT match_id FROM closing_price WHERE sport = :s"), {"s": cfg.key}).scalars())
    saved = 0
    for game_id, start in [(int(g), pd.Timestamp(s)) for g, s in games if int(g) not in have and pd.Timestamp(s) + GAME_LENGTH <= now][:limit]:
        snap = odds_store.read_snapshots(cfg, game_id)
        snap = snap[~snap["house"].astype(str).str.contains("apertura")] if not snap.empty else snap
        if not snap.empty:
            snap = snap.assign(odd=snap["odds"], market_key=[us_key(r.family, r.scope, r.side, r.line) + (f".{r.participant}" if r.participant else "")
                                                             for r in snap.itertuples(index=False)])
        rows = [r for r in _last_before(snap, start) if r["house"] != "bwin"]
        try:
            ref = reference_odds.fetch(cfg, game_id, client)
        except Exception as exc:  # noqa: BLE001
            log.warning("Sin cierre de bwin: %s", type(exc).__name__)
            ref = pd.DataFrame()
        rows += [dict(market_key=us_key(r.family, r.scope, r.side, r.line), house="bwin", odd=float(r.odds), fair=float(r.fair),
                      observed_at=None, minutes_before=None) for r in ref.itertuples(index=False)]
        saved += save_closing(engine, cfg.key, [dict(r, match_id=game_id) for r in rows], now)
    return saved


def beats_closing(engine=None) -> pd.DataFrame:
    """Por deporte y familia: selecciones publicadas con cierre de bwin y diferencia media (cuota tomada × prob. de cierre − 1)."""
    from analysis import tracking

    engine = engine if engine is not None else tracking._tracking_engine()
    cols = ["family", "column", "n", "matches", "clv"]
    if not {"selection_log", "closing_price"} <= set(inspect(engine).get_table_names()):
        return pd.DataFrame(columns=cols)
    d = pd.read_sql(text('SELECT s.match_id, s.family, s."column", s.odds, c.fair FROM selection_log s JOIN closing_price c '
                         "ON c.sport = 'football' AND c.match_id = s.match_id AND c.market_key = s.market_key AND c.house = 'bwin' "
                         "WHERE (s.retro IS NULL OR s.retro = 0) AND c.fair IS NOT NULL"), engine)
    if d.empty:
        return pd.DataFrame(columns=cols)
    d["clv"] = d["odds"] * d["fair"] - 1
    return d.groupby(["family", "column"], as_index=False).agg(n=("clv", "size"), matches=("match_id", "nunique"), clv=("clv", "mean"))
