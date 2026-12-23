"""Gold de NBA/NHL en la base externa (Neon en la nube; SQLite en las pruebas)."""
from datetime import datetime

import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.test_sports_silver import _load


def _nba_gold(sport_dbs, sport_json):
    from sports.config import load_sport
    from sports.gold import build_gold

    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json")
    cfg = load_sport("nba")
    build_gold(cfg)
    return cfg


def _count(engine, table):
    with engine.connect() as c:
        return c.execute(text(f"select count(*) from {table}")).scalar()


def test_publish_copies_gold_without_duplicates(sport_dbs, sport_json, remote_db):
    from sports.remote import publish

    cfg = _nba_gold(sport_dbs, sport_json)
    local_players = len(pd.read_sql("select * from player_game", sport_dbs("nba").gold))
    first = publish(cfg)
    second = publish(cfg, [4812554])
    assert first["team_game"] == 2 and second["team_game"] == 2
    assert _count(remote_db, "nba_team_game") == 2
    assert _count(remote_db, "nba_player_game") == local_players
    assert _count(remote_db, "nba_team") == 2
    row = pd.read_sql("select * from nba_team_game where team_id = 1311", remote_db).iloc[0]
    assert row.pts == 109 and row.opp_pts == 86


def test_publish_adds_new_columns(sport_dbs, sport_json, remote_db):
    from sports.remote import publish

    cfg = _nba_gold(sport_dbs, sport_json)
    with sport_dbs("nba").gold.begin() as c:
        c.execute(text("alter table team_game rename to team_game_old"))
    tg = pd.read_sql("select * from team_game_old", sport_dbs("nba").gold).drop(columns=["pace"])
    tg.to_sql("team_game", sport_dbs("nba").gold, index=False)
    publish(cfg)                                          # tabla remota sin `pace`
    full = pd.read_sql("select * from team_game_old", sport_dbs("nba").gold)
    full.to_sql("team_game", sport_dbs("nba").gold, index=False, if_exists="replace")
    publish(cfg)                                          # Gold gana `pace`
    remote = pd.read_sql("select * from nba_team_game", remote_db)
    assert len(remote) == 2 and remote["pace"].round(2).tolist() == [93.8, 93.8]


def test_availability_history_is_appended_once(sport_dbs, sport_json, remote_db):
    from sports.models import Availability
    from sports.remote import publish

    cfg = _nba_gold(sport_dbs, sport_json)
    publish(cfg)
    before = _count(remote_db, "nba_availability")
    assert before > 0
    publish(cfg)
    assert _count(remote_db, "nba_availability") == before          # sin duplicar
    with sport_dbs("nba").silver.begin() as c:                      # Cloud reiniciado: Silver local solo trae lo nuevo
        c.execute(text("delete from availability"))
    with Session(sport_dbs("nba").silver) as s:
        s.add(Availability(game_id=4812554, team_id=1326, player_id=1, status_text="Doubtful",
                           fetched_at=datetime(2026, 12, 17, 9)))
        s.commit()
    publish(cfg)
    assert _count(remote_db, "nba_availability") == before + 1      # el historial queda y se suma la nueva consulta


def test_read_team_games_prefers_remote(sport_dbs, sport_json, remote_db):
    from sports.remote import publish, read_team_games, remote_game_ids, team_names

    cfg = _nba_gold(sport_dbs, sport_json)
    publish(cfg)
    with sport_dbs("nba").gold.begin() as c:                        # Cloud reiniciado: Gold local vacío
        c.execute(text("delete from team_game"))
    assert remote_game_ids(cfg) == {4812554}
    tg = read_team_games(cfg, 1311)
    assert len(tg) == 1 and tg.iloc[0].pts == 109
    assert team_names(cfg)[1326] == "LA Clippers" or "Clippers" in team_names(cfg)[1326]


def test_without_remote_reads_local(sport_dbs, sport_json):
    from sports.remote import publish, read_team_games, remote_engine

    cfg = _nba_gold(sport_dbs, sport_json)
    assert remote_engine() is None
    assert publish(cfg) == {}
    assert len(read_team_games(cfg, 1311)) == 1


# ----------------------------------------------------------------------------- ingesta y app

def test_ingest_skips_games_already_remote_and_publishes_new(sport_dbs, sport_json, remote_db):
    from sports.config import load_sport
    from sports.extract import run_ingest
    from tests.test_sports_extract import FakeClient, _routes

    nba = load_sport("nba")
    rep = run_ingest(nba, [4812554], FakeClient(_routes(sport_json, "NBA", 4812554)))
    assert rep.downloaded == 1 and rep.published is True
    assert _count(remote_db, "nba_team_game") == 2
    for t in ("bronze", "silver"):                                    # Cloud reiniciado: disco local vacío
        with getattr(sport_dbs("nba"), t).begin() as c:
            for table in ("raw_payload",) if t == "bronze" else ("game", "team_stat", "player_stat"):
                c.execute(text(f"delete from {table}"))
    client = FakeClient(lambda u, p: None)
    rep2 = run_ingest(nba, [4812554], client)
    assert rep2.skipped == 1 and rep2.downloaded == 0 and client.count == 0
    assert _count(remote_db, "nba_team_game") == 2                    # nada se borró en la base externa


def test_ingest_survives_remote_failure(sport_dbs, sport_json, remote_db, monkeypatch):
    from sports import remote
    from sports.config import load_sport
    from sports.extract import run_ingest
    from tests.test_sports_extract import FakeClient, _routes

    def broken(cfg, game_ids=None):
        raise ConnectionError("Neon no responde")

    monkeypatch.setattr(remote, "publish", broken)
    rep = run_ingest(load_sport("nba"), [4812554], FakeClient(_routes(sport_json, "NBA", 4812554)))
    assert rep.downloaded == 1 and rep.published is False
    assert len(pd.read_sql("select * from team_game", sport_dbs("nba").gold)) == 2


def test_ingest_without_remote_reports_not_applicable(sport_dbs, sport_json):
    from sports.config import load_sport
    from sports.extract import run_ingest
    from tests.test_sports_extract import FakeClient, _routes

    rep = run_ingest(load_sport("nba"), [4812554], FakeClient(_routes(sport_json, "NBA", 4812554)))
    assert rep.published is None


def test_team_recent_after_cloud_restart(sport_dbs, sport_json, remote_db):
    from sports.remote import publish
    from sports.service import team_recent

    cfg = _nba_gold(sport_dbs, sport_json)
    publish(cfg)
    with sport_dbs("nba").gold.begin() as c:
        c.execute(text("drop table team_game"))
    with sport_dbs("nba").silver.begin() as c:
        c.execute(text("delete from team"))
    df = team_recent(cfg, 1311, 10)
    assert len(df) == 1 and df.iloc[0]["Resultado"] == "109-86 G" and "Clippers" in df.iloc[0]["Rival"]


def test_publish_cli(sport_dbs, sport_json, remote_db, capsys):
    from tools.sport_publish import main

    _nba_gold(sport_dbs, sport_json)
    assert main(["--sport", "nba"]) == 0
    assert _count(remote_db, "nba_team_game") == 2
    assert "team_game" in capsys.readouterr().out


# ----------------------------------------------------------------------------- revisión final

def test_retry_after_failed_publish_publishes(sport_dbs, sport_json, remote_db, monkeypatch):
    """Si Neon falló, volver a descargar (sin partidos nuevos) sube lo pendiente en vez de decir «subido» sin subir."""
    from sports import remote
    from sports.config import load_sport
    from sports.extract import run_ingest
    from tests.test_sports_extract import FakeClient, _routes

    real = remote.publish
    monkeypatch.setattr(remote, "publish", lambda cfg, game_ids=None: (_ for _ in ()).throw(ConnectionError("caído")))
    nba = load_sport("nba")
    assert run_ingest(nba, [4812554], FakeClient(_routes(sport_json, "NBA", 4812554))).published is False
    monkeypatch.setattr(remote, "publish", real)
    rep = run_ingest(nba, [4812554], FakeClient(lambda u, p: None))
    assert rep.skipped == 1 and rep.published is True
    assert _count(remote_db, "nba_team_game") == 2


def test_local_only_games_visible_with_remote_present(sport_dbs, sport_json, remote_db):
    from sports.remote import publish
    from sports.service import team_recent

    cfg = _nba_gold(sport_dbs, sport_json)
    publish(cfg)
    with remote_db.begin() as c:                      # la tabla remota existe pero ese partido no llegó
        c.execute(text("delete from nba_team_game"))
    assert len(team_recent(cfg, 1311, 10)) == 1


def test_backfill_does_not_skip_remote_games(sport_dbs, sport_json, remote_db):
    """La descarga local completa (archivo para entrenar) baja aunque el partido ya esté en Neon."""
    from sports.config import load_sport
    from sports.extract import run_ingest
    from tests.test_sports_extract import FakeClient, _routes

    nba = load_sport("nba")
    run_ingest(nba, [4812554], FakeClient(_routes(sport_json, "NBA", 4812554)))
    with sport_dbs("nba").bronze.begin() as c:
        c.execute(text("delete from raw_payload"))
    rep = run_ingest(nba, [4812554], FakeClient(_routes(sport_json, "NBA", 4812554)), skip_remote=False)
    assert rep.downloaded == 1 and _count(remote_db, "nba_team_game") == 2


def test_remote_tables_have_unique_keys(sport_dbs, sport_json, remote_db):
    import pytest
    from sqlalchemy.exc import IntegrityError

    from sports.remote import publish

    cfg = _nba_gold(sport_dbs, sport_json)
    publish(cfg)
    with pytest.raises(IntegrityError):
        with remote_db.begin() as c:
            c.execute(text("insert into nba_team_game (game_id, team_id) values (4812554, 1311)"))


def test_all_null_column_waits_for_values(sport_dbs, sport_json, remote_db):
    """Una columna toda vacía no se crea como texto en remoto: se crea cuando trae números."""
    from sports.remote import publish

    cfg = _nba_gold(sport_dbs, sport_json)
    gold = sport_dbs("nba").gold
    full = pd.read_sql("select * from team_game", gold)
    full.assign(pace=None).to_sql("team_game", gold, index=False, if_exists="replace")
    publish(cfg)
    full.to_sql("team_game", gold, index=False, if_exists="replace")
    publish(cfg)
    remote = pd.read_sql("select pace from nba_team_game", remote_db)
    assert remote["pace"].dtype.kind == "f" and remote["pace"].round(2).tolist() == [93.8, 93.8]


def test_remote_read_failure_falls_back_to_local(sport_dbs, sport_json, remote_db, monkeypatch):
    from sports import remote
    from sports.remote import publish, read_team_games

    cfg = _nba_gold(sport_dbs, sport_json)
    publish(cfg)
    real = remote.pd.read_sql

    def flaky(sql, con, *a, **k):
        if con is remote_db:
            raise ConnectionError("Neon despertando")
        return real(sql, con, *a, **k)

    monkeypatch.setattr(remote.pd, "read_sql", flaky)
    assert len(read_team_games(cfg, 1311)) == 1


def test_read_all_team_games_merges_remote_and_local(sport_dbs, sport_json, remote_db):
    from sports.remote import publish, read_all_team_games

    cfg = _nba_gold(sport_dbs, sport_json)
    publish(cfg)
    with sport_dbs("nba").gold.begin() as c:
        c.execute(text("drop table team_game"))
    assert len(read_all_team_games(cfg)) == 2


def test_read_player_games_merges_remote_and_local(sport_dbs, remote_db):
    import pandas as pd

    from sports.config import load_sport
    from sports.remote import read_player_games
    from sports.storage import get_engines

    cfg = load_sport("nhl")
    row = dict(game_id=1, team_id=10, player_id=7, goals=1.0, start_utc="2026-12-01 00:00:00", name="A")
    pd.DataFrame([row, dict(row, game_id=2)]).to_sql("nhl_player_game", remote_db, index=False)
    pd.DataFrame([dict(row, goals=2.0), dict(row, game_id=3, team_id=99)]).to_sql("player_game", get_engines("nhl").gold,
                                                                                    index=False)
    df = read_player_games(cfg, [10])
    assert sorted(df.game_id) == [1, 2] and df.set_index("game_id").loc[1, "goals"] == 2.0   # gana la local
    assert read_player_games(cfg, []).empty


def _wrong_points(g, st):
    """Al jugador 67210274 se le quitan dos puntos de su línea: sus tiros dan 23 y la hoja dice 21."""
    for m in g["game"]["homeCompetitor"]["lineups"]["members"]:
        if m.get("id") == 67210274:
            next(x for x in m["stats"] if x.get("name") == "Puntos")["value"] = "21"


def test_excluded_values_are_published_with_their_game(sport_dbs, sport_json, remote_db):
    """Lo que se excluye no se pierde: el valor original viaja a la base externa con el partido, en la misma
    publicación, con su regla. Si el partido se vuelve a publicar ya sin nada excluido, no queda rastro viejo."""
    from sports.config import load_sport
    from sports.gold import build_gold
    from sports.remote import publish

    cfg = load_sport("nba")
    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", mutate=_wrong_points)
    build_gold(cfg)
    assert publish(cfg)["excluded_value"] == 1
    kept = pd.read_sql("select * from nba_excluded_value", remote_db)
    assert kept[["game_id", "team_id", "player_id", "stat", "value", "rule"]].values.tolist() == [
        [4812554, 1311, 67210274, "pts", 21.0, "player_points"]]
    assert "sus tiros dan 23" in kept.detail[0]
    row = pd.read_sql("select pts, quality_flags from nba_player_game where player_id = 67210274", remote_db).iloc[0]
    assert pd.isna(row.pts) and row.quality_flags == "pts"
    publish(cfg, [4812554])
    assert _count(remote_db, "nba_excluded_value") == 1                         # publicar dos veces no duplica

    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json")     # la fuente lo corrigió
    build_gold(cfg)
    assert publish(cfg, [4812554]).get("excluded_value", 0) == 0
    assert _count(remote_db, "nba_excluded_value") == 0
    assert pd.read_sql("select pts from nba_player_game where player_id = 67210274", remote_db).pts[0] == 23


def test_excluded_values_of_other_games_stay(sport_dbs, sport_json, remote_db):
    """Publicar un partido no toca lo guardado de otros: un partido que solo está en la base externa conserva sus
    valores originales."""
    from sports.remote import publish

    cfg = _nba_gold(sport_dbs, sport_json)
    with remote_db.begin() as c:
        c.execute(text("create table nba_excluded_value (game_id bigint, team_id bigint, player_id bigint, stat text, "
                       "value float, rule text, detail text)"))
        c.execute(text("insert into nba_excluded_value values (99, 1, 2, 'stl', 3.0, 'players_sum', 'equipo 9, jugadores 8')"))
    publish(cfg)
    assert pd.read_sql("select game_id, value from nba_excluded_value", remote_db).values.tolist() == [[99, 3.0]]


def test_excluded_value_table_exists_after_a_clean_publish(sport_dbs, sport_json, remote_db):
    """La tabla existe en la base externa aunque todavía no haya nada excluido: quien la busque la encuentra vacía."""
    from sqlalchemy import inspect

    from sports.remote import publish

    cfg = _nba_gold(sport_dbs, sport_json)
    out = publish(cfg)
    assert inspect(remote_db).has_table("nba_excluded_value") and _count(remote_db, "nba_excluded_value") == 0
    assert out.get("excluded_value", 0) == 0


def test_remote_type_of_counts_does_not_depend_on_who_publishes_first(sport_dbs, sport_json, remote_db):
    """Un lote pequeño sin nulos (la actualización automática) crea las columnas nuevas con el mismo tipo que la base
    completa del PC: FLOAT."""
    from sqlalchemy import inspect

    from sports.config import load_sport
    from sports.gold import build_gold
    from sports.remote import publish

    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", pbp="NHL_4774892_pbp.json")
    cfg = load_sport("nhl")
    build_gold(cfg)
    publish(cfg)
    kinds = {c["name"]: str(c["type"]) for c in inspect(remote_db).get_columns("nhl_team_game")}
    assert {kinds[c] for c in ("shots_missed", "shots_blocked", "shot_attempts", "attempts", "goalie_goals")} == {"FLOAT"}
    assert kinds["game_id"] == "BIGINT"
