# tools/sport_rebuild.py
"""Reconstruye Silver y Gold de NBA o NHL con lo que ya está guardado en Bronze. No descarga nada.

Uso:
  python -m tools.sport_rebuild --sport nba nhl            # Silver desde Bronze y luego Gold
  python -m tools.sport_rebuild --sport nba --gold-only    # solo Gold, con el Silver que hay

Hace falta después de un cambio en cómo se leen los partidos (Silver) o en cómo se calculan las tablas (Gold): los
partidos ya descargados no se vuelven a pedir. Solo escribe en la carpeta de datos local; a la base externa no sube
nada (eso es `tools/sport_publish.py`). Si la base externa está configurada, Gold la LEE para saber el partido anterior
de cada equipo (días de descanso), y el comando dice de dónde salieron y cuántas filas quedaron sin ellos.

Termina en 0 si todo salió bien; en 1 si no hay partidos en Bronze (no toca nada: dejaría Gold vacío); en 2 si Gold se
rehízo pero la base externa está configurada y no respondió: ese Gold sirve en el PC y NO se debe publicar entero,
porque borraría días de descanso que la base ya tiene. Por eso se puede encadenar: `... sport_rebuild ... && ... sport_publish ...`.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _rest_source(cfg) -> tuple:
    """(si este Gold se puede publicar entero sin borrar días de descanso, la frase que lo explica)."""
    from sports import remote
    from sports.gold_common import read_stored_calendar

    if remote.remote_engine() is None:
        return True, "sin base externa configurada: los días de descanso salen solo de los listados guardados en este PC"
    try:
        stored = read_stored_calendar(cfg)
    except remote.RemoteUnavailable as exc:
        return False, (f"AVISO: la base externa está configurada y no se pudo leer ({exc}). Los días de descanso salen solo "
                       "de los listados guardados en este PC. No publiques este Gold entero: borraría días de descanso que "
                       "la base ya tiene. Repite este comando cuando la base responda")
    games = 0 if stored is None else int(stored["game_id"].nunique())
    return True, f"días de descanso con el partido anterior de cada equipo en la base externa ({games} partidos guardados allí)"


def _without_rest(gold) -> str:
    """Cuántas filas de partidos oficiales quedaron sin días de descanso en el Gold recién hecho."""
    import pandas as pd

    df = pd.read_sql("SELECT * FROM team_game", gold)
    official = df[pd.to_numeric(df["in_model"], errors="coerce") == 1] if "in_model" in df.columns else df.iloc[0:0]
    blank = len(official) if "rest_days" not in official.columns else int(official["rest_days"].isna().sum())
    return f"filas de partidos oficiales sin días de descanso: {blank} de {len(official)}"


def rebuild(sport: str, gold_only: bool = False) -> int:
    """Reconstruye un deporte e imprime qué hizo. Devuelve 0; 1 si no hay nada en Bronze (no toca nada); 2 si rehízo
    Gold sin poder leer la base externa configurada (no publicar)."""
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
    publishable, source = _rest_source(cfg)
    start = time.time()
    counts = build_gold(cfg)
    print(f"{sport.upper()}: Gold, " + ", ".join(f"{name} {rows}" for name, rows in counts.items())
          + f" ({time.time() - start:.0f} s)", flush=True)
    print(f"{sport.upper()}: {source}; {_without_rest(get_engines(sport).gold)}", flush=True)
    return 0 if publishable else 2


def main(argv=None) -> int:
    from sports.config import SPORTS

    ap = argparse.ArgumentParser(description="Reconstruye Silver y Gold de NBA/NHL desde Bronze (sin descargar)")
    ap.add_argument("--sport", nargs="+", choices=SPORTS, required=True)
    ap.add_argument("--gold-only", action="store_true", help="no tocar Silver: solo recalcular Gold")
    args = ap.parse_args(argv)
    return max(rebuild(sport, args.gold_only) for sport in args.sport)


if __name__ == "__main__":
    raise SystemExit(main())
