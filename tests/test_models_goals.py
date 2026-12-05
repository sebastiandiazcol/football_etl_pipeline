import numpy as np
import pandas as pd

from analysis import models as m


def test_shrink_limits():
    assert m.shrink(2.0, 0.0, 1.4) == 1.4
    assert abs(m.shrink(2.0, 1e9, 1.4) - 2.0) < 1e-6


def test_dc_matrix_normalized_and_symmetric():
    mat = m.dixon_coles_matrix(1.3, 1.3, rho=0.0)
    assert abs(mat.sum() - 1) < 1e-12 and np.allclose(mat, mat.T)
    mk = m.goal_markets_from_matrix(mat)
    assert abs(mk["1x2"]["1"] + mk["1x2"]["X"] + mk["1x2"]["2"] - 1) < 1e-12
    assert abs(mk["1x2"]["1"] - mk["1x2"]["2"]) < 1e-12
    assert abs(mk["ou"][2.5]["over"] + mk["ou"][2.5]["under"] - 1) < 1e-12


def test_dc_rho_raises_draw_mass():
    p0 = m.goal_markets_from_matrix(m.dixon_coles_matrix(1.2, 1.0, rho=0.0))["1x2"]["X"]
    p1 = m.goal_markets_from_matrix(m.dixon_coles_matrix(1.2, 1.0, rho=-0.10))["1x2"]["X"]
    assert p1 > p0


def _teams():
    h = pd.DataFrame(
        {
            "goals_for": [2, 1, 3, 2], "goals_against": [0, 1, 1, 0],
            "xg_for": [1.8, 1.2, 2.4, 1.9], "xg_against": [0.5, 1.0, 0.9, 0.6],
            "is_home": [1, 0, 1, 0], "ht_available": [1, 1, 1, 1],
            "goals_ht_for": [1, 0, 2, 1], "goals_ht_against": [0, 1, 0, 0],
        }
    )
    a = pd.DataFrame(
        {
            "goals_for": [0, 1, 1, 0], "goals_against": [2, 2, 1, 3],
            "xg_for": [0.6, 0.9, 1.1, 0.4], "xg_against": [1.9, 2.0, 1.3, 2.5],
            "is_home": [0, 1, 0, 1], "ht_available": [1, 1, 1, 1],
            "goals_ht_for": [0, 0, 1, 0], "goals_ht_against": [1, 1, 0, 2],
        }
    )
    for d in (h, a):
        d["goals_2h_for"] = d.goals_for - d.goals_ht_for
        d["goals_2h_against"] = d.goals_against - d.goals_ht_against
    return h, a


def test_lambdas_no_double_home_advantage():
    h, a = _teams()
    w = pd.Series([1.0] * 4)
    out = m.estimate_lambdas(h, a, w, w, "ft", "goals")
    raw = (h.goals_for.mean() + a.goals_against.mean()) / 2
    assert out["venue_fallback"] is False
    assert abs(out["lam_home"] - m.shrink(raw, 4.0, 1.40)) < 1e-9
    assert out["lam_home"] > out["lam_away"]


def test_xg_variant_requires_coverage_and_mix():
    h, a = _teams()
    w = pd.Series([1.0] * 4)
    v = m.lambda_variants(h, a, w, w, "ft", adjusted=False)
    assert set(v) == {"goles", "xg", "mezcla"}
    assert abs(v["mezcla"]["lam_home"] - (v["goles"]["lam_home"] + v["xg"]["lam_home"]) / 2) < 1e-9
    h2 = h.assign(xg_for=[np.nan, np.nan, np.nan, 1.9])
    v2 = m.lambda_variants(h2, a, w, w, "ft", adjusted=False)
    assert "xg" not in v2 and v2["mezcla"] == v2["goles"]


def test_rescale_halves_sums_to_ft():
    ht, h2 = m.rescale_halves((1.5, 1.0), (0.5, 0.3), (0.9, 0.9))
    assert abs(ht[0] + h2[0] - 1.5) < 1e-12 and abs(ht[1] + h2[1] - 1.0) < 1e-12
    assert abs(ht[0] / h2[0] - 0.5 / 0.9) < 1e-9
