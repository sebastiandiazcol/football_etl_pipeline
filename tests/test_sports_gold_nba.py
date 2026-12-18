"""Gold NBA: posesiones, ritmo, ratings, cuatro factores, descanso y jugadores."""
from datetime import datetime

import pandas as pd
import pytest
from sqlalchemy.orm import Session

from tests.test_sports_silver import _load


def _gold(sport_dbs, table="team_game"):
    from sports.basketball.gold import build_nba_gold
    from sports.config import load_sport

    build_nba_gold(load_sport("nba"))
    return pd.read_sql(f"select * from {table}", sport_dbs("nba").gold)


def test_four_factors_hornets(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json")
    tg = _gold(sport_dbs)
    h = tg[tg.team_id == 1311].iloc[0]
    expected = dict(poss=92.36, opp_poss=95.24, pace=93.80, off_rtg=116.20, def_rtg=91.68, net_rtg=24.52, efg=0.5471,
                    tov_pct=0.1384, orb_pct=0.3556, ft_rate=0.1882, q1=35, opp_q1=27, pts=109, opp_pts=86, minutes=240)
    for k, v in expected.items():
        assert h[k] == pytest.approx(v, abs=0.01), k
    assert bool(h.is_home) and h.opp_id == 1326 and len(tg) == 2


def test_ot_minutes(sport_dbs, sport_json):
    _load(sport_dbs, sport_json, "nba", "NBA_OT_4812441_game.json")
    tg = _gold(sport_dbs)
    row = tg[tg.is_home == 1].iloc[0]
    assert row.minutes == 265 and row.pts_reg == 111 and row.pts == 118 and bool(row.went_ot)
    assert pd.isna(row.fga) and pd.isna(row.poss)  # sin estadísticas: nulo, no 0


def _synthetic(sport_dbs, days, team=1, opp=2, base_id=100, stage=2):
    from sports.models import Game

    with Session(sport_dbs("nba").silver) as s:
        for i, d in enumerate(days):
            local = datetime(2026, 12, d, 19, 0)
            s.add(Game(game_id=base_id + i, season_num=87, stage_num=stage, game_type="regular" if stage == 2 else "pretemporada",
                       in_model=stage == 2, is_playoffs=False, start_utc=local, start_local=local.isoformat() + "-05:00",
                       home_id=team if i % 2 == 0 else opp + i, away_id=opp + i if i % 2 == 0 else team,
                       status_group=4, home_score=100, away_score=90, went_ot=False, ot_periods=0, went_so=False))
        s.commit()


def test_rest_and_b2b_use_only_past(sport_dbs):
    _synthetic(sport_dbs, [1, 2, 4])
    tg = _gold(sport_dbs)
    t = tg[tg.team_id == 1].sort_values("start_utc")
    assert pd.isna(t.rest_days.iloc[0]) and list(t.rest_days.iloc[1:]) == [0, 1]
    assert list(t.b2b.astype(bool)) == [False, True, False] and bool(t.three_in_four.iloc[2])
    _synthetic(sport_dbs, [5], base_id=200)
    t2 = _gold(sport_dbs)
    t2 = t2[(t2.team_id == 1) & (t2.game_id < 200)].sort_values("start_utc")
    assert list(t2.rest_days.iloc[1:]) == [0, 1] and list(t2.three_in_four.astype(bool)) == list(t.three_in_four.astype(bool))


def test_preseason_not_in_model(sport_dbs):
    _synthetic(sport_dbs, [3], stage=1)
    tg = _gold(sport_dbs)
    assert len(tg) == 2 and not tg.in_model.astype(bool).any() and (tg.game_type == "pretemporada").all()


def test_player_usage_and_null(sport_dbs, sport_json):
    def drop_tov(g, st):
        for m in g["game"]["homeCompetitor"]["lineups"]["members"]:
            if m.get("id") != 67210274 and m.get("statusText") == "Starting":
                m["stats"] = [s for s in m["stats"] if s["name"] != "Pérdida de balón"]
                break

    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", mutate=drop_tov)
    pg = _gold(sport_dbs, "player_game")
    miller = pg[pg.player_id == 67210274].iloc[0]
    assert miller.seconds == 1903 and miller.pts == 23 and miller.fg3a == 9 and bool(miller.started)
    assert 15 < miller.usage < 45 and miller["name"] == "Brandon Miller"
    starters = pg[(pg.team_id == 1311) & (pg.started.astype(bool)) & (pg.player_id != 67210274)]
    assert starters.tov.isna().sum() == 1 and starters[starters.tov.isna()].usage.isna().all()
