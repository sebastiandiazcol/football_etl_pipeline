# tools/sport_compare.py
"""Paso 2: compara método simple, liga + ventaja local y (NBA) el modelo construido, con la temporada actual.

Uso:
  python tools/sport_compare.py --sports nba nhl --out docs/superpowers/reports/2026-12-18-comparacion-modelos.md
"""
from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HEADER = """# Comparación de modelos — temporada actual

Cada partido se predijo solo con partidos anteriores a su día (sin pretemporada y sin temporada anterior).
Parámetros elegidos en el primer tramo (validación); las cifras son del segundo tramo (prueba), que no influyó en la
elección. Regla aprobada: se queda el mejor; si empatan (intervalo del 95 % de la diferencia cruza el 0), se queda
el método simple. Sin cuotas históricas: la prueba contra la casa (B) empieza con las cuotas guardadas desde hoy.

"""


def main(argv=None) -> int:
    from sports.compare import run_compare
    from sports.config import load_sport
    from sports.remote import read_all_team_games

    ap = argparse.ArgumentParser(description="Comparación de modelos por deporte")
    ap.add_argument("--sports", nargs="+", choices=["nba", "nhl"], default=["nba", "nhl"])
    ap.add_argument("--out", required=True, help="ruta del informe Markdown")
    args = ap.parse_args(argv)
    parts = [HEADER]
    for sport in args.sports:
        cfg = load_sport(sport)
        tg = read_all_team_games(cfg)
        if tg.empty:
            print(f"{cfg.label}: sin partidos en Gold.", flush=True)
            continue
        start = time.monotonic()
        md, res = run_compare(cfg, tg)
        parts.append(md)
        d = res["decision"]
        print(f"{cfg.label}: prueba n={res['test']['n']} · ganador: {d['winner']['keep']} · total: {d['total']['keep']} · "
              f"margen: {d['margin']['keep']} · {(time.monotonic() - start):.0f} s", flush=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(parts))
    print(f"Informe en {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
