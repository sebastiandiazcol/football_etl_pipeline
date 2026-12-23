"""Puente entre las líneas de jugador de hoy y el motor de jugadores de cada deporte (NBA, NHL).

`sports.dossier.player_props` arma las filas con el modelo simple del deporte. Si el deporte declara un motor en su
archivo de configuración,

    [dossier]
    player_bridge = "paquete.modulo:funcion"      # funcion(cfg, props, pg, tg, view, extras) -> las mismas filas
    player_extras = "paquete.modulo:funcion"      # opcional: funcion(cfg) -> lo que el motor necesite de fuera
    player_table = "paquete.modulo:funcion"       # opcional: funcion(cfg, plist, props, pg, tg, view, extras) -> jugadores
    player_notes = "paquete.modulo:funcion"       # opcional: funcion(cfg, plist, props, extras, now) -> textos del motor

`apply` le pasa una copia de las filas para que cambie los números que sabe calcular mejor (probabilidad, intervalo,
proyección, muestra). Pase lo que pase, cada fila sale con `model_name` (el modelo que dio sus números) y `why` (por
qué ese modelo), como pide la regla «Si falta un dato, usa el siguiente modelo más simple y dilo en el dossier»:

- sin motor declarado, o si el motor no se puede cargar o falla: las filas de hoy, a nombre del modelo simple del
  deporte y con el motivo en palabras llanas;
- el motor no puede añadir, quitar ni reordenar filas, ni tocar de quién es la fila, su línea, sus cuotas o sus
  aciertos (`PROTECTED`), y tiene que dejar `model_name` y `why` en cada fila: si no cumple, se trata como un fallo.

El motor decide fila por fila: la que no sepa calcular la devuelve como llegó, con `simple_name(cfg)` en `model_name`
y su motivo en `why`. `load_extras` nunca rompe la exportación: si el dato adicional no se puede leer devuelve None y
guarda el motivo (`extras_reason`) para que el motor lo ponga en el `why` de sus filas.

La tabla de jugadores de la sección 9 pasa por `apply_players` con las mismas reglas (el motor recibe también las
líneas ya calculadas, para que un jugador no muestre dos números de lo mismo): puede cambiar los minutos esperados
(`exp_minutes`, y `minutes_n` = partidos que los respaldan) y la proyección de cada estadística (`stats[col]["proj"]`),
no quién es el jugador ni lo que hizo (`PLAYER_PROTECTED`, `STAT_PROTECTED`). `notes` arma lo que el archivo dice del
motor: el texto de versión de la cabecera (el modelo simple y, si alguna fila usa otro, su nombre), cuántas filas hizo
cada modelo y, si el deporte declara `player_notes`, sus filas para «De dónde sale cada dato», sus avisos para la
sección 3 y sus párrafos para la sección 9.

`calculation` da el «Cálculo» de cada selección de jugador (columna y leyenda de las secciones 5 y 6) según el modelo
que hizo la fila: «jugador» si el deporte no tiene motor, «jugador (motor)» o «jugador (respaldo)» con el motivo. El
motor no tiene que hacer nada; si quiere su propio texto en la leyenda deja en sus filas `calc_name` (qué cálculo es)
y `calc_why` (por qué ese), cortos e iguales para todas: la leyenda imprime una entrada por texto distinto.
"""
from __future__ import annotations

import copy
import importlib
import logging
import math
from typing import Callable, Dict, List, Optional

log = logging.getLogger(__name__)

# Lo que un motor no puede cambiar: de quién es la fila, su línea, sus cuotas y sus aciertos contados.
PROTECTED = ("player_id", "team", "name", "family", "line", "kambi_line", "fair", "best_odds", "best_house",
             "hits15", "n15", "hits_season", "n_season_lines", "hits_similar", "n_similar", "hits_venue", "n_venue")
# En la tabla de jugadores: quién es, su rol y cuántos partidos tiene; y de cada estadística, lo que ya hizo.
PLAYER_PROTECTED = ("player_id", "team", "name", "is_home", "mark", "starter", "n_5", "n_15", "n_season")
STAT_PROTECTED = ("label", "last5", "last10", "season")
NO_BRIDGE = "este deporte no tiene motor de jugadores conectado"
ENGINE_TAG, BACKUP_TAG = "jugador (motor)", "jugador (respaldo)"       # nombres cortos de la columna «Cálculo»
ENGINE_WHY = "el motor de jugadores tiene los datos que pide de este jugador"
_EXTRAS_REASON: Dict[str, str] = {}


def simple_name(cfg) -> str:
    """Nombre del modelo simple del deporte: el que hace hoy los números de jugador."""
    return str(cfg.raw["dossier"]["model_version"])


def simple_why(cfg, reason: str) -> str:
    """El `why` de una fila que se queda con el modelo simple: la misma frase en todos los deportes."""
    return f"{_simple_head(cfg)}{reason}."


def _simple_head(cfg) -> str:
    return f"Se usó el modelo simple ({simple_name(cfg)}): "


def fallback(cfg, props: List[dict], reason: str) -> List[dict]:
    """Las filas tal como llegaron, a nombre del modelo simple y con el motivo."""
    name, why = simple_name(cfg), simple_why(cfg, reason)
    return [{**r, "model_name": name, "why": why} for r in props]


def calculation(cfg, row: dict, simple: dict) -> dict:
    """«Cálculo» de la selección de una línea de jugador (sección 10 del dossier): `calc` (nombre corto de la tabla),
    `calc_name` (qué cálculo es) y `calc_why` (por qué ese y no otro), según el modelo que hizo la fila. `simple`:
    esos tres textos del modelo simple del deporte.

    - deporte sin motor declarado, o fila que no pasó por el puente: `simple` tal cual (es el único cálculo);
    - fila que se quedó con el modelo simple: «jugador (respaldo)», el cálculo simple y el motivo de la fila;
    - fila del motor: «jugador (motor)» y los textos que el motor deje en la fila (`calc_name`, `calc_why`); si no
      deja ninguno, el nombre del modelo y una frase general. El `why` de la fila no se usa aquí: cuenta lo de ese
      jugador y la leyenda sacaría una entrada por fila."""
    name = row.get("model_name")
    if not name or not cfg.raw["dossier"].get("player_bridge"):
        return dict(simple)
    if name == simple_name(cfg):
        why, head = str(row.get("why") or "").strip(), _simple_head(cfg)
        reason = (why[len(head):] if why.startswith(head) else why).rstrip(".")
        return dict(calc=BACKUP_TAG, calc_name=simple["calc_name"], calc_why=f"modelo simple de respaldo: {reason}")
    return dict(calc=ENGINE_TAG, calc_name=str(row.get("calc_name") or f"motor de jugadores {name}"),
                calc_why=str(row.get("calc_why") or ENGINE_WHY))


def apply(cfg, props: List[dict], pg, tg, view, extras=None) -> List[dict]:
    """Las mismas filas de `player_props`, cada una con `model_name` y `why`; con los números del motor del deporte
    donde el motor los dé. `extras`: lo que devolvió `load_extras` (None si el deporte no lo usa o no se pudo leer)."""
    return _through(cfg, "player_bridge", props, lambda bridge, rows: bridge(cfg, rows, pg, tg, view, extras), _broken)


def apply_players(cfg, plist: List[dict], props: List[dict], pg, tg, view, extras=None) -> List[dict]:
    """Los mismos jugadores de `sports.dossier.players`, cada uno con `model_name` y `why`. `props`: las líneas de hoy
    ya pasadas por `apply`."""
    return _through(cfg, "player_table", plist,
                    lambda bridge, rows: bridge(cfg, rows, copy.deepcopy(props), pg, tg, view, extras), _broken_players)


def notes(cfg, plist: List[dict], props: List[dict], extras=None, now=None) -> dict:
    """Lo que el archivo dice de los modelos de jugador: `version` (texto de la cabecera), `models` ({modelo: filas
    que hizo, entre líneas y jugadores}) y, del deporte, `sources`, `alerts` y `method`."""
    simple = simple_name(cfg)
    names = [r["model_name"] for r in [*props, *plist] if r.get("model_name")]
    others = sorted(set(names) - {simple})
    out = dict(version=simple + (f"; jugadores: {', '.join(others)}" if others else ""),
               models={n: names.count(n) for n in sorted(set(names))}, sources=[], alerts=[], method=[])
    spec = cfg.raw["dossier"].get("player_notes")
    if not spec:
        return out
    try:
        got = _load(spec)(cfg, copy.deepcopy(plist), copy.deepcopy(props), extras, now) or {}
        out.update(sources=[(str(a), str(b), str(c)) for a, b, c in got.get("sources", [])],
                   alerts=[str(x) for x in got.get("alerts", [])], method=[str(x) for x in got.get("method", [])])
    except Exception as exc:  # noqa: BLE001 - las notas nunca rompen el dossier; que falten sí se dice
        log.exception("Las notas del motor de jugadores %r fallaron", spec)
        out.update(sources=[], method=[], alerts=[
            f"- Faltan las notas del motor de jugadores: no se pudo armarlas ({_detail(exc)}). Sus avisos no salen en este archivo."])
    return out


def _through(cfg, key: str, rows: List[dict], call: Callable, broken: Callable) -> List[dict]:
    """Pasa `rows` por la función que el deporte declara en `[dossier] <key>`; ante cualquier problema, las de hoy."""
    if not rows:
        return []
    spec = cfg.raw["dossier"].get(key)
    if not spec:
        return fallback(cfg, rows, NO_BRIDGE)
    try:
        bridge = _load(spec)
    except Exception as exc:  # noqa: BLE001 - un motor mal declarado no rompe el dossier
        log.exception("No se pudo cargar el motor de jugadores %r", spec)
        return fallback(cfg, rows, f"no se pudo cargar el motor de jugadores «{spec}» ({_detail(exc)})")
    try:
        out = call(bridge, copy.deepcopy(rows))
    except Exception as exc:  # noqa: BLE001 - un motor que falla deja el dossier de hoy
        log.exception("El motor de jugadores %r falló", spec)
        return fallback(cfg, rows, f"el motor de jugadores falló ({_detail(exc)})")
    problem = broken(rows, out)
    if problem:
        log.error("El motor de jugadores %r no cumplió el contrato: %s", spec, problem)
        return fallback(cfg, rows, f"las filas del motor de jugadores no cuadran con las de hoy ({problem})")
    return out


def load_extras(cfg):
    """Lo que el motor del deporte necesita de fuera (`[dossier] player_extras`), o None si no declara nada o no se
    pudo leer; en ese caso el motivo queda en `extras_reason(cfg)`."""
    _EXTRAS_REASON.pop(cfg.key, None)
    spec = cfg.raw["dossier"].get("player_extras")
    if not spec:
        return None
    try:
        loader = _load(spec)
    except Exception as exc:  # noqa: BLE001
        log.exception("No se pudo cargar %r", spec)
        _EXTRAS_REASON[cfg.key] = f"no se pudo cargar el dato adicional del motor de jugadores «{spec}» ({_detail(exc)})"
        return None
    try:
        return loader(cfg)
    except Exception as exc:  # noqa: BLE001 - sin el dato adicional el motor decide; la exportación sigue
        log.exception("%r falló", spec)
        _EXTRAS_REASON[cfg.key] = f"no se pudo leer el dato adicional del motor de jugadores ({_detail(exc)})"
        return None


def extras_reason(cfg) -> Optional[str]:
    """Por qué la última llamada a `load_extras` de este deporte devolvió None; None si no falló."""
    return _EXTRAS_REASON.get(cfg.key)


def _load(spec) -> Callable:
    """«paquete.modulo:funcion» -> la función."""
    module, sep, name = str(spec).partition(":")
    if not sep or not module or not name:
        raise ValueError("no tiene la forma paquete.modulo:funcion")
    fn = getattr(importlib.import_module(module), name)
    if not callable(fn):
        raise TypeError(f"{name} no es una función")
    return fn


def _detail(exc: BaseException) -> str:
    text = " ".join(str(exc).split())[:160]
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
            return True
        return bool(a == b)
    except Exception:  # noqa: BLE001 - valores que no se dejan comparar no son los de hoy
        return False


def _rows_problem(before: List[dict], after) -> Optional[str]:
    if not isinstance(after, list) or any(not isinstance(r, dict) for r in after):
        return "no devolvió una lista de filas"
    if len(after) != len(before):
        return f"devolvió {len(after)} filas y eran {len(before)}"
    return None


def _named_problem(i: int, row: dict) -> Optional[str]:
    for key in ("model_name", "why"):
        if not isinstance(row.get(key), str) or not row[key].strip():
            return f"la fila {i} no trae «{key}»"
    return None


def _broken(before: List[dict], after) -> Optional[str]:
    """Qué parte del contrato de las líneas rompió el motor; None si lo cumplió."""
    problem = _rows_problem(before, after)
    if problem:
        return problem
    for i, (b, r) in enumerate(zip(before, after), 1):
        for key in PROTECTED:
            if not _same(b.get(key), r.get(key)):
                return f"cambió «{key}» en la fila {i}"
        problem = _named_problem(i, r)
        if problem:
            return problem
    return None


def _broken_players(before: List[dict], after) -> Optional[str]:
    """Lo mismo para la tabla de jugadores."""
    problem = _rows_problem(before, after)
    if problem:
        return problem
    for i, (b, r) in enumerate(zip(before, after), 1):
        for key in PLAYER_PROTECTED:
            if not _same(b.get(key), r.get(key)):
                return f"cambió «{key}» en la fila {i}"
        stats = r.get("stats")
        if not isinstance(stats, dict) or set(stats) != set(b["stats"]):
            return f"cambió las estadísticas de la fila {i}"
        for col, old in b["stats"].items():
            new = stats[col]
            if (old is None) != (new is None) or (new is not None and not isinstance(new, dict)):
                return f"cambió «{col}» en la fila {i}"
            for key in STAT_PROTECTED if old is not None else ():
                if not _same(old.get(key), new.get(key)):
                    return f"cambió «{key}» de «{col}» en la fila {i}"
        problem = _named_problem(i, r)
        if problem:
            return problem
    return None
