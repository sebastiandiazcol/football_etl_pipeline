"""`tools/sport_rebuild.py`: Silver y Gold de un deporte reconstruidos desde Bronze (sin red)."""
import pandas as pd
import pytest
from sqlalchemy import text

from tests.test_sports_extract import FakeClient, _routes
from tools import sport_rebuild as rebuild


@pytest.fixture
def nba(sport_dbs, sport_json):
    """Un partido NBA descargado (Bronze, Silver y Gold)."""
    from sports.config import load_sport
    from sports.extract import run_ingest

    rep = run_ingest(load_sport("nba"), [4812554], FakeClient(_routes(sport_json, "NBA", 4812554)))
    assert rep.downloaded == 1
    return sport_dbs("nba")


def _gold(dbs, table):
    key = "team_id" if table == "team_game" else "player_id"
    return pd.read_sql(f"select * from {table}", dbs.gold).sort_values(["game_id", key]).reset_index(drop=True)


def test_rebuilds_silver_and_gold_from_bronze(nba, capsys):
    before = {t: _gold(nba, t) for t in ("team_game", "player_game")}
    with nba.silver.begin() as c:                                  # Silver dañado y Gold perdido
        c.execute(text("update game set home_score = 0, went_ot = 1"))
    with nba.gold.begin() as c:
        c.execute(text("drop table team_game"))
    assert rebuild.main(["--sport", "nba"]) == 0
    for table, frame in before.items():
        pd.testing.assert_frame_equal(_gold(nba, table), frame)
    out = capsys.readouterr().out
    assert "NBA" in out and "1 partidos" in out and "team_game 2" in out


def test_gold_only_does_not_touch_silver(nba, capsys):
    with nba.silver.begin() as c:
        c.execute(text("update game set home_score = 0"))
    assert rebuild.main(["--sport", "nba", "--gold-only"]) == 0
    assert _gold(nba, "team_game").query("is_home == 1").pts.tolist() == [0]      # Gold salió del Silver que había
    assert "Silver" not in capsys.readouterr().out


def test_empty_bronze_touches_nothing(nba, sport_dbs, capsys):
    """Sin partidos en Bronze (por ejemplo en la nube, donde solo vive Gold) no se reconstruye: quedaría Gold vacío."""
    before = _gold(nba, "team_game")
    with nba.bronze.begin() as c:
        c.execute(text("delete from raw_payload"))
    assert rebuild.main(["--sport", "nba"]) == 1
    pd.testing.assert_frame_equal(_gold(nba, "team_game"), before)
    assert "no hay partidos en Bronze" in capsys.readouterr().out


def test_sport_is_required():
    with pytest.raises(SystemExit):
        rebuild.main([])
