"""`tools/sport_migration_check.py`: comprobar la base externa de NBA/NHL y ensayar la migración en una copia (sin red)."""
import json
import os
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine, inspect, text

from tests.test_sports_extract import FakeClient
from tools import sport_migration_check as check

SECRET = "postgresql://dueno:claveSecreta99@ep-copia-123456.us-east-2.aws.neon.tech/copia_ensayo?sslmode=require"
NEW_NHL = ("shot_attempts", "shots_missed", "shots_blocked")       # las cuentas que la base publicada hoy no tiene


def _address(path) -> str:
    return f"sqlite:///{Path(path).as_posix()}"


def _two_days(sport_json):
    """El partido NHL del fixture (16 de diciembre) y una copia suya de la noche anterior con otro número."""
    def clone(name):
        raw = json.dumps(sport_json(f"NHL_4774892_{name}.json"))
        return json.loads(raw.replace("4774892", "4774891").replace("2026-12-16T19:35:00-05:00", "2026-12-15T19:35:00-05:00"))

    games = {4774892: {n: sport_json(f"NHL_4774892_{n}.json") for n in ("game", "stats", "pbp")},
             4774891: {n: clone(n) for n in ("game", "stats", "pbp")}}

    def route(url, params):
        for gid, parts in games.items():
            if url.endswith("/game/") and int(params.get("gameId", 0)) == gid:
                return parts["game"]
            if url.endswith("/game/stats/") and int(params.get("games", 0)) == gid:
                return parts["stats"]
            if "sportradarpbp" in url and f"gameId={gid}" in url:
                return parts["pbp"]
        return None

    return route


@pytest.fixture
def pc(sport_dbs, sport_json):
    """La carpeta de datos del PC: dos partidos NHL de noches seguidas en Bronze, Silver y Gold."""
    from sports.config import load_sport
    from sports.extract import run_ingest

    rep = run_ingest(load_sport("nhl"), [4774891, 4774892], FakeClient(_two_days(sport_json)))
    assert rep.downloaded == 2
    return Path(os.environ["FOOTBALL_DATA_DIR"])


def _publish(path):
    from sports import remote
    from sports.config import load_sport

    engine = create_engine(_address(path))
    remote.set_remote_engine(engine)
    try:
        remote.publish(load_sport("nhl"))
    finally:
        remote.set_remote_engine(None)
    return engine


@pytest.fixture
def copy_db(pc, tmp_path, monkeypatch):
    """Copia de la base externa como está hoy publicada: los dos partidos, sin las columnas ni la tabla nuevas (y sin
    descanso: el Gold del PC de la prueba se armó sin calendario, así que esas columnas ni existen en la copia)."""
    path = tmp_path / "copia.db"
    engine = _publish(path)
    with engine.begin() as c:
        c.execute(text("drop table nhl_excluded_value"))
        for col in NEW_NHL:
            c.execute(text(f"alter table nhl_team_game drop column {col}"))
    assert "rest_days" not in [x["name"] for x in inspect(engine).get_columns("nhl_team_game")]
    monkeypatch.setenv(check.ENV_NAME, _address(path))
    yield engine
    engine.dispose()


@pytest.fixture
def project(tmp_path, monkeypatch):
    """La carpeta del proyecto con su base de verdad configurada (otra que la copia), y ninguna en el entorno."""
    for name in check.REAL_NAMES:
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "proyecto"
    root.mkdir()
    (root / ".env.local").write_text('DATABASE_URL="postgres://a:b@servidor-de-verdad/historial"\n', encoding="utf-8")
    return root


def _rows(engine, table="nhl_team_game"):
    return pd.read_sql(f"select * from {table} order by game_id, team_id", engine)


def _clean(out, path) -> bool:
    return "sqlite:" not in out and Path(path).as_posix() not in out and "copia.db" not in out


# ----------------------------------------------------------------------------- la dirección nunca se ve

def test_scrub_hides_every_part_of_the_address(monkeypatch):
    monkeypatch.setenv(check.ENV_NAME, SECRET)
    msg = check.scrub('connection to server at "ep-copia-123456.us-east-2.aws.neon.tech" (3.12.45.6), port 5432 failed: FATAL: '
                      f'password authentication failed for user "dueno" (claveSecreta99) database "copia_ensayo" {SECRET}')
    for part in ("ep-copia", "neon.tech", "dueno", "claveSecreta99", "copia_ensayo", "3.12.45.6", "postgresql:"):
        assert part not in msg
    assert "password authentication failed" in msg


def test_same_database_ignores_pooler_user_and_driver(tmp_path):
    a = "postgres://u1:p1@ep-x-123-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require"
    b = "postgresql+psycopg://u2:p2@ep-x-123.us-east-2.aws.neon.tech/neondb"
    assert check.same_database(a, b)
    assert not check.same_database(a, b.replace("/neondb", "/otra"))
    assert not check.same_database(a, b.replace("ep-x-123", "ep-y-999"))
    assert check.same_database(_address(tmp_path / "a.db"), _address(tmp_path / "sub" / ".." / "a.db"))
    assert not check.same_database(_address(tmp_path / "a.db"), _address(tmp_path / "b.db"))
    assert not check.same_database(a, _address(tmp_path / "a.db"))


def test_configured_addresses_reads_environment_and_project_files(tmp_path, monkeypatch):
    for name in check.REAL_NAMES:
        monkeypatch.delenv(name, raising=False)
    assert check.configured_addresses(tmp_path) == []
    (tmp_path / ".env.local").write_text('export DATABASE_URL="postgres://a:b@host-1/db1"\nOTRA=1\n', encoding="utf-8")
    (tmp_path / ".streamlit").mkdir()
    (tmp_path / ".streamlit" / "secrets.toml").write_text('FOOTBALL_STORE_URL = "postgres://c:d@host-2/db2"\n', encoding="utf-8")
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", "postgres://e:f@host-3/db3")
    assert sorted(check.configured_addresses(tmp_path)) == ["postgres://a:b@host-1/db1", "postgres://c:d@host-2/db2",
                                                            "postgres://e:f@host-3/db3"]


def test_without_an_address_nothing_runs(monkeypatch, capsys):
    monkeypatch.delenv(check.ENV_NAME, raising=False)
    assert check.main(["--sport", "nhl"]) == 2
    assert check.ENV_NAME in capsys.readouterr().out


def test_a_failed_connection_shows_no_address_and_no_traceback(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(check.ENV_NAME, _address(tmp_path / "no_existe" / "copia.db"))
    assert check.main(["--sport", "nhl"]) == 1
    out = capsys.readouterr()
    assert "Error OperationalError" in out.out and "Traceback" not in out.out + out.err
    assert _clean(out.out + out.err, tmp_path / "no_existe" / "copia.db") and "no_existe" not in out.out + out.err


# ----------------------------------------------------------------------------- solo mirar

def test_read_only_says_an_old_base_is_not_migrated_and_writes_nothing(copy_db, tmp_path, capsys):
    before = (tmp_path / "copia.db").read_bytes()
    assert check.main(["--sport", "nhl"]) == 1
    out = capsys.readouterr().out
    assert "FALLA" in out and "shot_attempts" in out and "nhl_excluded_value" in out
    assert (tmp_path / "copia.db").read_bytes() == before
    assert _clean(out, tmp_path / "copia.db")


def test_read_only_passes_on_a_migrated_base(pc, tmp_path, monkeypatch, capsys):
    engine = _publish(tmp_path / "copia.db")
    engine.dispose()
    monkeypatch.setenv(check.ENV_NAME, _address(tmp_path / "copia.db"))
    assert check.main(["--sport", "nhl"]) == 0
    out = capsys.readouterr().out
    assert "FALLA" not in out and out.count("OK") >= 2 and _clean(out, tmp_path / "copia.db")


def test_saved_counts_catch_a_lost_row(pc, tmp_path, monkeypatch, capsys):
    engine = _publish(tmp_path / "copia.db")
    monkeypatch.setenv(check.ENV_NAME, _address(tmp_path / "copia.db"))
    saved = tmp_path / "antes.json"
    assert check.main(["--sport", "nhl", "--save-counts", str(saved)]) == 0
    assert json.loads(saved.read_text(encoding="utf-8"))["nhl"]["team_game"] == 4
    assert check.main(["--sport", "nhl", "--counts", str(saved)]) == 0
    with engine.begin() as c:
        c.execute(text("delete from nhl_player_game where player_id = (select min(player_id) from nhl_player_game)"))
    engine.dispose()
    capsys.readouterr()
    assert check.main(["--sport", "nhl", "--counts", str(saved)]) == 1
    out = capsys.readouterr().out
    assert "FALLA" in out and "nhl_player_game" in out


def test_saved_counts_catch_lost_rest_days(pc, tmp_path, monkeypatch, capsys):
    """Publicar un Gold rehecho sin ver la base externa dejaría sin días de descanso filas que ya los tenían. Lo guardado
    con --save-counts recuerda qué filas los tenían, y --counts exige que los sigan teniendo."""
    engine = _publish(tmp_path / "copia.db")
    with engine.begin() as c:
        if "rest_days" not in [x["name"] for x in inspect(c).get_columns("nhl_team_game")]:
            c.execute(text("alter table nhl_team_game add column rest_days float"))
        c.execute(text("update nhl_team_game set rest_days = 0 where game_id = 4774892"))
    monkeypatch.setenv(check.ENV_NAME, _address(tmp_path / "copia.db"))
    saved = tmp_path / "antes.json"
    assert check.main(["--sport", "nhl", "--save-counts", str(saved)]) == 0
    assert check.main(["--sport", "nhl", "--counts", str(saved)]) == 0
    out = capsys.readouterr().out
    assert "días de descanso: 2 filas los tenían antes y 0 los perdieron" in out
    with engine.begin() as c:
        c.execute(text("update nhl_team_game set rest_days = null where game_id = 4774892 and team_id = 6420"))
    engine.dispose()
    assert check.main(["--sport", "nhl", "--counts", str(saved)]) == 1
    out = capsys.readouterr().out
    assert "FALLA  días de descanso: 2 filas los tenían antes y 1 los perdieron" in out and "4774892" in out
    assert "sport_rebuild" in out


def test_overtime_check_reads_the_two_corrected_games(tmp_path):
    engine = create_engine(_address(tmp_path / "x.db"))
    with engine.begin() as c:
        c.execute(text("create table nba_team_game (game_id bigint, team_id bigint, went_ot bigint, ot_periods bigint)"))
        c.execute(text("insert into nba_team_game values (4812297, 1, 1, 1), (4812297, 2, 1, 1), (4812414, 3, 1, 1), (4812414, 4, 1, 1)"))
    bad = check.check_overtime(engine, "nba")
    assert not bad.ok and "4812297" in bad.text and "4812414" in bad.text
    with engine.begin() as c:
        c.execute(text("update nba_team_game set went_ot = 0, ot_periods = 0 where game_id = 4812297"))
        c.execute(text("update nba_team_game set ot_periods = 2 where game_id = 4812414"))
    assert check.check_overtime(engine, "nba").ok
    with engine.begin() as c:
        c.execute(text("delete from nba_team_game where game_id = 4812414 and team_id = 4"))
    assert not check.check_overtime(engine, "nba").ok                      # un partido a medias tampoco vale
    assert check.check_overtime(engine, "nhl") is None                     # en NHL no hay nada que corregir
    engine.dispose()


def test_kept_values_must_match_null_cells(pc, tmp_path):
    engine = _publish(tmp_path / "copia.db")
    assert check.check_kept(engine, "nhl").ok                              # tabla presente aunque no traiga filas
    with engine.begin() as c:
        for col, kind in (("value", "float"), ("rule", "text")):
            if col not in [x["name"] for x in inspect(c).get_columns("nhl_excluded_value")]:
                c.execute(text(f"alter table nhl_excluded_value add column {col} {kind}"))
        pid, tid = c.execute(text("select player_id, team_id from nhl_player_game where game_id = 4774892 limit 1")).one()
        c.execute(text("insert into nhl_excluded_value (game_id, team_id, player_id, stat, value, rule) "
                       f"values (4774892, {tid}, {pid}, 'sog', 3, 'players_sum')"))
        c.execute(text(f"update nhl_player_game set sog = 3 where game_id = 4774892 and player_id = {pid}"))
    bad = check.check_kept(engine, "nhl")
    assert not bad.ok and "1" in bad.text                                  # el valor quedó guardado y la casilla no está nula
    with engine.begin() as c:
        c.execute(text(f"update nhl_player_game set sog = null where game_id = 4774892 and player_id = {pid}"))
    assert check.check_kept(engine, "nhl").ok
    with engine.begin() as c:
        c.execute(text("drop table nhl_excluded_value"))
    assert not check.check_kept(engine, "nhl").ok
    engine.dispose()


# ----------------------------------------------------------------------------- ensayo

def test_rehearsal_refuses_the_real_address(copy_db, pc, project, tmp_path, monkeypatch, capsys):
    before = _rows(copy_db)
    args = ["--rehearse", "--data", str(pc), "--sport", "nhl", "--work", str(tmp_path / "w"), "--real-root", str(project)]
    monkeypatch.setenv("DATABASE_URL", _address(tmp_path / "sub" / ".." / "copia.db"))          # la de verdad, en el entorno
    assert check.main(args) == 2
    out = capsys.readouterr().out
    assert "copia desechable" in out and _clean(out, tmp_path / "copia.db")
    monkeypatch.delenv("DATABASE_URL")
    (project / ".env.local").write_text(f"DATABASE_URL={_address(tmp_path / 'copia.db')}\n", encoding="utf-8")   # o en el proyecto
    assert check.main(args) == 2
    out = capsys.readouterr().out
    assert "copia desechable" in out and _clean(out, tmp_path / "copia.db")
    assert check.main(args + ["--no-real-check"]) == 2                     # ni diciendo que no hay base de verdad
    pd.testing.assert_frame_equal(_rows(copy_db), before)


def test_rehearsal_refuses_when_it_cannot_tell_a_copy_from_the_real_base(copy_db, pc, project, tmp_path, capsys):
    """La herramienta puede correr en otra carpeta que el proyecto (un worktree de la rama), donde no están los archivos
    con la dirección de verdad. Si no conoce ninguna, no puede comprobar que lo que le dieron sea una copia: no ensaya
    hasta que le digan dónde está el proyecto (--real-root) o que en este equipo no hay base de verdad (--no-real-check)."""
    (project / ".env.local").unlink()
    before = _rows(copy_db)
    args = ["--rehearse", "--data", str(pc), "--sport", "nhl", "--work", str(tmp_path / "w"), "--real-root", str(project)]
    assert check.main(args) == 2
    out = capsys.readouterr().out
    assert "--real-root" in out and "--no-real-check" in out and _clean(out, tmp_path / "copia.db")
    pd.testing.assert_frame_equal(_rows(copy_db), before)
    with copy_db.begin() as c:                                             # con el permiso explícito sí pasa de ahí
        c.execute(text("insert into nhl_team_game (game_id, team_id, start_utc, start_local) values "
                       "(99, 6420, '2026-12-14 00:35:00.000000', '2026-12-13T19:35:00-05:00')"))
    assert check.main(args + ["--no-real-check"]) == 1
    assert "sport_backfill" in capsys.readouterr().out


def test_rehearsal_needs_every_game_of_the_base_in_the_data_folder(copy_db, pc, project, tmp_path, capsys):
    with copy_db.begin() as c:                                             # un partido que publicó otro y el PC no tiene
        c.execute(text("insert into nhl_team_game (game_id, team_id, start_utc, start_local) values "
                       "(99, 6420, '2026-12-14 00:35:00.000000', '2026-12-13T19:35:00-05:00'), "
                       "(99, 6393, '2026-12-14 00:35:00.000000', '2026-12-13T19:35:00-05:00')"))
    before = _rows(copy_db)
    assert check.main(["--rehearse", "--data", str(pc), "--sport", "nhl", "--work", str(tmp_path / "w"),
                       "--real-root", str(project)]) == 1
    out = capsys.readouterr().out
    assert "FALLA" in out and "99" in out and "sport_backfill" in out
    pd.testing.assert_frame_equal(_rows(copy_db), before)                  # no se tocó nada


def test_rehearsal_runs_the_scheduled_update_and_a_full_publish_on_the_copy(copy_db, pc, project, tmp_path, capsys):
    old_attempts = _rows(copy_db).set_index(["game_id", "team_id"]).attempts
    folder = {name: (pc / "nhl" / name).read_bytes() for name in ("bronze.db", "silver.db", "gold.db")}
    code = check.main(["--rehearse", "--data", str(pc), "--sport", "nhl", "--days", "1", "--work", str(tmp_path / "w"),
                       "--real-root", str(project)])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "FALLA" not in out and _clean(out, tmp_path / "copia.db")
    assert "faltaban 1, bajados 1" in out                                  # la corrida programada volvió a traer el del 16
    rows = _rows(copy_db).set_index(["game_id", "team_id"])
    assert len(rows) == 4 and rows.shot_attempts.notna().all() and rows.shots_missed.notna().all()
    pd.testing.assert_series_equal(rows.attempts, old_attempts)            # la columna vieja no cambió
    last = rows.loc[4774892]
    assert last.rest_days.tolist() == [0, 0] and last.b2b.astype(bool).all()   # jugaron la noche anterior: sale de la base
    assert rows.loc[4774891].rest_days.isna().all()                        # del primero guardado no se sabe
    assert inspect(copy_db).has_table("nhl_excluded_value")
    assert "OK     días de descanso: 0 filas los tenían antes y 0 los perdieron; ahora los tienen 2" in out
    assert not list((tmp_path / "w").iterdir())                            # la carpeta de trabajo se borra al terminar
    assert all((pc / "nhl" / name).read_bytes() == data for name, data in folder.items())   # la carpeta de datos, intacta
