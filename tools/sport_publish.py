# tools/sport_publish.py
"""Sube a la base externa (Neon) todo el Gold local de NBA o NHL, los equipos y el historial de bajas.

Uso:
  python tools/sport_publish.py --sport nba

Es idempotente: volver a correrlo reemplaza esos partidos sin duplicar. Necesita DATABASE_URL (`.env.local` o
variable de entorno); sin ella no hace nada.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main(argv=None) -> int:
    from sports import remote
    from sports.config import SPORTS, load_sport

    ap = argparse.ArgumentParser(description="Sube Gold de NBA/NHL a la base externa")
    ap.add_argument("--sport", choices=SPORTS, required=True)
    args = ap.parse_args(argv)
    cfg = load_sport(args.sport)
    if remote.remote_engine() is None:
        print("Sin base externa configurada (DATABASE_URL): nada que subir.", flush=True)
        return 1
    counts = remote.publish(cfg)
    print(f"{cfg.label}: " + ", ".join(f"{k} {v} filas" for k, v in counts.items()), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
