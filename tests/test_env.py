import os

from sqlalchemy import inspect


def test_data_dir_override(fresh_dbs):
    from db import database

    assert database.DATA_DIR == os.environ["FOOTBALL_DATA_DIR"]


def test_init_db_creates_gold_tables(fresh_dbs):
    from db import database

    names = set(inspect(database.engine_gold).get_table_names())
    assert {"fact_team_match", "fact_player_match", "dim_team"} <= names
