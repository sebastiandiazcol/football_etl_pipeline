# core/confirm.py
"""«Qué confirmar» (sección 10 de la especificación), igual para los tres deportes.

Cada punto dice qué debe cumplirse fuera del archivo, dónde suele comprobarse, a qué filas impresas afecta (por su
referencia: V = CON VALOR, C = candidatas, F = las que fallan un solo filtro) y qué les pasa si no se cumple. Todo sale
de lo que cada fila ya trae y de lo que el deporte sabe del partido (`Facts`); aquí no se calcula ninguna probabilidad.
Un punto que no toca ninguna fila impresa no se escribe.

Un hecho descarta la fila cuando va contra ella o cambia lo que supone (el jugador no sale, cambia el portero, la casa
liquida de otra forma). Solo NBA trae el escenario «falta un compañero», y solo con algunas figuras: por lo demás, una
ausencia descarta las filas de jugadores de ese equipo y las de equipo a las que perjudica; a las que favorece no les sube la probabilidad (el
modelo no descuenta bajas: `core.absences`).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Tuple

import pandas as pd

from core.selection import CON_VALOR, refs_text

TITLE = "### Qué confirmar antes de apostar"
HEAD = ["Qué confirmar", "Dónde", "Selecciones que afecta", "Si no se cumple"]
NOTHING = "Nada que confirmar: hoy el archivo no trae ninguna selección que se pueda elegir."
NAMED_UP_TO = 3                       # hasta tantas filas, además de la referencia se escribe su nombre
APPROX = "liquidación aproximada"     # marca de `analysis.selection_football` en las tarjetas
GOALIE = "portero sin confirmar"      # motivo de `sports.hockey.goalies`
CONFIRMED = "confirmado"
GOALIE_TABLE = "«Escenarios por portero»"   # tabla de `sports.dossier` con cada pareja que puede salir
MISSING_TABLE = "«Escenarios: falta un compañero»"   # tabla de `sports.basketball.missing_teammate`
PLAYER_TABLE = "«Escenarios por jugador»"   # tabla de `analysis.player_scenarios`: titular / suplente / sin alineación


@dataclass(frozen=True)
class Item:
    what: str
    where: str
    affects: Tuple[str, ...]          # referencias de las filas impresas
    otherwise: str


@dataclass
class Facts:
    """Lo que el deporte sabe del partido y las filas no dicen."""
    lineup: Optional[str] = "oficial"                       # "oficial", "probable" o None (sin publicar)
    doubts: List[dict] = field(default_factory=list)        # {"team", "player"}: en duda según la fuente de bajas
    missing: Dict[str, int] = field(default_factory=dict)   # equipo -> bajas ya informadas (el modelo no las descuenta)
    goalies: Optional[Dict[str, dict]] = None               # NHL: por lado, {"team", "name", "status"}
    providers: int = 2                                      # proveedores de cuotas distintos
    saved_odds: bool = False                                # la consulta de ahora falló: son las últimas guardadas
    goalie_scenarios: Tuple[str, ...] = ()                  # filas impresas con su cálculo por pareja de porteros (NHL)
    minutes_scenarios: Tuple[str, ...] = ()                 # jugadores con su fila titular / suplente impresa (fútbol)
    teammate_scenarios: Tuple[str, ...] = ()                # filas de jugador con su cálculo si falta una figura (NBA)
    extra: List[Item] = field(default_factory=list)         # puntos propios del deporte


def _refs(rows) -> Tuple[str, ...]:
    return tuple(r["ref"] for r in rows if r.get("ref"))


def _and(parts: List[str]) -> str:
    return " y ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 else "".join(parts)


def _hours(rows, tz: str) -> str:
    """Hora (Colombia) de las cuotas de esas filas: una sola o «entre … y …»."""
    at = pd.to_datetime([r.get("odds_at") for r in rows if r.get("odds_at")], utc=True, errors="coerce").dropna()
    if not len(at):
        return ""
    first, last = (f"{t.tz_convert(tz):%d/%m %H:%M}" for t in (at.min(), at.max()))
    return first if first == last else f"entre {first} y {last}"


def _people(doubts: List[dict]) -> str:
    """«Ana Ruiz y Eva Gil (Norte); Luz Paz (Sur)»."""
    teams: Dict[str, list] = {}
    for d in doubts:
        if d.get("player"):
            teams.setdefault(str(d.get("team") or "equipo sin dato"), []).append(str(d["player"]))
    return "; ".join(f"{_and(names)} ({team})" for team, names in teams.items())


def _without(player_rows: bool, known: Tuple[str, ...] = ()) -> str:
    """Qué pasa con las filas si al final falta un jugador. `known`: filas de jugador que tienen ese caso calculado."""
    if known:
        return (f"{refs_text(known)}: busca a quien falta en {MISSING_TABLE}; si ahí la fila baja, se descarta; si sube, sigue igual, "
                "sin más confianza; si quien falta no está en esa tabla, se descarta. Las de equipo a las que perjudica se descartan")
    if player_rows:
        return ("se descartan las selecciones de jugadores de su equipo (el archivo no trae el escenario «falta un compañero») "
                "y las de equipo a las que la ausencia perjudica; a las demás no les sube la probabilidad")
    return "se descartan las selecciones a las que la ausencia perjudica; a las demás no les sube la probabilidad"


def items(cfg, tables: Dict[str, List[dict]], facts: Facts) -> List[Item]:
    """Puntos por confirmar de un partido. `tables`: las filas impresas con su `ref` (`sports.dossier.shown_tables`)."""
    tz = getattr(cfg, "timezone", "America/Bogota")
    bet = [*tables.get("V", []), *tables.get("C", [])]            # lo que se puede elegir
    near = tables.get("F", [])                                     # lo que quedó a un filtro
    players = [r for r in bet if r.get("kind") == "player" and r.get("player")]
    teammates = tuple(r["ref"] for r in players if r.get("ref") in facts.teammate_scenarios)
    out: List[Item] = []
    if bet:
        when = _hours(bet, tz)
        houses = " o ".join(sorted({str(r["house"]) for r in bet if r.get("house")}))
        value = any(r.get("column") == CON_VALOR for r in bet)
        out.append(Item(
            "Que la casa siga pagando al menos la «Cuota mínima» de la fila"
            + (f" (cuotas del archivo{', guardadas' if facts.saved_odds else ''}: {when})" if when else ""),
            f"en la casa de la fila{f' ({houses})' if houses else ''}, justo antes de apostar", _refs(bet),
            ("CON VALOR: no apostar. " if value else "")
            + "Candidata: pierde de media, y más cuanto más baje (ya pasa en las de «Resultado medio» negativo)"))
    if facts.goalies:
        open_ = [g for g in facts.goalies.values() if g.get("status") != CONFIRMED]
        blocked = [r for r in near if r.get("failed_fun") == [GOALIE]]
        if open_ and blocked:
            known = [r for r in blocked if r.get("ref") in facts.goalie_scenarios]
            out.append(Item("Que se confirme el portero titular de " + " y de ".join(str(g.get("team")) for g in open_),
                            "Daily Faceoff o la alineación de 365Scores, el día del partido; después vuelve a exportar", _refs(blocked),
                            "sin portero confirmado no hay selección; confirmado, estas filas se evalúan con su efecto"
                            + (f". {GOALIE_TABLE} dice cómo quedaría {refs_text(_refs(known))} con cada pareja; cuando se "
                               "confirme, vuelve a exportar" if known else "")))
        elif not open_ and bet:
            names = " y ".join(f"{g.get('name')} ({g.get('team')})" for g in facts.goalies.values())
            known = [r for r in bet if r.get("ref") in facts.goalie_scenarios]
            rest = [r for r in bet if r.get("ref") not in facts.goalie_scenarios]
            change = "si cambia un portero, estas filas ya no valen: vuelve a exportar"
            if known:
                change = (f"si cambia un portero: {refs_text(_refs(known))} pasa{'n' if len(known) > 1 else ''} a la columna de esa "
                          f"pareja en {GOALIE_TABLE} (si la pareja no está en la tabla, se descartan)"
                          + ("; el resto no cambia: el cálculo de jugadores no usa el portero" if rest else ""))
            out.append(Item(f"Que sigan de titulares {names}", "alineación oficial o calentamiento, poco antes del inicio",
                            _refs(bet), change))
    if facts.lineup != "oficial" and bet:
        known = ", ".join(f"{n} de {team}" for team, n in facts.missing.items() if n)
        out.append(Item(f"Que la alineación oficial no deje fuera a un titular habitual (hoy: {facts.lineup or 'sin publicar'}"
                        + (f"; bajas ya informadas: {known}, sección 4" if known else "") + ")",
                        "365Scores o las cuentas oficiales de los equipos, poco antes del inicio; después vuelve a exportar",
                        _refs(bet), "si falta uno que no estaba de baja: " + _without(bool(players), teammates)))
    if players:
        who = ", ".join(dict.fromkeys(f"{r['player']} ({r.get('team') or 'sin equipo'}, {float(r.get('exp_minutes') or 0):.0f} min)"
                                      for r in players))
        known = [r for r in players if r["player"] in facts.minutes_scenarios]
        bench = "si no es titular o tiene los minutos limitados, su selección se descarta"
        if known:
            bench = (f"si queda de suplente: {refs_text(_refs(known))} pasa{'n' if len(known) > 1 else ''} al valor «suplente» de "
                     f"{PLAYER_TABLE} (sección 9); si no juega, se descarta"
                     + (". Las demás se descartan si su jugador no es titular o tiene los minutos limitados"
                        if len(known) < len(players) else ""))
        out.append(Item(f"Que sea titular y juegue los minutos que espera el archivo: {who}",
                        "alineación oficial y parte de lesiones de su equipo", _refs(players), bench))
    people = _people(facts.doubts)
    if people and bet:
        out.append(Item(f"Que jueguen los que están en duda: {people}", "parte médico del equipo o prensa del día", _refs(bet),
                        "si uno no juega: " + _without(bool(players), teammates)))
    cards = [r for r in bet if APPROX in (r.get("failed_value") or [])]
    if cards:
        out.append(Item("Que el mercado de tarjetas de la casa cuente como el modelo (el modelo cuenta amarillas; la casa suele "
                        "contar amarilla 1 y roja 2)", "reglas del mercado en la casa", _refs(cards),
                        "la probabilidad del archivo no es la de ese mercado: se descarta"))
    limit = float(cfg.raw["selection"].get("same_bias", 0.08))
    far = [r for r in bet if r.get("diff") is not None and r["diff"] > limit]
    if far:
        out.append(Item(f"Que ninguna noticia explique por qué el modelo está a más de {limit * 100:g} puntos del mercado",
                        "noticias de los dos equipos de las últimas 48 horas", _refs(far),
                        "si una noticia lo explica, la casa ya la tiene en el precio y el modelo no: se descarta. Sin noticia, "
                        "lo más probable es un error del modelo: confianza baja"))
    if facts.providers < 2 and bet:
        out.append(Item("Que otra casa con precios propios no dé bastante menos probabilidad (el archivo solo trae un proveedor: "
                        "Rushbet y BetPlay son Kambi)", "cualquier casa que no use Kambi", _refs(bet), "baja la confianza"))
    return [i for i in [*out, *facts.extra] if i.affects]


def _affected(refs, names: Dict[str, str]) -> str:
    refs = list(refs)
    if len(refs) > NAMED_UP_TO or not all(r in names for r in refs):
        return refs_text(refs)
    return _and([f"{r} ({names[r]})" for r in refs])


def lines(found: List[Item], tables: Optional[Dict[str, List[dict]]] = None) -> List[str]:
    """Bloque de Markdown. Con pocas filas afectadas se escribe también su nombre."""
    if not found:
        return [TITLE, "", NOTHING]
    names = {r["ref"]: str(r.get("label")).replace("|", "/") for t in (tables or {}).values() for r in t if r.get("ref")}
    return [TITLE, "", "| " + " | ".join(HEAD) + " |", "|" + "---|" * len(HEAD),
            *(f"| {i.what} | {i.where} | {_affected(i.affects, names)} | {i.otherwise} |" for i in found)]


def as_dicts(found: List[Item]) -> List[dict]:
    """Para `datos_completos.json`."""
    return [{**asdict(i), "affects": list(i.affects)} for i in found]
