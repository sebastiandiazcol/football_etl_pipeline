"""Partidos sin dato de descanso: un nulo no puede contaminar la corrección de empates ni las probabilidades de NHL.

Encontrado el 21/12/2026: `float(nan or 0)` es nan. Los partidos bajados por la actualización diaria no traían b2b, su
predicción salía nan y el cociente de empates publicado subía cada día (1,445 en vez de 1,378)."""
import numpy as np
import pandas as pd
import pytest

from sports.compare import season_games, walk_simple
from sports.config import load_sport
from sports.simple_model import project
from tests.test_sports_compare import nhl_synthetic

FEATURES = ("tie", "b2b")


def _league():
    tg = nhl_synthetic(days=60).assign(season_num=118)
    tg["start_utc"] = pd.to_datetime(tg["start_utc"])
    day = (tg["start_utc"] - pd.Timedelta(hours=5)).dt.normalize()
    prev = day.groupby(tg["team_id"]).transform(lambda s: s.sort_values().diff().dt.days)
    return tg.assign(b2b=(prev == 1).astype(float))


def _without_last_days(tg, days=5):
    return tg.assign(b2b=tg["b2b"].where(tg["start_utc"] < tg["start_utc"].max() - pd.Timedelta(days=days)))


def test_missing_rest_never_gives_nan():
    cfg = load_sport("nhl")
    w = walk_simple(cfg, _without_last_days(_league()), 20, 20, features=FEATURES)
    assert len(w) and w[["p_home", "exp_total", "p_tie_base", "tie_ratio"]].notna().all().all()


def test_tie_ratio_does_not_drift_with_missing_rest():
    cfg, tg = load_sport("nhl"), _league()
    ratio = lambda t: project(cfg, t, 10, 1, t["start_utc"].max() + pd.Timedelta(days=1), 20, 20,  # noqa: E731
                              features=FEATURES).tie_ratio
    assert ratio(_without_last_days(tg)) == pytest.approx(ratio(tg))


def test_rest_is_deduced_from_stored_games_and_known_values_are_kept():
    cfg, tg = load_sport("nhl"), _league()
    full, holes = season_games(cfg, tg), season_games(cfg, _without_last_days(tg))
    for col in ("b2b_h", "b2b_a"):
        assert np.array_equal(holes[col].to_numpy(float), full[col].to_numpy(float))
    flipped = season_games(cfg, tg.assign(b2b=1 - tg["b2b"]))
    assert np.array_equal(flipped["b2b_h"].to_numpy(float), 1 - full["b2b_h"].to_numpy(float))    # lo conocido no se pisa
