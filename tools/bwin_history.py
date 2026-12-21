# tools/bwin_history.py
"""Baja las cuotas de bwin de los partidos ya jugados que hay en Gold (365Scores las conserva: apertura y última).

Sirven para medir el modelo contra un mercado real y calcular w (`analysis/market_weight.py`). Una petición por partido,
con pausa; se detiene ante 403/429 y continúa donde quedó. Se guarda la respuesta completa en `data/bwin_history.db`.
Uso: python -m tools.bwin_history [football nba nhl] [--max 2000] [--pause 1.0]
"""
from __future__ import annotations

import argparse
import gzip
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
STORE = ROOT / "data" / "bwin_history.db"
SOURCES = {"football": ("data/03_gold.db", "fact_team_match", "match_id"), "nba": ("data/nba/gold.db", "team_game", "game_id"),
           "nhl": ("data/nhl/gold.db", "team_game", "game_id")}


def connect(path: Path = STORE) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS bwin_lines (sport TEXT, game_id INTEGER, fetched_at TEXT, n_lines INTEGER, "
                 "payload BLOB, PRIMARY KEY (sport, game_id))")
    return conn


def pending(sport: str, conn: sqlite3.Connection) -> list:
    db, table, col = SOURCES[sport]
    if not (ROOT / db).exists():
        return []
    gold = sqlite3.connect(f"file:{(ROOT / db).as_posix()}?mode=ro", uri=True)
    ids = [int(r[0]) for r in gold.execute(f"SELECT DISTINCT {col} FROM {table} ORDER BY {col} DESC")]
    have = {r[0] for r in conn.execute("SELECT game_id FROM bwin_lines WHERE sport = ?", (sport,))}
    return [i for i in ids if i not in have]


def main() -> int:
    from sports.http import BASE, BASE_PARAMS, ApiClient, StopRun
    from sports.reference_odds import COLOMBIA

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("sports", nargs="*", default=list(SOURCES))
    parser.add_argument("--max", type=int, default=2000)
    parser.add_argument("--pause", type=float, default=1.0)
    args = parser.parse_args()
    client, conn = ApiClient(args.pause, args.max), connect()
    for sport in args.sports:
        ids, saved = pending(sport, conn), 0
        for game_id in ids:
            try:
                status, data = client.get_json(f"{BASE}/bets/lines/", dict(BASE_PARAMS, games=game_id, userCountryId=COLOMBIA))
            except StopRun as exc:
                print(f"{sport}: detenido tras {saved} ({exc})", flush=True)
                return 1
            if status != 200 or data is None:
                continue
            lines = data.get("lines") or []
            conn.execute("INSERT OR REPLACE INTO bwin_lines VALUES (?,?,?,?,?)",
                         (sport, game_id, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), len(lines),
                          gzip.compress(json.dumps({"lines": lines}, ensure_ascii=False).encode("utf-8"))))
            conn.commit()
            saved += 1
        print(f"{sport}: {saved} de {len(ids)} guardados", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
