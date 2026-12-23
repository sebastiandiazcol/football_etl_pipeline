# analysis/discipline_engine.py
"""Faltas y tarjetas que se esperan de cada equipo y del partido, con los últimos partidos de los dos y el árbitro.

Cada partido de las dos muestras da dos filas: lo que cometió un bando y contra quién. De ahí salen, en una sola regresión
(`core.count_regression`), cuánto comete cada equipo y cuánto le cometen a cada rival: 14 faltas contra quien siempre recibe
14 no dicen lo mismo que 14 contra quien recibe 9. Después entra el árbitro: sus partidos anteriores contra el promedio de
todos, acercado al promedio cuando lleva pocos. En tarjetas un partido de copa o amistoso de la muestra se lleva al nivel de
un partido de liga (con los mismos equipos hay menos tarjetas), y el partido de hoy vuelve al nivel de su torneo.

No usa datos de la liga; solo unos valores típicos (ventaja de local, parte del 1T, nivel de copa, forma de la distribución)
medidos con todos los partidos guardados y puestos en `config/sports/football_discipline.toml`. Lo midió
`tools/discipline_check.py`. Sus mercados no se muestran: `skipped` dice por qué una familia no sale. Dentro del análisis solo
se usa `player_context()`: lo que se espera de cada equipo hoy, para el modelo de jugadores (`analysis.pipeline._player_discipline`).

RESULTADO (2026-12-23, 104 partidos que el cálculo no había visto): NO predice mejor que el promedio de producción. En
faltas empata y en tarjetas tiende a peor, porque el factor del árbitro, comparado con el promedio general, cuenta dos veces
el nivel de su liga. Sus mercados no deben mostrarse. Se conserva porque `analysis.player_discipline` se midió usando
`player_context()`; en las filas que se publican ese contexto aporta poco (-0,0006 [-0,0014; +0,0001] en la tarjeta).
Informe: docs/superpowers/reports/2026-12-23-futbol-faltas-tarjetas-medicion.md
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.special import gammaln, xlogy

from analysis.context import competition_tier, recency_weights, tier_weights
from core.count_regression import CountFitError, fit_counts

CONFIG = Path(__file__).resolve().parent.parent / "config" / "sports" / "football_discipline.toml"
FAMILIES = {"fouls": "fouls", "cards": "card_points", "yellow": "yellow_cards"}
FAMILY_NAMES = {"fouls": "faltas", "cards": "tarjetas (amarilla 1, roja 2)", "yellow": "amarillas"}
PERIODS = ("ft", "ht", "2h")
LEVEL_KEYS = {2: "cup", 3: "international", 4: "friendly"}       # tipo de torneo de `context.competition_tier`
SUPPORT = 60                                                     # las distribuciones van de 0 a 60
_REFEREE_VALUE = {"fouls": lambda r: r["fouls"], "yellow": lambda r: r["yellows"], "cards": lambda r: r["yellows"] + 2.0 * r["reds"],
                  "red": lambda r: r["reds"]}


@lru_cache(maxsize=1)
def _file() -> dict:
    with open(CONFIG, "rb") as fh:
        return tomllib.load(fh)


def config() -> dict:
    """Parámetros de equipos (`[teams]` del archivo de configuración)."""
    return _file()["teams"]


def count_pmf(mean: float, narrow: float = 1.0, support: int = SUPPORT) -> np.ndarray:
    """Probabilidad de 0, 1, 2… `support` con esa media. `narrow` = 1 es Poisson; mayor que 1, la misma media con menos
    dispersión (pesos de Conway-Maxwell-Poisson: media^k / (k!)^narrow, con la media ajustada para que coincida)."""
    k = np.arange(support + 1)
    if not np.isfinite(mean) or mean <= 0:
        return (k == 0).astype(float)

    def weights(log_rate: float) -> np.ndarray:
        logw = k * log_rate - narrow * gammaln(k + 1.0)
        w = np.exp(logw - logw.max())
        return w / w.sum()

    if abs(narrow - 1.0) < 1e-9:
        p = np.exp(xlogy(k, mean) - mean - gammaln(k + 1.0))
        return p / p.sum()
    low, high = -30.0, 30.0
    for _ in range(80):                                       # bisección: la media crece con log_rate
        mid = 0.5 * (low + high)
        low, high = (mid, high) if weights(mid) @ k < mean else (low, mid)
    return weights(0.5 * (low + high))


def _levels(family_cfg: dict, tier) -> np.ndarray:
    """Nivel del torneo de cada fila frente a un partido de liga (1 = igual)."""
    table = {t: float(family_cfg.get("level", {}).get(key, 1.0)) for t, key in LEVEL_KEYS.items()}
    return pd.to_numeric(pd.Series(np.atleast_1d(tier)), errors="coerce").map(table).fillna(1.0).to_numpy(float)


def referee_factor(rows: Optional[pd.DataFrame], referee: Optional[str], family: str, family_cfg: dict) -> Tuple[float, int]:
    """(factor, partidos del árbitro con el dato). factor = (lo que pasó en sus partidos + k) / (lo esperable + k): lo
    esperable es el promedio por partido de todos los partidos oficiales guardados, al nivel del torneo de cada partido suyo,
    y k vale `referee_matches` partidos promedio. Sin árbitro o sin partidos suyos: (1.0, 0).

    `rows`: una fila por partido como en `analysis.referee_store` (referee_name, competition_name, yellows, fouls, reds),
    solo con partidos anteriores al de hoy: quien llama responde de eso."""
    if rows is None or len(rows) == 0 or not isinstance(referee, str) or not referee.strip():
        return 1.0, 0
    tier = rows["competition_name"].map(competition_tier)
    value = pd.to_numeric(_REFEREE_VALUE[family](rows), errors="coerce")
    keep = (tier <= 3) & value.notna()
    if not keep.any():
        return 1.0, 0
    value, level, mine = value[keep].to_numpy(float), _levels(family_cfg, tier[keep]), (rows["referee_name"][keep] == referee).to_numpy()
    overall = float(np.mean(value / level))                   # promedio por partido, llevado a nivel de liga
    if not mine.any() or overall <= 0:
        return 1.0, 0
    prior = float(family_cfg["referee_matches"]) * overall
    return float((value[mine].sum() + prior) / (overall * level[mine].sum() + prior)), int(mine.sum())


@dataclass(frozen=True)
class DisciplineEngine:
    means: Dict[str, np.ndarray] = field(default_factory=dict)                 # familia -> esperado [local, visitante], partido completo
    own_mean: Dict[str, Tuple[float, float]] = field(default_factory=dict)     # lo que cada equipo viene haciendo
    drawn_mean: Dict[str, Tuple[float, float]] = field(default_factory=dict)   # lo que le vienen haciendo sus rivales
    known: Dict[str, Tuple[int, int]] = field(default_factory=dict)            # partidos con el dato de cada equipo
    referee: Dict[str, Tuple[float, int]] = field(default_factory=dict)        # familia -> (factor, partidos del árbitro)
    referee_name: Optional[str] = None
    skipped: Dict[str, str] = field(default_factory=dict)                      # familia -> por qué no salió
    typical: dict = field(default_factory=dict)
    teams: Tuple[int, int] = (0, 0)                                            # identificadores (local, visitante)

    def mean(self, family: str, period: str = "ft") -> Optional[Dict[str, float]]:
        """Lo esperado del local, del visitante y del partido; None si la familia no salió. 1T y 2T reparten el partido."""
        if family not in self.means:
            return None
        half = float(self.typical[family]["first_half"])
        share = {"ft": 1.0, "ht": half, "2h": 1.0 - half}[period]
        home, away = (float(v) * share for v in self.means[family])
        return {"home": home, "away": away, "total": home + away}

    def pmf(self, family: str, period: str = "ft", scope: str = "total") -> Optional[np.ndarray]:
        """Probabilidad de cada cantidad (0 a `SUPPORT`). Poisson, salvo donde la medición pidió una más estrecha. El total
        del partido es un solo conteo con la suma de las dos medias: los dos equipos comparten árbitro y partido."""
        m = self.mean(family, period)
        if m is None:
            return None
        key = f"{period}_{'total' if scope == 'total' else 'team'}"
        return count_pmf(m[scope], float(self.typical[family].get("narrow", {}).get(key, 1.0)))

    def prob_over(self, family: str, line: float, period: str = "ft", scope: str = "total") -> Optional[float]:
        """P(más de `line`): con 4.5 es «5 o más»; con una línea entera, el empate con la línea no cuenta."""
        pmf = self.pmf(family, period, scope)
        return None if pmf is None else float(pmf[int(np.floor(line)) + 1:].sum())

    def most(self, family: str, period: str = "ft") -> Optional[Dict[str, float]]:
        """Quién tendrá más: local, igual o visitante, tratando a los dos equipos por separado."""
        if family not in self.means:
            return None
        home, away = self.pmf(family, period, "home"), self.pmf(family, period, "away")
        below = np.concatenate(([0.0], np.cumsum(away)[:-1]))
        p_home, p_draw = float(home @ below), float(home @ away)
        return {"home": p_home, "draw": p_draw, "away": max(1.0 - p_home - p_draw, 0.0)}

    def red_card(self) -> float:
        """Probabilidad de al menos una roja en el partido: la tasa típica por equipo, movida por el árbitro."""
        return float(1.0 - np.exp(-2.0 * float(self.typical["red"]["rate"]) * self.referee.get("red", (1.0, 0))[0]))

    def model(self, family: str) -> str:
        """Con qué se calculó la familia y por qué, en una frase para el dossier."""
        if family in self.skipped:
            return f"Sin cálculo de {FAMILY_NAMES[family]}: {self.skipped[family]}"
        factor, n = self.referee.get(family, (1.0, 0))
        who = (f"árbitro {self.referee_name}: {n} partidos, factor {factor:.2f}".replace(".", ",") if n
               else "sin árbitro conocido o sin partidos suyos: factor 1,00")
        a, b = self.known[family]
        return (f"Regresión con los últimos partidos de los dos equipos ({a} y {b} con el dato): lo que comete cada uno y lo que "
                f"le cometen a su rival; {who}")

    def note(self) -> Optional[str]:
        """Aviso de las familias que no salieron y por qué; None si salieron todas."""
        texts = [f"{', '.join(FAMILY_NAMES[f] for f in FAMILIES if self.skipped.get(f) == why)}: {why}"
                 for why in dict.fromkeys(self.skipped.values())]
        return "; ".join(texts) or None

    def player_context(self) -> Dict[int, dict]:
        """Lo que necesita `analysis.player_discipline` de cada equipo, por su identificador (así lo busca): faltas que se le
        esperan hoy y las que viene cometiendo, faltas que se esperan de su rival y las que le vienen cometiendo, y amarillas
        que se le esperan hoy. None donde la familia no salió."""
        out = {}
        for i, team in enumerate(self.teams):
            fouls, yellow = self.means.get("fouls"), self.means.get("yellow")
            out[team] = {"fouls_today": None if fouls is None else float(fouls[i]),
                         "fouls_usual": None if fouls is None else float(self.own_mean["fouls"][i]),
                         "fouls_drawn_today": None if fouls is None else float(fouls[1 - i]),
                         "fouls_drawn_usual": None if fouls is None else float(self.drawn_mean["fouls"][i]),
                         "yellow_today": None if yellow is None else float(yellow[i])}
        return out


def _number(sample: pd.DataFrame, col: str, default=np.nan) -> pd.Series:
    return pd.to_numeric(sample.get(col, pd.Series(default, index=sample.index)), errors="coerce")


def _unusable(sample: pd.DataFrame) -> pd.Series:
    """Partidos sin estadísticas o con prórroga (120 minutos no se comparan con 90)."""
    return (_number(sample, "stats_missing", 0).fillna(0) == 1) | (_number(sample, "extra_time", 0).fillna(0) == 1)


def _rows(home_sample: pd.DataFrame, away_sample: pd.DataFrame) -> pd.DataFrame:
    """Dos filas por partido. El que jugaron entre sí está en las dos muestras: queda una vez, con su antigüedad media."""
    parts = []
    for s in (home_sample, away_sample):
        unknown = -_number(s, "match_id")                               # rival sin identificar: un equipo distinto en cada partido
        rival, at_home, bad = _number(s, "opponent_id").fillna(unknown), _number(s, "is_home") == 1, _unusable(s)
        tier = _number(s, "competition_tier", 1).fillna(1)
        base = pd.DataFrame({"match": _number(s, "match_id"), "rank": _number(s, "rank_recent"), "tier": tier,
                             "weight": tier_weights(tier)})
        for side, team, other, home in (("for", _number(s, "team_id"), rival, at_home), ("against", rival, _number(s, "team_id"), ~at_home)):
            parts.append(base.assign(team=team, rival=other, home=home, **{
                f: _number(s, f"{col}_{side}").mask(bad) for f, col in FAMILIES.items()}))
    rows = pd.concat(parts, ignore_index=True)
    rest = {c: "first" for c in rows.columns if c not in ("match", "team", "rank")}
    return rows.groupby(["match", "team"], as_index=False).agg({"rank": "mean", **rest})


def _design(team: np.ndarray, rival: np.ndarray, teams: pd.Index) -> sp.csr_matrix:
    """Nivel general, lo que comete quien hace el conteo y lo que le cometen a quien lo recibe."""
    n, k = len(team), len(teams)
    one, r = np.ones(n), np.arange(n)
    return sp.hstack([one[:, None],
                      sp.csr_matrix((one, (r, teams.get_indexer(team))), shape=(n, k)),
                      sp.csr_matrix((one, (r, teams.get_indexer(rival))), shape=(n, k))]).tocsr()


def _average(sample: pd.DataFrame, col: str, half_life: float) -> Tuple[float, int]:
    """(promedio por recencia y tipo de torneo de esa columna, partidos con el dato)."""
    y = _number(sample, col).mask(_unusable(sample))
    ok = y.notna().to_numpy()
    if not ok.any():
        return float("nan"), 0
    w = recency_weights(_number(sample, "rank_recent").to_numpy()[ok], half_life) * tier_weights(_number(sample, "competition_tier", 1).fillna(1))[ok]
    return float(np.average(y.to_numpy(float)[ok], weights=w)), int(ok.sum())


def build(home_sample: pd.DataFrame, away_sample: pd.DataFrame, tier: int, referee: Optional[str] = None,
          referee_rows: Optional[pd.DataFrame] = None, settings: Optional[dict] = None) -> DisciplineEngine:
    """Motor para el partido de hoy. `tier`: tipo de torneo de `context.competition_tier` (1 liga, 2 copa, 3 internacional,
    4 amistoso). `referee_rows`: partidos guardados con árbitro, solo anteriores al de hoy (ver `referee_factor`).
    `settings` cambia parámetros sueltos de `[teams]` (lo usa la herramienta de medición)."""
    from analysis.models import add_card_points

    c = {**config(), **(settings or {})}
    samples = tuple(add_card_points(s) for s in (home_sample, away_sample))
    today = np.array([_number(s, "team_id").iloc[0] for s in samples], float)
    out = DisciplineEngine(typical=c, referee_name=referee if isinstance(referee, str) and referee.strip() else None,
                           teams=(int(today[0]), int(today[1])))
    out.referee["red"] = referee_factor(referee_rows, referee, "red", c["red"])
    rows = _rows(*samples)
    teams = pd.Index(pd.unique(np.r_[today, rows["team"], rows["rival"]]))
    weight = recency_weights(rows["rank"], c["half_life"]) * rows["weight"].to_numpy(float)
    X, X_today = _design(rows["team"], rows["rival"], teams), _design(today, today[::-1], teams)
    for family, col in FAMILIES.items():
        f = c[family]
        own, drawn = ([_average(s, f"{col}_{side}", c["half_life"]) for s in samples] for side in ("for", "against"))
        out.known[family] = (own[0][1], own[1][1])
        if min(out.known[family]) < c["min_matches"]:
            out.skipped[family] = f"menos de {c['min_matches']} partidos con el dato"
            continue
        edge = float(f["home_edge"])                                    # la ventaja típica de local entra como exposición
        offset = np.where(rows["home"], 0.5, -0.5) * edge + np.log(_levels(f, rows["tier"]))
        y = rows[family].to_numpy(float)
        ok = np.isfinite(y)
        ridge = np.r_[1e-6, np.full(2 * len(teams), float(f["ridge"]))]
        try:
            fit = fit_counts(X[ok], y[ok], weight[ok], ridge, offset[ok], rows["match"][ok])
        except CountFitError as exc:
            out.skipped[family] = f"la regresión no es fiable: {exc}"
            continue
        out.referee[family] = referee_factor(referee_rows, referee, family, f)
        log_mean = fit.log_mean(X_today, np.array([0.5, -0.5]) * edge + np.log(_levels(f, tier)[0]))
        out.means[family] = np.exp(log_mean) * out.referee[family][0]
        out.own_mean[family], out.drawn_mean[family] = (own[0][0], own[1][0]), (drawn[0][0], drawn[1][0])
    return out
