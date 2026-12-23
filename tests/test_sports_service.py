"""Servicio de la interfaz para NBA/NHL: cartelera, vista del partido y últimos partidos."""
from datetime import datetime

from tests.test_sports_extract import FakeClient
from tests.test_sports_silver import _load


def test_parse_fixtures_default_is_football_only(sport_json):
    from analysis.match_info import parse_fixtures

    assert parse_fixtures(sport_json("allscores_nba.json")) == []


def test_day_fixtures_nba_only(sport_json):
    from sports.config import load_sport
    from sports.service import day_fixtures

    client = FakeClient(lambda u, p: sport_json("allscores_nba.json") if "allscores" in u else None)
    games = day_fixtures(load_sport("nba"), "16/12/2026", client)
    assert len(games) == 16 and all(g["home_id"] and g["away_id"] and g["game_id"] for g in games)
    assert {g["Torneo"] for g in games} == {"NBA"}
    url, params = client.calls[0]
    assert params["sports"] == 2 and params["startDate"] == params["endDate"] == "16/12/2026"


def test_match_view_injuries(sport_json):
    from sports.config import load_sport
    from sports.service import match_view

    view = match_view(load_sport("nba"), sport_json("NBA_4812554_game.json"), datetime(2026, 12, 16, 22, 30))
    clippers = [i for i in view["injuries"] if i["team"] == "Los Angeles Clippers"]
    assert {"team": "Los Angeles Clippers", "player": "Bradley Beal", "status": "Baja", "reason": "Knee",
            "expected_return": "31 de diciembre de 2026", "checked_at": "17:30"} in clippers        # la fuente manda 12/31/2026
    assert any(i["player"] == "Aaron Gordon" and i["status"] == "Duda" for i in clippers)
    assert view["home"]["record"] == "8-17" and view["venue"] == "Spectrum Center" and view["game_type"] == "regular"
    assert view["periods"][0] == ("1C", 35, 27)
    nhl = match_view(load_sport("nhl"), sport_json("NHL_4774892_game.json"), datetime(2026, 12, 16, 22, 30))
    assert nhl["home"]["record"] == "13-17-6"


def test_team_recent_columns(sport_dbs, sport_json):
    from sports.basketball.gold import build_nba_gold
    from sports.config import load_sport
    from sports.service import team_recent

    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json")
    build_nba_gold(load_sport("nba"))
    df = team_recent(load_sport("nba"), 1311, 10)
    assert len(df) == 1 and df.iloc[0]["Resultado"] == "109-86 G" and df.iloc[0]["Rival"] == "Los Angeles Clippers"
    assert df.iloc[0]["Sede"] == "Casa" and "Pace" in df.columns and df.iloc[0]["Fecha"] == "2026-12-16"


def test_team_recent_empty_without_data(sport_dbs):
    from sports.config import load_sport
    from sports.service import team_recent

    assert team_recent(load_sport("nhl"), 6420, 10).empty


def test_ensure_teams_history_downloads_latest(sport_dbs, sport_json):
    from sports.config import load_sport
    from sports.service import ensure_teams_history
    from tests.test_sports_extract import _routes

    game_route = _routes(sport_json, "NBA", 4812554)

    def route(url, params):
        return sport_json("NBA_results_1311.json") if "games/results" in url else game_route(url, params)

    rep = ensure_teams_history(load_sport("nba"), [1311], 1, FakeClient(route))
    assert rep.downloaded == 1 and not rep.stopped
