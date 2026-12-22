# core/squads.py
"""Plantillas de los dos equipos del partido, para emparejar nombres. Igual para los tres deportes.

365Scores da la plantilla actual (`squads/`) con otro identificador que el de los partidos guardados, así que se unen por
nombre. De los guardados solo se conservan quienes siguen en la plantilla o jugaron hace poco con el equipo: quien ya se
fue no debe confundirse con un compañero nuevo del mismo apellido.
"""
from __future__ import annotations

import logging
import time
from typing import Dict, Iterable, List, Optional

from core import names as N

log = logging.getLogger(__name__)
TTL_S = 12 * 3600.0
_CACHE: Dict[int, tuple] = {}


def fetch_squads(team_ids: Iterable[int], client=None) -> Dict[int, List[dict]]:
    """{equipo: jugadores} de 365Scores; {} si no responde (se usa solo lo guardado). Se recuerda 12 horas. Sin `client`
    (fútbol) va por el de fútbol, con su pausa y su parada comunes."""
    from extract.api_client import BASE, BASE_PARAMS, football_client

    ids = [int(t) for t in team_ids]
    need = [t for t in ids if t not in _CACHE or time.monotonic() - _CACHE[t][0] > TTL_S]
    if need:
        try:
            _, data = (client or football_client(3)).get_json(f"{BASE}/squads/", dict(BASE_PARAMS, competitors=",".join(map(str, need))))
        except Exception as exc:  # noqa: BLE001 - sin plantilla se sigue con los jugadores guardados
            log.warning("Sin plantillas de 365Scores: %s", type(exc).__name__)
            data = None
        for s in (data or {}).get("squads") or []:
            _CACHE[int(s["competitorId"])] = (time.monotonic(), [
                dict(name=a.get("name"), url=a.get("nameForURL"), short=a.get("shortName"), athlete_id=a.get("id"),
                     position=(a.get("position") or {}).get("name")) for a in s.get("athletes") or []])
    return {t: _CACHE[t][1] for t in ids if t in _CACHE}


def _one_per_person(saved: Iterable[dict], squads: Dict[int, List[dict]]) -> List[dict]:
    """365Scores repite a algunas personas: con otro identificador (pretemporada) o en su equipo anterior (traspasos).
    Queda una fila por persona: la del partido más reciente (`last`), en el equipo que hoy la tiene en plantilla."""
    in_squad = {t: {N.key(s["name"]) for s in rows} for t, rows in squads.items()}
    newest = sorted((dict(p) for p in saved), key=lambda p: str(p.get("last") or ""), reverse=True)
    out: List[dict] = []
    for p in newest:
        name, team = N.key(p["name"]), int(p["team_id"])
        others = [t for t, names in in_squad.items() if t != team and name in names]
        if name not in in_squad.get(team, {name}) and len(others) == 1:
            p["team_id"] = team = others[0]
        if not any(q["id"] == p["id"] or N.key(q["name"]) == name and int(q["team_id"]) == team for q in out):
            out.append(p)
    return out


def roster(saved: Iterable[dict], squads: Optional[Dict[int, List[dict]]] = None,
           team_names: Optional[Dict[int, str]] = None) -> List[dict]:
    """Candidatos para `core.names.resolve`. `saved`: {"id", "name", "team_id", "position", "recent", "last"} de los
    partidos guardados (`recent` = jugó alguno de los últimos del equipo; `last` = fecha de su último partido). Quien solo está en la plantilla va con `id` None: existe,
    pero no hay estadísticas suyas."""
    saved, squads, team_names = _one_per_person(saved, squads or {}), squads or {}, team_names or {}
    out: List[dict] = []
    for team in dict.fromkeys([*(int(p["team_id"]) for p in saved), *squads]):
        mine = [p for p in saved if int(p["team_id"]) == team]
        squad = [s for s in squads.get(team) or [] if s.get("position") not in N.STAFF_POSITIONS]
        staff = {N.key(s["name"]) for s in squads.get(team) or [] if s.get("position") in N.STAFF_POSITIONS}
        links = N.resolve([p["name"] for p in mine], [dict(s, id=i) for i, s in enumerate(squad)]) if squad else {}
        used = set()
        for p in mine:
            m = links.get(p["name"])
            hit = squad[m.player_id] if m is not None and m.ok and m.confidence >= N.GIVEN else None
            if hit is not None:
                used.add(m.player_id)
            elif squad and not p.get("recent", True) or N.key(p["name"]) in staff:
                continue
            out.append({**p, "url": (hit or {}).get("url"), "short": (hit or {}).get("short"), "team_name": team_names.get(team),
                        "position": p.get("position") or (hit or {}).get("position")})
        out += [dict(id=None, name=s["name"], url=s["url"], short=s["short"], position=s["position"], team_id=team,
                     team_name=team_names.get(team)) for i, s in enumerate(squad) if i not in used]
    return out
