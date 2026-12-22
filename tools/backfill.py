# tools/backfill.py
"""Descarga pausada de historial para pruebas retrospectivas (misma fuente y pipeline que la app).

Uso:  python tools/backfill.py --seed 131 --n 20 [--max-teams 20] [--max-requests 1500]

Parte de un equipo semilla, toma los equipos de su competición más frecuente y baja los últimos `n` partidos de
cada uno. Usa el cliente de fútbol (`extract/api_client.py`): pausa de `[http]` en config/sports/football.toml, tope de
peticiones por ejecución y parada inmediata si el servidor responde 403 o 429. Se puede relanzar: lo ya descargado se
salta.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from collections import Counter
from typing import Optional, Tuple

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def league_team_ids(games: list, seed: int) -> tuple:
    """(competición más frecuente del equipo semilla, ids de sus equipos vistos en esos partidos)."""
    comps = Counter(g.get("competitionDisplayName") for g in games if g.get("competitionDisplayName"))
    if not comps:
        return None, [seed]
    league = comps.most_common(1)[0][0]
    ids = [seed]
    for g in games:
        if g.get("competitionDisplayName") != league:
            continue
        for side in ("homeCompetitor", "awayCompetitor"):
            tid = (g.get(side) or {}).get("id")
            if tid and int(tid) not in ids:
                ids.append(int(tid))
    return league, ids


def run_backfill(seed: int, n: int, max_teams: int, client) -> Tuple[int, Optional[str]]:
    """(partidos procesados, motivo de parada o None). Un 403/429 corta la corrida; lo ya bajado queda guardado."""
    from analysis.loaders import existing_match_ids
    from analysis.strength import fetch_team_results
    from main import finished_match_ids, process_team_matches
    from sports.http import StopRun

    done, start = 0, time.monotonic()
    try:
        games = fetch_team_results(seed, timeout=15, client=client)
        league, teams = league_team_ids(games, seed)
        teams = teams[: max_teams]
        print(f"Competición: {league}; {len(teams)} equipos", flush=True)
        for i, tid in enumerate(teams, 1):
            team_games = games if tid == seed else fetch_team_results(tid, timeout=15, client=client)
            if not team_games:
                print(f"[{i}/{len(teams)}] equipo {tid}: sin partidos", flush=True)
                continue
            existing = existing_match_ids(tid)
            missing = [m for m in finished_match_ids(team_games, n) if m not in existing]
            if missing:
                done += process_team_matches(tid, n, skip_match_ids=existing, games=team_games, client=client)
            print(f"[{i}/{len(teams)}] equipo {tid}: {len(missing)} partidos nuevos; {client.count} peticiones, "
                  f"{(time.monotonic() - start) / 60:.1f} min", flush=True)
    except StopRun as e:
        return done, str(e)
    return done, None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True, help="id del equipo semilla")
    ap.add_argument("--n", type=int, default=20, help="partidos por equipo")
    ap.add_argument("--max-teams", type=int, default=20)
    ap.add_argument("--max-requests", type=int, default=1500)
    args = ap.parse_args()

    from db.database import init_db
    from extract.api_client import football_client
    from transform.silver_to_gold import compute_competition_tiers, compute_dim_referee, compute_rolling_averages, generate_dim_date

    init_db()
    client = football_client(max_requests=args.max_requests)
    start = time.monotonic()
    try:
        done, stopped = run_backfill(args.seed, args.n, args.max_teams, client)
    finally:
        compute_rolling_averages()
        compute_dim_referee()
        compute_competition_tiers()
        generate_dim_date()
    print(f"Fin: {done} partidos procesados, {client.count} peticiones, {(time.monotonic() - start) / 60:.1f} min"
          + (f". Detenido: {stopped}" if stopped else ""), flush=True)
    return 2 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
