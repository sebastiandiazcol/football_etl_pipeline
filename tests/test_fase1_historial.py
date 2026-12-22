"""Fase 1, errores 1, 5 y 6: historial que desaparece, exportación de partidos empezados o sin cuotas, y fechas."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from tests.test_sports_compare import nhl_synthetic

NOW = datetime(2027, 1, 20, 15, 0, tzinfo=timezone.utc)
START = datetime(2027, 1, 21, 0, 0, tzinfo=timezone.utc)
QUOTA = "connection failed: Your account or project has exceeded the quota. host=ep-secreto.neon.tech user=dueno"


@pytest.fixture
def dead_db():
    """Base externa configurada que rechaza todo, como Neon el 20/12 a las 13:35."""
    from db import database, read_cache

    saved = (database.engine_tracking, database.TRACKING_IS_EXTERNAL, database.TRACKING_ERROR, database._external_engine)

    def refuse():
        raise ConnectionError(QUOTA)

    eng = create_engine("sqlite://", creator=refuse)
    database.engine_tracking, database.TRACKING_IS_EXTERNAL, database._external_engine = eng, True, eng
    database.TRACKING_ERROR = None
    read_cache.clear()
    yield eng
    (database.engine_tracking, database.TRACKING_IS_EXTERNAL, database.TRACKING_ERROR, database._external_engine) = saved
    read_cache.clear()


@pytest.fixture(autouse=True)
def _no_pause(monkeypatch):
    from sports import remote

    monkeypatch.setattr(remote, "RETRY_PAUSE_S", 0.0, raising=False)


# ------------------------------------------------------------------- 1. la base caída no es «no hay datos»

def test_quota_error_is_recorded_without_connection_details(dead_db, fresh_dbs):
    from db import database, migrations

    migrations._tracking_ready = None
    migrations.ensure_tracking_schema()
    assert "límite mensual" in database.TRACKING_ERROR
    assert "neon.tech" not in database.TRACKING_ERROR and "dueno" not in database.TRACKING_ERROR


def test_external_db_is_retried_later(dead_db, monkeypatch):
    from db import database

    database.use_local_tracking("caída")
    assert not database.TRACKING_IS_EXTERNAL
    database.retry_external_tracking()
    assert database.TRACKING_ERROR == "caída"                       # aún no han pasado RETRY_S segundos
    monkeypatch.setattr(database, "_failed_at", -1e9)
    database.retry_external_tracking()
    assert database.TRACKING_IS_EXTERNAL and database.TRACKING_ERROR is None


def test_stored_games_are_unknown_not_empty(dead_db, sport_dbs):
    """El 20/12 se bajaron «los 10 que faltaban» porque el fallo se leía como «no hay ninguno»."""
    from sports import freshness, remote
    from sports.config import load_sport

    cfg = load_sport("nba")
    with pytest.raises(remote.RemoteUnavailable, match="límite mensual"):
        freshness._stored_ids(cfg)
    with pytest.raises(remote.RemoteUnavailable):
        remote.read_all_team_games(cfg, strict=True)
    assert remote.read_all_team_games(cfg).empty                    # para mostrar en pantalla sí se usa lo local


def _view(h=10, a=1, **kw):
    return {"game_id": 999, "home": {"id": h, "name": "Local FC", "record": kw.pop("rec_h", None)},
            "away": {"id": a, "name": "Visita FC", "record": kw.pop("rec_a", None)}, "start_utc": START, "status_group": 2,
            "start_local": "2027-01-20T19:00:00-05:00", "venue": "Arena", "game_type": "regular", "injuries": [], **kw}


def _league(sport_dbs, days=70):
    tg = nhl_synthetic(days=days)
    tg = tg.assign(start_utc=pd.to_datetime(tg.start_utc) + pd.Timedelta(days=30), season_num=118)
    tg.to_sql("team_game", sport_dbs("nhl").gold, index=False, if_exists="replace")
    return tg


def _export(monkeypatch, view, **kw):
    from sports import odds, service
    from sports.config import load_sport

    monkeypatch.setattr(odds, "get_sport_odds", lambda *a, **k: SimpleNamespace(
        status="sin_evento", markets=None, by_house=pd.DataFrame(), fetched_at=None, raw=None))
    return service.export_dossier(load_sport("nhl"), view, client=object(), check_data=False, now=kw.get("now", NOW))


def test_export_is_blocked_when_history_db_is_down(dead_db, sport_dbs, monkeypatch):
    _league(sport_dbs)
    out = _export(monkeypatch, _view())
    assert out["status"] == "bloqueado" and "límite mensual" in out["reasons"][0]


def test_export_is_blocked_when_sample_is_below_the_record(sport_dbs, monkeypatch):
    """Tampa Bay: 10 partidos guardados con récord de 36."""
    tg = _league(sport_dbs)
    n = int((tg.team_id == 10).sum())
    assert _export(monkeypatch, _view(rec_h=f"{n}-0-0"))["status"] == "ok"
    assert _export(monkeypatch, _view(rec_h=f"{n}-1-0"))["status"] == "ok"          # 1 de margen: recién terminado
    out = _export(monkeypatch, _view(rec_h=f"{n}-20-6"))
    first = out["dossier"]["md"].splitlines()[0]                        # sale, sin selecciones y con el motivo arriba
    assert "SIN SELECCIONES" in first and f"{n} partidos guardados" in first
    assert all(s["column"] is None for s in out["dossier"]["selections"]) and out["dossier"]["quality"].level == "BAJA"


def test_export_is_blocked_when_sample_drops(sport_dbs, monkeypatch):
    tg = _league(sport_dbs)
    assert _export(monkeypatch, _view())["status"] == "ok"
    tg[tg.start_utc > tg.start_utc.max() - pd.Timedelta(days=30)].to_sql("team_game", sport_dbs("nhl").gold, index=False,
                                                                        if_exists="replace")
    out = _export(monkeypatch, _view())
    assert "SIN SELECCIONES" in out["dossier"]["md"].splitlines()[0] and "bajó de" in out["dossier"]["md"].splitlines()[0]


def test_known_missing_games_explain_the_difference():
    from analysis.sample_guard import expected_games, record_shortfall

    assert expected_games("20-14-2") == 36 and expected_games("20-14") == 34 and expected_games(None) is None
    assert record_shortfall("X", "20-14", 31, known_missing=3) is None
    assert "31 partidos guardados" in record_shortfall("X", "20-14", 31)


def test_sample_drop_keeps_the_highest_value(remote_db):
    from analysis.sample_guard import check_drop

    assert check_drop(remote_db, "football", "todas", {"arbitro:Alberola": 4}) == []
    first = check_drop(remote_db, "football", "todas", {"arbitro:Alberola": 2})
    assert "bajó de 4 a 2" in first[0]
    assert check_drop(remote_db, "football", "todas", {"arbitro:Alberola": 2}) == first      # sigue avisando
    assert check_drop(remote_db, "football", "todas", {"arbitro:Alberola": 5}) == []


def test_log_is_downloaded_once_while_it_does_not_change(remote_db):
    from db import read_cache

    pd.DataFrame({"a": [1, 2], "t": ["x", "y"]}).to_sql("big", remote_db, index=False)
    seen = []
    from sqlalchemy import event

    event.listen(remote_db, "before_cursor_execute", lambda c, cur, sql, *a: seen.append(sql))
    read = lambda: read_cache.read(remote_db, "SELECT * FROM big", "SELECT COUNT(*), MAX(t) FROM big")  # noqa: E731
    first = read()
    first.loc[0, "a"] = 99                                              # la copia no toca lo guardado
    for _ in range(4):
        assert read()["a"].tolist() == [1, 2]
    assert sum(s == "SELECT * FROM big" for s in seen) == 1
    with remote_db.begin() as c:
        c.execute(text("INSERT INTO big VALUES (3, 'z')"))
    assert len(read()) == 3


def test_referee_matches_survive_a_cloud_restart(fresh_dbs, remote_db, monkeypatch):
    """Alberola: 4 partidos a las 11:48 y 2 a las 13:40, después del reinicio."""
    from analysis import referee, referee_store
    from db import database
    from tests.test_referee import _seed

    monkeypatch.setattr(database, "engine_tracking", remote_db)
    monkeypatch.setattr(database, "TRACKING_IS_EXTERNAL", True)
    _seed([(2, 3, 10, 12), (1, 1, 11, 9), (3, 3, 10, 10), (2, 2, 14, 12)])
    assert referee_store.publish() == 4 and referee_store.publish() == 0      # repetir no reescribe
    with database.engine_gold.begin() as c:
        c.execute(text("DELETE FROM fact_team_match WHERE match_id > 101"))
    p = referee.referee_profile("Árbitro Uno")
    assert p["matches"] == 4 and p["cards_pg"] == pytest.approx((5 + 2 + 6 + 4) / 4)
    referee_store.publish()
    assert referee.referee_profile("Árbitro Uno")["matches"] == 4


def test_unreadable_log_is_not_reported_as_empty(monkeypatch):
    from analysis import dossier, tracking

    monkeypatch.setattr(tracking, "load_log", lambda: (_ for _ in ()).throw(ConnectionError("x")))
    out = dossier._calibration_section(None)
    assert "Sin historial" not in out and "sin dato" in out


# ------------------------------------------------------------------- 5. partido empezado y sin cuotas

def test_started_match_is_not_exported(sport_dbs, monkeypatch):
    _league(sport_dbs)
    late = _export(monkeypatch, _view(), now=START + timedelta(minutes=1))
    assert late["status"] == "bloqueado" and "ya empezó" in late["reasons"][0]
    live = _export(monkeypatch, _view(status_group=3))                       # la API ya lo da en vivo
    assert live["status"] == "bloqueado"


def test_view_is_read_again_before_exporting(sport_json, sport_dbs, monkeypatch):
    """La app guarda el partido 10 minutos: al exportar manda el estado de ese momento."""
    from sports import service
    from sports.config import load_sport

    class Client:
        def get_json(self, url, params=None):
            return 200, sport_json("NHL_4774892_game.json")                 # terminado

    view = _view(game_id=4774892)
    out = service.export_dossier(load_sport("nhl"), view, client=Client(), now=NOW)
    assert out["status"] == "bloqueado"


def test_unknown_start_time_blocks():
    from analysis.sample_guard import started_reason

    assert "no se conoce" in started_reason(None, NOW)
    assert started_reason(START, NOW) is None and started_reason("2027-01-20T19:00:00-05:00", NOW) is None


def test_football_reasons(fresh_dbs):
    from analysis.sample_guard import football_reasons

    res = lambda **k: SimpleNamespace(**{"match_info": {"start_time": "2027-01-20T19:00:00-05:00"}, "referee": None,  # noqa: E731
                                         "fixture_date": None, **k})
    assert football_reasons(res(), NOW) == []
    assert "ya empezó" in football_reasons(res(), START)[0]
    local = res(match_info=None, fixture_date=datetime(2027, 1, 20, 19, 0))   # sin zona = hora de Colombia
    assert football_reasons(local, START - timedelta(minutes=1)) == []


def test_football_export_blocked_when_db_is_down(dead_db):
    from analysis.sample_guard import football_reasons

    r = SimpleNamespace(match_info={"start_time": "2027-01-20T19:00:00-05:00"}, referee=None, fixture_date=None)
    assert "límite mensual" in football_reasons(r, NOW)[0]


def test_first_line_without_odds(sport_dbs, monkeypatch, fixture_json, fresh_dbs):
    from analysis.export_md import build_export
    from tests.test_dossier import _result, _result_odds

    _league(sport_dbs)
    md = _export(monkeypatch, _view())["dossier"]["md"]
    assert md.splitlines()[0].startswith("INFORMATIVO, SIN CUOTAS")
    assert build_export(_result(fixture_json, fresh_dbs))["md"].splitlines()[0].startswith("INFORMATIVO, SIN CUOTAS")


def test_first_line_with_odds_is_the_prompt(fixture_json, fresh_dbs):
    from analysis.export_md import build_export
    from tests.test_dossier import _result_odds

    from core.quality import Quality

    res = _result_odds(fixture_json, fresh_dbs)
    res.quality = Quality()                                                # sin fallos esenciales
    assert build_export(res)["md"].startswith("## PROMPT PARA LA IA")


# ------------------------------------------------------------------- 6. hora de Colombia

def test_night_games_keep_their_colombian_date():
    from sports.config import load_sport
    from sports.dossier import last_games

    cfg = load_sport("nhl")
    tg = nhl_synthetic(days=40)
    base = pd.Timestamp("2026-12-19 00:30")                                 # 19:30 del 18 en Colombia
    tg = tg.assign(start_utc=base, season_num=118)
    out = last_games(cfg, tg, 10, pd.Series(dtype=object), [])
    assert out and {g["date"] for g in out} == {"18/12"}


def test_football_time_and_next_match_are_colombian():
    from analysis.dossier import bogota_text
    from analysis.match_context import next_match

    assert bogota_text("2026-12-21T01:00:00+00:00") == "2026-12-20 20:00 (hora de Bogotá)"
    fx = {"games": [{"id": 2, "startTime": "2026-12-28T01:00:00+00:00", "homeCompetitor": {"id": 5},
                     "awayCompetitor": {"id": 6, "name": "Z"}}]}
    n = next_match(fx, 5, 1, "2026-12-20T20:00:00-05:00")
    assert n["date"] == "2026-12-27" and n["days_after"] == 7


def test_excluded_statistic_also_leaves_the_shared_referee_profile(fresh_dbs, remote_db, monkeypatch):
    """Una estadística que un control de datos dejó nula no se queda con el número viejo en la base externa."""
    from analysis import referee_store
    from db import database
    from tests.test_referee import _seed

    monkeypatch.setattr(database, "engine_tracking", remote_db)
    monkeypatch.setattr(database, "TRACKING_IS_EXTERNAL", True)
    _seed([(2, 3, 10, 12), (1, 1, 11, 9)])
    assert referee_store.publish() == 2
    with database.engine_gold.begin() as c:
        c.execute(text("UPDATE fact_team_match SET yellow_cards_for = NULL WHERE match_id = 100 AND is_home = 1"))
        c.execute(text("DELETE FROM dim_referee"))
    assert referee_store.publish() == 1 and referee_store.publish() == 0     # el nombre que ya estaba allá se conserva
    with remote_db.connect() as c:
        rows = c.execute(text("SELECT match_id, yellows, fouls, referee_name FROM football_referee_match ORDER BY match_id")).all()
    assert [r[1] for r in rows].count(None) == 1 and all(r[2] is not None and r[3] == "Árbitro Uno" for r in rows)
