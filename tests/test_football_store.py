"""Datos de fútbol compartidos entre el PC y la nube: lo que bajó una máquina no lo vuelve a pedir la otra."""
import re
import sqlite3
from datetime import timedelta
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from analysis import league_table as lt
from analysis.league_table import sync_if_due        # la de verdad: conftest la reemplaza en las demás pruebas
from db import football_store
from sports.http import StopRun
from tests._http_fakes import FakeResp
from tests.test_download_once import MATCH, TEAM, _client, _gold, _payload, _process, _responses, _store
from tests.test_league_table import END, FIRST, LIGA, SIX, _g, _sync, _url
from tests.test_team_history import _client as _pages_client
from tests.test_team_history import _page

OTHERS = (4750774, 4828427)             # los dos partidos anteriores de la muestra de TEAM


@pytest.fixture
def store(monkeypatch):
    """La base compartida, de mentira."""
    engine = create_engine("sqlite://")
    monkeypatch.setattr(football_store, "RETRY_PAUSE_S", 0.0)
    football_store.set_store_engine(engine)
    yield engine
    football_store.set_store_engine(None)
    engine.dispose()


@pytest.fixture
def broken_store(monkeypatch):
    """Configurada, pero rechaza todo, como Neon el 20/12. `attempts` anota cada intento de conexión."""
    def refuse():
        engine.attempts.append(1)
        raise sqlite3.OperationalError("Your project has exceeded the quota. host=ep-secreto.neon.tech user=dueno")

    engine = create_engine("sqlite://", creator=refuse)
    engine.attempts = []
    monkeypatch.setattr(football_store, "RETRY_PAUSE_S", 0.0)
    football_store.set_store_engine(engine)
    yield engine
    football_store.set_store_engine(None)


def _new_machine(db):
    """Bases locales vacías: lo que encuentra la nube después de un reinicio."""
    for session in (db.SessionBronze, db.SessionSilver, db.SessionGold):
        session.remove()
    for base, engine in ((db.BaseBronze, db.engine_bronze), (db.BaseSilver, db.engine_silver), (db.BaseGold, db.engine_gold)):
        base.metadata.drop_all(bind=engine)
        base.metadata.create_all(bind=engine)


def _bronze(db):
    return pd.read_sql("SELECT match_id, raw_json, scraped_at, attempts, complete, kickoff FROM raw_match_data ORDER BY match_id",
                       db.engine_bronze).to_dict("records")


def _shared(engine, table="football_bronze"):
    return pd.read_sql(f"SELECT match_id FROM {table} ORDER BY match_id", engine).match_id.tolist()


def _as(payload, match_id):
    """El partido de la muestra con otro número."""
    game = {**payload["general"]["game"], "id": match_id}
    return {**payload, "general": {**payload["general"], "game": game}}


# --------------------------------------------------------------------------- partidos
def test_match_arrives_as_it_was_stored(fixture_json, fresh_dbs, store):
    _store(_payload(fixture_json), attempts=2)
    assert football_store.push_matches([MATCH]) == 1
    before = _bronze(fresh_dbs)
    _new_machine(fresh_dbs)
    assert football_store.pull_matches([MATCH, 999]) == [MATCH]
    assert _bronze(fresh_dbs) == before and before[0]["complete"] == 1 and before[0]["attempts"] == 2


def test_cold_start_uses_store_without_api(fixture_json, fresh_dbs, store):
    from analysis.loaders import existing_match_ids

    _store(_payload(fixture_json))
    football_store.push_matches([MATCH])
    _new_machine(fresh_dbs)
    client, session = _client()
    assert _process(fixture_json, client) == 1
    assert session.calls == [] and existing_match_ids(TEAM) == {MATCH}


def test_single_match_comes_from_the_store(fixture_json, fresh_dbs, store):
    """El liquidador pide partidos sueltos."""
    import main

    _store(_payload(fixture_json))
    football_store.push_matches([MATCH])
    _new_machine(fresh_dbs)
    client, session = _client()
    assert main.run_full_pipeline(MATCH, client=client)
    assert session.calls == [] and len(_gold()) == 2


def test_download_is_pushed_at_once(fixture_json, fresh_dbs, store):
    """Un 429 en el segundo partido no pierde el primero."""
    client, _ = _client(_responses(_payload(fixture_json)) + [FakeResp(429)])
    with pytest.raises(StopRun):
        _process(fixture_json, client, n=2)
    assert _shared(store) == [MATCH]


def test_unfinished_match_is_not_shared(fixture_json, fresh_dbs, store):
    live = _payload(fixture_json)
    live["general"]["game"]["statusGroup"] = 3
    _store(live)
    assert football_store.push_matches([MATCH]) == 0


def test_newest_copy_wins(fixture_json, fresh_dbs, store):
    """La otra máquina ya reintentó un partido al que aquí le faltan estadísticas, y que así quedó en Gold."""
    from transform.reprocess import reprocess_match

    whole = _payload(fixture_json, hours_ago=12)
    half = {**whole, "stats": {}}
    _store(whole, hours_since_download=1)
    football_store.push_matches([MATCH])
    _new_machine(fresh_dbs)
    _store(half, hours_since_download=8)
    reprocess_match(MATCH)
    assert _gold().corners_for.isna().all()
    assert football_store.push_matches([MATCH]) == 0            # la de aquí es más vieja: no pisa a la completa
    client, session = _client()
    assert _process(fixture_json, client) == 1
    assert session.calls == [] and _bronze(fresh_dbs)[0]["complete"] == 1
    assert int(_gold().corners_for.notna().sum()) == 2


def test_older_shared_copy_is_not_brought(fixture_json, fresh_dbs, store):
    _store(_payload(fixture_json), hours_since_download=5)
    football_store.push_matches([MATCH])
    _new_machine(fresh_dbs)
    _store(_payload(fixture_json), hours_since_download=1)
    assert football_store.pull_matches([MATCH]) == []


def test_two_machines_uploading_the_same_match(fixture_json, fresh_dbs, store, monkeypatch):
    """Mientras esta prepara su copia, la otra sube una más nueva: esa es la que queda."""
    from db import bronze_store

    _store(_payload(fixture_json))
    read = bronze_store.raw_json

    def meanwhile(ids):
        with store.begin() as conn:
            conn.execute(text("INSERT INTO football_bronze (match_id, payload, complete, attempts, scraped_at) "
                              "VALUES (:m, 'x', 1, 7, '2099-01-01 00:00:00.000000')"), {"m": MATCH})
        return read(ids)

    monkeypatch.setattr(bronze_store, "raw_json", meanwhile)
    football_store.push_matches([MATCH])
    assert pd.read_sql("SELECT attempts FROM football_bronze", store).attempts.tolist() == [7]


# --------------------------------------------------------------------------- la base compartida no responde
def test_store_down_stops_instead_of_downloading(fixture_json, fresh_dbs, broken_store):
    client, session = _client()
    with pytest.raises(football_store.StoreUnavailable) as err:
        _process(fixture_json, client)
    assert session.calls == []
    assert str(err.value) == "la base compartida agotó el límite mensual de su plan"
    assert err.value.__cause__ is None and err.value.__context__ is None       # el error original trae servidor y usuario


def test_store_down_does_not_stop_the_few_matches_missing(fixture_json, fresh_dbs, broken_store):
    """El PC ya tiene casi todo: un corte de Neon puede durar hasta fin de mes."""
    payload = _payload(fixture_json)
    for match_id in OTHERS:
        _store(_as(payload, match_id))
    client, session = _client(_responses(payload))
    assert _process(fixture_json, client, n=3) == 3
    assert len(session.calls) == 4 and "límite mensual" in football_store.problem()


def test_forced_update_downloads_without_the_store(fixture_json, fresh_dbs, broken_store):
    client, session = _client(_responses(_payload(fixture_json)))
    assert _process(fixture_json, client, force=True) == 1 and len(session.calls) == 4


def test_store_is_not_asked_for_what_is_already_here(fixture_json, fresh_dbs, broken_store):
    _store(_payload(fixture_json))
    assert _process(fixture_json, _client()[0]) == 1
    assert broken_store.attempts == [] and football_store.problem() is None


def test_failure_is_not_tried_again_at_once(fresh_dbs, broken_store, monkeypatch):
    for _ in range(3):
        with pytest.raises(football_store.StoreUnavailable):
            football_store.pull_matches([MATCH])
    assert len(broken_store.attempts) == 2
    monkeypatch.setattr(football_store, "RETRY_S", 0.0)
    with pytest.raises(football_store.StoreUnavailable):
        football_store.pull_matches([MATCH])
    assert len(broken_store.attempts) == 4


def test_second_attempt_while_the_store_wakes_up(fresh_dbs, monkeypatch):
    calls = []

    def sleepy():
        calls.append(1)
        if len(calls) == 1:
            raise sqlite3.OperationalError("connection timeout")
        return sqlite3.connect(":memory:")

    monkeypatch.setattr(football_store, "RETRY_PAUSE_S", 0.0)
    football_store.set_store_engine(create_engine("sqlite://", creator=sleepy))
    try:
        assert football_store.pull_matches([MATCH]) == [] and football_store.problem() is None
    finally:
        football_store.set_store_engine(None)


def test_without_address_nothing_is_shared(fixture_json, fresh_dbs):
    _store(_payload(fixture_json))
    assert football_store.store_engine() is None
    assert football_store.push_matches([MATCH]) == 0 and football_store.pull_matches([MATCH]) == []


def test_malformed_address_is_a_failure_without_showing_it(monkeypatch):
    from db import database

    monkeypatch.setattr(database, "_tracking_url", lambda name: "psql 'postgresql://dueno:clave@host/db'")
    monkeypatch.setattr(football_store, "_configured", False)
    with pytest.raises(football_store.StoreUnavailable, match="FOOTBALL_STORE_URL no es una dirección válida") as err:
        football_store.pull_matches([MATCH])
    assert "clave" not in str(err.value)
    football_store.set_store_engine(None)


# --------------------------------------------------------------------------- ligas
def test_league_results_shared_between_machines(fresh_dbs, store):
    _sync(SIX[3:], SIX[:3])
    table = lt.standings_before(LIGA, 99, END).to_dict("records")
    _new_machine(fresh_dbs)
    new, session = _sync([_g(30, 11, 12, 0, 0)] + SIX[4:], SIX[1:4], SIX[:1])
    assert new == 1 and len(session.calls) == 2                       # hasta empalmar con lo que trajo
    assert lt.standings_before(LIGA, 99, FIRST + timedelta(days=10)).to_dict("records") == table
    assert len(_shared(store, "football_league_result")) == 7


def test_league_already_up_to_date_is_not_transferred(fresh_dbs, store):
    """Neon gratis da 5 GB de tráfico al mes: la liga entera solo viaja si allá hay algo más nuevo."""
    _sync(SIX)
    assert football_store.pull_league_results(LIGA, after="2099-01-01T00:00:00Z") == []
    assert len(football_store.pull_league_results(LIGA, after="2026-01-01T00:00:00Z")) == 6


def test_league_left_halfway_is_not_shared(fresh_dbs, store):
    lt.sync_league_results(LIGA, client=_pages_client(_page(SIX[3:], _url(2)), FakeResp(429))[0])
    assert football_store.push_league_results(LIGA) == 0 and _shared(store, "football_league_result") == []


def test_shared_league_replaces_one_with_a_hole(fresh_dbs, store):
    """Juntar las dos dejaría sin marcar el tramo que falta entre ellas."""
    _sync(SIX)
    _new_machine(fresh_dbs)
    news = [_g(40 + i, 11, 12, 1, 0) for i in range(4)]
    football_store.set_store_engine(None)                             # aquí se bajó sin la base compartida y se cortó
    lt.sync_league_results(LIGA, client=_pages_client(_page(news[2:], _url(2)), FakeResp(429))[0])
    football_store.set_store_engine(store)
    new, session = _sync(news[2:], news[:2], SIX)
    assert new == 4 and len(session.calls) == 3 and lt.league_ready(LIGA)
    assert int(lt.standings_before(LIGA, 99, END).played.sum()) == 20


def test_store_down_does_not_download_a_whole_league(fresh_dbs, broken_store):
    client, session = _pages_client()
    new, problem = sync_if_due(LIGA, client=client)
    assert new == 0 and problem.startswith("la base compartida") and session.calls == []
    client, session = _pages_client(_page(SIX))
    assert sync_if_due(LIGA, client=client, force=True) == (6, None)  # pedido a propósito


def test_store_down_still_refreshes_a_complete_league(fresh_dbs, broken_store):
    football_store.set_store_engine(None)
    _sync(SIX)
    football_store.set_store_engine(broken_store)
    new, _ = _sync([_g(30, 11, 12, 0, 0)] + SIX[4:], SIX)
    assert new == 1 and lt.league_ready(LIGA)


# --------------------------------------------------------------------------- quién la usa
def test_push_store_uploads_everything_once(fixture_json, fresh_dbs, store, capsys):
    from tools import push_store

    football_store.set_store_engine(None)                             # lo que el PC tenía antes de existir la base compartida
    for match_id in (MATCH, *OTHERS):
        _store(_as(_payload(fixture_json), match_id))
    _sync(SIX)
    football_store.set_store_engine(store)
    assert push_store.main() == 0
    assert "Subidos: 3 partidos y 6 resultados de liga." in capsys.readouterr().out
    assert push_store.main() == 0
    assert "Subidos: 0 partidos y 0 resultados de liga." in capsys.readouterr().out


def test_push_store_says_why_it_could_not(fresh_dbs, fixture_json, broken_store, capsys):
    from tools import push_store

    _store(_payload(fixture_json))
    assert push_store.main() == 1
    out = capsys.readouterr().out
    assert "límite mensual" in out and "secreto" not in out
    football_store.set_store_engine(None)
    assert push_store.main() == 1 and "FOOTBALL_STORE_URL" in capsys.readouterr().out


def test_scheduled_export_updates_the_league_like_the_app(fixture_json, monkeypatch):
    """La app y el archivo programado deben partir del mismo promedio de liga."""
    import main
    from analysis import export_md, pipeline
    from tools import auto_export

    done = []
    monkeypatch.setattr(main, "process_team_matches", lambda team_id, n: done.append("partidos"))
    monkeypatch.setattr(lt, "sync_if_due", lambda competition_id: done.append(competition_id) or (0, None))
    monkeypatch.setattr(pipeline, "run_analysis", lambda *a, **k: done.append("análisis") or type("R", (), {"match_info": {}})())
    monkeypatch.setattr(export_md, "build_export", lambda result: {})
    detail = fixture_json("game_4732607_scheduled.json")
    auto_export.football(4732607, detail, lambda: pd.Timestamp("2026-12-06T12:00:00Z"))
    assert done == ["partidos", "partidos", detail["game"]["competitionId"], "análisis"]


@pytest.mark.parametrize("name", ["closing-odds.yml", "settle.yml"])
def test_scheduled_jobs_receive_the_address(name):
    raw = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / name).read_text(encoding="utf-8")
    assert re.search(r"^          FOOTBALL_STORE_URL: \$\{\{ secrets\.FOOTBALL_STORE_URL \}\}$", raw, re.M)
