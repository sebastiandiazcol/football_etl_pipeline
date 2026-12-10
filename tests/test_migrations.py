from sqlalchemy import inspect, text


def test_ensure_schema_adds_missing_columns(fresh_dbs):
    from db import database, migrations

    with database.engine_gold.begin() as conn:
        conn.execute(text("DROP TABLE fact_team_match"))
        conn.execute(
            text(
                "CREATE TABLE fact_team_match (id INTEGER PRIMARY KEY, match_id INTEGER, "
                "team_id INTEGER, opponent_id INTEGER)"
            )
        )
    added = migrations.ensure_schema()
    cols = {c["name"] for c in inspect(database.engine_gold).get_columns("fact_team_match")}
    assert "stats_missing_ht" in cols and "xg_source" in cols
    assert "fact_team_match.xg_source" in added


def test_ensure_schema_creates_new_tables_and_meta(fresh_dbs):
    from db import database, migrations

    migrations.ensure_schema()
    names = set(inspect(database.engine_gold).get_table_names())
    assert {"fact_shot", "fact_event", "dim_team_strength", "meta_info"} <= names
    migrations.set_meta("schema_version", "1")
    assert migrations.get_meta("schema_version") == "1"


def test_tracking_tables_created_on_old_gold(fresh_dbs):
    from db import database, migrations

    with database.engine_gold.begin() as conn:
        conn.execute(text("DROP TABLE prediction_log"))
        conn.execute(text("DROP TABLE odds_snapshot"))
    migrations.ensure_schema()
    names = set(inspect(database.engine_gold).get_table_names())
    assert {"prediction_log", "odds_snapshot"} <= names
