"""Sección 1, paso 6: controles por partido. Lo que no cuadra (1T + 2T = total, jugadores = equipo, minutos válidos,
tiros repetidos) se marca en `data_check` y se excluye solo esa estadística de ese partido."""
import json

import pandas as pd
import pytest

from transform import data_checks as dc

# Partido real 0-4. En la captura original dos estadísticas no cuadraban (córners del 154: total 4, mitades 1 + 2;
# tiros bloqueados del 131: 2 contra 1 + 0): el 2T se ajustó a mano y aquí cada prueba crea su propio descuadre.
HOME, AWAY, MATCH = 154, 131, 4750685
AWAY_KEEPER = 211012                       # titular visitante con «Total Remates» 0


# ----------------------------------------------------------------------------- funciones puras

def test_base_keys_are_the_gold_count_keys():
    from transform.silver_to_gold import COUNT_KEYS

    assert set(dc.BASE_KEYS) == set(COUNT_KEYS) | {"total_shots"}


def test_halves_mismatches_only_with_all_three_values():
    stats = {"corners_for": 7, "corners_ht_for": 3, "corners_2h_for": 3, "fouls_for": 10, "fouls_ht_for": 4,
             "fouls_2h_for": 6, "yellow_cards_for": 2, "yellow_cards_ht_for": None, "yellow_cards_2h_for": 1}
    assert dc.halves_mismatches(stats) == ["corners"]


def _p(pid, minutes=90, shots=1, sot=0, fouls=1, goals=0, source="lineup"):
    return {"player_id": pid, "minutes_played": minutes, "total_shots": shots, "shots_on_target": sot,
            "fouls_committed": fouls, "goals": goals, "stats_source": source}


def test_player_sums_against_team():
    team = {"total_shots_for": 3, "shots_on_target_for": 0, "fouls_for": 2, "goals_for": 1}
    players = [_p(1, goals=1), _p(2), _p(3, minutes=0, shots=0, fouls=0, source=None)]
    assert dc.player_sum_mismatches(players, team, own_goals_for=0) == ["total_shots"]
    assert dc.player_sum_mismatches(players, dict(team, goals_for=2), own_goals_for=1) == ["total_shots"]
    assert "goals" in dc.player_sum_mismatches(players, dict(team, goals_for=2), own_goals_for=0)


def test_player_sums_skipped_when_someone_played_without_list():
    team = {"total_shots_for": 9, "shots_on_target_for": 9, "fouls_for": 9, "goals_for": 9}
    assert dc.player_sum_mismatches([_p(1), _p(2, source="shotmap")], team, own_goals_for=0) == []


def test_minutes_problems():
    players = [{"player_id": 1, "minutes_played": 95}, {"player_id": 2, "minutes_played": 90},
               {"player_id": 3, "minutes_played": -1}, {"player_id": 4, "minutes_played": None}]
    assert dc.minutes_problems(players, extra_time=False) == [1, 3]
    assert dc.minutes_problems([{"player_id": 5, "minutes_played": 110}], extra_time=True) == []


def test_duplicate_shots_keep_the_first():
    a = {"team_id": 1, "player_id": 9, "minute": 90.0, "added_time": 2.0, "xg": 0.1, "outcome": "Fallado",
         "position_x": 10.0, "position_y": 20.0}
    b = dict(a, added_time=4.0)                     # otro tiro del mismo jugador en el descuento
    assert dc.duplicate_shots([a, b, dict(a)]) == [2]


def test_duplicate_events_need_the_same_added_time_and_a_known_player():
    goal = {"type_id": 1, "sub_type": "Gol de campo", "minute": 90.0, "added_time": 2.0, "team_id": 1, "player_id": 9}
    brace = dict(goal, added_time=5.0)              # doblete real a los 90+2 y 90+5 (partido 4741996)
    assert dc.duplicate_events([goal, brace, dict(goal)]) == [2]
    unknown = dict(goal, type_id=1000, player_id=None)          # dos cambios sin nombre no son el mismo cambio
    assert dc.duplicate_events([unknown, dict(unknown)]) == []
    assert dc.duplicate_shots([dict(goal, minute=None), dict(goal, minute=None)]) == []


def test_ninety_minute_score_against_the_goals():
    goals = [{"team_id": 1, "minute": 23.0}, {"team_id": 2, "minute": 43.0}, {"team_id": 2, "minute": 97.0},
             {"team_id": 2, "minute": 99.0}, {"team_id": 1, "minute": 109.0}]      # partido 4870812
    final = {1: 2, 2: 3}
    assert dc.goals_at_90(goals, final) == {1: 1, 2: 1}
    assert dc.goals_at_90(goals[:-1], final) is None                               # falta un gol: no se puede saber
    assert dc.goals_at_90([dict(goals[0], minute=None), *goals[1:]], final) is None


def test_note_summarizes_checks():
    from analysis.pipeline import data_check_note

    checks = pd.DataFrame({"match_id": [1, 1, 2, 3], "check": ["mitades", "jugadores", "tiro_repetido", "sin_fecha"]})
    assert data_check_note(checks) == ("Control de datos: 3 estadísticas excluidas en 2 partidos de la muestra "
                                       "(mitades 1, jugadores 1, tiros repetidos 1)")
    assert data_check_note(checks.iloc[:1]).startswith("Control de datos: 1 estadística excluida en 1 partido de la")
    assert data_check_note(checks.iloc[3:]) is None and data_check_note(checks.iloc[0:0]) is None


def test_null_corners_excluded_from_count_mean():
    from analysis.models import weighted_mean

    assert weighted_mean(pd.Series([4.0, None, 6.0]), pd.Series([1.0, 1.0, 1.0])) == 5.0


# ----------------------------------------------------------------------------- de punta a punta (Silver → Gold)

def _stats(fixture_json):
    return {"Partido_Completo": fixture_json("game_4750685_stats_ft.json"),
            "Primer_Tiempo": fixture_json("game_4750685_stats_ht.json"),
            "Segundo_Tiempo": fixture_json("game_4750685_stats_2h.json")}


def _set_stat(stats_period, name, competitor, value):
    for s in stats_period["statistics"]:
        if s.get("name") == name and s.get("competitorId") == competitor:
            s["value"] = str(value)
            return
    raise KeyError((name, competitor))


def _member(game, player_id):
    for side in ("homeCompetitor", "awayCompetitor"):
        for m in game[side]["lineups"]["members"]:
            if m.get("id") == player_id:
                return m
    raise KeyError(player_id)


def _player_stat(member, type_id, value):
    for s in member["stats"]:
        if s.get("type") == type_id:
            s["value"] = value
            return
    raise KeyError(type_id)


def _gold(fixture_json, mutate_game=None, mutate_stats=None):
    from db.database import SessionGold, SessionSilver, engine_gold
    from transform.bronze_to_silver import BronzeToSilverETL
    from transform.silver_to_gold import SilverToGoldETL

    g, stats = fixture_json("game_4750685_general.json"), _stats(fixture_json)
    if mutate_game:
        mutate_game(g["game"])
    if mutate_stats:
        mutate_stats(stats)
    s, go = SessionSilver(), SessionGold()
    BronzeToSilverETL(s).process_match(json.dumps(g), json.dumps(stats))
    SilverToGoldETL(s, go).process_match_to_gold(MATCH)
    s.close()
    go.close()
    return engine_gold


def _team(eng, team_id):
    return pd.read_sql(f"SELECT * FROM fact_team_match WHERE match_id={MATCH} AND team_id={team_id}", eng).iloc[0]


def _players(eng, team_id):
    return pd.read_sql(f"SELECT * FROM fact_player_match WHERE match_id={MATCH} AND team_id={team_id}", eng)


def _count(eng, table, where="1=1"):
    return int(pd.read_sql(f"SELECT COUNT(*) AS n FROM {table} WHERE match_id={MATCH} AND {where}", eng).n[0])


def _checks(eng):
    rows = pd.read_sql(f"SELECT team_id, \"check\", stat FROM data_check WHERE match_id={MATCH}", eng)
    return {(int(r.team_id), r.check, r.stat) for r in rows.itertuples(index=False)}


def _corners_off_by_one(stats):
    _set_stat(stats["Partido_Completo"], "Saques de Esquina", HOME, 5)       # mitades: 1 + 3


def test_halves_mismatch_nulls_stat_and_records_check(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, mutate_stats=_corners_off_by_one)
    home, away = _team(eng, HOME), _team(eng, AWAY)
    assert pd.isna(home.corners_for) and pd.isna(home.corners_ht_for) and pd.isna(home.corners_2h_for)
    assert pd.isna(away.corners_against) and pd.isna(away.corners_ht_against)
    assert _checks(eng) == {(HOME, "mitades", "corners")}
    assert away.corners_for == 12 and home.total_shots_for == 8            # lo demás del partido se conserva


def test_consistent_halves_untouched(fixture_json, fresh_dbs):
    eng = _gold(fixture_json)
    assert _checks(eng) == set() and _team(eng, HOME).corners_for == 4


def _extra_time(game, away_at_90=4):
    game["stages"] = [{"id": 9, "homeCompetitorScore": 0, "awayCompetitorScore": away_at_90}, {"id": 10}]


def _last_goal_at(game, minute):
    [e for e in game["events"] if (e.get("eventType") or {}).get("name") == "Gol"][-1]["gameTime"] = minute


def test_extra_time_match_not_flagged(fixture_json, fresh_dbs):
    def extra(game):                                               # los jugadores suman 120 minutos y el equipo 90
        _extra_time(game)
        _player_stat(_member(game, AWAY_KEEPER), 3, "1")
        _player_stat(_member(game, AWAY_KEEPER), 30, "120'")

    eng = _gold(fixture_json, extra, lambda st: _set_stat(st["Partido_Completo"], "Saques de Esquina", AWAY, 14))
    assert _checks(eng) == set()
    assert _team(eng, AWAY).corners_for == 12                      # 90 minutos = 1T + 2T


def test_ninety_minute_score_that_includes_extra_time_goals_is_excluded(fixture_json, fresh_dbs):
    """La API a veces repite el marcador final en «Fin de los 90 minutos» (partidos 4870812 y 4899387)."""
    def wrong(game):
        _extra_time(game, away_at_90=4)
        _last_goal_at(game, 105.0)

    eng = _gold(fixture_json, wrong)
    for row in (_team(eng, HOME), _team(eng, AWAY)):
        assert pd.isna(row.goals_for) and pd.isna(row.goals_against) and pd.isna(row.is_over_2_5)
        assert pd.isna(row.scored_first)
    assert (0, "mitades", "goals") in _checks(eng) and _team(eng, AWAY).corners_for == 12


def test_right_ninety_minute_score_is_kept(fixture_json, fresh_dbs):
    def right(game):
        _extra_time(game, away_at_90=3)
        _last_goal_at(game, 105.0)

    eng = _gold(fixture_json, right)
    assert _team(eng, AWAY).goals_for == 3 and _checks(eng) == set()


def test_extra_time_without_ninety_minute_score_is_unknown(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, lambda g: g.update(stages=[{"id": 10}]))    # el marcador final no son los 90 minutos
    assert pd.isna(_team(eng, AWAY).goals_for) and (0, "sin_marcador", "") in _checks(eng)


def _half_time(game, home, away):
    game["stages"] = [{"id": 7, "homeCompetitorScore": home, "awayCompetitorScore": away}]


def test_half_time_score_fills_goals_the_events_do_not_explain(fixture_json, fresh_dbs):
    def missing_goals(game):                                       # 1-4 con un solo gol en los eventos (minuto 51)
        game["homeCompetitor"]["score"] = 1
        goals = [e for e in game["events"] if (e.get("eventType") or {}).get("name") == "Gol"]
        game["events"] = [e for e in game["events"] if e not in goals[1:]]
        _half_time(game, 1, 2)

    eng = _gold(fixture_json, missing_goals)
    home, away = _team(eng, HOME), _team(eng, AWAY)
    assert (away.ht_available, away.goals_ht_for, away.goals_ht_against, away.goals_2h_for) == (1, 2, 1, 2)
    assert (home.goals_ht_for, home.goals_2h_for, home.result_ht) == (1, 0, "L")
    assert not [c for c in _checks(eng) if c[1] == "mitades"]


@pytest.mark.parametrize("half_time, drop_events", [((0, 1), False), ((1, 0), True)])
def test_half_time_score_that_contradicts_goals_or_final_is_excluded(fixture_json, fresh_dbs, half_time, drop_events):
    """0-1 al descanso con el primer gol al 51; o 1-0 al descanso de un partido que terminó 0-4."""
    def wrong(game):
        _half_time(game, *half_time)
        if drop_events:
            game["events"] = []

    eng = _gold(fixture_json, wrong)
    row = _team(eng, AWAY)
    assert row.ht_available == 0 and pd.isna(row.goals_ht_for) and pd.isna(row.goals_2h_for) and pd.isna(row.is_btts_ht)
    assert row.goals_for == 4 and (0, "mitades", "goals_ht") in _checks(eng)


def test_empty_half_is_missing_data_not_a_mismatch(fixture_json, fresh_dbs):
    def zeros(stats):
        for s in stats["Primer_Tiempo"]["statistics"]:
            s["value"] = "0"

    eng = _gold(fixture_json, mutate_stats=zeros)
    assert not [c for c in _checks(eng) if c[1] == "mitades"]
    assert _team(eng, AWAY).corners_for == 12 and _team(eng, AWAY).stats_missing_ht == 1


def test_player_shots_mismatch_excluded(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, lambda g: _player_stat(_member(g, AWAY_KEEPER), 3, "1"))
    assert pd.isna(_team(eng, AWAY).total_shots_for) and pd.isna(_team(eng, HOME).total_shots_against)
    assert _players(eng, AWAY).total_shots.isna().all()
    assert _checks(eng) == {(AWAY, "jugadores", "total_shots")}


def _add_own_goal(game):
    game["events"].append({"competitorId": AWAY, "statusId": 6, "stageId": 7, "gameTime": 30.0, "addedTime": 0,
                           "playerId": 999, "isMajor": True,
                           "eventType": {"id": 1, "name": "Gol", "subTypeId": 2, "subTypeName": "Gol en contra"}})
    game["awayCompetitor"]["score"] = 5


def test_own_goal_explains_goal_difference(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, _add_own_goal)
    assert not [c for c in _checks(eng) if c[2] == "goals"]
    assert _players(eng, AWAY).goals.sum() == 4 and _team(eng, AWAY).goals_for == 5


def test_goal_difference_without_own_goal_flags_players(fixture_json, fresh_dbs):
    def more_goals(game):
        game["awayCompetitor"]["score"] = 5

    eng = _gold(fixture_json, more_goals)
    assert _players(eng, AWAY).goals.isna().all() and _team(eng, AWAY).goals_for == 5
    assert (AWAY, "jugadores", "goals") in _checks(eng)


def test_minutes_over_90_flagged(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, lambda g: _player_stat(_member(g, AWAY_KEEPER), 30, "95'"))
    p = _players(eng, AWAY).set_index("player_id").loc[AWAY_KEEPER]
    assert pd.isna(p.minutes_played) and (AWAY, "minutos", "") in _checks(eng)


def test_duplicate_shot_dropped(fixture_json, fresh_dbs):
    n = _count(_gold(fixture_json), "fact_shot")

    def twice(game):
        game["chartEvents"]["events"].append(dict(game["chartEvents"]["events"][0]))

    eng = _gold(fixture_json, twice)
    assert _count(eng, "fact_shot") == n and any(c[1] == "tiro_repetido" for c in _checks(eng))


def test_repeated_event_dropped_and_stoppage_brace_kept(fixture_json, fresh_dbs):
    def brace(game):
        last = [e for e in game["events"] if (e.get("eventType") or {}).get("name") == "Gol"][-2:]
        for event, added in zip(last, (2, 5)):
            event.update(gameTime=90.0, addedTime=added, playerId=last[0]["playerId"])

    def repeated(game):
        brace(game)
        game["events"].append(dict(next(e for e in game["events"] if e["eventType"]["name"] == "Gol")))

    for mutate, flagged in ((brace, False), (repeated, True)):
        eng = _gold(fixture_json, mutate)
        assert _count(eng, "fact_event", "is_goal = 1") == 4 and _team(eng, AWAY).ht_available == 1
        assert ((AWAY, "evento_repetido", "") in _checks(eng)) is flagged


def test_unknown_score_and_date_are_recorded(fixture_json, fresh_dbs):
    def broken(game):
        game["homeCompetitor"].pop("score")
        game["startTime"] = "??"

    checks = _checks(_gold(fixture_json, broken))
    assert (0, "sin_marcador", "") in checks and (0, "sin_fecha", "") in checks


def test_checks_are_rewritten_not_duplicated(fixture_json, fresh_dbs):
    _gold(fixture_json, mutate_stats=_corners_off_by_one)
    assert _count(_gold(fixture_json, mutate_stats=_corners_off_by_one), "data_check") == 1
    assert _count(_gold(fixture_json), "data_check") == 0          # el dato se corrigió en la fuente: la marca se va


def test_load_data_checks_for_sample(fixture_json, fresh_dbs):
    from analysis.loaders import load_data_checks

    _gold(fixture_json, mutate_stats=_corners_off_by_one)
    df = load_data_checks([MATCH, 1])
    assert set(df["match_id"]) == {MATCH} and "mitades" in set(df["check"])
    assert load_data_checks([]).empty and load_data_checks([1]).empty


def test_analysis_reports_what_was_excluded(fixture_json, fresh_dbs):
    from analysis.pipeline import AnalysisSettings, run_analysis

    def notes():
        res = run_analysis(HOME, AWAY, "Real Sociedad", "Real Madrid", AnalysisSettings(bootstrap_b=10),
                           strength_fetcher=lambda tid: [])
        return [w for w in res.warnings if w.startswith("Control de datos")]

    _gold(fixture_json)
    assert notes() == []
    _gold(fixture_json, mutate_stats=_corners_off_by_one)
    assert notes() == ["Control de datos: 1 estadística excluida en 1 partido de la muestra (mitades 1)"]
