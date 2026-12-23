"""Gold NHL: 60 minutos contra final, equipos especiales, intentos de tiro y porteros."""
import json

import numpy as np
import pandas as pd
import pytest

from tests.test_sports_silver import _load


def _gold(sport_dbs, table="team_game"):
    from sports.config import load_sport
    from sports.hockey.gold import build_nhl_gold

    build_nhl_gold(load_sport("nhl"))
    return pd.read_sql(f"select * from {table}", sport_dbs("nhl").gold)


def test_flyers_rangers(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    tg = _gold(sport_dbs)
    f = tg[tg.team_id == 6420].iloc[0]
    expected = dict(goals_final=4, opp_goals_final=2, sog=30, shots_against=27, pp_goals=1, pp_opps=6, sh_goals=0, ev_goals=3,
                    pim=21, hits=21, blocks=17, fo_won=24, fo_total=57, saves=25, save_pct=0.926, p1=2, opp_p3=2)
    for k, v in expected.items():
        assert f[k] == pytest.approx(v), k
    r = tg[tg.team_id == 6393].iloc[0]
    assert r.pp_goals == 2 and r.goalie_pulled_s == 131 and pd.isna(f.goalie_pulled_s)


def test_shootout_regulation(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nhl", "NHL_SO_4774877_game.json")
    h = _gold(sport_dbs).query("is_home == 1").iloc[0]
    assert (h.goals_reg, h.opp_goals_reg, bool(h.went_so), h.goals_final) == (3, 3, True, 4)


def test_attempts_from_pbp(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", pbp="NHL_4774892_pbp.json")
    tg = _gold(sport_dbs)
    assert (tg.shot_attempts >= tg.sog).all() and (tg.shot_attempts > tg.sog).any()


def test_shot_attempts_do_not_count_blocked_shots_twice(sport_dbs, sport_json):
    """«Miss» del jugada a jugada ya trae los tiros bloqueados (vienen con dos jugadores: quien tira y quien bloquea).
    `shot_attempts` = a puerta + fuera + bloqueados; los bloqueados propios son los bloqueos del rival."""
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", pbp="NHL_4774892_pbp.json")
    tg = _gold(sport_dbs)
    home, away = tg[tg.team_id == 6420].iloc[0], tg[tg.team_id == 6393].iloc[0]
    assert (home.sog, home.shots_missed, home.shots_blocked, home.shot_attempts) == (30, 11, 11, 52)
    assert (away.sog, away.shots_missed, away.shots_blocked, away.shot_attempts) == (27, 19, 17, 63)
    assert home.shots_blocked == away.blocks and away.shots_blocked == home.blocks


def test_old_attempts_column_keeps_its_published_meaning(sport_dbs, sport_json):
    """`attempts` ya está publicada con su cuenta de siempre (a puerta + todos los «Miss» + bloqueos del rival, que cuenta
    dos veces los bloqueados). Una columna no cambia de significado: la cuenta buena va en `shot_attempts`."""
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", pbp="NHL_4774892_pbp.json")
    tg = _gold(sport_dbs)
    home, away = tg[tg.team_id == 6420].iloc[0], tg[tg.team_id == 6393].iloc[0]
    assert (home.attempts, away.attempts) == (30 + 22 + 11, 27 + 36 + 17)


def test_attempts_null_without_pbp(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    tg = _gold(sport_dbs)
    assert tg.attempts.isna().all() and tg.shot_attempts.isna().all()
    assert tg.shots_missed.isna().all() and tg.shots_blocked.isna().all()


def test_team_assists(sport_dbs, sport_json):
    """Las asistencias del equipo salen a Gold: con ellas se comprueba que los jugadores suman el equipo."""
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    tg = _gold(sport_dbs)
    assert tg.set_index("team_id").assists.to_dict() == {6420: 5, 6393: 4}


def test_empty_stat_sheet_is_null_not_zero(sport_dbs, sport_json):
    """Pretemporada 4862916: la fuente mandó todas las estadísticas de equipo en 0 con marcador 4-2. Una hoja entera en 0
    es una hoja vacía («sin dato»), no un partido sin tiros; el marcador se conserva."""
    def zero(g, st):
        for s in st["statistics"]:
            s["value"] = "0"

    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", mutate=zero)
    tg = _gold(sport_dbs)
    assert tg[["sog", "shots_against", "hits", "blocks", "saves", "pim", "giveaways", "takeaways", "assists", "ev_goals"]].isna().all().all()
    assert tg.set_index("team_id").goals_final.to_dict() == {6420: 4, 6393: 2}


def test_sheet_with_no_shots_is_empty_even_with_a_faceoff(sport_dbs, sport_json):
    """Así llegó de verdad el 4862916: todo en 0 salvo un saque (0/1 y 1/1), con marcador 4-2. Un partido terminado sin
    un solo tiro a puerta no existe: es una hoja vacía y queda en nulo entera, también el saque."""
    def zero(g, st):
        for s in st["statistics"]:
            s["value"] = "1/1 (100%)" if s["name"] == "Faceoff %" else "0"

    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", mutate=zero)
    tg = _gold(sport_dbs)
    assert tg[["sog", "shots_against", "fo_won", "fo_total", "hits", "saves", "assists", "ev_goals"]].isna().all().all()
    assert tg.set_index("team_id").goals_final.to_dict() == {6420: 4, 6393: 2}
    checks = pd.read_sql("select * from data_check", sport_dbs("nhl").gold)
    assert sorted(zip(checks.team_id, checks["check"], checks.stat)) == [(6393, "missing_sheet", "sheet"), (6420, "missing_sheet", "sheet")]


def test_a_real_zero_is_kept(sport_dbs, sport_json):
    """Un 0 suelto (ningún gol en inferioridad) sigue siendo 0: solo se anula la hoja que viene entera en 0."""
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    assert _gold(sport_dbs).query("team_id == 6420").iloc[0].sh_goals == 0


def test_goalie_row(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    pg = _gold(sport_dbs, "player_game")
    w = pg[pg["name"] == "Joseph Woll"].iloc[0]
    assert bool(w.is_goalie) and bool(w.started) and w.toi_s == 3600 and w.saves == 25
    skater = pg[(~pg.is_goalie.astype(bool)) & (pg.goals > 0)]
    assert len(skater) > 0 and skater.toi_s.notna().all()


def test_goalie_pulled_counts_every_goalie(sport_dbs, sport_json):
    """Si el titular sale a mitad de partido, el tiempo del suplente no cuenta como portería vacía."""
    from sqlalchemy import text

    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    with sport_dbs("nhl").silver.begin() as c:
        starter = c.execute(text("select player_id from player_stat where team_id = 6393 and category_id = 2 "
                                 "and stat_name = 'Time On Ice' and status_text = 'Starting'")).scalar()
        c.execute(text("update player_stat set raw_value = '37:49', seconds = 2269 "
                       "where player_id = :p and stat_name = 'Time On Ice'"), {"p": starter})
        c.execute(text("insert into player_stat (game_id, player_id, stat_key, team_id, status_text, category_id, "
                       "stat_name, raw_value, seconds) values (4774892, 999001, '2:11', 6393, 'Substitute', 2, "
                       "'Time On Ice', '20:00', 1200)"))
    assert starter is not None
    r = _gold(sport_dbs).query("team_id == 6393").iloc[0]
    assert r.starting_goalie_id == starter and r.goalie_pulled_s == 131


def test_even_strength_goals_count_overtime(sport_dbs, sport_json):
    """pp y sh incluyen la prórroga: los goles con igualdad se restan de reglamentario + prórroga (sin penales)."""
    from sqlalchemy import text

    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    with sport_dbs("nhl").silver.begin() as c:   # Rangers: 4 en los 60 minutos y 1 en la prórroga, 2 de ellos en superioridad
        c.execute(text("update game set away_score = 5, away_reg = 4, home_reg = 4, went_ot = 1, ot_periods = 1"))
    r = _gold(sport_dbs).query("team_id == 6393").iloc[0]
    assert r.pp_goals == 2 and r.ev_goals == 3


# ----------------------------------------------------------------------------- lo que hace el portero

PART = ["goalie_goals", "goalie_assists", "goalie_sog", "goalie_giveaways"]


def _goalie_case(team=None, events=(), goalie=None):
    """Local (10): dos patinadores y el portero 9, cuya hoja no trae goles, asistencias, tiros ni pérdidas."""
    home = dict(game_id=1, team_id=10, opp_id=20, is_home=True, went_so=0, goals_final=3.0, opp_goals_final=1.0, assists=4.0,
                sog=30.0, giveaways=5.0)
    away = dict(game_id=1, team_id=20, opp_id=10, is_home=False, went_so=0, goals_final=1.0, opp_goals_final=3.0, assists=2.0,
                sog=25.0, giveaways=4.0)
    nothing = dict(goals=np.nan, assists=np.nan, points=np.nan, sog=np.nan, giveaways=np.nan)
    pg = pd.DataFrame([
        dict(game_id=1, team_id=10, player_id=1, is_goalie=False, goals=2.0, assists=2.0, points=4.0, sog=20.0, giveaways=3.0),
        dict(game_id=1, team_id=10, player_id=2, is_goalie=False, goals=1.0, assists=2.0, points=3.0, sog=10.0, giveaways=2.0),
        dict(game_id=1, team_id=10, player_id=9, is_goalie=True, **{**nothing, **(goalie or {})}),
        dict(game_id=1, team_id=20, player_id=3, is_goalie=False, goals=1.0, assists=2.0, points=3.0, sog=25.0, giveaways=4.0),
        dict(game_id=1, team_id=20, player_id=8, is_goalie=True, **nothing)])
    pbp = pd.DataFrame([dict(game_id=1, type_name=t, competitor_num=n, player_ids=json.dumps(ids)) for t, n, ids in events],
                       columns=["game_id", "type_name", "competitor_num", "player_ids"])
    return pd.DataFrame([{**home, **(team or {})}, away]), pg, pbp


def _part(tg, pg, pbp, team_id=10):
    from sports.hockey.gold import goalie_part

    return goalie_part(tg, pg, pbp).set_index("team_id").loc[team_id, PART].tolist()


def test_goalie_part_comes_from_the_play_by_play():
    """La hoja del portero solo trae paradas, tiros en contra y tiempo, pero el total del equipo sí cuenta sus
    asistencias y sus pérdidas. Lo que hizo según el jugada a jugada va en columnas propias del equipo; las filas de
    jugador no se tocan. Un evento del rival donde figura este portero (le tiran, le marcan) no es suyo."""
    from sports.hockey.gold import goalie_part

    tg, pg, pbp = _goalie_case(events=[("Goal", 1, [1, 2, 9]), ("Giveaway", 1, [9]), ("Shot", 2, [3, 9]), ("Goal", 2, [3, 9])])
    before = pg.copy()
    part = goalie_part(tg, pg, pbp)
    assert list(part.columns) == ["game_id", "team_id"] + PART and len(part) == 2
    assert _part(tg, pg, pbp) == [0, 1, 0, 1]
    assert _part(tg, pg, pbp, 20) == [0, 0, 0, 0]          # hay jugada a jugada y su portero no hizo nada: 0 contado
    assert pg.equals(before)


def test_goalie_goal_is_a_goal_and_a_shot():
    """Gol a portería vacía del portero (único jugador propio del evento; llega sin tipo): gol y tiro a puerta."""
    tg, pg, pbp = _goalie_case(events=[(None, 1, [9]), ("Shot", 1, [9, 8])])
    assert _part(tg, pg, pbp) == [1, 0, 2, 0]


def test_goalie_part_is_unknown_without_play_by_play():
    """Sin jugada a jugada de ese partido no se sabe qué hizo el portero: nulo, nunca 0."""
    tg, pg, pbp = _goalie_case()
    assert all(pd.isna(v) for v in _part(tg, pg, pbp))
    other = pd.DataFrame([dict(game_id=2, type_name="Giveaway", competitor_num=1, player_ids="[9]")])   # jugadas de otro partido
    assert all(pd.isna(v) for v in _part(tg, pg, other))
    assert all(pd.isna(v) for v in _part(tg, pg[pg.team_id == 20], _goalie_case(events=[("Giveaway", 1, [9])])[2]))   # sin filas de jugador


def test_goalie_part_does_not_repeat_what_his_sheet_already_has():
    """Si un día la hoja del portero trae el dato, ya está en las filas de jugador: no se cuenta otra vez."""
    tg, pg, pbp = _goalie_case(events=[("Goal", 1, [1, 2, 9]), ("Giveaway", 1, [9])], goalie=dict(assists=1.0))
    goals, assists, sog, giveaways = _part(tg, pg, pbp)
    assert pd.isna(assists) and (goals, sog, giveaways) == (0, 0, 1)


def test_goalie_assist_end_to_end(sport_dbs, sport_json):
    """De punta a punta: el equipo tiene una asistencia más que sus jugadores y es del portero. Queda en `goalie_assists`
    del equipo, la fila del portero sigue como la mandó la fuente, nadie pierde sus asistencias y no hay nada que marcar."""
    pbp = sport_json("NHL_4774892_pbp.json")
    goal = next(m for m in pbp["Messages"] if m.get("TypeName") == "Goal" and m.get("CompetitorNum") == 1)
    goal["Players"].append({"PID": 63981016})

    def one_more(g, st):
        next(s for s in st["statistics"] if s["name"] == "Asistencias" and s["competitorId"] == 6420)["value"] = "6"

    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", pbp=pbp, mutate=one_more)
    tg = _gold(sport_dbs).set_index("team_id")
    assert tg.loc[6420, PART].tolist() == [0, 1, 0, 1] and tg.loc[6393, PART].tolist() == [0, 0, 0, 0]   # la pérdida ya venía en el partido real
    assert tg.loc[6420, "assists"] == 6 and tg.quality_flags.isna().all()
    pg = _gold(sport_dbs, "player_game")
    woll = pg[pg.player_id == 63981016].iloc[0]
    skaters = pg[(pg.team_id == 6420) & (pg.is_goalie == 0)]
    assert pd.isna(woll.assists) and pd.isna(woll.giveaways) and pd.isna(woll.points) and woll.saves == 25
    assert skaters.assists.sum() == 5 and skaters.assists.notna().all() and pg.quality_flags.isna().all()
    assert pd.read_sql("select * from data_check", sport_dbs("nhl").gold).empty


def test_goalie_part_is_null_without_play_by_play_end_to_end(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    tg = _gold(sport_dbs)
    assert tg[PART].isna().all().all()


def test_counts_keep_their_type_when_no_game_lacks_them(sport_dbs, sport_json):
    """Con un solo partido, y con jugada a jugada, ninguna cuenta viene nula; aun así su columna es FLOAT, como en la
    base completa (donde hay partidos sin jugada a jugada). Si no, la base externa quedaría con un tipo u otro según
    quién publique primero: la actualización automática (pocos partidos) o el PC (todos)."""
    from sqlalchemy import inspect

    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", pbp="NHL_4774892_pbp.json")
    _gold(sport_dbs)
    kinds = {c["name"]: str(c["type"]) for c in inspect(sport_dbs("nhl").gold).get_columns("team_game")}
    floats = ["shots_missed", "shots_blocked", "shot_attempts", "attempts", "sog", "goalie_goals", "goalie_assists",
              "goalie_sog", "goalie_giveaways", "assists"]
    assert {c: kinds[c] for c in floats} == {c: "FLOAT" for c in floats}
    assert (kinds["game_id"], kinds["rest_days"], kinds["b2b"], kinds["quality_flags"]) == ("BIGINT", "BIGINT", "BOOLEAN", "TEXT")
    kept = {c["name"]: str(c["type"]) for c in inspect(sport_dbs("nhl").gold).get_columns("excluded_value")}
    assert kept == {"game_id": "BIGINT", "team_id": "BIGINT", "player_id": "BIGINT", "stat": "TEXT", "value": "FLOAT",
                    "rule": "TEXT", "detail": "TEXT"}
