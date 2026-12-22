"""Historial hacia atrás: los últimos partidos oficiales de un equipo, siguiendo las páginas anteriores de la API."""
from analysis import strength
from extract.api_client import SITE
from tests._http_fakes import FakeResp, FakeSession

TEAM = 131


def _game(i, comp="LaLiga", score=1, status=4):
    """`i` crece hacia atrás en el tiempo: 0 es el más nuevo."""
    return {"id": 1000 + i, "statusGroup": status, "competitionDisplayName": comp, "startTime": f"{2026 - i // 300}-{12 - (i % 300) // 25:02d}-{25 - i % 25:02d}T12:00:00-05:00",
            "homeCompetitor": {"id": TEAM, "name": "A", "score": score}, "awayCompetitor": {"id": 7, "name": "B", "score": score}}


def _games(first, official, friendly):
    return ([_game(first + i) for i in range(official)]
            + [_game(first + official + i, "Partido Amistoso") for i in range(friendly)])


def _page(games, previous=None):
    return FakeResp(200, {"games": games, "paging": {"previousPage": previous} if previous else {}})


def _client(*responses):
    from sports.http import ApiClient, Pacer

    session = FakeSession(responses)
    return ApiClient(0, 50, session=session, pacer=Pacer(0.0)), session


def test_history_follows_pages_until_40_official():
    client, session = _client(_page(_games(0, 20, 6), "/web/games/?p=2"), _page(_games(26, 22, 4), "/web/games/?p=3"))
    games = strength.fetch_team_history(TEAM, 40, client=client)
    assert len(session.calls) == 2 and len({g["id"] for g in games}) == 52
    assert session.calls[0][1]["competitors"] == TEAM and session.calls[1] == (SITE + "/web/games/?p=2", None)
    assert strength.last_problem(TEAM) is None


def test_friendlies_do_not_fill_the_quota():
    """26 partidos en la primera página, pero solo 20 oficiales: para 22 hay que seguir."""
    client, session = _client(_page(_games(0, 20, 6), "/web/games/?p=2"), _page(_games(26, 5, 0), "/web/games/?p=3"))
    strength.fetch_team_history(TEAM, 22, client=client)
    assert len(session.calls) == 2


def test_history_stops_without_previous_page():
    client, session = _client(_page(_games(0, 5, 0)))
    assert len(strength.fetch_team_history(TEAM, 40, client=client)) == 5 and len(session.calls) == 1
    assert strength.last_problem(TEAM) is None


def test_history_respects_page_limit_and_drops_repeated_games():
    client, session = _client(*[_page(_games(i * 4, 5, 0), f"/web/games/?p={i + 2}") for i in range(3)])
    games = strength.fetch_team_history(TEAM, 40, client=client, max_pages=3)
    assert len(session.calls) == 3 and [g["id"] for g in games] == list(range(1000, 1013))   # se solapan de a uno


def test_history_partial_on_429_reports_problem():
    client, session = _client(_page(_games(0, 20, 6), "/web/games/?p=2"), FakeResp(429))
    games = strength.fetch_team_history(TEAM, 40, client=client)
    assert len(games) == 26 and "429" in strength.last_problem(TEAM)


def test_history_partial_on_server_error_and_empty_answer():
    client, _ = _client(_page(_games(0, 3, 0), "/web/games/?p=2"), FakeResp(503), FakeResp(503))
    assert len(strength.fetch_team_history(TEAM, 40, client=client)) == 3 and "503" in strength.last_problem(TEAM)
    client, _ = _client(_page([]))
    assert strength.fetch_team_history(TEAM, 40, client=client) == [] and "sin partidos" in strength.last_problem(TEAM)


def test_postponed_match_does_not_count_as_official():
    postponed = _game(0, score=-1)
    client, session = _client(_page([postponed, _game(1)], "/web/games/?p=2"), _page([_game(2)]))
    strength.fetch_team_history(TEAM, 2, client=client)
    assert len(session.calls) == 2


def test_history_ids_count_only_official():
    import main

    games = [_game(0), _game(1, "Partido Amistoso"), _game(2, "Copa del Rey"), _game(3, "UEFA Champions League"), _game(4)]
    assert main.history_match_ids(games[::-1], 3) == [1000, 1001, 1002, 1003]
    assert main.history_match_ids(games, 40) == [1000, 1001, 1002, 1003, 1004]
    assert main.history_match_ids([_game(0, score=-1), _game(1, status=3), _game(2)], 1) == [1002]
    assert main.history_match_ids([], 40) == []


def test_chosen_matches_are_the_ones_processed(fresh_dbs, monkeypatch):
    import main

    calls = []
    monkeypatch.setattr(main, "run_full_pipeline", lambda mid, client=None: calls.append(mid) or True)
    games = _games(0, 6, 2)
    assert main.process_team_matches(TEAM, games=games, match_ids=[1000, 1006]) == 2 and calls == [1000, 1006]


def test_strength_ignores_postponed_matches():
    """El marcador −1 de un aplazado contaba como empate con −1 goles."""
    games = [_game(0, score=-1), _game(1, score=2), _game(2, score=2)]
    s = strength.summarize_strength(games, TEAM)
    assert (s["matches_n"], s["gf_pg"], s["ppg"]) == (2, 2.0, 1.0)


def test_config_has_the_history_settings():
    from extract.api_client import data_config

    cfg = data_config()
    assert (cfg["official_matches"], cfg["max_sample"], cfg["max_history_pages"]) == (40, 40, 6)
