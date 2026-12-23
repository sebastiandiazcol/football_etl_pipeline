# sports/silver.py
"""Bronze → Silver, común a NBA y NHL.

Entrada: el JSON de `game/`, el de `game/stats/` por período y el jugada a jugada. Salida: filas en las tablas de
`sports/models.py`. Cargar un partido reemplaza sus filas, salvo `availability`, que se acumula con la hora de
consulta (para saber qué se sabía de las bajas y cuándo).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo

from sports.config import SportConfig
from sports.identity import normalize_name
from sports.models import (
    Availability, Game, GameEvent, GamePeriod, PbpEvent, Player, PlayerStat, ShotChart, Team, TeamStat,
)
from sports.values import parse_stat_value

PLAYER_STATUSES = {"Starting", "Substitute"}
AVAILABILITY_STATUSES = {"Missing", "Doubtful"}
STRENGTH_PREFIX = {"superioridad numérica": "pp", "power play": "pp", "inferioridad numérica": "sh", "shorthanded": "sh"}


def score_value(value) -> Optional[float]:
    """Marcador de la API: -1 (período sin jugar, partido aplazado) y vacíos son nulos."""
    v = _num(value)
    return v if v is not None and v >= 0 else None


def period_key(name: str) -> Optional[str]:
    """«1C» → q1, «P2» → p2, «OT» → ot1, «OT2» → ot2, «Penalti» → so; «Resultado» → None (no es un período)."""
    raw = str(name or "").strip()
    if not raw or raw.lower() == "resultado":
        return None
    m = re.fullmatch(r"(\d+)C", raw, re.I)
    if m:
        return f"q{int(m.group(1))}"
    m = re.fullmatch(r"P(\d+)", raw, re.I)
    if m:
        return f"p{int(m.group(1))}"
    m = re.fullmatch(r"OT(\d*)", raw, re.I)
    if m:
        return f"ot{int(m.group(1) or 1)}"
    if raw.lower() in ("penalti", "penaltis", "so", "shootout"):
        return "so"
    return raw.lower()


def _num(x) -> Optional[float]:
    try:
        return None if x is None else float(x)
    except (TypeError, ValueError):
        return None


def _parse_start(value: str, tz: str):
    if not value:
        return None, None
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(tz))
    return dt.astimezone(timezone.utc).replace(tzinfo=None), dt.astimezone(ZoneInfo(tz)).isoformat()


def _strength(comment: str) -> Optional[str]:
    head = str(comment or "").split(" - ")[0].strip().lower() if " - " in str(comment or "") else ""
    return STRENGTH_PREFIX.get(head)


def _played_overtimes(cfg: SportConfig, staged: int, shootout: bool, pbp_json: Optional[dict]) -> int:
    """Prórrogas jugadas. La API junta todas en una sola etapa «OT»; el jugada a jugada sí numera los períodos (NBA: 5 y
    6 son dos prórrogas; NHL: el que sigue a la prórroga es la tanda de penales). Nunca menos que las etapas del partido."""
    if not staged:
        return 0
    last = 0
    for msg in (pbp_json or {}).get("Messages") or []:
        try:
            last = max(last, int(msg.get("Period")))
        except (TypeError, ValueError):
            continue
    return max(staged, last - cfg.regulation_periods - int(shootout))


def _delete_game_rows(session, game_id: int) -> None:
    for model in (GamePeriod, TeamStat, PlayerStat, PbpEvent, ShotChart, GameEvent):
        session.query(model).filter(model.game_id == game_id).delete(synchronize_session=False)


def availability_rows(game: dict, fetched_at: datetime) -> List[Availability]:
    rows = []
    for side in ("homeCompetitor", "awayCompetitor"):
        comp = game.get(side) or {}
        for m in (comp.get("lineups") or {}).get("members") or []:
            if m.get("statusText") not in AVAILABILITY_STATUSES:
                continue
            injury = m.get("injury") or {}
            rows.append(Availability(game_id=int(game["id"]), team_id=comp.get("id"), player_id=m.get("id"),
                                     status_text=m.get("statusText"), reason=injury.get("reason"),
                                     expected_return=injury.get("expectedReturn"), fetched_at=fetched_at))
    return rows


def game_to_silver(cfg: SportConfig, session, game_json: dict, stats_by_period: Dict[str, Optional[dict]],
                   pbp_json: Optional[dict], fetched_at: datetime, record_availability: bool = True) -> int:
    game = (game_json or {}).get("game") or {}
    game_id = int(game["id"])
    home, away = game.get("homeCompetitor") or {}, game.get("awayCompetitor") or {}
    _delete_game_rows(session, game_id)

    # equipos y jugadores (nombres para cruzar con las casas)
    for comp in (home, away):
        if comp.get("id"):
            session.merge(Team(team_id=comp["id"], name=comp.get("name"), short_name=comp.get("shortName"),
                               normalized=normalize_name(comp.get("name") or "")))
    members = {m.get("id"): m for m in game.get("members") or [] if m.get("id") is not None}
    for pid, m in members.items():
        session.merge(Player(player_id=pid, athlete_id=m.get("athleteId"), team_id=m.get("competitorId"),
                             name=m.get("name"), short_name=m.get("shortName"),
                             normalized=normalize_name(m.get("name") or ""), jersey=m.get("jerseyNumber")))

    # períodos y prórroga
    periods: Dict[str, tuple] = {}
    raw_names: Dict[str, Optional[str]] = {}
    for st in game.get("stages") or []:
        key = period_key(st.get("name"))
        if key is None:
            continue
        periods[key] = (score_value(st.get("homeCompetitorScore")), score_value(st.get("awayCompetitorScore")))
        raw_names[key] = st.get("name")
    prefix = "q" if any(k.startswith("q") for k in periods) else "p"
    reg_keys = [f"{prefix}{i}" for i in range(1, cfg.regulation_periods + 1)]
    reg = [periods.get(k) for k in reg_keys]
    complete = all(r is not None and r[0] is not None and r[1] is not None for r in reg)
    if complete and sum(r[0] for r in reg) != sum(r[1] for r in reg):
        # sin empate al final del tiempo reglamentario no hubo prórroga: la etapa «OT» 0-0 que a veces trae la API no se guarda
        periods = {k: v for k, v in periods.items() if not re.fullmatch(r"ot\d+", k)}
    for key, (h, a) in periods.items():
        session.add(GamePeriod(game_id=game_id, period_key=key, period_raw=raw_names[key], home=h, away=a))
    ot_keys = [k for k in periods if re.fullmatch(r"ot\d+", k)]
    stage_num = game.get("stageNum")
    game_type = cfg.stage_types.get(int(stage_num), "desconocido") if stage_num is not None else "desconocido"
    start_utc, start_local = _parse_start(game.get("startTime") or "", cfg.timezone)
    venue = game.get("venue") or {}
    session.merge(Game(
        game_id=game_id, competition_id=game.get("competitionId"), season_num=game.get("seasonNum"), stage_num=stage_num,
        game_type=game_type, in_model=game_type in cfg.model_types, is_playoffs=game_type == "playoffs",
        start_utc=start_utc, start_local=start_local, venue_name=venue.get("name"),
        attendance=venue.get("attendance"), home_id=home.get("id"), away_id=away.get("id"),
        status_group=game.get("statusGroup"), status_text=game.get("statusText"),
        home_score=score_value(home.get("score")) if game.get("statusGroup") != 2 else None,
        away_score=score_value(away.get("score")) if game.get("statusGroup") != 2 else None,
        home_reg=sum(r[0] for r in reg) if complete else None, away_reg=sum(r[1] for r in reg) if complete else None,
        went_ot=bool(ot_keys) or "so" in periods, ot_periods=_played_overtimes(cfg, len(ot_keys), "so" in periods, pbp_json),
        went_so="so" in periods, fetched_at=fetched_at,
    ))

    # estadísticas de equipo por período (formato largo: entra todo lo que traiga la API)
    for pkey, payload in (stats_by_period or {}).items():
        seen = set()
        for s in (payload or {}).get("statistics") or []:
            ident = (s.get("competitorId"), s.get("id"))
            if None in ident or ident in seen:
                continue
            seen.add(ident)
            v = parse_stat_value(s.get("value"))
            session.add(TeamStat(game_id=game_id, team_id=s["competitorId"], period_key=pkey, stat_id=s["id"],
                                 stat_name=s.get("name"), category=s.get("categoryName"), raw_value=s.get("value"),
                                 num=v.num, made=v.made, attempted=v.attempted, pct=v.pct))

    # jugadores: estadísticas y estado en la alineación
    for comp in (home, away):
        for m in (comp.get("lineups") or {}).get("members") or []:
            pid = m.get("id")
            if pid is None or m.get("statusText") not in PLAYER_STATUSES:
                continue
            seen = set()
            for s in m.get("stats") or []:
                key = f"{s.get('categoryId')}:{s.get('type')}"
                if key in seen:
                    continue
                seen.add(key)
                v = parse_stat_value(s.get("value"))
                session.add(PlayerStat(
                    game_id=game_id, player_id=pid, stat_key=key, team_id=comp.get("id"),
                    athlete_id=(members.get(pid) or {}).get("athleteId"), status_text=m.get("statusText"),
                    position=(m.get("position") or {}).get("name"), formation=(m.get("formation") or {}).get("shortName"),
                    category_id=s.get("categoryId"), stat_name=s.get("name"), raw_value=s.get("value"),
                    num=v.num, made=v.made, attempted=v.attempted, pct=v.pct, seconds=v.seconds))
    if record_availability:
        session.add_all(availability_rows(game, fetched_at))

    # eventos del partido (NHL: goles con subtipo, penalizaciones)
    for i, e in enumerate(game.get("events") or []):
        et = e.get("eventType") or {}
        session.add(GameEvent(game_id=game_id, order=e.get("order", i), team_id=e.get("competitorId"),
                              period_stage_id=e.get("stageId"), game_minute=_num(e.get("gameTime")),
                              clock=e.get("gameTimeDisplay"), player_id=e.get("playerId"),
                              extra_player_ids=json.dumps(e.get("extraPlayers") or []),
                              event_name=et.get("name"), sub_type_name=et.get("subTypeName")))

    # mapa de tiros
    seen_keys = set()
    for e in ((game.get("chartEvents") or {}).get("events")) or []:
        key = str(e.get("key"))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        session.add(ShotChart(game_id=game_id, event_key=key, competitor_num=e.get("competitorNum"),
                              player_id=e.get("playerId"), clock=e.get("time"), status=e.get("status"),
                              x=_num(e.get("line")), y=_num(e.get("side")), type=e.get("type"), sub_type=e.get("subType")))

    # jugada a jugada (la API lo entrega del último al primero)
    messages = list(reversed((pbp_json or {}).get("Messages") or []))
    seen_ids = set()
    for seq, msg in enumerate(messages):
        eid = msg.get("Id")
        if eid is None or eid in seen_ids:
            continue
        seen_ids.add(eid)
        score = msg.get("Score") or [None, None]
        session.add(PbpEvent(
            game_id=game_id, event_id=eid, seq=seq, period=str(msg.get("Period")) if msg.get("Period") is not None else None,
            clock=msg.get("Timeline"), type_name=msg.get("TypeName"), type_id=msg.get("Type"),
            competitor_num=msg.get("CompetitorNum"),
            player_ids=json.dumps([p.get("PID") for p in msg.get("Players") or [] if p.get("PID") is not None]),
            score_home=_num(score[0]) if len(score) > 0 else None, score_away=_num(score[1]) if len(score) > 1 else None,
            comment=msg.get("Comment"), strength=_strength(msg.get("Comment")), is_major=msg.get("IsMajor")))
    session.flush()
    return game_id


def rebuild_silver_from_bronze(cfg: SportConfig, game_ids: Optional[Iterable[int]] = None) -> int:
    """Reconstruye Silver con lo guardado en Bronze (último payload de cada endpoint; las bajas, de todas las
    consultas del partido). `game_ids` limita a esos partidos. Cada partido va en su propia transacción: uno roto se
    registra en el log y no impide cargar los demás. Devuelve cuántos partidos se cargaron."""
    import logging

    from sqlalchemy.orm import Session

    from sports.models import RawPayload
    from sports.storage import get_engines

    eng = get_engines(cfg.key)
    with Session(eng.bronze) as b:
        query = b.query(RawPayload.game_id).filter(RawPayload.game_id.isnot(None), RawPayload.status_code == 200,
                                                   RawPayload.endpoint == "game")
        if game_ids is not None:
            query = query.filter(RawPayload.game_id.in_([int(g) for g in game_ids]))
        ids = sorted({r[0] for r in query.all()})
    n = 0
    for gid in ids:
        try:
            with Session(eng.bronze) as b:
                rows = (b.query(RawPayload).filter(RawPayload.game_id == gid, RawPayload.status_code == 200)
                        .order_by(RawPayload.fetched_at, RawPayload.id).all())
                eps: Dict[str, List[RawPayload]] = {}
                for r in rows:
                    eps.setdefault(r.endpoint, []).append(r)
                games = eps.get("game") or []
                with Session(eng.silver) as s:
                    s.query(Availability).filter(Availability.game_id == gid).delete(synchronize_session=False)
                    for older in games[:-1]:
                        s.add_all(availability_rows(json.loads(older.raw_json).get("game") or {}, older.fetched_at))
                    latest = games[-1]
                    stats = {k[len("stats_"):]: json.loads(v[-1].raw_json) for k, v in eps.items() if k.startswith("stats_")}
                    pbp = json.loads(eps["pbp"][-1].raw_json) if eps.get("pbp") else None
                    game_to_silver(cfg, s, json.loads(latest.raw_json), stats, pbp, latest.fetched_at)
                    s.commit()
            n += 1
        except Exception:  # noqa: BLE001 - un partido roto no detiene la carga del resto
            logging.getLogger(__name__).exception("No se pudo pasar a Silver el partido %s", gid)
    return n


def stranded_game_ids(cfg: SportConfig) -> List[int]:
    """Partidos con `game` en Bronze que no están en Silver (por ejemplo, una corrida cortada a mitad)."""
    from sqlalchemy import text

    from sports.storage import get_engines

    eng = get_engines(cfg.key)
    with eng.bronze.connect() as c:
        bronze = {r[0] for r in c.execute(text(
            "select distinct game_id from raw_payload where endpoint = 'game' and status_code = 200 and game_id is not null"))}
    with eng.silver.connect() as c:
        silver = {r[0] for r in c.execute(text("select game_id from game"))}
    return sorted(bronze - silver)
