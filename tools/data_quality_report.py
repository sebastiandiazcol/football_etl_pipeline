# tools/data_quality_report.py
"""Calidad de los datos de fútbol guardados, en una tabla Markdown. Solo lee: abre las bases en modo lectura.

Uso: python -m tools.data_quality_report --data data [--before data/backups/2026-12-22-antes-seccion1]
Las filas son equipo y partido, salvo donde se dice otra cosa. Una tabla o columna que esa versión no tenía sale como
«no existía».
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from typing import Dict, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from transform.data_checks import BASE_KEYS  # noqa: E402

ABSENT = "no existía"
MARKS = ("mitades", "jugadores", "minutos", "tiro_repetido", "evento_repetido", "sin_marcador", "sin_fecha")
NULLS = ("goals_for", "goals_ht_for", "xg_for", "corners", "yellow_cards", "fouls", "total_shots", "shots_on_target", "shots_off_target",
         "big_chances", "shots_inside_box")
_NORMAL = "COALESCE(extra_time, 0) = 0"                     # antes, un partido con prórroga sumaba 120 minutos en el total


def _players_differ(stat: str, team_column: str) -> str:
    return (f"SELECT COUNT(*) FROM (SELECT match_id, team_id, SUM({stat}) s FROM fact_player_match WHERE stats_source = 'lineup' "
            f"GROUP BY 1, 2) p JOIN fact_team_match t USING (match_id, team_id) WHERE {_NORMAL} AND p.s <> t.{team_column}")


def _queries() -> Dict[str, str]:
    q = {
        "Partidos": "SELECT COUNT(DISTINCT match_id) FROM fact_team_match",
        "Equipos": "SELECT COUNT(DISTINCT team_id) FROM fact_team_match",
        "Partido y equipo repetidos": "SELECT COUNT(*) - COUNT(DISTINCT match_id || '-' || team_id) FROM fact_team_match",
        "Partido y jugador repetidos": "SELECT COUNT(*) - COUNT(DISTINCT match_id || '-' || player_id) FROM fact_player_match",
        "Tiros": "SELECT COUNT(*) FROM fact_shot",
        "Tiros repetidos": "SELECT COALESCE(SUM(n - 1), 0) FROM (SELECT COUNT(*) n FROM fact_shot WHERE player_id IS NOT NULL "
                           "GROUP BY match_id, team_id, player_id, minute, xg, outcome_name, position_x, position_y)",
        "Tiros en el minuto 0": "SELECT COUNT(*) FROM fact_shot WHERE minute = 0",
        "Tiros con minutos de adición": "SELECT COUNT(*) FROM fact_shot WHERE added_time > 0",
        "Tiros sin xG": "SELECT COUNT(*) FROM fact_shot WHERE xg IS NULL",
    }
    for stat in BASE_KEYS:
        q[f"1T + 2T distinto del total: {stat}"] = (
            f"SELECT COUNT(*) FROM fact_team_match WHERE {_NORMAL} AND {stat}_for <> {stat}_ht_for + {stat}_2h_for")
    q["Goles: 1T + 2T distinto del total"] = f"SELECT COUNT(*) FROM fact_team_match WHERE {_NORMAL} AND goals_for <> goals_ht_for + goals_2h_for"
    q["Tiros de los jugadores distintos de los del equipo"] = _players_differ("total_shots", "total_shots_for")
    q["Tiros a puerta de los jugadores distintos de los del equipo"] = _players_differ("shots_on_target", "shots_on_target_for")
    q["Minutos de un jugador fuera de 0 a 120"] = "SELECT COUNT(*) FROM fact_player_match WHERE minutes_played NOT BETWEEN 0 AND 120"
    for stat in NULLS:
        column = stat if stat.endswith("_for") else f"{stat}_for"
        q[f"Sin dato: {stat.removesuffix('_for')}"] = f"SELECT COUNT(*) FROM fact_team_match WHERE {column} IS NULL"
    for mark in MARKS:
        q[f"Marcas en data_check: {mark}"] = f"SELECT COUNT(*) FROM data_check WHERE \"check\" = '{mark}'"
    return q


def measure(folder) -> Dict[str, object]:
    """Control → cuántos casos hay en la base Gold de esa carpeta."""
    con = sqlite3.connect(f"file:{(Path(folder) / '03_gold.db').resolve().as_posix()}?mode=ro", uri=True)
    out: Dict[str, object] = {}
    try:
        for label, sql in _queries().items():
            try:
                out[label] = con.execute(sql).fetchone()[0]
            except sqlite3.OperationalError as exc:
                if not str(exc).startswith(("no such table", "no such column")):
                    raise
                out[label] = ABSENT
    finally:
        con.close()
    return out


def table(after: Dict[str, object], before: Optional[Dict[str, object]] = None) -> str:
    if before is None:
        return "\n".join(["| Control | Casos |", "|---|---|", *(f"| {k} | {v} |" for k, v in after.items())])
    return "\n".join(["| Control | Antes | Después |", "|---|---|---|", *(f"| {k} | {before[k]} | {v} |" for k, v in after.items())])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Calidad de los datos de fútbol guardados (solo lectura)")
    ap.add_argument("--data", default="data", help="carpeta con 03_gold.db")
    ap.add_argument("--before", help="otra carpeta, para comparar")
    a = ap.parse_args(argv)
    for folder in filter(None, (a.data, a.before)):
        if not (Path(folder) / "03_gold.db").exists():
            print(f"No hay base en {folder}")
            return 1
    print(table(measure(a.data), measure(a.before) if a.before else None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
