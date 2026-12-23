# tests/test_nba_player_engine_math.py
"""Piezas numéricas del motor de jugadores NBA: minutos, tasas encogidas y distribuciones de conteos."""
import numpy as np
import pytest

from sports.basketball import player_math as pm


def test_recent_mean_gives_half_weight_every_half_life():
    # pesos 1 (último), 0.5 y 0.25 con vida media de 1 partido
    assert pm.recent_mean([10.0, 20.0, 30.0], 1.0) == pytest.approx((30 + 0.5 * 20 + 0.25 * 10) / 1.75)


def test_expected_minutes_blends_recent_and_whole_window():
    minutes = [20.0, 20.0, 20.0, 30.0]
    recent = pm.recent_mean(minutes, 2.0)
    assert pm.expected_minutes(minutes, 2.0, 0.7) == pytest.approx(0.7 * recent + 0.3 * 22.5)
    assert pm.expected_minutes([25.0] * 6, 2.0, 0.7) == pytest.approx(25.0)


def test_shrunk_rate_moves_toward_the_position_with_few_minutes():
    few, _, _ = pm.shrunk_rate(count=6.0, exposure=20.0, prior_rate=0.10, k=120.0)
    many, shape, cadence = pm.shrunk_rate(count=600.0, exposure=2000.0, prior_rate=0.10, k=120.0)
    assert few == pytest.approx((6 + 12) / 140)
    assert abs(few - 0.10) < abs(many - 0.10)            # con pocos minutos queda más cerca de su posición
    assert many == pytest.approx(shape / cadence)


def test_shrunk_share_tames_a_hot_streak():
    share, a, b = pm.shrunk_share(made=9.0, tried=10.0, prior=0.35, k=200.0)
    assert share == pytest.approx((9 + 70) / 210)
    assert 0.35 < share < 0.40
    assert a + b == pytest.approx(210.0)


def test_share_spare_keeps_the_total_and_favours_players_with_room():
    out = pm.share_spare([38.0, 20.0, 10.0], spare=12.0, ceiling=42.0)
    assert out.sum() == pytest.approx(80.0)
    assert out[1] - 20.0 > out[0] - 38.0                 # el que juega 20 tiene más margen que el que juega 38
    assert pm.share_spare([30.0, 20.0], spare=0.0, ceiling=42.0) == pytest.approx([30.0, 20.0])


def test_mixture_mean_is_rate_times_expected_minutes():
    nodes = np.array([0.5, 1.0, 1.5])
    pmf = pm.poisson_by_node(8.0 * nodes, pm.support_size(12.0)).mean(axis=0)
    assert pmf.sum() == pytest.approx(1.0, abs=1e-9)
    assert (pmf * np.arange(len(pmf))).sum() == pytest.approx(8.0, abs=1e-6)


def test_wider_minutes_widen_the_distribution_without_moving_the_mean():
    k = np.arange(pm.support_size(16.0))
    narrow = pm.poisson_by_node(8.0 * np.array([0.9, 1.0, 1.1]), len(k)).mean(axis=0)
    wide = pm.poisson_by_node(8.0 * np.array([0.4, 1.0, 1.6]), len(k)).mean(axis=0)
    var = lambda p: (p * k ** 2).sum() - (p * k).sum() ** 2
    assert (narrow * k).sum() == pytest.approx((wide * k).sum(), abs=1e-6)
    assert var(wide) > var(narrow) > 8.0                 # más ancho que una Poisson sola (varianza 8)


def test_prob_over_is_the_tail_of_the_pmf():
    pmf = np.array([0.1, 0.2, 0.3, 0.4])
    assert pm.prob_over(pmf, 1.5) == pytest.approx(0.7)
    assert pm.prob_over(pmf, 2.0) == pytest.approx(0.4)   # línea entera: el empate no cuenta como "más de"
    assert pm.prob_over(pmf, 9.5) == pytest.approx(0.0)
    assert pm.prob_over(pmf, -0.5) == pytest.approx(1.0)


def test_quantile_reads_the_cumulative():
    pmf = np.array([0.1, 0.2, 0.3, 0.4])
    assert pm.quantile(pmf, 0.05) == 0
    assert pm.quantile(pmf, 0.5) == 2
    assert pm.quantile(pmf, 0.95) == 3


def test_points_are_threes_twos_and_free_throws_composed():
    size = 40
    threes = pm.poisson_by_node(np.array([2.0]), size)
    twos = pm.poisson_by_node(np.array([4.0]), size)
    free = pm.poisson_by_node(np.array([3.0]), size)
    points = pm.convolve_nodes(pm.convolve_nodes(pm.dilate(threes, 3), pm.dilate(twos, 2)), free)[0]
    k = np.arange(len(points))
    assert points.sum() == pytest.approx(1.0, abs=1e-9)
    assert (points * k).sum() == pytest.approx(3 * 2.0 + 2 * 4.0 + 3.0, abs=1e-6)
    assert (points * k ** 2).sum() - (points * k).sum() ** 2 == pytest.approx(9 * 2.0 + 4 * 4.0 + 3.0, abs=1e-5)
    assert pm.dilate(threes, 3)[0, 1] == 0.0 and pm.dilate(threes, 3)[0, 3] == pytest.approx(threes[0, 1])


def test_support_size_covers_the_tail():
    size = pm.support_size(25.0)
    assert pm.poisson_by_node(np.array([25.0]), size).sum() == pytest.approx(1.0, abs=1e-9)
