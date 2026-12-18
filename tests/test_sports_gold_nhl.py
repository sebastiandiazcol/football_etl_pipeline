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


def test_attempts_null_without_pbp(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    assert _gold(sport_dbs).attempts.isna().all()


def test_goalie_row(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json")
    pg = _gold(sport_dbs, "player_game")
    w = pg[pg["name"] == "Joseph Woll"].iloc[0]
    assert bool(w.is_goalie) and bool(w.started) and w.toi_s == 3600 and w.saves == 25
    skater = pg[(~pg.is_goalie.astype(bool)) & (pg.goals > 0)]
    assert len(skater) > 0 and skater.toi_s.notna().all()
