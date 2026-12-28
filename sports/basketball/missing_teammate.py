# sports/basketball/missing_teammate.py
"""Escenario «falta un compañero» (NBA): cómo quedan las líneas de un equipo si hoy no juega una de sus figuras.

Solo para bajas NUEVAS: la figura (24 minutos esperados o más) jugó el último partido de su equipo. Si ya venía faltando,
los minutos recientes de sus compañeros ya lo reflejan y repartirlos otra vez los contaría dos veces.

Medido con partidos guardados (docs/superpowers/reports/2026-12-28-nba-falta-un-companero.md): se reparte el 70 % de sus
minutos entre los compañeros, con doble peso para quien comparte su posición; la tasa por minuto no se toca. Es un
escenario: no crea ni sube ninguna selección.
"""
from __future__ import annotations

import dataclasses
import logging
import unicodedata
from typing import Dict, List, Optional, Tuple

from sports.basketball import player_bridge as nb
from sports.basketball import player_engine as pe

log = logging.getLogger(__name__)

ENABLED_KEY = "missing_teammate"        # interruptor en `[dossier]` de `config/sports/nba.toml`
PER_TEAM = 3                            # figuras por equipo: primero las que están en duda o de baja, luego por minutos
SHOWN_CHANGES = 6                       # líneas impresas de una figura en duda o de baja: las que más cambian
TITLE = "### Escenarios: falta un compañero"


def _plain(name) -> str:
    text = unicodedata.normalize("NFKD", str(name or ""))
    return "".join(c for c in text if not unicodedata.combining(c)).casefold().strip()


def stars(pg, tg, ctx: pe.GameContext, par: pe.PlayerParams, today: Optional[Dict[int, pe.PlayerProjection]] = None) -> Tuple[Dict[int, pe.PlayerProjection], List[pe.PlayerProjection]]:
    """(proyección de hoy, figuras que jugaron el último partido de su equipo). `pg` y `tg` ya limpios; `today`: la
    proyección si ya está hecha."""
    if today is None:
        today = {int(p.player_id): p for p in pe.project_game(pg, tg, ctx, par)}
    last = {}
    for team in (int(ctx.home_id), int(ctx.away_id)):
        window = pe._team_window(tg, team, ctx.start_utc, par.max_games)
        if len(window):
            rows = pg[(pg["team_id"] == team) & (pg["game_id"] == window["game_id"].iloc[-1]) & (pg["seconds"] > 0)]
            last[team] = {int(p) for p in rows["player_id"]}
    return today, [p for p in today.values() if p.minutes >= par.new_absence_minutes and p.games >= par.new_absence_games
                   and p.player_id in last.get(int(p.team_id), ())]


def order(found: List[dict]) -> List[dict]:
    """Primero las figuras en duda o de baja; después, las de más minutos."""
    return sorted(found, key=lambda s: (s["status"] is None, -s["minutes"]))


def moved(shown: Optional[float], before: float, after: float) -> Optional[float]:
    """El número impreso más lo que cambia en el motor al quitar a la figura: así la fila no mezcla dos cálculos."""
    return None if shown is None else float(min(max(float(shown) + float(after) - float(before), 0.0), 1.0))


def build(cfg, view: dict, pg, tg, props: List[dict], sels: List[dict]) -> Optional[dict]:
    """Por figura, las filas de jugador de sus compañeros (todas las que tienen cuota) con y sin ella. None si está
    apagado, si no hay nada que mostrar o si el cálculo falla: el dossier sale igual."""
    if not cfg.raw["dossier"].get(ENABLED_KEY) or pg is None or tg is None:
        return None
    try:
        return _build(cfg, view, pg, tg, props, sels)
    except Exception:  # noqa: BLE001 - un escenario nunca rompe la exportación
        log.exception("Escenario «falta un compañero» sin calcular")
        return None


def _build(cfg, view, pg, tg, props, sels) -> Optional[dict]:
    from sports.dossier import f
    from sports.player_bridge import ENGINE_TAG

    # la fila de la selección no trae ni la línea ni el id del jugador: están en la línea de jugador de la que sale
    source = {(p["team"], p["name"], p["family"], f(p["line"])): p for p in props if p.get("line") is not None}
    lines = []
    for r in sels:
        if r.get("kind") == "player" and r.get("calc") == ENGINE_TAG and r.get("model") is not None and nb._stat(cfg, r["family"]):
            p = source.get((r["team"], r["player"], r["family"], str(r["label"]).rsplit(" ", 1)[-1]))
            if p is not None:
                lines.append((r, p, nb._stat(cfg, r["family"])))
    if not lines:                                           # sin filas del motor no se calcula nada
        return None
    par, today = nb.projection(pg, tg, view)                # la misma que ya usaron las filas: no se repite
    pg, tg = nb._clean(pg), nb._clean(tg)
    ctx = pe.default_context(tg, int(view["home"]["id"]), int(view["away"]["id"]), nb._when(view["start_utc"]),
                             game_id=view.get("game_id"), max_games=par.max_games)
    _, candidates = stars(pg, tg, ctx, par, today)
    teams = {int(view[s]["id"]): view[s]["name"] for s in ("home", "away")}
    status = {(_plain(i.get("team")), _plain(i.get("player"))): i.get("status") for i in view.get("injuries") or []}
    chosen: Dict[int, List[dict]] = {}
    for team, name in teams.items():
        found = [dict(player_id=p.player_id, player=p.name, team=name, minutes=float(p.minutes),
                      status=status.get((_plain(name), _plain(p.name)))) for p in candidates if int(p.team_id) == team]
        chosen[team] = order(found)[:PER_TEAM]
    runs = []                                               # una baja de cada equipo por pasada: un equipo no mueve al otro
    for i in range(max(map(len, chosen.values()))):
        out_today = frozenset(mine[i]["player_id"] for mine in chosen.values() if i < len(mine))
        runs.append({int(p.player_id): p for p in pe.project_game(pg, tg, dataclasses.replace(ctx, out_today=out_today), par)})
    out: List[dict] = []
    for team, name in teams.items():
        for gone, star in zip(runs, chosen[team]):
            rows = [_line(r, float(p["line"]), today.get(int(p["player_id"])), gone.get(int(p["player_id"])), stat)
                    for r, p, stat in lines if r["team"] == name and int(p["player_id"]) != star["player_id"]]
            rows = [r for r in rows if r]
            if rows:
                out.append({**star, "rows": rows})
    return dict(share=par.new_absence_share, same_position=par.new_absence_same_position, stars=out) if out else None


def _line(r: dict, line: float, before, after, stat: str) -> Optional[dict]:
    if before is None or after is None or before.stats[stat].pmf is None or after.stats[stat].pmf is None:
        return None
    read = lambda p: p.stats[stat].prob_over(line) if r["side"] == "over" else p.stats[stat].prob_under(line)  # noqa: E731
    return dict(ref=r.get("ref"), player=r["player"], team=r["team"], label=r["label"], family=r["family"], side=r["side"],
                line=line, odds=r.get("odds"), house=r.get("house"), model=float(r["model"]),
                model_out=moved(r["model"], read(before), read(after)), minutes=float(before.minutes), minutes_out=float(after.minutes))


def refs(scen: Optional[dict]) -> Tuple[str, ...]:
    """Las filas impresas que tienen este escenario."""
    return tuple(dict.fromkeys(r["ref"] for s in (scen or {}).get("stars", []) for r in s["rows"] if r["ref"]))


def markdown(scen: Optional[dict], table, pct) -> List[str]:
    """Bloque de la sección 5. `table` y `pct`: los del dossier. Vacío si ninguna fila impresa ni figura en duda lo usa."""
    if not scen:
        return []
    who = lambda s: s["player"] + (f" ({s['status'].lower()})" if s["status"] else "")  # noqa: E731
    clean = lambda text: str(text).replace("|", "/")  # noqa: E731
    printed: Dict[str, list] = {}
    for s in scen["stars"]:
        for r in s["rows"]:
            if r["ref"]:
                printed.setdefault(r["ref"], [r, []])[1].append(f"{who(s)}: {pct(r['model_out'])}")
    listed = [s for s in scen["stars"] if s["status"]]
    if not printed and not listed:
        return []
    L = [TITLE, "",
         f"Probabilidad del modelo si hoy no juega esa figura de su equipo. Se reparte el {scen['share'] * 100:.0f} % de sus minutos entre "
         "los compañeros, con más peso para los de su posición. Solo vale si la baja es nueva: si no jugó el último partido, los números "
         "de siempre ya lo reflejan y no sale aquí. Si la fila baja, se descarta; si sube, no gana confianza ni pasa a CON VALOR: "
         "la casa también mueve la cuota.", ""]
    if printed:
        L += [table(["N.º", "Selección", "Modelo hoy", "Si falta"],
                    [[ref, clean(r["label"]), pct(r["model"]), " · ".join(cells)] for ref, (r, cells) in printed.items()]), ""]
    for s in listed:
        top = sorted(s["rows"], key=lambda r: -abs(r["model_out"] - r["model"]))[:SHOWN_CHANGES]
        L += [f"Si falta {who(s)}, de {s['team']} ({s['minutes']:.0f} min), lo que más cambia (información, no selecciones):", "",
              table(["Línea", "Modelo hoy", "Sin esa figura", "Minutos"],
                    [[clean(r["label"]), pct(r["model"]), pct(r["model_out"]), f"{r['minutes']:.0f} a {r['minutes_out']:.0f}"] for r in top]), ""]
    return L
