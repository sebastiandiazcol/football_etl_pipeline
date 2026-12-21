# sports/hockey/starters.py
"""Portero titular de NHL desde la página pública de Daily Faceoff (365Scores casi nunca lo publica antes del partido).

Una sola consulta por exportación (15 minutos de memoria) a la página del día, que su robots.txt permite; no se usa su API, que
no lo permite. Revisado el 21/12/2026: el sitio no enlaza términos de uso. Solo «Confirmed» con una noticia reciente cuenta como
confirmado; lo demás es «probable» y no habilita selecciones. Si la página no responde o rechaza la consulta, queda «sin dato»."""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Callable, Dict, List, Optional

import pandas as pd
import requests

from core import names as N
from sports.hockey.goalies import CONFIRMED, PROBABLE

log = logging.getLogger(__name__)
URL = "https://www.dailyfaceoff.com/starting-goalies/{date}"
HEADERS = {"User-Agent": "football-stats-personal/1.0"}
SOURCE = "Daily Faceoff"
MEMORY_S, TIMEOUT_S = 900.0, 15.0
MAX_START_GAP, MAX_NEWS_AGE = pd.Timedelta(hours=3), pd.Timedelta(hours=36)
_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_CACHE: Dict[str, tuple] = {}


def fetch_page(date: str) -> str:
    response = requests.get(URL.format(date=date), headers=HEADERS, timeout=TIMEOUT_S)
    response.raise_for_status()
    return response.text


def _time(x) -> Optional[pd.Timestamp]:
    t = pd.to_datetime(x, utc=True, errors="coerce")
    return None if pd.isna(t) else t


def parse(html: str) -> List[dict]:
    """[{"start", "home": {"team", "name", "status", "by", "at"}, "away": {...}}]. Vacío si la página cambió de forma."""
    found = _DATA.search(html or "")
    try:
        rows = json.loads(found.group(1))["props"]["pageProps"]["data"] if found else []
    except (ValueError, KeyError, TypeError):
        return []
    out = []
    for r in rows if isinstance(rows, list) else []:
        start = _time(r.get("dateGmt"))
        if start is None:
            continue
        game = {"start": start}
        for side in ("home", "away"):
            at = _time(r.get(f"{side}NewsCreatedAt"))
            fresh = at is not None and at <= start and start - at <= MAX_NEWS_AGE         # una noticia vieja es de otro partido
            sure = r.get(f"{side}NewsStrengthName") == "Confirmed" and fresh
            game[side] = {"team": r.get(f"{side}TeamName"), "name": r.get(f"{side}GoalieName"),
                          "status": CONFIRMED if sure else PROBABLE, "by": r.get(f"{side}NewsSourceName") if fresh else None,
                          "at": at if fresh else None}
        out.append(game)
    return out


def _team(name: Optional[str]) -> str:
    return " ".join(N.tokens(name))


def find(games: List[dict], home: str, away: str, start) -> Optional[dict]:
    ts = _time(start)
    return next((g for g in games if ts is not None and abs(g["start"] - ts) <= MAX_START_GAP
                 and _team(g["home"]["team"]) == _team(home) and _team(g["away"]["team"]) == _team(away)), None)


def _goalie_id(name: Optional[str], pg: pd.DataFrame, team_id: int) -> Optional[int]:
    g = pg[(pd.to_numeric(pg["is_goalie"], errors="coerce") == 1) & (pg["team_id"].astype(float) == float(team_id))]
    last = g.sort_values("start_utc").drop_duplicates("name", keep="last")      # la fuente cambió algún número entre pretemporada y temporada
    people = [{"id": int(i), "name": str(n), "team_id": int(team_id)} for i, n in zip(last["player_id"], last["name"])]
    match = N.resolve([name], people).get(name) if name and people else None
    return int(match.player_id) if match is not None and match.ok else None


def fill(view: dict, pg: Optional[pd.DataFrame], fetch: Callable[[str], str] = fetch_page) -> dict:
    """La vista con los porteros que falten. La alineación oficial manda siempre."""
    now = dict(view.get("goalies") or {})
    missing = [s for s in ("home", "away") if not (now.get(s) or {}).get("player_id")]
    start = _time(view.get("start_utc"))
    if not missing or start is None or pg is None or pg.empty or "is_goalie" not in pg.columns:
        return view
    date = start.tz_convert("America/New_York").strftime("%Y-%m-%d")
    at, games = _CACHE.get(date, (None, []))
    if at is None or time.monotonic() - at > MEMORY_S:
        try:
            games = parse(fetch(date))
        except requests.RequestException as exc:
            log.warning("Sin porteros de %s: %s", SOURCE, type(exc).__name__)
            games = []
        _CACHE[date] = (time.monotonic(), games)
    game = find(games, view["home"]["name"], view["away"]["name"], start)
    for side in missing if game else []:
        pid = _goalie_id(game[side]["name"], pg, int(view[side]["id"]))
        if pid is not None:
            now[side] = {"player_id": pid, "status": game[side]["status"], "source": SOURCE, "by": game[side]["by"],
                         "at": None if game[side]["at"] is None else game[side]["at"].isoformat()}
    return {**view, "goalies": now}
