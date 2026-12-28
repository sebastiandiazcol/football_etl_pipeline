"""Liga de hockey inventada con la forma de Gold (`team_game` y `player_game`), para probar la conexión del motor de
patinadores sin datos reales. 16 equipos; cada uno con 6 delanteros, 3 defensas y 1 portero; todos contra todos por
jornadas. Los totales del equipo son la suma de sus jugadores, como en la API.

Jugadores con historia propia, todos del equipo local (`HOME`):
- `RETURNED`: faltó 4 partidos seguidos y volvió hace 6 (el dossier de hoy cuenta solo desde su vuelta);
- `ROLE`: pasó a salir de inicio en sus últimos 5 partidos (el dossier de hoy cuenta solo esos 5);
- `TRADED`: jugó sus primeros 6 partidos con `OTHER` y después con el local.
"""
from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd

TEAMS = 16
HOME, AWAY, OTHER = 1, 2, 3
RETURNED, ROLE, TRADED = 105, 104, 9001
GOALIE_HOME = 109
START = datetime(2026, 10, 10)
# tasa por minuto de cada posición: tiros a puerta, goles, asistencias, bloqueos, golpes, robos
RATES = {"Forward": dict(sog=0.16, goals=0.018, assists=0.028, blocks=0.03, hits=0.07, takeaways=0.025),
         "Defenseman": dict(sog=0.08, goals=0.005, assists=0.022, blocks=0.085, hits=0.07, takeaways=0.02)}
COUNTS = ("sog", "goals", "assists", "blocks", "hits", "takeaways")


def _pairs(day: int):
    """Jornada `day`: 8 partidos (local, visitante) con los 16 equipos, por el método del círculo."""
    rest = list(range(2, TEAMS + 1))
    shift = day % len(rest)
    ring = [1] + rest[shift:] + rest[:shift]
    for i in range(TEAMS // 2):
        a, b = ring[i], ring[TEAMS - 1 - i]
        yield (a, b) if (day + i) % 2 == 0 else (b, a)


def gold_league(days: int = 24, seed: int = 7):
    """(team_game, player_game) con `days` partidos por equipo."""
    rng = np.random.default_rng(seed)
    roster = {}
    for team in range(1, TEAMS + 1):
        for j in range(10):
            pos = "Forward" if j < 6 else "Defenseman" if j < 9 else "Goalie"
            roster[team * 100 + j] = _player(rng, team, pos, started=int(j in (0, 1, 2, 6, 7, 9)))
    roster[TRADED] = _player(rng, OTHER, "Forward", started=0)
    team_rows, player_rows, played = [], [], {t: 0 for t in range(1, TEAMS + 1)}
    game_id = 7000
    for day in range(days):
        for k, (home, away) in enumerate(_pairs(day)):
            when = START + timedelta(days=day, hours=k)
            totals = {}
            for team in (home, away):
                nth = played[team]
                played[team] += 1
                totals[team] = {c: 0.0 for c in COUNTS}
                for pid, p in roster.items():
                    if pid == TRADED:
                        if team != (OTHER if day < 6 else HOME):
                            continue
                    elif p["team"] != team:
                        continue
                    if pid == RETURNED and 14 <= nth <= 17:
                        continue
                    started = int(nth >= days - 5) if pid == ROLE else p["started"]
                    row = dict(game_id=game_id, team_id=team, player_id=pid, name=f"Jugador {pid}", start_utc=when,
                               in_model=1, started=started, position=p["position"], is_goalie=int(p["position"] == "Goalie"))
                    if p["position"] == "Goalie":
                        row.update(toi_s=3600.0, goals=0.0, assists=0.0)
                    else:
                        minutes = max(4.0, rng.normal(p["minutes"], 1.5))
                        row["toi_s"] = minutes * 60.0
                        for c in COUNTS:
                            row[c] = float(rng.poisson(p["rates"][c] * minutes))
                            totals[team][c] += row[c]
                        row["points"] = row["goals"] + row["assists"]
                    player_rows.append(row)
            tie = totals[home]["goals"] == totals[away]["goals"]
            extra = {home: 0, away: 0}
            if tie:
                extra[home if rng.random() < 0.5 else away] = 1
            for team, rival in ((home, away), (away, home)):
                t = totals[team]
                team_rows.append(dict(
                    game_id=game_id, team_id=team, opp_id=rival, is_home=int(team == home), start_utc=when, in_model=1,
                    season_num=118, goals_reg=t["goals"], opp_goals_reg=totals[rival]["goals"],
                    goals_final=t["goals"] + extra[team], opp_goals_final=totals[rival]["goals"] + extra[rival],
                    went_ot=int(tie), went_so=0, sog=t["sog"], shots_against=totals[rival]["sog"], blocks=t["blocks"],
                    hits=t["hits"], takeaways=t["takeaways"], pp_opps=float(rng.integers(2, 5)), pp_goals=0.0, save_pct=0.9))
            game_id += 1
    return pd.DataFrame(team_rows), pd.DataFrame(player_rows)


def _player(rng, team: int, position: str, started: int) -> dict:
    if position == "Goalie":
        return dict(team=team, position=position, started=started, minutes=60.0, rates={})
    attack = rng.normal(0.0, 0.3)                       # quien tira más también marca y asiste más
    rates = {c: base * float(np.exp(rng.normal(0.0, 0.25) + (attack if c in ("sog", "goals", "assists") else 0.0)))
             for c, base in RATES[position].items()}
    minutes = float(rng.uniform(13, 19) if position == "Forward" else rng.uniform(17, 23))
    return dict(team=team, position=position, started=started, minutes=minutes, rates=rates)


def view(tg: pd.DataFrame, home: int = HOME, away: int = AWAY) -> dict:
    """El partido que se analiza: empieza al día siguiente del último guardado."""
    start = pd.Timestamp(pd.to_datetime(tg["start_utc"]).max() + timedelta(days=1), tz="UTC")
    return {"game_id": 9999, "home": {"id": home, "name": f"Equipo {home}"}, "away": {"id": away, "name": f"Equipo {away}"},
            "start_utc": start, "start_local": str(start.tz_convert("America/Bogota"))[:19], "venue": "Arena",
            "game_type": "regular", "injuries": []}


def market(family: str, participant: str, side: str, line: float, fair: float = 0.5, odds: float = 1.9) -> dict:
    return dict(family=family, participant=participant, scope="game", includes_ot=True, includes_so=False, side=side,
                line=line, fair=fair, best_odds=odds, best_house="Rushbet", is_main=True)


def house_lines(plist: list, goal: bool = False) -> SimpleNamespace:
    """Cuotas como las de la casa: por jugador, tiros a puerta (más de la línea más cercana a su proyección de hoy) y
    «al menos 1 punto» y «al menos 1 asistencia»; con `goal`, también «anotará»."""
    rows = []
    for p in plist:
        sog = (p["stats"].get("sog") or {}).get("proj")
        if sog is not None:
            rows.append(market("player_sog", p["name"], "over", float(np.floor(sog)) + 0.5))
        if (p["stats"].get("points") or {}).get("proj") is not None:
            rows.append(market("player_points_1plus", p["name"], "yes", 1.0))
        if sog is not None and (p["stats"].get("assists") or {}).get("proj") is not None:     # a un portero no se le ofrece
            rows += [market("player_assists_1plus", p["name"], "yes", 1.0, 0.4, 2.3), market("player_assists_1plus", p["name"], "no", 1.0, 0.6, 1.53)]
        if goal and (p["stats"].get("goals") or {}).get("proj") is not None:
            rows.append(market("player_goal", p["name"], "yes", 1.0))
    return SimpleNamespace(status="ok", markets=pd.DataFrame(rows), fetched_at=None, by_house=pd.DataFrame(),
                           reference=pd.DataFrame())


def today(cfg, tg: pd.DataFrame, pg: pd.DataFrame, home: int = HOME, away: int = AWAY, goal: bool = False):
    """Lo que arma hoy el dossier antes de cualquier puente: (lista de jugadores, filas de `player_props`).
    Cada fila lleva su `player_id`, como las deja el enganche común de jugadores."""
    from sports.dossier import player_props, players

    plist = [{**p, "is_home": is_home} for team, is_home in ((home, True), (away, False))
             for p in players(cfg, pg, tg, team, f"Equipo {team}")]
    names = {p["name"]: SimpleNamespace(player_id=p["player_id"], ok=True) for p in plist}
    ids = {p["name"]: p["player_id"] for p in plist}
    rows = player_props(cfg, house_lines(plist, goal), plist, pg, tg, names)
    return plist, [{**r, "player_id": ids[r["name"]]} for r in rows]
