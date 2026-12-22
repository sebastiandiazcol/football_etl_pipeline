"""Periodo, familia, línea y lado de una clave de mercado, y cómo quedan en las cuotas guardadas."""
import pandas as pd
import pytest
from sqlalchemy import create_engine, inspect, text

from analysis import odds, tracking
from analysis import reference_football as rf
from core.market_key import split_market_key


@pytest.mark.parametrize("key, expected", [
    ("ft.ou.2.5.over", ("FT", "ou", 2.5, "over")),
    ("ht.btts.yes", ("1T", "btts", None, "yes")),
    ("2h.away_totals.0.5.over", ("2T", "away_totals", 0.5, "over")),
    ("ft.ah.-1.5.home", ("FT", "ah", -1.5, "home")),
    ("ft.h3w.-1.X", ("FT", "h3w", -1.0, "X")),
    ("ht.dc.1X", ("1T", "dc", None, "1X")),
    ("htft.ht_ft.2/2", ("1T/FT", "ht_ft", None, "2/2")),
    ("count.corners_total_ht.4.5.over", ("1T", "corners_total", 4.5, "over")),
    ("count.cards_1x2_2h.X", ("2T", "cards_1x2", None, "X")),
    ("count.red_card.yes", ("FT", "red_card", None, "yes")),
    ("player.goal.diego moreira.2", ("FT", "player_goal", 2.0, None)),
])
def test_split_market_key(key, expected):
    d = split_market_key(key)
    assert (d["period"], d["family"], d["line"], d["side"]) == expected


@pytest.mark.parametrize("key", ["", "algo", "ft", "ft.ou.x.over", "player.goal.alguien.mucho"])
def test_unknown_key_has_no_period_or_line(key):
    d = split_market_key(key)
    assert d["period"] is None and d["line"] is None


def test_every_key_of_both_houses_splits_with_the_line_of_the_house(fixture_json):
    event = fixture_json("kambi_event_1028946550.json")
    kambi = odds.parse_offers(event["betOffers"], "Bayer Leverkusen", "Beşiktaş", "Rushbet")
    kambi = kambi[kambi["mapped"]]
    assert len(kambi) > 200
    for r in kambi.itertuples(index=False):
        d = split_market_key(r.market_key)
        assert d["period"], r.market_key
        if pd.notna(r.line):
            assert abs(d["line"]) == abs(r.line), r.market_key
    bwin = rf.parse(fixture_json("bwin_futbol.json"))
    assert len(bwin) > 30 and all(split_market_key(k)["period"] for k in bwin["market_key"])


def _snapshot(engine):
    with engine.connect() as conn:
        return conn.execute(text("SELECT market_key, period, line FROM odds_snapshot ORDER BY id")).fetchall()


def test_snapshot_rows_store_period_and_line(fresh_dbs):
    frame = pd.DataFrame([{"house": "Rushbet", "market_key": k, "odd": 1.9, "mapped": True}
                          for k in ("ft.ou.2.5.over", "ht.btts.yes", "clave rara")])
    assert tracking.log_odds_snapshot(1, frame) == 3                     # una clave rara no pierde la cuota
    assert [tuple(r) for r in _snapshot(fresh_dbs.engine_gold)] == [
        ("ft.ou.2.5.over", "FT", 2.5), ("ht.btts.yes", "1T", None), ("clave rara", None, None)]


def test_old_prices_get_their_period_and_line(fresh_dbs):
    """Las guardadas antes de tener las columnas, y las que se unan desde otra base."""
    with fresh_dbs.engine_gold.begin() as conn:
        conn.execute(text("INSERT INTO odds_snapshot (match_id, house, market_key, odd, fetched_at) VALUES "
                          "(1, 'BetPlay', 'ft.ou.2.5.over', 1.9, 'a'), (2, 'BetPlay', 'ft.ou.2.5.over', 1.8, 'b'), "
                          "(1, 'BetPlay', 'ht.btts.yes', 2.0, 'c'), (1, 'BetPlay', 'clave rara', 3.0, 'd')"))
    assert tracking.fill_snapshot_lines(fresh_dbs.engine_gold) == 3
    assert [tuple(r)[1:] for r in _snapshot(fresh_dbs.engine_gold)] == [("FT", 2.5), ("FT", 2.5), ("1T", None), (None, None)]
    assert tracking.fill_snapshot_lines(fresh_dbs.engine_gold) == 0


def test_external_base_gets_the_new_columns(fresh_dbs, monkeypatch):
    """La base externa ya tiene la tabla sin esas columnas: se agregan y las cuotas viejas siguen ahí."""
    from db import database, migrations

    remote = create_engine("sqlite://")
    with remote.begin() as conn:
        conn.execute(text("CREATE TABLE odds_snapshot (id INTEGER PRIMARY KEY, match_id INTEGER, house VARCHAR, market_key VARCHAR, "
                          "odd FLOAT, fetched_at VARCHAR)"))
        conn.execute(text("INSERT INTO odds_snapshot VALUES (1, 7, 'BetPlay', 'ft.ou.2.5.over', 1.9, 'a')"))
    monkeypatch.setattr(database, "engine_tracking", remote)
    monkeypatch.setattr(database, "tracking_schema_engine", lambda: remote)
    monkeypatch.setattr(migrations, "_tracking_ready", None)
    migrations.ensure_tracking_schema()
    assert {"period", "line"} <= {c["name"] for c in inspect(remote).get_columns("odds_snapshot")}
    with remote.connect() as conn:
        assert conn.execute(text("SELECT odd FROM odds_snapshot")).scalar() == 1.9
