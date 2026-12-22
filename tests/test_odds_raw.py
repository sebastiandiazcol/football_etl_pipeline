"""Punto 4: guardar la respuesta completa de cada consulta de cuotas para repetir una prueba después."""
from datetime import datetime, timezone

import pandas as pd

from analysis import odds as O

KICK = datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc)


def _event_json(fixture_json):
    return fixture_json("kambi_event_1028946550.json")


def _list(ev):
    e = ev["events"][0]
    return [{**e, "start": "2026-12-10T20:00:00Z", "state": "NOT_STARTED"}]


def test_get_odds_keeps_full_response_per_house(fixture_json):
    ev = _event_json(fixture_json)
    lst = _list(ev)
    e = lst[0]
    res = O.get_odds(e["homeName"], e["awayName"], KICK, list_fetcher=lambda op: lst, offers_fetcher=lambda op, i: ev)
    assert res.status == O.STATUS_OK
    assert set(res.raw["responses"]) == {"Rushbet", "BetPlay"} and res.raw["responses"]["Rushbet"] == ev
    assert res.raw["event"]["id"] == e["id"]


def test_save_load_and_replay_raw(fixture_json, fresh_dbs):
    from analysis import odds_raw as R

    ev = _event_json(fixture_json)
    lst = _list(ev)
    e = lst[0]
    res = O.get_odds(e["homeName"], e["awayName"], KICK, list_fetcher=lambda op: lst, offers_fetcher=lambda op, i: ev)
    assert R.save_raw("football", 77, res) == 2
    stored = R.load_raw("football", 77)
    assert len(stored) == 1 and stored[0]["raw"]["responses"]["BetPlay"] == ev
    again = R.replay_football(stored[0])
    cols = ["house", "market_key", "odd"]
    a = res.odds[cols].sort_values(cols).reset_index(drop=True)
    b = again.odds[cols].sort_values(cols).reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b)
    assert again.fetched_at == res.fetched_at.replace(microsecond=0) or abs((again.fetched_at - res.fetched_at).total_seconds()) < 1


def test_no_raw_saved_without_odds(fresh_dbs):
    from analysis import odds_raw as R

    assert R.save_raw("football", 77, O.OddsResult(O.STATUS_NO_MATCH)) == 0
    assert R.load_raw("football", 77) == []


def test_pipeline_saves_raw_response_when_logging(fixture_json, fresh_dbs, monkeypatch):
    from analysis import odds_raw as R
    from tests.test_pipeline import TWO_HOURS_BEFORE, _gold, _odds_result, _run

    calls = []
    monkeypatch.setattr(R, "save_raw", lambda sport, mid, odds, *a, **k: calls.append((sport, mid)) or 2)
    _gold(fixture_json, fresh_dbs)
    _run(fixture_json, odds_fetcher=lambda *a, **k: _odds_result(), is_scheduled=True, match_id=4732607, now=TWO_HOURS_BEFORE)
    assert calls == [("football", 4732607)]


def test_sport_odds_keep_and_save_full_response(sport_json, fresh_dbs):
    from analysis import odds_raw as R
    from tests.test_sports_odds_store import START, _odds

    cfg, ev, o = _odds(sport_json, "nhl", START)
    assert set(o.raw["responses"]) == {"rsico", "betplay"}
    assert o.raw["responses"]["rsico"] == sport_json("kambi_nhl_event_rsico.json")
    assert R.save_raw("nhl", 555, o) == 2
    assert R.load_raw("nhl", 555)[0]["raw"]["event"]["id"] == ev["id"]


def _fake(at, ev=None):
    res = O.OddsResult(O.STATUS_OK, 5, "A - B", fetched_at=at)
    res.raw = {"event": {"id": 5}, "responses": {"Rushbet": ev or {"betOffers": [1]}, "BetPlay": ev or {"betOffers": [2]}}}
    return res


def test_keeps_first_and_last_before_kickoff(fresh_dbs):
    from datetime import timedelta

    from analysis import odds_raw as R

    t0 = KICK - timedelta(hours=6)
    for h in (0, 2, 4, 5.5, 7):                 # la de +7 h es después del inicio (KICK = t0 + 6 h)
        R.save_raw("football", 77, _fake(t0 + timedelta(hours=h)), kickoff_utc=KICK, now=t0 + timedelta(hours=h))
    kept = [q["fetched_at"] for q in R.load_raw("football", 77)]
    assert kept == [t0, t0 + timedelta(hours=5.5)]


def test_purges_full_json_after_30_days_but_not_extracted_odds(fresh_dbs):
    from datetime import timedelta

    from sqlalchemy import text

    from analysis import odds_raw as R
    from db import database

    old = KICK - timedelta(days=40)
    R.save_raw("football", 1, _fake(old), kickoff_utc=old + timedelta(hours=2), now=old)
    with database.engine_tracking.begin() as c:
        c.execute(text("CREATE TABLE IF NOT EXISTS odds_snapshot (match_id INTEGER, house TEXT, market_key TEXT, odd REAL, fetched_at TEXT)"))
        c.execute(text("INSERT INTO odds_snapshot (match_id, house, market_key, odd, fetched_at) VALUES (1, 'Rushbet', 'ft.ou.2.5.over', 2.0, :t)"), {"t": old.isoformat()})
    R.save_raw("football", 2, _fake(KICK - timedelta(hours=1)), kickoff_utc=KICK, now=KICK - timedelta(hours=1))
    assert R.load_raw("football", 1) == [] and len(R.load_raw("football", 2)) == 1
    with database.engine_tracking.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM odds_snapshot WHERE match_id = 1")).scalar() == 1
    assert R.keep_days("football") == 30 and R.keep_days("nhl") == 30
