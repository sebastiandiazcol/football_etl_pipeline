# sports/freshness.py
"""Datos al día antes de exportar (NBA/NHL).

Antes de cada exportación se mira el calendario de los dos equipos y de sus últimos rivales en 365scores y se bajan
solo los partidos ya jugados que falten en la base. Si después de eso falta alguno, el dossier dice «DATOS
DESACTUALIZADOS» con la fecha del último partido guardado y ninguna fila puede pasar (CON VALOR ni DIVERSIÓN).
Parámetros en `[freshness]` del archivo del deporte.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional, Set

import pandas as pd

FINISHED = 4
STALE_REASON = "datos desactualizados"


def _cfg(cfg) -> dict:
    f = (getattr(cfg, "raw", {}) or {}).get("freshness", {})
    return {"team_games": int(f.get("team_games", 10)), "rival_games": int(f.get("rival_games", 5)),
            "rivals_from_last": int(f.get("rivals_from_last", 5))}


def _start(g: dict) -> Optional[pd.Timestamp]:
    try:
        t = pd.Timestamp(g.get("startTime"))
        return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    except (TypeError, ValueError):
        return None


def _finished(cfg, games: List[dict], now) -> List[dict]:
    now = pd.Timestamp(now)
    out = [g for g in games or [] if g.get("id") is not None and g.get("competitionId") in cfg.competition_ids
           and g.get("statusGroup") == FINISHED and (_start(g) is not None and _start(g) < now)]
    return sorted(out, key=lambda g: _start(g), reverse=True)


def find_missing(cfg, schedules: Dict[int, List[dict]], stored: Set[int], now) -> List[dict]:
    """Partidos ya jugados de la competición, de los calendarios dados, que no están en la base (más nuevo primero)."""
    seen: Dict[int, dict] = {}
    for games in schedules.values():
        for g in _finished(cfg, games, now):
            if int(g["id"]) not in stored:
                seen[int(g["id"])] = g
    tz = getattr(cfg, "timezone", "UTC")
    return [{"game_id": gid, "date": _start(g).tz_convert(tz).strftime("%d/%m/%Y"),
             "home_id": (g.get("homeCompetitor") or {}).get("id"), "away_id": (g.get("awayCompetitor") or {}).get("id")}
            for gid, g in sorted(seen.items(), key=lambda kv: _start(kv[1]), reverse=True)]


# ----------------------------------------------------------------------------- red (se reemplaza en las pruebas)

def _schedule(cfg, team_id: int, last_n: int, client) -> List[dict]:
    from sports.extract import fetch_team_schedule, record_schedule

    games = fetch_team_schedule(client, cfg, int(team_id), int(last_n))
    record_schedule(cfg, games, coverage_team_ids=[int(team_id)], source="team")   # descanso: calendario conocido
    return games


def _stored_ids(cfg) -> Set[int]:
    from sports import remote

    ids: Set[int] = set()
    ids |= remote.remote_game_ids(cfg)      # si la base externa no responde, falla: no es «no hay partidos»
    try:
        ids |= remote.local_gold_game_ids(cfg)
    except Exception:  # noqa: BLE001
        pass
    return ids


def _ingest(cfg, ids: List[int], client, progress=None):
    from sports.extract import run_ingest

    return run_ingest(cfg, ids, client, progress)


def check_and_update(cfg, home_id: int, away_id: int, client, now=None, download: bool = True,
                     progress=None) -> dict:
    """{"stale", "missing": [{game_id, date, home_id, away_id}], "last_date", "downloaded", "checked_teams", "stopped"}."""
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    p = _cfg(cfg)
    schedules: Dict[int, List[dict]] = {}
    for tid in (int(home_id), int(away_id)):
        schedules[tid] = _schedule(cfg, tid, p["team_games"], client)
    rivals: List[int] = []
    for tid in (int(home_id), int(away_id)):
        for g in _finished(cfg, schedules[tid], now)[: p["rivals_from_last"]]:
            for side in ("homeCompetitor", "awayCompetitor"):
                rid = (g.get(side) or {}).get("id")
                if rid is not None and int(rid) not in schedules and int(rid) not in rivals:
                    rivals.append(int(rid))
    for rid in rivals:
        schedules[rid] = _schedule(cfg, rid, p["rival_games"], client)
    # solo el tramo pedido de cada equipo (no toda su historia)
    window = {t: _finished(cfg, g, now)[: (p["team_games"] if t in (int(home_id), int(away_id)) else p["rival_games"])]
              for t, g in schedules.items()}
    stored = _stored_ids(cfg)
    missing = find_missing(cfg, window, stored, now)
    downloaded, stopped = 0, None
    if download and missing:
        rep = _ingest(cfg, [m["game_id"] for m in missing], client, progress)
        downloaded, stopped = int(getattr(rep, "downloaded", 0) or 0), getattr(rep, "stopped", None)
        stored = _stored_ids(cfg)
        missing = find_missing(cfg, window, stored, now)
    done = [g for games in window.values() for g in games if int(g["id"]) in stored]
    last = max((_start(g) for g in done), default=None)
    last = last.tz_convert(getattr(cfg, "timezone", "UTC")) if last is not None else None
    return {"stale": bool(missing), "missing": missing, "last_date": last.strftime("%d/%m/%Y") if last is not None else None,
            "downloaded": downloaded, "checked_teams": len(schedules), "stopped": stopped}


# ----------------------------------------------------------------------------- efecto en el dossier

def block_selections(sels: List[dict], reason: str = STALE_REASON) -> List[dict]:
    """Ninguna fila pasa (datos desactualizados, portero sin confirmar): columna vacía y el motivo en los filtros."""
    out = []
    for s in sels:
        s = dict(s)
        s["failed_value"] = [reason] + [x for x in s.get("failed_value") or [] if x != reason]
        s["failed_fun"] = [reason] + [x for x in s.get("failed_fun") or [] if x != reason]
        s["column"] = None
        out.append(s)
    return out


def banner(info: Optional[dict]) -> str:
    if not info or not info.get("stale"):
        return ""
    miss = info.get("missing") or []
    dates = sorted({m["date"] for m in miss}, key=lambda d: pd.Timestamp(pd.to_datetime(d, dayfirst=True)))
    return (f"**DATOS DESACTUALIZADOS**: último partido guardado de estos equipos el {info.get('last_date') or 'sin dato'}; "
            f"faltan {len(miss)} partidos ya jugados ({', '.join(dates)}). Ninguna fila pasa y esta exportación no cuenta "
            "para los 200 partidos. Usa «Actualizar datos» y vuelve a exportar.")


# ----------------------------------------------------------------------------- actualización ligera (botón y diaria)

def _last_stored_day(cfg):
    """Día (hora local del deporte) del último partido guardado en la base; None si no hay."""
    from sports.remote import read_all_team_games

    tg = read_all_team_games(cfg)
    if tg is None or tg.empty:
        return None
    last = pd.to_datetime(tg["start_utc"]).max()
    last = last.tz_localize("UTC") if last.tzinfo is None else last
    return last.tz_convert(cfg.timezone).date()


def _record(cfg, games: List[dict]) -> None:
    from sports.extract import record_schedule

    record_schedule(cfg, games, coverage_team_ids=None, source="day")


def _record_window(cfg, games: List[dict]) -> None:
    """Varios días listados seguidos: el calendario de los equipos vistos se conoce completo del primer partido al
    último (un tramo solo). Con un tramo por día no se podía unir un partido con el de la noche anterior, y el descanso
    de todo lo que publicaba la actualización automática quedaba en blanco."""
    from sports.extract import record_schedule

    record_schedule(cfg, games, coverage_team_ids=None, source="days")


def update_recent(cfg, client, now=None, max_days: Optional[int] = None, progress=None) -> dict:
    """Desde el día del último partido guardado hasta hoy: lista cada día de la competición y baja solo los partidos
    terminados que falten. {"days", "missing", "downloaded", "failed", "stopped", "published"}."""
    from sports.extract import BASE, BASE_PARAMS

    now = pd.Timestamp(now or datetime.now(timezone.utc))
    today = now.tz_convert(cfg.timezone).date()
    max_days = int(max_days or (getattr(cfg, "raw", {}) or {}).get("freshness", {}).get("max_days", 10))
    start = _last_stored_day(cfg) or today
    start = max(start, today - pd.Timedelta(days=max_days - 1))
    days = list(pd.date_range(start, today, freq="D"))
    found: Dict[int, dict] = {}
    runs: List[List[dict]] = [[]]         # partidos de cada racha de días listados sin fallo
    for day in days:
        params = dict(BASE_PARAMS, sports=cfg.sport_id, startDate=day.strftime("%d/%m/%Y"),
                      endDate=day.strftime("%d/%m/%Y"), showOdds="false")
        status, data = client.get_json(f"{BASE}/games/allscores/", params)
        if status != 200 or not isinstance(data, dict):
            runs.append([])               # ese día no se vio: lo de antes y lo de después no se pueden unir
            continue
        games = [g for g in data.get("games") or [] if g.get("competitionId") in cfg.competition_ids]
        _record(cfg, games)
        runs[-1].extend(games)
        for g in _finished(cfg, games, now):
            found[int(g["id"])] = g
    for games in runs:
        if games:
            _record_window(cfg, games)
    stored = _stored_ids(cfg)
    missing = sorted(gid for gid in found if gid not in stored)
    rep = _ingest(cfg, missing, client, progress) if missing else None
    return {"days": len(days), "missing": len(missing), "downloaded": int(getattr(rep, "downloaded", 0) or 0),
            "failed": int(getattr(rep, "failed", 0) or 0), "stopped": getattr(rep, "stopped", None),
            "published": getattr(rep, "published", None)}
