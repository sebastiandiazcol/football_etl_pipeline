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


def _two_teams(rng, n=20, rivals=12):
    """`n` partidos: dos filas cada uno (lo que hace el equipo 0 o 1 y lo que hace su rival)."""
    team, rival = np.arange(n) % 2, rng.integers(2, 2 + rivals, n)
    X = np.zeros((2 * n, 1 + 2 * (2 + rivals)))
    X[:, 0] = 1.0
    r, d = np.arange(n), 1 + 2 + rivals
    X[r, 1 + team], X[r, d + rival], X[n + r, 1 + rival], X[n + r, d + team] = 1.0, 1.0, 1.0, 1.0
    return X, rng.negative_binomial(12, 12 / (12 + 13.0), 2 * n).astype(float), np.r_[r, r]


def test_covariance_is_what_resampling_whole_matches_gives():
    """La banda P05–P95 mide lo mismo que en las demás familias: qué pasaría con otros partidos de la misma muestra."""
    rng = np.random.default_rng(4)
    X, y, match = _two_teams(rng)
    w, ridge = 0.5 ** (match / 12.0), np.r_[1e-6, np.full(X.shape[1] - 1, 25.0)]
    fit = CR.fit_counts(X, y, w, ridge, groups=match)
    x = np.zeros((2, X.shape[1]))
    x[0, [0, 1, 1 + 14 + 1]], x[1, [0, 2, 1 + 14]] = 1.0, 1.0                    # equipo 0 contra equipo 1, y al revés
    draws = np.array([CR.fit_counts(X, y, w * np.bincount(rng.integers(0, 20, 20), minlength=20)[match], ridge).log_mean(x)
                      for _ in range(500)])
    assert np.sqrt(np.diag(fit.covariance(x))) == pytest.approx(draws.std(axis=0), rel=0.15)
    assert 0.03 < draws.std(axis=0).min()


def test_rows_of_the_same_match_are_not_independent_evidence():
    """Repetir cada fila dentro del mismo partido no estrecha la banda como si fueran partidos nuevos."""
    X, y, match = _two_teams(np.random.default_rng(4))
    ridge = np.r_[1e-6, np.full(X.shape[1] - 1, 25.0)]
    XX, yy, half = np.vstack([X, X]), np.r_[y, y], np.full(2 * len(y), 0.5)
    once = CR.fit_counts(X, y, np.ones(len(y)), ridge, groups=match).covariance(X[:1])[0, 0]
    assert CR.fit_counts(XX, yy, half, ridge, groups=np.r_[match, match]).covariance(X[:1])[0, 0] == pytest.approx(once, rel=1e-6)
    assert CR.fit_counts(XX, yy, half, ridge).covariance(X[:1])[0, 0] < 0.8 * once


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
