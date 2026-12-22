import json


def _load(fixture_json, fresh_dbs):
    from db.database import SessionSilver
    from transform.bronze_to_silver import BronzeToSilverETL

    general = fixture_json("game_4750685_general.json")
    stats = {
        "Partido_Completo": fixture_json("game_4750685_stats_ft.json"),
        "Primer_Tiempo": fixture_json("game_4750685_stats_ht.json"),
        "Segundo_Tiempo": fixture_json("game_4750685_stats_2h.json"),
    }
    s = SessionSilver()
    BronzeToSilverETL(s).process_match(json.dumps(general), json.dumps(stats))
    return s


def test_lineup_player_stats_parsed(fixture_json, fresh_dbs):
    from db.models.silver_models import MatchLineupSilver

    s = _load(fixture_json, fresh_dbs)
    r = s.query(MatchLineupSilver).filter_by(match_id=4750685, player_id=334865).one()
    assert (r.goals, r.shots_on_target, r.total_shots) == (1, 1, 1)
    assert r.xg == 0.23 and r.rating == 7.8 and r.minutes_played == 90
    assert r.position_name == "Defensor" and r.formation_line == 2


def test_lineup_blocked_and_assists(fixture_json, fresh_dbs):
    from db.models.silver_models import MatchLineupSilver

    s = _load(fixture_json, fresh_dbs)
    v = s.query(MatchLineupSilver).filter_by(match_id=4750685, player_id=3235657).one()
    g = s.query(MatchLineupSilver).filter_by(match_id=4750685, player_id=61736514).one()
    assert v.total_shots == 4 and v.shots_blocked == 1
    assert g.assists == 2 and g.minutes_played == 79


def test_substitute_without_stats_has_nulls(fixture_json, fresh_dbs):
    from db.models.silver_models import MatchLineupSilver

    s = _load(fixture_json, fresh_dbs)
    rows = (
        s.query(MatchLineupSilver)
        .filter_by(match_id=4750685)
        .filter(MatchLineupSilver.status_text == "Missing")
        .all()
    )
    assert rows and all(r.goals is None and r.total_shots is None for r in rows)


# --- sección 1: minuto de descuento leído; marcador y fecha ausentes quedan nulos ---

import pytest  # noqa: E402

from transform.bronze_to_silver import BronzeToSilverETL, parse_shot_time  # noqa: E402


@pytest.mark.parametrize("raw,expected", [("90 + 2", (90.0, 2.0)), ("45 + 1", (45.0, 1.0)), ("3'", (3.0, 0.0)),
                                          ("90", (90.0, 0.0)), ("90+4'", (90.0, 4.0)), (None, (None, None)),
                                          ("", (None, None)), ("abc", (None, None))])
def test_parse_shot_time(raw, expected):
    assert parse_shot_time(raw) == expected


def _general(fixture_json, **changes):
    g = fixture_json("game_4750685_general.json")
    for key, value in changes.items():
        if key == "home_score":
            if value is None:
                g["game"]["homeCompetitor"].pop("score", None)
            else:
                g["game"]["homeCompetitor"]["score"] = value
        else:
            g["game"][key] = value
    return g


def test_missing_score_is_null(fixture_json):
    meta = BronzeToSilverETL(None)._parse_match_metadata(_general(fixture_json, home_score=None))
    assert meta["home_score"] is None and meta["away_score"] is not None


def test_negative_score_is_null(fixture_json):
    assert BronzeToSilverETL(None)._parse_match_metadata(_general(fixture_json, home_score=-1))["home_score"] is None


def test_bad_start_time_is_null(fixture_json):
    assert BronzeToSilverETL(None)._parse_match_metadata(_general(fixture_json, startTime="??"))["match_date"] is None


def test_stoppage_time_shot_keeps_minute_and_added_time(fixture_json, fresh_dbs):
    from db.database import SessionSilver
    from db.models.silver_models import MatchShotSilver

    g = fixture_json("game_4750685_general.json")
    g["game"]["chartEvents"]["events"][0]["time"] = "90 + 2"
    s = SessionSilver()
    BronzeToSilverETL(s).process_match(json.dumps(g), json.dumps({}))
    shots = s.query(MatchShotSilver).filter_by(match_id=4750685).all()
    late = [x for x in shots if x.shot_added_time == 2.0]
    assert len(late) == 1 and late[0].shot_minute == 90.0
    assert not [x for x in shots if x.shot_minute == 0.0]
    s.close()


def test_own_goal_is_not_a_shot_of_the_player():
    """Un autogol llega en el mapa de tiros con el equipo y el nombre de quien se lo mete: ni lo remató ni lo marcó."""
    from transform.bronze_to_silver import BronzeToSilverETL

    goal = {"status": 6, "subType": 7, "competitorNum": 1, "playerId": 7, "time": "30'", "xg": "0.10", "outcome": {"id": 1, "name": "Gol"}}
    shots = BronzeToSilverETL._parse_shotmap(None, 1, [goal, {**goal, "subType": 10, "xg": "-"}], 10, 20, {})
    assert [s["xg"] for s in shots] == [0.10]
