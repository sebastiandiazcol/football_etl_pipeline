"""Sección 1, paso 7: Gold no inventa ceros. Marcador, goles del 1T, estadísticas de jugador y medias móviles que no
se conocen quedan nulos; un 0 solo sale de un 0 de la API o de una regla verificada (con lista, lo ausente es 0)."""
import json

import pandas as pd

HOME, AWAY, MATCH = 154, 131, 4750685          # fixture: 0-4, goles de 131 a los 51, 65, 71 y 76
KEEPER = 627873                                # titular local sin tiros


def _gold(fixture_json, mutate=None):
    from db.database import SessionGold, SessionSilver, engine_gold
    from transform.bronze_to_silver import BronzeToSilverETL
    from transform.silver_to_gold import SilverToGoldETL

    g = fixture_json("game_4750685_general.json")
    if mutate:
        mutate(g["game"])
    stats = {"Partido_Completo": fixture_json("game_4750685_stats_ft.json"),
             "Primer_Tiempo": fixture_json("game_4750685_stats_ht.json"),
             "Segundo_Tiempo": fixture_json("game_4750685_stats_2h.json")}
    s, go = SessionSilver(), SessionGold()
    BronzeToSilverETL(s).process_match(json.dumps(g), json.dumps(stats))
    SilverToGoldETL(s, go).process_match_to_gold(MATCH)
    s.close()
    go.close()
    return engine_gold


def _team(eng, team_id):
    return pd.read_sql(f"SELECT * FROM fact_team_match WHERE match_id={MATCH} AND team_id={team_id}", eng).iloc[0]


def _player(eng, player_id):
    return pd.read_sql(f"SELECT * FROM fact_player_match WHERE match_id={MATCH} AND player_id={player_id}", eng).iloc[0]


def _member(game, player_id):
    for side in ("homeCompetitor", "awayCompetitor"):
        for m in game[side]["lineups"]["members"]:
            if m.get("id") == player_id:
                return m
    raise KeyError(player_id)


def test_unknown_score_gives_null_goals_and_flags(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, lambda g: g["homeCompetitor"].pop("score"))
    row = _team(eng, HOME)
    for col in ("goals_for", "total_goals", "is_btts", "is_over_2_5", "points", "goals_2h_for", "overperformance"):
        assert pd.isna(row[col]), col
    assert row.match_result is None and row.goals_against == 4      # lo que sí se sabe (goles del rival) se conserva


def test_goal_without_minute_makes_half_time_unknown(fixture_json, fresh_dbs):
    def drop_minute(g):
        next(e for e in g["events"] if (e.get("eventType") or {}).get("name") == "Gol")["gameTime"] = None

    row = _team(_gold(fixture_json, drop_minute), AWAY)
    assert row.ht_available == 0 and pd.isna(row.goals_ht_for) and pd.isna(row.is_over_0_5_ht)
    assert row.goals_for == 4                                       # el marcador final sigue


def test_starter_without_stats_list_is_null(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, lambda g: _member(g, KEEPER).pop("stats"))
    p = _player(eng, KEEPER)
    for col in ("minutes_played", "total_shots", "goals", "fouls_committed", "passes_completed", "xg"):
        assert pd.isna(p[col]), col


def test_bench_player_without_stats_is_zero(fixture_json, fresh_dbs):
    eng = _gold(fixture_json)
    bench = pd.read_sql(f"SELECT * FROM fact_player_match WHERE match_id={MATCH} AND is_starter=0 "
                        "AND stats_source IS NULL", eng)
    assert not bench.empty
    assert (bench.minutes_played == 0).all() and (bench.total_shots == 0).all()


def test_rolling_averages_keep_nulls(fixture_json, fresh_dbs):
    from transform.silver_to_gold import compute_rolling_averages

    eng = _gold(fixture_json)
    compute_rolling_averages()
    assert pd.isna(_team(eng, AWAY).goals_for_roll3)               # primer partido: no hay anteriores


def test_sample_skips_rows_without_score(fixture_json, fresh_dbs):
    from analysis.loaders import load_team_sample

    _gold(fixture_json, lambda g: g["homeCompetitor"].pop("score"))
    assert MATCH not in set(load_team_sample(AWAY, 10)["match_id"])


def test_retrospective_sample_skips_undated_rows(fixture_json, fresh_dbs):
    from analysis.loaders import load_team_sample

    def no_date(g):
        g["startTime"] = "??"

    _gold(fixture_json, no_date)
    assert MATCH not in set(load_team_sample(AWAY, 10, before_date=pd.Timestamp("2027-01-01"))["match_id"])
    assert MATCH in set(load_team_sample(AWAY, 10)["match_id"])    # en vivo completa la muestra, como antes


def test_schema_version_bumped_for_reprocess():
    from db.migrations import SCHEMA_VERSION

    assert SCHEMA_VERSION == 5


def test_red_card_without_minute_is_not_minute_zero(fixture_json, fresh_dbs):
    def red(game):
        game["events"].append({"competitorId": AWAY, "statusId": 8, "stageId": 9, "gameTime": None, "playerId": 999,
                               "eventType": {"id": 3, "name": "Tarjeta Roja"}})

    eng = _gold(fixture_json, red)                          # minuto 0 la haría pasar por «roja temprana»
    assert pd.isna(_team(eng, AWAY).first_red_for_minute) and pd.isna(_team(eng, HOME).first_red_against_minute)


def test_first_goal_known_when_events_explain_the_score(fixture_json, fresh_dbs):
    eng = _gold(fixture_json)
    home, away = _team(eng, HOME), _team(eng, AWAY)
    assert (away.scored_first, away.conceded_first, away.first_goal_minute) == (1, 0, 51)
    assert (home.scored_first, home.conceded_first, home.first_goal_minute) == (0, 1, 51)


def test_first_goal_unknown_when_events_do_not_explain_the_score(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, lambda g: g["homeCompetitor"].update(score=1))      # 1-4 con 4 goles en los eventos
    for team in (HOME, AWAY):
        row = _team(eng, team)
        assert pd.isna(row.scored_first) and pd.isna(row.conceded_first) and pd.isna(row.first_goal_minute)


def test_goalless_match_has_no_first_goal(fixture_json, fresh_dbs):
    def goalless(game):
        game["awayCompetitor"]["score"] = 0
        game["events"] = [e for e in game["events"] if (e.get("eventType") or {}).get("name") != "Gol"]

    row = _team(_gold(fixture_json, goalless), AWAY)
    assert (row.scored_first, row.conceded_first) == (0, 0) and pd.isna(row.first_goal_minute)
