"""Bronze → Silver de NBA y NHL con partidos reales (fixtures del 16/12/2026)."""
import copy
from datetime import datetime

import pytest
from sqlalchemy.orm import Session

FIELDS = ("num", "made", "attempted", "pct", "seconds")


@pytest.mark.parametrize("raw,exp", [
    ("39/85 (45.9%)", dict(made=39, attempted=85, pct=0.459)), ("1/6", dict(made=1, attempted=6)),
    (".926", dict(num=0.926)), ("30", dict(num=30.0)), ("-3", dict(num=-3.0)), ("31:43", dict(seconds=1903.0)),
    ("60:00", dict(seconds=3600.0)), ("-", {}), ("", {}), (None, {}), ("—", {}), ("12/0", dict(made=12, attempted=0)),
])
def test_parse_stat_value(raw, exp):
    from sports.values import parse_stat_value

    v = parse_stat_value(raw)
    for f in FIELDS:
        got = getattr(v, f)
        if f in exp:
            assert got == pytest.approx(exp[f]), (raw, f)
        else:
            assert got is None, (raw, f, got)


AT = datetime(2026, 12, 17, 12, 0)


def _load(sport_dbs, sport_json, sport, game, stats=None, pbp=None, at=AT, mutate=None, q1=False):
    from sports.config import load_sport
    from sports.silver import game_to_silver

    cfg = load_sport(sport)
    g = sport_json(game)
    st = sport_json(stats) if stats else None
    if mutate:
        mutate(g, st)
    by_period = {"full": st}
    if q1:
        by_period["q1"] = copy.deepcopy(st)
    with Session(sport_dbs(sport).silver) as s:
        gid = game_to_silver(cfg, s, g, by_period, sport_json(pbp) if isinstance(pbp, str) else pbp, at)
        s.commit()
    return gid


def _pbp(periods):
    """Jugada a jugada mínimo: un fin de período por cada período jugado (la API lo entrega del último al primero)."""
    return {"Messages": [{"Id": 1000 + i, "Period": str(p), "TypeName": "endperiod", "Type": 17, "Timeline": "00:00",
                          "Players": [], "Score": [0, 0], "Comment": "Fin del período"}
                         for i, p in enumerate(reversed(periods))]}


def _q(sport_dbs, sport, sql, **params):
    from sqlalchemy import text

    with sport_dbs(sport).silver.connect() as c:
        return c.execute(text(sql), params).mappings().all()


def test_nba_game_row(sport_dbs, sport_json):
    gid = _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json")
    g = _q(sport_dbs, "nba", "select * from game where game_id = :g", g=gid)[0]
    assert (g["home_id"], g["away_id"], g["home_score"], g["away_score"], g["season_num"]) == (1311, 1326, 109, 86, 87)
    assert g["game_type"] == "regular" and g["in_model"] == 1 and g["is_playoffs"] == 0
    assert g["venue_name"] == "Spectrum Center" and g["attendance"] == 16529 and g["went_ot"] == 0
    assert g["start_local"].endswith("-05:00") and str(g["start_utc"]).startswith("2026-12-17 00:00:00")


def test_nba_periods(sport_dbs, sport_json):
    gid = _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json")
    rows = {r["period_key"]: (r["home"], r["away"]) for r in _q(sport_dbs, "nba", "select * from game_period where game_id=:g", g=gid)}
    assert rows == {"q1": (35, 27), "q2": (13, 20), "q3": (32, 16), "q4": (29, 23)}


def test_nba_ot_regulation_vs_final(sport_dbs, sport_json):
    gid = _load(sport_dbs, sport_json, "nba", "NBA_OT_4812441_game.json")
    g = _q(sport_dbs, "nba", "select * from game where game_id = :g", g=gid)[0]
    assert (g["went_ot"], g["ot_periods"], g["home_reg"], g["away_reg"], g["home_score"], g["away_score"]) == (1, 1, 111, 111, 118, 114)
    ot = _q(sport_dbs, "nba", "select * from game_period where game_id=:g and period_key='ot1'", g=gid)[0]
    assert (ot["home"], ot["away"]) == (7, 3)


def test_nhl_shootout(sport_dbs, sport_json):
    gid = _load(sport_dbs, sport_json, "nhl", "NHL_SO_4774877_game.json")
    g = _q(sport_dbs, "nhl", "select * from game where game_id = :g", g=gid)[0]
    assert (g["went_ot"], g["went_so"], g["home_reg"], g["away_reg"], g["home_score"], g["away_score"]) == (1, 1, 3, 3, 4, 3)
    so = _q(sport_dbs, "nhl", "select * from game_period where game_id=:g and period_key='so'", g=gid)[0]
    assert (so["home"], so["away"]) == (2, 1)


def test_team_stats_long(sport_dbs, sport_json):
    gid = _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", q1=True)
    fg = _q(sport_dbs, "nba", "select * from team_stat where game_id=:g and team_id=1311 and period_key='full' and stat_name='Tiro de campo'", g=gid)[0]
    assert (fg["made"], fg["attempted"], fg["pct"]) == (39, 85, pytest.approx(0.459))
    orb = _q(sport_dbs, "nba", "select * from team_stat where game_id=:g and team_id=1326 and period_key='full' and stat_name='Rebotes Ofensivos'", g=gid)[0]
    assert orb["num"] == 11
    assert _q(sport_dbs, "nba", "select count(*) n from team_stat where game_id=:g and period_key='q1'", g=gid)[0]["n"] > 0


def test_player_stats(sport_dbs, sport_json):
    gid = _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json")
    miller = {r["stat_name"]: r for r in _q(sport_dbs, "nba", "select * from player_stat where game_id=:g and player_id=67210274", g=gid)}
    assert miller["Minutos"]["seconds"] == 1903 and miller["Puntos"]["num"] == 23
    assert (miller["Triples"]["made"], miller["Triples"]["attempted"]) == (1, 9) and miller["Plus/Minus"]["num"] == 14
    assert miller["Puntos"]["status_text"] == "Starting" and miller["Puntos"]["team_id"] == 1311
    gid = _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    woll = {r["stat_name"]: r for r in _q(sport_dbs, "nhl",
            "select ps.* from player_stat ps join player p on p.player_id = ps.player_id where ps.game_id=:g and p.name='Joseph Woll'", g=gid)}
    assert woll["Salvadas"]["num"] == 25 and woll["Save %"]["num"] == pytest.approx(0.926) and woll["Time On Ice"]["seconds"] == 3600


def test_availability_keeps_history(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", at=datetime(2026, 12, 16, 10))
    n1 = _q(sport_dbs, "nba", "select count(*) n from availability")[0]["n"]
    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", at=datetime(2026, 12, 16, 18))
    assert _q(sport_dbs, "nba", "select count(*) n from availability")[0]["n"] == 2 * n1
    rows = _q(sport_dbs, "nba", "select p.name, a.status_text, a.reason from availability a join player p on p.player_id = a.player_id where a.team_id = 1326")
    got = {(r["name"], r["status_text"], r["reason"]) for r in rows}
    assert ("Bradley Beal", "Missing", "Knee") in got and ("Aaron Gordon", "Doubtful", "Rest") in got


def test_pbp_chronological(sport_dbs, sport_json):
    gid = _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", pbp="NBA_4812554_pbp.json")
    rows = _q(sport_dbs, "nba", "select * from pbp_event where game_id=:g order by seq", g=gid)
    assert rows[0]["seq"] == 0 and (rows[0]["score_home"], rows[0]["score_away"]) == (0, 0) and rows[0]["period"] == "1"
    assert (rows[-1]["score_home"], rows[-1]["score_away"]) == (109, 86)
    gid = _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", pbp="NHL_4774892_pbp.json")
    goals = _q(sport_dbs, "nhl", "select comment, strength from pbp_event where game_id=:g and type_name='Goal'", g=gid)
    for r in goals:
        expected = "pp" if r["comment"].startswith("Superioridad numérica") else ("sh" if r["comment"].startswith("Inferioridad numérica") else None)
        assert r["strength"] == expected
    assert sum(1 for r in goals if r["strength"] == "pp") == 2


def test_missing_stat_is_null(sport_dbs, sport_json):
    def drop(g, st):
        st["statistics"] = [s for s in st["statistics"] if not (s["competitorId"] == 1311 and s["name"] == "Robos")]

    gid = _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", mutate=drop)
    rows = _q(sport_dbs, "nba", "select team_id, num from team_stat where game_id=:g and period_key='full' and stat_name='Robos'", g=gid)
    assert {r["team_id"] for r in rows} == {1326}


@pytest.mark.parametrize("stage,gtype", [(1, "pretemporada"), (9, "desconocido")])
def test_preseason_flag(sport_dbs, sport_json, stage, gtype):
    def set_stage(g, st):
        g["game"]["stageNum"] = stage

    gid = _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", mutate=set_stage)
    g = _q(sport_dbs, "nba", "select game_type, in_model from game where game_id=:g", g=gid)[0]
    assert (g["game_type"], g["in_model"]) == (gtype, 0)


def test_reload_replaces_rows(sport_dbs, sport_json):
    gid = _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json")
    n = _q(sport_dbs, "nba", "select count(*) n from team_stat where game_id=:g", g=gid)[0]["n"]
    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json")
    assert _q(sport_dbs, "nba", "select count(*) n from team_stat where game_id=:g", g=gid)[0]["n"] == n


def test_rebuild_from_bronze_keeps_injury_history(sport_dbs, sport_json):
    import json as _json

    from sports.config import load_sport
    from sports.models import RawPayload
    from sports.silver import rebuild_silver_from_bronze

    eng = sport_dbs("nba")
    game, stats = sport_json("NBA_4812554_game.json"), sport_json("NBA_4812554_stats.json")
    with Session(eng.bronze) as b:
        for hour in (10, 18):
            b.add(RawPayload(game_id=4812554, endpoint="game", url="u", status_code=200, raw_json=_json.dumps(game),
                             fetched_at=datetime(2026, 12, 16, hour)))
        b.add(RawPayload(game_id=4812554, endpoint="stats_full", url="u", status_code=200, raw_json=_json.dumps(stats),
                         fetched_at=datetime(2026, 12, 16, 18)))
        b.add(RawPayload(game_id=999, endpoint="game", url="u", status_code=404, raw_json=None, fetched_at=datetime(2026, 12, 16)))
        b.commit()
    assert rebuild_silver_from_bronze(load_sport("nba")) == 1
    times = {r["fetched_at"] for r in _q(sport_dbs, "nba", "select distinct fetched_at from availability")}
    assert len(times) == 2
    assert _q(sport_dbs, "nba", "select count(*) n from team_stat where period_key='full'")[0]["n"] > 0


def test_rebuild_skips_a_broken_game(sport_dbs, sport_json):
    """Un payload roto no tumba la reconstrucción del resto."""
    import json as _json

    from sports.config import load_sport
    from sports.models import RawPayload
    from sports.silver import rebuild_silver_from_bronze

    good = sport_json("NBA_4812554_game.json")
    bad = sport_json("NBA_OT_4812441_game.json")
    bad["game"]["startTime"] = "no-es-una-fecha"
    with Session(sport_dbs("nba").bronze) as b:
        for gid, payload in ((4812441, bad), (4812554, good)):
            b.add(RawPayload(game_id=gid, endpoint="game", url="u", status_code=200, raw_json=_json.dumps(payload),
                             fetched_at=datetime(2026, 12, 16, 10)))
        b.commit()
    assert rebuild_silver_from_bronze(load_sport("nba")) == 1
    assert [r["game_id"] for r in _q(sport_dbs, "nba", "select game_id from game")] == [4812554]


def test_placeholder_minus_one_scores_are_null(sport_dbs, sport_json):
    """La API pone -1 en períodos sin jugar y en marcadores de partidos aplazados: eso es nulo, no un número."""
    from sports.config import load_sport
    from sports.service import match_view
    from sports.silver import game_to_silver

    g = sport_json("NBA_4812554_game.json")
    g["game"]["statusGroup"] = 4
    g["game"]["homeCompetitor"]["score"] = -1
    g["game"]["awayCompetitor"]["score"] = -1
    for st in g["game"]["stages"]:
        if st.get("name") in ("4C", "4Q"):
            st["homeCompetitorScore"] = st["awayCompetitorScore"] = -1
    nba = load_sport("nba")
    with Session(sport_dbs("nba").silver) as s:
        game_to_silver(nba, s, g, {}, None, datetime(2026, 12, 16, 10))
        s.commit()
    row = _q(sport_dbs, "nba", "select home_score, away_score, home_reg, away_reg from game")[0]
    assert all(row[k] is None for k in ("home_score", "away_score", "home_reg", "away_reg"))
    q4 = _q(sport_dbs, "nba", "select home, away from game_period where period_key = 'q4'")[0]
    assert q4["home"] is None and q4["away"] is None
    view = match_view(nba, g, datetime(2026, 12, 16, 10))
    assert view["home"]["score"] is None and all(h is None or h >= 0 for _, h, _ in view["periods"])


def test_overtime_stage_without_a_tie_is_not_overtime(sport_dbs, sport_json):
    """La API a veces trae una etapa «OT» 0-0 en un partido que acabó en el tiempo reglamentario (4812297, 25/10/2026):
    sin empate al final del último cuarto no hubo prórroga, y el período que no se jugó no se guarda."""
    def add_empty_ot(g, st):
        stages = g["game"]["stages"]
        stages.insert(len(stages) - 1, {"id": 20, "name": "OT", "shortName": "OT", "homeCompetitorScore": 0.0,
                                        "awayCompetitorScore": 0.0, "isEnded": True})

    gid = _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", mutate=add_empty_ot)
    g = _q(sport_dbs, "nba", "select * from game where game_id = :g", g=gid)[0]
    assert (g["went_ot"], g["ot_periods"], g["home_reg"], g["away_reg"]) == (0, 0, 109, 86)
    assert _q(sport_dbs, "nba", "select count(*) n from game_period where game_id=:g and period_key like 'ot%'", g=gid)[0]["n"] == 0


@pytest.mark.parametrize("played,expected", [([1, 2, 3, 4, 5, 6], 2), ([1, 2, 3, 4, 5], 1), ([1, 2, 3, 4], 1), (None, 1)])
def test_overtimes_are_counted_from_the_play_by_play(sport_dbs, sport_json, played, expected):
    """La API junta todas las prórrogas en una sola etapa «OT»; el jugada a jugada sí distingue los períodos 5 y 6.
    Sin jugada a jugada (o si se queda corto) vale la etapa: una prórroga."""
    gid = _load(sport_dbs, sport_json, "nba", "NBA_OT_4812441_game.json", pbp=_pbp(played) if played else None)
    g = _q(sport_dbs, "nba", "select went_ot, ot_periods from game where game_id = :g", g=gid)[0]
    assert (g["went_ot"], g["ot_periods"]) == (1, expected)


def test_shootout_period_is_not_a_second_overtime(sport_dbs, sport_json):
    """NHL: el período 5 del jugada a jugada es la tanda de penales, no otra prórroga."""
    gid = _load(sport_dbs, sport_json, "nhl", "NHL_SO_4774877_game.json", pbp=_pbp([1, 2, 3, 4, 5]))
    g = _q(sport_dbs, "nhl", "select went_ot, went_so, ot_periods from game where game_id = :g", g=gid)[0]
    assert (g["went_ot"], g["went_so"], g["ot_periods"]) == (1, 1, 1)
