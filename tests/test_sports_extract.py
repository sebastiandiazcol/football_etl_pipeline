"""Descarga a Bronze: un partido completo, temporadas por paginado y reanudación tras un corte."""
import copy

import pandas as pd
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session


class FakeClient:
    """Sirve los fixtures según la URL; `fail_on` hace que esa petición lance StopRun (como un 429)."""

    def __init__(self, routes, fail_on=None):
        self.routes, self.fail_on, self.calls, self.count = routes, fail_on, [], 0

    def get_json(self, url, params=None):
        from sports.http import StopRun

        self.count += 1
        self.calls.append((url, dict(params or {})))
        if self.fail_on and self.fail_on(url, params or {}):
            raise StopRun("el servidor respondió 429: se detiene la descarga")
        payload = self.routes(url, params or {})
        return (200, copy.deepcopy(payload)) if payload is not None else (404, None)


def _routes(sport_json, prefix, game_id, stats=True, pbp=True):
    game = sport_json(f"{prefix}_{game_id}_game.json")

    def route(url, params):
        if url.endswith("/game/") and int(params.get("gameId", 0)) == game_id:
            return game
        if url.endswith("/game/stats/") and stats and int(params.get("games", 0)) == game_id:
            return sport_json(f"{prefix}_{game_id}_stats.json")
        if "sportradarpbp" in url and pbp and str(game_id) in url:
            return sport_json(f"{prefix}_{game_id}_pbp.json")
        return None

    return route


def _endpoints(sport_dbs, sport):
    with sport_dbs(sport).bronze.connect() as c:
        return sorted(r[0] for r in c.execute(text("select endpoint from raw_payload where status_code = 200")))


def test_bundle_saves_every_endpoint(sport_dbs, sport_json):
    from sports.config import load_sport
    from sports.extract import fetch_game_bundle

    with Session(sport_dbs("nba").bronze) as b:
        assert fetch_game_bundle(FakeClient(_routes(sport_json, "NBA", 4812554)), load_sport("nba"), 4812554, b)
        b.commit()
    assert _endpoints(sport_dbs, "nba") == ["game", "pbp", "stats_full", "stats_q1", "stats_q2", "stats_q3", "stats_q4"]
    with Session(sport_dbs("nhl").bronze) as b:
        assert fetch_game_bundle(FakeClient(_routes(sport_json, "NHL", 4774892)), load_sport("nhl"), 4774892, b)
        b.commit()
    assert _endpoints(sport_dbs, "nhl") == ["game", "pbp", "stats_full"]


def test_list_competition_follows_paging_and_stops_at_season(sport_dbs, sport_json):
    from sports.config import load_sport
    from sports.extract import list_competition_games

    page1 = sport_json("comp103_results.json")
    page2 = copy.deepcopy(page1)
    for g in page2["games"]:
        g["seasonNum"], g["id"] = 85, g["id"] + 1_000_000
    page2["paging"] = {}
    calls = []

    def route(url, params):
        calls.append(url)
        return page1 if "games/results" in url else page2

    with Session(sport_dbs("nba").bronze) as b:
        games = list_competition_games(FakeClient(route), load_sport("nba"), 2, bronze_session=b)
        b.commit()
    assert games and all(g["seasonNum"] == 87 for g in games) and all(g["statusGroup"] == 4 for g in games)
    assert len(calls) == 2 and "aftergame=" in calls[1] and "direction=-1" in calls[1]
    assert _endpoints(sport_dbs, "nba") == ["list", "list"]


def test_resume_skips_downloaded(sport_dbs, sport_json):
    from sports.config import load_sport
    from sports.extract import run_ingest

    nba = load_sport("nba")
    r1, r2 = _routes(sport_json, "NBA", 4812554), _routes(sport_json, "NBA_OT", 4812441, stats=False, pbp=False)

    def both(url, params):
        return r1(url, params) or r2(url, params)

    first = FakeClient(both, fail_on=lambda u, p: int(p.get("gameId", 0)) == 4812441)
    rep = run_ingest(nba, [4812554, 4812441], first)
    assert rep.stopped and rep.downloaded == 1
    second = FakeClient(both)
    rep2 = run_ingest(nba, [4812554, 4812441], second)
    assert rep2.skipped == 1 and not rep2.stopped
    assert not any(int(p.get("gameId", 0)) == 4812554 or int(p.get("games", 0)) == 4812554 for _, p in second.calls)


def test_ingest_builds_silver_and_gold(sport_dbs, sport_json):
    from sports.config import load_sport
    from sports.extract import run_ingest

    rep = run_ingest(load_sport("nba"), [4812554], FakeClient(_routes(sport_json, "NBA", 4812554)))
    assert rep.downloaded == 1 and rep.failed == 0
    tg = pd.read_sql("select * from team_game", sport_dbs("nba").gold)
    assert len(tg) == 2 and set(tg.team_id) == {1311, 1326}


def test_list_team_games_filters_competition(sport_json):
    from sports.config import load_sport
    from sports.extract import list_team_games

    page = sport_json("NBA_results_1311.json")
    games = list_team_games(FakeClient(lambda u, p: page if "results" in u else {"games": []}), load_sport("nba"), 1311, 5)
    assert len(games) == 5 and all(g["competitionId"] == 103 and g["statusGroup"] == 4 for g in games)
    assert [g["startTime"] for g in games] == sorted((g["startTime"] for g in games), reverse=True)


# ----------------------------------------------------------------------------- revisión final: ingesta interrumpida

def test_interrupted_ingest_is_recovered(sport_dbs, sport_json):
    """Un corte que no es StopRun (Ctrl-C, rerun de Streamlit) no deja partidos en Bronze sin Silver."""
    from sports.config import load_sport
    from sports.extract import run_ingest

    nba = load_sport("nba")

    def boom(i, total, text):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_ingest(nba, [4812554], FakeClient(_routes(sport_json, "NBA", 4812554)), boom)
    rep = run_ingest(nba, [4812554], FakeClient(_routes(sport_json, "NBA", 4812554)))
    with sport_dbs("nba").silver.connect() as c:
        assert c.execute(text("select count(*) from game")).scalar() == 1
    assert len(pd.read_sql("select * from team_game", sport_dbs("nba").gold)) == 2
    assert rep.downloaded == 0


def test_stranded_bronze_games_are_loaded(sport_dbs, sport_json):
    """Partidos que quedaron en Bronze sin pasar a Silver (corrida anterior cortada) se cargan en la siguiente."""
    from sports.config import load_sport
    from sports.extract import fetch_game_bundle, run_ingest

    nba = load_sport("nba")
    with Session(sport_dbs("nba").bronze) as b:
        fetch_game_bundle(FakeClient(_routes(sport_json, "NBA", 4812554)), nba, 4812554, b)
        b.commit()
    client = FakeClient(lambda u, p: None)
    rep = run_ingest(nba, [4812554], client)
    assert rep.skipped == 1 and client.count == 0
    with sport_dbs("nba").silver.connect() as c:
        assert c.execute(text("select count(*) from game")).scalar() == 1
