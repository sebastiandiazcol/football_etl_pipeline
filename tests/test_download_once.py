"""Un partido terminado se descarga una sola vez: lo guardado en Bronze se reprocesa sin volver a pedirlo."""
import json
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
from sqlalchemy import text

from db.bronze_store import BronzeInfo, is_complete, needs_download, stored
from tests._http_fakes import FakeResp, FakeSession

MATCH, TEAM = 4750685, 131
PERIODS = {"Partido_Completo": "ft", "Primer_Tiempo": "ht", "Segundo_Tiempo": "2h"}


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _payload(fixture_json, hours_ago=None):
    """El partido de la muestra (2 de diciembre); con `hours_ago`, como si hubiera empezado hace esas horas."""
    general = fixture_json("game_4750685_general.json")
    if hours_ago is not None:
        general["game"]["startTime"] = (_now() - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    return {"general": general, "stats": {k: fixture_json(f"game_4750685_stats_{v}.json") for k, v in PERIODS.items()}}


def _responses(payload):
    return [FakeResp(200, payload["general"])] + [FakeResp(200, payload["stats"][k]) for k in PERIODS]


def _client(responses=()):
    from sports.http import ApiClient, Pacer

    session = FakeSession(responses)
    return ApiClient(0, 100, session=session, pacer=Pacer(0.0)), session


def _store(payload, hours_since_download=1.0, **columns):
    from db.database import SessionBronze
    from db.models.bronze_models import RawMatchData

    db = SessionBronze()
    db.add(RawMatchData(match_id=str(payload["general"]["game"]["id"]), endpoint_source="x", raw_json=json.dumps(payload),
                        scraped_at=_now() - timedelta(hours=hours_since_download), **columns))
    db.commit()
    db.close()


def _process(fixture_json, client, n=1, **kwargs):
    import main

    return main.process_team_matches(TEAM, n, games=fixture_json("results_team_131.json")["games"], client=client, **kwargs)


def _gold(sql="SELECT * FROM fact_team_match"):
    from db.database import engine_gold

    return pd.read_sql(sql, engine_gold)


# --------------------------------------------------------------------------- la regla
def test_complete_means_match_and_three_periods(fixture_json):
    payload = _payload(fixture_json)
    assert is_complete(payload) is True
    for period in PERIODS:
        for empty in ({}, None, {"statistics": []}):
            assert is_complete({**payload, "stats": {**payload["stats"], period: empty}}) is False
    assert is_complete({"stats": payload["stats"]}) is False and is_complete({}) is False


def test_incomplete_bronze_retried_once_after_6h():
    now = datetime(2026, 12, 22, 12, 0)
    assert needs_download(None, now) is True
    assert needs_download(BronzeInfo(MATCH, True, 1, now - timedelta(days=30)), now) is False
    assert needs_download(BronzeInfo(MATCH, False, 1, now - timedelta(hours=7)), now) is True
    assert needs_download(BronzeInfo(MATCH, False, 1, now - timedelta(hours=5)), now) is False
    assert needs_download(BronzeInfo(MATCH, False, 1, now - timedelta(hours=5)), now, retry_after_h=4) is True
    assert needs_download(BronzeInfo(MATCH, False, 2, now - timedelta(hours=30)), now) is False
    assert needs_download(BronzeInfo(MATCH, None, 2, now), now) is True          # lo guardado no es un partido terminado


def test_no_retry_when_downloaded_long_after_the_match():
    """45 amistosos de la base se bajaron 70 días o más después de jugarse: lo que falta ya no va a llegar."""
    now = datetime(2026, 12, 22, 12, 0)
    downloaded = now - timedelta(hours=7)
    assert needs_download(BronzeInfo(MATCH, False, 1, downloaded, downloaded - timedelta(hours=3)), now) is True
    assert needs_download(BronzeInfo(MATCH, False, 1, downloaded, downloaded - timedelta(hours=60)), now) is False


# --------------------------------------------------------------------------- lo guardado
def test_legacy_bronze_row_completeness_computed(fixture_json, fresh_dbs):
    """Base de una versión anterior: tabla sin las columnas nuevas."""
    from db.migrations import ensure_schema

    friendly = {"general": fixture_json("game_4788258_general_friendly.json"), "stats": {}}
    with fresh_dbs.engine_bronze.begin() as conn:
        conn.execute(text("DROP TABLE raw_match_data"))
        conn.execute(text("CREATE TABLE raw_match_data (id INTEGER PRIMARY KEY AUTOINCREMENT, match_id VARCHAR NOT NULL, "
                          "endpoint_source VARCHAR, raw_json TEXT NOT NULL, scraped_at DATETIME, processed_to_silver INTEGER)"))
        for payload in (_payload(fixture_json), friendly):
            conn.execute(text("INSERT INTO raw_match_data (match_id, raw_json, scraped_at) VALUES (:m, :r, '2026-12-19 10:00:00.000000')"),
                         {"m": str(payload["general"]["game"]["id"]), "r": json.dumps(payload)})
    ensure_schema()
    info = stored([MATCH, 4788258, 1])
    assert set(info) == {MATCH, 4788258}
    assert info[MATCH] == BronzeInfo(MATCH, True, 1, datetime(2026, 12, 19, 10), datetime(2026, 12, 2, 18))
    assert info[4788258].complete is False and info[4788258].attempts == 1
    saved = pd.read_sql("SELECT match_id, complete FROM raw_match_data ORDER BY match_id", fresh_dbs.engine_bronze)
    assert saved.complete.tolist() == [1, 0]                                     # queda guardado: no se vuelve a calcular


def test_unreadable_or_unfinished_row_counts_as_not_downloaded(fixture_json, fresh_dbs):
    live = _payload(fixture_json)
    live["general"]["game"]["statusGroup"] = 3
    _store(live)
    assert stored([MATCH])[MATCH].complete is None
    with fresh_dbs.engine_bronze.begin() as conn:
        conn.execute(text("UPDATE raw_match_data SET raw_json = '{'"))
    assert stored([MATCH])[MATCH].complete is None


# --------------------------------------------------------------------------- la descarga
def test_finished_match_in_bronze_not_downloaded_again(fixture_json, fresh_dbs):
    client, session = _client(_responses(_payload(fixture_json)))
    assert _process(fixture_json, client) == 1 and len(session.calls) == 4
    assert _process(fixture_json, client) == 0 and len(session.calls) == 4
    assert len(_gold()) == 2


def test_bronze_without_gold_is_reprocessed_without_api(fixture_json, fresh_dbs):
    from analysis.loaders import existing_match_ids

    _store(_payload(fixture_json))
    client, session = _client()
    assert _process(fixture_json, client) == 1
    assert session.calls == [] and existing_match_ids(TEAM) == {MATCH}


def test_single_match_pipeline_uses_bronze_first(fixture_json, fresh_dbs):
    import main

    _store(_payload(fixture_json))
    client, session = _client()
    main.run_full_pipeline(MATCH, client=client)
    assert session.calls == [] and len(_gold()) == 2


def test_force_reprocesses_from_bronze(fixture_json, fresh_dbs):
    _store(_payload(fixture_json))
    client, session = _client()
    _process(fixture_json, client)
    with fresh_dbs.engine_gold.begin() as conn:
        conn.execute(text("UPDATE fact_team_match SET corners_for = 99"))
    assert _process(fixture_json, client) == 0 and set(_gold().corners_for) == {99}
    assert _process(fixture_json, client, force=True) == 1
    assert session.calls == [] and sorted(_gold().corners_for) == [4, 12]


def test_retry_completes_the_match_and_counts_the_attempt(fixture_json, fresh_dbs):
    full = _payload(fixture_json, hours_ago=10)
    _store({**full, "stats": {**full["stats"], "Primer_Tiempo": {}}}, hours_since_download=7)
    client, session = _client(_responses(full))
    _process(fixture_json, client)
    assert len(session.calls) == 4
    info = stored([MATCH])[MATCH]
    assert (info.complete, info.attempts) == (True, 2) and _now() - info.scraped_at < timedelta(minutes=5)
    assert len(pd.read_sql("SELECT id FROM raw_match_data", fresh_dbs.engine_bronze)) == 1


def test_retry_keeps_statistics_the_new_download_lacks(fixture_json, fresh_dbs):
    full = _payload(fixture_json, hours_ago=10)
    _store({**full, "stats": {**full["stats"], "Primer_Tiempo": {}}}, hours_since_download=7)
    responses = _responses(full)
    responses[1] = FakeResp(404)                                 # ahora falla el total, que ya estaba guardado
    client, session = _client(responses)
    _process(fixture_json, client)
    assert stored([MATCH])[MATCH].complete is True and sorted(_gold().corners_for) == [4, 12]


def test_failed_retry_is_not_repeated(fixture_json, fresh_dbs):
    full = _payload(fixture_json, hours_ago=10)
    _store({**full, "stats": {}}, hours_since_download=7)
    client, session = _client([FakeResp(404)])
    _process(fixture_json, client)
    assert len(session.calls) == 1 and stored([MATCH])[MATCH].attempts == 2 and len(_gold()) == 2
    assert _process(fixture_json, client) == 0 and len(session.calls) == 1


@pytest.mark.parametrize("change", [{"statusGroup": 3}, {"homeCompetitor": {"id": 154, "score": -1}}, {"gameTime": 60.0}])
def test_match_without_result_is_not_stored(fixture_json, fresh_dbs, change):
    """En juego, «Aplazado» (llega con statusGroup 4 y marcador −1) o suspendido a los 60 minutos: no terminó."""
    payload = _payload(fixture_json)
    payload["general"]["game"].update(change)
    client, session = _client(_responses(payload))
    _process(fixture_json, client)
    assert len(session.calls) == 1 and stored([MATCH]) == {} and _gold().empty


def test_unfinished_stored_row_is_replaced_when_the_match_ends(fixture_json, fresh_dbs):
    live = _payload(fixture_json)
    live["general"]["game"]["statusGroup"] = 3
    _store(live)
    client, session = _client(_responses(_payload(fixture_json)))
    _process(fixture_json, client)
    info = stored([MATCH])[MATCH]
    assert len(session.calls) == 4 and (info.complete, info.attempts) == (True, 1)


def test_429_does_not_stop_rebuilding_what_is_stored(fixture_json, fresh_dbs):
    """Lo más reciente falta y la API limita: lo guardado llega a Gold igual, antes de pedir nada."""
    from analysis.loaders import existing_match_ids
    from sports.http import StopRun

    older = _payload(fixture_json)
    older["general"]["game"]["id"] = 4750774
    _store(older)
    client, session = _client([FakeResp(429)])
    with pytest.raises(StopRun):
        _process(fixture_json, client, n=2)
    assert len(session.calls) == 1 and existing_match_ids(TEAM) == {4750774}


def test_reprocess_match_without_stored_data_says_no(fresh_dbs):
    from transform.reprocess import reprocess_match

    assert reprocess_match(MATCH) is False


@pytest.mark.parametrize("lost", ["ficha", "estadísticas"])
def test_network_failure_does_not_use_up_the_only_retry(fixture_json, fresh_dbs, lost):
    """Sin respuesta no hubo intento: al volver la red, el partido incompleto se completa."""
    import requests

    full = _payload(fixture_json, hours_ago=10)
    _store({**full, "stats": {**full["stats"], "Primer_Tiempo": {}}}, hours_since_download=7)

    class Offline(FakeSession):
        def get(self, url, params=None, **kwargs):
            if lost == "ficha" or "stats" in url:
                raise requests.ConnectionError("sin red")
            return super().get(url, params=params)

    client, _ = _client()
    client.session = Offline([FakeResp(200, full["general"])])
    _process(fixture_json, client)
    assert (stored([MATCH])[MATCH].complete, stored([MATCH])[MATCH].attempts) == (False, 1)
    with fresh_dbs.engine_bronze.begin() as conn:                # siete horas después
        conn.execute(text("UPDATE raw_match_data SET scraped_at = :t"), {"t": (_now() - timedelta(hours=7)).isoformat(" ")})
    client, session = _client(_responses(full))
    _process(fixture_json, client)
    assert len(session.calls) == 4 and stored([MATCH])[MATCH].complete is True


@pytest.mark.parametrize("step", ["transform.silver_to_gold.SilverToGoldETL._build_fact_shots",
                                  "transform.bronze_to_silver.BronzeToSilverETL._parse_shotmap"])
def test_match_that_cannot_be_built_is_not_reported_as_done(fixture_json, fresh_dbs, monkeypatch, step):
    """Si falla la construcción, el partido queda fuera de la muestra y se dice; no se da por hecho con datos viejos o a medias."""
    from transform.reprocess import reprocess_all_from_bronze, reprocess_match

    _store(_payload(fixture_json))
    assert reprocess_match(MATCH) is True and len(_gold()) == 2

    def boom(*args, **kwargs):
        raise ValueError("fallo simulado")

    monkeypatch.setattr(step, boom)
    assert reprocess_match(MATCH) is False and _gold().empty
    assert reprocess_all_from_bronze() == 0
