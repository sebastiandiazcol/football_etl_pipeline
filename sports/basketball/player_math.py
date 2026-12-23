# sports/basketball/player_math.py
"""Piezas numéricas del motor de jugadores NBA. Sin datos ni configuración: solo cuentas.

Tres ideas:

1. Minutos esperados = mezcla de lo reciente (cada partido hacia atrás pesa menos) y de toda la ventana.
2. Tasa por minuto encogida: (conteo + k · tasa de la posición) / (minutos + k). Con pocos minutos manda la posición; con
   muchos, el jugador. Es la media de una distribución gamma, que además da el margen de error de la tasa.
3. El conteo, sabidos los minutos, es Poisson. Como los minutos no se saben, se promedian varios escenarios de minutos
   (nodos): esa mezcla es más ancha que una Poisson sola y es la que se compara con la línea de la casa. Puntos y
   combinadas se arman sumando piezas dentro de cada escenario (convolución), así comparten los minutos.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import poisson

TAIL_SIGMAS = 8.0           # la rejilla de conteos llega hasta media + 8 desviaciones + 12: la cola que queda fuera es < 1e-9
TAIL_EXTRA = 12


def recent_mean(values, half_life: float) -> float:
    """Media que pesa más lo último: el partido más reciente pesa 1 y cada `half_life` partidos hacia atrás, la mitad."""
    v = np.asarray(values, float)
    w = 0.5 ** (np.arange(len(v))[::-1] / float(half_life))
    return float((v * w).sum() / w.sum())


def expected_minutes(values, half_life: float, recent_weight: float) -> float:
    """`recent_weight` × media reciente + el resto × media simple de la ventana. `values` va del más viejo al más nuevo."""
    v = np.asarray(values, float)
    return float(recent_weight * recent_mean(v, half_life) + (1.0 - recent_weight) * v.mean())


def shrunk_rate(count: float, exposure: float, prior_rate: float, k: float) -> tuple:
    """Tasa por unidad de exposición encogida hacia `prior_rate` con `k` unidades de peso. Devuelve (tasa, forma, cadencia)
    de la gamma que la describe: tasa = forma / cadencia y su desviación = raíz(forma) / cadencia."""
    shape = float(count) + float(k) * float(prior_rate)
    cadence = float(exposure) + float(k)
    return shape / cadence, shape, cadence


def shrunk_share(made: float, tried: float, prior: float, k: float) -> tuple:
    """Porcentaje de acierto encogido hacia `prior` con `k` intentos de peso. Devuelve (acierto, a, b) de la beta."""
    a = float(made) + float(k) * float(prior)
    b = float(tried) - float(made) + float(k) * (1.0 - float(prior))
    return a / (a + b), a, b


def share_spare(expected, spare: float, ceiling: float) -> np.ndarray:
    """Reparte `spare` minutos (los de los ausentes) entre los presentes según su margen: minutos × (techo − minutos).
    El que ya juega casi todo el partido recibe poco; el suplente con minutos, más. El total se conserva."""
    e = np.asarray(expected, float)
    room = e * np.clip(float(ceiling) - e, 1.0, None)
    if not spare or room.sum() <= 0:
        return e.copy()
    return np.clip(e + float(spare) * room / room.sum(), 0.0, None)        # `spare` negativo: sobran jugadores, se recorta


def support_size(mean: float) -> int:
    """Cuántos conteos (0, 1, 2…) hacen falta para cubrir una Poisson de media `mean` sin perder cola."""
    mean = max(float(mean), 0.0)
    return int(np.ceil(mean + TAIL_SIGMAS * np.sqrt(mean) + TAIL_EXTRA))


def poisson_by_node(means, size: int) -> np.ndarray:
    """Una fila por escenario de minutos: probabilidad de cada conteo 0..size−1 si la media es la de ese escenario."""
    k = np.arange(int(size))
    return poisson.pmf(k[None, :], np.asarray(means, float)[:, None])


def dilate(pmf: np.ndarray, step: int) -> np.ndarray:
    """La misma distribución contada de `step` en `step`: un triple vale 3 puntos, un doble 2."""
    rows, size = pmf.shape
    out = np.zeros((rows, (size - 1) * int(step) + 1))
    out[:, ::int(step)] = pmf
    return out


def convolve_nodes(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Suma de dos conteos independientes DENTRO de cada escenario (fila con fila)."""
    return np.vstack([np.convolve(x, y) for x, y in zip(a, b)])


def prob_over(pmf: np.ndarray, line: float) -> float:
    """Probabilidad de quedar por encima de la línea. Con línea entera, igualarla no cuenta."""
    first = int(np.floor(float(line))) + 1
    if first <= 0:
        return 1.0
    return float(min(max(np.asarray(pmf, float)[first:].sum(), 0.0), 1.0))


def quantile(pmf: np.ndarray, q: float) -> int:
    """Menor conteo cuya probabilidad acumulada llega a `q`."""
    cum = np.cumsum(np.asarray(pmf, float))
    return int(min(np.searchsorted(cum, float(q) - 1e-12), len(cum) - 1))
