# tools/push_store.py
"""Sube a la base compartida (`FOOTBALL_STORE_URL`) todos los partidos y ligas guardados en este equipo.

Hace falta una vez, al crear la base; después cada descarga se sube sola. Se puede repetir: solo sube lo que allá falta o está
más viejo. No imprime la dirección. Uso: python -m tools.push_store
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CHUNK = 50          # partidos por envío, cerca de 1 MB: si se corta, lo enviado queda


def main() -> int:
    from sqlalchemy import distinct, select

    from db import database, football_store
    from db.models.bronze_models import RawMatchData
    from db.models.gold_models import LeagueResult

    database.init_db()
    try:
        if football_store.store_engine() is None:
            print("Falta FOOTBALL_STORE_URL en .env.local o .env: no hay base compartida configurada.")
            return 1
        with database.engine_bronze.connect() as conn:
            ids = [int(m) for m in conn.execute(select(distinct(RawMatchData.match_id))).scalars()]
        with database.engine_gold.connect() as conn:
            leagues = conn.execute(select(distinct(LeagueResult.competition_id))).scalars().all()
        matches = 0
        for i in range(0, len(ids), CHUNK):
            matches += football_store.push_matches(ids[i:i + CHUNK])
            print(f"Revisados {min(i + CHUNK, len(ids))} de {len(ids)} partidos.", flush=True)
        results = sum(football_store.push_league_results(c) for c in leagues)
        n, megas, rows = football_store.size()
    except football_store.StoreUnavailable as exc:
        print(f"No se pudo subir todo: {exc}. Se puede repetir; lo que ya subió queda.")
        return 1
    print(f"Subidos: {matches} partidos y {results} resultados de liga.")
    print(f"La base compartida tiene {n} partidos ({megas:.1f} MB) y {rows} resultados de liga.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
