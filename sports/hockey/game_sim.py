"""Un partido de NHL jugado 20.000 veces: los mercados por periodo salen de las mismas simulaciones que el partido.

Cómo se juega cada una:
1. Marcador a 60 minutos: sale de UNA tabla de marcadores que da a la vez los números ya publicados (ganador, empate,
   totales y totales de equipo del modelo, con el portero, y el hándicap corregido con el valor de liga). Los dos
   cálculos publicados no salen de la misma tabla; `coherent_grid` busca la más parecida que cumple con los dos.
2. Final del partido: quien pierde saca al portero. En parte de las victorias (`EMPTY_NET`) uno de los goles del ganador
   es a portería vacía y cae en el 3.er periodo.
3. El resto de goles se reparte entre los tres periodos con la parte que le toca a cada uno en la liga.
4. Empate a 60 minutos: el desempate suma un gol a quien lo gana, igual que en el modelo publicado.

Los marcadores se reparten en proporción exacta (no al azar), así que el partido completo queda a centésimas de punto de
lo publicado (hándicap: hasta ±2,5). La semilla es el partido: mismos datos, mismos números.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Sequence

import numpy as np
from scipy.stats import binom, qmc

from sports.compare import poisson_grid
from sports.hockey.team_margins import shift_grid
from sports.simple_model import Projection

RUNS = 20000
PERIODS = {"p1": 0, "p2": 1, "p3": 2}
# De las victorias en 60 minutos por 1, 2, 3, 4 y 5 o más goles, en cuántas el ganador marcó a portería vacía. Medido con la
# jugada a jugada de los 351 partidos decididos en 60 minutos anteriores al 2026-12-04; todos en el 3.er periodo.
EMPTY_NET = {1: 0.033, 2: 0.655, 3: 0.641, 4: 0.354, 5: 0.083}


def coherent_grid(proj: Projection, tolerance: float = 1e-7, rounds: int = 3000) -> np.ndarray:
    """Tabla de marcadores a 60 minutos (filas = local) con los goles de cada equipo, el total y el empate de la tabla
    publicada, y con las victorias por uno, por dos y por tres o más del hándicap corregido. Ajuste proporcional por
    vueltas desde la tabla del hándicap. Por tres o cuatro goles exactos no puede coincidir con lo publicado: un
    total impar obliga a una diferencia impar, y la corrección publicada no lo tiene en cuenta."""
    base = poisson_grid(proj.mu_h, proj.mu_a, proj.tie_ratio)
    if not proj.margin_shift:
        return base
    n = base.shape[0]
    h, a = np.indices(base.shape)
    off = h != a
    target, start = base * off, shift_grid(base, proj.margin_shift) * off
    total, margin = h + a, np.clip(h - a, -3, 3) + 3
    sums = lambda g, key, size: np.bincount(key.ravel(), g.ravel(), size)  # noqa: E731
    wanted = [(h, n, sums(target, h, n)), (a, n, sums(target, a, n)), (total, 2 * n - 1, sums(target, total, 2 * n - 1)),
              (margin, 7, sums(start, margin, 7))]
    g = start
    for _ in range(rounds):
        worst = 0.0
        for key, size, want in wanted:
            have = sums(g, key, size)
            worst = max(worst, float(np.abs(have - want).max()))
            g = g * np.divide(want, have, out=np.zeros(size), where=have > 0)[key]
        if worst < tolerance:
            break
    return g + base * ~off


def _exact_counts(p: np.ndarray, runs: int) -> np.ndarray:
    """Reparte `runs` en proporción a `p` (restos mayores): cada casilla queda a menos de una simulación de lo suyo."""
    raw = p / p.sum() * runs
    out = np.floor(raw).astype(int)
    out[np.argsort(-(raw - out), kind="stable")[:runs - int(out.sum())]] += 1
    return out


@dataclass(frozen=True, eq=False)
class GameSim:
    """Las simulaciones de un partido. `home` / `away`: goles por periodo (simulación × 3). `tiebreak`: quién gana el
    desempate (1 local, −1 visitante, 0 no hubo). `empty_net`: goles a portería vacía, ya contados en el 3.er periodo."""
    home: np.ndarray
    away: np.ndarray
    tiebreak: np.ndarray
    empty_net: Dict[str, np.ndarray]

    @property
    def runs(self) -> int:
        return len(self.tiebreak)

    def goals(self, side: str, scope: str) -> Optional[np.ndarray]:
        """Goles de un equipo en cada simulación: `p1`, `p2`, `p3`, `regulation` (60 minutos) o `game` (con desempate)."""
        table = self.home if side == "home" else self.away
        if scope in PERIODS:
            return table[:, PERIODS[scope]]
        if scope not in ("game", "regulation"):
            return None
        reg = table.sum(axis=1)
        return reg + (self.tiebreak == (1 if side == "home" else -1)) if scope == "game" else reg

    def prob(self, family: str, scope: str, side: str, line: Optional[float] = None) -> Optional[float]:
        """En qué parte de las simulaciones se gana la apuesta; con línea entera, entre las que no se devuelven. None si
        el mercado no sale de aquí."""
        h, a = self.goals("home", scope), self.goals("away", scope)
        if h is None or a is None:
            return None
        if family == "match_3way" or (family == "moneyline" and scope == "game"):
            hit = {"home": h > a, "away": a > h, "draw": h == a if family == "match_3way" else None}.get(side)
            return None if hit is None else float(hit.mean())
        if line is None:
            return None
        if family == "spread" and side in ("home", "away"):
            value = (h - a if side == "home" else a - h) + line
        elif family in ("total", "team_total_home", "team_total_away") and side in ("over", "under"):
            value = (h + a if family == "total" else h if family == "team_total_home" else a) - line
            value = value if side == "over" else -value
        else:
            return None
        win, lose = float((value > 0).mean()), float((value < 0).mean())
        return win / (win + lose) if win + lose > 0 else None


def simulate(proj: Projection, shares: Sequence[float], seed: int, runs: int = RUNS) -> Optional[GameSim]:
    """El partido de `proj` (la proyección publicada) jugado `runs` veces. `shares`: parte de los goles de la liga en cada
    periodo. None si no hay proyección de goles utilizable."""
    if proj.status != "ok" or proj.dist != "poisson":
        return None
    grid = coherent_grid(proj)
    h, a = (x.ravel() for x in np.indices(grid.shape))
    tie, p, q = h == a, grid.ravel(), float(proj.q_ot_home)
    # una casilla por marcador; los empates, dos: según quién gane el desempate
    cells = np.concatenate([np.c_[h, a, np.full_like(h, w)][keep] for w, keep in ((0, ~tie), (1, tie), (-1, tie))])
    mass = np.concatenate([p[~tie], p[tie] * q, p[tie] * (1 - q)])
    u = qmc.Sobol(6, seed=int(seed)).random_base2(int(np.ceil(np.log2(runs))))[:runs]
    score = np.empty((runs, 3), int)
    score[np.argsort(u[:, 0], kind="stable")] = np.repeat(cells, _exact_counts(mass, runs), axis=0)
    gh, ga, tiebreak = score.T
    chance = np.array([0.0, *(EMPTY_NET[k] for k in (1, 2, 3, 4, 5))])
    late = u[:, 1] < chance[np.minimum(np.abs(gh - ga), 5)]
    empty = {"home": (late & (gh > ga)).astype(int), "away": (late & (ga > gh)).astype(int)}
    # los goles a portería vacía ya están en el 3.er periodo: al resto le toca lo que falta para la parte de la liga
    share = np.asarray(shares, float) / float(np.sum(shares))
    everything = float((gh + ga).sum())
    rest = max(everything - float(empty["home"].sum() + empty["away"].sum()), 1.0)
    first, second = np.minimum(share[:2] * everything / rest, 1.0)
    second = min(second / (1.0 - first), 1.0) if first < 1.0 else 0.0

    def split(goals: np.ndarray, en: np.ndarray, v1: np.ndarray, v2: np.ndarray) -> np.ndarray:
        n = goals - en
        one = np.maximum(binom.ppf(v1, n, first), 0).astype(int)
        two = np.maximum(binom.ppf(v2, n - one, second), 0).astype(int)
        return np.c_[one, two, goals - one - two]

    return GameSim(split(gh, empty["home"], u[:, 2], u[:, 3]), split(ga, empty["away"], u[:, 4], u[:, 5]), tiebreak, empty)
