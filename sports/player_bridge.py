"""Puente entre las líneas de jugador de hoy y el motor de jugadores de cada deporte (NBA, NHL).

`sports.dossier.player_props` arma las filas con el modelo simple del deporte. Si el deporte declara un motor en su
archivo de configuración,

    [dossier]
    player_bridge = "paquete.modulo:funcion"      # funcion(cfg, props, pg, tg, view, extras) -> las mismas filas
    player_extras = "paquete.modulo:funcion"      # opcional: funcion(cfg) -> lo que el motor necesite de fuera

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
"""
from __future__ import annotations

import importlib
import logging
import math
from typing import Callable, Dict, List, Optional

log = logging.getLogger(__name__)

# Lo que un motor no puede cambiar: de quién es la fila, su línea, sus cuotas y sus aciertos contados.
PROTECTED = ("player_id", "team", "name", "family", "line", "kambi_line", "fair", "best_odds", "best_house",
             "hits15", "n15", "hits_season", "n_season_lines", "hits_similar", "n_similar", "hits_venue", "n_venue")
_EXTRAS_REASON: Dict[str, str] = {}


def simple_name(cfg) -> str:
    """Nombre del modelo simple del deporte: el que hace hoy los números de jugador."""
    return str(cfg.raw["dossier"]["model_version"])


def fallback(cfg, props: List[dict], reason: str) -> List[dict]:
    """Las filas tal como llegaron, a nombre del modelo simple y con el motivo."""
    name = simple_name(cfg)
    why = f"Se usó el modelo simple ({name}): {reason}."
    return [{**r, "model_name": name, "why": why} for r in props]


def apply(cfg, props: List[dict], pg, tg, view, extras=None) -> List[dict]:
    """Las mismas filas de `player_props`, cada una con `model_name` y `why`; con los números del motor del deporte
    donde el motor los dé. `extras`: lo que devolvió `load_extras` (None si el deporte no lo usa o no se pudo leer)."""
    if not props:
        return []
    spec = cfg.raw["dossier"].get("player_bridge")
    if not spec:
        return fallback(cfg, props, "este deporte no tiene motor de jugadores conectado")
    try:
        bridge = _load(spec)
    except Exception as exc:  # noqa: BLE001 - un motor mal declarado no rompe el dossier
        log.exception("No se pudo cargar el motor de jugadores %r", spec)
        return fallback(cfg, props, f"no se pudo cargar el motor de jugadores «{spec}» ({_detail(exc)})")
    try:
        out = bridge(cfg, [dict(r) for r in props], pg, tg, view, extras)
    except Exception as exc:  # noqa: BLE001 - un motor que falla deja el dossier de hoy
        log.exception("El motor de jugadores %r falló", spec)
        return fallback(cfg, props, f"el motor de jugadores falló ({_detail(exc)})")
    broken = _broken(props, out)
    if broken:
        log.error("El motor de jugadores %r no cumplió el contrato: %s", spec, broken)
        return fallback(cfg, props, f"las filas del motor de jugadores no cuadran con las de hoy ({broken})")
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


def _broken(before: List[dict], after) -> Optional[str]:
    """Qué parte del contrato rompió el motor; None si lo cumplió."""
    if not isinstance(after, list) or any(not isinstance(r, dict) for r in after):
        return "no devolvió una lista de filas"
    if len(after) != len(before):
        return f"devolvió {len(after)} filas y eran {len(before)}"
    for i, (b, r) in enumerate(zip(before, after), 1):
        for key in PROTECTED:
            if not _same(b.get(key), r.get(key)):
                return f"cambió «{key}» en la fila {i}"
        for key in ("model_name", "why"):
            if not isinstance(r.get(key), str) or not r[key].strip():
                return f"la fila {i} no trae «{key}»"
    return None
