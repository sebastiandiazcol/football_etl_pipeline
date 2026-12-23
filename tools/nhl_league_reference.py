# tools/nhl_league_reference.py
"""Referencia de la liga del motor de patinadores NHL: recalcularla y guardarla a mano.

El motor de patinadores necesita saber cómo son las posiciones en toda la liga. Eso se guarda en la tabla
`sport_league_reference` de la base del registro y el trabajo diario lo refresca cuando hay partidos nuevos. Este
comando hace lo mismo a mano: úsalo después de un backfill (que puede añadir partidos antiguos) o para la primera vez.
Lee Gold de toda la liga (base externa más Gold local), no baja nada de la API y no cambia ninguna otra tabla.

Nada de lo que imprime lleva la conexión a la base (mismo filtro que `tools/daily_update.py`).

Uso: python -m tools.nhl_league_reference             # recalcula y guarda
     python -m tools.nhl_league_reference --dry-run   # calcula y enseña qué guardaría, sin escribir nada
     python -m tools.nhl_league_reference --show      # enseña lo que hay guardado, sin calcular nada
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.daily_update import _setup_logging, safe_text  # noqa: E402


def _where() -> str:
    from sports import remote

    return "la base externa" if remote.remote_engine() is not None else "la base local (no hay base externa configurada)"


def run(dry_run: bool = False, show: bool = False) -> int:
    from sports.config import load_sport
    from sports.hockey import league_store
    from sports.hockey.skater_engine import load_params

    cfg = load_sport("nhl")
    if show:
        stored = league_store.load(cfg, load_params().name)
        if stored is None:
            print(f"No hay ninguna referencia guardada en {_where()}.")
            return 0
        print(f"Guardada ahora en {_where()}: modelo {stored['reference'].get('model')}, {stored['teams']} equipos, "
              f"{stored['games']} partidos hasta el {str(stored['last_game'])[:10]}, guardada el {stored['saved_at']}, "
              f"{len(stored['moved'])} jugadores con más de un equipo.")
        return 0
    result = league_store.refresh(cfg, force=True, dry_run=dry_run)
    said = league_store.sentence(result)
    if result["status"] == "calculada":
        print(f"Calculada, SIN guardar (iría a {_where()}): {said.split(': ', 1)[1]}.")
        return 0
    if result["status"] == "guardada":
        print(f"Guardada en {_where()}: {said.split(': ', 1)[1]}.")
        return 0
    print(f"Nada guardado: {said}.")
    return 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Recalcula y guarda la referencia de la liga del motor de patinadores NHL")
    parser.add_argument("--dry-run", action="store_true", help="calcula y enseña qué guardaría, sin escribir nada")
    parser.add_argument("--show", action="store_true", help="enseña lo que hay guardado, sin calcular nada")
    args = parser.parse_args(argv)
    _setup_logging()
    try:
        return run(dry_run=args.dry_run, show=args.show)
    except Exception as exc:  # noqa: BLE001 - nunca una traza con la conexión
        print(f"Error {type(exc).__name__}: {safe_text(exc)[:300]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
