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


def share_spare(expected, spare: float, ceiling: float, weights=None) -> np.ndarray:
    """Reparte `spare` minutos (los de los ausentes) entre los presentes según su margen: minutos × (techo − minutos).
    El que ya juega casi todo el partido recibe poco; el suplente con minutos, más. El total se conserva.
    `weights`: peso extra de cada uno (vacío: todos igual)."""
    e = np.asarray(expected, float)
    room = e * np.clip(float(ceiling) - e, 1.0, None) * (1.0 if weights is None else np.asarray(weights, float))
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


def since_change(index, started=None, absence_games: int = 3, role_games: int = 10, role_recent: int = 5,
                 role_shift: float = 0.6) -> tuple:
    """(cuántos de sus partidos cuentan desde el último cambio, cuál fue el cambio o vacío). La misma regla que el modelo
    de hoy (`sports.dossier._since_change`): una ausencia es que el equipo jugara `absence_games` partidos o más sin él
    entre dos apariciones; un cambio de rol, que con `role_games` partidos o más la parte de titularidades de sus
    últimos `role_recent` difiera en `role_shift` o más de la de todos los anteriores (entonces solo cuentan esos
    últimos). `index`: qué partido del equipo es cada aparición suya, en orden; `started`: 1 si fue titular."""
    index = np.asarray(index)
    games, start, reason = len(index), 0, None
    for i in range(1, games):
        missed = int(index[i] - index[i - 1] - 1)
        if missed >= int(absence_games):
            start, reason = i, f"volvió tras {missed} partidos del equipo sin jugar"
    if started is not None and games >= int(role_games):
        role = np.asarray(started, float)
        if not np.isnan(role).any():
            before, last = role[:-int(role_recent)].mean(), role[-int(role_recent):].mean()
            if abs(last - before) >= float(role_shift) and start < games - int(role_recent):
                start, reason = games - int(role_recent), "cambió de rol (titular o suplente)"
    return games - start, reason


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
