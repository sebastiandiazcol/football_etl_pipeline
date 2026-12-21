"""Prueba B: cada exportación guarda predicción, cuota y hora; el resultado se cruza con Gold; aviso a los 200."""
from datetime import datetime, timedelta, timezone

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
    assert log_predictions(cfg, 77, t, _rows(), "última cuota guardada", t,
                           now=t - timedelta(hours=1)) == 2                          # sin modelo: no se guarda
    log = read_log(cfg)
    assert len(log) == 2 and set(log["scope"]) == {"game", "regulation"} and log["created_at"].notna().all()
    pd.DataFrame([dict(game_id=77, team_id=1, opp_id=2, is_home=1, in_model=1, goals_final=4, opp_goals_final=3,
                       goals_reg=3, opp_goals_reg=3, start_utc="2026-12-19 00:00:00", season_num=118)]
                 ).to_sql("team_game", get_engines("nhl").gold, index=False)
    pr = progress(cfg)
    assert {k: pr[k] for k in ("games_logged", "games_settled", "target", "ready")} == \
        {"games_logged": 1, "games_settled": 1, "target": 200, "ready": False}
    settled = read_log(cfg, settle=True).set_index("family")
    assert settled.loc["moneyline", "won"] == 1 and settled.loc["total", "won"] == 1        # 6 > 5,5 a 60 min


def test_version_saved_and_last_export_before_start_counts(sport_dbs, monkeypatch):
    from sports.config import load_sport
    from sports.prediction_log import log_predictions, read_log, scored_log

    monkeypatch.setenv("FOOTBALL_TRACKING_LOCAL", "1")
    cfg = load_sport("nba")
    start = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)
    row = dict(family="moneyline", scope="game", side="home", line=None, model=0.6, fair=0.55, mix=0.575,
               best_odds=1.8, best_house="rsico", n=20)
    log_predictions(cfg, 1, start, [row], "última cuota guardada", start, now=start - timedelta(hours=5))
    log_predictions(cfg, 1, start, [{**row, "model": 0.7}], "última cuota guardada", start,
                    now=start - timedelta(hours=1))
    log_predictions(cfg, 1, start, [{**row, "model": 0.9}], "última cuota guardada", start,
                    now=start + timedelta(minutes=10))                         # después del inicio: no cuenta
    log = read_log(cfg)
    assert set(log["model_version"]) == {cfg.raw["dossier"]["model_version"]}
    s = scored_log(log)
    assert len(s) == 1 and s["model"].iloc[0] == 0.7


def test_progress_counts_by_version(sport_dbs, monkeypatch):
    from sports.config import load_sport
    from sports.prediction_log import log_predictions, progress

    monkeypatch.setenv("FOOTBALL_TRACKING_LOCAL", "1")
    cfg = load_sport("nba")
    start = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)
    row = dict(family="moneyline", scope="game", side="home", line=None, model=0.6, fair=0.55, mix=0.575,
               best_odds=1.8, best_house="rsico", n=20)
    log_predictions(cfg, 1, start, [row], "x", start, now=start - timedelta(hours=2), version="viejo")
    log_predictions(cfg, 2, start, [row], "x", start, now=start - timedelta(hours=2))
    p = progress(cfg)
    assert p["version"] == cfg.raw["dossier"]["model_version"] and p["games_logged"] == 1
    assert p["by_version"]["viejo"]["games_logged"] == 1


def test_last_export_with_odds_counts_over_a_later_one_without():
    import pandas as pd

    from sports.prediction_log import scored_log

    row = lambda g, at, odds: dict(game_id=g, start_utc="2027-01-09T23:00:00Z", created_at=at, model_version="v", excluded=None, best_odds=odds)  # noqa: E731
    log = pd.DataFrame([row(1, "2027-01-09T10:00:00Z", 1.8), row(1, "2027-01-09T12:00:00Z", 1.9), row(1, "2027-01-09T12:00:00Z", None),
                        row(1, "2027-01-09T15:00:00Z", None), row(2, "2027-01-09T10:00:00Z", None), row(2, "2027-01-09T11:00:00Z", None)])
    out = scored_log(log)
    assert out[out.game_id == 1]["created_at"].unique().tolist() == ["2027-01-09T12:00:00Z"] and (out.game_id == 1).sum() == 2
    assert out[out.game_id == 2]["created_at"].tolist() == ["2027-01-09T11:00:00Z"]
