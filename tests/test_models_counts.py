import numpy as np
import pandas as pd

from analysis import models as m


def _moments(pmf):
    k = np.arange(len(pmf))
    mu = (k * pmf).sum()
    return mu, ((k - mu) ** 2 * pmf).sum()


def test_nb_chosen_and_moments_match():
    pmf, kind = m.count_pmf(5.0, 10.0)
    mu, var = _moments(pmf)
    assert kind == "nb" and abs(pmf.sum() - 1) < 1e-9 and abs(mu - 5.0) < 0.02 and abs(var - 10.0) < 0.1


def test_poisson_when_not_overdispersed():
    pmf, kind = m.count_pmf(5.0, 5.2)
    mu, var = _moments(pmf)
    assert kind == "poisson" and abs(var - 5.0) < 0.05


def test_convolution_and_ou():
    p1, _ = m.count_pmf(4.0, 4.0)
    p2, _ = m.count_pmf(3.0, 3.0)
    tot = m.convolve_pmf(p1, p2)
    assert abs(tot.sum() - 1) < 1e-9 and abs(_moments(tot)[0] - 7.0) < 0.02
    ou = m.ou_from_pmf(tot, [6.5])
    assert abs(ou[6.5]["over"] + ou[6.5]["under"] - 1) < 1e-12 and 0.4 < ou[6.5]["over"] < 0.7
    q = m.quantiles_from_pmf(tot)
    assert q[0.5] == 7 and q[0.05] < q[0.95]


def test_main_lines():
    assert m.main_lines(8.3) == [6.5, 7.5, 8.5]
    assert m.main_lines(8.7) == [7.5, 8.5, 9.5]
    assert m.main_lines(0.4) == [0.5, 1.5, 2.5]


def test_red_card_shrinks_to_prior():
    h = pd.DataFrame({"red_cards_for": [0, 0], "red_cards_against": [0, 0]})
    a = pd.DataFrame({"red_cards_for": [1, 0], "red_cards_against": [0, 0]})
    w = pd.Series([1.0, 1.0])
    p = m.red_card_probability(h, a, w, w)
    assert abs(p - (1 * 1.0 + 5 * 0.17) / (4 + 5)) < 1e-9


# ----------------------------------------------------------------------------
# Task 2: escaleras, 2T, "más X", mean_factors
# ----------------------------------------------------------------------------
from scipy import stats as _st  # noqa: E402


def test_ladder_lines():
    pmf = _st.poisson.pmf(np.arange(61), 10.0)
    lines = m.ladder_lines(pmf, 10.0)
    assert lines == sorted(set(lines)) and all(l % 1 == 0.5 for l in lines) and len(lines) <= 14
    assert set(m.main_lines(10.0)) <= set(lines)
    cdf = np.cumsum(pmf)
    for l in lines:
        over = 1 - cdf[int(l)]
        assert 0.03 <= over <= 0.97
    low = m.ladder_lines(_st.poisson.pmf(np.arange(61), 0.3), 0.3)
    assert 0.5 in low
    wide = m.ladder_lines(_st.poisson.pmf(np.arange(61), 25.0), 25.0, max_lines=6)
    assert len(wide) == 6 and set(m.main_lines(25.0)) <= set(wide)


def _count_frames(n, missing_2h=0, seed=0):
    r = np.random.default_rng(seed)
    d = pd.DataFrame({
        "corners_for": r.poisson(5, n), "corners_against": r.poisson(4, n),
        "corners_ht_for": r.poisson(2, n), "corners_ht_against": r.poisson(2, n),
        "corners_2h_for": r.poisson(3, n), "corners_2h_against": r.poisson(2, n),
        "stats_missing_ht": 0, "stats_missing_2h": 0,
    })
    d.loc[: missing_2h - 1, "stats_missing_2h"] = 1
    return d


def test_counts_second_half_requires_four_rows():
    w = np.ones(6)
    h3, a3 = _count_frames(6, missing_2h=3), _count_frames(6, missing_2h=3, seed=1)
    assert m.count_markets(h3, a3, w, w, "2h") == {}
    h6, a6 = _count_frames(6), _count_frames(6, seed=1)
    out = m.count_markets(h6, a6, w, w, "2h")
    assert "corners" in out and out["corners"]["period"] == "2h"


def test_counts_second_half_nan_values_do_not_count():
    h, a = _count_frames(6), _count_frames(6, seed=1)
    h.loc[:2, ["corners_2h_for", "corners_2h_against"]] = np.nan  # sin bandera stats_missing_2h
    w = np.ones(6)
    assert m.count_markets(h, a, w, w, "2h") == {}


def test_arrays_accepts_nullable_dtypes():
    x = pd.Series([1, None, 3, 4], dtype="Int64")
    xv, wv = m._arrays(x, np.ones(4))
    assert list(xv) == [1.0, 3.0, 4.0]
    assert abs(m.weighted_mean(pd.Series([1.5, None, 2.5], dtype="Float64"), np.ones(3)) - 2.0) < 1e-12
    out = m.count_pmf_from_sample(x, np.ones(4))
    assert abs(out["mean"] - 8 / 3) < 1e-12


def test_most_x_sums_to_one():
    w = np.ones(8)
    out = m.count_markets(_count_frames(8), _count_frames(8, seed=1), w, w, "ft")["corners"]
    assert abs(sum(out["most"].values()) - 1) < 1e-9 and set(out["most"]) == {"1", "X", "2"}
    assert out["most"]["1"] > 0 and out["most"]["X"] > 0


def test_ladder_used_for_count_lines():
    w = np.ones(8)
    out = m.count_markets(_count_frames(8), _count_frames(8, seed=1), w, w, "ft")["corners"]
    assert len(out["lines_total"]) > 3
    assert set(m.main_lines(out["total"]["mean"])) <= set(out["lines_total"])


def test_mean_factors_scale_cards_only():
    h, a = _count_frames(8), _count_frames(8, seed=1)
    for d in (h, a):
        d["yellow_cards_for"] = [2, 1, 3, 2, 4, 1, 2, 3]
        d["yellow_cards_against"] = [1, 2, 2, 3, 1, 2, 2, 1]
    w = np.ones(8)
    base = m.count_markets(h, a, w, w, "ft")
    scaled = m.count_markets(h, a, w, w, "ft", mean_factors={"cards": 1.08})
    assert abs(scaled["cards"]["home"]["mean"] - base["cards"]["home"]["mean"] * 1.08) < 1e-9
    assert abs(scaled["cards"]["total"]["mean"] - base["cards"]["total"]["mean"] * 1.08) < 1e-9
    assert abs(scaled["cards"]["home"]["var"] - base["cards"]["home"]["var"] * 1.08 ** 2) < 1e-9
    assert scaled["corners"]["total"]["mean"] == base["corners"]["total"]["mean"]
