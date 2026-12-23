from analysis import match_info as mi


def test_parse_scheduled_match(fixture_json):
    info = mi.parse_match_info(fixture_json("game_4732607_scheduled.json"))
    assert info["referee"] == "Mario Di Loreto" and info["venue"] == "Stadio Comunale Luigi Ferraris"
    assert info["home"]["name"] == "Genoa" and info["home"]["is_probable"] is True and len(info["home"]["starting"]) == 11
    names = {m["name"] for m in info["home"]["missing"]}
    assert {"Leo Oestigaard", "Lorenzo Colombo"} <= names
    oest = next(m for m in info["home"]["missing"] if m["name"] == "Leo Oestigaard")
    assert oest["position"] == "Defensor" and oest["reason"] == "Virus"
    assert {d["name"] for d in info["away"]["doubtful"]} == {"Ricardo Rodriguez"}
    assert 13854543 in mi.unavailable_player_ids(info) and len(mi.probable_starter_ids(info)) == 22
    back = {m["name"]: m["expected_return"] for side in ("home", "away") for kind in ("missing", "doubtful") for m in info[side][kind]}
    assert back["Alessio Cacciamani"] == "mediados de diciembre de 2026" and back["Ardian Ismajli"] == "aprox. 1-2 semanas"
    assert back["Lorenzo Colombo"] == "Fuera de la temporada"                       # lo que ya viene en español no se toca


def test_parse_match_without_lineups(fixture_json):
    info = mi.parse_match_info(fixture_json("game_4788258_general_friendly.json"))
    assert info["has_lineups"] is False and info["referee"] is None and info["home"]["missing"] == []


def _game(is_probable, members, squad):
    comp = {"id": 1, "name": "Local", "lineups": {"isProbable": is_probable, "members": members}}
    return {"game": {"id": 9, "members": [{"id": i, "name": f"J{i}"} for i in squad], "homeCompetitor": comp,
                     "awayCompetitor": {"id": 2, "name": "Visita"}}}


def test_suspension_reason_and_doubtful_ids():
    members = [{"id": 1, "statusText": "Starting"}, {"id": 2, "statusText": "Substitute"},
               {"id": 3, "statusText": "Missing", "injury": None, "suspension": {"id": 1, "name": "Tarjeta Roja"}},
               {"id": 4, "statusText": "Doubtful", "injury": {"reason": "Rodilla"}}]
    info = mi.parse_match_info(_game(False, members, [1, 2, 3, 4, 5]))
    assert info["home"]["missing"][0]["reason"] == "Sanción: Tarjeta Roja"
    assert mi.doubtful_player_ids(info) == {4} and 3 in mi.unavailable_player_ids(info)
    assert mi.lineup_status(info, 1) == "oficial" and mi.lineup_status(info, 2) is None


def test_not_called_up_only_with_official_lineup():
    members = [{"id": 1, "statusText": "Starting"}, {"id": 2, "statusText": "Substitute"}]
    official = mi.parse_match_info(_game(False, members, [1, 2]))
    assert mi.not_called_up_ids(official, {1: {1, 2, 7}}) == {7}          # 7 jugó antes y no está en la lista
    probable = mi.parse_match_info(_game(True, members, [1, 2]))
    assert mi.lineup_status(probable, 1) == "probable"
    assert mi.not_called_up_ids(probable, {1: {1, 2, 7}}) == set()          # alineación probable: no se deduce


def test_game_detail_none_when_blocked():
    from sports.http import ApiClient, Pacer
    from tests._http_fakes import FakeSession

    p = Pacer(0.0)
    p.block("HTTP 429")
    session = FakeSession([])
    assert mi.fetch_game_detail(1, client=ApiClient(0, 5, session=session, pacer=p)) is None and session.calls == []


def test_game_detail_through_client():
    from sports.http import ApiClient, Pacer
    from tests._http_fakes import FakeResp, FakeSession

    session = FakeSession([FakeResp(200, {"game": {"id": 7}})])
    assert mi.fetch_game_detail(7, client=ApiClient(0, 5, session=session, pacer=Pacer(0.0))) == {"game": {"id": 7}}
    assert session.calls[0][1]["gameId"] == 7


def test_day_games_blocked_says_why():
    from extract.api_client import football_pacer

    football_pacer().block("HTTP 429")
    data, problem = mi.fetch_day_games("22/12/2026")
    assert data is None and "429" in problem


def test_day_games_through_client():
    from sports.http import ApiClient, Pacer
    from tests._http_fakes import FakeResp, FakeSession

    session = FakeSession([FakeResp(200, {"games": []})])
    data, problem = mi.fetch_day_games("22/12/2026", client=ApiClient(0, 5, session=session, pacer=Pacer(0.0)))
    assert data == {"games": []} and problem is None
    assert session.calls[0][1]["startDate"] == session.calls[0][1]["endDate"] == "22/12/2026"
