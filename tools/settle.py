# tools/settle.py
"""Liquida los partidos terminados y guarda la cuota de cierre, en los tres deportes (GitHub Actions o a mano).

No imprime la conexión ni datos de la base: los registros de Actions son públicos.
Uso: python -m tools.settle [--limit 60]
"""
from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.daily_update import _setup_logging, safe_text  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Liquida partidos terminados y guarda la cuota de cierre")
    parser.add_argument("--limit", type=int, default=60)
    args = parser.parse_args()
    _setup_logging()
    logging.getLogger("MainPipeline").setLevel(logging.WARNING)
    from analysis import tracking
    from core import settle
    from db import database
    from db.migrations import ensure_tracking_schema
    from sports.config import load_sport
    from sports.http import ApiClient

    if not database.TRACKING_IS_EXTERNAL:
        print("Sin DATABASE_URL: no hay base externa donde guardar. Nada que hacer.")
        return 1
    code = 0
    try:
        database.init_db()                                  # Gold local vacío en Actions: aquí se baja cada partido
        ensure_tracking_schema()
        if database.TRACKING_ERROR:
            print("La base externa no responde. No se liquidó nada; se reintenta en la próxima corrida.")
            return 1
        rep = settle.settle_football(limit=args.limit)
        print(f"Fútbol: {rep.settled_matches} partidos y {rep.settled_rows} filas liquidadas, {rep.closing_rows} cierres, "
              f"{len(rep.failed)} fallidos (se reintentan), {rep.waiting} en espera", flush=True)
        for reason, n in Counter(rep.failed.values()).most_common():
            print(f"  {n}: {safe_text(reason)}")
        if rep.stopped:
            print(f"  Detenido: {safe_text(rep.stopped)} El resto queda para la próxima corrida.", flush=True)
        filled = tracking.fill_snapshot_lines(database.engine_tracking)
        if filled:
            print(f"Cuotas viejas con su periodo y línea: {filled}", flush=True)
    except Exception as exc:  # noqa: BLE001 - sin traza: los registros son públicos
        print(f"Fútbol: falló ({type(exc).__name__})")
        code = 1
    for sport in ("nba", "nhl"):
        cfg = load_sport(sport)
        try:
            n = settle.closing_us(cfg, ApiClient(cfg.ui_pause_s, args.limit + 5), args.limit)
            print(f"{cfg.label}: {n} cierres guardados", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"{cfg.label}: falló ({type(exc).__name__})")
            code = 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
