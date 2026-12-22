# core/count_regression.py
"""Regresión de conteos con freno (ridge), común a fútbol, NBA y NHL.

    log(mu) = log(exposición) + X · theta,   varianza = mu + dispersión · mu²

Mínimos cuadrados ponderados iterados: en cada vuelta se resuelve (Xᵀ W X + L) · theta = Xᵀ W z, con W = peso × mu y
z = X · theta + (y − mu) / mu. La matriz es dispersa y el sistema se resuelve por Cholesky; nada se invierte. El freno L (uno
por columna) acerca a 0 los efectos con pocos datos: es la misma cuenta que suponerles una distribución normal alrededor
del promedio. El número de condición se revisa: si la solución no es fiable, `CountFitError`, y quien llama usa otro modelo.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp
from scipy.linalg import LinAlgError, cho_solve, cholesky

MAX_CONDITION = 1e10
MAX_ITERATIONS = 50
TOLERANCE = 1e-9
LOG_LIMIT = 9.0             # |log(mu)| máximo durante las vueltas: evita desbordes si un paso se pasa de largo


class CountFitError(ValueError):
    """La regresión no tiene una solución fiable con estos datos."""


@dataclass(frozen=True)
class CountFit:
    theta: np.ndarray
    factor: np.ndarray      # triangular inferior de Xᵀ W X + L
    scale: float            # varianza de los conteos frente a la de Poisson: 1 + dispersión · media
    condition: float

    def log_mean(self, X, offset=0.0) -> np.ndarray:
        return np.asarray(_matrix(X) @ self.theta).ravel() + offset

    def covariance(self, X) -> np.ndarray:
        """Covarianza de `log_mean(X)`: cuánto puede moverse por lo limitado de los datos."""
        A = _matrix(X).toarray()
        return self.scale * A @ cho_solve((self.factor, True), A.T)


def _matrix(X) -> sp.csr_matrix:
    return sp.csr_matrix(X, dtype=float)


def fit_counts(X, y, weights, ridge, offset=None, dispersion: float = 0.0) -> CountFit:
    """Ajusta los conteos `y`. `ridge`: freno de cada columna; `offset`: log(exposición) de cada fila."""
    A, y, w, L = _matrix(X), np.asarray(y, float), np.asarray(weights, float), np.asarray(ridge, float)
    offset = np.zeros(len(y)) if offset is None else np.asarray(offset, float)
    if not np.isfinite(y).all() or not np.isfinite(w).all() or not np.isfinite(offset).all():
        raise CountFitError("hay datos sin valor")
    exposure = float(w @ np.exp(offset))
    if w.sum() <= 0 or w @ y <= 0:
        raise CountFitError("no hay nada que contar")
    level, theta = np.log(w @ y / exposure), np.zeros(A.shape[1])
    eta = np.full(len(y), level) + offset                              # primera vuelta: el promedio general
    for _ in range(MAX_ITERATIONS):
        mu = np.exp(np.clip(eta, -LOG_LIMIT, LOG_LIMIT))
        W = w * mu
        H = (A.T @ A.multiply(W[:, None])).toarray() + np.diag(L)
        try:
            factor = cholesky(H, lower=True)
        except LinAlgError:
            raise CountFitError("matriz singular") from None
        new = cho_solve((factor, True), A.T @ (W * (eta - offset + (y - mu) / mu)))
        step, theta = float(np.abs(new - theta).max()), new
        eta = A @ theta + offset
        if step < TOLERANCE:
            break
    else:
        raise CountFitError("sin converger")
    condition = float(np.linalg.cond(H))
    if not condition < MAX_CONDITION:
        raise CountFitError(f"matriz mal condicionada ({condition:.0e})")
    return CountFit(theta, factor, 1.0 + max(float(dispersion), 0.0) * float(np.average(np.exp(eta), weights=w)), condition)
