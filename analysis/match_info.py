# analysis/match_info.py
"""Información del partido a analizar: árbitro, estadio, bajas, dudas y alineación probable.

Fuente: JSON de `game/?gameId=` (1 llamada). En ligas grandes está disponible antes del partido.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Set, Tuple

from core.return_text import return_text

GAME_URL = "https://webws.365scores.com/web/game/"
BASE_PARAMS = {"appTypeId": 5, "langId": 14, "timezoneName": "America/Bogota"}

STATUS_STARTING = "starting"
STATUS_MISSING = "missing"
STATUS_DOUBTFUL = "doubtful"
STATUS_SUBSTITUTE = "substitute"


def fetch_game_detail(game_id: int, timeout: float = 12.0, client=None) -> Optional[dict]:
    """Ficha completa del partido por el cliente de fútbol con pausa; None si no llega o si 365Scores pidió parar."""
    from extract.api_client import football_client
    from sports.http import StopRun

    client = client or football_client()
    try:
        status, data = client.get_json(GAME_URL, dict(BASE_PARAMS, gameId=int(game_id)))
    except StopRun:
        return None
    return data if status == 200 else None


def fetch_day_games(date_str: str, client=None) -> Tuple[Optional[dict], Optional[str]]:
    """(JSON de la cartelera del día, motivo si no llegó). `date_str` en el formato de 365Scores (dd/mm/aaaa)."""
    from extract.api_client import BASE, BASE_PARAMS as PARAMS, football_client
    from sports.http import StopRun

    client = client or football_client()
    try:
        status, data = client.get_json(f"{BASE}/games/", dict(PARAMS, startDate=date_str, endDate=date_str))
    except StopRun as exc:
        return None, str(exc)
    if status != 200 or data is None:
        return None, "sin respuesta de 365Scores" if status == 0 else f"HTTP {status}"
    return data, None


def _names(game: dict) -> Dict[int, str]:
    return {m.get("id"): m.get("name") for m in (game.get("members") or []) if m.get("id") is not None}


def _player_entry(member: dict, names: Dict[int, str]) -> dict:
    pid = member.get("id")
    injury = member.get("injury") or {}
    suspension = member.get("suspension") or {}
    reason = injury.get("reason") or (f"Sanción: {suspension['name']}" if suspension.get("name") else None)
    return {
        "name": names.get(pid) or member.get("name") or "Desconocido",
        "position": (member.get("position") or {}).get("name"),
        "reason": reason,
        "expected_return": return_text(injury.get("expectedReturn")),
        "_id": pid,
    }


def _side(competitor: dict, names: Dict[int, str]) -> dict:
    lineups = competitor.get("lineups") or {}
    members = lineups.get("members") or []
    out = {
        "team_id": competitor.get("id"),
        "name": competitor.get("name"),
        "league_id": competitor.get("mainCompetitionId"),
        "is_probable": bool(lineups.get("isProbable", False)),
        "formation": lineups.get("formation"),
        "starting": [],
        "missing": [],
        "doubtful": [],
        "_ids": {"starting": [], "substitute": [], "missing": [], "doubtful": []},
    }
    for m in members:
        status = str(m.get("statusText") or "").strip().lower()
        if status == STATUS_STARTING:
            out["starting"].append(names.get(m.get("id")) or "Desconocido")
            out["_ids"]["starting"].append(m.get("id"))
        elif status == STATUS_SUBSTITUTE:
            out["_ids"]["substitute"].append(m.get("id"))
        elif status == STATUS_MISSING:
            entry = _player_entry(m, names)
            out["_ids"]["missing"].append(entry.pop("_id"))
            out["missing"].append(entry)
        elif status == STATUS_DOUBTFUL:
            entry = _player_entry(m, names)
            out["_ids"]["doubtful"].append(entry.pop("_id"))
            out["doubtful"].append(entry)
    return out


def parse_match_info(game_json: Optional[dict]) -> dict:
    game = (game_json or {}).get("game") or {}
    names = _names(game)
    officials = game.get("officials") or []
    referee = next((o.get("name") for o in officials if o.get("name")), None)
    home = _side(game.get("homeCompetitor") or {}, names)
    away = _side(game.get("awayCompetitor") or {}, names)
    has_lineups = bool((game.get("homeCompetitor") or {}).get("lineups", {}).get("members")) or bool(
        (game.get("awayCompetitor") or {}).get("lineups", {}).get("members")
    )
    return {
        "game_id": game.get("id"),
        "competition": game.get("competitionDisplayName"),
        "competition_id": game.get("competitionId"),
        "season_num": game.get("seasonNum"),
        "stage_num": game.get("stageNum"),
        "group_num": game.get("groupNum"),
        "has_standings": game.get("hasStandings"),
        "start_time": game.get("startTime"),
        "venue": (game.get("venue") or {}).get("name"),
        "referee": referee,
        "home": home,
        "away": away,
        "has_lineups": has_lineups,
    }


STATUS_GROUP_SCHEDULED = 2
STATUS_GROUP_LIVE = 3
STATUS_GROUP_FINISHED = 4


def parse_fixtures(data: Optional[dict], sport_id: int = 1, competition_ids: Optional[Set[int]] = None) -> List[dict]:
    """Cartelera del día a partir del JSON de `games/`. La categoría se decide por `statusGroup`, no por texto.
    `sport_id` 1 = fútbol (por defecto); `competition_ids` limita a esas competiciones."""
    data = data or {}
    competitions = {c.get("id"): c.get("name") for c in data.get("competitions", []) or []}
    popularity = {c.get("id"): c.get("popularityRank") or 0 for c in data.get("competitions", []) or []}
    games: List[dict] = []
    for g in data.get("games", []) or []:
        if g.get("sportId") != sport_id:
            continue
        if competition_ids is not None and g.get("competitionId") not in competition_ids:
            continue
        home, away = g.get("homeCompetitor") or {}, g.get("awayCompetitor") or {}
        if not home.get("id") or not away.get("id"):
            continue
        group = g.get("statusGroup")
        status_text = g.get("statusText") or "Prog."
        if group == STATUS_GROUP_FINISHED:
            cat = "Finalizado"
        elif group == STATUS_GROUP_SCHEDULED or (group is None and status_text == "Prog."):
            cat = "Programado"
        else:
            cat = "En Vivo"
        hs, as_ = home.get("score"), away.get("score")
        score = f"{int(hs)} - {int(as_)}" if (hs is not None and as_ is not None and cat != "Programado") else "vs"
        start_raw = g.get("startTime") or ""
        comp = competitions.get(g.get("competitionId")) or g.get("competitionDisplayName") or "Torneo Internacional"
        games.append({
            "game_id": g.get("id"),
            "Hora": start_raw.split("T")[1][:5] if "T" in start_raw else "--:--",
            "Torneo": comp,
            "Equipo Local": home.get("name", "Local"),
            "Marcador": score,
            "Equipo Visitante": away.get("name", "Visitante"),
            "Estado": status_text,
            "Categoría": cat,
            "status_group": group,
            "popularity": popularity.get(g.get("competitionId"), 0),  # mayor = torneo más seguido
            "home_id": home.get("id"),
            "away_id": away.get("id"),
            "home_name": home.get("name", "Local"),
            "away_name": away.get("name", "Visitante"),
            "competition": comp,
            "start_time": start_raw,
        })
    return games


def unavailable_player_ids(info: dict) -> Set[int]:
    ids: Set[int] = set()
    for side in ("home", "away"):
        for pid in (info.get(side) or {}).get("_ids", {}).get("missing", []):
            if pid is not None:
                ids.add(int(pid))
    return ids


def doubtful_player_ids(info: dict) -> Set[int]:
    return {int(pid) for side in ("home", "away") for pid in (info.get(side) or {}).get("_ids", {}).get("doubtful", [])
            if pid is not None}


def lineup_status(info: Optional[dict], team_id: int) -> Optional[str]:
    """"oficial" (la API la da confirmada), "probable" o None (sin alineación) para el equipo `team_id`."""
    for side in ("home", "away"):
        block = (info or {}).get(side) or {}
        if block.get("team_id") is not None and int(block["team_id"]) == int(team_id) and block.get("_ids", {}).get("starting"):
            return "probable" if block.get("is_probable") else "oficial"
    return None


def not_called_up_ids(info: Optional[dict], known_by_team: Dict[int, Set[int]]) -> Set[int]:
    """No convocados: solo con alineación OFICIAL, jugadores del equipo que aparecen en su historial pero no figuran en
    la lista del partido (titulares, suplentes, bajas ni dudas). La API no los marca: se deducen."""
    out: Set[int] = set()
    for side in ("home", "away"):
        block = (info or {}).get(side) or {}
        tid = block.get("team_id")
        if tid is None or lineup_status(info, int(tid)) != "oficial":
            continue
        ids = block.get("_ids", {})
        listed = {int(x) for k in ("starting", "substitute", "missing", "doubtful") for x in ids.get(k, []) if x is not None}
        out |= {int(x) for x in known_by_team.get(int(tid), set())} - listed
    return out


def probable_starter_ids(info: dict) -> Set[int]:
    ids: Set[int] = set()
    for side in ("home", "away"):
        block = info.get(side) or {}
        if not block.get("is_probable") and not block.get("starting"):
            continue
        for pid in block.get("_ids", {}).get("starting", []):
            if pid is not None:
                ids.add(int(pid))
    return ids
