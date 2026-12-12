from datetime import datetime, timedelta, timezone

from analysis import freshness as F

NOW = datetime(2026, 12, 12, 18, 0, tzinfo=timezone.utc)


def _check(age_min, to_kick_min, probable=None):
    return F.check(NOW - timedelta(minutes=age_min), NOW + timedelta(minutes=to_kick_min), probable, now=NOW)


def test_limits_tighten_near_kickoff():
    assert F.max_age_minutes(2) == 30 and F.max_age_minutes(10) == 360 and F.max_age_minutes(60) == 1440
    assert not _check(20, 120)["stale"] and _check(45, 120)["stale"]          # a 2 h: máximo 30 min
    assert not _check(200, 600)["stale"] and _check(400, 600)["stale"]        # a 10 h: máximo 6 h
    assert not _check(1000, 5000)["stale"] and _check(1500, 5000)["stale"]    # lejos: máximo 24 h
    msg = _check(45, 120)["message"]
    assert msg.startswith("Vuelve a consultar") and "45 min" in msg and "2.0 h" in msg
    assert _check(20, 120)["message"] == ""


def test_started_match_unknown_times_and_lineup():
    assert not _check(500, -10)["stale"]                                      # ya empezó: nada que reconsultar
    assert not F.check(None, NOW, now=NOW)["stale"] and F.check(None, None, now=NOW)["message"] == ""
    assert F.check("2026-12-12T12:00:00", "2026-12-12T15:00:00-05:00", now=NOW)["stale"]   # texto sin zona = UTC; inicio 20:00 UTC
    r = _check(5, 50, probable=True)
    assert r["lineup_pending"] and not r["stale"] and "alineación sigue siendo la probable" in r["message"]
    assert not _check(5, 50, probable=False)["lineup_pending"] and not _check(5, 300, probable=True)["lineup_pending"]


def test_package_warns_when_odds_are_old(fixture_json, fresh_dbs):
    from analysis.dossier import build_markdown
    from tests.test_dossier import _result_odds

    res = _result_odds(fixture_json, fresh_dbs)
    res.match_info = dict(res.match_info or {}, start_time=(datetime.now(timezone.utc) + timedelta(hours=2)).isoformat())
    res.odds.fetched_at = datetime.now(timezone.utc) - timedelta(hours=5)
    md = build_markdown(res, size="candidatas")
    sec = md[md.find("## Candidatas"):]
    assert sec.split("\n")[1].startswith("- **Atención, datos por refrescar:** Vuelve a consultar")
    res.odds.fetched_at = datetime.now(timezone.utc)
    assert "datos por refrescar" not in build_markdown(res, size="candidatas")
