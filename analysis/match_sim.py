"""Simulación conjunta de un partido de fútbol: 20.000 vueltas de las que se leen todos los mercados (sección 7).

Cada vuelta es un partido posible completo: goles de cada equipo en cada mitad y, cuando se piden, remates, tiros a puerta,
córners, faltas y tarjetas de cada equipo en cada mitad, y lo que hace cada jugador. En cada vuelta las cuentas cuadran
(partido = 1T + 2T, total = local + visitante, los tiros a puerta nunca pasan de los remates, los jugadores suman su equipo),
así que dos mercados leídos de las mismas vueltas no se pueden contradecir.

La simulación NO estima nada: recibe lo que ya calculan los motores vivos (la tabla de goles publicada, la media y la
dispersión de cada conteo, las tasas de los jugadores) y solo añade cómo se mueven juntas las cosas, con los números medidos
en `config/sports/football_sim.toml`.

Cómo se reparte el azar para que el número casi no dependa de la semilla:
  - cada variable se sortea por turnos (`stratified_draw`): las vueltas se ordenan por una clave al azar y a cada valor posible
    le toca su parte exacta de vueltas (con un único desplazamiento al azar para no sesgar los grupos pequeños). Los goles del
    partido salen así de la tabla publicada: cada mercado de goles queda a unas centésimas de punto de la tabla;
  - lo que depende de otra cosa se sortea dentro de cada grupo de vueltas que comparten esa cosa (los goles del visitante dentro
    de cada valor de los del local, el 1T dentro de cada marcador final): cada grupo recibe su parte exacta.

Reproducible: todo el azar sale de enteros crudos de PCG64 con semilla (partido, uso). Las claves solo se usan para ORDENAR
vueltas, así que un cambio en el último decimal de una función matemática entre dos máquinas no cambia ninguna vuelta.
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.special import ndtri

RUNS = 20_000
HOME, AWAY = 0, 1
FIRST, SECOND = 0, 1
PERIODS = {"ft": None, "ht": FIRST, "2h": SECOND}
PERIOD_SUFFIX = {"": "ft", "_ht": "ht", "_2h": "2h"}
_SEED_MASK = (1 << 63) - 1


# ----------------------------------------------------------------------------- azar reproducible

class Stream:
    """Serie de números al azar de un uso concreto de un partido. Misma (semilla, uso) = mismos números en cualquier máquina:
    son los enteros crudos de PCG64 (numpy garantiza esa serie; no garantiza la de sus distribuciones entre versiones)."""

    def __init__(self, seed: int, use: str):
        entropy = [int(seed) & _SEED_MASK, zlib.crc32(use.encode("utf-8"))]
        self._bits = np.random.PCG64(np.random.SeedSequence(entropy))

    def uniform(self, n: int) -> np.ndarray:
        """n números en (0, 1), nunca 0 ni 1: 52 bits del entero más medio paso."""
        raw = self._bits.random_raw(int(n))
        return ((raw >> np.uint64(12)).astype(np.float64) + 0.5) * 2.0 ** -52

    def normal(self, n: int) -> np.ndarray:
        return ndtri(self.uniform(n))


def stratified_draw(groups: np.ndarray, cdf: np.ndarray, key: np.ndarray, shift: np.ndarray) -> np.ndarray:
    """Sorteo por turnos. Dentro de cada grupo las vueltas se ordenan por `key` y la que queda en el puesto r de n recibe el
    valor que corresponde a la posición (r + desplazamiento del grupo) / n de la acumulada del grupo (`cdf[grupo]`).

    Cada valor recibe así su parte exacta de las vueltas del grupo (redondeada arriba o abajo, nunca más de una vuelta de
    diferencia en ninguna suma acumulada) y, como el desplazamiento es al azar, tampoco hay sesgo cuando el grupo es pequeño.
    A mayor clave, mayor valor: así la clave lleva la dependencia con las demás variables.
    """
    groups = np.asarray(groups, dtype=np.int64)
    cdf = np.atleast_2d(np.asarray(cdf, dtype=np.float64))
    n = len(groups)
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    order = np.lexsort((np.arange(n), key, groups))            # por grupo, luego por clave; el empate lo rompe el índice
    g = groups[order]
    size = np.bincount(groups, minlength=cdf.shape[0])
    start = np.cumsum(size) - size
    position = (np.arange(n) - start[g] + np.asarray(shift, dtype=np.float64)[g]) / size[g]
    value = (cdf[g] <= position[:, None]).sum(axis=1)
    out = np.empty(n, dtype=np.int64)
    out[order] = np.minimum(value, cdf.shape[1] - 1)
    return out


def _cdf(pmf: np.ndarray) -> np.ndarray:
    """Acumulada por filas de una tabla de probabilidades; una fila sin masa queda en su primer valor."""
    pmf = np.atleast_2d(np.clip(np.asarray(pmf, dtype=np.float64), 0.0, None))
    total = pmf.sum(axis=1, keepdims=True)
    safe = np.where(total > 0, total, 1.0)
    out = np.cumsum(pmf / safe, axis=1)
    out[total[:, 0] <= 0] = 1.0
    out[:, -1] = 1.0
    return out


def binomial_table(size: int, share: float) -> np.ndarray:
    """Fila n = reparto de n sucesos: cuántos caen en el 1T si cada uno cae con probabilidad `share` (columnas 0..size)."""
    share = float(np.clip(share, 0.0, 1.0))
    table = np.zeros((size + 1, size + 1))
    table[0, 0] = 1.0
    for n in range(1, size + 1):
        table[n, 1:n + 1] = table[n - 1, :n] * share
        table[n, :n] += table[n - 1, :n] * (1.0 - share)
    return table


def exact_goal_split(goal_table: np.ndarray, first_half: Tuple[float, float]) -> np.ndarray:
    """La cuenta exacta que la simulación reproduce para los goles: probabilidad de [local 1T, visitante 1T, local 2T,
    visitante 2T] cuando el partido sale de la tabla y cada gol cae en el 1T con la parte de su equipo."""
    mat = np.asarray(goal_table, dtype=np.float64)
    size = mat.shape[0] - 1
    home, away = binomial_table(size, first_half[HOME]), binomial_table(size, first_half[AWAY])
    out = np.zeros((size + 1,) * 4)
    for h in range(size + 1):
        for a in range(size + 1):
            a1 = np.arange(a + 1)
            for h1 in range(h + 1):
                out[h1, a1, h - h1, a - a1] += mat[h, a] * home[h, h1] * away[a, a1]
    return out


# ----------------------------------------------------------------------------- entradas

@dataclass
class MatchInputs:
    """Lo que la simulación recibe de los motores vivos. Nada de esto se estima aquí."""

    goal_table: np.ndarray                                  # tabla publicada del partido: [goles local, goles visitante]
    goal_first_half: Tuple[float, float] = (0.44, 0.44)     # parte de los goles de cada equipo que cae en el 1T
    seed: int = 0                                           # el partido: misma semilla y mismas entradas = mismas vueltas


# ----------------------------------------------------------------------------- vueltas y lectores

@dataclass
class Runs:
    """Las vueltas de un partido. `goals[vuelta, equipo, mitad]` (equipo 0 = local, mitad 0 = 1T)."""

    goals: np.ndarray
    counts: Dict[str, np.ndarray] = field(default_factory=dict)
    seed: int = 0

    @property
    def n(self) -> int:
        return int(self.goals.shape[0])

    # -- lectura de un mercado: (se cumple, cuenta) por vuelta; `cuenta` es falso donde la apuesta sería nula
    def mask(self, market_key: str) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        parts = str(market_key).split(".")
        try:
            if parts[0] in PERIODS:
                return self._goal_mask(parts[0], parts[1], parts[2:])
            if parts[0] == "htft":
                return self._htft_mask(parts[1], ".".join(parts[2:]))
        except (IndexError, ValueError, KeyError):
            return None
        return None

    def prob(self, market_key: str) -> Optional[float]:
        """Probabilidad del mercado en las vueltas (None si la clave no se puede leer de ellas). Donde hay resultado nulo
        (empate en «empate anula», hándicap de línea entera) es la probabilidad entre las vueltas que cuentan, como hoy."""
        got = self.mask(market_key)
        if got is None:
            return None
        hit, live = got
        alive = int(live.sum())
        return float((hit & live).sum() / alive) if alive else None

    def joint(self, market_keys: Sequence[str]) -> Optional[float]:
        """Probabilidad de que se cumplan todas a la vez, leída de las mismas vueltas (no se multiplica nada)."""
        hit, live = np.ones(self.n, dtype=bool), np.ones(self.n, dtype=bool)
        for key in market_keys:
            got = self.mask(key)
            if got is None:
                return None
            hit, live = hit & got[0], live & got[1]
        alive = int(live.sum())
        return float((hit & live).sum() / alive) if alive else None

    # -- goles
    def _score(self, period: str) -> Tuple[np.ndarray, np.ndarray]:
        half = PERIODS[period]
        g = self.goals.sum(axis=2) if half is None else self.goals[:, :, half]
        return g[:, HOME], g[:, AWAY]

    def _goal_mask(self, period: str, market: str, rest: List[str]) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        h, a = self._score(period)
        every = np.ones(self.n, dtype=bool)
        side = rest[-1]
        if market == "1x2":
            return {"1": h > a, "X": h == a, "2": h < a}[side], every
        if market == "dc":
            return {"1X": h >= a, "12": h != a, "X2": h <= a}[side], every
        if market == "dnb":
            return {"1": h > a, "2": h < a}[side], h != a
        if market == "btts":
            both = (h > 0) & (a > 0)
            return (both if side == "yes" else ~both), every
        if market == "clean_sheet":
            return {"home": a == 0, "away": h == 0}[side], every
        if market == "win_to_nil":
            return {"home": (h > 0) & (a == 0), "away": (a > 0) & (h == 0)}[side], every
        if market not in ("ou", "home_totals", "away_totals", "ah", "h3w"):
            return None
        line = float(".".join(rest[:-1]))
        if market in ("ou", "home_totals", "away_totals"):
            value = {"ou": h + a, "home_totals": h, "away_totals": a}[market]
            return {"over": value > line, "under": value < line}[side], value != line
        adjusted = (h - a) + line                               # línea desde el local: cubre si local + línea > visitante
        if market == "ah":
            return {"home": adjusted > 0, "away": adjusted < 0}[side], adjusted != 0
        return {"1": adjusted > 0, "X": adjusted == 0, "2": adjusted < 0}[side], every

    def _htft_mask(self, market: str, side: str) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        every = np.ones(self.n, dtype=bool)
        h1, a1 = self._score("ht")
        h2, a2 = self._score("2h")
        if market == "ht_ft":
            half, final = side.split("/")
            hf, af = h1 + h2, a1 + a2
            sign = {"1": lambda x, y: x > y, "X": lambda x, y: x == y, "2": lambda x, y: x < y}
            return sign[half](h1, a1) & sign[final](hf, af), every
        if market == "both_halves":
            return {"home": (h1 > a1) & (h2 > a2), "away": (h1 < a1) & (h2 < a2)}[side], every
        if market == "goal_both_halves":
            both = (h1 + a1 > 0) & (h2 + a2 > 0)
            return {"yes": both, "no": ~both}[side], every
        return None


# ----------------------------------------------------------------------------- generador

def _simulate_goals(inputs: MatchInputs, n: int) -> np.ndarray:
    seed = inputs.seed
    mat = np.clip(np.asarray(inputs.goal_table, dtype=np.float64), 0.0, None)
    size = mat.shape[0]
    whole = np.zeros(n, dtype=np.int64)
    key = {name: Stream(seed, f"clave.goles.{name}").normal(n) for name in ("local", "visitante", "local.1T", "visitante.1T")}
    # partido: el local por su columna de la tabla, el visitante dentro de cada valor del local => cada marcador, su parte
    home = stratified_draw(whole, _cdf(mat.sum(axis=1)), key["local"], Stream(seed, "turno.goles.local").uniform(1))
    away = stratified_draw(home, _cdf(mat), key["visitante"], Stream(seed, "turno.goles.visitante").uniform(size))
    # mitades: cada gol cae en el 1T con la parte de su equipo, dentro de cada marcador final
    split_home, split_away = binomial_table(size - 1, inputs.goal_first_half[HOME]), binomial_table(size - 1, inputs.goal_first_half[AWAY])
    cell = home * size + away
    home_1 = stratified_draw(cell, _cdf(split_home[np.arange(size * size) // size]), key["local.1T"],
                             Stream(seed, "turno.goles.local.1T").uniform(size * size))
    group = cell * size + home_1
    away_1 = stratified_draw(group, _cdf(split_away[(np.arange(size ** 3) // size) % size]), key["visitante.1T"],
                             Stream(seed, "turno.goles.visitante.1T").uniform(size ** 3))
    goals = np.empty((n, 2, 2), dtype=np.int16)
    goals[:, HOME, FIRST], goals[:, HOME, SECOND] = home_1, home - home_1
    goals[:, AWAY, FIRST], goals[:, AWAY, SECOND] = away_1, away - away_1
    return goals


def simulate(inputs: MatchInputs, runs: int = RUNS) -> Runs:
    """Las vueltas del partido. Mismas entradas y misma semilla = mismas vueltas."""
    return Runs(goals=_simulate_goals(inputs, int(runs)), seed=int(inputs.seed))


# ----------------------------------------------------------------------------- entradas desde el análisis de hoy

def inputs_from_analysis(aux: dict, seed: int) -> MatchInputs:
    """Las entradas de la simulación tomadas de `aux` de `confidence.compute_all_markets` (lo que hoy ya se publica)."""
    full, first = aux["lambdas"]["ft"]["mezcla"], aux["lambdas"]["ht"]["mezcla"]
    share = tuple(float(first[k] / full[k]) if full[k] > 0 else 0.5 for k in ("lam_home", "lam_away"))
    return MatchInputs(goal_table=np.asarray(aux["mats"]["ft"], dtype=np.float64), goal_first_half=share, seed=int(seed))
