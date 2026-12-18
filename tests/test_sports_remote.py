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
