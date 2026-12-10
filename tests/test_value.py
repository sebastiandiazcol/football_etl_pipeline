import numpy as np
import pandas as pd

from analysis import odds as O
from analysis import value as V


def _markets(rows):
    base = {"family": "resultado", "period": "Final", "label": "x", "p05": np.nan, "p95": np.nan, "tier": "Media",
            "variant": "mezcla", "ranked": True}
    return pd.DataFrame([dict(base, **r) for r in rows])


def _odds(rows):
    base = {"house": "Rushbet", "line": np.nan, "fair_market": np.nan, "overround": np.nan, "offer_id": 1,
            "criterion": "c", "mapped": True, "approx": False, "status": "OPEN"}
    out = pd.DataFrame([dict(base, **r) for r in rows], columns=O.ODDS_COLUMNS)
    out["implied"] = 1.0 / out["odd"]
    return out


def test_value_flags():
    markets = _markets([
        {"market_key": "ft.1x2.1", "prob": .60, "p05": .55},
        {"market_key": "ft.1x2.2", "prob": .60, "p05": .45},
        {"market_key": "ft.1x2.X", "prob": .70, "p05": .60},
        {"market_key": "ft.btts.yes", "prob": .60, "p05": .55, "tier": "Baja"},
        {"market_key": "count.cards_total.4.5.over", "prob": .60, "p05": .55, "family": "tarjetas"},
    ])
    odds = _odds([
        {"market_key": "ft.1x2.1", "odd": 2.0, "fair_market": .48},
        {"market_key": "ft.1x2.2", "odd": 1.8, "fair_market": .55},
        {"market_key": "ft.1x2.X", "odd": 2.0, "fair_market": .50},
        {"market_key": "ft.btts.yes", "odd": 2.0, "fair_market": .50},
        {"market_key": "count.cards_total.4.5.over", "odd": 2.0, "fair_market": .50, "approx": True},
    ])
    t = V.value_table(markets, odds).set_index("market_key")
    assert list(V.value_table(markets, odds).columns) == V.VALUE_COLUMNS
    assert t.loc["ft.1x2.1", "flag"] == "Valor firme"
    assert abs(t.loc["ft.1x2.1", "ev"] - 0.20) < 1e-9 and abs(t.loc["ft.1x2.1", "ev_low"] - 0.10) < 1e-9
    assert abs(t.loc["ft.1x2.1", "edge"] - 0.12) < 1e-9
    assert t.loc["ft.1x2.2", "flag"] == "Valor posible"
    assert t.loc["ft.1x2.X", "flag"] == "Revisar"
    assert t.loc["ft.btts.yes", "flag"] == "Sin valor"
    assert t.loc["count.cards_total.4.5.over", "flag"] == "Valor posible"
    assert t.loc["ft.1x2.1", "kelly_quarter"] > 0
    assert (t["kelly_quarter"] >= 0).all()


def test_nan_p05_never_firm_and_missing_columns_tolerated():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .60, "p05": np.nan}])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.0, "fair_market": .55}])
    assert V.value_table(markets, odds).iloc[0]["flag"] != "Valor firme"
    bare = markets.drop(columns=["p05", "tier"])
    r = V.value_table(bare, odds).iloc[0]
    assert r["flag"] == "Sin valor" and np.isnan(r["p05"]) and r["tier"] == "Baja"


def test_tied_best_odd_deterministic_and_duplicates_collapse():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .55, "p05": .5}])
    rows = [{"market_key": "ft.1x2.1", "odd": 2.0, "house": "Rushbet"},
            {"market_key": "ft.1x2.1", "odd": 2.0, "house": "BetPlay", "offer_id": 2}]
    for order in (rows, rows[::-1]):
        assert V.value_table(markets, _odds(order)).iloc[0]["house"] == "BetPlay"
    dup = _odds([{"market_key": "ft.1x2.1", "odd": 1.8, "house": "Rushbet"},
                 {"market_key": "ft.1x2.1", "odd": 1.95, "house": "Rushbet", "offer_id": 3}])
    t = V.value_table(markets, dup)
    assert len(t) == 1 and t.iloc[0]["odd"] == 1.95 and t.iloc[0]["odd_rushbet"] == 1.95


def test_blend_uses_implied_when_no_fair_market():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .60, "p05": .45}])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.0}])
    row = V.value_table(markets, odds).iloc[0]
    assert abs(row["prob_blend"] - 0.55) < 1e-9 and np.isnan(row["fair_market"])


def test_best_odd_across_houses():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .55, "p05": .5}])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 1.9, "house": "Rushbet"},
                  {"market_key": "ft.1x2.1", "odd": 2.1, "house": "BetPlay", "offer_id": 2}])
    t = V.value_table(markets, odds)
    assert len(t) == 1
    r = t.iloc[0]
    assert r["odd"] == 2.1 and r["house"] == "BetPlay" and r["odd_rushbet"] == 1.9 and r["odd_betplay"] == 2.1


def test_odds_without_model_row_ignored_and_model_without_odds_absent():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .5}, {"market_key": "ft.1x2.2", "prob": .3}])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.0}, {"market_key": "ft.btts.yes", "odd": 1.8}])
    assert list(V.value_table(markets, odds)["market_key"]) == ["ft.1x2.1"]
    assert V.value_table(markets, None).empty
    assert list(V.value_table(markets, None).columns) == V.VALUE_COLUMNS


def test_non_mezcla_rows_ignored():
    markets = _markets([{"market_key": "ft.1x2.1", "prob": .5, "variant": "goles"}])
    assert V.value_table(markets, _odds([{"market_key": "ft.1x2.1", "odd": 2.0}])).empty


def test_blue_oceans_only_niche():
    markets = _markets([
        {"market_key": "ft.1x2.1", "prob": .60, "p05": .55},
        {"market_key": "count.corners_total.9.5.over", "prob": .60, "p05": .55, "family": "corners"},
        {"market_key": "count.corners_total.8.5.over", "prob": .65, "p05": .62, "family": "corners"},
        {"market_key": "count.shots_total.20.5.over", "prob": .65, "family": "tiros"},
    ])
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.0, "fair_market": .5},
                  {"market_key": "count.corners_total.9.5.over", "odd": 2.0, "fair_market": .5},
                  {"market_key": "count.corners_total.8.5.over", "odd": 2.0, "fair_market": .55},
                  {"market_key": "count.shots_total.20.5.over", "odd": 2.0, "fair_market": .55}])
    t = V.value_table(markets, odds)
    b = V.blue_oceans(t)
    assert list(b["market_key"]) == ["count.corners_total.8.5.over", "count.corners_total.9.5.over",
                                     "count.shots_total.20.5.over"]
    assert set(b["flag"]) <= {"Valor firme", "Valor posible"}
    assert len(V.blue_oceans(t, top=1)) == 1


def test_unmapped_offers():
    odds = _odds([{"market_key": "ft.1x2.1", "odd": 2.0},
                  {"market_key": None, "odd": 3.0, "mapped": False, "criterion": "Mercado raro | A"}])
    u = V.unmapped_offers(odds)
    assert list(u.columns) == ["house", "criterion", "odd"] and list(u["criterion"]) == ["Mercado raro | A"]
    assert V.unmapped_offers(None).empty


def test_player_keys_family():
    markets = _markets([{"market_key": "player.goal.messi.1", "prob": .4, "p05": .3}])
    odds = _odds([{"market_key": "player.goal.messi.1", "odd": 3.0, "fair_market": .3}])
    r = V.value_table(markets, odds).iloc[0]
    assert r["family"] == "jugadores" and r["niche"]
