"""Liquidación automática: baja, liquida, reintenta y guarda el cierre sin intervención."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
from sqlalchemy import text

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def _detail(group=4, score=2, status="Finalizado"):
    return lambda mid: {"game": {"statusGroup": group, "statusText": status, "homeCompetitor": {"score": score}}}


def _pending(match_id, when="2026-12-06T06:30:00", key="ft.ou.2.5.over", odd=1.9):
    from db import database

    with database.engine_tracking.begin() as conn:
        conn.execute(text("INSERT INTO prediction_log (match_id, market_key, label, family, prob, odd, house, fair_market, fixture_date, "
                          "home_name, away_name, created_at) VALUES (:m, :k, 'x', 'goles', .55, :o, 'Rushbet', .5, :d, 'A', 'B', "
                          "'2026-12-05T10:00:00')"), {"m": match_id, "k": key, "o": odd, "d": when})
        conn.execute(text("INSERT INTO odds_snapshot (match_id, house, market_key, odd, fetched_at) VALUES (:m, 'Rushbet', :k, 1.9, "
                          "'2026-12-05T10:00:00'), (:m, 'Rushbet', :k, 1.8, '2026-12-06T11:20:00'), (:m, 'Rushbet', :k, 1.1, "
                          "'2026-12-06T12:30:00')"), {"m": match_id, "k": key})


def _gold_row(match_id):
    from db.database import engine_gold

    with engine_gold.begin() as conn:
        conn.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, date_key, goals_for, goals_against) "
                          "VALUES (:m, 1, 2, 1, 20261206, 2, 1)"), {"m": match_id})


def _reference(mid):
    return pd.DataFrame([dict(house="bwin", market_key="ft.ou.2.5.over", odd=1.85, opening=1.9, fair=.52)])


@pytest.fixture
def base(fresh_dbs):
    from analysis import selection_log
    from db import database
    from db.migrations import ensure_tracking_schema

    ensure_tracking_schema()
    selection_log._engine()
    with database.engine_tracking.begin() as conn:                # la base es la misma en toda la sesión de pruebas
        for table in ("settle_attempts", "closing_price"):
            conn.execute(text(f"DROP TABLE IF EXISTS {table}"))
    return database.engine_tracking


def test_downloads_settles_and_saves_closing(base):
    from core import settle

    _pending(501)
    rep = settle.settle_football(base, now=NOW, detail=_detail(), download=_gold_row, reference=_reference)
    assert (rep.settled_matches, rep.settled_rows, rep.failed) == (1, 1, {})
    with base.connect() as conn:
        assert conn.execute(text("SELECT outcome FROM prediction_log WHERE match_id = 501")).scalar() == 1
        close = {h: (o, m) for h, o, m in conn.execute(text("SELECT house, odd, minutes_before FROM closing_price"))}
    assert close == {"Rushbet": (1.8, 10.0), "bwin": (1.85, None)}          # 11:20 frente a las 11:30 UTC; la de después no cuenta


def test_closing_saved_for_every_stored_market(base):
    """También los mercados sin predicción ni selección, de las tres casas; lo guardado después del inicio no cuenta."""
    from core import settle

    _pending(503)
    with base.begin() as conn:
        conn.execute(text("INSERT INTO odds_snapshot (match_id, house, market_key, odd, fetched_at) VALUES "
                          "(503, 'BetPlay', 'count.corners_total.9.5.over', 1.7, '2026-12-06T11:00:00'), "
                          "(503, 'BetPlay', 'ft.btts.yes', 1.6, '2026-12-06T12:00:00')"))
    kick = pd.Timestamp("2026-12-06T11:30:00Z")
    reference = lambda mid: pd.DataFrame([dict(house="bwin", market_key="ft.dnb.1", odd=1.5, opening=1.6, fair=float("nan"))])
    rows = {(r["house"], r["market_key"]): r for r in settle.football_closing(base, 503, kick, reference)}
    assert set(rows) == {("Rushbet", "ft.ou.2.5.over"), ("BetPlay", "count.corners_total.9.5.over"), ("bwin", "ft.dnb.1")}
    assert rows[("BetPlay", "count.corners_total.9.5.over")]["minutes_before"] == 30.0
    assert rows[("bwin", "ft.dnb.1")]["fair"] is None                      # sin probabilidad justa: nulo, no NaN


def test_failure_is_retried_later_and_postponed_is_not_a_result(base):
    from core import settle

    _pending(502)
    calls = []
    rep = settle.settle_football(base, now=NOW, detail=_detail(score=-1, status="Aplazado"), download=calls.append, reference=_reference)
    assert rep.failed == {502: "sin resultado: Aplazado"} and not calls
    again = settle.settle_football(base, now=NOW + timedelta(minutes=30), detail=_detail(), download=_gold_row, reference=_reference)
    assert again.waiting == 1 and again.settled_matches == 0                # todavía no toca
    ok = settle.settle_football(base, now=NOW + timedelta(hours=2), detail=_detail(), download=_gold_row, reference=_reference)
    assert ok.settled_matches == 1
    with base.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM settle_attempts")).scalar() == 0


def test_one_broken_match_does_not_stop_the_rest(base):
    from core import settle

    _pending(503)
    _pending(504)

    def detail(mid):
        if mid == 503:
            raise TimeoutError
        return _detail()(mid)

    rep = settle.settle_football(base, now=NOW, detail=detail, download=_gold_row, reference=lambda m: pd.DataFrame())
    assert rep.settled_matches == 1 and rep.failed == {503: "falló: TimeoutError"}


def test_match_not_finished_yet_is_left_alone(base):
    from core import settle

    _pending(505, when="2026-12-09T05:30:00")                               # empezó hace hora y media
    assert settle.due_football(base, pd.Timestamp(NOW)) == []


def test_version_change_keeps_previous_history_apart():
    from analysis.tracking import NO_VERSION, by_version

    log = pd.DataFrame(dict(match_id=[1, 1, 2, 3], prob=[.6, .6, .5, .4], fair_market=[.5, .5, .5, None], outcome=[1, 0, 1, None],
                            model_version=[None, None, "futbol-v7", "futbol-v7"]))
    t = by_version(log, "futbol-v8")
    assert list(t["version"]) == ["futbol-v8", "futbol-v7", NO_VERSION] and list(t["n"]) == [0, 2, 2]
    assert list(t["settled"]) == [0, 1, 2] and bool(t["current"][0])


def test_settle_stops_on_429(base):
    from core import settle
    from sports.http import StopRun

    _pending(601)
    _pending(602)
    calls = []

    def download(mid):
        calls.append(mid)
        raise StopRun("365Scores pidió parar (HTTP 429)")

    rep = settle.settle_football(base, now=NOW, detail=_detail(), download=download, reference=_reference)
    assert rep.stopped and "429" in rep.stopped and len(calls) == 1 and rep.failed == {}
    with base.connect() as conn:                       # la parada no cuenta como intento fallido del partido
        assert conn.execute(text("SELECT COUNT(*) FROM settle_attempts")).scalar() == 0


def test_429_on_the_match_page_is_not_a_failed_attempt(base, monkeypatch):
    """El 429 llega al pedir la ficha: se para ahí y el partido no gasta uno de sus intentos."""
    from core import settle
    from tests._http_fakes import FakeResp, FakeSession

    _pending(603)
    _pending(604)
    session = FakeSession([FakeResp(429)])
    monkeypatch.setattr("sports.http.requests.Session", lambda: session)
    rep = settle.settle_football(base, now=NOW, download=lambda mid: None, reference=_reference)
    assert rep.stopped and "429" in rep.stopped and rep.failed == {} and len(session.calls) == 1
    with base.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM settle_attempts")).scalar() == 0
