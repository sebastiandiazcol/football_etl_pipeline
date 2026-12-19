"""Datos viejos en NBA/NHL (19/12): antes de exportar se bajan solo los partidos que falten de los dos equipos y de sus
últimos rivales; si aún falta alguno ya jugado, «DATOS DESACTUALIZADOS» y ninguna fila puede pasar."""
from datetime import datetime, timezone

import pandas as pd

from sports import freshness as F

NOW = datetime(2026, 12, 19, 15, 0, tzinfo=timezone.utc)


def _g(gid, h, a, day, status=4, comp=103):
    return {"id": gid, "competitionId": comp, "statusGroup": status, "startTime": f"2026-12-{day:02d}T00:30:00+00:00",
            "homeCompetitor": {"id": h}, "awayCompetitor": {"id": a}}


class Cfg:
    key = "nba"
    timezone = "UTC"
    competition_ids = [103]
    raw = {"freshness": {"team_games": 10, "rival_games": 5, "rivals_from_last": 2}}


def test_missing_lists_only_finished_competition_games_not_stored():
    sched = {1: [_g(10, 1, 2, 15), _g(11, 3, 1, 17), _g(12, 1, 4, 20, status=2), _g(13, 1, 5, 16, comp=999)]}
    miss = F.find_missing(Cfg, sched, stored={10}, now=NOW)
    assert [m["game_id"] for m in miss] == [11]


def test_check_downloads_missing_for_teams_and_last_rivals(monkeypatch):
    sched = {1: [_g(10, 1, 2, 15), _g(11, 3, 1, 17)], 2: [_g(10, 1, 2, 15), _g(20, 2, 6, 16)],
             3: [_g(11, 3, 1, 17), _g(30, 3, 7, 18)], 6: [_g(20, 2, 6, 16)]}
    asked = []
    monkeypatch.setattr(F, "_schedule", lambda cfg, tid, n, client: asked.append(tid) or sched.get(tid, []))
    stored = {10, 20}
    monkeypatch.setattr(F, "_stored_ids", lambda cfg: set(stored))
    got = []

    def ingest(cfg, ids, client, progress=None):
        got.extend(ids)
        stored.update(i for i in ids if i != 30)       # el 30 no se puede bajar
        return type("R", (), {"downloaded": len(ids) - 1, "failed": 1, "stopped": None, "published": True})()

    monkeypatch.setattr(F, "_ingest", ingest)
    out = F.check_and_update(Cfg, 1, 2, client=None, now=NOW)
    assert set(asked) == {1, 2, 3, 6} and sorted(got) == [11, 30]
    assert out["stale"] and [m["game_id"] for m in out["missing"]] == [30]
    assert out["last_date"] == "17/12/2026"          # el último que sí está guardado


def test_stale_dossier_has_no_passing_rows_and_banner():
    sels = [dict(column="CON VALOR", failed_value=[], failed_fun=[]), dict(column="DIVERSIÓN", failed_value=["x"], failed_fun=[])]
    out = F.block_selections(sels)
    assert all(s["column"] is None for s in out)
    assert all("datos desactualizados" in s["failed_fun"] for s in out)
    text = F.banner({"stale": True, "missing": [{"game_id": 30, "date": "18/12/2026"}], "last_date": "18/12/2026"})
    assert text.startswith("**DATOS DESACTUALIZADOS**") and "18/12/2026" in text


def test_excluded_exports_do_not_count(sport_dbs):
    from sports.config import load_sport
    from sports.prediction_log import exclude_game, log_predictions, read_log, scored_log

    cfg = load_sport("nba")
    row = dict(family="moneyline", scope="game", side="home", line=None, model=0.6, fair=0.55, mix=0.575)
    start = datetime(2026, 12, 19, 23, 0, tzinfo=timezone.utc)
    log_predictions(cfg, 4812581, start, [row], "última cuota guardada", NOW, now=NOW)
    log_predictions(cfg, 999, start, [row], "última cuota guardada", NOW, now=NOW)
    assert exclude_game(cfg, 4812581, "exportación de prueba") == 1
    assert list(scored_log(read_log(cfg))["game_id"]) == [999]


def test_update_recent_lists_days_since_last_stored_and_downloads_missing(monkeypatch):
    calls = []

    class Client:
        def get_json(self, url, params=None):
            calls.append(params["startDate"])
            day = int(params["startDate"][:2])
            return 200, {"games": [_g(100 + day, 1, 2, day), _g(200 + day, 3, 4, day, status=2)]}

    monkeypatch.setattr(F, "_stored_ids", lambda cfg: {116})
    monkeypatch.setattr(F, "_last_stored_day", lambda cfg: pd.Timestamp("2026-12-16").date())
    monkeypatch.setattr(F, "_record", lambda cfg, games: None)
    got = []
    monkeypatch.setattr(F, "_ingest", lambda cfg, ids, client, progress=None: got.extend(ids) or
                        type("R", (), {"downloaded": len(ids), "failed": 0, "stopped": None, "published": True})())
    class Bog(Cfg):
        timezone, sport_id = "America/Bogota", 2

    out = F.update_recent(Bog, Client(), now=NOW)
    assert calls == ["16/12/2026", "17/12/2026", "18/12/2026", "19/12/2026"]
    assert sorted(got) == [117, 118, 119] and out["downloaded"] == 3 and out["days"] == 4


def test_dates_are_local():
    class Bog(Cfg):
        timezone = "America/Bogota"

    miss = F.find_missing(Bog, {1: [_g(11, 3, 1, 19)]}, stored=set(), now=NOW)
    assert miss[0]["date"] == "18/12/2026"          # 00:30 UTC del 19 = noche del 18 en Bogotá
