# sports/models.py
"""Tablas de Bronze y Silver de los deportes nuevos (las mismas para NBA y NHL; cada deporte en su propia base).

Bronze guarda el JSON crudo de cada respuesta (append-only). Silver está en formato largo: toda estadística que
traiga la API entra como fila, sin lista cerrada. Gold no tiene ORM: lo escribe pandas por deporte.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import declarative_base

SportBronze = declarative_base()
SportSilver = declarative_base()


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class RawPayload(SportBronze):
    __tablename__ = "raw_payload"
    id = Column(Integer, primary_key=True, autoincrement=True)
    game_id = Column(Integer, index=True, nullable=True)
    endpoint = Column(String, index=True, nullable=False)   # game, stats_full, stats_q1.., pbp, list, allscores
    url = Column(String, nullable=False)
    params_json = Column(Text)
    status_code = Column(Integer)
    raw_json = Column(Text)
    fetched_at = Column(DateTime, default=utcnow, nullable=False)


class Game(SportSilver):
    __tablename__ = "game"
    game_id = Column(Integer, primary_key=True)
    competition_id = Column(Integer, index=True)
    season_num = Column(Integer, index=True)
    stage_num = Column(Integer)
    game_type = Column(String)
    in_model = Column(Boolean)
    is_playoffs = Column(Boolean)
    start_utc = Column(DateTime, index=True)
    start_local = Column(String)
    venue_name = Column(String)
    attendance = Column(Integer)
    home_id = Column(Integer, index=True)
    away_id = Column(Integer, index=True)
    status_group = Column(Integer)
    status_text = Column(String)
    home_score = Column(Float)
    away_score = Column(Float)
    home_reg = Column(Float)
    away_reg = Column(Float)
    went_ot = Column(Boolean)
    ot_periods = Column(Integer)
    went_so = Column(Boolean)
    fetched_at = Column(DateTime)


class GamePeriod(SportSilver):
    __tablename__ = "game_period"
    game_id = Column(Integer, primary_key=True)
    period_key = Column(String, primary_key=True)
    period_raw = Column(String)
    home = Column(Float)
    away = Column(Float)


class TeamStat(SportSilver):
    __tablename__ = "team_stat"
    game_id = Column(Integer, primary_key=True)
    team_id = Column(Integer, primary_key=True)
    period_key = Column(String, primary_key=True)
    stat_id = Column(Integer, primary_key=True)
    stat_name = Column(String)
    category = Column(String)
    raw_value = Column(String)
    num = Column(Float)
    made = Column(Float)
    attempted = Column(Float)
    pct = Column(Float)


class PlayerStat(SportSilver):
    __tablename__ = "player_stat"
    game_id = Column(Integer, primary_key=True)
    player_id = Column(Integer, primary_key=True)
    stat_key = Column(String, primary_key=True)
    team_id = Column(Integer, index=True)
    athlete_id = Column(Integer)
    status_text = Column(String)
    position = Column(String)
    formation = Column(String)
    category_id = Column(Integer)
    stat_name = Column(String)
    raw_value = Column(String)
    num = Column(Float)
    made = Column(Float)
    attempted = Column(Float)
    pct = Column(Float)
    seconds = Column(Float)


class Availability(SportSilver):
    __tablename__ = "availability"
    id = Column(Integer, primary_key=True, autoincrement=True)
    game_id = Column(Integer, index=True)
    team_id = Column(Integer)
    player_id = Column(Integer)
    status_text = Column(String)
    reason = Column(String)
    expected_return = Column(String)
    fetched_at = Column(DateTime)


class PbpEvent(SportSilver):
    __tablename__ = "pbp_event"
    game_id = Column(Integer, primary_key=True)
    event_id = Column(Integer, primary_key=True)
    seq = Column(Integer)
    period = Column(String)
    clock = Column(String)
    type_name = Column(String)
    type_id = Column(Integer)
    competitor_num = Column(Integer)
    player_ids = Column(Text)
    score_home = Column(Float)
    score_away = Column(Float)
    comment = Column(Text)
    strength = Column(String)
    is_major = Column(Boolean)


class ShotChart(SportSilver):
    __tablename__ = "shot_chart"
    game_id = Column(Integer, primary_key=True)
    event_key = Column(String, primary_key=True)
    competitor_num = Column(Integer)
    player_id = Column(Integer)
    clock = Column(String)
    status = Column(Integer)
    x = Column(Float)
    y = Column(Float)
    type = Column(Integer)
    sub_type = Column(Integer)


class GameEvent(SportSilver):
    __tablename__ = "game_event"
    game_id = Column(Integer, primary_key=True)
    order = Column(Integer, primary_key=True)
    team_id = Column(Integer)
    period_stage_id = Column(Integer)
    game_minute = Column(Float)
    clock = Column(String)
    player_id = Column(Integer)
    extra_player_ids = Column(Text)
    event_name = Column(String)
    sub_type_name = Column(String)


class Team(SportSilver):
    __tablename__ = "team"
    team_id = Column(Integer, primary_key=True)
    name = Column(String)
    short_name = Column(String)
    normalized = Column(String, index=True)


class Player(SportSilver):
    __tablename__ = "player"
    player_id = Column(Integer, primary_key=True)
    athlete_id = Column(Integer)
    team_id = Column(Integer)
    name = Column(String)
    short_name = Column(String)
    normalized = Column(String, index=True)
    jersey = Column(Integer)


class Alias(SportSilver):
    __tablename__ = "alias"
    id = Column(Integer, primary_key=True, autoincrement=True)
    kind = Column(String)            # team / player
    entity_id = Column(Integer)
    alias = Column(String)
    normalized = Column(String, index=True)
    source = Column(String)


class ScheduleGame(SportSilver):
    """Calendario visto en los listados (todas las competiciones y estados), aunque el partido no se haya descargado."""
    __tablename__ = "schedule_game"
    game_id = Column(Integer, primary_key=True)
    competition_id = Column(Integer)
    season_num = Column(Integer)
    stage_num = Column(Integer)
    start_utc = Column(DateTime, index=True)
    start_local = Column(String)
    home_id = Column(Integer, index=True)
    away_id = Column(Integer, index=True)
    status_group = Column(Integer)


class ScheduleCoverage(SportSilver):
    """Tramo de tiempo en el que se conoce el calendario completo de un equipo (sale de un listado contiguo)."""
    __tablename__ = "schedule_coverage"
    id = Column(Integer, primary_key=True, autoincrement=True)
    team_id = Column(Integer, index=True)
    start_utc = Column(DateTime)
    end_utc = Column(DateTime)
    source = Column(String)
    recorded_at = Column(DateTime, default=utcnow)
