# sports/basketball/team_engine.py
"""Motor de equipos NBA: qué se espera de un partido con los últimos partidos de los dos equipos.

Dos cuentas, las dos con `core.count_regression` (la misma regresión con freno de fútbol):

- Ritmo: posesiones por 48 minutos de cada partido de la muestra = nivel de la liga en esa fecha × ritmo del local ×
  ritmo del visitante.
- Eficiencia: puntos por posesión de cada bando = nivel de la liga × ataque del que anota × defensa del que recibe ×
  ventaja de local. Anotar mucho contra quien siempre recibe mucho no es mérito.

La muestra son los últimos partidos de los dos equipos (sus rivales entran como efectos débiles) y lo reciente pesa más.
De la liga solo se toma el nivel al que se acercan los equipos con pocos datos. Puntos esperados = ritmo × eficiencia.

Alrededor de esas dos medias va una distribución medida con los errores del propio motor en partidos anteriores
(`sports/basketball/team_typical.py`): los totales por cuarto (local + visitante) y los márgenes por cuarto (local −
visitante) son dos vectores normales. De ahí salen partido, mitades, cuartos, total de cada equipo, hándicap, ganador,
la probabilidad de paliza y sorteos de partidos enteros para el motor de jugadores.

Los empates a 48 minutos no salen solo de la curva: en la NBA hay más de los que da una normal y menos finales por 1 o 2
puntos (el que pierde por poco empata al final). El cociente entre los que hubo y los que daba la curva se mide con su
cuenta, y los empates de más se quitan de esos finales apretados. Fórmulas y sorteos usan la misma regla.

Los valores típicos viven en `config/sports/nba_team.toml`; cómo se midió cada uno, en
`docs/superpowers/reports/2026-12-23-nba-equipos-medicion.md` (`tools/nba_team_check.py` los vuelve a calcular).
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
from scipy.stats import norm

from core.count_regression import CountFitError, fit_counts

MODEL = "nba-equipos-v1"
CONFIG = Path(__file__).resolve().parents[2] / "config" / "sports" / "nba_team.toml"
QUARTERS = ("q1", "q2", "q3", "q4")
SCOPES = {"game": (0, 1, 2, 3), "regulation": (0, 1, 2, 3), "h1": (0, 1), "h2": (2, 3),
          "q1": (0,), "q2": (1,), "q3": (2,), "q4": (3,)}          # "game" incluye la prórroga; lo demás no
VARIABLES = ("total", "margin", "home", "away")
TEAM_TOTALS = {"total": "total", "team_total_home": "home", "team_total_away": "away"}
NEAR = 2.5                               # finales «apretados»: por 1 o 2 puntos (de ahí salen los empates de más)
NEEDED = ("pts", "pts_reg", "minutes", "poss", "opp_poss")
REGULATION_MINUTES = 48.0
MAX_RIDGE = 1e7
NAN = float("nan")


@dataclass(frozen=True, eq=False)
class TeamParams:
    """Lo que el motor no saca de los dos equipos: cuántos partidos mira y los valores típicos de la liga."""
    last_n: int                          # partidos de cada equipo que entran en la muestra
    half_life_games: float               # cada tantos partidos hacia atrás, la mitad de peso
    min_games: int                       # con menos partidos de algún equipo no hay probabilidad
    pace_level_half_life_days: float     # nivel de ritmo de la liga alrededor de cada fecha; 0 = el mismo toda la temporada
    timezone: str                        # huso de los «días» de descanso
    pace_tau: float                      # cuánto se separan los equipos en ritmo (en log)
    pace_phi: float                      # ruido de las posesiones de un partido frente a un conteo puro
    eff_edge: float                      # ventaja de local en puntos por posesión (en log)
    eff_tau_attack: float
    eff_tau_defence: float
    eff_phi: float
    shares: np.ndarray                   # parte de los puntos reglamentarios que cae en cada cuarto
    cov_total: np.ndarray                # covarianza de los errores del total de cada cuarto (4 × 4)
    cov_margin: np.ndarray               # ídem del margen de cada cuarto
    pace_sd: float                       # error típico de las posesiones de un partido
    pace_cov_total: np.ndarray           # covarianza entre ese error y el del total de cada cuarto
    ot_points: float                     # puntos de los dos equipos en las prórrogas de un partido
    ot_points_sd: float
    ot_margin_sd: float                  # diferencia típica al final de un partido con prórroga
    ot_home_win: float                   # con qué frecuencia la gana el local
    ot_tie_ratio: float                  # empates a 48 minutos que hubo / los que da la curva normal del margen
    ot_ties: int                         # la cuenta detrás de ese cociente: partidos empatados...
    ot_games: int                        # ...entre tantos partidos medidos
    blowout_threshold: float             # paliza: ventaja de tantos puntos o más al acabar el tercer cuarto


@lru_cache(maxsize=None)
def load_params(path: Optional[str] = None) -> TeamParams:
    """Lee `config/sports/nba_team.toml`."""
    with open(path or CONFIG, "rb") as fh:
        c = tomllib.load(fh)
    m, pace, eff, q, poss, ot = (c[k] for k in ("model", "pace", "efficiency", "quarters", "possessions", "overtime"))
    return TeamParams(
        last_n=int(m["last_n"]), half_life_games=float(m["half_life_games"]), min_games=int(m["min_games"]),
        pace_level_half_life_days=float(m["pace_level_half_life_days"]), timezone=str(m["timezone"]),
        pace_tau=float(pace["tau"]), pace_phi=float(pace["phi"]), eff_edge=float(eff["home_edge"]),
        eff_tau_attack=float(eff["tau_attack"]), eff_tau_defence=float(eff["tau_defence"]), eff_phi=float(eff["phi"]),
        shares=np.array(q["shares"], float), cov_total=np.array(q["cov_total"], float),
        cov_margin=np.array(q["cov_margin"], float), pace_sd=float(poss["sd"]),
        pace_cov_total=np.array(poss["cov_total"], float), ot_points=float(ot["points"]),
        ot_points_sd=float(ot["points_sd"]), ot_margin_sd=float(ot["margin_sd"]), ot_home_win=float(ot["home_win"]),
        ot_tie_ratio=float(ot["tie_ratio"]), ot_ties=int(ot["ties"]), ot_games=int(ot["games"]),
        blowout_threshold=float(c["blowout"]["threshold"]))


def _no_rest() -> dict:
    return {side: {"rest_days": None, "b2b": None, "three_in_four": None} for side in ("home", "away")}


@dataclass(frozen=True, eq=False)
class TeamProjection:
    """Lo esperado de un partido. Si `status` no es "ok", `reason` dice por qué y no hay ninguna probabilidad."""
    status: str                          # ok | muestra_insuficiente | sin_datos | sin_modelo
    reason: str
    home_id: int = 0
    away_id: int = 0
    n_home: int = 0                      # partidos con datos de cada equipo antes de este
    n_away: int = 0
    n_games: int = 0                     # partidos distintos de la muestra
    pace: float = NAN                    # posesiones por equipo en 48 minutos
    pace_se: float = NAN                 # error de esa media (no la variación de un partido: eso es `params.pace_sd`)
    ppp_home: float = NAN                # puntos por posesión
    ppp_away: float = NAN
    mu_home: float = NAN                 # puntos en tiempo reglamentario
    mu_away: float = NAN
    se_home: float = NAN
    se_away: float = NAN
    rest: dict = field(default_factory=_no_rest)
    params: Optional[TeamParams] = None
    model: str = MODEL

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def _regulation(self, scope: str, variable: str) -> Tuple[float, float]:
        if scope not in SCOPES or variable not in VARIABLES:
            raise ValueError(f"alcance o variable desconocidos: {scope!r}, {variable!r}")
        p, idx = self.params, list(SCOPES[scope])
        share = float(p.shares[idx].sum())
        var_total, var_margin = float(p.cov_total[np.ix_(idx, idx)].sum()), float(p.cov_margin[np.ix_(idx, idx)].sum())
        if variable == "total":
            return share * (self.mu_home + self.mu_away), float(np.sqrt(var_total))
        if variable == "margin":
            return share * (self.mu_home - self.mu_away), float(np.sqrt(var_margin))
        # local = (total + margen) / 2: su varianza sale de las dos, no de suponer que los dos marcadores van aparte
        return share * (self.mu_home if variable == "home" else self.mu_away), float(np.sqrt((var_total + var_margin) / 4.0))

    def _overtime(self, variable: str) -> Tuple[float, float]:
        """(puntos que añade una prórroga, su desviación) al total o a un equipo."""
        p = self.params
        if variable == "total":
            return p.ot_points, p.ot_points_sd
        return p.ot_points / 2.0, float(np.sqrt(p.ot_points_sd ** 2 + p.ot_margin_sd ** 2) / 2.0)

    def _tie(self) -> Tuple[float, float]:
        """(probabilidad de empate a los 48 minutos, parte de los finales por 1 o 2 puntos que acaba en empate)."""
        mean, sd = self._regulation("regulation", "margin")
        cdf = norm.cdf((np.array([-NEAR, -0.5, 0.5, NEAR]) - mean) / sd)
        curve, near = float(cdf[2] - cdf[1]), float((cdf[1] - cdf[0]) + (cdf[3] - cdf[2]))
        moved = min(max(self.params.ot_tie_ratio - 1.0, 0.0) * curve, near)        # nunca menos empates que la curva
        return curve + moved, (moved / near if near > 0 else 0.0)

    def _margin_above(self, lines: np.ndarray) -> np.ndarray:
        """P(margen de los 48 minutos > línea) sin contar los partidos empatados."""
        mean, sd = self._regulation("regulation", "margin")
        moved = self._tie()[1]
        edges = np.array([-np.inf, -NEAR, -0.5, 0.5, NEAR, np.inf])
        keep = np.array([1.0, 1.0 - moved, 0.0, 1.0 - moved, 1.0])                  # lo que queda de cada tramo
        low = np.maximum(np.asarray(lines, float)[..., None], edges[:-1])
        mass = norm.cdf((edges[1:] - mean) / sd) - norm.cdf((low - mean) / sd)
        return (keep * np.clip(mass, 0.0, None)).sum(axis=-1)

    def tie_prob(self) -> Optional[float]:
        """Probabilidad de acabar empatados los 48 minutos (y de que haya prórroga)."""
        return self._tie()[0] if self.ok else None

    def moments(self, scope: str, variable: str) -> Optional[Tuple[float, float]]:
        """(media, desviación) de `variable` (total, margin = local − visitante, home, away) en `scope`."""
        if not self.ok:
            return None
        mean, sd = self._regulation(scope, variable)
        if scope != "game" or variable == "margin":
            return mean, sd
        tie = self.tie_prob()
        extra, extra_sd = self._overtime(variable)
        return mean + tie * extra, float(np.sqrt(sd ** 2 + tie * extra_sd ** 2 + tie * (1.0 - tie) * extra ** 2))

    def prob_over(self, scope: str, variable: str, line):
        """P(variable > line), para una línea o un vector de líneas. Pensado para líneas de medio punto. En "game" cuenta
        la prórroga; en lo demás no."""
        if not self.ok:
            return None
        mean, sd = self._regulation(scope, variable)
        lines = np.asarray(line, float)
        above = norm.sf((lines - mean) / sd)
        if scope in ("game", "regulation") and variable == "margin":
            p, tie = self.params, self.tie_prob()
            above = self._margin_above(lines)
            if scope == "regulation":
                above = above + tie * (lines < 0)                   # empatados: margen 0
            else:
                # nadie acaba empatado: esa parte se reparte según quién gana la prórroga y por cuánto
                longer = lambda x: norm.sf(x / p.ot_margin_sd) / norm.sf(0.5 / p.ot_margin_sd)  # noqa: E731
                extra_time = np.where(lines > 0, p.ot_home_win * longer(np.maximum(lines, 0.5)),
                                      p.ot_home_win + (1.0 - p.ot_home_win) * (1.0 - longer(np.maximum(-lines, 0.5))))
                above = above + tie * extra_time
        elif scope == "game":
            tie = self.tie_prob()
            extra, extra_sd = self._overtime(variable)
            if variable == "total":
                above = (1.0 - tie) * above + tie * norm.sf((lines - mean - extra) / np.sqrt(sd ** 2 + extra_sd ** 2))
            else:
                # empatados, los dos equipos llevan la mitad del total: esos partidos salen de la curva del equipo por
                # ahí y vuelven con los puntos de la prórroga
                middle, half_sd = self._regulation("regulation", "total")
                middle, half_sd = middle / 2.0, half_sd / 2.0
                above = (above - tie * norm.sf((lines - middle) / half_sd)
                         + tie * norm.sf((lines - middle - extra) / np.sqrt(half_sd ** 2 + extra_sd ** 2)))
        return float(above) if np.ndim(line) == 0 else above

    def _three_way(self, scope: str) -> Tuple[float, float, float]:
        """(gana el local, empate, gana el visitante) al acabar `scope`, sin prórroga."""
        if scope == "regulation":
            home, draw = float(self._margin_above(np.array(0.5))), self.tie_prob()
            return home, draw, 1.0 - home - draw
        mean, sd = self._regulation(scope, "margin")
        home, away = float(norm.sf((0.5 - mean) / sd)), float(norm.cdf((-0.5 - mean) / sd))
        return home, 1.0 - home - away, away

    def market_prob(self, family: str, scope: str, side: str, line: Optional[float]) -> Optional[float]:
        """Misma firma que `sports.simple_model.market_prob`. None si el motor no cubre ese mercado."""
        if not self.ok or scope not in SCOPES:
            return None
        if family == "moneyline":
            if scope != "game" or side not in ("home", "away"):
                return None                                    # sin empate posible solo en el partido entero
            home = self.prob_over("game", "margin", 0.5)
            return home if side == "home" else 1.0 - home
        if family in ("match_3way", "draw_no_bet"):
            if scope == "game":
                return None                                    # con prórroga nadie empata: ese mercado es el de arriba
            home, draw, away = self._three_way(scope)
            if family == "match_3way":
                return {"home": home, "draw": draw, "away": away}.get(side)
            return {"home": home / (home + away), "away": away / (home + away)}.get(side)
        if line is None:
            return None
        if family == "spread" and side in ("home", "away"):
            home_line = line if side == "home" else -line
            cover = self.prob_over(scope, "margin", -home_line)
            return cover if side == "home" else 1.0 - cover
        if family in TEAM_TOTALS and side in ("over", "under"):
            over = self.prob_over(scope, TEAM_TOTALS[family], line)
            return over if side == "over" else 1.0 - over
        return None

    def blowout(self, threshold: Optional[float] = None) -> Optional[dict]:
        """Probabilidad de que un equipo llegue al último cuarto ganando por `threshold` puntos o más."""
        if not self.ok:
            return None
        p = self.params
        threshold = float(p.blowout_threshold if threshold is None else threshold)
        mean = float(p.shares[:3].sum()) * (self.mu_home - self.mu_away)
        sd = float(np.sqrt(p.cov_margin[:3, :3].sum()))
        home, away = float(norm.sf((threshold - 0.5 - mean) / sd)), float(norm.cdf((-threshold + 0.5 - mean) / sd))
        return {"threshold": threshold, "after": "q3", "home": home, "away": away, "any": home + away}

    def draw(self, n: int, seed: Optional[int] = None) -> Optional[Dict[str, np.ndarray]]:
        """`n` partidos enteros sorteados: posesiones, puntos de cada equipo por cuarto y marcador final con prórroga."""
        if not self.ok:
            return None
        p, rng = self.params, np.random.default_rng(seed)
        joint = np.block([[p.cov_total, p.pace_cov_total[:, None]], [p.pace_cov_total[None, :], np.array([[p.pace_sd ** 2]])]])
        totals = rng.multivariate_normal(np.r_[p.shares * (self.mu_home + self.mu_away), self.pace], joint, size=n, method="eigh")
        margins = rng.multivariate_normal(p.shares * (self.mu_home - self.mu_away), p.cov_margin, size=n, method="eigh")
        home = np.maximum(np.rint((totals[:, :4] + margins) / 2.0), 0.0)
        away = np.maximum(np.rint((totals[:, :4] - margins) / 2.0), 0.0)
        behind = home.sum(axis=1) - away.sum(axis=1)
        late = (np.abs(behind) >= 1) & (np.abs(behind) < NEAR) & (rng.random(n) < self._tie()[1])
        home[:, 3] += np.where(late & (behind < 0), -behind, 0.0)        # el que pierde por 1 o 2 empata al final
        away[:, 3] += np.where(late & (behind > 0), behind, 0.0)
        home_final, away_final = home.sum(axis=1), away.sum(axis=1)
        tied = home_final == away_final
        k = int(tied.sum())
        # la diferencia final de una prórroga sale de la misma curva que usa la fórmula: una normal que no baja de medio punto
        gap = np.maximum(np.rint(p.ot_margin_sd * norm.isf(rng.random(k) * norm.sf(0.5 / p.ot_margin_sd))), 1.0)
        loser = np.maximum(np.rint((rng.normal(p.ot_points, p.ot_points_sd, k) - gap) / 2.0), 0.0)
        home_wins = rng.random(k) < p.ot_home_win
        home_final[tied] += loser + gap * home_wins
        away_final[tied] += loser + gap * ~home_wins
        return {"possessions": totals[:, 4], "home_quarters": home, "away_quarters": away, "home_final": home_final,
                "away_final": away_final, "overtime": tied}

    def environment(self) -> dict:
        """El partido que le espera a cada jugador, para el motor de jugadores. Puntos, total y margen: en 48 minutos."""
        out = {"model": self.model, "status": self.status, "reason": self.reason,
               "games": {"home": self.n_home, "away": self.n_away}, "rest": self.rest}
        if not self.ok:
            return {**out, **dict.fromkeys(("possessions", "possessions_sd", "possessions_se", "points", "points_sd", "total",
                                            "margin", "home_win", "overtime", "overtime_basis", "blowout"))}
        p = self.params
        total, margin = self.moments("regulation", "total"), self.moments("regulation", "margin")
        return {**out, "possessions": self.pace, "possessions_sd": p.pace_sd, "possessions_se": self.pace_se,
                "points": {"home": self.mu_home, "away": self.mu_away}, "points_sd": self.moments("regulation", "home")[1],
                "total": {"mean": total[0], "sd": total[1]}, "margin": {"mean": margin[0], "sd": margin[1]},
                "home_win": self.market_prob("moneyline", "game", "home", None), "overtime": self.tie_prob(),
                "overtime_basis": {"ties": p.ot_ties, "games": p.ot_games, "ratio": p.ot_tie_ratio},
                "blowout": self.blowout()}


# ----------------------------------------------------------------------------- datos

def _naive(when) -> pd.Timestamp:
    ts = pd.Timestamp(when)
    return ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts


def _days(times) -> np.ndarray:
    return np.asarray((pd.DatetimeIndex(times) - pd.Timestamp("2000-01-01")) / pd.Timedelta(days=1), float)


def season_rows(team_game: pd.DataFrame, as_of) -> pd.DataFrame:
    """Filas de `team_game` (Gold) que el motor puede usar: partidos de modelo de la temporada en curso, anteriores a
    `as_of` y con sus datos. A la fila que le falta un dato se la deja fuera: nunca cuenta como cero.

    La temporada en curso es la más reciente de toda la tabla, se mire la fecha que se mire: la misma regla que el modelo
    publicado (`sports.compare.season_games`). La primera noche de una temporada no se contesta con la anterior."""
    t = team_game.copy()
    t["start_utc"] = pd.to_datetime(t["start_utc"])
    t = t[pd.to_numeric(t["in_model"], errors="coerce") == 1]
    if "season_num" in t.columns and t["season_num"].notna().any():
        t = t[t["season_num"] == t["season_num"].max()]
    t = t[t["start_utc"] < _naive(as_of)]
    for col in NEEDED + ("game_id", "team_id", "opp_id", "is_home"):
        t[col] = pd.to_numeric(t[col], errors="coerce")
    t = t.dropna(subset=list(NEEDED) + ["game_id", "team_id", "opp_id", "is_home"])
    t = t[(t["minutes"] > 0) & (t["poss"] > 0) & (t["opp_poss"] > 0)]
    t = t.astype({"game_id": int, "team_id": int, "opp_id": int})
    t["game_poss"] = (t["poss"] + t["opp_poss"]) / 2.0                              # las posesiones del partido
    t["pace48"] = t["game_poss"] * REGULATION_MINUTES * 5.0 / t["minutes"]          # `minutes` suma a los cinco en pista
    return t.sort_values(["start_utc", "game_id", "is_home"]).reset_index(drop=True)


def rest_flags(team_game: pd.DataFrame, team_id: int, as_of, timezone: str) -> dict:
    """Descanso de un equipo antes de un partido que empieza en `as_of`: días completos sin jugar, si jugó ayer y si es su
    tercer partido en cuatro noches. Mira solo hacia atrás, con todos los partidos de la tabla (quien llama responde de que
    estén todos). Sin partidos anteriores, nulo."""
    mine = pd.to_numeric(team_game["team_id"], errors="coerce") == int(team_id)
    start, now = pd.to_datetime(team_game.loc[mine, "start_utc"]), _naive(as_of)
    before = start[start < now]
    if before.empty:
        return {"rest_days": None, "b2b": None, "three_in_four": None}
    local_day = lambda s: s.tz_localize("UTC").tz_convert(timezone).tz_localize(None).normalize()  # noqa: E731
    today, days = local_day(now), local_day(pd.DatetimeIndex(before))
    rest = int((today - days.max()).days) - 1
    return {"rest_days": rest, "b2b": rest == 0, "three_in_four": int(((today - days).days <= 3).sum()) + 1 >= 3}


def _sample(rows: pd.DataFrame, home_id: int, away_id: int, last_n: int) -> Tuple[pd.DataFrame, np.ndarray]:
    """Los últimos `last_n` partidos de cada equipo (las dos filas de cada uno) y cuántos partidos atrás queda cada fila."""
    ago: Dict[int, list] = {}
    for team in (home_id, away_id):
        for i, game in enumerate(rows.loc[rows["team_id"] == team, "game_id"].to_numpy()[::-1][:last_n]):
            ago.setdefault(int(game), []).append(i)
    rank = {game: float(np.mean(v)) for game, v in ago.items()}                     # entre ellos: la media de los dos
    sample = rows[rows["game_id"].isin(rank)]
    return sample, sample["game_id"].map(rank).to_numpy(float)


def _pace_levels(league: pd.DataFrame, when, as_of, half_life_days: float) -> Tuple[np.ndarray, float]:
    """log del ritmo de la liga alrededor de cada fecha de `when` (partidos de antes y de después) y el de hoy (solo de
    antes). El ritmo de la liga cambia durante la temporada y se mide con poco ruido."""
    y = league["pace48"].to_numpy(float)
    if half_life_days <= 0:
        return np.full(len(when), np.log(y.mean())), float(np.log(y.mean()))
    t = _days(league["start_utc"])
    near = 0.5 ** (np.abs(_days(when)[:, None] - t[None, :]) / half_life_days)
    today = 0.5 ** ((_days([_naive(as_of)])[0] - t) / half_life_days)
    return np.log(near @ y / near.sum(axis=1)), float(np.log(today @ y / today.sum()))


def _ridge(phi: float, tau: float) -> float:
    """Freno de un efecto que en la liga se separa `tau` del promedio, con ruido `phi`: el de un prior normal."""
    return float(min(phi / max(tau ** 2, 1e-12), MAX_RIDGE))


def _fit_pace(games: pd.DataFrame, weights, levels, level_now: float, home_id: int, away_id: int, p: TeamParams):
    teams = pd.Index(np.unique(np.r_[games["team_id"], games["opp_id"], home_id, away_id]))
    n, r = len(games), np.arange(len(games))
    X = sp.csr_matrix((np.ones(2 * n), (np.r_[r, r], np.r_[teams.get_indexer(games["team_id"]), teams.get_indexer(games["opp_id"])])),
                      shape=(n, len(teams)))
    fit = fit_counts(X, games["pace48"].to_numpy(float), weights, np.full(len(teams), _ridge(p.pace_phi, p.pace_tau)), levels)
    today = np.zeros((1, len(teams)))
    today[0, teams.get_indexer([home_id, away_id])] = 1.0
    return float(np.exp(fit.log_mean(today, level_now)[0])), float(fit.covariance(today)[0, 0])


def _fit_efficiency(sample: pd.DataFrame, weights, level: float, home_id: int, away_id: int, p: TeamParams):
    teams = pd.Index(np.unique(np.r_[sample["team_id"], sample["opp_id"], home_id, away_id]))
    n, k, r = len(sample), len(teams), np.arange(len(sample))
    X = sp.hstack([sp.csr_matrix((np.ones(n), (r, teams.get_indexer(sample["team_id"]))), shape=(n, k)),
                   sp.csr_matrix((np.ones(n), (r, teams.get_indexer(sample["opp_id"]))), shape=(n, k))]).tocsr()
    venue = np.where(sample["is_home"].to_numpy(float) == 1, 0.5, -0.5)
    offset = np.log(sample["game_poss"].to_numpy(float)) + level + p.eff_edge * venue
    ridge = np.r_[np.full(k, _ridge(p.eff_phi, p.eff_tau_attack)), np.full(k, _ridge(p.eff_phi, p.eff_tau_defence))]
    fit = fit_counts(X, sample["pts"].to_numpy(float), weights, ridge, offset, sample["game_id"].to_numpy())
    h, a = teams.get_indexer([home_id, away_id])
    today = np.zeros((2, 2 * k))
    today[0, [h, k + a]] = 1.0                                   # ataque del local contra defensa del visitante
    today[1, [a, k + h]] = 1.0
    return np.exp(fit.log_mean(today, level + p.eff_edge * np.array([0.5, -0.5]))), fit.covariance(today)


def project(team_game: pd.DataFrame, home_id: int, away_id: int, as_of, params: Optional[TeamParams] = None,
            min_games: Optional[int] = None) -> TeamProjection:
    """Lo esperado de local contra visitante con los partidos de `team_game` (Gold) anteriores a `as_of`.

    `params`: los valores típicos; sin ellos, los de `config/sports/nba_team.toml`. `min_games`: para medir se puede pedir
    menos muestra que para publicar."""
    p = params or load_params()
    need = int(p.min_games if min_games is None else min_games)
    home_id, away_id = int(home_id), int(away_id)
    rows = season_rows(team_game, as_of)
    known = dict(home_id=home_id, away_id=away_id, n_home=int((rows["team_id"] == home_id).sum()),
                 n_away=int((rows["team_id"] == away_id).sum()), params=p,
                 rest={"home": rest_flags(team_game, home_id, as_of, p.timezone),
                       "away": rest_flags(team_game, away_id, as_of, p.timezone)})
    if rows.empty:
        return TeamProjection("sin_datos", "no hay partidos anteriores de esta temporada con sus datos", **known)
    if min(known["n_home"], known["n_away"]) < need:
        return TeamProjection("muestra_insuficiente", f"menos de {need} partidos con datos de algún equipo "
                              f"(local {known['n_home']}, visitante {known['n_away']})", **known)
    sample, ago = _sample(rows, home_id, away_id, p.last_n)
    weights = 0.5 ** (ago / p.half_life_games)
    first = ~sample["game_id"].duplicated().to_numpy()                              # una fila por partido, para el ritmo
    games = sample[first]
    levels, level_now = _pace_levels(rows[~rows["game_id"].duplicated()], games["start_utc"], as_of, p.pace_level_half_life_days)
    eff_level = float(np.log(rows["pts"].sum() / rows["game_poss"].sum()))
    try:
        pace, pace_var = _fit_pace(games, weights[first], levels, level_now, home_id, away_id, p)
        ppp, ppp_cov = _fit_efficiency(sample, weights, eff_level, home_id, away_id, p)
    except CountFitError as e:
        return TeamProjection("sin_modelo", f"la regresión no dio una solución fiable ({e})", **known)
    mu, se = pace * ppp, pace * ppp * np.sqrt(pace_var + np.diag(ppp_cov))
    return TeamProjection("ok", f"ritmo × eficiencia con los últimos {p.last_n} partidos de cada equipo "
                          f"({len(games)} partidos distintos)", n_games=len(games), pace=pace,
                          pace_se=pace * float(np.sqrt(pace_var)), ppp_home=float(ppp[0]), ppp_away=float(ppp[1]),
                          mu_home=float(mu[0]), mu_away=float(mu[1]), se_home=float(se[0]), se_away=float(se[1]), **known)
