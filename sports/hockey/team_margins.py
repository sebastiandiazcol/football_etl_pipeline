"""Por cuántos goles se gana un partido de NHL: el margen final del hándicap y de «gana por uno exacto».

El modelo publicado acierta razonablemente quién gana en 60 minutos, pero su tabla de marcadores (goles de cada equipo
por separado) dice que demasiados partidos acaban por un solo gol: no sabe que quien va perdiendo saca al portero al
final y muchas veces encaja a portería vacía. Aquí no se toca quién gana ni el empate a 60 minutos; solo se corrige
«por cuántos»: de las victorias en 60 minutos, la parte que llega por dos o más goles se mueve lo que se han
equivocado las predicciones del propio modelo en los partidos ya jugados de la temporada. Es un único número para toda
la liga, aprendido solo con partidos anteriores.

Con prórroga y penaltis (como liquida la casa el hándicap del partido) el empate a 60 minutos acaba siempre en
victoria por un gol de quien gane el desempate.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.stats import poisson

from sports.compare import MAX_GOALS, poisson_grid
from sports.simple_model import Projection

SIGN = {"home": 1, "away": -1}


def _logit(p):
    return np.log(p / (1.0 - p))


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def regulation_margins(grid: np.ndarray) -> Dict[int, float]:
    """Tabla de marcadores (filas = goles del local) -> {margen local − visitante: probabilidad}, de menor a mayor."""
    grid = np.asarray(grid, float)
    n = grid.shape[0]
    return {m: float(np.trace(grid, offset=-m)) for m in range(-(grid.shape[1] - 1), n)}


def two_plus_share(margins: Dict[int, float], side: str) -> float:
    """De las victorias de ese lado en 60 minutos, la parte que llega por dos o más goles."""
    s = SIGN[side]
    wins = sum(p for m, p in margins.items() if m * s >= 1)
    return sum(p for m, p in margins.items() if m * s >= 2) / wins if wins > 0 else float("nan")


def apply_shift(margins: Dict[int, float], shift: float) -> Dict[int, float]:
    """Mueve `shift` (en logit) la parte «por dos o más» de cada lado. Quién gana, el empate y el reparto entre 2, 3,
    4… goles quedan igual."""
    out = dict(margins)
    for side, s in SIGN.items():
        share = two_plus_share(margins, side)
        if not 0.0 < share < 1.0:
            continue
        new = float(_sigmoid(_logit(share) + shift))
        for m, p in margins.items():
            if m * s == 1:
                out[m] = p * (1.0 - new) / (1.0 - share)
            elif m * s >= 2:
                out[m] = p * new / share
    return out


def shift_grid(grid: np.ndarray, shift: float) -> np.ndarray:
    """La tabla de marcadores con «por cuántos» ya corregido: cada marcador cambia lo mismo que su margen en
    `apply_shift`. Es lo que usa el cálculo publicado del hándicap (`sports.simple_model.market_prob`)."""
    grid = np.asarray(grid, float)
    before = regulation_margins(grid)
    after = apply_shift(before, shift)
    h, a = np.indices(grid.shape)
    factor = np.ones_like(grid)
    for margin, p in before.items():
        if margin != 0 and p > 0:
            factor[(h - a) == margin] = after[margin] / p
    return grid * factor


def published_shares(mu_h, mu_a) -> Tuple[np.ndarray, np.ndarray]:
    """Parte «por dos o más» que da la tabla publicada a las victorias del local y del visitante, para muchos partidos
    a la vez (goles esperados de cada uno). La corrección de empates del modelo no la cambia."""
    x = np.arange(MAX_GOALS + 1)
    ph = poisson.pmf(x[None, :], np.maximum(np.asarray(mu_h, float), 0.05)[:, None])
    pa = poisson.pmf(x[None, :], np.maximum(np.asarray(mu_a, float), 0.05)[:, None])

    def share(win, lose):
        above = win[:, ::-1].cumsum(axis=1)[:, ::-1]               # above[:, i] = P(ganador marca i o más)
        wins = (lose[:, :-1] * above[:, 1:]).sum(axis=1)           # el ganador marca al menos uno más
        by_one = (lose[:, :-1] * win[:, 1:]).sum(axis=1)
        return 1.0 - by_one / wins

    return share(ph, pa), share(pa, ph)


def learn_shift(walk: Optional[pd.DataFrame], prior_sd: float) -> Tuple[float, int]:
    """(corrección, partidos) con los partidos ya jugados del recorrido de producción (`sports.compare.walk_simple`).

    Para cada partido decidido en 60 minutos compara lo que la tabla publicada daba a «el ganador gana por dos o más»
    con lo que pasó, y busca el único desplazamiento (en logit) que mejor lo explica. `prior_sd` lo sujeta cerca de 0
    cuando hay pocos partidos. Los empates a 60 minutos no cuentan."""
    need = ("exp_total", "exp_margin", "margin")
    if walk is None or len(walk) == 0 or any(c not in walk.columns for c in need):
        return 0.0, 0
    w = walk[list(need)].apply(pd.to_numeric, errors="coerce").dropna()
    w = w[w["margin"] != 0]
    if w.empty:
        return 0.0, 0
    home, away = published_shares((w["exp_total"] + w["exp_margin"]) / 2.0, (w["exp_total"] - w["exp_margin"]) / 2.0)
    said = np.clip(np.where(w["margin"] > 0, home, away), 1e-6, 1 - 1e-6)
    big = (w["margin"].abs() >= 2).to_numpy(float)
    base, shift, precision = _logit(said), 0.0, 1.0 / prior_sd ** 2
    for _ in range(60):                                            # Newton: función cóncava, converge en pocos pasos
        p = _sigmoid(base + shift)
        step = ((big - p).sum() - shift * precision) / ((p * (1 - p)).sum() + precision)
        shift += float(step)
        if abs(step) < 1e-12:
            break
    return float(shift), int(len(w))


@dataclass(frozen=True)
class MarginDist:
    """Margen del partido (local − visitante). `regulation`: a 60 minutos, con el empate en 0."""
    regulation: Dict[int, float]
    q_ot_home: float                            # si hay empate a 60 min, probabilidad de que el desempate lo gane el local
    shift: float                                # corrección aprendida (0 = tabla del modelo publicado)
    games: int                                  # partidos decididos en 60 minutos con los que se aprendió
    model: str
    note: str = ""

    def final(self) -> Dict[int, float]:
        """Con prórroga y penaltis: el empate a 60 minutos pasa a victoria por un gol de quien gane el desempate."""
        out = dict(self.regulation)
        tie = out.get(0, 0.0)
        out[1] = out.get(1, 0.0) + tie * self.q_ot_home
        out[-1] = out.get(-1, 0.0) + tie * (1.0 - self.q_ot_home)
        out[0] = 0.0
        return dict(sorted(out.items()))

    def _table(self, scope: str) -> Dict[int, float]:
        return self.regulation if scope == "regulation" else self.final()

    def cover(self, side: str, line: float, scope: str = "game") -> float:
        """Probabilidad de que `side` cubra su hándicap `line` (−1,5 = ganar por dos o más). `scope`: «game» (con
        prórroga y penaltis) o «regulation» (60 minutos)."""
        s = SIGN[side]
        return float(sum(p for m, p in self._table(scope).items() if m * s + line > 0))

    def by_exactly(self, side: str, goals: int = 1, scope: str = "game") -> float:
        """Probabilidad de que `side` gane por exactamente `goals` goles."""
        return float(self._table(scope).get(SIGN[side] * int(goals), 0.0))

    def one_goal_game(self) -> float:
        """Probabilidad de que el partido acabe con un gol de diferencia (prórroga y penaltis incluidos)."""
        return self.by_exactly("home") + self.by_exactly("away")

    def summary(self) -> dict:
        return dict(home_minus_1_5=self.cover("home", -1.5), away_minus_1_5=self.cover("away", -1.5),
                    home_by_one=self.by_exactly("home"), away_by_one=self.by_exactly("away"),
                    one_goal_game=self.one_goal_game(), shift=self.shift, games=self.games, model=self.model, note=self.note)


def margin_dist(goals: Projection, walk: Optional[pd.DataFrame], params: dict, model: str) -> Optional[MarginDist]:
    """Margen del partido a partir de la proyección publicada y de su recorrido por los partidos anteriores.

    `walk` debe traer solo partidos anteriores al que se predice. Con menos de `shift_min_games` partidos decididos en
    60 minutos no se corrige (queda la tabla del modelo publicado) y la nota lo dice. None si no hay tabla de goles."""
    if goals.status != "ok" or goals.dist != "poisson" or not (math.isfinite(goals.mu_h) and math.isfinite(goals.mu_a)):
        return None
    base = regulation_margins(poisson_grid(goals.mu_h, goals.mu_a, goals.tie_ratio))
    shift, games = learn_shift(walk, float(params["shift_prior_sd"]))
    need, note = int(params["shift_min_games"]), ""
    if games < need:
        shift = 0.0
        note = (f"márgenes del modelo publicado sin corregir: {games} partidos decididos en 60 minutos esta temporada "
                f"(hacen falta {need})")
    return MarginDist(apply_shift(base, shift), float(goals.q_ot_home), float(shift), games, model, note)
