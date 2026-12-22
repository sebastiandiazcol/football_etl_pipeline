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


def _old_gold(database):
    """Gold de una versión anterior: una tabla sin dos columnas y otra que no existía."""
    with database.engine_gold.begin() as conn:
        conn.execute(text("DROP TABLE data_check"))
        conn.execute(text("DROP TABLE fact_team_match"))
        conn.execute(text("CREATE TABLE fact_team_match (id INTEGER PRIMARY KEY, match_id INTEGER, team_id INTEGER, opponent_id INTEGER)"))


def test_two_sessions_can_migrate_at_the_same_time(fresh_dbs, monkeypatch):
    """Dos pestañas abiertas a la vez tras actualizar: las dos miran la base antes de que ninguna la cambie."""
    import threading

    from db import database, migrations

    _old_gold(database)
    real, both, seen = migrations.inspect, threading.Barrier(2), set()

    def inspect_together(engine):
        found = real(engine)
        if engine is database.engine_gold and threading.get_ident() not in seen:
            seen.add(threading.get_ident())
            found.get_columns("fact_team_match")
            try:
                both.wait(1.0)
            except threading.BrokenBarrierError:                 # se turnan: tampoco hay choque
                pass
        return found

    monkeypatch.setattr(migrations, "inspect", inspect_together)
    problems = []

    def session():
        try:
            migrations.ensure_schema()
        except Exception as exc:  # noqa: BLE001
            problems.append(repr(exc)[:160])

    threads = [threading.Thread(target=session) for _ in range(2)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    assert problems == []
    cols = {c["name"] for c in inspect(database.engine_gold).get_columns("fact_team_match")}
    assert "xg_source" in cols and inspect(database.engine_gold).has_table("data_check")


def test_another_machine_can_migrate_the_same_database(fresh_dbs, monkeypatch):
    """La nube y el PC comparten la base del registro: si otra máquina crea la tabla o la columna justo después de mirar, vale."""
    from sqlalchemy import event

    from db import database, migrations
    from db.models.gold_models import DataCheck

    _old_gold(database)
    real, raced = migrations.inspect, []

    def other_creates_the_table(target, connection, **kw):
        if not raced:
            raced.append("tabla")
            with database.engine_gold.begin() as conn:
                conn.execute(text("CREATE TABLE data_check (match_id INTEGER, team_id INTEGER, \"check\" TEXT, stat TEXT, detail TEXT, "
                                  "created_at DATETIME, PRIMARY KEY (match_id, team_id, \"check\", stat))"))

    def other_adds_the_column(engine):
        found = real(engine)
        if engine is database.engine_gold and "columna" not in raced:
            raced.append("columna")
            found.get_columns("fact_team_match")                  # lo que se vio antes del cambio de la otra máquina
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE fact_team_match ADD COLUMN xg_source VARCHAR(20)"))
        return found

    event.listen(DataCheck.__table__, "before_create", other_creates_the_table)
    monkeypatch.setattr(migrations, "inspect", other_adds_the_column)
    try:
        added = migrations.ensure_schema()
    finally:
        event.remove(DataCheck.__table__, "before_create", other_creates_the_table)
    assert raced == ["tabla", "columna"]
    assert "fact_team_match.xg_source" not in added and "fact_team_match.stats_missing_ht" in added


def test_a_real_migration_error_is_not_hidden(fresh_dbs, monkeypatch):
    """Solo se perdona el choque con otra sesión: si la columna sigue faltando, el error sube."""
    import pytest
    from sqlalchemy import event
    from sqlalchemy.exc import DBAPIError

    from db import database, migrations

    _old_gold(database)

    def refuse(conn, cursor, statement, *rest):
        if statement.startswith("ALTER TABLE"):
            raise DBAPIError(statement, None, Exception("disk I/O error"))

    event.listen(database.engine_gold, "before_cursor_execute", refuse)
    try:
        with pytest.raises(DBAPIError):
            migrations.ensure_schema()
    finally:
        event.remove(database.engine_gold, "before_cursor_execute", refuse)
