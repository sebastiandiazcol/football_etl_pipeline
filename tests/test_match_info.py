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


def test_parse_match_without_lineups(fixture_json):
    info = mi.parse_match_info(fixture_json("game_4788258_general_friendly.json"))
    assert info["has_lineups"] is False and info["referee"] is None and info["home"]["missing"] == []
