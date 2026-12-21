"""Captura de la cuota de cierre de los partidos que el usuario ya analizó (`tools/capture_odds.py`)."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from analysis import odds, reference_football, tracking
from tools import capture_odds as cap

NOW = datetime(2026, 12, 21, 19, 30, tzinfo=timezone.utc)
KICK = datetime(2026, 12, 21, 20, 0, tzinfo=timezone.utc)


@pytest.fixture
def base(monkeypatch):
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with eng.begin() as c:
        c.execute(text("CREATE TABLE odds_snapshot (id INTEGER PRIMARY KEY, match_id INTEGER, house TEXT, market_key TEXT, odd REAL, fetched_at TEXT)"))
        c.execute(text("CREATE TABLE prediction_log (match_id INTEGER, fixture_date TEXT, settled_at TEXT)"))
        c.execute(text("CREATE TABLE nba_odds_snapshot (game_id INTEGER, start_utc TEXT)"))
        c.execute(text("INSERT INTO prediction_log VALUES (1,'2026-12-21T15:00:00',NULL),(1,'2026-12-21T15:00:00',NULL),"
                       "(2,'2026-12-21T09:00:00',NULL),(3,'2026-12-22T15:00:00',NULL)"))
        c.execute(text("INSERT INTO nba_odds_snapshot VALUES (9,'2026-12-21T20:30:00Z'),(8,'2026-12-20T20:30:00Z')"))
    monkeypatch.setattr(tracking, "_tracking_engine", lambda: eng)
    return eng


def _detail(status=2, start="2026-12-21T15:00:00-05:00"):
    return {"game": {"id": 1, "statusGroup": status, "startTime": start, "competitionDisplayName": "España, LaLiga",
                     "homeCompetitor": {"id": 10, "name": "Athletic Club"}, "awayCompetitor": {"id": 11, "name": "Real Betis"}}}


def _result(price=1.9):
    df = pd.DataFrame([{"house": "Rushbet", "market_key": "ft.1x2.1", "odd": price, "mapped": True}])
    return odds.OddsResult("ok", 5, "x", 1.0, [], df, NOW)


def test_only_analysed_matches_about_to_start(base):
    assert cap.upcoming(base, NOW, 75) == [("football", 1, KICK), ("nba", 9, KICK + timedelta(minutes=30))]


def test_close_is_saved_even_if_the_price_did_not_move(base, monkeypatch):
    asked = {}

    def fake(home, away, start, **k):
        asked.update(k, home=home, start=start)
        return _result()

    monkeypatch.setattr(odds, "get_odds", fake)
    monkeypatch.setattr(reference_football, "fetch", lambda game_id, client=None: reference_football.parse(None))
    tracking.log_odds_snapshot(1, pd.DataFrame([{"house": "Rushbet", "market_key": k, "odd": 1.9, "mapped": True}
                                                for k in ("ft.1x2.1", "player.goal.nico williams.1")]))
    text_ = cap.capture_football(1, lambda: KICK - timedelta(minutes=8), detail=_detail())
    assert "1 cuotas" in text_ and asked["competition"] == "España, LaLiga" and asked["start"] == KICK
    assert asked["player_names"] == ["nico williams"]                       # los nombres ya guardados bastan para emparejar
    assert len(tracking.odds_history(1)) == 3


@pytest.mark.parametrize("detail", [_detail(status=3), _detail(start="2026-12-23T15:00:00-05:00"), None])
def test_started_postponed_or_unreadable_match_is_not_captured(base, monkeypatch, detail):
    monkeypatch.setattr(odds, "get_odds", lambda *a, **k: pytest.fail("no debe consultar"))
    assert "sin captura" in cap.capture_football(1, lambda: KICK - timedelta(minutes=8), detail=detail)


def test_price_answered_after_kickoff_is_discarded(base, monkeypatch):
    times = iter([KICK - timedelta(minutes=1), KICK + timedelta(seconds=5)])
    monkeypatch.setattr(odds, "get_odds", lambda *a, **k: _result())
    monkeypatch.setattr(reference_football, "fetch", lambda *a, **k: None)
    assert "sin captura" in cap.capture_football(1, lambda: next(times), detail=_detail())
    assert tracking.odds_history(1).empty


def test_run_waits_until_minutes_before_each_kickoff(base, monkeypatch):
    clock = [NOW]
    done = []
    monkeypatch.setattr(cap, "capture", lambda sport, mid, now: done.append((sport, mid, now())) or "ok")
    monkeypatch.setattr(cap, "_sleep", lambda s: clock.__setitem__(0, clock[0] + timedelta(seconds=s)))
    assert cap.run(base, 75, 8, lambda: clock[0]) == 0
    assert done == [("football", 1, KICK - timedelta(minutes=8)), ("nba", 9, KICK + timedelta(minutes=22))]


def test_one_failure_does_not_stop_the_rest_and_hides_the_connection(base, monkeypatch, capsys):
    def boom(sport, mid, now):
        raise RuntimeError("postgresql://u:clave@ep-x.neon.tech/db")

    monkeypatch.setattr(cap, "capture", boom)
    monkeypatch.setattr(cap, "_sleep", lambda s: None)
    assert cap.run(base, 75, 8, lambda: NOW) == 1
    out = capsys.readouterr().out
    assert out.count("falló") == 2 and "clave" not in out and "neon.tech" not in out
