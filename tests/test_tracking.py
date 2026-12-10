import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

from analysis import tracking as T
from tests.test_value import _markets, _odds


def _home_row(**over):
    row = {"goals_for": 2, "goals_against": 1, "goals_ht_for": 1, "goals_ht_against": 0,
           "goals_2h_for": 1, "goals_2h_against": 1, "corners_for": 6, "corners_against": 3,
           "yellow_cards_for": 2, "yellow_cards_against": 3, "red_cards_for": 0, "red_cards_against": 0,
           "stats_missing": 0, "stats_missing_ht": 0, "stats_missing_2h": 0}
    row.update(over)
    return pd.Series(row)


@pytest.mark.parametrize("key,expected", [
    ("ft.1x2.1", 1), ("ft.1x2.X", 0), ("ft.ou.2.5.over", 1), ("ft.ou.3.5.over", 0), ("ft.ou.3.5.under", 1),
    ("ft.btts.yes", 1), ("ht.1x2.1", 1), ("2h.ou.0.5.over", 1), ("ft.ah.-1.home", None), ("ft.ah.-0.5.home", 1),
    ("ft.ah.-1.5.home", 0), ("ft.ah.-1.5.away", 1), ("ft.h3w.-1.X", 1), ("ft.h3w.-1.1", 0),
    ("count.corners_total.8.5.over", 1), ("count.corners_1x2.1", 1), ("count.cards_home.2.5.under", 1),
    ("count.cards_home.1.5.under", 0), ("count.corners_away.3.5.under", 1), ("htft.ht_ft.1/1", 1),
    ("htft.ht_ft.X/1", 0), ("ft.dnb.1", 1), ("ft.dc.X2", 0), ("ft.home_totals.1.5.over", 1),
    ("ft.clean_sheet.away", 0), ("ft.win_to_nil.home", 0), ("count.red_card.yes", 0), ("count.red_card.no", 1),
    ("htft.goal_both_halves.yes", 1), ("htft.both_halves.home", 0),
    ("player.goal.messi.1", None), ("ft.unknown.x", None),
])
def test_outcome_each_family(key, expected):
    assert T.outcome(key, _home_row()) == expected


def test_outcome_missing_stats_is_none():
    row = _home_row(stats_missing=1, stats_missing_ht=1)
    assert T.outcome("count.corners_total.8.5.over", row) is None
    assert T.outcome("count.corners_total_ht.4.5.over", row) is None
    assert T.outcome("count.corners_total_2h.4.5.over", row) is None  # columna ausente
    assert T.outcome("count.corners_total.8.5.over", _home_row(corners_for=np.nan)) is None
    assert T.outcome("ht.1x2.1", _home_row(goals_ht_for=None)) is None
    assert T.outcome("ft.1x2.1", row) == 1  # los goles no dependen de stats_missing


def _mk(match_id=10):
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .6, "p05": .5, "p95": .7, "ranked": True},
                        {"market_key": "ft.1x2.X", "prob": .2, "ranked": False},
                        {"market_key": "ft.btts.yes", "prob": .5, "ranked": False}])
    value = pd.DataFrame({"market_key": ["ft.btts.yes"], "odd": [1.9], "house": ["Rushbet"],
                          "fair_market": [.5], "flag": ["Sin valor"]})
    return markets, value


def _count(table="prediction_log"):
    from db.database import engine_gold
    with engine_gold.connect() as c:
        return c.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()


def test_log_only_scheduled_with_match_id(fresh_dbs):
    markets, value = _mk()
    assert T.log_predictions(10, "2026-12-20", "A", "B", markets, value, False) == 0
    assert T.log_predictions(None, "2026-12-20", "A", "B", markets, value, True) == 0
    assert _count() == 0
    assert T.log_predictions(10, "2026-12-20", "A", "B", markets, value, True) == 2  # rankeado + con cuota
    log = T.load_log().set_index("market_key")
    assert set(log.index) == {"ft.1x2.1", "ft.btts.yes"}
    assert log.loc["ft.btts.yes", "odd"] == 1.9 and log.loc["ft.btts.yes", "flag"] == "Sin valor"
    assert pd.isna(log.loc["ft.1x2.1", "odd"]) and pd.isna(log.loc["ft.1x2.1", "outcome"])


def test_relog_replaces(fresh_dbs):
    markets, value = _mk()
    T.log_predictions(10, "2026-12-20", "A", "B", markets, value, True)
    markets2 = markets.copy()
    markets2.loc[markets2.market_key == "ft.1x2.1", "prob"] = 0.65
    markets2 = markets2[markets2.market_key != "ft.btts.yes"]
    T.log_predictions(10, "2026-12-20", "A", "B", markets2, value.iloc[0:0], True)
    log = T.load_log()
    assert list(log["market_key"]) == ["ft.1x2.1"] and log["prob"].iloc[0] == 0.65


def test_settle_pending_sets_outcome(fresh_dbs):
    markets, value = _mk()
    T.log_predictions(10, "2026-12-20", "A", "B", markets, value, True)
    T.log_predictions(11, "2026-12-21", "C", "D", markets, value, True)
    assert T.settle_pending() == 0
    with fresh_dbs.engine_gold.begin() as c:
        c.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against, "
                       "goals_ht_for, goals_ht_against, goals_2h_for, goals_2h_against) "
                       "VALUES (10, 1, 2, 1, 2, 1, 1, 0, 1, 1)"))
        c.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against) "
                       "VALUES (10, 2, 1, 0, 1, 2)"))
    assert T.settle_pending() == 2
    log = T.load_log().set_index(["match_id", "market_key"])
    assert log.loc[(10, "ft.1x2.1"), "outcome"] == 1 and log.loc[(10, "ft.btts.yes"), "outcome"] == 1
    assert log.loc[(10, "ft.1x2.1"), "settled_at"]
    assert pd.isna(log.loc[(11, "ft.1x2.1"), "outcome"])
    assert T.settle_pending() == 0


def test_settle_skips_unplayed_home_row(fresh_dbs):
    markets, value = _mk()
    T.log_predictions(12, "2026-12-22", "E", "F", markets, value, True)
    with fresh_dbs.engine_gold.begin() as c:
        c.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against) "
                       "VALUES (12, 1, 2, 1, NULL, NULL)"))
    assert T.settle_pending() == 0
    assert T.load_log()["settled_at"].isna().all()


def test_odds_movement(fresh_dbs):
    first = _odds([{"market_key": "ft.1x2.1", "odd": 2.0}, {"market_key": None, "odd": 5.0, "mapped": False}])
    assert T.log_odds_snapshot(10, first) == 1
    assert T.log_odds_snapshot(10, first) == 0  # misma cuota que la última: no se repite
    assert T.log_odds_snapshot(None, first) == 0
    assert T.log_odds_snapshot(10, None) == 0
    T.log_odds_snapshot(10, _odds([{"market_key": "ft.1x2.1", "odd": 2.2}]))
    assert _count("odds_snapshot") == 2
    mv = T.odds_movement(10)
    assert list(mv.columns) == ["market_key", "house", "first_odd", "last_odd", "change_pct"]
    r = mv.iloc[0]
    assert r["first_odd"] == 2.0 and r["last_odd"] == 2.2 and abs(r["change_pct"] - 10.0) < 1e-9
    assert T.odds_movement(99).empty


def test_calibration_synthetic():
    log = pd.DataFrame({"prob": [0.7] * 100, "outcome": [1] * 70 + [0] * 30, "family": "resultado",
                        "odd": 2.0, "flag": "Valor posible"})
    cal = T.calibration(log)
    assert cal["n"] == 100 and abs(cal["brier"] - 0.21) < 1e-9
    b = cal["bins"]
    assert len(b) == 1 and abs(b.iloc[0]["observed"] - 0.7) < 1e-9 and abs(b.iloc[0]["expected"] - 0.7) < 1e-9
    assert b.iloc[0]["bin_low"] == pytest.approx(0.6) and b.iloc[0]["bin_high"] == pytest.approx(0.8)
    assert cal["log_loss"] == pytest.approx(-(0.7 * np.log(0.7) + 0.3 * np.log(0.3)))
    fam = cal["by_family"].iloc[0]
    assert fam["n"] == 100 and fam["hit_rate"] == pytest.approx(0.7) and fam["roi"] == pytest.approx(0.4)
    assert cal["by_flag"].iloc[0]["flag"] == "Valor posible"


def test_calibration_empty_and_unsettled():
    cal = T.calibration(pd.DataFrame(columns=["prob", "outcome", "family", "odd", "flag"]))
    assert cal["n"] == 0 and cal["brier"] is None and cal["log_loss"] is None and cal["bins"].empty
    cal = T.calibration(pd.DataFrame({"prob": [0.5], "outcome": [np.nan], "family": ["x"], "odd": [2.0], "flag": [None]}))
    assert cal["n"] == 0


def test_import_export_roundtrip(fresh_dbs, tmp_path):
    markets, value = _mk()
    T.log_predictions(10, "2026-12-20", "A", "B", markets, value, True)
    log = T.load_log()
    path = tmp_path / "log.csv"
    log.to_csv(path, index=False)
    with fresh_dbs.engine_gold.begin() as c:
        c.execute(text("DELETE FROM prediction_log"))
    assert T.import_log(pd.read_csv(path)) == 2
    back = T.load_log()
    pd.testing.assert_frame_equal(back.sort_values("market_key").reset_index(drop=True),
                                  log.sort_values("market_key").reset_index(drop=True), check_dtype=False)
    assert T.import_log(pd.read_csv(path)) == 2 and _count() == 2  # idempotente
