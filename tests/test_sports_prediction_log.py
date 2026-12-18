"""Prueba B: cada exportación guarda predicción, cuota y hora; el resultado se cruza con Gold; aviso a los 200."""
from datetime import datetime, timezone

import pandas as pd


def _rows():
    return [dict(family="moneyline", scope="game", side="home", line=None, model=0.6, fair=0.55, mix=0.575,
                 best_odds=1.8, best_house="Rushbet", n=20),
            dict(family="total", scope="regulation", side="over", line=5.5, model=0.5, fair=0.52, mix=0.51,
                 best_odds=1.9, best_house="BetPlay", n=20),
            dict(family="total", scope="p1", side="over", line=1.5, model=None, fair=0.5, mix=None,
                 best_odds=1.9, best_house="BetPlay", n=20)]


def test_log_and_settle(sport_dbs):
    from sports.config import load_sport
    from sports.prediction_log import log_predictions, progress, read_log
    from sports.storage import get_engines

    cfg = load_sport("nhl")
    t = datetime(2026, 12, 18, 20, 0, tzinfo=timezone.utc)
    assert log_predictions(cfg, 77, t, _rows(), "última cuota guardada", t) == 2      # sin modelo: no se guarda
    log = read_log(cfg)
    assert len(log) == 2 and set(log["scope"]) == {"game", "regulation"} and log["created_at"].notna().all()
    pd.DataFrame([dict(game_id=77, team_id=1, opp_id=2, is_home=1, in_model=1, goals_final=4, opp_goals_final=3,
                       goals_reg=3, opp_goals_reg=3, start_utc="2026-12-19 00:00:00", season_num=118)]
                 ).to_sql("team_game", get_engines("nhl").gold, index=False)
    pr = progress(cfg)
    assert pr == {"games_logged": 1, "games_settled": 1, "target": 200, "ready": False}
    settled = read_log(cfg, settle=True).set_index("family")
    assert settled.loc["moneyline", "won"] == 1 and settled.loc["total", "won"] == 1        # 6 > 5,5 a 60 min
