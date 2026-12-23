# analysis/count_engine.py
"""Remates, tiros a puerta y córners que se esperan de cada equipo, con los últimos partidos de los dos.

Cada partido de las dos muestras da dos filas: lo que hizo un bando, contra quién y en qué sede. De ahí salen, en una sola
regresión (`core.count_regression`), el ataque y la defensa de cada equipo que aparece: rematar 15 veces contra quien siempre
deja rematar 15 no es mérito. No usa datos de la liga; solo unos valores típicos del fútbol (ventaja de local, parte del 1T y
dispersión), medidos con todos los partidos guardados y puestos en `config/sports/football.toml`.

Se usa donde ganó en partidos no vistos (`tools/count_engine_check.py`). Donde no aplica, `skipped` dice por qué y el
análisis sigue con el promedio ponderado de `models.count_markets`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd
import scipy.sparse as sp

from analysis.context import recency_weights, tier_weights
from core.count_regression import CountFitError, fit_counts

logger = logging.getLogger(__name__)

FAMILIES = {"shots": "total_shots", "sot": "shots_on_target", "corners": "corners"}
FAMILY_NAMES = {"shots": "remates", "sot": "tiros a puerta", "corners": "córners"}      # como los llaman las tablas de la app
SIDES = ("home", "away")


def names_text(names) -> str:
    """«remates, tiros a puerta y córners»."""
    names = list(names)
    return " y ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else "".join(names)


def config() -> dict:
    from analysis.selection_football import football_cfg

    return football_cfg().raw["count_engine"]


@dataclass(frozen=True)
class CountEngine:
    log_means: Dict[str, np.ndarray] = field(default_factory=dict)             # familia -> log de lo esperado [local, visitante]
    covariance: Dict[str, np.ndarray] = field(default_factory=dict)            # incertidumbre de esos dos números
    own_mean: Dict[str, Tuple[float, float]] = field(default_factory=dict)     # lo que cada equipo viene haciendo, por recencia
    skipped: Dict[str, str] = field(default_factory=dict)                      # familia -> por qué no se usó
    typical: dict = field(default_factory=dict)

    def moments(self, family: str, period: str = "ft") -> Optional[Dict[str, Tuple[float, float]]]:
        """(media, varianza) del local, del visitante y del total; None si la familia no salió de la regresión.

        1T y 2T reparten lo esperado del partido, así que siempre lo suman. El total del partido va en Poisson: cuando un
        equipo domina el otro hace menos, y sumar las dos dispersiones lo dejaría demasiado abierto."""
        if family not in self.log_means:
            return None
        half = float(self.typical["first_half"])
        share = {"ft": 1.0, "ht": half, "2h": 1.0 - half}[period]
        home, away = (float(v) * share for v in np.exp(self.log_means[family]))
        spread = float(self.typical[family]["dispersion"][period])
        return {"home": (home, home + spread * home ** 2), "away": (away, away + spread * away ** 2),
                "total": (home + away, home + away)}

    def note(self) -> Optional[str]:
        """Aviso de las familias que siguen con el promedio ponderado y por qué; None si todas salieron de la regresión."""
        texts = []
        for why in dict.fromkeys(self.skipped.values()):
            who = names_text(FAMILY_NAMES[f] for f in FAMILIES if self.skipped.get(f) == why)
            texts.append(f"{who[0].upper()}{who[1:]} con el promedio de siempre: {why}")
        return "; ".join(texts) or None

    def draw(self, rng: np.random.Generator) -> "CountEngine":
        """Lo esperado con otro sorteo de los mismos partidos (para los intervalos, como en las demás familias)."""
        return replace(self, log_means={f: rng.multivariate_normal(m, self.covariance[f]) for f, m in self.log_means.items()})


def _rows(home_sample: pd.DataFrame, away_sample: pd.DataFrame) -> pd.DataFrame:
    """Dos filas por partido. El que jugaron entre sí está en las dos muestras: queda una vez, con su antigüedad media."""
    parts = []
    for s in (home_sample, away_sample):
        number = lambda col, default=np.nan: pd.to_numeric(s.get(col, pd.Series(default, index=s.index)), errors="coerce")  # noqa: E731,B023
        unknown = -number("match_id")                                    # rival sin identificar: un equipo distinto en cada partido
        rival, at_home = number("opponent_id").fillna(unknown), number("is_home") == 1
        no_stats = number("stats_missing", 0).fillna(0) == 1
        base = pd.DataFrame({"match": number("match_id"), "rank": number("rank_recent"),
                             "weight": tier_weights(s["competition_tier"]) if "competition_tier" in s else 1.0})
        for side, team, other, home in (("for", number("team_id"), rival, at_home), ("against", rival, number("team_id"), ~at_home)):
            parts.append(base.assign(team=team, rival=other, home=home, **{
                f: number(f"{col}_{side}").mask(no_stats) for f, col in FAMILIES.items()}))
    rows = pd.concat(parts, ignore_index=True)
    rest = {c: "first" for c in rows.columns if c not in ("match", "team", "rank")}
    return rows.groupby(["match", "team"], as_index=False).agg({"rank": "mean", **rest})


def _design(team: np.ndarray, rival: np.ndarray, teams: pd.Index) -> sp.csr_matrix:
    """Nivel general, ataque de quien hace el conteo y defensa de quien lo recibe."""
    n, k = len(team), len(teams)
    one, r = np.ones(n), np.arange(n)
    return sp.hstack([one[:, None],
                      sp.csr_matrix((one, (r, teams.get_indexer(team))), shape=(n, k)),
                      sp.csr_matrix((one, (r, teams.get_indexer(rival))), shape=(n, k))]).tocsr()


def _known(sample: pd.DataFrame, family: str) -> pd.Series:
    """Lo que hizo el equipo en cada partido con dato."""
    y = pd.to_numeric(sample.get(f"{FAMILIES[family]}_for", pd.Series(np.nan, index=sample.index)), errors="coerce")
    missing = pd.to_numeric(sample.get("stats_missing", pd.Series(0, index=sample.index)), errors="coerce").fillna(0) == 1
    return y[~missing].dropna()


def build(home_sample: pd.DataFrame, away_sample: pd.DataFrame, tier: int) -> CountEngine:
    """Motor para el partido de hoy. `tier`: tipo de torneo de `context.competition_tier` (1 = liga nacional)."""
    c = config()
    if not c["enabled"]:
        return CountEngine(skipped=dict.fromkeys(FAMILIES, "el cálculo nuevo está apagado en la configuración"))
    if tier not in c["tiers"]:
        return CountEngine(skipped=dict.fromkeys(FAMILIES, "el cálculo nuevo solo está probado en partidos de liga"))
    out, samples = CountEngine(typical=c), (home_sample, away_sample)
    rows = _rows(home_sample, away_sample)
    today = np.array([pd.to_numeric(s["team_id"], errors="coerce").iloc[0] for s in samples], float)
    teams = pd.Index(pd.unique(np.r_[today, rows["team"], rows["rival"]]))
    ridge = np.r_[1e-6, np.full(2 * len(teams), float(c["ridge"]))]
    weight = recency_weights(rows["rank"], c["half_life"]) * rows["weight"].to_numpy(float)
    edge = float(c["home_edge"])                                          # la ventaja típica de local entra como exposición
    venue, venue_today = np.where(rows["home"], 0.5, -0.5) * edge, np.array([0.5, -0.5]) * edge
    X, X_today = _design(rows["team"], rows["rival"], teams), _design(today, today[::-1], teams)
    for family in FAMILIES:
        known = [_known(s, family) for s in samples]
        if min(map(len, known)) < c["min_matches"]:
            out.skipped[family] = f"menos de {c['min_matches']} partidos con el dato"
            continue
        y = rows[family].to_numpy(float)
        ok = np.isfinite(y)
        try:
            fit = fit_counts(X[ok], y[ok], weight[ok], ridge, venue[ok], rows["match"][ok])
        except CountFitError as exc:                                       # el motivo técnico, al registro; al usuario, en llano
            logger.warning("Motor de conteos, %s: la regresión no es fiable (%s)", family, exc)
            out.skipped[family] = "el cálculo nuevo no dio un resultado estable con estos partidos"
            continue
        out.log_means[family] = fit.log_mean(X_today, venue_today)
        out.covariance[family] = fit.covariance(X_today)
        out.own_mean[family] = tuple(float(np.average(y_own, weights=recency_weights(s.loc[y_own.index, "rank_recent"], c["half_life"])))
                                     for s, y_own in zip(samples, known))
    return out
