# transform/silver_to_gold.py
# ETL Completo: Silver → Gold (Esquema estrella para Power BI + análisis de apuestas)
# Tablas Gold: dim_team, dim_player, dim_competition, dim_referee, dim_date, dim_team_strength,
#              fact_team_match, fact_player_match, fact_shot, fact_event, meta_info

import functools
import hashlib
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import pandas as pd
from sqlalchemy.orm import Session
from sqlalchemy import text

from db.models.silver_models import (
    MatchSilver, MatchStatSilver, MatchShotSilver,
    MatchLineupSilver, MatchEventSilver
)
from db.models.gold_models import (
    DimTeam, DimPlayer, DimCompetition, DimReferee, DimDate,
    FactTeamMatch, FactPlayerMatch, FactShot, FactEvent, DataCheck
)
from db.database import GOLD_WRITE, engine_gold, engine_silver
from transform import data_checks
from utils.logger import setup_logger

logger = setup_logger("SilverToGold")

# ============================================================
# MAPEO DE NOMBRES DE ESTADÍSTICAS (API 365scores → claves Gold)
# ============================================================
STAT_MAP = {
    'Remates a Puerta':            'shots_on_target',
    'Remates Fuera':               'shots_off_target',
    'Remates bloqueados':          'shots_blocked',
    'Total Remates':               'total_shots',
    'Remates dentro del área':     'shots_inside_box',
    'Grandes chances':             'big_chances',
    'Pelotas al poste':            'woodwork',
    'Saques de Esquina':           'corners',
    'Faltas':                      'fouls',
    'Tarjetas Amarillas':          'yellow_cards',
    'Tarjetas Rojas':              'red_cards',
    'Posesión':                    'possession',
    'Pases completados':           'passes_completed',
    'Total de pases':              'passes_total',
    'Goles esperados':             'xg_stat',
    'Goles esperados recibidos':   'xga_stat',
}

# Claves que se escriben como columnas <key><periodo>_for / _against
COUNT_KEYS = [
    'shots_on_target', 'shots_off_target', 'shots_blocked', 'shots_inside_box',
    'big_chances', 'woodwork', 'corners', 'fouls', 'yellow_cards', 'red_cards',
    'passes_completed', 'passes_total',
]

PERIOD_MAP = {
    'Partido_Completo': '',      # sufijo vacío para FT
    'Primer_Tiempo':    '_ht',
    'Segundo_Tiempo':   '_2h',
}

# Resultados de tiro (minúsculas) que cuentan como gol / a puerta
GOAL_OUTCOMES = {'gol', 'goal'}
ON_TARGET_OUTCOMES = {'gol', 'goal', 'atajado', 'parada', 'saved'}


def ninety_minute_stats(team_stats: dict, missing: dict) -> Tuple[dict, dict]:
    """Partido con prórroga: el total de cada conteo pasa a ser primer tiempo + segundo tiempo (los 90 minutos). Si
    falta alguna mitad no se pueden separar los 90: el partido queda fuera de esas estadísticas (`stats_missing` = 1)."""
    out, miss = dict(team_stats), dict(missing)
    if miss.get('stats_missing_ht') or miss.get('stats_missing_2h'):
        miss['stats_missing'] = 1
        return out, miss
    for key in list(team_stats):
        for side in ('_for', '_against'):
            if not key.endswith(side) or '_ht_' in key or '_2h_' in key or key.startswith('possession'):
                continue
            base = key[: -len(side)]
            if f'{base}_ht{side}' not in team_stats and f'{base}_2h{side}' not in team_stats:
                continue
            ht, h2 = team_stats.get(f'{base}_ht{side}'), team_stats.get(f'{base}_2h{side}')
            if ht is not None and h2 is not None:
                out[key] = int(ht) + int(h2)
            elif team_stats[key] != 0:        # sin una mitad no se separan los 90: nulo (0 en 120' sí es 0 en 90')
                out[key] = None
    return out, miss


def fill_zero_halves(team_stats: dict) -> dict:
    """La API omite en las mitades lo que no ocurrió (p. ej. «Tarjetas Rojas»). Total 0 = 0 en cada mitad; si el total
    es mayor que 0 o no se conoce, la mitad ausente sigue nula."""
    out = dict(team_stats)
    for key, value in team_stats.items():
        for side in ('_for', '_against'):
            if value == 0 and key.endswith(side) and '_ht_' not in key and '_2h_' not in key:
                for half in ('_ht', '_2h'):
                    part = f'{key[: -len(side)]}{half}{side}'
                    if part in out and out[part] is None:
                        out[part] = 0
    return out


def _norm(s: Optional[str]) -> str:
    return (s or '').strip().lower()


def classify_event(event_type_id: Optional[int], event_type_name: Optional[str],
                   event_sub_type: Optional[str]) -> Dict[str, int]:
    """Clasifica un evento en gol / amarilla / roja / cambio."""
    name = _norm(event_type_name)
    sub = _norm(event_sub_type)
    is_goal = int((event_type_id == 1 or name == 'gol' or name == 'goal')
                  and 'anulado' not in sub and 'fallado' not in sub and 'missed' not in sub)
    is_sub = int(event_type_id == 1000 or 'substitution' in name or 'cambio' in name or 'sustituci' in name)
    is_second_yellow = 'segunda' in name or 'second yellow' in name
    is_red = int(event_type_id in (3, 4) or 'roja' in name or 'red' in name or is_second_yellow)
    is_yellow = int((event_type_id == 2 or 'amarilla' in name or 'yellow' in name) and not is_red)
    return {'is_goal': is_goal, 'is_yellow': is_yellow, 'is_red': is_red, 'is_sub': is_sub}


def _is_goal(e: MatchEventSilver) -> bool:
    return bool(classify_event(e.event_type_id, e.event_type_name, e.event_sub_type)['is_goal'])


def _null_team_stat(team: FactTeamMatch, rival: Optional[FactTeamMatch], stat: str):
    """Deja nula una estadística del equipo (total y mitades) en su fila y en la del rival, que la ve como «en contra»."""
    for part in ('', '_ht', '_2h'):
        setattr(team, f'{stat}{part}_for', None)
        if rival is not None:
            setattr(rival, f'{stat}{part}_against', None)


class SilverToGoldETL:
    def __init__(self, db_silver: Session, db_gold: Session):
        self.db_silver = db_silver
        self.db_gold = db_gold

    # ===========================================================
    # DIMENSIONES
    # ===========================================================
    def _upsert_dimensions(self, match_silver: MatchSilver):
        """Upsert dim_team, dim_player, dim_competition para un partido."""
        if match_silver.competition_id:
            from analysis.context import competition_tier

            comp = self.db_gold.query(DimCompetition).filter_by(
                competition_id=match_silver.competition_id
            ).first()
            if not comp:
                self.db_gold.add(DimCompetition(
                    competition_id=match_silver.competition_id,
                    competition_name=match_silver.competition_name,
                    tier=competition_tier(match_silver.competition_name),
                ))

        for team_id, team_name in [
            (match_silver.home_team_id, match_silver.home_team_name),
            (match_silver.away_team_id, match_silver.away_team_name),
        ]:
            if team_id:
                team = self.db_gold.query(DimTeam).filter_by(team_id=team_id).first()
                if not team:
                    self.db_gold.add(DimTeam(team_id=team_id, team_name=team_name))
                elif team_name and team.team_name != team_name:
                    team.team_name = team_name

        if match_silver.referee_name:
            ref_id = int(hashlib.md5(match_silver.referee_name.encode()).hexdigest()[:8], 16)
            if not self.db_gold.query(DimReferee).filter_by(referee_id=ref_id).first():
                self.db_gold.add(DimReferee(referee_id=ref_id, referee_name=match_silver.referee_name))

        match_id = match_silver.match_id
        player_dict = {}
        for l in self.db_silver.query(MatchLineupSilver).filter_by(match_id=match_id).all():
            if l.player_id:
                player_dict[l.player_id] = l.player_name
        for e in self.db_silver.query(MatchEventSilver).filter_by(match_id=match_id).all():
            if e.primary_player_id:
                player_dict[e.primary_player_id] = e.primary_player_name
            if e.secondary_player_id:
                player_dict[e.secondary_player_id] = e.secondary_player_name
        for s in self.db_silver.query(MatchShotSilver).filter_by(match_id=match_id).all():
            if s.player_id:
                player_dict[s.player_id] = s.player_name

        for p_id, p_name in player_dict.items():
            if not p_id or not p_name or p_name == 'Unknown':
                continue
            player = self.db_gold.query(DimPlayer).filter_by(player_id=p_id).first()
            if not player:
                self.db_gold.add(DimPlayer(player_id=p_id, player_name=p_name))
            elif player.player_name != p_name:
                player.player_name = p_name

        self.db_gold.commit()

    # ===========================================================
    # PROCESO PRINCIPAL: Partido Completo Silver → Gold
    # ===========================================================
    def process_match_to_gold(self, match_id: int):
        """Procesa un partido de Silver a Gold: facts de equipo, jugador, tiros y eventos, y controles de datos."""
        match_s = self.db_silver.query(MatchSilver).filter_by(match_id=match_id).first()
        if not match_s:
            logger.error(f"[{match_id}] No se encontró el partido en Silver.")
            return

        try:
            self._upsert_dimensions(match_s)

            for model in (FactTeamMatch, FactPlayerMatch, FactShot, FactEvent, DataCheck):
                self.db_gold.query(model).filter_by(match_id=match_id).delete()
            self.db_gold.commit()

            self._marks = {}
            if match_s.match_date is None:
                self._mark(0, 'sin_fecha')
            shots, events = self._shots_and_events(match_id)
            self._build_fact_team_match(match_s, shots, events)
            self._build_fact_player_match(match_s, shots, events)
            self._build_fact_shots(match_s, shots)
            self._build_fact_events(match_s, events)
            self._exclude_mismatches(match_s, events)
            self._save_marks(match_id)

            self.db_gold.commit()
            logger.info(f"[{match_id}] Migración a GOLD exitosa.")

        except Exception as e:
            self.db_gold.rollback()
            logger.error(f"Error migrando partido {match_id} a GOLD: {e}")
            import traceback
            logger.error(traceback.format_exc())

    # ===========================================================
    # CONTROLES DE DATOS: lo que no cuadra se marca y queda nulo
    # ===========================================================
    def _mark(self, team_id: Optional[int], check: str, stat: str = '', detail: str = ''):
        self._marks.setdefault((team_id or 0, check, stat), []).append(detail)

    def _save_marks(self, match_id: int):
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        for (team_id, check, stat), details in self._marks.items():
            self.db_gold.add(DataCheck(match_id=match_id, team_id=team_id, check=check, stat=stat,
                                       detail='; '.join(d for d in details if d) or None, created_at=now))

    def _shots_and_events(self, match_id: int) -> Tuple[List[MatchShotSilver], List[MatchEventSilver]]:
        """Tiros y eventos del partido sin los que la API repite (se queda el primero)."""
        shots = self.db_silver.query(MatchShotSilver).filter_by(match_id=match_id).order_by(MatchShotSilver.id).all()
        events = self.db_silver.query(MatchEventSilver).filter_by(match_id=match_id).order_by(MatchEventSilver.id).all()
        again = data_checks.duplicate_shots([{
            'team_id': s.team_id, 'player_id': s.player_id, 'minute': s.shot_minute, 'added_time': s.shot_added_time,
            'xg': s.xg, 'outcome': s.outcome_name, 'position_x': s.position_x, 'position_y': s.position_y} for s in shots])
        for i in again:
            self._mark(shots[i].team_id, 'tiro_repetido', detail=f'{shots[i].player_name}, minuto {shots[i].shot_minute:g}')
        shots = [s for i, s in enumerate(shots) if i not in again]
        again = data_checks.duplicate_events([{
            'type_id': e.event_type_id, 'sub_type': e.event_sub_type, 'minute': e.game_minute,
            'added_time': e.game_added_time, 'team_id': e.team_id, 'player_id': e.primary_player_id} for e in events])
        for i in again:
            self._mark(events[i].team_id, 'evento_repetido', detail=f'{events[i].event_type_name}, minuto {events[i].game_minute:g}')
        return shots, [e for i, e in enumerate(events) if i not in again]

    def _score_at_90(self, match_s: MatchSilver, events: List[MatchEventSilver]) -> Tuple[Optional[int], Optional[int]]:
        """Marcador a los 90 minutos; nulo lo que no se conoce. Con prórroga sale de la etapa «Fin de los 90 minutos», que
        a veces repite el marcador final: si los goles de los eventos dicen otra cosa, se marca y queda nulo."""
        home_id, away_id = match_s.home_team_id, match_s.away_team_id
        raw = (match_s.home_score_90, match_s.away_score_90) if match_s.extra_time else (match_s.home_score, match_s.away_score)
        home, away = (None if v is None else int(v) for v in raw)
        if home is None or away is None:
            self._mark(0, 'sin_marcador')
        elif match_s.extra_time:
            goals = [{'team_id': e.team_id, 'minute': e.game_minute} for e in events if _is_goal(e)]
            real = data_checks.goals_at_90(goals, {home_id: match_s.home_score, away_id: match_s.away_score})
            if real is not None and real != {home_id: home, away_id: away}:
                self._mark(0, 'mitades', 'goals', f'marcador a los 90: {home}-{away}; goles hasta el 90: {real[home_id]}-{real[away_id]}')
                return None, None
        return home, away

    def _exclude_mismatches(self, match_s: MatchSilver, events: List[MatchEventSilver]):
        """Compara el total con las mitades y con los jugadores. Lo que no cuadra queda nulo (solo esa estadística de ese
        partido, en las dos filas) y se marca. Con prórroga no se compara: el total ya es 1T + 2T y los jugadores suman
        120 minutos."""
        self.db_gold.flush()
        extra = bool(match_s.extra_time)
        teams = {t.team_id: t for t in self.db_gold.query(FactTeamMatch).filter_by(match_id=match_s.match_id)}
        squads: Dict[int, List[FactPlayerMatch]] = {}
        for p in self.db_gold.query(FactPlayerMatch).filter_by(match_id=match_s.match_id):
            squads.setdefault(p.team_id, []).append(p)

        for team_id, team in teams.items():
            rival, squad = teams.get(team.opponent_id), squads.get(team_id, [])
            players = [{'player_id': p.player_id, 'minutes_played': p.minutes_played, 'stats_source': p.stats_source,
                        **{stat: getattr(p, stat) for stat in data_checks.PLAYER_SUMS}} for p in squad]
            if not extra:
                self._check_halves(team, rival)
                self._check_player_sums(team, rival, squad, players, events)
            wrong = set(data_checks.minutes_problems(players, extra))
            for p in squad:
                if p.player_id in wrong:
                    self._mark(team_id, 'minutos', detail=f'jugador {p.player_id}: {p.minutes_played}')
                    p.minutes_played = None

    def _check_halves(self, team: FactTeamMatch, rival: Optional[FactTeamMatch]):
        if team.stats_missing_ht or team.stats_missing_2h:      # mitad vacía = la API no la trajo, no es un descuadre
            return
        stats = {c.key: getattr(team, c.key) for c in FactTeamMatch.__table__.columns}
        for stat in data_checks.halves_mismatches(stats):
            self._mark(team.team_id, 'mitades', stat,
                       f"total {stats[f'{stat}_for']}, 1T {stats[f'{stat}_ht_for']}, 2T {stats[f'{stat}_2h_for']}")
            _null_team_stat(team, rival, stat)

    def _check_player_sums(self, team: FactTeamMatch, rival: Optional[FactTeamMatch], squad: List[FactPlayerMatch],
                           players: List[dict], events: List[MatchEventSilver]):
        own_goals = sum(1 for e in events if e.team_id == team.team_id and _is_goal(e) and 'en contra' in _norm(e.event_sub_type))
        team_row = {col: getattr(team, col) for col in data_checks.PLAYER_SUMS.values()
                    if col == 'goals_for' or not team.stats_missing}
        for stat in data_checks.player_sum_mismatches(players, team_row, own_goals):
            team_col = data_checks.PLAYER_SUMS[stat]
            self._mark(team.team_id, 'jugadores', stat,
                       f'jugadores {sum(p[stat] for p in players)}, equipo {team_row[team_col]}'
                       + (f', autogoles a favor {own_goals}' if stat == 'goals' and own_goals else ''))
            for p in squad:
                setattr(p, stat, None)
            if stat != 'goals':                                 # el marcador no se pone en duda por la planilla
                _null_team_stat(team, rival, team_col[: -len('_for')])

    # ===========================================================
    # FACT_TEAM_MATCH: Construir las 2 filas por partido
    # ===========================================================
    def _build_fact_team_match(self, match_s: MatchSilver, shots: List[MatchShotSilver], events: List[MatchEventSilver]):
        match_id = match_s.match_id
        home_id, away_id = match_s.home_team_id, match_s.away_team_id
        extra = bool(match_s.extra_time)
        home_score, away_score = self._score_at_90(match_s, events)     # sin marcador: goles y apuestas quedan nulos
        date_key = int(match_s.match_date.strftime('%Y%m%d')) if match_s.match_date else None

        referee_id = None
        if match_s.referee_name:
            referee_id = int(hashlib.md5(match_s.referee_name.encode()).hexdigest()[:8], 16)

        stats_dict, present = self._get_pivoted_stats(match_id)

        xg = self._xg_by_team(stats_dict, shots, home_id, away_id, ninety_only=extra)
        goals = self._goals_until_90(events, {home_id: home_score, away_id: away_score})
        home_ht, away_ht = self._half_time_goals(match_s, goals, home_score, away_score)
        ht_known = home_ht is not None and away_ht is not None
        first_goal_info = self._first_goal_info(goals)
        reds = self._first_red_minutes(events, home_id, away_id)

        base = {
            'match_id': match_id,
            'date_key': date_key,
            'competition_id': match_s.competition_id,
            'referee_id': referee_id,
            'season_num': match_s.season_num,
        }

        for team_id, opp_id, is_home, gf, ga in (
            (home_id, away_id, 1, home_score, away_score),
            (away_id, home_id, 0, away_score, home_score),
        ):
            ht_for, ht_against = (home_ht, away_ht) if is_home else (away_ht, home_ht)
            known = gf is not None and ga is not None
            if ht_known:
                total_ht = ht_for + ht_against
                if known:
                    goals_2h_for, goals_2h_against = gf - ht_for, ga - ht_against
                    total_2h = goals_2h_for + goals_2h_against
                else:
                    goals_2h_for = goals_2h_against = total_2h = None
            else:
                ht_for = ht_against = goals_2h_for = goals_2h_against = total_ht = total_2h = None

            team_stats = fill_zero_halves(self._stats_for_team(stats_dict, team_id, opp_id))
            missing = self._period_stats_missing(team_stats, present, team_id)
            if extra:
                team_stats, missing = ninety_minute_stats(team_stats, missing)
            xg_for, xg_against = xg['values'].get(team_id), xg['values'].get(opp_id)

            row = FactTeamMatch(
                **base,
                team_id=team_id,
                opponent_id=opp_id,
                is_home=is_home,
                goals_for=gf,
                goals_against=ga,
                total_goals=gf + ga if known else None,
                goals_ht_for=ht_for,
                goals_ht_against=ht_against,
                total_goals_ht=total_ht,
                ht_available=int(ht_known),
                goals_2h_for=goals_2h_for,
                goals_2h_against=goals_2h_against,
                total_goals_2h=total_2h,
                **team_stats,
                **missing,
                extra_time=int(extra),
                xg_for=xg_for,
                xg_against=xg_against,
                xg_source=xg['source'],
                overperformance=round(gf - xg_for, 2) if xg_for is not None and gf is not None else None,
                first_red_for_minute=reds.get(team_id),
                first_red_against_minute=reds.get(opp_id),
                **self._betting_flags(gf, ga, ht_for, ht_against, ht_known),
                **self._first_goal_flags(first_goal_info, team_id),
            )
            self.db_gold.add(row)

    # ===========================================================
    # PIVOTAR STATS: De filas (EAV) a columnas planas
    # ===========================================================
    def _get_pivoted_stats(self, match_id: int) -> Tuple[dict, set]:
        """
        Devuelve (result, present):
          result[(team_id, period_suffix, stat_key)] = value
          present = {(team_id, period_suffix)} con al menos una fila de stats
        """
        result, present = {}, set()
        stats = self.db_silver.query(MatchStatSilver).filter_by(match_id=match_id).all()
        for s in stats:
            period_suffix = PERIOD_MAP.get(s.period, '')
            present.add((s.team_id, period_suffix))
            stat_key = STAT_MAP.get(s.stat_name)
            if not stat_key:
                continue
            if s.value_numeric is None:      # la API no dio un número: sin dato, no 0
                continue
            result[(s.team_id, period_suffix, stat_key)] = float(s.value_numeric)
        return result, present

    def _stats_for_team(self, stats_dict: dict, team_id: int, opponent_id: int) -> dict:
        """Columnas de stats (for/against) en los 3 períodos, con remates totales directos. Lo que la API no trae queda
        en None: un 0 solo sale de un 0 de la API."""
        def val(tid, suffix, key, cast=int):
            v = stats_dict.get((tid, suffix, key))
            return None if v is None else cast(v)

        out = {}
        for period_suffix in ['', '_ht', '_2h']:
            for stat_key in COUNT_KEYS:
                out[f'{stat_key}{period_suffix}_for'] = val(team_id, period_suffix, stat_key)
                out[f'{stat_key}{period_suffix}_against'] = val(opponent_id, period_suffix, stat_key)
            out[f'possession{period_suffix}_for'] = val(team_id, period_suffix, 'possession', float)

            for side, tid in (('for', team_id), ('against', opponent_id)):
                direct = stats_dict.get((tid, period_suffix, 'total_shots'))
                if direct is not None:
                    out[f'total_shots{period_suffix}_{side}'] = int(direct)
                else:
                    parts = [out[f'{k}{period_suffix}_{side}'] for k in ('shots_on_target', 'shots_off_target', 'shots_blocked')]
                    out[f'total_shots{period_suffix}_{side}'] = None if None in parts else sum(parts)
        out['total_shots_source'] = ('stats' if (team_id, '', 'total_shots') in stats_dict
                                     else 'sum' if out['total_shots_for'] is not None else None)
        return out

    def _period_stats_missing(self, team_stats: dict, present: set, team_id: int) -> dict:
        """stats_missing[_ht|_2h] = 1 si no hay filas de stats o todo está en cero."""
        out = {}
        for suffix, col in (('', 'stats_missing'), ('_ht', 'stats_missing_ht'), ('_2h', 'stats_missing_2h')):
            has_rows = (team_id, suffix) in present
            total = sum(team_stats.get(f'{k}{suffix}_for') or 0
                        for k in ('shots_on_target', 'total_shots', 'corners', 'fouls'))
            out[col] = 0 if (has_rows and total > 0) else 1
        return out

    # ===========================================================
    # xG: stats oficiales → shotmap → NULL
    # ===========================================================
    def _xg_by_team(self, stats_dict: dict, shots: List[MatchShotSilver], home_id: int, away_id: int,
                    ninety_only: bool = False) -> dict:
        values = {}
        if ninety_only:     # prórroga: xG de las dos mitades; sin ambas mitades, sin dato (nunca el de 120 minutos)
            for tid in (home_id, away_id):
                other = away_id if tid == home_id else home_id
                parts = [stats_dict.get((tid, p, 'xg_stat'), stats_dict.get((other, p, 'xga_stat'))) for p in ('_ht', '_2h')]
                values[tid] = round(float(parts[0]) + float(parts[1]), 2) if None not in parts else None
            return {'values': values, 'source': 'stats' if any(v is not None for v in values.values()) else None}
        if (home_id, '', 'xg_stat') in stats_dict or (away_id, '', 'xg_stat') in stats_dict:
            for tid in (home_id, away_id):
                val = stats_dict.get((tid, '', 'xg_stat'))
                if val is None:
                    other = away_id if tid == home_id else home_id
                    val = stats_dict.get((other, '', 'xga_stat'))
                values[tid] = round(float(val), 2) if val is not None else None
            return {'values': values, 'source': 'stats'}
        if any(s.xg is not None for s in shots):      # mapa de tiros sin xG: sin dato, no 0
            for tid in (home_id, away_id):
                values[tid] = round(sum((s.xg or 0.0) for s in shots if s.team_id == tid), 2)
            return {'values': values, 'source': 'shotmap'}
        return {'values': {home_id: None, away_id: None}, 'source': None}

    # ===========================================================
    # Goles del Primer Tiempo (NULL si no se pueden conocer)
    # ===========================================================
    def _goals_until_90(self, events: List[MatchEventSilver], score: Dict[int, Optional[int]]) -> Optional[List[MatchEventSilver]]:
        """Goles de los 90 minutos (un gol de la prórroga no cuenta). None = no se sabe: falta el marcador, un gol no
        trae minuto o los eventos no explican el marcador de cada equipo."""
        goals = [e for e in events if _is_goal(e)]
        if None in score.values() or any(e.game_minute is None for e in goals):
            return None
        goals = [e for e in goals if e.game_minute <= 90]
        by_team = {team_id: sum(e.team_id == team_id for e in goals) for team_id in score}
        return goals if by_team == score else None

    def _half_time_goals(self, match_s: MatchSilver, goals: Optional[List[MatchEventSilver]], home_score,
                         away_score) -> Tuple[Optional[int], Optional[int]]:
        """Goles al descanso: los de los eventos o, si no se conocen, el marcador de la etapa «Descanso». Si los dos se
        conocen y no coinciden, o si al descanso hay más goles que al final, se marca y queda nulo."""
        by_events = by_stage = None
        if goals is not None:
            by_events = tuple(sum(e.team_id == team_id and e.game_minute <= 45 for e in goals)
                              for team_id in (match_s.home_team_id, match_s.away_team_id))
        if match_s.home_score_ht is not None and match_s.away_score_ht is not None:
            by_stage = int(match_s.home_score_ht), int(match_s.away_score_ht)
        if by_events is not None and by_stage is not None and by_events != by_stage:
            self._mark(0, 'mitades', 'goals_ht', 'descanso: {}-{}; goles hasta el 45: {}-{}'.format(*by_stage, *by_events))
            return None, None
        half = by_stage if by_events is None else by_events
        if half is None:
            return None, None
        if any(final is not None and ht > final for ht, final in zip(half, (home_score, away_score))):
            self._mark(0, 'mitades', 'goals_ht', 'descanso: {}-{}; final: {}-{}'.format(*half, home_score, away_score))
            return None, None
        return half

    # ===========================================================
    # Primer gol y rojas
    # ===========================================================
    def _first_goal_info(self, goals: Optional[List[MatchEventSilver]]) -> Optional[dict]:
        """Primer gol de los 90 minutos. None = no se sabe (`_goals_until_90`)."""
        if goals is None:
            return None
        if not goals:
            return {'team_id': None, 'minute': None}
        first = min(goals, key=lambda e: (e.game_minute, e.event_order or 999))
        return {'team_id': first.team_id, 'minute': first.game_minute}

    def _first_goal_flags(self, first_goal_info: Optional[dict], team_id: int) -> dict:
        if first_goal_info is None:
            return {'scored_first': None, 'conceded_first': None, 'first_goal_minute': None}
        fg_team = first_goal_info.get('team_id')
        if fg_team is None:
            return {'scored_first': 0, 'conceded_first': 0, 'first_goal_minute': None}
        return {
            'scored_first': 1 if fg_team == team_id else 0,
            'conceded_first': 0 if fg_team == team_id else 1,
            'first_goal_minute': first_goal_info.get('minute'),
        }

    def _first_red_minutes(self, events: List[MatchEventSilver], home_id: int, away_id: int) -> dict:
        reds = {}
        for e in events:
            if classify_event(e.event_type_id, e.event_type_name, e.event_sub_type)['is_red'] and e.team_id in (home_id, away_id):
                if e.game_minute is not None:           # sin minuto no se inventa el 0: contaría como roja temprana
                    reds[e.team_id] = min(reds.get(e.team_id, 999.0), float(e.game_minute))
        return reds

    # ===========================================================
    # FLAGS DE APUESTAS
    # ===========================================================
    def _betting_flags(self, goals_for, goals_against, ht_for, ht_against, ht_available: bool) -> dict:
        if goals_for is None or goals_against is None:
            flags = dict.fromkeys(('match_result', 'points', 'win', 'draw', 'loss', 'is_btts', 'is_over_0_5',
                                   'is_over_1_5', 'is_over_2_5', 'is_over_3_5', 'is_over_4_5', 'clean_sheet'))
        else:
            flags = self._result_flags(goals_for, goals_against)
        if ht_available:
            total_ht = ht_for + ht_against
            flags.update({
                'result_ht': 'W' if ht_for > ht_against else ('D' if ht_for == ht_against else 'L'),
                'is_btts_ht': 1 if ht_for > 0 and ht_against > 0 else 0,
                'is_over_0_5_ht': 1 if total_ht > 0 else 0,
                'is_over_1_5_ht': 1 if total_ht > 1 else 0,
                'clean_sheet_ht': 1 if ht_against == 0 else 0,
            })
        else:
            flags.update({'result_ht': None, 'is_btts_ht': None, 'is_over_0_5_ht': None,
                          'is_over_1_5_ht': None, 'clean_sheet_ht': None})
        return flags

    @staticmethod
    def _result_flags(goals_for: int, goals_against: int) -> dict:
        total = goals_for + goals_against

        if goals_for > goals_against:
            result, points, win, draw_flag, loss_flag = 'W', 3, 1, 0, 0
        elif goals_for == goals_against:
            result, points, win, draw_flag, loss_flag = 'D', 1, 0, 1, 0
        else:
            result, points, win, draw_flag, loss_flag = 'L', 0, 0, 0, 1

        flags = {
            'match_result': result,
            'points': points,
            'win': win,
            'draw': draw_flag,
            'loss': loss_flag,
            'is_btts': 1 if goals_for > 0 and goals_against > 0 else 0,
            'is_over_0_5': 1 if total > 0 else 0,
            'is_over_1_5': 1 if total > 1 else 0,
            'is_over_2_5': 1 if total > 2 else 0,
            'is_over_3_5': 1 if total > 3 else 0,
            'is_over_4_5': 1 if total > 4 else 0,
            'clean_sheet': 1 if goals_against == 0 else 0,
        }
        return flags

    # ===========================================================
    # FACT_PLAYER_MATCH
    # ===========================================================
    def _player_cards(self, events: List[MatchEventSilver]) -> Dict[int, Tuple[int, int]]:
        cards: Dict[int, Tuple[int, int]] = {}
        for e in events:
            if not e.primary_player_id:
                continue
            c = classify_event(e.event_type_id, e.event_type_name, e.event_sub_type)
            if c['is_yellow'] or c['is_red']:
                y, r = cards.get(e.primary_player_id, (0, 0))
                cards[e.primary_player_id] = (y + c['is_yellow'], r + c['is_red'])
        return cards

    def _build_fact_player_match(self, match_s: MatchSilver, shots: List[MatchShotSilver], events: List[MatchEventSilver]):
        match_id = match_s.match_id
        date_key = int(match_s.match_date.strftime('%Y%m%d')) if match_s.match_date else None

        lineups = self.db_silver.query(MatchLineupSilver).filter_by(match_id=match_id).all()
        cards = self._player_cards(events)

        shots_agg: Dict[int, dict] = {}
        for s in shots:
            if not s.player_id:
                continue
            agg = shots_agg.setdefault(s.player_id, {'total_shots': 0, 'sot': 0, 'goals': 0, 'xg': 0.0})
            outcome = _norm(s.outcome_name)
            agg['total_shots'] += 1
            agg['sot'] += int(outcome in ON_TARGET_OUTCOMES)
            agg['goals'] += int(outcome in GOAL_OUTCOMES)
            agg['xg'] += (s.xg or 0.0)

        for l in lineups:
            if not l.player_id:
                continue
            yellow, red = cards.get(l.player_id, (0, 0))
            is_starter = _norm(l.status_text) == 'starting'
            # Quien juega trae lista de estadísticas (verificado 22/12/2026: minutos > 0 siempre con lista) y en
            # ella lo ausente es 0. Sin lista: suplente sin tiros = no jugó (0); titular o con tiros = no se sabe.
            has_list = l.minutes_played is not None or l.total_shots is not None
            if l.minutes_played is not None:
                minutes = l.minutes_played
            else:
                minutes = None if (is_starter or l.player_id in shots_agg) else 0
            zero_ok = has_list or minutes == 0

            def known(value, zero=0):
                return value if value is not None else (zero if zero_ok else None)

            if l.total_shots is not None:
                goals, total_shots, sot, xg = l.goals or 0, l.total_shots, l.shots_on_target or 0, l.xg or 0.0
                source = 'lineup'
            elif l.player_id in shots_agg:
                a = shots_agg[l.player_id]
                goals, total_shots, sot, xg = a['goals'], a['total_shots'], a['sot'], round(a['xg'], 2)
                source = 'shotmap'
            elif zero_ok:
                goals, total_shots, sot, xg, source = 0, 0, 0, 0.0, None
            else:
                goals = total_shots = sot = xg = source = None

            self.db_gold.add(FactPlayerMatch(
                match_id=match_id,
                date_key=date_key,
                player_id=l.player_id,
                team_id=l.team_id,
                jersey_number=l.jersey_number,
                is_home=1 if l.team_id == match_s.home_team_id else 0,
                is_starter=1 if is_starter else 0,
                minutes_played=minutes,
                goals=goals,
                total_shots=total_shots,
                shots_on_target=sot,
                xg=round(float(xg), 2) if xg is not None else None,
                passes_completed=known(l.passes_completed),
                key_passes=known(l.key_passes),
                xa=known(l.xa, 0.0),
                fouls_committed=known(l.fouls_committed),
                fouls_received=known(l.fouls_received),
                interceptions=known(l.interceptions),
                clearances=known(l.clearances),
                yellow_cards=yellow,
                red_cards=red,
                assists=known(l.assists),
                shots_blocked=known(l.shots_blocked),
                rating=l.rating,
                xgot=l.xgot,
                position_name=l.position_name,
                formation_line=l.formation_line,
                stats_source=source,
            ))

    # ===========================================================
    # FACT_SHOT y FACT_EVENT
    # ===========================================================
    def _build_fact_shots(self, match_s: MatchSilver, shots: List[MatchShotSilver]):
        date_key = int(match_s.match_date.strftime('%Y%m%d')) if match_s.match_date else None
        for s in shots:
            outcome = _norm(s.outcome_name)
            opponent = match_s.away_team_id if s.team_id == match_s.home_team_id else match_s.home_team_id
            self.db_gold.add(FactShot(
                match_id=match_s.match_id,
                date_key=date_key,
                team_id=s.team_id,
                opponent_id=opponent,
                player_id=s.player_id,
                minute=s.shot_minute,
                added_time=s.shot_added_time,
                xg=s.xg,
                xgot=s.xgot,
                body_part=s.body_part,
                outcome_name=s.outcome_name,
                is_goal=int(outcome in GOAL_OUTCOMES),
                is_on_target=int(outcome in ON_TARGET_OUTCOMES),
                position_x=s.position_x,
                position_y=s.position_y,
            ))

    def _build_fact_events(self, match_s: MatchSilver, events: List[MatchEventSilver]):
        date_key = int(match_s.match_date.strftime('%Y%m%d')) if match_s.match_date else None
        for e in events:
            c = classify_event(e.event_type_id, e.event_type_name, e.event_sub_type)
            self.db_gold.add(FactEvent(
                match_id=match_s.match_id,
                date_key=date_key,
                team_id=e.team_id,
                minute=e.game_minute,
                event_type_name=e.event_type_name,
                event_sub_type=e.event_sub_type,
                primary_player_id=e.primary_player_id,
                secondary_player_id=e.secondary_player_id,
                **c,
            ))


# ============================================================
# POST-PROCESAMIENTO: Rolling Averages + dim_referee + dim_date + tiers
# (Se ejecuta después de cargar TODOS los partidos)
# ============================================================

def _rewrites_gold(compute):
    """El cálculo lee una tabla de Gold y la reescribe entera: mientras tanto nadie agrega partidos."""
    @functools.wraps(compute)
    def with_turn(*args, **kwargs):
        with GOLD_WRITE:
            return compute(*args, **kwargs)
    return with_turn


def _replace_table(table: str, df: pd.DataFrame) -> None:
    """Todo o nada: si falla, queda lo que había, y quien lee nunca la encuentra vacía."""
    with engine_gold.begin() as conn:
        conn.execute(text(f"DELETE FROM {table}"))
        df.to_sql(table, con=conn, if_exists='append', index=False)


@_rewrites_gold
def compute_rolling_averages():
    """
    Calcula rolling averages para fact_team_match y fact_player_match.
    Lee con pandas, calcula rolling, y escribe de vuelta. Solo rellena con 0
    las columnas rolling; las columnas NULL intencionales (xG, goles de 1T) se conservan.
    """
    logger.info("Calculando Rolling Averages...")

    df_team = pd.read_sql("SELECT * FROM fact_team_match ORDER BY team_id, date_key", con=engine_gold)

    if not df_team.empty:
        df_team = df_team.sort_values(by=['team_id', 'date_key', 'match_id'])

        roll_cols_team = {
            'goals_for': ['goals_for_roll3', 'goals_for_roll5'],
            'goals_against': ['goals_against_roll3', 'goals_against_roll5'],
            'xg_for': ['xg_for_roll3', 'xg_for_roll5'],
            'shots_on_target_for': ['shots_on_target_for_roll3', None],
            'total_shots_for': ['total_shots_for_roll3', None],
            'corners_for': ['corners_for_roll3', None],
        }

        generated = []
        for src_col, (roll3_col, roll5_col) in roll_cols_team.items():
            if src_col in df_team.columns:
                df_team[roll3_col] = df_team.groupby('team_id')[src_col].transform(
                    lambda x: x.shift(1).rolling(3, min_periods=1).mean()
                )
                generated.append(roll3_col)
                if roll5_col:
                    df_team[roll5_col] = df_team.groupby('team_id')[src_col].transform(
                        lambda x: x.shift(1).rolling(5, min_periods=1).mean()
                    )
                    generated.append(roll5_col)

        df_team = df_team.round(2)                       # sin partidos anteriores la media queda vacía, no 0

        _replace_table('fact_team_match', df_team)
        logger.info(f"  fact_team_match: {len(df_team)} filas con rolling averages.")

    df_player = pd.read_sql("SELECT * FROM fact_player_match ORDER BY player_id, date_key", con=engine_gold)

    if not df_player.empty:
        df_player = df_player.sort_values(by=['player_id', 'date_key', 'match_id'])

        roll_cols_player = {
            'goals': ['goals_roll3', 'goals_roll5'],
            'total_shots': ['total_shots_roll3', 'total_shots_roll5'],
            'shots_on_target': ['sot_roll3', 'sot_roll5'],
            'key_passes': ['key_passes_roll3', None],
            'fouls_committed': ['fouls_committed_roll3', None],
            'passes_completed': ['passes_completed_roll3', None],
        }

        generated = []
        for src_col, (roll3_col, roll5_col) in roll_cols_player.items():
            if src_col in df_player.columns:
                df_player[roll3_col] = df_player.groupby('player_id')[src_col].transform(
                    lambda x: x.shift(1).rolling(3, min_periods=1).mean()
                )
                generated.append(roll3_col)
                if roll5_col:
                    df_player[roll5_col] = df_player.groupby('player_id')[src_col].transform(
                        lambda x: x.shift(1).rolling(5, min_periods=1).mean()
                    )
                    generated.append(roll5_col)

        df_player = df_player.round(2)

        _replace_table('fact_player_match', df_player)
        logger.info(f"  fact_player_match: {len(df_player)} filas con rolling averages.")


def compute_dim_referee():
    """Calcula dim_referee a partir de fact_team_match (tarjetas de ambos equipos por partido) y lo sube a la base externa."""
    if not _rebuild_dim_referee():
        return
    from analysis import referee_store

    try:
        referee_store.publish()      # sobrevive a los reinicios de la nube
    except Exception as exc:  # noqa: BLE001 - lo local queda; la próxima vez se vuelve a subir
        logger.warning(f"  Árbitros sin subir a la base externa ({type(exc).__name__}).")


@_rewrites_gold
def _rebuild_dim_referee() -> bool:
    logger.info("Calculando dim_referee...")

    df = pd.read_sql("SELECT * FROM fact_team_match WHERE referee_id IS NOT NULL AND referee_id != 0", con=engine_gold)
    if df.empty:
        logger.info("  No hay datos con referee_id.")
        return False

    df_matches = pd.read_sql("SELECT match_id, referee_name FROM silver_matches WHERE referee_name IS NOT NULL", con=engine_silver)
    df = df.merge(df_matches, on='match_id', how='left')
    # Silver puede estar vacío (reinicio de la nube): el nombre ya guardado en Gold no se pierde
    known = pd.read_sql("SELECT referee_id, referee_name FROM dim_referee", con=engine_gold).set_index('referee_id')['referee_name']
    df['referee_name'] = df['referee_name'].fillna(df['referee_id'].map(known))

    agg = df.groupby('referee_id').agg(
        referee_name=('referee_name', 'first'),
        matches_refereed=('match_id', 'nunique'),
        total_yellow_cards=('yellow_cards_for', 'sum'),
        total_red_cards=('red_cards_for', 'sum'),
        n_yellow=('yellow_cards_for', 'count'), n_red=('red_cards_for', 'count'), n_rows=('match_id', 'size'),
    ).reset_index()
    agg = agg.dropna(subset=['referee_name'])

    # por partido, solo con las filas que traen el dato (nulo no es 0)
    per_match = agg['n_rows'] / agg['matches_refereed']
    for col, n in (('yellow', 'n_yellow'), ('red', 'n_red')):
        agg[f'avg_{col}_cards'] = (agg[f'total_{col}_cards'] / agg[n].where(agg[n] > 0) * per_match).round(2)
    agg = agg.drop(columns=['n_yellow', 'n_red', 'n_rows'])

    _replace_table('dim_referee', agg)
    logger.info(f"  dim_referee: {len(agg)} arbitros.")
    return True


def compute_competition_tiers():
    """Rellena dim_competition.tier con la heurística de analysis.context (si está disponible)."""
    try:
        from analysis.context import competition_tier
    except ImportError:
        logger.info("  analysis.context no disponible; tiers quedan NULL.")
        return
    df = pd.read_sql("SELECT competition_id, competition_name FROM dim_competition", con=engine_gold)
    if df.empty:
        return
    with engine_gold.begin() as conn:
        for row in df.itertuples(index=False):
            conn.execute(
                text("UPDATE dim_competition SET tier = :t WHERE competition_id = :c"),
                {"t": int(competition_tier(row.competition_name)), "c": int(row.competition_id)},
            )
    logger.info(f"  dim_competition: tiers calculados para {len(df)} competiciones.")


@_rewrites_gold
def generate_dim_date(start_year=2020, end_year=2030):
    """Genera la dimensión calendario (dim_date)."""
    logger.info("Generando dim_date...")

    df = pd.DataFrame({"date": pd.date_range(f"{start_year}-01-01", f"{end_year}-12-31")})
    df["date_key"] = df["date"].dt.strftime('%Y%m%d').astype(int)
    df["date_actual"] = df["date"].dt.date
    df["year"] = df["date"].dt.year
    df["quarter"] = df["date"].dt.quarter
    df["month"] = df["date"].dt.month

    meses = {1: 'Enero', 2: 'Febrero', 3: 'Marzo', 4: 'Abril', 5: 'Mayo', 6: 'Junio',
             7: 'Julio', 8: 'Agosto', 9: 'Septiembre', 10: 'Octubre', 11: 'Noviembre', 12: 'Diciembre'}
    dias = {0: 'Lunes', 1: 'Martes', 2: 'Miercoles', 3: 'Jueves', 4: 'Viernes', 5: 'Sabado', 6: 'Domingo'}

    df["month_name"] = df["month"].map(meses)
    df["day"] = df["date"].dt.day
    df["day_name"] = df["date"].dt.day_of_week.map(dias)
    df["is_weekend"] = df["date"].dt.day_of_week.isin([5, 6]).astype(int)

    df = df[["date_key", "date_actual", "year", "quarter", "month", "month_name", "day", "day_name", "is_weekend"]]
    _replace_table("dim_date", df)
