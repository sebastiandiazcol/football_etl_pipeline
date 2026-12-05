import pandas as pd
from sqlalchemy import text

from tests.test_silver_to_gold import _gold


def test_sample_has_names_and_rank(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.loaders import existing_match_ids, load_team_sample

    df = load_team_sample(131, 10)
    assert list(df.opponent_name) == ["Real Sociedad"] and df.team_name.iloc[0] == "Real Madrid"
    assert df.competition_name.iloc[0] == "España, LaLiga" and df.rank_recent.iloc[0] == 0
    assert df.referee_name.iloc[0] == "José Sánchez"
    assert existing_match_ids(131) == {4750685}


def test_sample_excludes_selected_match(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.loaders import load_team_sample

    assert load_team_sample(131, 10, exclude_match_id=4750685).empty


def test_sample_null_date_last_and_truncate(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from db.database import engine_gold

    with engine_gold.begin() as c:
        c.execute(
            text(
                "INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against, date_key) "
                "VALUES (1, 131, 154, 1, 2, 0, NULL)"
            )
        )
        c.execute(
            text(
                "INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against, date_key) "
                "VALUES (2, 131, 154, 0, 1, 1, 20261120)"
            )
        )
    from analysis.loaders import load_team_sample

    df = load_team_sample(131, 2)
    assert list(df.match_id) == [2, 4750685] and list(df.rank_recent) == [1, 0]
