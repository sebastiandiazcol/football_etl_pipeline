# tools/capture_odds.py
"""Guarda la cuota de cierre (unos minutos antes del inicio) de los partidos que ya se analizaron o exportaron.

Sin esto solo se guardan cuotas al abrir o exportar un partido, y casi nunca queda la del cierre, que es la medida más
exigente de un modelo. Mira en la base qué partidos analizados empiezan pronto, espera hasta `lead` minutos antes de
cada uno y consulta Rushbet, BetPlay y bwin una sola vez. Antes, entre 50 y 15 minutos antes, recalcula el análisis y guarda
una versión nueva del archivo; deja de intentarlo cuando ya salió con la alineación oficial (`tools/auto_export.py`). La cuota
de cierre va primero: un archivo que no acabaría antes del próximo cierre espera a que se guarde.

Nunca guarda un precio de un partido empezado o aplazado. No imprime la conexión (los registros de Actions son públicos).
Uso: python -m tools.capture_odds [--horizon 75] [--lead 8]
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import inspect, text  # noqa: E402

from tools.daily_update import _setup_logging, safe_text  # noqa: E402

BOGOTA = timezone(timedelta(hours=-5))          # `prediction_log.fixture_date` guarda la hora local sin zona
EXPORT_MIN = (50.0, 30.0, 15.0)                 # intentos de nueva versión: para cuando la alineación es la oficial
FIRST_FILE = timedelta(minutes=10)              # sin base compartida, el primero de fútbol baja 20 partidos por equipo (medido: 8,5)
MAX_SHIFT = timedelta(hours=1)                  # si el inicio se movió más que esto, el partido se aplazó
_sleep = time.sleep


def upcoming(engine, now: datetime, horizon_min: float) -> List[Tuple[str, int, datetime]]:
    """[(deporte, partido, inicio UTC)] de los partidos ya analizados que empiezan en los próximos minutos."""
    end = now + timedelta(minutes=horizon_min)
    tables, found = set(inspect(engine).get_table_names()), []
    with engine.connect() as conn:
        if "prediction_log" in tables:
            lo, hi = ((t.astimezone(BOGOTA)).strftime("%Y-%m-%dT%H:%M:%S") for t in (now, end))
            rows = conn.execute(text("SELECT DISTINCT match_id, fixture_date FROM prediction_log WHERE settled_at IS NULL "
                                     "AND fixture_date > :lo AND fixture_date <= :hi"), {"lo": lo, "hi": hi})
            found += [("football", int(m), datetime.fromisoformat(d[:19]).replace(tzinfo=BOGOTA).astimezone(timezone.utc))
                      for m, d in rows]
        for sport in ("nba", "nhl"):
            if f"{sport}_odds_snapshot" in tables:
                lo, hi = (t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in (now, end))
                rows = conn.execute(text(f"SELECT DISTINCT game_id, start_utc FROM {sport}_odds_snapshot "
                                         "WHERE start_utc > :lo AND start_utc <= :hi"), {"lo": lo, "hi": hi})
                found += [(sport, int(g), datetime.fromisoformat(s.replace("Z", "+00:00"))) for g, s in rows]
    return sorted(found, key=lambda x: (x[2], x[0], x[1]))


def _open_game(detail: Optional[dict], now: datetime) -> Tuple[Optional[dict], str]:
    """(partido con `_kick`, "") si sigue programado y cerca; (None, motivo) si no se debe guardar nada."""
    from analysis.pipeline import kickoff_to_utc

    game = (detail or {}).get("game") or {}
    kick = kickoff_to_utc(game.get("startTime"))
    if kick is None:
        return None, "sin captura: no se pudo leer el partido"
    if game.get("statusGroup") != 2 or now >= kick:
        return None, "sin captura: ya empezó o no está programado"
    if kick - now > MAX_SHIFT:
        return None, "sin captura: aplazado"
    return dict(game, _kick=kick), ""


def capture_football(match_id: int, now: Callable[[], datetime], detail: Optional[dict]) -> str:
    from analysis import odds, reference_football, tracking

    game, why = _open_game(detail, now())
    if game is None:
        return why
    known = tracking.odds_history(match_id)["market_key"].astype(str)
    names = sorted({k.split(".")[2] for k in known if k.startswith("player.") and len(k.split(".")) == 4})
    res = odds.get_odds(game["homeCompetitor"]["name"], game["awayCompetitor"]["name"], game["_kick"], player_names=names,
                        competition=game.get("competitionDisplayName"))
    try:
        reference = reference_football.fetch(match_id)
    except Exception:  # noqa: BLE001 - bwin es solo comparación
        reference = None
    if now() >= game["_kick"]:
        return "sin captura: el partido empezó durante la consulta"
    n = tracking.log_odds_snapshot(match_id, res.odds, only_changes=False) if res.status == odds.STATUS_OK else 0
    ref = tracking.log_reference(match_id, reference, only_changes=False)
    missing = odds.missing_text(res)
    return f"{n} cuotas y {ref} de bwin" + (f"; falta {missing}" if missing else "")


def capture_sport(sport: str, game_id: int, now: Callable[[], datetime], detail: Optional[dict]) -> str:
    from sports.config import load_sport
    from sports.http import ApiClient
    from sports.ladders import summary_text
    from sports.odds import get_sport_odds
    from sports.odds_store import save_snapshot
    from sports.service import _reference

    game, why = _open_game(detail, now())
    if game is None:
        return why
    cfg = load_sport(sport)
    res = get_sport_odds(cfg, game["homeCompetitor"]["name"], game["awayCompetitor"]["name"], game["_kick"])
    if res.status != "ok":
        return f"sin captura: {res.status}"
    res.reference = _reference(cfg, game_id, ApiClient(cfg.ui_pause_s, 3))
    if now() >= game["_kick"]:
        return "sin captura: el partido empezó durante la consulta"
    rungs = summary_text(getattr(res, "ladder_summary", None))       # escaleras «N+»: guardadas y dejadas fuera
    return f"{save_snapshot(cfg, game_id, game['_kick'], res)} cuotas" + (f"; {rungs}" if rungs else "")


def capture(sport: str, match_id: int, now: Callable[[], datetime]) -> str:
    from analysis.match_info import fetch_game_detail

    detail = fetch_game_detail(match_id)
    if sport == "football":
        return capture_football(match_id, now, detail)
    return capture_sport(sport, match_id, now, detail)


def reexport(sport: str, match_id: int, kick: datetime, now: Callable[[], datetime]) -> Tuple[str, bool]:
    """Nueva versión del archivo con lo publicado hasta ahora. (texto, ¿con alineación oficial?)."""
    from analysis.match_info import fetch_game_detail
    from tools import auto_export

    detail = fetch_game_detail(match_id)
    game, why = _open_game(detail, now())
    if game is None:
        return why, False
    done, lineup = auto_export.run(sport, match_id, detail, kick, now)
    return done, lineup == "oficial"


def plan(games: List[tuple], lead_min: float) -> List[tuple]:
    """[(hora, tarea, deporte, partido, inicio)] en orden: nueva versión del archivo y, al final, la cuota de cierre."""
    jobs = [(kick - timedelta(minutes=m), "archivo", sport, mid, kick) for sport, mid, kick in games for m in EXPORT_MIN]
    jobs += [(kick - timedelta(minutes=lead_min), "cierre", sport, mid, kick) for sport, mid, kick in games]
    return sorted(jobs, key=lambda x: (x[0], x[1] != "cierre", x[2], x[3]))


class _Pace:
    """Cuánto tarda un archivo: lo más que se ha visto en esta ejecución, aparte los que ya tenían sus datos bajados."""

    def __init__(self):
        from db import football_store

        try:
            shared = football_store.store_engine() is not None
        except football_store.StoreUnavailable:
            shared = False
        self._guess = timedelta(0) if shared else FIRST_FILE
        self._took, self._ready = {}, set()

    def expected(self, sport: str, match_id: int) -> timedelta:
        ready = (sport, match_id) in self._ready
        return self._took.get((sport, ready), self._guess if sport == "football" and not ready else timedelta(0))

    def note(self, sport: str, match_id: int, took: timedelta) -> None:
        key = (sport, (sport, match_id) in self._ready)
        self._took[key] = max(took, self._took.get(key, took))
        self._ready.add((sport, match_id))


def _next(jobs: List[tuple], now: datetime, pace: _Pace) -> tuple:
    """La primera por hora, salvo los archivos que no acabarían antes del próximo cierre. Todo partido tiene uno pendiente."""
    closing = next(j for j in jobs if j[1] == "cierre")
    return next(j for j in jobs if j is closing or max(j[0], now) + pace.expected(*j[2:4]) <= closing[0])


def run(engine, horizon_min: float, lead_min: float, now: Callable[[], datetime], exports: bool = True) -> int:
    games, code, official, pace = upcoming(engine, now(), horizon_min), 0, set(), _Pace()
    engine.dispose()                                       # la espera no debe mantener despierta la base
    print(f"Partidos analizados que empiezan en {horizon_min:.0f} min: {len(games)}", flush=True)
    jobs = [j for j in plan(games, lead_min) if exports or j[1] == "cierre"]
    while jobs:
        job = when, task, sport, match_id, kick = _next(jobs, now(), pace)
        jobs.remove(job)
        same = [j for j in jobs if j[1] == "archivo" and j[2:4] == (sport, match_id)]
        if task == "cierre":
            jobs = [j for j in jobs if j not in same]      # guardada la cuota de cierre, otro archivo ya no sirve
        elif (sport, match_id) in official or any(j[0] <= now() for j in same):
            continue                                       # ya salió con la oficial, o toca el siguiente intento
        wait = (when - now()).total_seconds()
        if wait > 0:
            _sleep(wait)
        began = now()
        try:
            if task == "archivo":
                outcome, done = reexport(sport, match_id, kick, now)
                if done:
                    official.add((sport, match_id))
                if not outcome.startswith("sin captura"):
                    pace.note(sport, match_id, now() - began)
            else:
                outcome = capture(sport, match_id, now)
        except Exception as exc:  # noqa: BLE001 - un partido no detiene a los demás
            outcome, code = f"falló: {type(exc).__name__}", 1
        print(f"{sport} {match_id} {task}: {safe_text(outcome)}", flush=True)
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description="Guarda la cuota de cierre de los partidos analizados")
    parser.add_argument("--horizon", type=float, default=75.0)
    parser.add_argument("--lead", type=float, default=8.0)
    args = parser.parse_args()
    _setup_logging()
    from analysis import tracking
    from db import database
    from db.migrations import ensure_tracking_schema

    if not database.TRACKING_IS_EXTERNAL:
        print("Sin DATABASE_URL: no hay base externa donde guardar. Nada que hacer.")
        return 1
    try:
        database.init_db()
        ensure_tracking_schema()
        if database.TRACKING_ERROR:
            print("La base externa no responde. No se guardó ninguna cuota; se reintenta en la próxima corrida.")
            return 1
        return run(tracking._tracking_engine(), args.horizon, args.lead, lambda: datetime.now(timezone.utc))
    except Exception as exc:  # noqa: BLE001 - sin traza: los registros son públicos
        print(f"No se pudo leer la base: {type(exc).__name__}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
