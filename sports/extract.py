# sports/extract.py
"""Extracción a Bronze: el JSON crudo de cada endpoint de un partido, listados de temporada por paginado y una
ingesta reanudable (lo ya descargado no se vuelve a pedir)."""
from __future__ import annotations

import logging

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


log = logging.getLogger(__name__)


@dataclass
class IngestReport:
    downloaded: int = 0
    skipped: int = 0
    failed: int = 0
    stopped: Optional[str] = None
    requests: int = 0
    published: Optional[bool] = None   # None: sin base externa; False: no se pudo subir (queda en local)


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


def fetch_team_schedule(client, cfg: SportConfig, team_id: int, last_n: int) -> List[dict]:
    """Todos los partidos del equipo que aparecen en sus listados (cualquier competición y estado), retrocediendo
    hasta reunir `last_n` finalizados de la competición. Es un tramo contiguo de su calendario."""
    seen: Dict[int, dict] = {}
    finished = set()
    url, params = f"{BASE}/games/results/", dict(BASE_PARAMS, competitors=int(team_id))
    for _ in range(MAX_TEAM_PAGES):
        status, data = client.get_json(url, params)
        for g in (data or {}).get("games") or []:
            if g.get("id") is None:
                continue
            seen[int(g["id"])] = g
            if _wanted(cfg, g) and g.get("statusGroup") == FINISHED:
                finished.add(int(g["id"]))
        prev = ((data or {}).get("paging") or {}).get("previousPage")
        if len(finished) >= last_n or not prev or not (data or {}).get("games"):
            break
        url, params = SITE + prev, None
    return list(seen.values())


def latest_finished(cfg: SportConfig, games: List[dict], last_n: int) -> List[dict]:
    done = [g for g in games if _wanted(cfg, g) and g.get("statusGroup") == FINISHED]
    return sorted(done, key=lambda g: g.get("startTime") or "", reverse=True)[: int(last_n)]


def list_team_games(client, cfg: SportConfig, team_id: int, last_n: int) -> List[dict]:
    """Los `last_n` partidos finalizados más recientes del equipo en la competición, del más nuevo al más viejo."""
    return latest_finished(cfg, fetch_team_schedule(client, cfg, team_id, last_n), last_n)


def record_schedule(cfg: SportConfig, games: List[dict], coverage_team_ids: Optional[List[int]] = None,
                    source: str = "list") -> int:
    """Guarda en Silver el calendario visto y el tramo en que se conoce completo para `coverage_team_ids` (todos los
    equipos del listado si es None). El descanso en Gold solo se calcula dentro de esos tramos."""
    from sports.models import ScheduleCoverage, ScheduleGame
    from sports.silver import _parse_start

    rows = []
    for g in games or []:
        if g.get("id") is None or not g.get("startTime"):
            continue
        start_utc, start_local = _parse_start(g["startTime"], cfg.timezone)
        rows.append(ScheduleGame(game_id=int(g["id"]), competition_id=g.get("competitionId"), season_num=g.get("seasonNum"),
                                 stage_num=g.get("stageNum"), start_utc=start_utc, start_local=start_local,
                                 home_id=(g.get("homeCompetitor") or {}).get("id"),
                                 away_id=(g.get("awayCompetitor") or {}).get("id"), status_group=g.get("statusGroup")))
    if not rows:
        return 0
    ensure_sport_schema(cfg.key)
    teams = coverage_team_ids if coverage_team_ids is not None else sorted(
        {t for r in rows for t in (r.home_id, r.away_id) if t is not None})
    lo, hi = min(r.start_utc for r in rows), max(r.start_utc for r in rows)
    with Session(get_engines(cfg.key).silver) as s:
        for r in rows:
            s.merge(r)
        for t in teams:
            s.add(ScheduleCoverage(team_id=int(t), start_utc=lo, end_utc=hi, source=source))
        s.commit()
    return len(rows)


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
               progress: Optional[Callable[[int, int, str], None]] = None, skip_remote: bool = True) -> IngestReport:
    """Descarga los partidos que falten y pasa cada uno a Silver apenas queda en Bronze (así un corte de cualquier
    tipo no deja partidos varados). Antes carga lo que una corrida anterior dejó en Bronze sin Silver. Con
    `skip_remote` (la app) salta los partidos que ya están en la base externa; la descarga local completa
    (`skip_remote=False`) los baja igual para tener el archivo entero. Al final reconstruye Gold (también si se detuvo
    a mitad) y sube a la base externa lo nuevo y todo lo del Gold local que aún no esté allí; si eso falla, todo queda
    en local, `published` es False y la próxima corrida lo vuelve a intentar."""
    from sports import remote
    from sports.gold import build_gold
    from sports.silver import rebuild_silver_from_bronze, stranded_game_ids

    ensure_sport_schema(cfg.key)
    eng = get_engines(cfg.key)
    rep = IngestReport()
    touched: List[int] = list(stranded_game_ids(cfg))
    if touched:
        rebuild_silver_from_bronze(cfg, touched)
    try:
        published_ids = remote.remote_game_ids(cfg)
    except Exception:  # noqa: BLE001 - base externa caída: se decide solo con lo local
        log.exception("No se pudo leer la base externa")
        published_ids = set()
    total = len(game_ids)
    try:
        for i, gid in enumerate(game_ids, 1):
            if skip_remote and int(gid) in published_ids:
                rep.skipped += 1
                continue
            with Session(eng.bronze) as b:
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
                rebuild_silver_from_bronze(cfg, [gid])
                touched.append(int(gid))
                rep.downloaded += 1
            else:
                rep.failed += 1
            if progress:
                progress(i, total, f"partido {gid}")
    finally:
        build_gold(cfg)
        rep.requests = getattr(client, "count", 0)
        if remote.remote_engine() is not None:
            try:
                pending = sorted(set(touched) | (remote.local_gold_game_ids(cfg) - published_ids))
                if pending:
                    remote.publish(cfg, pending)
                rep.published = True
            except Exception:  # noqa: BLE001 - Neon caído: lo local queda y se puede volver a publicar
                log.exception("No se pudo subir %s a la base externa", cfg.key)
                rep.published = False
    return rep
