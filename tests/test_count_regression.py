"""Regresión de conteos con freno (`core/count_regression.py`), común a los tres deportes."""
import numpy as np
import pytest
import scipy.sparse as sp

from core import count_regression as CR


def _groups(means, n, seed=1):
    """`n` conteos Poisson por grupo: columna 0 = nivel general, una columna por grupo."""
    rng = np.random.default_rng(seed)
    g = np.repeat(np.arange(len(means)), n)
    X = np.column_stack([np.ones(len(g)), np.eye(len(means))[g]])
    return X, rng.poisson(np.asarray(means, float)[g]).astype(float), g


def test_without_ridge_each_group_gets_its_own_mean():
    X, y, g = _groups([4.0, 12.0], 40)
    fit = CR.fit_counts(X[:, 1:], y, np.ones(len(y)), [1e-9, 1e-9])
    assert np.exp(fit.log_mean(np.eye(2))) == pytest.approx([y[g == 0].mean(), y[g == 1].mean()], rel=1e-6)


def test_ridge_pulls_a_group_with_few_rows_toward_the_general_level():
    y = np.r_[np.full(40, 10.0), [20.0]]
    X = np.column_stack([np.ones(41), np.r_[np.ones(40), 0.0], np.r_[np.zeros(40), 1.0]])
    few = np.exp(CR.fit_counts(X, y, np.ones(41), [1e-6, 15.0, 15.0]).log_mean([[1.0, 0.0, 1.0]]))[0]
    assert 10.0 < few < 17.0


def test_weights_count_as_repeated_rows():
    X, y, _ = _groups([3.0, 9.0], 6)
    ridge = [1e-6, 5.0, 5.0]
    double = CR.fit_counts(np.vstack([X, X]), np.r_[y, y], np.ones(2 * len(y)), ridge)
    assert CR.fit_counts(X, y, np.full(len(y), 2.0), ridge).theta == pytest.approx(double.theta, abs=1e-8)


def test_offset_is_the_exposure():
    """Dos equipos con el mismo ritmo, uno con el doble de minutos: mismo efecto por minuto."""
    y, minutes = np.array([5.0, 10.0, 5.0, 10.0]), np.array([45.0, 90.0, 45.0, 90.0])
    fit = CR.fit_counts(np.ones((4, 1)), y, np.ones(4), [1e-9], offset=np.log(minutes / 90.0))
    assert np.exp(fit.log_mean([[1.0]]))[0] == pytest.approx(10.0)
    assert np.exp(fit.log_mean([[1.0]], offset=np.log(0.5)))[0] == pytest.approx(5.0)


def test_sparse_and_dense_give_the_same_answer():
    X, y, _ = _groups([4.0, 7.0, 12.0], 10)
    ridge = [1e-6, 15.0, 15.0, 15.0]
    dense, sparse = CR.fit_counts(X, y, np.ones(len(y)), ridge), CR.fit_counts(sp.csr_matrix(X), y, np.ones(len(y)), ridge)
    assert sparse.theta == pytest.approx(dense.theta) and sparse.covariance(X[:3]) == pytest.approx(dense.covariance(X[:3]))


def test_covariance_matches_the_explicit_inverse_and_grows_with_dispersion():
    X, y, _ = _groups([4.0, 12.0], 20)
    ridge, w = np.array([1e-6, 15.0, 15.0]), np.linspace(0.3, 1.0, len(y))
    fit = CR.fit_counts(X, y, w, ridge)
    mu = np.exp(X @ fit.theta)
    explicit = X[:2] @ np.linalg.inv((X.T * (w * mu)) @ X + np.diag(ridge)) @ X[:2].T
    assert fit.covariance(X[:2]) == pytest.approx(explicit, rel=1e-6)
    wide = CR.fit_counts(X, y, w, ridge, dispersion=0.1)
    assert wide.theta == pytest.approx(fit.theta)
    assert wide.covariance(X[:2]) == pytest.approx(explicit * (1.0 + 0.1 * np.average(mu, weights=w)), rel=1e-6)


@pytest.mark.parametrize("y, w, ridge", [
    (np.zeros(6), np.ones(6), [1e-6, 1.0]),                      # nada que contar
    (np.arange(6.0), np.zeros(6), [1e-6, 1.0]),                  # sin pesos
    (np.arange(6.0), np.ones(6), [0.0, 0.0]),                    # dos columnas iguales sin freno: no hay solución única
    (np.array([1.0, np.nan, 2, 3, 4, 5]), np.ones(6), [1e-6, 1.0]),
])
def test_impossible_fits_say_so(y, w, ridge):
    with pytest.raises(CR.CountFitError):
        CR.fit_counts(np.ones((6, 2)), y, w, ridge)


def test_condition_number_is_reported():
    X, y, _ = _groups([4.0, 12.0], 20)
    assert 1.0 <= CR.fit_counts(X, y, np.ones(len(y)), [1e-6, 15.0, 15.0]).condition < CR.MAX_CONDITION


def test_ninety_percent_interval_covers_the_truth():
    """Datos simulados con efectos de equipo y dispersión conocidos: la banda 90 % acierta unas 9 de cada 10 veces."""
    rng, hits, total, alpha, ridge = np.random.default_rng(3), 0, 0, 0.08, 15.0
    for _ in range(120):
        teams, n = 20, 40
        att, dfn = rng.normal(0, ridge ** -0.5, teams), rng.normal(0, ridge ** -0.5, teams)
        a = np.r_[np.zeros(n // 2, int), np.ones(n // 2, int)]
        o = rng.integers(2, teams, n)
        X = np.zeros((2 * n, 1 + 2 * teams))
        X[:, 0] = 1.0
        X[np.arange(n), 1 + a], X[np.arange(n), 1 + teams + o] = 1.0, 1.0
        X[np.arange(n, 2 * n), 1 + o], X[np.arange(n, 2 * n), 1 + teams + a] = 1.0, 1.0
        true = np.log(12.0) + X[:, 1:] @ np.r_[att, dfn]
        y = rng.negative_binomial(1 / alpha, 1 / (1 + alpha * np.exp(true))).astype(float)
        fit = CR.fit_counts(X, y, np.ones(2 * n), np.r_[1e-6, np.full(2 * teams, ridge)], dispersion=alpha)
        x = np.zeros((1, 1 + 2 * teams))
        x[0, [0, 1, 1 + teams + 1]] = 1.0                                              # equipo 0 contra equipo 1
        eta, sd = fit.log_mean(x)[0], np.sqrt(fit.covariance(x)[0, 0])
        hits, total = hits + (abs(np.log(12.0) + att[0] + dfn[1] - eta) <= 1.645 * sd), total + 1
    assert 0.83 <= hits / total <= 0.97
