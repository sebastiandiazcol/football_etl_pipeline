import json

import pandas as pd


def _gold(fixture_json, fresh_dbs, general="game_4750685_general.json", with_stats=True):
    from db.database import SessionSilver, SessionGold, engine_gold
    from transform.bronze_to_silver import BronzeToSilverETL
    from transform.silver_to_gold import SilverToGoldETL

    g = fixture_json(general)
    stats = (
        {
            "Partido_Completo": fixture_json("game_4750685_stats_ft.json"),
            "Primer_Tiempo": fixture_json("game_4750685_stats_ht.json"),
            "Segundo_Tiempo": fixture_json("game_4750685_stats_2h.json"),
        }
        if with_stats
        else {}
    )
    s, go = SessionSilver(), SessionGold()
    BronzeToSilverETL(s).process_match(json.dumps(g), json.dumps(stats))
    SilverToGoldETL(s, go).process_match_to_gold(g["game"]["id"])
    return engine_gold


def test_team_row_uses_direct_total_shots_and_official_xg(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs)
    df = pd.read_sql("SELECT * FROM fact_team_match WHERE match_id=4750685", eng).set_index("team_id")
    rm, rs = df.loc[131], df.loc[154]
    assert (rm.total_shots_for, rm.shots_blocked_for, rs.total_shots_for) == (16, 2, 8)
    assert rm.total_shots_source == "stats"
    assert abs(rm.xg_for - 1.61) < 1e-9 and rm.xg_source == "stats"
    assert (rm.corners_for, rs.yellow_cards_for, rm.big_chances_for, rm.shots_inside_box_for) == (12, 3, 2, 11)
    assert (rm.stats_missing, rm.stats_missing_ht, rm.stats_missing_2h) == (0, 0, 0)


def test_ht_goals_known_and_zero(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs)
    rm = pd.read_sql("SELECT * FROM fact_team_match WHERE match_id=4750685 AND team_id=131", eng).iloc[0]
    assert rm.ht_available == 1 and rm.goals_ht_for == 0 and rm.goals_2h_for == 4
    assert rm.first_red_for_minute is None or pd.isna(rm.first_red_for_minute)


def test_fact_event_and_fact_shot(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs)
    ev = pd.read_sql("SELECT * FROM fact_event WHERE match_id=4750685", eng)
    sh = pd.read_sql("SELECT * FROM fact_shot WHERE match_id=4750685", eng)
    assert len(ev) == 18 and ev.is_goal.sum() == 4 and ev.is_yellow.sum() == 4 and ev.is_sub.sum() == 10
    # a puerta = Gol (4) + Atajado (3 local + 4 visitante) = 11
    assert len(sh) == 24 and sh.is_goal.sum() == 4 and sh.is_on_target.sum() == 11
    assert set(sh.opponent_id) == {131, 154}


def test_player_rows_from_lineup_stats_and_cards(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs)
    p = pd.read_sql("SELECT * FROM fact_player_match WHERE match_id=4750685", eng).set_index("player_id")
    rud, fort, vini = p.loc[334865], p.loc[70994144], p.loc[3235657]
    assert (rud.goals, rud.shots_on_target, rud.rating, rud.position_name, rud.formation_line, rud.stats_source) == (
        1, 1, 7.8, "Defensor", 2, "lineup",
    )
    assert fort.yellow_cards == 1 and rud.yellow_cards == 0
    assert vini.total_shots == 4 and vini.shots_blocked == 1


def test_friendly_without_stats_is_flagged_and_xg_null(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs, general="game_4788258_general_friendly.json", with_stats=False)
    rm = pd.read_sql("SELECT * FROM fact_team_match WHERE match_id=4788258 AND team_id=131", eng).iloc[0]
    assert rm.stats_missing == 1 and pd.isna(rm.xg_for) and pd.isna(rm.xg_source)
    # único gol al minuto 81: los eventos cuadran con el marcador, así que el 1T (0-0) es confiable
    assert rm.ht_available == 1 and rm.goals_ht_for == 0


def test_ht_null_when_events_do_not_match_score(fixture_json, fresh_dbs):
    g = fixture_json("game_4750685_general.json")
    g["game"]["events"] = []  # sin eventos pero 4 goles en el marcador, y sin marcador al descanso
    g["game"]["stages"] = []
    from db.database import SessionSilver, SessionGold, engine_gold
    from transform.bronze_to_silver import BronzeToSilverETL
    from transform.silver_to_gold import SilverToGoldETL

    s, go = SessionSilver(), SessionGold()
    BronzeToSilverETL(s).process_match(json.dumps(g), json.dumps({}))
    SilverToGoldETL(s, go).process_match_to_gold(4750685)
    rm = pd.read_sql("SELECT * FROM fact_team_match WHERE match_id=4750685 AND team_id=131", engine_gold).iloc[0]
    assert rm.ht_available == 0 and pd.isna(rm.goals_ht_for) and pd.isna(rm.total_goals_ht)
