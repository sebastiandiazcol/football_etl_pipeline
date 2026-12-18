"""Bases propias por deporte: data/<sport>/{bronze,silver,gold}.db, sin tocar las de fútbol."""
import os

from sqlalchemy import inspect

BRONZE_TABLES = {"raw_payload"}
SILVER_TABLES = {"game", "game_period", "team_stat", "player_stat", "availability", "pbp_event", "shot_chart",
                 "game_event", "team", "player", "alias"}


def test_schema_per_sport(fresh_dbs):
    from db import database
    from sports.storage import ensure_sport_schema, get_engines

    football_before = set(inspect(database.engine_bronze).get_table_names())
    ensure_sport_schema("nba")
    nba = get_engines("nba")
    assert os.path.exists(os.path.join(database.DATA_DIR, "nba", "bronze.db"))
    assert os.path.exists(os.path.join(database.DATA_DIR, "nba", "silver.db"))
    assert BRONZE_TABLES <= set(inspect(nba.bronze).get_table_names())
    assert SILVER_TABLES <= set(inspect(nba.silver).get_table_names())
    assert set(inspect(database.engine_bronze).get_table_names()) == football_before

    ensure_sport_schema("nhl")
    nhl = get_engines("nhl")
    assert str(nhl.bronze.url) != str(nba.bronze.url)
    assert os.path.exists(os.path.join(database.DATA_DIR, "nhl", "gold.db")) or nhl.gold is not None
