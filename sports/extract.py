# sports/extract.py
"""Extracción a Bronze: el JSON crudo de cada endpoint de un partido, listados de temporada por paginado y una
ingesta reanudable (lo ya descargado no se vuelve a pedir)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from sqlalchemy.orm import Session

from sports.config import SportConfig
from sports.http import BASE, BASE_PARAMS, SITE, StopRun
from sports.models import RawPayload, utcnow
from sports.storage import ensure_sport_schema, get_engines

FINISHED = 4
MAX_TEAM_PAGES = 6


@dataclass
class IngestReport:
    downloaded: int = 0
    skipped: int = 0
    failed: int = 0
    stopped: Optional[str] = None
    requests: int = 0


def _save(session, game_id, endpoint: str, url: str, params: Optional[dict], status: int, data) -> None:
    session.add(RawPayload(game_id=game_id, endpoint=endpoint, url=url, params_json=json.dumps(params or {}),
                           status_code=status, raw_json=json.dumps(data, ensure_ascii=False) if data is not None else None,
                           fetched_at=utcnow()))


def fetch_game_bundle(client, cfg: SportConfig, game_id: int, bronze_session) -> bool:
    """Pide `game/`, `game/stats/` por cada período configurado y el jugada a jugada. True si quedaron el partido y
    sus estadísticas completas."""
    game_id = int(game_id)
    url = f"{BASE}/game/"
    params = dict(BASE_PARAMS, gameId=game_id)
    status, game = client.get_json(url, params)
    _save(bronze_session, game_id, "game", url, params, status, game)
    stats_ok = False
    for period, filter_id in cfg.stats_filters.items():
        url = f"{BASE}/game/stats/"
        params = dict(BASE_PARAMS, games=game_id)
        if filter_id is not None:
            params["filterId"] = filter_id
        s_status, stats = client.get_json(url, params)
        _save(bronze_session, game_id, f"stats_{period}", url, params, s_status, stats)
        if period == "full":
            stats_ok = s_status == 200 and stats is not None
    feed = (((game or {}).get("game") or {}).get("playByPlay") or {}).get("feedURL")
    if feed:
        p_status, pbp = client.get_json(feed)
        _save(bronze_session, game_id, "pbp", feed, None, p_status, pbp)
    bronze_session.flush()
    return status == 200 and game is not None and stats_ok


def _wanted(cfg: SportConfig, g: dict) -> bool:
    return g.get("competitionId") in cfg.competition_ids


def list_competition_games(client, cfg: SportConfig, seasons_back: int, bronze_session=None) -> List[dict]:
    """Partidos finalizados de las últimas `seasons_back` temporadas de la competición, del más viejo al más nuevo.
    Sigue `paging.previousPage` hasta ver una temporada anterior a las pedidas."""
    found: Dict[int, dict] = {}
    min_season = None
    url, params = f"{BASE}/games/results/", dict(BASE_PARAMS, competitions=",".join(map(str, cfg.competition_ids)))
    while url:
        status, data = client.get_json(url, params)
        if bronze_session is not None:
            _save(bronze_session, None, "list", url, params, status, data)
        games = [g for g in (data or {}).get("games") or [] if _wanted(cfg, g)]
        if not games:
            break
        seasons = [g["seasonNum"] for g in games if g.get("seasonNum") is not None]
        if min_season is None and seasons:
            min_season = max(seasons) - int(seasons_back) + 1
        for g in games:
            if g.get("statusGroup") == FINISHED and min_season is not None and (g.get("seasonNum") or 0) >= min_season:
                found[int(g["id"])] = g
        if seasons and min(seasons) < (min_season or 0):
            break
        prev = ((data or {}).get("paging") or {}).get("previousPage")
        url, params = (SITE + prev, None) if prev else (None, None)
    if bronze_session is not None:
        bronze_session.flush()
    return sorted(found.values(), key=lambda g: g.get("startTime") or "")


def list_team_games(client, cfg: SportConfig, team_id: int, last_n: int) -> List[dict]:
    """Los `last_n` partidos finalizados más recientes del equipo en la competición, del más nuevo al más viejo."""
    found: Dict[int, dict] = {}
    url, params = f"{BASE}/games/results/", dict(BASE_PARAMS, competitors=int(team_id))
    for _ in range(MAX_TEAM_PAGES):
        status, data = client.get_json(url, params)
        for g in (data or {}).get("games") or []:
            if _wanted(cfg, g) and g.get("statusGroup") == FINISHED:
                found[int(g["id"])] = g
        prev = ((data or {}).get("paging") or {}).get("previousPage")
        if len(found) >= last_n or not prev or not (data or {}).get("games"):
            break
        url, params = SITE + prev, None
    return sorted(found.values(), key=lambda g: g.get("startTime") or "", reverse=True)[: int(last_n)]


def already_downloaded(bronze_session, game_id: int) -> bool:
    """Hay `game` de un partido finalizado y sus estadísticas completas, ambos con respuesta 200."""
    rows = (bronze_session.query(RawPayload)
            .filter(RawPayload.game_id == int(game_id), RawPayload.status_code == 200,
                    RawPayload.endpoint.in_(["game", "stats_full"]))
            .order_by(RawPayload.fetched_at.desc(), RawPayload.id.desc()).all())
    latest = {}
    for r in rows:
        latest.setdefault(r.endpoint, r)
    if "game" not in latest or "stats_full" not in latest:
        return False
    try:
        return (json.loads(latest["game"].raw_json).get("game") or {}).get("statusGroup") == FINISHED
    except (TypeError, ValueError):
        return False


def run_ingest(cfg: SportConfig, game_ids: List[int], client,
               progress: Optional[Callable[[int, int, str], None]] = None) -> IngestReport:
    """Descarga los partidos que falten, los pasa a Silver y reconstruye Gold (también si se detuvo a mitad)."""
    from sports.gold import build_gold
    from sports.silver import rebuild_silver_from_bronze

    ensure_sport_schema(cfg.key)
    eng = get_engines(cfg.key)
    rep = IngestReport()
    loaded: List[int] = []
    total = len(game_ids)
    with Session(eng.bronze) as b:
        for i, gid in enumerate(game_ids, 1):
            if already_downloaded(b, gid):
                rep.skipped += 1
                continue
            try:
                ok = fetch_game_bundle(client, cfg, gid, b)
            except StopRun as exc:
                b.rollback()
                rep.stopped = str(exc)
                break
            b.commit()
            if ok:
                rep.downloaded += 1
                loaded.append(gid)
            else:
                rep.failed += 1
            if progress:
                progress(i, total, f"partido {gid}")
    if loaded:
        rebuild_silver_from_bronze(cfg, loaded)
    build_gold(cfg)
    rep.requests = getattr(client, "count", 0)
    return rep
