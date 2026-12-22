"""Captura de la cuota de cierre de los partidos que el usuario ya analizó (`tools/capture_odds.py`)."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from analysis import odds, reference_football, tracking
from db.models.gold_models import OddsSnapshot
from tools import capture_odds as cap

NOW = datetime(2026, 12, 21, 19, 30, tzinfo=timezone.utc)
KICK = datetime(2026, 12, 21, 20, 0, tzinfo=timezone.utc)


@pytest.fixture
def base(monkeypatch):
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    OddsSnapshot.__table__.create(eng)
    with eng.begin() as c:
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
    assert cap.run(base, 75, 8, lambda: clock[0], exports=False) == 0
    assert done == [("football", 1, KICK - timedelta(minutes=8)), ("nba", 9, KICK + timedelta(minutes=22))]


def test_one_failure_does_not_stop_the_rest_and_hides_the_connection(base, monkeypatch, capsys):
    def boom(sport, mid, now):
        raise RuntimeError("postgresql://u:clave@ep-x.neon.tech/db")

    monkeypatch.setattr(cap, "capture", boom)
    monkeypatch.setattr(cap, "_sleep", lambda s: None)
    assert cap.run(base, 75, 8, lambda: NOW, exports=False) == 1
    out = capsys.readouterr().out
    assert out.count("falló") == 2 and "clave" not in out and "neon.tech" not in out


def test_file_is_exported_again_until_the_official_lineup(base, monkeypatch):
    """Partido 1: a las 19:30 toca el intento de 30 min (probable), luego el de 15 (oficial) y al final el cierre."""
    clock, done = [NOW], []
    answers = {("football", 1): [("x", False), ("x", True)], ("nba", 9): [("x", True)]}

    def fake(sport, mid, kick, now):
        done.append(("archivo", sport, round((kick - now()).total_seconds() / 60)))
        return answers[(sport, mid)].pop(0)

    monkeypatch.setattr(cap, "reexport", fake)
    monkeypatch.setattr(cap, "capture", lambda sport, mid, now: done.append(("cierre", sport, None)) or "ok")
    monkeypatch.setattr(cap, "_sleep", lambda s: clock.__setitem__(0, clock[0] + timedelta(seconds=s)))
    assert cap.run(base, 75, 8, lambda: clock[0]) == 0
    assert done == [("archivo", "football", 30), ("archivo", "nba", 50), ("archivo", "football", 15), ("cierre", "football", None),
                    ("cierre", "nba", None)]


def test_stored_export_is_replaced_and_read_back(base):
    from core import exports

    out = lambda n: {"md": f"versión {n} ñ", "json": {"n": n}, "filenames": {"md": "a.md", "json": "datos_completos.json"}}  # noqa: E731
    assert exports.latest("football", 1, base) is None
    assert exports.save("football", 1, KICK, "probable", out(1), base, NOW) and exports.save("football", 1, KICK, "oficial", out(2), base, NOW)
    got = exports.latest("football", 1, base)
    assert got["md"] == "versión 2 ñ" and got["lineup"] == "oficial" and '"n": 2' in got["json"]
    exports.save("nba", 5, KICK + timedelta(days=10), None, out(3), base, NOW + timedelta(days=10))
    assert exports.latest("football", 1, base) is None                      # los viejos se borran


# ----------------------------------------------------------------- los archivos no hacen perder cuotas de cierre

def _schedule(base, monkeypatch, kicks, start, first_min, again_min=0.8):
    """`run` con reloj virtual: (minutos antes del inicio de cada cierre, [(partido, minutos antes al terminar cada archivo)])."""
    clock, closings, files = [start], {}, []

    def reexport(sport, match_id, kick, now):
        minutes = again_min if match_id in [m for m, _ in files] else first_min
        clock[0] += timedelta(minutes=minutes)
        files.append((match_id, (kick - clock[0]).total_seconds() / 60))
        return "archivo", False

    def capture(sport, match_id, now):
        clock[0] += timedelta(seconds=18)
        closings[match_id] = (kicks[match_id] - clock[0]).total_seconds() / 60
        return "ok"

    monkeypatch.setattr(cap, "upcoming", lambda *a: [("football", n, k) for n, k in enumerate(kicks)])
    monkeypatch.setattr(cap, "reexport", reexport)
    monkeypatch.setattr(cap, "capture", capture)
    monkeypatch.setattr(cap, "_sleep", lambda s: clock.__setitem__(0, clock[0] + timedelta(seconds=s)))
    assert cap.run(base, 90, 8, lambda: clock[0]) == 0
    return closings, files


def test_long_files_do_not_cost_any_closing_odds(base, monkeypatch):
    """Seis partidos a la misma hora y sin base compartida: cada primer archivo tarda 8,5 minutos. Se perdían los seis cierres."""
    closings, files = _schedule(base, monkeypatch, [KICK] * 6, KICK - timedelta(minutes=54), 8.5)
    assert len(closings) == 6 and min(closings.values()) > 5
    assert len({m for m, _ in files}) >= 4 and min(left for _, left in files) >= 8


def test_late_job_skips_the_file_and_keeps_the_closing(base, monkeypatch):
    """La tarea arranca 12 minutos antes del inicio: el archivo (8,5 min) acabaría después del cierre y no se empieza."""
    closings, files = _schedule(base, monkeypatch, [KICK], KICK - timedelta(minutes=12), 8.5)
    assert files == [] and 7 < closings[0] <= 8


def test_file_gives_way_to_another_match_and_resumes_after_its_closing(base, monkeypatch):
    """El cierre de un partido no espera al archivo de otro, y ese archivo se hace después, no se pierde."""
    kicks = [KICK, KICK + timedelta(minutes=45)]
    closings, files = _schedule(base, monkeypatch, kicks, KICK - timedelta(minutes=12), 8.5)
    assert 7 < closings[0] <= 8 and 7 < closings[1] <= 8
    assert [m for m, _ in files if m == 0] == [] and [m for m, _ in files if m == 1]


def test_remote_base_down_is_not_reported_as_no_matches(monkeypatch, capsys):
    """Si Neon no responde, la tarea lo dice y falla: «0 partidos» sería tomar una lectura fallida por «no hay nada»."""
    from db import database, migrations

    monkeypatch.setattr(database, "TRACKING_IS_EXTERNAL", True)
    monkeypatch.setattr(database, "TRACKING_ERROR", None)
    monkeypatch.setattr(database, "init_db", lambda: None)
    monkeypatch.setattr(migrations, "ensure_tracking_schema", lambda: setattr(database, "TRACKING_ERROR", "límite mensual"))
    monkeypatch.setattr(cap, "_setup_logging", lambda: None)
    monkeypatch.setattr(cap, "run", lambda *a, **k: pytest.fail("la base no se pudo leer"))
    monkeypatch.setattr("sys.argv", ["capture_odds"])
    assert cap.main() == 1 and "no responde" in capsys.readouterr().out
