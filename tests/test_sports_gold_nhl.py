"""Gold NHL: 60 minutos contra final, equipos especiales, intentos de tiro y porteros."""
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
    assert (tg.attempts >= tg.sog).all() and (tg.attempts > tg.sog).any()


def test_attempts_do_not_count_blocked_shots_twice(sport_dbs, sport_json):
    """«Miss» del jugada a jugada ya trae los tiros bloqueados (vienen con dos jugadores: quien tira y quien bloquea).
    Intentos = a puerta + fuera + bloqueados; los bloqueados propios son los bloqueos del rival."""
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", pbp="NHL_4774892_pbp.json")
    tg = _gold(sport_dbs)
    home, away = tg[tg.team_id == 6420].iloc[0], tg[tg.team_id == 6393].iloc[0]
    assert (home.sog, home.shots_missed, home.shots_blocked, home.attempts) == (30, 11, 11, 52)
    assert (away.sog, away.shots_missed, away.shots_blocked, away.attempts) == (27, 19, 17, 63)
    assert home.shots_blocked == away.blocks and away.shots_blocked == home.blocks


def test_attempts_null_without_pbp(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    tg = _gold(sport_dbs)
    assert tg.attempts.isna().all() and tg.shots_missed.isna().all() and tg.shots_blocked.isna().all()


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
