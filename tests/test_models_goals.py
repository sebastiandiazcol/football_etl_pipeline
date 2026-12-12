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
    ph, pa = m.PRIORS["ft"]
    add_h = (h.goals_for.mean() + a.goals_against.mean()) / 2
    add_a = (a.goals_for.mean() + h.goals_against.mean()) / 2
    mult_h = h.goals_for.mean() * a.goals_against.mean() / ((ph + pa) / 2)
    mult_a = a.goals_for.mean() * h.goals_against.mean() / ((ph + pa) / 2)
    scale = (add_h + add_a) / (mult_h + mult_a)
    assert out["venue_fallback"] is False
    assert abs(out["lam_home"] - m.shrink(mult_h * scale, 4.0, ph, m.GOAL_SHRINK_K)) < 1e-9
    assert out["lam_home"] > out["lam_away"]


def test_goal_combine_modes(monkeypatch):
    """"split" conserva el total de la forma aditiva y da más reparto al favorito; "additive" es la fórmula anterior."""
    h, a = _teams()
    w = pd.Series([1.0] * 4)
    monkeypatch.setattr(m, "GOAL_SHRINK_K", 1e-9)       # sin shrinkage para comparar las fórmulas en crudo
    res = {}
    for mode in ("additive", "multiplicative", "split"):
        monkeypatch.setattr(m, "GOAL_COMBINE", mode)
        o = m.estimate_lambdas(h, a, w, w, "ft", "goals")
        res[mode] = (o["lam_home"], o["lam_away"])
    add, mult, split = res["additive"], res["multiplicative"], res["split"]
    assert abs(add[0] - (h.goals_for.mean() + a.goals_against.mean()) / 2) < 1e-6
    assert abs(sum(split) - sum(add)) < 1e-6                              # mismo total de goles
    assert split[0] / sum(split) > add[0] / sum(add)                      # el favorito se lleva más reparto
    assert abs(split[0] / split[1] - mult[0] / mult[1]) < 1e-6            # reparto de la forma multiplicativa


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


# ----------------------------------------------------------------------------
# Task 2: mercados ampliados
# ----------------------------------------------------------------------------
from scipy import stats as _st  # noqa: E402


def _mk(lh=1.5, la=1.1, rho=-0.10):
    mat = m.dixon_coles_matrix(lh, la, rho)
    return mat, m.goal_markets_from_matrix(mat)


def test_goal_lines_full_range():
    assert m.MAX_GOALS == 10
    _, mk = _mk()
    assert set(mk["ou"]) == {0.5, 1.5, 2.5, 3.5, 4.5, 5.5}
    overs = [mk["ou"][l]["over"] for l in sorted(mk["ou"])]
    assert all(abs(d["over"] + d["under"] - 1) < 1e-12 for d in mk["ou"].values())
    assert all(a > b for a, b in zip(overs, overs[1:]))
    mat = m.dixon_coles_matrix(0.6, 0.5)
    assert set(m.goal_markets_from_matrix(mat, period="ht")["ou"]) == {0.5, 1.5, 2.5, 3.5}
    assert set(m.goal_markets_from_matrix(mat, period="2h")["home_totals"]) == {0.5, 1.5, 2.5}
    assert set(mk["home_totals"]) == {0.5, 1.5, 2.5, 3.5}


def test_ah_half_lines_sum_to_one():
    _, mk = _mk()
    assert set(mk["ah"]) == set(m.AH_LINES)
    for line, d in mk["ah"].items():
        if line % 1 != 0:
            assert abs(d["home"] + d["away"] - 1) < 1e-12 and d["push"] == 0.0


def test_ah_zero_equals_dnb():
    _, mk = _mk()
    assert abs(mk["ah"][0.0]["home"] - mk["dnb"]["1"]) < 1e-12
    assert abs(mk["ah"][0.0]["away"] - mk["dnb"]["2"]) < 1e-12


def test_ah_minus_half_equals_home_win():
    _, mk = _mk()
    assert abs(mk["ah"][-0.5]["home"] - mk["1x2"]["1"]) < 1e-12
    assert abs(mk["ah"][0.5]["home"] - mk["double_chance"]["1X"]) < 1e-12


def test_ah_whole_line_push():
    mat, mk = _mk()
    d = mk["ah"][-1.0]
    n = mat.shape[0]
    diff = np.subtract.outer(np.arange(n), np.arange(n))
    assert d["push"] > 0 and abs(d["push"] - mat[diff == 1].sum()) < 1e-12
    assert abs(d["home"] + d["away"] - 1) < 1e-12
    assert abs(d["home"] - mat[diff > 1].sum() / (1 - d["push"])) < 1e-12


def test_h3w_sums_to_one():
    mat, mk = _mk()
    n = mat.shape[0]
    diff = np.subtract.outer(np.arange(n), np.arange(n))
    assert set(mk["h3w"]) == set(m.H3W_LINES)
    for d in mk["h3w"].values():
        assert abs(d["1"] + d["X"] + d["2"] - 1) < 1e-12
    assert abs(mk["h3w"][-1]["X"] - mat[diff == 1].sum()) < 1e-12
    assert "h3w" not in m.goal_markets_from_matrix(mat, period="ht")


def test_matrix_tail():
    mat = m.dixon_coles_matrix(3.0, 2.5)
    assert mat.shape == (11, 11) and abs(mat.sum() - 1) < 1e-12
    tail = float(mat[np.add.outer(np.arange(11), np.arange(11)) > 5.5].sum())
    assert abs(tail - _st.poisson.sf(5, 5.5)) < 0.01


def test_lam_priors_default_and_override():
    h, a = _teams()
    w = pd.Series([1.0] * 4)
    base = m.estimate_lambdas(h, a, w, w, "ft", "goals")
    same = m.estimate_lambdas(h, a, w, w, "ft", "goals", priors=m.PRIORS["ft"])
    assert base["lam_home"] == same["lam_home"]
    other = m.estimate_lambdas(h, a, w, w, "ft", "goals", priors=(2.4, 2.0))
    assert other["lam_home"] > base["lam_home"]
