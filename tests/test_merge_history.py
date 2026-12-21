"""Unir dos historiales (la base que se quedó sin cuota y la nueva) sin borrar ni duplicar."""
import pandas as pd
import pytest
from sqlalchemy import create_engine

from tools.merge_history import merge_all, merge_table


@pytest.fixture
def two(tmp_path):
    a, b = (create_engine(f"sqlite:///{(tmp_path / n).as_posix()}") for n in ("a.db", "b.db"))
    yield a, b
    a.dispose()
    b.dispose()


def _log(rows):
    return pd.DataFrame(rows, columns=["id", "match_id", "market_key", "prob", "outcome", "settled_at"])


def test_only_missing_rows_are_added(two):
    a, b = two
    _log([(1, 10, "x", .5, 1, "t"), (2, 10, "y", .4, None, None)]).to_sql("prediction_log", a, index=False)
    _log([(1, 10, "x", .9, 0, "t0"), (2, 20, "z", .3, None, None)]).to_sql("prediction_log", b, index=False)
    assert merge_table(a, b, "prediction_log", dry_run=True) == {"source": 2, "added": 1, "settled": 0}
    assert len(pd.read_sql("select * from prediction_log", b)) == 2            # --dry-run no escribe
    assert merge_table(a, b, "prediction_log")["added"] == 1
    out = pd.read_sql("select * from prediction_log", b).set_index(["match_id", "market_key"])
    assert len(out) == 3 and out.loc[(10, "x"), "prob"] == .9 and out.loc[(10, "x"), "outcome"] == 0   # no pisa
    assert merge_table(a, b, "prediction_log")["added"] == 0                   # repetir no duplica
    assert len(pd.read_sql("select * from prediction_log", a)) == 2            # el origen no se toca


def test_open_rows_take_the_result_from_the_source(two):
    a, b = two
    _log([(1, 10, "x", .5, 1, "t")]).to_sql("prediction_log", a, index=False)
    _log([(1, 10, "x", .5, None, None)]).to_sql("prediction_log", b, index=False)
    assert merge_table(a, b, "prediction_log")["settled"] == 1
    row = pd.read_sql("select * from prediction_log", b).iloc[0]
    assert int(row.outcome) == 1 and row.settled_at == "t"


def test_missing_table_is_created_and_absent_ones_ignored(two):
    a, b = two
    pd.DataFrame({"game_id": [1, 1], "team_id": [5, 6], "pts": [100.0, None]}).to_sql("nba_team_game", a, index=False)
    assert merge_all(a, b) == {"nba_team_game": {"source": 2, "added": 2, "settled": 0}}
    assert pd.read_sql("select pts from nba_team_game", b)["pts"].isna().sum() == 1


def test_dates_match_between_postgres_and_sqlite():
    """Postgres devuelve la fecha como Timestamp y SQLite como texto: la segunda copia duplicaba las bajas de NBA/NHL."""
    from datetime import datetime, timezone

    from tools.merge_history import _norm

    same = ["2026-12-18 14:11:01.214050", "2026-12-18T14:11:01.214050", "2026-12-18T09:11:01.214050-05:00",
            pd.Timestamp("2026-12-18 14:11:01.214050"), datetime(2026, 12, 18, 14, 11, 1, 214050, tzinfo=timezone.utc)]
    assert len({_norm(v) for v in same}) == 1
    assert _norm("2026-12-18 14:11:01") == _norm(pd.Timestamp("2026-12-18 14:11:01"))
    assert _norm("2026-12-18 14:11:01.1") != _norm("2026-12-18 14:11:01.2")       # dos capturas distintas no se funden
    assert _norm("ft.btts.yes") == "ft.btts.yes" and _norm("2026-12-18") == "2026-12-18"


def test_copy_with_real_date_columns_can_be_repeated(two):
    a, b = two
    pd.DataFrame({"game_id": [1, 1], "player_id": [5, 6], "status_text": ["Missing", "Doubtful"],
                  "fetched_at": pd.to_datetime(["2026-12-18 14:11:01.214050"] * 2)}).to_sql("nba_availability", a, index=False)
    assert merge_table(a, b, "nba_availability")["added"] == 2
    assert merge_table(a, b, "nba_availability")["added"] == 0
    assert merge_table(b, a, "nba_availability")["added"] == 0
