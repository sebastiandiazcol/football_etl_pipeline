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

import tomllib
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.special import betaln, gammaln, ndtr, ndtri

CONFIG = Path(__file__).resolve().parents[1] / "config" / "sports" / "football_sim.toml"
RUNS = 20_000
HOME, AWAY = 0, 1
FIRST, SECOND = 0, 1
SIDE = ("local", "visitante")
PERIODS = {"ft": None, "ht": FIRST, "2h": SECOND}
COUNT_ORDER = ("shots", "corners", "fouls", "cards", "sot")    # orden fijo de sorteo: añadir una familia no cambia las anteriores
DEFAULT_FIRST_HALF = 0.455
READ_FROM_RUNS = ("shots", "sot", "corners")     # familias de la regresión cuyo total, «quién más» y mitades se leen de las vueltas
FORMULA_MOST = ("shots",)                        # «quién remata más» en el partido completo: medido peor en no vistos, sigue con su fórmula
HT_FT_CODES = ("1/1", "1/X", "1/2", "X/1", "X/X", "X/2", "2/1", "2/X", "2/2")      # el orden de `models.HT_FT_KEYS`
_SEED_MASK = (1 << 63) - 1
_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(24)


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
    order = np.lexsort((key, groups))                          # por grupo, luego por clave; el empate conserva el orden de llegada
    g = groups[order]
    size = np.bincount(groups, minlength=cdf.shape[0])
    start = np.cumsum(size) - size
    position = (np.arange(n) - start[g] + np.asarray(shift, dtype=np.float64)[g]) / size[g]
    # valor = cuántos escalones de la acumulada del grupo quedan en o por debajo de la posición; se busca de una vez en todas las
    # filas puestas en fila (la fila g ocupa el tramo [g, g + 1])
    stairs = (np.minimum(cdf, 1.0) + np.arange(cdf.shape[0])[:, None]).ravel()
    value = np.searchsorted(stairs, position + g, side="right") - g * cdf.shape[1]
    out = np.empty(n, dtype=np.int64)
    out[order] = np.clip(value, 0, cdf.shape[1] - 1)
    return out


def balanced_shifts(groups: np.ndarray, cdf: np.ndarray, start: np.ndarray, candidates: int = 8) -> np.ndarray:
    """Desplazamiento de cada grupo para `stratified_draw`, elegido para que la columna total (todos los grupos juntos) quede
    casi exacta. Dentro de un grupo cualquier desplazamiento reparte bien (a menos de una vuelta); lo que cambia es hacia
    dónde redondea. Aquí cada grupo prueba unos pocos desplazamientos (a partir del suyo al azar) y se queda con el que mejor
    compensa el redondeo acumulado por los grupos anteriores."""
    groups = np.asarray(groups, dtype=np.int64)
    cdf = np.atleast_2d(np.asarray(cdf, dtype=np.float64))
    size = np.bincount(groups, minlength=cdf.shape[0])
    shift = np.array(np.broadcast_to(np.asarray(start, dtype=np.float64), (cdf.shape[0],)))
    error = np.zeros(cdf.shape[1])
    steps = np.arange(candidates) / candidates
    for g in np.flatnonzero(size):
        target = size[g] * np.minimum(cdf[g], 1.0)
        tried = (shift[g] + steps) % 1.0
        after = error[None, :] + np.clip(np.ceil(target[None, :] - tried[:, None]), 0, size[g]) - target[None, :]
        best = int(np.argmin((after * after).sum(axis=1)))
        shift[g], error = tried[best], after[best]
    return shift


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


def thinning_table(size: int, share: float, spread: float = 0.0) -> np.ndarray:
    """Fila n = cuántos de n sucesos caen en la parte (1T, a puerta…) cuando la parte media es `share`.

    `spread` = 0: cada suceso cae por su cuenta (binomial). `spread` > 0: la parte cambia de un partido a otro
    (beta-binomial); `spread` es la correlación entre dos sucesos del mismo partido y la varianza crece en 1 + (n − 1) × spread.
    """
    if spread <= 0:
        return binomial_table(size, share)
    share = float(np.clip(share, 1e-9, 1 - 1e-9))
    a, b = share * (1 - spread) / spread, (1 - share) * (1 - spread) / spread
    n, k = np.meshgrid(np.arange(size + 1), np.arange(size + 1), indexing="ij")
    inside = k <= n
    kk, rest = np.where(inside, k, 0), np.where(inside, n - k, 0)
    log_p = gammaln(n + 1) - gammaln(kk + 1) - gammaln(rest + 1) + betaln(kk + a, rest + b) - betaln(a, b)
    return np.where(inside, np.exp(log_p), 0.0)


def fit_conditional(kernel: np.ndarray, row_mass: np.ndarray, target: np.ndarray, iterations: int = 400) -> Tuple[np.ndarray, float]:
    """Tabla de «columna dada la fila» que respeta dos columnas ya publicadas.

    `kernel[fila, columna]` dice cómo depende una cosa de la otra (los ceros marcan lo imposible); `row_mass` es la
    probabilidad publicada de cada fila y `target` la de cada columna. Se reescala por turnos (ajuste proporcional
    iterado) hasta que las filas, pesadas por `row_mass`, sumen `target`. Devuelve la tabla (cada fila suma 1) y el error
    que quedó en la columna más alejada: si no es casi cero, las dos columnas publicadas no caben juntas en ese soporte.
    """
    kernel = np.clip(np.asarray(kernel, dtype=np.float64), 0.0, None)
    row_mass, target = np.asarray(row_mass, dtype=np.float64), np.asarray(target, dtype=np.float64)
    base = kernel.sum(axis=1, keepdims=True)
    joint = np.where(base > 0, kernel / np.where(base > 0, base, 1.0), 0.0) * row_mass[:, None]
    for _ in range(iterations):
        col = joint.sum(axis=0)
        joint = joint * np.where(col > 0, target / np.where(col > 0, col, 1.0), 0.0)[None, :]
        row = joint.sum(axis=1)
        joint = joint * np.where(row > 0, row_mass / np.where(row > 0, row, 1.0), 0.0)[:, None]
        if np.abs(joint.sum(axis=0) - target).max() < 1e-13:
            break
    error = float(np.abs(joint.sum(axis=0) - target).max())
    row = joint.sum(axis=1, keepdims=True)
    table = np.where(row > 0, joint / np.where(row > 0, row, 1.0), np.where(base > 0, kernel / np.where(base > 0, base, 1.0), 0.0))
    empty = table.sum(axis=1) <= 0
    table[empty, 0] = 1.0
    return table, error


def pair_table(home: np.ndarray, away: np.ndarray, correlation: float) -> np.ndarray:
    """Tabla conjunta [local, visitante] de un conteo con las dos columnas publicadas y la correlación medida entre los equipos.

    Cada conteo es su columna publicada leída sobre una clave normal; las dos claves tienen esa correlación (cópula normal).
    Con correlación 0 es el producto de las dos columnas, que es lo que hoy supone «quién más»."""
    home, away = (np.asarray(x, dtype=np.float64) / np.sum(x) for x in (home, away))
    if abs(correlation) < 1e-12:
        return np.outer(home, away)
    a = ndtri(np.clip(np.cumsum(home)[:-1], 1e-15, 1 - 1e-15))               # umbrales de la clave del local
    b = ndtri(np.clip(np.cumsum(away)[:-1], 1e-15, 1 - 1e-15))
    t = correlation * (_NODES + 1) / 2                                         # P(las dos claves bajo sus umbrales), fórmula de Plackett
    aa, bb = a[:, None, None], b[None, :, None]
    dens = np.exp(-(aa ** 2 - 2 * t * aa * bb + bb ** 2) / (2 * (1 - t ** 2))) / (2 * np.pi * np.sqrt(1 - t ** 2))
    below = np.outer(ndtr(a), ndtr(b)) + (dens * (_WEIGHTS * correlation / 2)).sum(axis=2)
    grid = np.zeros((len(home) + 1, len(away) + 1))
    grid[1:-1, 1:-1] = below
    grid[-1, 1:], grid[1:, -1] = np.cumsum(away), np.cumsum(home)
    table = np.clip(np.diff(np.diff(grid, axis=0), axis=1), 0.0, None)
    return table / table.sum()


def _drawn_without_return(total: np.ndarray, marked: np.ndarray, taken: np.ndarray) -> np.ndarray:
    """Fila i: de `total[i]` remates, `marked[i]` fueron a puerta; si `taken[i]` de ellos cayeron en el 1T, cuántos de los que
    fueron a puerta cayeron en el 1T (todos los remates con la misma probabilidad: hipergeométrica). Columnas 0..máximo."""
    x = np.arange(int(marked.max(initial=0)) + 1)[None, :]
    n, k, m = total[:, None], marked[:, None], taken[:, None]
    ok = (x <= k) & (m - x >= 0) & (m - x <= n - k)
    xs, rest = np.where(ok, x, 0), np.where(ok, m - x, 0)

    def choose(top, bottom):
        return gammaln(top + 1) - gammaln(bottom + 1) - gammaln(top - bottom + 1)

    return np.where(ok, np.exp(choose(k, xs) + choose(n - k, rest) - choose(n, m)), 0.0)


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


def goal_law(goal_table: np.ndarray, first_half: Tuple[float, float]) -> "Runs":
    """La cuenta exacta de los goles como si fueran vueltas: una por cada reparto posible [local 1T, visitante 1T, local 2T,
    visitante 2T], con su probabilidad como peso. Los lectores dan sobre ella lo mismo que darían infinitas vueltas, así que
    las filas de goles por mitad se publican de aquí, sin ruido de sorteo y con los mismos números en cualquier máquina."""
    exact = exact_goal_split(goal_table, first_half)
    cells = np.argwhere(exact > 0)
    goals = np.stack([cells[:, [0, 2]], cells[:, [1, 3]]], axis=1).astype(np.int16)        # [casilla, equipo, mitad]
    return Runs(goals=goals, weights=exact[exact > 0], top=int(exact.shape[0] - 1))


# ----------------------------------------------------------------------------- entradas

@dataclass
class CountInputs:
    """Un conteo de equipo tal como lo publica hoy el motor vivo: la columna de probabilidades del partido de cada equipo
    (0, 1, 2…) y la parte que cae en el 1T."""

    home: np.ndarray
    away: np.ndarray
    first_half: Tuple[float, float] = (DEFAULT_FIRST_HALF, DEFAULT_FIRST_HALF)


@dataclass
class MatchInputs:
    """Lo que la simulación recibe de los motores vivos. Nada de esto se estima aquí."""

    goal_table: np.ndarray                                  # tabla publicada del partido: [goles local, goles visitante]
    goal_first_half: Tuple[float, float] = (0.44, 0.44)     # parte de los goles de cada equipo que cae en el 1T
    counts: Dict[str, CountInputs] = field(default_factory=dict)   # shots, sot, corners, fouls, cards
    seed: int = 0                                           # el partido: misma semilla y mismas entradas = mismas vueltas


@dataclass
class Dependence:
    """Cómo se mueven juntas las cosas dentro de un partido. Vacío = todo independiente. Lo medido está en `CONFIG`."""

    between_teams: Dict[str, float] = field(default_factory=dict)            # misma familia, los dos equipos
    same_team: Dict[str, float] = field(default_factory=dict)                # "familia~familia", mismo equipo
    rival_teams: Dict[str, float] = field(default_factory=dict)              # "familia~familia", un equipo con el rival
    with_own_goals: Dict[str, float] = field(default_factory=dict)           # goles de un equipo con su conteo
    on_target_spread: float = 0.0                                            # a puerta dados los remates: 0 = binomial
    first_half_spread: Dict[str, float] = field(default_factory=dict)        # parte del 1T: 0 = cada suceso por su cuenta
    first_half_between_teams: Dict[str, float] = field(default_factory=dict)

    @classmethod
    def from_file(cls, path: Path = CONFIG) -> "Dependence":
        with open(path, "rb") as fh:
            raw = tomllib.load(fh)
        return cls(between_teams=dict(raw.get("between_teams", {})), same_team=dict(raw.get("same_team", {})),
                   rival_teams=dict(raw.get("rival_teams", {})), with_own_goals=dict(raw.get("with_own_goals", {})),
                   on_target_spread=float(raw.get("on_target", {}).get("spread", 0.0)),
                   first_half_spread=dict(raw.get("first_half_spread", {})),
                   first_half_between_teams=dict(raw.get("first_half_between_teams", {})))

    def key_correlation(self, one: Tuple[str, int], other: Tuple[str, int]) -> float:
        """Correlación entre las claves de dos conteos del partido completo; cada uno es (familia, equipo)."""
        (f1, s1), (f2, s2) = one, other
        if f1 == f2:
            return float(self.between_teams.get(f1, 0.0)) if s1 != s2 else 1.0
        if "goals" in (f1, f2):
            return float(self.with_own_goals.get(f2 if f1 == "goals" else f1, 0.0)) if s1 == s2 else 0.0
        table = self.same_team if s1 == s2 else self.rival_teams
        return float(table.get(f"{f1}~{f2}", table.get(f"{f2}~{f1}", 0.0)))


@lru_cache(maxsize=1)
def default_dependence() -> Dependence:
    return Dependence.from_file()


# ----------------------------------------------------------------------------- vueltas y lectores

@dataclass
class Runs:
    """Las vueltas de un partido. `goals[vuelta, equipo, mitad]` y `counts[familia][vuelta, equipo, mitad]`
    (equipo 0 = local, mitad 0 = 1T; el partido completo es la suma de las dos mitades)."""

    goals: np.ndarray
    counts: Dict[str, np.ndarray] = field(default_factory=dict)
    seed: int = 0
    notes: List[str] = field(default_factory=list)          # avisos: entradas que no cabían juntas
    weights: Optional[np.ndarray] = None                    # None = cada vuelta cuenta igual; `goal_law` trae el peso de cada casilla
    top: int = 10                                           # goles de un equipo hasta donde llega la tabla publicada
    _views: dict = field(default_factory=dict, repr=False)

    @property
    def n(self) -> int:
        return int(self.goals.shape[0])

    def _mass(self, which: np.ndarray) -> float:
        return float(which.sum()) if self.weights is None else float(self.weights[which].sum())

    def _pair(self, family: str, period: str) -> Tuple[np.ndarray, np.ndarray]:
        """(local, visitante) de una familia en un periodo; se calcula una vez."""
        if (family, period) not in self._views:
            data, half = (self.goals if family == "goals" else self.counts[family]), PERIODS[period]
            v = data.sum(axis=2, dtype=np.int64) if half is None else data[:, :, half].astype(np.int64)
            self._views[(family, period)] = (v[:, HOME], v[:, AWAY])
        return self._views[(family, period)]

    # -- lectura de un mercado: (se cumple, cuenta) por vuelta; `cuenta` es falso donde la apuesta sería nula
    def mask(self, market_key: str) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        parts = str(market_key).split(".")
        try:
            if parts[0] in PERIODS:
                return self._goal_mask(parts[0], parts[1], parts[2:])
            if parts[0] == "htft":
                return self._htft_mask(parts[1], ".".join(parts[2:]))
            if parts[0] == "count":
                return self._count_mask(parts[1], parts[2:])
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
        alive = self._mass(live)
        return self._mass(hit & live) / alive if alive > 0 else None

    def joint(self, market_keys: Sequence[str]) -> Optional[float]:
        """Probabilidad de que se cumplan todas a la vez, leída de las mismas vueltas (no se multiplica nada)."""
        hit, live = np.ones(self.n, dtype=bool), np.ones(self.n, dtype=bool)
        for key in market_keys:
            got = self.mask(key)
            if got is None:
                return None
            hit, live = hit & got[0], live & got[1]
        alive = self._mass(live)
        return self._mass(hit & live) / alive if alive > 0 else None

    def goal_table(self, period: str) -> np.ndarray:
        """Tabla de marcadores (local × visitante) de un periodo, con la forma de la tabla publicada."""
        home, away = self._pair("goals", period)
        size = self.top + 1
        out = np.bincount(home * size + away, weights=self.weights, minlength=size * size).astype(np.float64).reshape(size, size)
        return out / out.sum()

    def ht_ft(self) -> dict:
        """Descanso/final y los mercados de las dos mitades, con las claves de `models.ht_ft_joint`."""
        return {"ht_ft": {code: self.prob(f"htft.ht_ft.{code}") for code in HT_FT_CODES},
                "home_wins_both_halves": self.prob("htft.both_halves.home"), "away_wins_both_halves": self.prob("htft.both_halves.away"),
                "goal_in_both_halves": self.prob("htft.goal_both_halves.yes"), "ft_matrix": self.goal_table("ft")}

    # -- goles
    def _goal_mask(self, period: str, market: str, rest: List[str]) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        h, a = self._pair("goals", period)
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
            return {"yes": both, "no": ~both}[side], every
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
        (h1, a1), (h2, a2) = self._pair("goals", "ht"), self._pair("goals", "2h")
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

    # -- conteos de equipo: count.<familia>_<total|home|away|1x2|ah>[_ht|_2h].<línea>.<lado>
    def _count_mask(self, scope: str, rest: List[str]) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        period = "ft"
        for suffix, name in (("_ht", "ht"), ("_2h", "2h")):
            if scope.endswith(suffix):
                scope, period = scope[: -len(suffix)], name
        family, _, kind = scope.partition("_")
        if family not in self.counts:
            return None
        h, a = self._pair(family, period)
        every = np.ones(self.n, dtype=bool)
        side = rest[-1]
        if kind == "1x2":
            return {"1": h > a, "X": h == a, "2": h < a}[side], every
        line = float(".".join(rest[:-1]))
        if kind in ("total", "home", "away"):
            value = {"total": h + a, "home": h, "away": a}[kind]
            return {"over": value > line, "under": value < line}[side], value != line
        if kind == "ah":                                        # hándicap de conteos, línea desde el local
            adjusted = (h - a) + line
            return {"home": adjusted > 0, "away": adjusted < 0}[side], adjusted != 0
        return None


# ----------------------------------------------------------------------------- generador

def _cholesky(corr: np.ndarray) -> np.ndarray:
    """Raíz de la matriz de correlaciones; si los números medidos no caben juntos, se acercan todos a cero hasta que quepan."""
    off = corr - np.eye(len(corr))
    for _ in range(80):
        try:
            return np.linalg.cholesky(np.eye(len(corr)) + off)
        except np.linalg.LinAlgError:
            off = off * 0.95
    return np.eye(len(corr))


def _full_match_keys(seed: int, n: int, families: Sequence[str], dep: Dependence) -> Dict[Tuple[str, int], np.ndarray]:
    """Una clave normal por (familia, equipo) del partido completo, con las correlaciones medidas entre ellas."""
    names = [("goals", HOME), ("goals", AWAY)] + [(f, side) for f in families for side in (HOME, AWAY)]
    corr = np.eye(len(names))
    for i, one in enumerate(names):
        for j in range(i):
            corr[i, j] = corr[j, i] = dep.key_correlation(one, names[j])
    chol = _cholesky(corr)
    base = [Stream(seed, f"clave.{'goles' if f == 'goals' else f}.{SIDE[side]}").normal(n) for f, side in names]
    keys = {}
    for i, name in enumerate(names):
        z = np.zeros(n)
        for k in range(i + 1):
            if chol[i, k] != 0.0:
                z = z + chol[i, k] * base[k]
        keys[name] = z
    return keys


def _draw_within(groups: np.ndarray, cdf: np.ndarray, key: np.ndarray, start: np.ndarray) -> np.ndarray:
    """Sorteo por turnos dentro de cada grupo, con los desplazamientos compensados para que la columna total quede exacta."""
    return stratified_draw(groups, cdf, key, balanced_shifts(groups, cdf, start))


def _draw_goals(inputs: MatchInputs, n: int, keys: dict) -> np.ndarray:
    seed = inputs.seed
    mat = np.clip(np.asarray(inputs.goal_table, dtype=np.float64), 0.0, None)
    size = mat.shape[0]
    whole = np.zeros(n, dtype=np.int64)
    # partido: el local por su columna de la tabla, el visitante dentro de cada valor del local => cada marcador, su parte
    home = stratified_draw(whole, _cdf(mat.sum(axis=1)), keys[("goals", HOME)], Stream(seed, "turno.goles.local").uniform(1))
    away = _draw_within(home, _cdf(mat), keys[("goals", AWAY)], Stream(seed, "turno.goles.visitante").uniform(size))
    # mitades: cada gol cae en el 1T con la parte de su equipo, dentro de cada marcador final
    split_home, split_away = binomial_table(size - 1, inputs.goal_first_half[HOME]), binomial_table(size - 1, inputs.goal_first_half[AWAY])
    cell = home * size + away
    home_1 = _draw_within(cell, _cdf(split_home[np.arange(size * size) // size]), Stream(seed, "clave.goles.local.1T").normal(n),
                          Stream(seed, "turno.goles.local.1T").uniform(size * size))
    group = cell * size + home_1
    away_1 = _draw_within(group, _cdf(split_away[(np.arange(size ** 3) // size) % size]), Stream(seed, "clave.goles.visitante.1T").normal(n),
                          Stream(seed, "turno.goles.visitante.1T").uniform(size ** 3))
    goals = np.empty((n, 2, 2), dtype=np.int16)
    goals[:, HOME, FIRST], goals[:, HOME, SECOND] = home_1, home - home_1
    goals[:, AWAY, FIRST], goals[:, AWAY, SECOND] = away_1, away - away_1
    return goals


def _same_length(*columns: np.ndarray) -> List[np.ndarray]:
    size = max(len(c) for c in columns)
    return [np.pad(np.asarray(c, dtype=np.float64), (0, size - len(c))) for c in columns]


def _draw_first_half(seed: int, name: str, full: Tuple[np.ndarray, np.ndarray], share: Tuple[float, float], spread: float,
                     correlation: float) -> List[np.ndarray]:
    """Cuánto de cada equipo cae en el 1T: reparto del conteo del partido con la parte del equipo; las claves de los dos
    equipos llevan la correlación medida entre sus partes («cada mitad suele tener un dueño»)."""
    n = len(full[HOME])
    base = [Stream(seed, f"clave.{name}.1T.{SIDE[side]}").normal(n) for side in (HOME, AWAY)]
    key = [base[HOME], correlation * base[HOME] + np.sqrt(1.0 - correlation ** 2) * base[AWAY]]
    out = []
    for side in (HOME, AWAY):
        size = int(full[side].max(initial=0))
        table = thinning_table(size, float(np.clip(share[side], 0.01, 0.99)), spread)
        out.append(_draw_within(full[side], _cdf(table), key[side], Stream(seed, f"turno.{name}.1T.{SIDE[side]}").uniform(size + 1)))
    return out


def _draw_counts(inputs: MatchInputs, n: int, keys: dict, dep: Dependence, notes: List[str]) -> Dict[str, np.ndarray]:
    seed = inputs.seed
    whole = np.zeros(n, dtype=np.int64)
    full: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    first: Dict[str, List[np.ndarray]] = {}
    families = [f for f in COUNT_ORDER if f in inputs.counts]
    for family in families:
        given = inputs.counts[family]
        if family == "sot" and "shots" in full:
            continue
        # partido: el local por su columna publicada; el visitante dentro de cada valor del local, con la tabla conjunta
        home_pmf, away_pmf = _same_length(given.home, given.away)
        home = stratified_draw(whole, _cdf(home_pmf), keys[(family, HOME)], Stream(seed, f"turno.{family}.local").uniform(1))
        joint = pair_table(home_pmf, away_pmf, float(dep.between_teams.get(family, 0.0)))
        away = _draw_within(home, _cdf(joint), keys[(family, AWAY)], Stream(seed, f"turno.{family}.visitante").uniform(len(home_pmf)))
        full[family] = (home, away)
        first[family] = _draw_first_half(seed, family, full[family], given.first_half, float(dep.first_half_spread.get(family, 0.0)),
                                         float(dep.first_half_between_teams.get(family, 0.0)))
    if "sot" in inputs.counts and "shots" in full:
        # a puerta: dentro de cada número de remates del equipo, con la tabla que respeta las dos columnas publicadas
        given, shots = inputs.counts["sot"], inputs.counts["shots"]
        drawn: List[np.ndarray] = []
        for side, sot_pmf, shots_pmf in ((HOME, given.home, shots.home), (AWAY, given.away, shots.away)):
            shots_pmf, sot_pmf = _same_length(shots_pmf, sot_pmf)
            k = np.arange(len(shots_pmf))
            rate = float(np.clip((sot_pmf @ k) / max(shots_pmf @ k, 1e-9), 0.001, 0.999))
            table, error = fit_conditional(thinning_table(len(shots_pmf) - 1, rate, dep.on_target_spread), shots_pmf, sot_pmf)
            if error > 1e-6:
                notes.append(f"tiros a puerta del {SIDE[side]}: lo publicado no cabe dentro de sus remates (diferencia {error:.3f}); "
                             "se respetan los remates")
            size = len(shots_pmf)
            if side == HOME:
                drawn.append(_draw_within(full["shots"][side], _cdf(table), keys[("sot", side)], Stream(seed, "turno.sot.local").uniform(size)))
                continue
            groups = full["shots"][side] * size + drawn[HOME]                    # visitante: también dentro de cada valor del local,
            rows = _cdf(table)[np.arange(size * size) // size]                   # para que el total de los dos quede bien repartido
            drawn.append(_draw_within(groups, rows, keys[("sot", side)], Stream(seed, "turno.sot.visitante").uniform(size * size)))
        full["sot"] = (drawn[HOME], drawn[AWAY])
        # mitades: de los remates del 1T, cuántos de los que fueron a puerta (todos los remates con la misma probabilidad)
        halves = []
        for side in (HOME, AWAY):
            total, marked, taken = full["shots"][side], full["sot"][side], first["shots"][side]
            code = (total * 100 + marked) * 100 + taken
            unique, where = np.unique(code, return_inverse=True)
            rows = _drawn_without_return(unique // 10000, (unique // 100) % 100, unique % 100)
            halves.append(stratified_draw(where, _cdf(rows), Stream(seed, f"clave.sot.1T.{SIDE[side]}").normal(n),
                                          Stream(seed, f"turno.sot.1T.{SIDE[side]}").uniform(len(unique))))
        first["sot"] = halves
    out = {}
    for family in families:
        c = np.empty((n, 2, 2), dtype=np.int16)
        for side in (HOME, AWAY):
            c[:, side, FIRST], c[:, side, SECOND] = first[family][side], full[family][side] - first[family][side]
        out[family] = c
    return out


def simulate(inputs: MatchInputs, runs: int = RUNS, dependence: Optional[Dependence] = None) -> Runs:
    """Las vueltas del partido. Mismas entradas y misma semilla = mismas vueltas. `dependence` None = lo medido (`CONFIG`)."""
    dep = default_dependence() if dependence is None else dependence
    n = int(runs)
    keys = _full_match_keys(inputs.seed, n, [f for f in COUNT_ORDER if f in inputs.counts], dep)
    notes: List[str] = []
    goals = _draw_goals(inputs, n, keys)
    counts = _draw_counts(inputs, n, keys, dep, notes)
    return Runs(goals=goals, counts=counts, seed=int(inputs.seed), notes=notes, top=int(np.asarray(inputs.goal_table).shape[0] - 1))


# ----------------------------------------------------------------------------- entradas desde el análisis de hoy

def _count_inputs(by_period: dict, families: Optional[Sequence[str]] = None) -> Dict[str, CountInputs]:
    """Lo publicado de cada familia de conteo (columna de cada equipo en el partido y su parte del 1T) como entrada de la simulación."""
    counts = {}
    for family, d in (by_period.get("ft") or {}).items():
        if families is not None and family not in families:
            continue
        half = (by_period.get("ht") or {}).get(family)
        part = tuple(float(half[who]["mean"] / d[who]["mean"]) if half and d[who]["mean"] > 0 else DEFAULT_FIRST_HALF for who in ("home", "away"))
        counts[family] = CountInputs(home=np.asarray(d["home"]["pmf"], dtype=np.float64), away=np.asarray(d["away"]["pmf"], dtype=np.float64),
                                     first_half=part)
    return counts


def inputs_from_analysis(aux: dict, seed: int) -> MatchInputs:
    """Las entradas de la simulación tomadas de `aux` de `confidence.compute_all_markets` (lo que hoy ya se publica)."""
    full, first = aux["lambdas"]["ft"]["mezcla"], aux["lambdas"]["ht"]["mezcla"]
    share = tuple(float(first[k] / full[k]) if full[k] > 0 else 0.5 for k in ("lam_home", "lam_away"))
    return MatchInputs(goal_table=np.asarray(aux["mats"]["ft"], dtype=np.float64), goal_first_half=share,
                       counts=_count_inputs(aux.get("counts") or {}), seed=int(seed))


def seed_of(goal_table: np.ndarray) -> int:
    """Semilla que sale de las propias entradas: la misma tabla del partido da siempre las mismas vueltas (se redondea a la
    novena cifra para que el último decimal, que puede bailar entre máquinas, no la cambie)."""
    return int(zlib.crc32(np.round(np.asarray(goal_table, dtype=np.float64) * 1e9).astype("<i8").tobytes()))


def joint_counts(counts: dict, goal_table: np.ndarray, goal_first_half: Tuple[float, float], runs: int = RUNS,
                 families: Sequence[str] = READ_FROM_RUNS, formula_most: Sequence[str] = FORMULA_MOST) -> Optional[Runs]:
    """Simula el partido con las familias de conteo que salen de la regresión y escribe en las tablas de
    `confidence.compute_all_markets` lo que dicen las vueltas: el total del partido, «quién tiene más» y todo lo de las mitades.
    Las líneas de un equipo en el partido completo no se tocan (las vueltas las reproducen). Devuelve las vueltas, o None si
    ninguna familia venía de la regresión (copas, partidos sin datos suficientes): ahí se queda la cuenta de siempre."""
    full = counts.get("ft") or {}
    chosen = [f for f in COUNT_ORDER if f in families and (full.get(f) or {}).get("source") == "regresión"]
    if not chosen:
        return None
    drawn = simulate(MatchInputs(goal_table=np.asarray(goal_table, dtype=np.float64), goal_first_half=tuple(goal_first_half),
                                 counts=_count_inputs(counts, chosen), seed=seed_of(goal_table)), runs=runs)
    for period, suffix in (("ft", ""), ("ht", "_ht"), ("2h", "_2h")):
        for family in chosen:
            d = (counts.get(period) or {}).get(family)
            if d is None or (family == "sot" and drawn.notes):       # tiros a puerta que no cabían en los remates: la cuenta de siempre
                continue
            read = ["total"] if period == "ft" else ["total", "home", "away"]
            for scope in read:
                over = {float(line): drawn.prob(f"count.{family}_{scope}{suffix}.{line:g}.over") for line in d[f"lines_{scope}"]}
                d[f"ou_{scope}"] = {line: {"over": p, "under": 1.0 - p} for line, p in over.items()}
            if period != "ft" or family not in formula_most:
                d["most"] = {side: drawn.prob(f"count.{family}_1x2{suffix}.{side}") for side in ("1", "X", "2")}
                read.append("most")
            home, away = drawn._pair(family, period)
            ordered = np.sort(home + away)
            d["quantiles_total"] = {q: int(ordered[max(int(np.ceil(q * drawn.n)) - 1, 0)]) for q in (0.05, 0.25, 0.5, 0.75, 0.95)}
            d["joint"] = tuple(read)                                 # qué filas de esta familia y periodo salieron de las vueltas
    return drawn
