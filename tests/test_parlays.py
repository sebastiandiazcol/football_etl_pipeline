import numpy as np

from analysis import models as m
from analysis import parlays as p


def test_ht_ft_cells_sum_to_one_and_both_halves():
    j = m.ht_ft_joint(m.dixon_coles_matrix(0.6, 0.5), m.poisson_matrix(0.8, 0.6))
    assert abs(sum(j["ht_ft"].values()) - 1) < 1e-9
    assert j["ht_ft"]["1/1"] > j["ht_ft"]["2/1"]
    assert 0 < j["home_wins_both_halves"] < j["ht_ft"]["1/1"]
    assert abs(j["ft_matrix"].sum() - 1) < 1e-9


def _mats():
    return {
        "ft": m.dixon_coles_matrix(1.5, 1.2),
        "ht": m.dixon_coles_matrix(0.65, 0.5),
        "2h": m.poisson_matrix(0.85, 0.7),
    }


def test_joint_leq_min_and_exclusive_zero():
    mats = _mats()
    p1, ex = p.joint_probability(["ft.1x2.1", "ft.ou.2.5.over"], mats, {})
    mk = m.goal_markets_from_matrix(mats["ft"])
    assert ex is True and p1 <= min(mk["1x2"]["1"], mk["ou"][2.5]["over"]) + 1e-12
    assert p.joint_probability(["ft.1x2.1", "ft.1x2.2"], mats, {})[0] == 0.0


def test_over25_btts_positively_correlated():
    mats = _mats()
    mk = m.goal_markets_from_matrix(mats["ft"])
    joint, _ = p.joint_probability(["ft.ou.2.5.over", "ft.btts.yes"], mats, {})
    assert joint > mk["ou"][2.5]["over"] * mk["btts"]["yes"]


def test_count_leg_is_independent_and_not_exact():
    mats = _mats()
    pr, ex = p.joint_probability(
        ["ft.btts.yes", "count.corners_total.9.5.over"], mats, {"count.corners_total.9.5.over": 0.5}
    )
    mk = m.goal_markets_from_matrix(mats["ft"])
    assert ex is False and abs(pr - mk["btts"]["yes"] * 0.5) < 1e-12


def test_parse_key_negative_line():
    assert p.parse_key("ft.ah.-1.5.home") == {"period": "ft", "family": "ah", "line": -1.5, "side": "home"}
    assert p.parse_key("ft.ah.0.away") == {"period": "ft", "family": "ah", "line": 0.0, "side": "away"}
    assert p.parse_key("ft.h3w.-1.X") == {"period": "ft", "family": "h3w", "line": -1.0, "side": "X"}
    assert p.parse_key("count.corners_1x2_ht.1")["line"] is None


def test_leg_mask_ah_half_line_matches_market():
    mats = _mats()
    mk = m.goal_markets_from_matrix(mats["ft"])
    for line in (-1.5, -0.5, 0.5, 1.5):
        for side in ("home", "away"):
            prob, exact = p.joint_probability([f"ft.ah.{line:g}.{side}"], mats, {})
            assert exact is True and abs(prob - mk["ah"][line][side]) < 1e-12
    mask = p.leg_mask("ft.ah.-1.home")
    prob, exact = p.joint_probability(["ft.ah.-1.home"], mats, {})
    assert exact is False and abs(prob - mats["ft"][mask].sum()) < 1e-12
    h3 = p.joint_probability(["ft.h3w.-1.X"], mats, {})[0]
    assert abs(h3 - m.goal_markets_from_matrix(mats["ft"])["h3w"][-1]["X"]) < 1e-12
