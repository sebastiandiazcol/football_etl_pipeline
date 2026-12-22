# transform/data_checks.py
"""Controles por partido: qué no cuadra entre el total, las mitades, los jugadores y los eventos.

Aquí solo se compara. `silver_to_gold` deja nulo lo que no cuadra y guarda la marca en `data_check`.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

# Conteos con total y mitades en fact_team_match
BASE_KEYS = ('shots_on_target', 'shots_off_target', 'shots_blocked', 'shots_inside_box', 'big_chances', 'woodwork',
             'corners', 'fouls', 'yellow_cards', 'red_cards', 'passes_completed', 'passes_total', 'total_shots')

# Estadística del jugador → columna del equipo con la que debe sumar igual
PLAYER_SUMS = {'total_shots': 'total_shots_for', 'shots_on_target': 'shots_on_target_for',
               'fouls_committed': 'fouls_for', 'goals': 'goals_for'}

SHOT_KEY = ('team_id', 'player_id', 'minute', 'added_time', 'xg', 'outcome', 'position_x', 'position_y')
# Con la adición: un mismo jugador puede marcar a los 90+2 y a los 90+5 (partido 4741996)
EVENT_KEY = ('type_id', 'sub_type', 'minute', 'added_time', 'team_id', 'player_id')


def halves_mismatches(team_stats: Dict) -> List[str]:
    """Estadísticas donde se conocen el total y las dos mitades, y 1T + 2T no da el total."""
    out = []
    for key in BASE_KEYS:
        total, first, second = (team_stats.get(f'{key}{part}_for') for part in ('', '_ht', '_2h'))
        if None not in (total, first, second) and first + second != total:
            out.append(key)
    return out


def player_sum_mismatches(players: Sequence[Dict], team_row: Dict, own_goals_for: int) -> List[str]:
    """Estadísticas donde los jugadores no suman lo del equipo. Los autogoles a favor no son de ningún jugador propio.
    Si alguno jugó sin lista de estadísticas la suma está incompleta y no se compara nada."""
    if not players or any(p['minutes_played'] is None or p['stats_source'] == 'shotmap' for p in players):
        return []
    out = []
    for stat, team_col in PLAYER_SUMS.items():
        team, values = team_row.get(team_col), [p[stat] for p in players]
        if team is None or None in values:
            continue
        if sum(values) + (own_goals_for if stat == 'goals' else 0) != team:
            out.append(stat)
    return out


def minutes_problems(players: Sequence[Dict], extra_time: bool) -> List[int]:
    """Jugadores con minutos negativos o por encima de 90 (120 con prórroga)."""
    limit = 120 if extra_time else 90
    return [p['player_id'] for p in players
            if p['minutes_played'] is not None and not 0 <= p['minutes_played'] <= limit]


def goals_at_90(goals: Sequence[Dict], final: Dict[int, Optional[float]]) -> Optional[Dict[int, int]]:
    """Goles de cada equipo hasta el 90 según los eventos. None si algún gol no trae minuto o si los eventos no explican
    el marcador final (`final`, prórroga incluida): con goles de menos no se puede afirmar nada."""
    if any(g['minute'] is None for g in goals):
        return None

    def count(limit: float) -> Dict[int, int]:
        return {team: sum(1 for g in goals if g['team_id'] == team and g['minute'] <= limit) for team in final}

    return count(90) if count(float('inf')) == final else None


def _repeated(rows: Sequence[Dict], key: Tuple[str, ...]) -> List[int]:
    """Índices de las filas iguales a una anterior. Sin jugador o sin minuto no se sabe si es la misma: no se marca."""
    seen, out = set(), []
    for i, row in enumerate(rows):
        if row.get('player_id') is None or row.get('minute') is None:
            continue
        identity = tuple(row.get(field) for field in key)
        if identity in seen:
            out.append(i)
        seen.add(identity)
    return out


def duplicate_shots(shots: Sequence[Dict]) -> List[int]:
    return _repeated(shots, SHOT_KEY)


def duplicate_events(events: Sequence[Dict]) -> List[int]:
    return _repeated(events, EVENT_KEY)
