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
