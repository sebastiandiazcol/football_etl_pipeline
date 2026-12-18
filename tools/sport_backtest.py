# tools/sport_backtest.py
"""Backtest del modelo de equipo NBA con el Gold local (y el de la base externa si lo hay).

Uso:
  python tools/sport_backtest.py --sport nba --out docs/superpowers/reports/2026-12-18-fase2a1-backtest-nba.md
"""
from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main(argv=None) -> int:
    from sports.config import load_sport
    from sports.remote import read_all_team_games

    ap = argparse.ArgumentParser(description="Backtest del modelo NBA")
    ap.add_argument("--sport", choices=["nba"], required=True)
    ap.add_argument("--out", required=True, help="ruta del informe Markdown")
    args = ap.parse_args(argv)
    cfg = load_sport(args.sport)
    tg = read_all_team_games(cfg)
    if tg.empty:
        print("No hay partidos en Gold: descarga primero con tools/sport_backfill.py.", flush=True)
        return 1
    from sports.basketball.backtest import run_backtest

    start = time.monotonic()
    md, m_test, _, best, _ = run_backtest(cfg, tg)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(md)
    w = m_test["winner"]
    print(f"{cfg.label}: {m_test['n']} partidos de prueba · vida media {best['half_life']:g} d, ridge {best['ridge']:g} · "
          f"Brier modelo {w['model']['brier']:.4f} / simple {w['simple']['brier']:.4f} / liga {w['league']['brier']:.4f} · "
          f"{(time.monotonic() - start):.0f} s · informe en {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
