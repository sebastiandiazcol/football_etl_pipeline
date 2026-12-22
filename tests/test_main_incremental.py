import pytest

from tests._http_fakes import FakeResp, FakeSession


def test_finished_ids_most_recent_first(fixture_json):
    from main import finished_match_ids

    games = fixture_json("results_team_131.json")["games"]
    ids = finished_match_ids(games, 3)
    assert ids == [4750685, 4750774, 4828427]


def test_postponed_match_is_not_finished(fixture_json):
    """«Aplazado» llega con statusGroup 4 y marcador −1: no ocupa el lugar de un partido jugado."""
    from main import finished_match_ids

    games = fixture_json("results_team_131.json")["games"]
    first = next(g for g in games if g["id"] == 4750685)
    first["homeCompetitor"]["score"] = first["awayCompetitor"]["score"] = -1
    assert finished_match_ids(games, 2) == [4750774, 4828427]


def test_process_team_matches_skips_existing(fixture_json, fresh_dbs, monkeypatch):
    import main
    from tests.test_silver_to_gold import _gold

    _gold(fixture_json, fresh_dbs)                                  # 4750685 ya está en Gold
    calls = []
    monkeypatch.setattr(main, "run_full_pipeline", lambda mid, client=None: calls.append(mid) or True)
    games = fixture_json("results_team_131.json")["games"]
    n = main.process_team_matches(131, max_matches=3, games=games)
    assert calls == [4750774, 4828427] and n == 2


def _client(responses):
    from sports.http import ApiClient, Pacer

    session = FakeSession(responses)
    return ApiClient(0, 100, session=session, pacer=Pacer(0.0)), session


def test_429_stops_team_download(fixture_json, fresh_dbs):
    import main
    from sports.http import StopRun

    client, session = _client([FakeResp(429)] * 10)
    games = fixture_json("results_team_131.json")["games"]
    with pytest.raises(StopRun):
        main.process_team_matches(131, max_matches=3, games=games, client=client)
    assert len(session.calls) == 1


def test_match_download_goes_through_client_and_lands_in_bronze(fixture_json, fresh_dbs):
    import json
    import main
    from db.models.bronze_models import RawMatchData

    names = ("general", "stats_ft", "stats_ht", "stats_2h")
    client, session = _client([FakeResp(200, fixture_json(f"game_4750685_{n}.json")) for n in names])
    db = fresh_dbs.SessionBronze()
    general, stats = main.fetch_and_save_bronze(4750685, db, client=client)
    assert general and stats
    urls = [(u.rsplit("/web/", 1)[1], (p or {}).get("filterId")) for u, p in session.calls]
    assert urls == [("game/", None), ("game/stats/", None), ("game/stats/", 6), ("game/stats/", 8)]
    raw = json.loads(db.query(RawMatchData).filter_by(match_id="4750685").one().raw_json)
    assert set(raw["stats"]) == {"Partido_Completo", "Primer_Tiempo", "Segundo_Tiempo"}
    db.close()
