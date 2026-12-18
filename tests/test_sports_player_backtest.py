"""k de jugadores por estadística: se elige con la primera mitad de la temporada y se mide con la segunda."""
import numpy as np
import pandas as pd
import pytest

from tests.test_sports_compare import nhl_synthetic


def _league(seed=2, days=60):
    """Jugadores con tasas de gol distintas; algunos con tasa real baja y pocos goles."""
    tg = nhl_synthetic(days=days, seed=seed)
    rng = np.random.default_rng(seed)
    rows = []
    for r in tg.itertuples(index=False):
        for j in range(4):
            pid = r.team_id * 10 + j
            rate = [0.020, 0.012, 0.006, 0.003][j]          # goles por minuto
            mins = [20, 18, 22, 21][j] + rng.normal(0, 1)
            rows.append(dict(game_id=r.game_id, team_id=r.team_id, player_id=pid, start_utc=r.start_utc, in_model=1,
                             toi_s=mins * 60, is_goalie=0, position="Forward" if j < 2 else "Defenseman",
                             goals=float(rng.poisson(rate * mins)), assists=float(rng.poisson(0.01 * mins)),
                             points=np.nan, sog=float(rng.poisson(0.08 * mins))))
    return tg, pd.DataFrame(rows)


def test_predictions_use_only_prior_games():
    from sports.config import load_sport
    from sports.player_backtest import predict

    cfg = load_sport("nhl")
    tg, pg = _league()
    a = predict(cfg, pg, tg, "goals", 120.0)
    cut = pd.to_datetime(tg.start_utc).min() + pd.Timedelta(days=30)
    pg2 = pg.copy()
    pg2.loc[pd.to_datetime(pg2.start_utc) >= cut, "goals"] = 5.0
    b = predict(cfg, pg2, tg, "goals", 120.0)
    early_a, early_b = a[a.start_utc < cut], b[b.start_utc < cut]
    assert len(early_a) > 100 and np.allclose(early_a.pred.to_numpy(), early_b.pred.to_numpy())
    assert (a.pred > 0).all()                                   # contraído hacia su posición: nunca 0


def test_choose_k_per_stat_and_goal_calibration():
    from sports.config import load_sport
    from sports.player_backtest import choose_k

    cfg = load_sport("nhl")
    tg, pg = _league(days=70)
    res = choose_k(cfg, pg, tg, grid=(30.0, 240.0, 960.0), stats=("goals", "sog"))
    assert set(res["best"]) == {"goals", "sog"} and all(v in (30.0, 240.0, 960.0) for v in res["best"].values())
    t = res["table"]
    assert {"stat", "k", "val_dev", "test_dev", "n_val", "n_test"} <= set(t.columns)
    cal = res["goal_calibration"]
    assert list(cal.columns) == ["tramo", "n", "esperado", "observado"] and cal.n.sum() == res["n_test_goals"]
