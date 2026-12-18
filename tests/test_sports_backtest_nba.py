"""Backtest NBA hacia adelante en el tiempo: sin fuga, con referencias e intervalos."""
import pandas as pd
import pytest

from tests.test_sports_model_nba import synthetic

PARAMS = dict(half_life=30.0, ridge=5.0, min_prior=5, n_sims=500, seed=1)


def test_walk_forward_has_no_leakage():
    from sports.basketball.backtest import walk_forward

    tg = synthetic(days=40)
    base = walk_forward(tg, **PARAMS)
    cut = base["start_utc"].iloc[len(base) // 2]
    later = tg.copy()
    later.loc[later["start_utc"] >= cut, ["pts_reg", "opp_pts_reg", "pts", "opp_pts"]] = 0
    alt = walk_forward(later, **PARAMS)
    cols = ["game_id", "p_home", "exp_home", "exp_away", "ref_league_p", "ref_simple_p", "ref_simple_total"]
    before = lambda df: df[df["start_utc"] < cut][cols].reset_index(drop=True)  # noqa: E731
    pd.testing.assert_frame_equal(before(base), before(alt))


def test_walk_forward_waits_for_min_prior_games():
    from sports.basketball.backtest import walk_forward

    tg = synthetic(days=30)
    wf = walk_forward(tg, **PARAMS)
    first = wf.iloc[0]
    prior = tg[tg["start_utc"] < first["start_utc"]]
    assert (prior["team_id"] == first["home_id"]).sum() >= 5 and (prior["team_id"] == first["away_id"]).sum() >= 5
    assert wf[["p_home", "exp_home", "exp_away", "loglik"]].notna().all().all()


def test_model_beats_league_mean_on_synthetic():
    from sports.basketball.backtest import metrics, walk_forward

    m = metrics(walk_forward(synthetic(days=80), **PARAMS))
    assert m["winner"]["model"]["brier"] < m["winner"]["league"]["brier"]
    assert m["total"]["model"]["mae"] < m["total"]["league"]["mae"] + 0.5
    lo, hi = m["winner"]["diff_vs_league"]["brier_ci"]
    assert lo <= m["winner"]["diff_vs_league"]["brier"] <= hi


def test_choose_params_uses_only_validation_window():
    from sports.basketball.backtest import choose_params

    tg = synthetic(days=60)
    best, table, cut = choose_params(tg, half_lives=[7.0, 1000.0], ridges=[5.0], min_prior=5, validation_share=0.5)
    assert best["half_life"] == 1000.0                    # liga estable: gana la memoria larga
    assert set(table.columns) >= {"half_life", "ridge", "loglik", "n"}
    assert (table["n"] > 0).all() and cut is not None


def test_metrics_calibration_and_favourites():
    from sports.basketball.backtest import metrics, walk_forward

    m = metrics(walk_forward(synthetic(days=60), **PARAMS))
    cal = m["winner"]["calibration"]
    assert {"tramo", "n", "prob_media", "acierto"} <= set(cal.columns) and cal["n"].sum() == m["n"]
    assert {"n", "prob_media", "acierto"} <= set(m["winner"]["fav70"])
    assert 0 <= m["total"]["model"]["cover80"] <= 1


def test_report_is_honest_about_missing_odds():
    from sports.basketball.backtest import metrics, report_markdown, walk_forward

    wf = walk_forward(synthetic(days=50), **PARAMS)
    md = report_markdown("NBA", metrics(wf), metrics(wf), {"half_life": 30.0, "ridge": 5.0}, pd.DataFrame(
        [{"half_life": 30.0, "ridge": 5.0, "loglik": -8.0, "n": 10}]), n_train_games=250)
    assert "No hay cuotas históricas" in md and "EN PRUEBA" in md and "Brier" in md


def test_cli_without_data_says_so(sport_dbs, tmp_path, capsys):
    from tools.sport_backtest import main

    assert main(["--sport", "nba", "--out", str(tmp_path / "r.md")]) == 1
    assert "No hay partidos" in capsys.readouterr().out
