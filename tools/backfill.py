# tools/backfill.py
"""Descarga pausada de historial para pruebas retrospectivas (misma fuente y pipeline que la app).

Uso:  python tools/backfill.py --seed 131 --n 20 [--max-teams 20] [--max-requests 1500] [--pause 2.0]

Parte de un equipo semilla, toma los equipos de su competición más frecuente y baja los últimos `n` partidos de
cada uno. Es prudente con la API: una petición cada `pause` segundos (más una espera aleatoria), tope de peticiones
por ejecución y parada inmediata si el servidor responde 403 o 429. Se puede relanzar: lo ya descargado se salta.
"""
from __future__ import annotations

import argparse
import os
import random
import sys
import time
from collections import Counter

import requests

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class StopRun(RuntimeError):
    pass


class Throttle:
    def __init__(self, pause: float, max_requests: int):
        self.pause, self.max_requests, self.count, self.last = pause, max_requests, 0, 0.0
        self._get = requests.get

    def get(self, *args, **kwargs):
        if self.count >= self.max_requests:
            raise StopRun(f"tope de {self.max_requests} peticiones alcanzado")
        wait = self.pause + random.uniform(0.0, self.pause / 2) - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.count += 1
        self.last = time.monotonic()
        response = self._get(*args, **kwargs)
        if response.status_code in (403, 429):
            raise StopRun(f"el servidor respondió {response.status_code}: se detiene la descarga")
        return response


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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True, help="id del equipo semilla")
    ap.add_argument("--n", type=int, default=20, help="partidos por equipo")
    ap.add_argument("--max-teams", type=int, default=20)
    ap.add_argument("--max-requests", type=int, default=1500)
    ap.add_argument("--pause", type=float, default=2.0, help="segundos mínimos entre peticiones")
    args = ap.parse_args()

    throttle = Throttle(args.pause, args.max_requests)
    requests.get = throttle.get  # todas las llamadas del pipeline pasan por la pausa

    from analysis.loaders import existing_match_ids
    from analysis.strength import fetch_team_results
    from db.database import init_db
    from main import finished_match_ids, process_team_matches
    from transform.silver_to_gold import compute_competition_tiers, compute_dim_referee, compute_rolling_averages, generate_dim_date

    init_db()
    start, done, stopped = time.monotonic(), 0, None
    try:
        games = fetch_team_results(args.seed, timeout=15)
        league, teams = league_team_ids(games, args.seed)
        teams = teams[: args.max_teams]
        print(f"Competición: {league}; {len(teams)} equipos", flush=True)
        for i, tid in enumerate(teams, 1):
            team_games = games if tid == args.seed else fetch_team_results(tid, timeout=15)
            if not team_games:
                print(f"[{i}/{len(teams)}] equipo {tid}: sin partidos", flush=True)
                continue
            existing = existing_match_ids(tid)
            missing = [m for m in finished_match_ids(team_games, args.n) if m not in existing]
            if missing:
                done += process_team_matches(tid, args.n, skip_match_ids=existing, games=team_games)
            print(f"[{i}/{len(teams)}] equipo {tid}: {len(missing)} partidos nuevos; {throttle.count} peticiones, "
                  f"{(time.monotonic() - start) / 60:.1f} min", flush=True)
    except StopRun as e:
        stopped = str(e)
    finally:
        requests.get = throttle._get
        compute_rolling_averages()
        compute_dim_referee()
        compute_competition_tiers()
        generate_dim_date()
    print(f"Fin: {done} partidos procesados, {throttle.count} peticiones, {(time.monotonic() - start) / 60:.1f} min"
          + (f". Detenido: {stopped}" if stopped else ""), flush=True)
    return 2 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
