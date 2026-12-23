# tools/sport_rebuild.py
"""Reconstruye Silver y Gold de NBA o NHL con lo que ya está guardado en Bronze. No descarga nada.

Uso:
  python -m tools.sport_rebuild --sport nba nhl            # Silver desde Bronze y luego Gold
  python -m tools.sport_rebuild --sport nba --gold-only    # solo Gold, con el Silver que hay

Hace falta después de un cambio en cómo se leen los partidos (Silver) o en cómo se calculan las tablas (Gold): los
partidos ya descargados no se vuelven a pedir. Solo escribe en la carpeta de datos local; a la base externa no sube
nada (eso es `tools/sport_publish.py`). Si la base externa está configurada, Gold la LEE para saber el partido anterior
de cada equipo (días de descanso). Sin partidos en Bronze no toca nada: dejaría Gold vacío.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def rebuild(sport: str, gold_only: bool = False) -> int:
    """Reconstruye un deporte e imprime qué hizo. Devuelve 0, o 1 si no hay nada en Bronze."""
    from sqlalchemy import inspect, text

    from sports.config import load_sport
    from sports.gold import build_gold
    from sports.silver import rebuild_silver_from_bronze
    from sports.storage import ensure_sport_schema, get_engines

    cfg = load_sport(sport)
    ensure_sport_schema(sport)
    bronze = get_engines(sport).bronze
    games = 0
    if inspect(bronze).has_table("raw_payload"):
        with bronze.connect() as conn:
            games = conn.execute(text("SELECT COUNT(DISTINCT game_id) FROM raw_payload WHERE endpoint = 'game' "
                                      "AND status_code = 200 AND game_id IS NOT NULL")).scalar() or 0
    if not games:
        print(f"{sport.upper()}: no hay partidos en Bronze; no se toca nada.", flush=True)
        return 1
    if not gold_only:
        start = time.time()
        done = rebuild_silver_from_bronze(cfg)
        print(f"{sport.upper()}: Silver desde Bronze, {done} partidos de {games} ({time.time() - start:.0f} s)", flush=True)
        if done < games:
            print(f"{sport.upper()}: {games - done} partidos de Bronze no se pudieron pasar a Silver (ver el registro).", flush=True)
    start = time.time()
    counts = build_gold(cfg)
    print(f"{sport.upper()}: Gold, " + ", ".join(f"{name} {rows}" for name, rows in counts.items())
          + f" ({time.time() - start:.0f} s)", flush=True)
    return 0


def main(argv=None) -> int:
    from sports.config import SPORTS

    ap = argparse.ArgumentParser(description="Reconstruye Silver y Gold de NBA/NHL desde Bronze (sin descargar)")
    ap.add_argument("--sport", nargs="+", choices=SPORTS, required=True)
    ap.add_argument("--gold-only", action="store_true", help="no tocar Silver: solo recalcular Gold")
    args = ap.parse_args(argv)
    return max(rebuild(sport, args.gold_only) for sport in args.sport)


if __name__ == "__main__":
    raise SystemExit(main())
