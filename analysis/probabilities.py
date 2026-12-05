# analysis/probabilities.py
"""Funciones base de probabilidad reutilizadas por `analysis.models` y la calculadora manual.

El resto del motor antiguo (lambdas, mercados, Monte Carlo, picks, combinadas) fue reemplazado por
`analysis/models.py`, `analysis/confidence.py` y `analysis/parlays.py`.
"""
from __future__ import annotations

import math


def poisson_pmf(k: int, lam: float) -> float:
    """P(X = k) para Poisson(lam)."""
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return (math.pow(lam, k) * math.exp(-lam)) / math.factorial(k)


def calculate_fair_odd(prob: float, min_odd: float = 1.01, max_odd: float = 100.0) -> float:
    """Cuota justa 1 / P acotada a [min_odd, max_odd]."""
    if prob is None or prob <= 0:
        return max_odd
    return round(min(max(1.0 / prob, min_odd), max_odd), 2)


def dixon_coles_tau(x: int, y: int, lam: float, mu: float, rho: float = -0.10) -> float:
    """Factor de corrección de Dixon y Coles (1997) para los marcadores 0-0, 1-0, 0-1 y 1-1."""
    if x == 0 and y == 0:
        return 1.0 - (lam * mu * rho)
    if x == 0 and y == 1:
        return 1.0 + (mu * rho)
    if x == 1 and y == 0:
        return 1.0 + (lam * rho)
    if x == 1 and y == 1:
        return 1.0 - rho
    return 1.0
