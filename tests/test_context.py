import numpy as np
import pandas as pd

from analysis import context as c


def test_tier_and_short_name():
    assert c.competition_tier("España, LaLiga") == 1
    assert c.competition_tier("Internacional, Partido Amistoso") == 4
    assert c.competition_tier("UEFA Champions League") == 3
    assert c.competition_tier("Copa del Rey") == 2
    assert c.competition_tier("Primera División Sub 20") == 4
    assert c.short_competition_name("España, LaLiga") == "LaLiga"
    assert c.short_competition_name(None) == "Desconocida"


def test_recency_and_venue():
    w = c.recency_weights(np.array([0, 6, 12]), 6.0)
    assert np.allclose(w, [1.0, 0.5, 0.25])
    assert np.allclose(c.venue_weights(np.array([1, 0]), analyzing_home=True), [1.0, 0.6])
    assert np.allclose(c.venue_weights(np.array([1, 0]), analyzing_home=False), [0.6, 1.0])


def test_context_weights_product_and_rest_days():
    df = pd.DataFrame(
        {
            "rank_recent": [1, 0],
            "is_home": [0, 1],
            "competition_tier": [4, 1],
            "match_date": pd.to_datetime(["2026-11-20", "2026-11-27"]),
        }
    )
    w = c.context_weights(df, analyzing_home=True, half_life=6.0)
    assert np.isclose(w.iloc[1], 1.0) and np.isclose(w.iloc[0], 0.5 ** (1 / 6) * 0.6 * 0.5)
    assert list(c.rest_days(df).fillna(-1)) == [-1, 7]
