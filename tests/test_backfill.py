"""Backfill pausado: un 429 detiene la corrida y se informa."""
from tests._http_fakes import FakeResp, FakeSession


def test_backfill_stops_and_reports_on_429(fixture_json, fresh_dbs, monkeypatch):
    from analysis import strength
    from sports.http import ApiClient, Pacer
    from tools import backfill

    games = fixture_json("results_team_131.json")["games"]
    monkeypatch.setattr(strength, "fetch_team_history", lambda tid, target, client=None: games)
    monkeypatch.setattr(strength, "_PROBLEMS", {})
    session = FakeSession([FakeResp(429)])
    done, stopped = backfill.run_backfill(131, 3, 2, ApiClient(0, 100, session=session, pacer=Pacer(0.0)))
    assert done == 0 and "429" in stopped and len(session.calls) == 1


def test_backfill_blocked_on_the_first_listing_says_so(fresh_dbs, monkeypatch):
    """Con la fuente limitada desde el comienzo no termina como si no hubiera partidos."""
    from analysis import strength
    from sports.http import ApiClient, Pacer
    from tools import backfill

    monkeypatch.setattr(strength, "_PROBLEMS", {})
    session = FakeSession([FakeResp(429)])
    done, stopped = backfill.run_backfill(131, 3, 2, ApiClient(0, 100, session=session, pacer=Pacer(0.0)))
    assert done == 0 and stopped and "429" in stopped and len(session.calls) == 1


def test_backfill_takes_official_matches(fresh_dbs, monkeypatch):
    import main
    from analysis import strength
    from sports.http import ApiClient, Pacer
    from tests.test_team_history import _game
    from tools import backfill

    asked = []
    games = [_game(0), _game(1, "Partido Amistoso"), _game(2), _game(3)]
    monkeypatch.setattr(strength, "fetch_team_history", lambda tid, target, client=None: games)
    monkeypatch.setattr(strength, "_PROBLEMS", {})
    monkeypatch.setattr(main, "process_team_matches", lambda tid, games, match_ids, client: asked.append((tid, match_ids)) or 1)
    done, stopped = backfill.run_backfill(131, 2, 2, ApiClient(0, 100, session=FakeSession([]), pacer=Pacer(0.0)))
    assert (done, stopped) == (2, None) and asked == [(131, [1000, 1001, 1002]), (7, [1000, 1001, 1002])]
