# tools/sport_quality_report.py
"""Calidad de los datos NBA y NHL guardados, en tablas Markdown. Solo lee: abre las bases en modo lectura.

Uso: python -m tools.sport_quality_report --data data [--before otra_carpeta] [--sport nba nhl]
Cada carpeta tiene `<deporte>/gold.db` y, si están, `silver.db`, `bronze.db` y `odds.db`. Los descuadres entre jugadores
y equipo se cuentan sobre lo que un modelo puede leer sin aviso: uno que ya tiene su marca en `data_check` (con el
culpable señalado, o con la estadística excluida en esos jugadores) no cuenta como descuadre; cuenta como marca, y las
casillas que se dejaron nulas se cuentan aparte (sus valores originales están en `excluded_value`). Una tabla o
columna que esa versión no tenía sale como «no existía».
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from typing import Dict, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sports.config import SPORTS, load_sport  # noqa: E402

ABSENT = "no existía"
OFFICIAL, OTHER, GENERAL = "Partidos oficiales", "Pretemporada y otros", "Descargas, calendario y cuotas"
ATTACHED = ("silver", "bronze", "odds")
NBA_STATS = {"pts": "puntos", "fgm": "tiros de campo anotados", "fga": "tiros de campo intentados", "fg3m": "triples anotados",
             "fg3a": "triples intentados", "ftm": "libres anotados", "fta": "libres intentados", "oreb": "rebotes ofensivos",
             "dreb": "rebotes defensivos", "ast": "asistencias", "stl": "robos", "blk": "tapones", "pf": "faltas"}
NHL_STATS = {"goals": "goles", "assists": "asistencias", "sog": "tiros a puerta", "hits": "golpes", "blocks": "bloqueos",
             "takeaways": "robos", "giveaways": "pérdidas"}
CHECKS = {"periods_sum": "períodos no suman el final", "players_sum": "jugadores no suman el equipo",
          "players_above_team": "jugadores suman más que el equipo", "player_points": "puntos de un jugador contra sus tiros",
          "team_points": "marcador contra los tiros del equipo", "team_minutes": "minutos del equipo",
          "player_minutes": "minutos de un jugador", "roster_size": "número de patinadores",
          "saves_identity": "paradas contra tiros en contra", "duplicate_player": "jugador repetido",
          "missing_players": "partido sin jugadores", "missing_sheet": "partido sin estadísticas de equipo",
          "missing_player_row": "falta la fila de un jugador", "truncated_row": "fila de jugador incompleta"}
NHL_GOALIE = ("goals", "assists", "sog", "giveaways")      # lo que hace el portero y su hoja no trae (`goalie_*` del equipo)
_SO_WIN = "(CASE WHEN t.went_so = 1 AND t.goals_final > t.opp_goals_final THEN 1 ELSE 0 END)"
_SO_LOSS = "(CASE WHEN t.went_so = 1 AND t.opp_goals_final > t.goals_final THEN 1 ELSE 0 END)"


def _scoped(cfg, official: bool, marked: bool = True) -> Dict[str, str]:
    """Las consultas de un grupo de partidos. `marked`: la base tiene `data_check`; si no, todo descuadre cuenta."""
    def scope(alias: str) -> str:
        return f"{alias}.in_model = 1" if official else f"COALESCE({alias}.in_model, 0) <> 1"

    def _players_differ(stat: str, team: str, where: str, op: str = "<>", plus: str = "0") -> str:
        """Equipos y partidos donde algún jugador trae el dato, la suma (más `plus`) no da el total del equipo (nulo suma
        0) y ese descuadre no tiene ya su marca: la de esa estadística, o la de una fila de jugador que falta o quedó
        excluida entera (entonces ese equipo no suma en nada, y se sabe por qué)."""
        unmarked = ("" if not marked else " AND NOT EXISTS (SELECT 1 FROM data_check d WHERE d.game_id = t.game_id AND "
                    f"d.team_id = t.team_id AND ((d.stat = '{stat}' AND d.\"check\" IN ('players_sum', 'players_above_team')) "
                    "OR d.\"check\" IN ('truncated_row', 'missing_player_row')))")
        return (f"SELECT COUNT(*) FROM (SELECT game_id, team_id, SUM({stat}) s FROM player_game GROUP BY 1, 2) p "
                f"JOIN team_game t USING (game_id, team_id) WHERE {where} AND p.s IS NOT NULL AND p.s + {plus} {op} {team}{unmarked}")

    t, p = scope("t"), scope("p")
    nba = cfg.key == "nba"
    reg, opp_reg, anchor = ("pts_reg", "opp_pts_reg", "fga") if nba else ("goals_reg", "opp_goals_reg", "sog")
    tolerance = float(cfg.raw.get("quality", {}).get("minutes_tolerance_s", 60.0))
    q = {
        "Partidos": f"SELECT COUNT(DISTINCT game_id) FROM team_game t WHERE {t}",
        "Equipos": f"SELECT COUNT(DISTINCT team_id) FROM team_game t WHERE {t}",
        "Partido y equipo repetidos": f"SELECT COUNT(*) - COUNT(DISTINCT game_id || '-' || team_id) FROM team_game t WHERE {t}",
        "Partido y jugador repetidos": f"SELECT COUNT(*) - COUNT(DISTINCT game_id || '-' || player_id) FROM player_game p WHERE {p}",
        "Jugador repetido en un equipo (mismo nombre, dos filas)":
            f"SELECT COUNT(*) FROM (SELECT 1 FROM player_game p WHERE {p} AND name IS NOT NULL GROUP BY game_id, team_id, name HAVING COUNT(*) > 1)",
        "Partidos sin filas de jugador": f"SELECT COUNT(DISTINCT t.game_id) FROM team_game t WHERE {t} AND NOT EXISTS "
                                         "(SELECT 1 FROM player_game p WHERE p.game_id = t.game_id AND p.team_id = t.team_id)",
        "Partidos sin jugada a jugada": f"SELECT COUNT(*) FROM silver.game t WHERE {t} AND t.status_group = 4 AND NOT EXISTS "
                                        "(SELECT 1 FROM silver.pbp_event e WHERE e.game_id = t.game_id)",
        "Equipo y partido sin estadísticas de equipo": f"SELECT COUNT(*) FROM team_game t WHERE {t} AND {anchor} IS NULL",
        "Hoja de equipo con 0 tiros (vacía, guardada como 0)": f"SELECT COUNT(*) FROM team_game t WHERE {t} AND {anchor} = 0",
        "Sin dato: días de descanso": f"SELECT COUNT(*) FROM team_game t WHERE {t} AND rest_days IS NULL",
        "Períodos + prórroga distinto del marcador final (partidos)":
            "SELECT COUNT(*) FROM silver.game t JOIN (SELECT game_id, SUM(home) h, SUM(away) a FROM silver.game_period "
            "WHERE period_key <> 'so' GROUP BY game_id) s USING (game_id) LEFT JOIN (SELECT game_id, home sh, away sa "
            f"FROM silver.game_period WHERE period_key = 'so') o USING (game_id) WHERE {t} AND t.status_group = 4 AND "
            "(t.home_score <> s.h + (COALESCE(o.sh, 0) > COALESCE(o.sa, 0)) OR t.away_score <> s.a + (COALESCE(o.sa, 0) > COALESCE(o.sh, 0)))",
        "Prórroga marcada sin empate en el tiempo reglamentario (partidos)":
            f"SELECT COUNT(DISTINCT game_id) FROM team_game t WHERE {t} AND went_ot = 1 AND {reg} <> {opp_reg}",
        "Prórrogas guardadas distintas de las jugadas según el jugada a jugada (partidos)":
            "SELECT COUNT(*) FROM silver.game t JOIN (SELECT game_id, MAX(CAST(period AS INTEGER)) last FROM silver.pbp_event "
            f"GROUP BY game_id) e USING (game_id) WHERE {t} AND t.status_group = 4 AND "
            f"MAX(e.last - {int(cfg.regulation_periods)} - COALESCE(t.went_so, 0), 0) <> COALESCE(t.ot_periods, 0)",
    }
    if nba:
        q["Minutos de los jugadores distintos de 5 × la duración del partido"] = (
            "SELECT COUNT(*) FROM (SELECT game_id, team_id, SUM(seconds) s FROM player_game GROUP BY 1, 2) p "
            f"JOIN team_game t USING (game_id, team_id) WHERE {t} AND ABS(p.s - 60 * t.minutes) > {tolerance}")
        q["Jugadores sin minutos o con 0"] = f"SELECT COUNT(*) FROM player_game p WHERE {p} AND COALESCE(seconds, 0) = 0"
        for stat, label in NBA_STATS.items():
            q[f"Jugadores distintos del equipo: {label}"] = _players_differ(stat, f"t.{stat}", t)
        q["Pérdidas: los jugadores suman más que el equipo"] = _players_differ("tov", "t.tov", t, ">")
        q["Puntos de un jugador distintos de lo que dan sus tiros"] = f"SELECT COUNT(*) FROM player_game p WHERE {p} AND pts <> 2 * fgm + fg3m + ftm"
        q["Marcador distinto de lo que dan los tiros del equipo"] = f"SELECT COUNT(*) FROM team_game t WHERE {t} AND pts <> 2 * fgm + fg3m + ftm"
        q["Sin dato: ritmo (pace)"] = f"SELECT COUNT(*) FROM team_game t WHERE {t} AND pace IS NULL"
        q["Jugadores sin posición"] = f"SELECT COUNT(*) FROM player_game p WHERE {p} AND position_group IS NULL"
    else:
        team = {stat: f"t.goals_final - {_SO_WIN}" if stat == "goals" else f"t.{stat}" for stat in NHL_STATS}
        for stat, label in NHL_STATS.items():
            q[f"Jugadores (nulo = 0) distintos del equipo: {label}"] = _players_differ(stat, team[stat], t)
        for stat in NHL_GOALIE:
            q[f"Jugadores + portero distintos del equipo: {NHL_STATS[stat]}"] = _players_differ(
                stat, team[stat], t, plus=f"COALESCE(t.goalie_{stat}, 0)")
        for stat in NHL_GOALIE:
            q[f"Del portero según el jugada a jugada: {NHL_STATS[stat]}"] = f"SELECT SUM(goalie_{stat}) FROM team_game t WHERE {t}"
        q["Minutos de penalización: los jugadores suman más que el equipo"] = _players_differ("pim", "t.pim", t, ">")
        q["Paradas + goles en contra distinto de tiros en contra"] = (
            f"SELECT COUNT(*) FROM team_game t WHERE {t} AND saves + opp_goals_final - {_SO_LOSS} <> shots_against")
        q["Tiros a puerta menores que los goles"] = f"SELECT COUNT(*) FROM team_game t WHERE {t} AND sog < goals_final - {_SO_WIN}"
        q["Equipos con un número de patinadores distinto de 18"] = (
            f"SELECT COUNT(*) FROM (SELECT 1 FROM player_game p WHERE {p} AND COALESCE(is_goalie, 0) = 0 GROUP BY game_id, team_id HAVING COUNT(*) <> 18)")
        q["Tiempo en hielo de un jugador mayor que el partido"] = (
            f"SELECT COUNT(*) FROM player_game p JOIN team_game t USING (game_id, team_id) WHERE {t} AND p.toi_s > 3600 + {tolerance} + "
            "(CASE WHEN t.went_ot = 1 THEN (CASE WHEN t.is_playoffs = 1 THEN 1200 * MAX(COALESCE(t.ot_periods, 1), 1) ELSE 300 END) ELSE 0 END)")
        q["Intentos de tiro: media por equipo y partido"] = f"SELECT ROUND(AVG(shot_attempts), 1) FROM team_game t WHERE {t}"
        q["Sin dato: intentos de tiro"] = f"SELECT COUNT(*) FROM team_game t WHERE {t} AND shot_attempts IS NULL"
        q["Columna antigua attempts (cuenta dos veces los bloqueados): media"] = (
            f"SELECT ROUND(AVG(attempts), 1) FROM team_game t WHERE {t}")
        q["Patinadores con tiros a puerta en 0 (la fuente omite el 0)"] = (
            f"SELECT COUNT(*) FROM player_game p WHERE {p} AND COALESCE(is_goalie, 0) = 0 AND sog = 0")
        q["Patinadores sin dato de tiros a puerta"] = f"SELECT COUNT(*) FROM player_game p WHERE {p} AND COALESCE(is_goalie, 0) = 0 AND sog IS NULL"
        q["Porteros con goles, asistencias, tiros o pérdidas en su hoja"] = (
            f"SELECT COUNT(*) FROM player_game p WHERE {p} AND is_goalie = 1 AND "
            "(goals IS NOT NULL OR assists IS NOT NULL OR sog IS NOT NULL OR giveaways IS NOT NULL)")
    marks = f"FROM data_check d JOIN team_game t USING (game_id, team_id) WHERE {t}"
    q["Marcas en data_check: todas"] = f"SELECT COUNT(*) {marks}"
    for check, label in CHECKS.items():
        q[f"Marcas en data_check: {label}"] = f"SELECT COUNT(*) {marks} AND d.\"check\" = '{check}'"
    q["Marcas que excluyen una estadística"] = f"SELECT COUNT(*) {marks} AND d.excluded = 1"
    q["Descuadres de jugadores con el culpable señalado (a los demás no se les quita nada)"] = (
        f"SELECT COUNT(*) {marks} AND d.\"check\" IN ('players_sum', 'players_above_team') AND d.excluded = 0")
    q["Partidos y equipo con alguna estadística de jugadores excluida"] = (
        f"SELECT COUNT(*) FROM (SELECT DISTINCT d.game_id, d.team_id {marks} AND d.excluded = 1 AND d.stat <> 'periods')")
    q["Filas de jugador con alguna marca"] = f"SELECT COUNT(*) FROM player_game p WHERE {p} AND quality_flags IS NOT NULL"
    kept = f"SELECT COUNT(*) FROM excluded_value e JOIN team_game t USING (game_id, team_id) WHERE {t}"
    q["Casillas de jugador excluidas (el valor original queda en excluded_value)"] = f"{kept} AND e.player_id IS NOT NULL"
    q["Casillas de equipo excluidas (períodos)"] = f"{kept} AND e.player_id IS NULL"
    return q


def _general(cfg) -> Dict[str, str]:
    score = cfg.raw["compare"]["score_final"][0]
    window = float(cfg.odds.get("closing_window_minutes", 15))
    last_games = int(cfg.raw.get("data", {}).get("last_games", 40))
    competitions = ", ".join(str(c) for c in cfg.competition_ids)
    official = ", ".join(str(k) for k, v in cfg.stage_types.items() if v in cfg.model_types) or "NULL"
    per_team = f"(SELECT COUNT(*) n FROM team_game WHERE in_model = 1 AND {score} IS NOT NULL GROUP BY team_id)"
    missing = ("SELECT COUNT(*) FROM silver.schedule_game s WHERE s.status_group = 4 AND s.competition_id IN ({c}) AND s.stage_num {op} ({o}) "
               "AND NOT EXISTS (SELECT 1 FROM silver.game g WHERE g.game_id = s.game_id)")
    before = "o.fetched_at < o.start_utc"
    q = {
        "Partidos descargados": "SELECT COUNT(DISTINCT game_id) FROM bronze.raw_payload WHERE endpoint = 'game' AND status_code = 200",
        "Partidos terminados descargados más de una vez":
            "SELECT COUNT(*) FROM (SELECT game_id FROM bronze.raw_payload WHERE endpoint = 'game' AND status_code = 200 "
            "AND json_extract(raw_json, '$.game.statusGroup') = 4 GROUP BY game_id HAVING COUNT(*) > 1)",
        "Partidos oficiales terminados del calendario que no están guardados": missing.format(c=competitions, op="IN", o=official),
        "Partidos de pretemporada terminados del calendario que no están guardados": missing.format(c=competitions, op="NOT IN", o=official),
        "Partidos oficiales por equipo: mínimo": f"SELECT MIN(n) FROM {per_team}",
        "Partidos oficiales por equipo: máximo": f"SELECT MAX(n) FROM {per_team}",
    }
    # partidos previos de cada equipo en cada partido (sin mirar adelante) y, por partido, el menor de los dos
    prior = ("(SELECT game_id, MIN(prior) m FROM (SELECT game_id, ROW_NUMBER() OVER (PARTITION BY team_id ORDER BY start_utc, game_id) - 1 prior "
             f"FROM team_game WHERE in_model = 1 AND {score} IS NOT NULL) GROUP BY game_id)")
    for n in sorted({15, 20, last_games}):
        q[f"Equipos con {n} o más partidos oficiales"] = f"SELECT COUNT(*) FROM {per_team} WHERE n >= {n}"
    for n in sorted({15, 20, last_games}):
        q[f"Partidos oficiales con los dos equipos en {n} o más partidos previos"] = f"SELECT COUNT(*) FROM {prior} WHERE m >= {n}"
    q.update({
        "Cuotas guardadas (filas)": "SELECT COUNT(*) FROM odds.odds_snapshot",
        "Partidos con alguna cuota guardada": "SELECT COUNT(DISTINCT game_id) FROM odds.odds_snapshot",
        "Consultas de cuotas distintas (hora)": "SELECT COUNT(DISTINCT fetched_at) FROM odds.odds_snapshot",
        "Cuotas sin casa, mercado, período, lado u hora":
            "SELECT COUNT(*) FROM odds.odds_snapshot WHERE house IS NULL OR family IS NULL OR scope IS NULL OR side IS NULL OR fetched_at IS NULL",
        "Cuotas sin línea en un mercado que la lleva":
            "SELECT COUNT(*) FROM odds.odds_snapshot WHERE line IS NULL AND family NOT IN ('moneyline', 'match_3way')",
        "Cuotas de 1 o menos": "SELECT COUNT(*) FROM odds.odds_snapshot WHERE odds <= 1",
        "Cuotas tomadas con el partido ya empezado": "SELECT COUNT(*) FROM odds.odds_snapshot o WHERE o.fetched_at >= o.start_utc",
        "Cuotas iguales a la consulta anterior (mismo mercado, línea y precio)":
            "SELECT COUNT(*) FROM (SELECT odds, LAG(odds) OVER (PARTITION BY game_id, house, family, scope, side, line, participant "
            "ORDER BY fetched_at) prev FROM odds.odds_snapshot) WHERE odds = prev",
        "Partidos oficiales terminados con alguna cuota previa guardada":
            f"SELECT COUNT(DISTINCT o.game_id) FROM odds.odds_snapshot o JOIN team_game t USING (game_id) WHERE t.in_model = 1 AND {before}",
        f"Partidos oficiales terminados con cuota a {window:g} minutos o menos del inicio (cierre)":
            f"SELECT COUNT(DISTINCT o.game_id) FROM odds.odds_snapshot o JOIN team_game t USING (game_id) WHERE t.in_model = 1 AND {before} "
            f"AND (julianday(o.start_utc) - julianday(o.fetched_at)) * 1440 <= {window}",
    })
    return q


def measure(folder, sport: str) -> Dict[str, Dict[str, object]]:
    """Grupo → control → cuántos casos hay en las bases de ese deporte en esa carpeta."""
    cfg = load_sport(sport)
    base = Path(folder) / sport
    con = sqlite3.connect(f"file:{(base / 'gold.db').resolve().as_posix()}?mode=ro", uri=True)
    out: Dict[str, Dict[str, object]] = {}
    try:
        for name in ATTACHED:
            if (base / f"{name}.db").exists():
                con.execute(f"ATTACH DATABASE 'file:{(base / f'{name}.db').resolve().as_posix()}?mode=ro' AS {name}")
        marked = con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'data_check'").fetchone() is not None
        for group, queries in ((OFFICIAL, _scoped(cfg, True, marked)), (OTHER, _scoped(cfg, False, marked)), (GENERAL, _general(cfg))):
            out[group] = {}
            for label, sql in queries.items():
                try:
                    out[group][label] = con.execute(sql).fetchone()[0]
                except sqlite3.OperationalError as exc:
                    if not str(exc).startswith(("no such table", "no such column")):
                        raise
                    out[group][label] = ABSENT
    finally:
        con.close()
    return out


def _show(value) -> str:
    if value is None:
        return "—"
    return f"{value:g}" if isinstance(value, float) else str(value)


def table(after: Dict[str, object], before: Optional[Dict[str, object]] = None) -> str:
    if before is None:
        return "\n".join(["| Control | Casos |", "|---|---|", *(f"| {k} | {_show(v)} |" for k, v in after.items())])
    return "\n".join(["| Control | Antes | Después |", "|---|---|---|",
                      *(f"| {k} | {_show(before.get(k, ABSENT))} | {_show(v)} |" for k, v in after.items())])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Calidad de los datos NBA y NHL guardados (solo lectura)")
    ap.add_argument("--data", default="data", help="carpeta con <deporte>/gold.db")
    ap.add_argument("--before", help="otra carpeta, para comparar")
    ap.add_argument("--sport", nargs="+", choices=SPORTS, default=list(SPORTS))
    a = ap.parse_args(argv)
    for folder in filter(None, (a.data, a.before)):
        for sport in a.sport:
            if not (Path(folder) / sport / "gold.db").exists():
                print(f"No hay base en {Path(folder) / sport}")
                return 1
    for sport in a.sport:
        after, before = measure(a.data, sport), measure(a.before, sport) if a.before else None
        print(f"## {sport.upper()}\n")
        for group, values in after.items():
            print(f"### {group}\n\n{table(values, before[group] if before else None)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
