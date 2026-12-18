# tools/sport_backfill.py
"""Descarga pausada de NBA / NHL a Bronze, Silver y Gold.

Uso:
  python tools/sport_backfill.py --sport nba                      # temporadas de la configuración (actual y anterior)
  python tools/sport_backfill.py --sport nhl --seasons 1          # solo la temporada actual
  python tools/sport_backfill.py --sport nba --team 1311 --last 20
  python tools/sport_backfill.py --sport nba --dry-run            # lista los partidos sin descargarlos

Prudente con la API: una petición cada `--pause` segundos (más espera aleatoria), tope de peticiones y parada
inmediata ante 403 o 429. Se puede relanzar: lo ya descargado se salta.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main(argv=None) -> int:
    from sports.config import SPORTS, load_sport
    from sports.extract import fetch_team_schedule, latest_finished, list_competition_games, record_schedule, run_ingest
    from sports.http import ApiClient, StopRun
    from sports.storage import ensure_sport_schema, get_engines

    ap = argparse.ArgumentParser(description="Descarga NBA/NHL de 365scores")
    ap.add_argument("--sport", choices=SPORTS, required=True)
    ap.add_argument("--seasons", type=int, default=None, help="temporadas hacia atrás (por defecto, la configuración)")
    ap.add_argument("--team", type=int, default=None, help="id del equipo (en vez de toda la competición)")
    ap.add_argument("--last", type=int, default=20, help="partidos del equipo con --team")
    ap.add_argument("--pause", type=float, default=None, help="segundos mínimos entre peticiones")
    ap.add_argument("--max-requests", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true", help="solo lista los partidos")
    args = ap.parse_args(argv)

    cfg = load_sport(args.sport)
    client = ApiClient(args.pause if args.pause is not None else cfg.pause_s, args.max_requests or cfg.max_requests)
    ensure_sport_schema(cfg.key)
    start = time.monotonic()
    try:
        if args.team:
            schedule = fetch_team_schedule(client, cfg, args.team, args.last)
            if not args.dry_run:
                record_schedule(cfg, schedule, coverage_team_ids=[args.team], source="team")
            games = latest_finished(cfg, schedule, args.last)
        else:
            from sqlalchemy.orm import Session

            with Session(get_engines(cfg.key).bronze) as b:
                games = list_competition_games(client, cfg, args.seasons or cfg.seasons_back, bronze_session=b)
                b.commit()
            if not args.dry_run:
                record_schedule(cfg, games, coverage_team_ids=None, source="competition")
    except StopRun as exc:
        print(f"Detenido al listar: {exc}", flush=True)
        return 2
    ids = [int(g["id"]) for g in games]
    print(f"{cfg.label}: {len(ids)} partidos finalizados", flush=True)
    if args.dry_run:
        for g in games:
            print(f"  {g['id']}  {(g.get('startTime') or '')[:10]}  {(g.get('homeCompetitor') or {}).get('name')} vs "
                  f"{(g.get('awayCompetitor') or {}).get('name')}", flush=True)
        return 0

    def progress(i, total, text):
        print(f"[{i}/{total}] {text} · {client.count} peticiones · {(time.monotonic() - start) / 60:.1f} min", flush=True)

    rep = run_ingest(cfg, ids, client, progress, skip_remote=False)   # archivo local completo
    print(f"Fin: {rep.downloaded} descargados, {rep.skipped} ya estaban, {rep.failed} sin datos completos, "
          f"{client.count} peticiones, {(time.monotonic() - start) / 60:.1f} min"
          + (f". Detenido: {rep.stopped}" if rep.stopped else "")
          + {None: "", True: ". Subido a la base externa", False: ". NO se pudo subir a la base externa "
             "(relanza tools/sport_publish.py)"}[rep.published], flush=True)
    return 2 if rep.stopped else 0


if __name__ == "__main__":
    sys.exit(main())
