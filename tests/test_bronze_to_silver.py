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
