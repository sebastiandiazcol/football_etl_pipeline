# analysis/match_context.py
"""B2 (informativo, no entra al modelo): posición en la tabla y próximo partido de cada equipo, de 365Scores.

Endpoints verificados con una llamada real el 19/12/2026: `web/standings/?competitions=<id>` (filas con position,
points, gamePlayed, gamesWon, gamesEven, gamesLost, for, against) y `web/games/fixtures/?competitors=<id>` (próximos
partidos). Tres llamadas por exportación (hasta dos más si el torneo no tiene tabla) por el cliente de fútbol (pausa común,
parada ante 403/429) y caché de 30 minutos; si algo falla, «sin dato». La tabla de 365Scores es la de hoy: para un partido
que ya empezó se calcula la anterior a su inicio con los resultados guardados de la liga (`analysis/league_table.py`).
"""
from __future__ import annotations

import time
from typing import Optional

import pandas as pd

BASE = "https://webws.365scores.com/web"
BASE_PARAMS = {"appTypeId": 5, "langId": 14, "timezoneName": "America/Bogota"}
TTL_S = 1800
TIMEOUT_S = 12
SIN = "sin dato"
_CACHE: dict = {}


def _now() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")


def _get_json(url: str, params: dict, client=None) -> Optional[dict]:
    """JSON por el cliente de fútbol (pausa común y parada ante 403/429); None si no llega: «sin dato»."""
    from extract.api_client import football_client
    from sports.http import StopRun

    client = client or football_client()
    try:
        status, data = client.get_json(url, params)
    except StopRun:
        return None
    return data if status == 200 else None


def _cached(url: str, params: dict) -> Optional[dict]:
    key = (url, tuple(sorted(params.items())))
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < TTL_S:
        return hit[1]
    data = _get_json(url, dict(BASE_PARAMS, **params))
    if data is not None:
        _CACHE[key] = (time.time(), data)
    return data


def _row(standings: Optional[dict], team_id: int) -> Optional[dict]:
    for table in (standings or {}).get("standings") or []:
        for r in table.get("rows") or []:
            if (r.get("competitor") or {}).get("id") == team_id:
                return r
    return None


def _table_before(info: dict, start: pd.Timestamp) -> dict:
    """Filas de la tabla anterior al partido, con las claves de 365Scores; vacío si la liga no está guardada completa."""
    from analysis.league_table import standings_before

    if info.get("competition_id") is None or info.get("season_num") is None:
        return {}
    table = standings_before(info["competition_id"], info["season_num"], start, info.get("stage_num"), info.get("group_num"))
    keys = {"played": "gamePlayed", "won": "gamesWon", "drawn": "gamesEven", "lost": "gamesLost", "gf": "for", "ga": "against"}
    rows = [{**r, "competitor": {"id": r["team_id"]}} for r in table.rename(columns=keys).to_dict("records")]
    return {"standings": [{"rows": rows}]}


def table_text(standings: Optional[dict], team_id: int) -> Optional[str]:
    r = _row(standings, team_id)
    if not r or r.get("position") is None:
        return None
    pts = r.get("points")
    pts = int(pts) if isinstance(pts, float) and pts.is_integer() else pts
    return (f"{r['position']}.º, {pts} pts en {r.get('gamePlayed')} PJ ({r.get('gamesWon')} G, {r.get('gamesEven')} E, "
            f"{r.get('gamesLost')} P; goles {r.get('for')}:{r.get('against')})")


def _competition_name(standings: Optional[dict]) -> Optional[str]:
    return next((c["name"] for c in (standings or {}).get("competitions") or [] if c.get("name")), None)


def next_match(fixtures: Optional[dict], team_id: int, game_id, kickoff) -> Optional[dict]:
    """Primer partido del equipo que empieza después del de hoy."""
    start = pd.Timestamp(kickoff) if kickoff else None
    best = None
    for g in (fixtures or {}).get("games") or []:
        if g.get("id") == game_id or not g.get("startTime"):
            continue
        t = pd.Timestamp(g["startTime"])
        if start is not None and t <= start:
            continue
        if best is None or t < best[0]:
            best = (t, g)
    if best is None:
        return None
    t, g = best
    home = (g.get("homeCompetitor") or {}).get("id") == team_id
    opp = g.get("awayCompetitor") if home else g.get("homeCompetitor")
    if t.tzinfo is not None:                  # siempre fecha de Colombia
        t = t.tz_convert("America/Bogota")
        start = start.tz_convert("America/Bogota") if start is not None and start.tzinfo is not None else start
    return {"date": t.strftime("%Y-%m-%d"), "opponent": (opp or {}).get("name"), "venue": "local" if home else "visitante",
            "competition": g.get("competitionDisplayName"),
            "days_after": int((t.normalize() - start.normalize()).days) if start is not None else None}


def match_context(info: Optional[dict]) -> dict:
    """{"table": {lado: texto|None}, "next": {lado: dict|None}, "names": {lado: nombre}} desde `match_info`."""
    info = info or {}
    sides = {s: info.get(s) or {} for s in ("home", "away")}
    out = {"table": {}, "next": {}, "names": {s: b.get("name") for s, b in sides.items()},
           "competition_id": info.get("competition_id")}
    start = pd.Timestamp(info["start_time"]) if info.get("start_time") else None
    out["past"] = start is not None and start.tzinfo is not None and start <= _now()
    if out["past"]:
        standings = _table_before(info, start)
    else:
        standings = _cached(f"{BASE}/standings/", {"competitions": int(info["competition_id"])}) \
            if info.get("competition_id") is not None else None
    for s, b in sides.items():
        tid = b.get("team_id")
        out["table"][s] = table_text(standings, tid) if tid is not None else None
        league = b.get("league_id")
        if (tid is not None and out["table"][s] is None and not out["past"] and league is not None
                and league != info.get("competition_id")):
            own = _cached(f"{BASE}/standings/", {"competitions": int(league)})      # copa o final sin tabla: la de su liga
            text = table_text(own, tid)
            out["table"][s] = f"{text} en {_competition_name(own) or 'su liga'}" if text else None
        fx = _cached(f"{BASE}/games/fixtures/", {"competitors": int(tid)}) if tid is not None else None
        out["next"][s] = next_match(fx, tid, info.get("game_id"), info.get("start_time")) if tid is not None else None
    return out


def context_lines(ctx: dict) -> list:
    names = ctx.get("names") or {}
    tab = " · ".join(f"{names.get(s)} {ctx['table'].get(s) or SIN}" for s in ("home", "away"))
    title = ("Tabla antes del partido (calculada con los resultados de la liga, sin sus desempates propios; informativo)"
             if ctx.get("past") else "Tabla (365Scores, informativo)")
    lines = [f"- **{title}:** {tab}"]
    for s in ("home", "away"):
        n = (ctx.get("next") or {}).get(s)
        txt = SIN if not n else (f"{n['date']} vs {n['opponent']} ({n['venue']}, {n['competition']}), "
                                 f"{n['days_after']} días después")
        lines.append(f"- **Próximo partido de {names.get(s)}:** {txt}")
    return lines
