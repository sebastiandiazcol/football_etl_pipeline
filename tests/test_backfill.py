"""Backfill pausado: un 429 detiene la corrida y se informa."""
from tests._http_fakes import FakeResp, FakeSession


def test_backfill_stops_and_reports_on_429(fixture_json, fresh_dbs, monkeypatch):
    from analysis import strength
    from sports.http import ApiClient, Pacer
    from tools import backfill

    games = fixture_json("results_team_131.json")["games"]
    monkeypatch.setattr(strength, "fetch_team_results", lambda tid, timeout=15, **kw: games)
    session = FakeSession([FakeResp(429)])
    done, stopped = backfill.run_backfill(131, 3, 2, ApiClient(0, 100, session=session, pacer=Pacer(0.0)))
    assert done == 0 and "429" in stopped and len(session.calls) == 1
