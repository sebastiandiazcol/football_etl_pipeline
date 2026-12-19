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
    from tests.test_pipeline import _gold, _odds_result, _run

    calls = []
    monkeypatch.setattr(R, "save_raw", lambda sport, mid, odds: calls.append((sport, mid)) or 2)
    _gold(fixture_json, fresh_dbs)
    _run(fixture_json, odds_fetcher=lambda *a, **k: _odds_result(), is_scheduled=True, match_id=4732607)
    assert calls == [("football", 4732607)]


def test_sport_odds_keep_and_save_full_response(sport_json, fresh_dbs):
    from analysis import odds_raw as R
    from tests.test_sports_odds_store import START, _odds

    cfg, ev, o = _odds(sport_json, "nhl", START)
    assert set(o.raw["responses"]) == {"rsico", "betplay"}
    assert o.raw["responses"]["rsico"] == sport_json("kambi_nhl_event_rsico.json")
    assert R.save_raw("nhl", 555, o) == 2
    assert R.load_raw("nhl", 555)[0]["raw"]["event"]["id"] == ev["id"]
