"""Controles de calidad de Gold NBA/NHL: qué no cuadra se marca con su motivo y se excluye esa estadística."""
import numpy as np
import pandas as pd
import pytest

from tests.test_sports_silver import _load


def _nba_team(**over):
    row = dict(game_id=1, team_id=10, opp_id=20, is_home=1, in_model=1, went_ot=0, went_so=0, minutes=240.0, pts=100.0,
               opp_pts=90.0, pts_reg=100.0, fgm=38.0, fga=80.0, fg3m=10.0, fg3a=30.0, ftm=14.0, fta=18.0, oreb=8.0,
               dreb=30.0, ast=20.0, stl=7.0, blk=4.0, tov=12.0, pf=18.0, q1=25.0, q2=25.0, q3=25.0, q4=25.0)
    return {**row, **over}


def _nba_players(**over):
    """Cinco jugadores que suman exactamente el equipo de `_nba_team` (salvo pérdidas: 10 de 12, el resto son de equipo)
    y juegan los 48 minutos: 5 × 2880 s = 14400 s."""
    base = dict(game_id=1, team_id=10)
    zero = dict(seconds=2880.0, pts=0.0, fgm=0.0, fga=0.0, fg3m=0.0, fg3a=0.0, ftm=0.0, fta=0.0, oreb=0.0, dreb=0.0, reb=0.0,
                ast=0.0, stl=0.0, blk=0.0, tov=0.0, pf=0.0, usage=0.0)
    rows = [dict(base, player_id=1, name="Uno", seconds=2880.0, pts=40.0, fgm=15.0, fga=30.0, fg3m=4.0, fg3a=10.0, ftm=6.0,
                 fta=8.0, oreb=3.0, dreb=10.0, reb=13.0, ast=8.0, stl=3.0, blk=1.0, tov=4.0, pf=6.0, usage=30.0),
            dict(base, player_id=2, name="Dos", seconds=2880.0, pts=35.0, fgm=13.0, fga=28.0, fg3m=4.0, fg3a=12.0, ftm=5.0,
                 fta=6.0, oreb=3.0, dreb=10.0, reb=13.0, ast=7.0, stl=2.0, blk=2.0, tov=3.0, pf=6.0, usage=28.0),
            dict(base, player_id=3, name="Tres", seconds=2880.0, pts=25.0, fgm=10.0, fga=22.0, fg3m=2.0, fg3a=8.0, ftm=3.0,
                 fta=4.0, oreb=2.0, dreb=10.0, reb=12.0, ast=5.0, stl=2.0, blk=1.0, tov=3.0, pf=6.0, usage=22.0),
            dict(base, player_id=4, name="Cuatro", **zero), dict(base, player_id=5, name="Cinco", **zero)]
    for pid, changes in over.items():
        rows[int(pid[1:]) - 1].update(changes)
    return pd.DataFrame(rows)


def _periods(game_id=1, home=(25, 25, 25, 25), away=(20, 25, 25, 20), prefix="q", extra=()):
    rows = [dict(game_id=game_id, period_key=f"{prefix}{i + 1}", home=float(h), away=float(a)) for i, (h, a) in enumerate(zip(home, away))]
    return pd.DataFrame(rows + [dict(game_id=game_id, period_key=k, home=float(h), away=float(a)) for k, h, a in extra])


def _marks(df, check=None):
    d = df if check is None else df[df["check"] == check]
    rows = [(int(r.game_id), int(r.team_id), None if pd.isna(r.player_id) else int(r.player_id), r.stat) for r in d.itertuples()]
    return sorted(rows, key=lambda t: (t[0], t[1], -1 if t[2] is None else t[2], t[3]))


def test_a_clean_game_has_no_marks():
    from sports.quality import nba_marks

    tg = pd.DataFrame([_nba_team(), _nba_team(team_id=20, opp_id=10, is_home=0, pts=90.0, opp_pts=100.0, pts_reg=90.0,
                                            fgm=34.0, fg3m=8.0, q1=20.0, q4=20.0)])
    pg = pd.concat([_nba_players(), _nba_players(p1=dict(pts=30.0, fgm=11.0, fg3m=2.0)).assign(team_id=20, player_id=[6, 7, 8, 9, 10])])
    assert nba_marks(tg, pg, _periods()).empty


def test_players_that_do_not_add_up_are_marked_with_the_numbers():
    from sports.quality import nba_marks

    marks = nba_marks(pd.DataFrame([_nba_team()]), _nba_players(p3=dict(ast=4.0, oreb=1.0, reb=11.0)), _periods())
    assert _marks(marks, "players_sum") == [(1, 10, None, "ast"), (1, 10, None, "oreb")]
    row = marks[marks.stat == "ast"].iloc[0]
    assert row.detail == "equipo 20, jugadores 19" and bool(row.excluded)


def test_team_turnovers_may_exceed_the_players_but_not_the_other_way():
    """El equipo incluye las pérdidas «de equipo» (24 segundos…): jugadores < equipo es normal; jugadores > equipo, no."""
    from sports.quality import nba_marks

    assert nba_marks(pd.DataFrame([_nba_team()]), _nba_players(), _periods()).empty
    marks = nba_marks(pd.DataFrame([_nba_team()]), _nba_players(p1=dict(tov=9.0)), _periods())
    assert _marks(marks) == [(1, 10, None, "tov")] and marks.iloc[0]["check"] == "players_above_team"


def test_player_points_must_match_his_shooting():
    from sports.quality import nba_marks

    marks = nba_marks(pd.DataFrame([_nba_team(pts=102.0, pts_reg=102.0, q1=27.0)]), _nba_players(p2=dict(pts=37.0)),
                      _periods(home=(27, 25, 25, 25)))
    assert _marks(marks, "player_points") == [(1, 10, 2, "pts")]
    assert marks[marks["check"] == "player_points"].iloc[0].detail == "puntos 37, sus tiros dan 35"
    assert _marks(marks, "team_points") == [(1, 10, None, "fg3m"), (1, 10, None, "fgm"), (1, 10, None, "ftm")]


def test_team_minutes_and_player_minutes():
    """Los jugadores de un equipo suman 5 × la duración del partido (tolerancia en segundos); nadie juega más que el partido."""
    from sports.quality import nba_marks

    tg = pd.DataFrame([_nba_team()])
    assert nba_marks(tg, _nba_players(p1=dict(seconds=2860.0)), _periods(), tolerance_s=60).empty
    short = nba_marks(tg, _nba_players(p1=dict(seconds=2280.0)), _periods(), tolerance_s=60)
    assert _marks(short) == [(1, 10, None, "seconds")]
    assert short.iloc[0]["check"] == "team_minutes" and short.iloc[0].detail == "jugadores 13800 s, partido 14400 s" and not short.iloc[0].excluded
    long = nba_marks(tg, _nba_players(p1=dict(seconds=1000.0), p2=dict(seconds=1000.0), p3=dict(seconds=6640.0)), _periods())
    assert _marks(long) == [(1, 10, 3, "seconds")] and long.iloc[0]["check"] == "player_minutes" and bool(long.iloc[0].excluded)


def test_periods_must_add_up_to_the_final_score():
    from sports.quality import nba_marks, nhl_marks

    marks = nba_marks(pd.DataFrame([_nba_team()]), _nba_players(), _periods(home=(25, 25, 25, 24)))
    assert _marks(marks, "periods_sum") == [(1, 10, None, "periods")]
    assert marks.iloc[0].detail == "períodos 99, final 100"
    # prórroga: los cuartos más la prórroga dan el final
    ot = pd.DataFrame([_nba_team(pts=110.0, pts_reg=100.0, went_ot=1, minutes=265.0)])
    players = _nba_players(p1=dict(pts=50.0, fgm=20.0)).assign(seconds=3180.0)
    assert nba_marks(ot.assign(fgm=43.0), players, _periods(extra=[("ot1", 10, 5)])).empty
    # NHL: el ganador de la tanda suma un gol que no está en ningún período
    nhl = pd.DataFrame([dict(game_id=7, team_id=1, opp_id=2, is_home=1, went_ot=1, went_so=1, goals_final=3.0, opp_goals_final=2.0),
                        dict(game_id=7, team_id=2, opp_id=1, is_home=0, went_ot=1, went_so=1, goals_final=2.0, opp_goals_final=3.0)])
    per = _periods(7, home=(1, 1, 0), away=(0, 1, 1), prefix="p", extra=[("ot1", 0, 0), ("so", 2, 1)])
    assert nhl_marks(nhl, pd.DataFrame(), per).query("check == 'periods_sum'").empty
    assert _marks(nhl_marks(nhl.assign(goals_final=[4.0, 2.0]), pd.DataFrame(), per), "periods_sum") == [(7, 1, None, "periods")]


def _nhl_team(**over):
    row = dict(game_id=5, team_id=1, opp_id=2, is_home=1, in_model=1, went_ot=0, went_so=0, goals_final=3.0, opp_goals_final=1.0,
               sog=6.0, hits=4.0, blocks=3.0, takeaways=2.0, giveaways=5.0, pim=4.0, assists=4.0, saves=20.0, shots_against=21.0)
    return {**row, **over}


def _nhl_players(n_skaters=18, **over):
    rows = [dict(game_id=5, team_id=1, player_id=i, name=f"P{i}", is_goalie=0, toi_s=900.0, goals=0.0, assists=0.0, points=np.nan,
                 sog=np.nan, hits=np.nan, blocks=np.nan, takeaways=np.nan, giveaways=np.nan, pim=np.nan) for i in range(1, n_skaters + 1)]
    rows[0].update(goals=2.0, assists=1.0, points=3.0, sog=4.0, hits=2.0, blocks=1.0, takeaways=2.0, giveaways=3.0, pim=2.0)
    rows[1].update(goals=1.0, assists=3.0, points=4.0, sog=2.0, hits=2.0, blocks=2.0, giveaways=1.0, pim=2.0)
    rows.append(dict(game_id=5, team_id=1, player_id=99, name="Portero", is_goalie=1, toi_s=3600.0, saves=20.0, shots_against=21.0))
    for pid, changes in over.items():
        rows[int(pid[1:]) - 1].update(changes)
    return pd.DataFrame(rows)


def test_nhl_omitted_zeros_count_as_zero_when_adding_up():
    """La fuente omite los ceros de los patinadores: un nulo suma 0. Si aun así no cuadra, se marca."""
    from sports.quality import nhl_marks

    per = _periods(5, home=(1, 1, 1), away=(0, 1, 0), prefix="p")
    assert nhl_marks(pd.DataFrame([_nhl_team()]), _nhl_players(), per).empty
    marks = nhl_marks(pd.DataFrame([_nhl_team()]), _nhl_players(p1=dict(sog=3.0), p2=dict(assists=2.0, points=3.0)), per)
    assert _marks(marks, "players_sum") == [(5, 1, None, "assists"), (5, 1, None, "sog")]


def test_nhl_shootout_goal_is_not_a_player_goal():
    from sports.quality import nhl_marks

    per = _periods(5, home=(1, 1, 1), away=(1, 1, 1), prefix="p", extra=[("ot1", 0, 0), ("so", 1, 0)])
    tg = pd.DataFrame([_nhl_team(goals_final=4.0, opp_goals_final=3.0, went_ot=1, went_so=1, saves=18.0)])
    assert nhl_marks(tg, _nhl_players(p19=dict(toi_s=3900.0)), per).empty


def test_nhl_team_may_exceed_players_in_giveaways_and_penalty_minutes():
    """Las penalizaciones de banquillo están en el total del equipo y en ningún jugador. Las pérdidas del portero también,
    y sin jugada a jugada no se sabe cuántas fueron: ahí solo se marca si los jugadores suman MÁS que el equipo."""
    from sports.quality import nhl_marks

    per = _periods(5, home=(1, 1, 1), away=(0, 1, 0), prefix="p")
    assert nhl_marks(pd.DataFrame([_nhl_team(giveaways=7.0, pim=6.0)]), _nhl_players(), per).empty
    assert nhl_marks(pd.DataFrame([_nhl_team(giveaways=7.0, goalie_giveaways=np.nan)]), _nhl_players(), per).empty
    marks = nhl_marks(pd.DataFrame([_nhl_team(giveaways=3.0)]), _nhl_players(), per)
    assert _marks(marks) == [(5, 1, None, "giveaways")] and marks.iloc[0]["check"] == "players_above_team"


def test_nhl_goalie_part_counts_towards_the_team_total():
    """El total del equipo incluye lo que hizo el portero, que su hoja no trae: se suma lo que dice el jugada a jugada
    (columnas `goalie_*` del equipo). Con ese dato la suma tiene que ser exacta, también en pérdidas."""
    from sports.quality import nhl_marks

    per = _periods(5, home=(1, 1, 1), away=(0, 1, 0), prefix="p")
    known = dict(goalie_goals=0.0, goalie_assists=1.0, goalie_sog=1.0, goalie_giveaways=2.0)
    ok = _nhl_team(assists=5.0, sog=7.0, giveaways=6.0, **known)
    assert nhl_marks(pd.DataFrame([ok]), _nhl_players(), per).empty
    marks = nhl_marks(pd.DataFrame([{**ok, "giveaways": 7.0, "sog": 6.0}]), _nhl_players(), per)       # falta una pérdida; sobra un tiro
    assert _marks(marks, "players_sum") == [(5, 1, None, "giveaways"), (5, 1, None, "sog")]
    assert marks.set_index("stat").loc["giveaways", "detail"] == "equipo 7, jugadores 4, porteros 2"
    goal = _nhl_team(goals_final=4.0, sog=7.0, saves=20.0, goalie_goals=1.0, goalie_assists=0.0, goalie_sog=1.0, goalie_giveaways=1.0)
    assert nhl_marks(pd.DataFrame([goal]), _nhl_players(), _periods(5, home=(1, 2, 1), away=(0, 1, 0), prefix="p")).empty


def test_nhl_roster_goalie_time_duplicates_and_saves():
    from sports.quality import nhl_marks

    per = _periods(5, home=(1, 1, 1), away=(0, 1, 0), prefix="p")
    tg = pd.DataFrame([_nhl_team()])
    assert _marks(nhl_marks(tg, _nhl_players(n_skaters=19), per), "roster_size") == [(5, 1, None, "players")]
    dup = nhl_marks(tg, _nhl_players(p3=dict(name="P4")), per)
    assert _marks(dup, "duplicate_player") == [(5, 1, 3, "row"), (5, 1, 4, "row")]
    assert _marks(nhl_marks(tg, _nhl_players(p19=dict(toi_s=4000.0)), per), "player_minutes") == [(5, 1, 99, "toi_s")]
    saves = nhl_marks(pd.DataFrame([_nhl_team(saves=19.0)]), _nhl_players(), per)
    assert _marks(saves, "saves_identity") == [(5, 1, None, "saves")]
    assert saves.iloc[0].detail == "paradas 19 + goles en contra 1 distinto de tiros en contra 21"


def test_game_without_player_rows_is_marked():
    from sports.quality import nba_marks

    marks = nba_marks(pd.DataFrame([_nba_team()]), pd.DataFrame(), _periods())
    assert _marks(marks) == [(1, 10, None, "players")] and marks.iloc[0]["check"] == "missing_players"


def test_apply_marks_nulls_the_players_cells_and_writes_flags():
    """La estadística que no cuadra queda nula en los jugadores de ese equipo y partido (y lo que depende de ella); la
    fila del equipo se conserva y se marca; `in_model` no se toca: el partido sigue contando en la muestra."""
    from sports.quality import apply_marks, nba_marks

    tg = pd.DataFrame([_nba_team()])
    pg = _nba_players(p3=dict(ast=4.0, oreb=1.0, reb=11.0), p2=dict(pts=37.0))
    marks = nba_marks(tg, pg, _periods())
    tg2, pg2 = apply_marks(tg, pg, marks)
    assert pg2.ast.isna().all() and pg2.oreb.isna().all() and pg2.reb.isna().all() and pg2.pts.isna().all()
    assert pg2.dreb.notna().all() and pg2.fga.notna().all() and pg2.seconds.notna().all() and pg2.usage.notna().all()
    assert set(pg2.quality_flags) == {"ast,oreb,pts,reb"}
    assert tg2.iloc[0].ast == 20 and tg2.iloc[0].pts == 100 and tg2.iloc[0].in_model == 1
    assert tg2.iloc[0].quality_flags == "ast,oreb,pts"
    assert pg.ast.notna().all() and "quality_flags" not in tg.columns          # no modifica las tablas de entrada
    tg3, pg3 = apply_marks(tg, pg, marks, exclude=False)
    assert pg3.ast.notna().all() and set(pg3.quality_flags) == {"ast,oreb,pts,reb"}


def test_apply_marks_without_marks_leaves_null_flags():
    from sports.quality import MARK_COLUMNS, apply_marks

    tg, pg = apply_marks(pd.DataFrame([_nba_team()]), _nba_players(), pd.DataFrame(columns=MARK_COLUMNS))
    assert tg.quality_flags.isna().all() and pg.quality_flags.isna().all() and pg.pts.sum() == 100


def test_periods_mismatch_nulls_only_the_period_columns():
    from sports.quality import apply_marks, nba_marks

    tg = pd.DataFrame([_nba_team()])
    marks = nba_marks(tg, _nba_players(), _periods(home=(25, 25, 25, 24)))
    tg2, _ = apply_marks(tg, _nba_players(), marks)
    assert tg2[["q1", "q2", "q3", "q4"]].isna().all().all() and tg2.iloc[0].pts == 100 and tg2.iloc[0].quality_flags == "periods"


def test_gold_writes_marks_and_excludes(sport_dbs, sport_json):
    """De punta a punta: a un jugador le faltan dos puntos en su línea; Gold guarda la marca, deja nulos los puntos de
    los jugadores de ese equipo y no saca el partido de la muestra."""
    from sports.basketball.gold import build_nba_gold
    from sports.config import load_sport

    def drop_points(g, st):
        for m in g["game"]["homeCompetitor"]["lineups"]["members"]:
            if m.get("id") == 67210274:
                for s in m["stats"]:
                    if s.get("name") == "Puntos":
                        s["value"] = "21"

    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", mutate=drop_points)
    counts = build_nba_gold(load_sport("nba"))
    gold = sport_dbs("nba").gold
    checks = pd.read_sql("select * from data_check", gold)
    tg, pg = pd.read_sql("select * from team_game", gold), pd.read_sql("select * from player_game", gold)
    assert counts["data_check"] == len(checks) == 2
    assert sorted(zip(checks["check"], checks["stat"])) == [("player_points", "pts"), ("players_sum", "pts")]
    home, away = pg[pg.team_id == 1311], pg[pg.team_id == 1326]
    assert home.pts.isna().all() and home.ast.notna().all() and away.pts.notna().all()
    assert set(home.quality_flags) == {"pts"} and away.quality_flags.isna().all()
    flags = tg.set_index("team_id").quality_flags
    assert flags[1311] == "pts" and pd.isna(flags[1326])
    assert (tg.in_model == 1).all() and tg.set_index("team_id").pts.to_dict() == {1311: 109, 1326: 86}


def test_gold_of_a_clean_fixture_has_no_marks(sport_dbs, sport_json):
    from sports.config import load_sport
    from sports.hockey.gold import build_nhl_gold

    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", pbp="NHL_4774892_pbp.json")
    build_nhl_gold(load_sport("nhl"))
    gold = sport_dbs("nhl").gold
    checks = pd.read_sql("select * from data_check", gold)
    pg = pd.read_sql("select * from player_game", gold)
    tg = pd.read_sql("select * from team_game", gold).set_index("team_id")
    # la pérdida del portero local no está en su hoja: va en `goalie_giveaways` del equipo y con ella todo cuadra
    assert checks.empty and pg.quality_flags.isna().all() and tg.quality_flags.isna().all()
    assert tg.loc[6420, "goalie_giveaways"] == 1 and tg.loc[6393, "goalie_giveaways"] == 0
    assert pg[pg.is_goalie == 1].giveaways.isna().all() and pg[pg.is_goalie == 0].sog.notna().any()


def test_exclusion_can_be_switched_off_in_config(sport_dbs, sport_json, monkeypatch):
    """`[quality] exclude = false`: se marca pero no se anula nada (para comparar con y sin exclusión)."""
    from sports.basketball.gold import build_nba_gold
    from sports.config import load_sport

    def drop_points(g, st):
        for m in g["game"]["homeCompetitor"]["lineups"]["members"]:
            if m.get("id") == 67210274:
                for s in m["stats"]:
                    if s.get("name") == "Puntos":
                        s["value"] = "21"

    cfg = load_sport("nba")
    monkeypatch.setitem(cfg.raw, "quality", {"exclude": False})
    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", mutate=drop_points)
    build_nba_gold(cfg)
    pg = pd.read_sql("select * from player_game", sport_dbs("nba").gold)
    assert pg.pts.notna().all() and set(pg[pg.team_id == 1311].quality_flags) == {"pts"}


def test_usage_goes_with_the_shots_it_is_made_of():
    """El uso se calcula con los tiros, libres y pérdidas del jugador frente a los del equipo: si alguno no cuadra, el uso
    de esos jugadores tampoco vale."""
    from sports.quality import apply_marks, nba_marks

    tg = pd.DataFrame([_nba_team()])
    pg = _nba_players(p3=dict(fga=21.0))
    _, pg2 = apply_marks(tg, pg, nba_marks(tg, pg, _periods()))
    assert pg2.fga.isna().all() and pg2.usage.isna().all() and pg2.pts.notna().all()


def test_a_mark_that_does_not_exclude_keeps_the_value():
    """Una marca que solo avisa deja el valor y anota la fila."""
    from sports.quality import apply_marks, frame, mark

    tg, pg = pd.DataFrame([_nba_team()]), _nba_players()
    marks = frame([mark(1, 10, 2, "ast", "aviso", "solo avisa", False),
                   mark(1, 10, None, "saves", "saves_identity", "aviso", False)])
    tg2, pg2 = apply_marks(tg, pg, marks)
    flags = pg2.set_index("player_id").quality_flags
    assert pg2.ast.notna().all() and flags[2] == "ast" and flags.drop(2).isna().all()
    assert tg2.iloc[0].quality_flags == "saves"


def test_team_game_without_team_stats_is_marked():
    """Partido terminado sin hoja de equipo (la fuente no la mandó o llegó vacía): se avisa; no hay nada que anular."""
    from sports.quality import nba_marks, nhl_marks

    nba = nba_marks(pd.DataFrame([_nba_team(fga=np.nan, fgm=np.nan)]), _nba_players(), _periods())
    assert ("missing_sheet", "sheet") in set(zip(nba["check"], nba["stat"])) and not nba[nba["check"] == "missing_sheet"].excluded.any()
    per = _periods(5, home=(1, 1, 1), away=(0, 1, 0), prefix="p")
    nhl = nhl_marks(pd.DataFrame([_nhl_team(sog=np.nan, saves=np.nan, shots_against=np.nan)]), _nhl_players(), per)
    assert _marks(nhl, "missing_sheet") == [(5, 1, None, "sheet")]
