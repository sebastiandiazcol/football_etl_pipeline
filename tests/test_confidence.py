import numpy as np
import pandas as pd

from analysis import confidence as c
from tests.test_models_goals import _teams


def _weights(n):
    return pd.DataFrame({col: [1.0] * n for col in c.WEIGHT_COLUMNS})


def _full(h):
    return h.assign(
        shots_on_target_for=[5, 4, 6, 5], shots_on_target_against=[3, 4, 2, 3],
        total_shots_for=[14, 12, 15, 13], total_shots_against=[9, 10, 8, 9],
        corners_for=[6, 5, 7, 6], corners_against=[4, 5, 3, 4],
        fouls_for=[11, 12, 10, 13], fouls_against=[12, 11, 13, 10],
        yellow_cards_for=[2, 1, 2, 3], yellow_cards_against=[2, 2, 1, 2],
        red_cards_for=[0, 0, 0, 0], red_cards_against=[0, 0, 1, 0],
        stats_missing=[0] * 4,
    )


def test_compute_all_markets_shape():
    h, a = _teams()
    df, aux = c.compute_all_markets(
        _full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), home_name="Local FC", away_name="Visita FC"
    )
    assert {"ft.1x2.1", "ft.btts.yes", "ht.ou.0.5.over", "2h.1x2.X"} <= set(df.market_key)
    assert df[df.market_key == "ft.1x2.1"].label.iloc[0] == "Gana Local FC"
    assert set(df.variant) >= {"mezcla", "goles", "xg", "empirico"}
    assert any(k.startswith("count.sot_total.") for k in df.market_key)
    assert 0 < aux["red_card"] < 1


def test_tiers():
    assert c.confidence_tier(9, 0.10, 0.05) == "Alta"
    assert c.confidence_tier(6, 0.15, 0.30) == "Media"
    assert c.confidence_tier(4, 0.05, 0.0) == "Baja"


def test_bootstrap_and_rank():
    h, a = _teams()
    df, aux = c.compute_all_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), home_name="H", away_name="A")
    boot = c.bootstrap_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), B=50, home_name="H", away_name="A")
    out = c.attach_confidence(df, boot, 4.0, 4.0)
    row = out[(out.market_key == "ft.1x2.1")].iloc[0]
    assert row.p05 <= row.prob <= row.p95 and row.tier == "Baja"
    sig = c.rank_signals(out)
    assert (sig.prob.between(0.55, 0.92)).all()
    assert not {"ft.ou.0.5.over", "ft.ou.0.5.under"} <= set(sig.market_key)
    assert sig.p05.is_monotonic_decreasing
