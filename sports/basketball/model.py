# sports/basketball/model.py
"""Modelo NBA de equipo (Fase 2A-1): puntos esperados = posesiones esperadas × eficiencia esperada.

Ajuste (solo partidos que empezaron antes de `as_of`, con `in_model`):
- Eficiencia por 100 posesiones de cada fila de `team_game` (puntos de tiempo reglamentario / posesiones de tiempo
  reglamentario) = media + ataque propio + defensa rival + ventaja local (±½) + back-to-back propio + back-to-back del
  rival. Ritmo de cada partido = media + ritmo local + ritmo visitante.
- Regresión ridge ponderada: peso 0,5^(días de antigüedad / vida media); el ridge contrae ataque, defensa y ritmo de
  cada equipo hacia la media de liga (sin temporada previa descargada, la media de liga es el único ancla). Ventaja
  local y back-to-back se estiman desde los datos (penalización mínima).
- Descanso sin dato (`b2b` nulo en Gold: no se conoce el partido anterior del equipo) no es «descansado»: esa fila
  entra con el valor neutro, la parte de partidos en back-to-back entre los que sí traen el dato (`Ratings.b2b_rate`),
  así no mueve el efecto del descanso; `Ratings.b2b_unknown` dice cuántas filas llegaron así. Al proyectar, igual.
- Dispersión: covarianza 2×2 de los residuos (dentro de la muestra) de los marcadores de tiempo reglamentario, con la
  misma ponderación, corregida por grados de libertad efectivos (traza del ridge, n de Kish; tope ×1,5) y mezclada con
  una dispersión NBA típica que pesa como 30 partidos, para que pocos datos no den intervalos absurdos.

Simulación: marcadores reglamentarios normales correlacionados, redondeados; empate → prórrogas de 5 minutos (media y
varianza escaladas por 5/48) hasta desempatar. Ganador, hándicap y totales incluyen la prórroga, como en las casas.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Optional

import numpy as np
import pandas as pd

REG_MINUTES = 48.0
ON_COURT = 5           # Gold guarda minutos de equipo: 5 jugadores × minutos de partido (240 sin prórroga)
FIXED_PENALTY = 1e-3   # ventaja local y back-to-back: casi sin contracción
MAX_OT = 8
PRIOR_COV = np.array([[150.0, 40.0], [40.0, 150.0]])   # dispersión típica NBA (puntos reglamentarios) si hay pocos datos
PRIOR_GAMES = 30.0     # peso, en partidos, de esa dispersión a priori
MAX_DOF_FACTOR = 1.5


@dataclass
class Ratings:
    mu: float                       # eficiencia media (puntos por 100 posesiones, cancha neutral)
    pace_mu: float                  # posesiones medias de tiempo reglamentario
    hca: float                      # ventaja local total (local +½, visitante −½)
    b2b: float                      # efecto de jugar en back-to-back sobre la propia eficiencia
    opp_b2b: float                  # efecto sobre la propia eficiencia de que el rival juegue en back-to-back
    off: Dict[int, float]
    deff: Dict[int, float]
    pace: Dict[int, float]
    cov: np.ndarray                 # covarianza de residuos (local, visitante), puntos de tiempo reglamentario
    n_games: int
    games_by_team: Dict[int, int] = field(default_factory=dict)
    as_of: Optional[datetime] = None
    b2b_rate: float = 0.0           # parte de las filas con dato que son back-to-back: lo que vale «descanso sin dato»
    b2b_unknown: int = 0            # filas de entrenamiento sin dato de descanso


def _flag(value, unknown: float = 0.0) -> float:
    """1 si es back-to-back, 0 si no, y `unknown` si el dato falta."""
    try:
        if value is None or pd.isna(value):
            return unknown
    except (TypeError, ValueError):
        return unknown
    return 1.0 if bool(value) else 0.0


def training_frame(team_game: pd.DataFrame, as_of) -> pd.DataFrame:
    """Filas de partidos que empezaron antes de `as_of`, aptos para el modelo, con el back-to-back del rival."""
    tg = team_game.copy()
    tg["start_utc"] = pd.to_datetime(tg["start_utc"])
    as_of = pd.Timestamp(as_of)
    keep = (tg["start_utc"] < as_of) & (tg["in_model"].astype(float) == 1)
    for col in ("pts_reg", "opp_pts_reg", "poss", "opp_poss"):
        keep &= tg[col].notna()
    tg = tg[keep].copy()
    opp_b2b = tg[["game_id", "team_id", "b2b"]].rename(columns={"team_id": "opp_id", "b2b": "opp_b2b"})
    tg = tg.merge(opp_b2b, on=["game_id", "opp_id"], how="left")
    game_minutes = (tg["minutes"].astype(float) / ON_COURT).where(tg["minutes"].notna() & (tg["minutes"] > 0), REG_MINUTES)
    tg["poss_reg"] = (tg["poss"].astype(float) + tg["opp_poss"].astype(float)) / 2 * REG_MINUTES / game_minutes
    tg["eff"] = 100 * tg["pts_reg"].astype(float) / tg["poss_reg"]
    tg["age_days"] = (as_of - tg["start_utc"]).dt.total_seconds() / 86400
    return tg.reset_index(drop=True)


def _weights(age_days: np.ndarray, half_life: float) -> np.ndarray:
    return np.power(0.5, age_days / float(half_life))


def _solve(X: np.ndarray, y: np.ndarray, w: np.ndarray, penalty: np.ndarray) -> np.ndarray:
    A = X.T @ (X * w[:, None]) + np.diag(penalty)
    return np.linalg.solve(A, X.T @ (w * y))


def fit_ratings(team_game: pd.DataFrame, as_of, half_life: float, ridge: float) -> Ratings:
    """Ajusta el modelo con los partidos anteriores a `as_of`."""
    tg = training_frame(team_game, as_of)
    teams = sorted(set(tg["team_id"].astype(int)) | set(tg["opp_id"].astype(int)))
    idx = {t: i for i, t in enumerate(teams)}
    k = len(teams)
    if tg.empty:
        return Ratings(mu=112.0, pace_mu=99.0, hca=0.0, b2b=0.0, opp_b2b=0.0, off={}, deff={}, pace={},
                       cov=PRIOR_COV.copy(), n_games=0, as_of=pd.Timestamp(as_of))
    w = _weights(tg["age_days"].to_numpy(float), half_life)

    # eficiencia: [ataque k | defensa k | local | b2b | b2b rival]
    n = len(tg)
    X = np.zeros((n, 2 * k + 3))
    rows = np.arange(n)
    X[rows, tg["team_id"].map(idx).to_numpy()] = 1.0
    X[rows, k + tg["opp_id"].map(idx).to_numpy()] = 1.0
    X[:, 2 * k] = np.where(tg["is_home"].astype(float) == 1, 0.5, -0.5)
    own = np.array([_flag(v, np.nan) for v in tg["b2b"]])
    known = ~np.isnan(own)
    rate = float(np.average(own[known], weights=w[known])) if known.any() and w[known].sum() > 0 else 0.0
    X[:, 2 * k + 1] = np.where(known, own, rate)                 # sin dato de descanso: ni descansado ni cansado
    X[:, 2 * k + 2] = [_flag(v, rate) for v in tg["opp_b2b"]]
    y = tg["eff"].to_numpy(float)
    mu = float(np.average(y, weights=w))
    pen = np.r_[np.full(2 * k, float(ridge)), np.full(3, FIXED_PENALTY)]
    beta = _solve(X, y - mu, w, pen)
    # parámetros efectivos (traza de la matriz sombrero del ridge) y filas efectivas (Kish)
    A_inv = np.linalg.inv(X.T @ (X * w[:, None]) + np.diag(pen))
    p_eff = float(np.einsum("ij,jk,ik->", X * w[:, None], A_inv, X)) + 1.0
    n_eff = float(w.sum() ** 2 / (w ** 2).sum())

    # ritmo: una fila por partido (la del local)
    home = tg[tg["is_home"].astype(float) == 1].reset_index(drop=True)
    wh = _weights(home["age_days"].to_numpy(float), half_life)
    P = np.zeros((len(home), k))
    P[np.arange(len(home)), home["team_id"].map(idx).to_numpy()] = 1.0
    P[np.arange(len(home)), home["opp_id"].map(idx).to_numpy()] += 1.0
    yp = home["poss_reg"].to_numpy(float)
    pace_mu = float(np.average(yp, weights=wh)) if len(home) else 99.0
    gamma = _solve(P, yp - pace_mu, wh, np.full(k, float(ridge))) if len(home) else np.zeros(k)

    r = Ratings(mu=mu, pace_mu=pace_mu, hca=float(beta[2 * k]), b2b=float(beta[2 * k + 1]),
                opp_b2b=float(beta[2 * k + 2]), off={t: float(beta[i]) for t, i in idx.items()},
                deff={t: float(beta[k + i]) for t, i in idx.items()}, pace={t: float(gamma[i]) for t, i in idx.items()},
                cov=np.eye(2), n_games=int(len(home)),
                games_by_team=tg.groupby("team_id").size().astype(int).to_dict(), as_of=pd.Timestamp(as_of),
                b2b_rate=rate, b2b_unknown=int((~known).sum()))

    # residuos de marcador frente a lo esperado antes del partido
    if len(home):
        away = tg[tg["is_home"].astype(float) == 0][["game_id", "b2b"]].rename(columns={"b2b": "away_b2b"})
        g = home.merge(away, on="game_id", how="left")
        eh, ea, _ = expected_points_vec(r, g["team_id"], g["opp_id"], g["b2b"], g["away_b2b"])
        exp = np.c_[eh, ea]
        res = np.c_[g["pts_reg"].to_numpy(float), g["opp_pts_reg"].to_numpy(float)] - exp
        wg = _weights(g["age_days"].to_numpy(float), half_life)
        cov = np.cov(res.T, aweights=wg) if len(g) > 2 else PRIOR_COV.copy()
        dof = n_eff / (n_eff - p_eff) if n_eff > p_eff else MAX_DOF_FACTOR
        cov = cov * min(max(dof, 1.0), MAX_DOF_FACTOR)
        games_eff = n_eff / 2
        cov = (games_eff * cov + PRIOR_GAMES * PRIOR_COV) / (games_eff + PRIOR_GAMES) + np.eye(2) * 1e-6
        if not np.all(np.linalg.eigvalsh(cov) > 0):
            cov = np.diag(np.diag(cov)) + np.eye(2) * 1e-3
        r.cov = cov
    return r


def expected_points(r: Ratings, home_id: int, away_id: int, home_b2b=None, away_b2b=None):
    """(puntos local, puntos visitante, posesiones) de tiempo reglamentario. Equipo sin datos = media de liga;
    descanso sin dato (None o nulo) = el valor neutro del ajuste, no «descansado»."""
    hb, ab = _flag(home_b2b, r.b2b_rate), _flag(away_b2b, r.b2b_rate)
    h, a = int(home_id), int(away_id)
    poss = r.pace_mu + r.pace.get(h, 0.0) + r.pace.get(a, 0.0)
    eff_h = r.mu + r.off.get(h, 0.0) + r.deff.get(a, 0.0) + r.hca / 2 + r.b2b * hb + r.opp_b2b * ab
    eff_a = r.mu + r.off.get(a, 0.0) + r.deff.get(h, 0.0) - r.hca / 2 + r.b2b * ab + r.opp_b2b * hb
    return poss * eff_h / 100, poss * eff_a / 100, poss


def expected_points_vec(r: Ratings, home_ids, away_ids, home_b2b, away_b2b):
    """Versión vectorizada de `expected_points` (mismas reglas)."""
    h = np.asarray([int(x) for x in home_ids])
    a = np.asarray([int(x) for x in away_ids])
    hb = np.array([_flag(v, r.b2b_rate) for v in home_b2b])
    ab = np.array([_flag(v, r.b2b_rate) for v in away_b2b])
    get = lambda d, ids: np.array([d.get(int(i), 0.0) for i in ids])  # noqa: E731
    poss = r.pace_mu + get(r.pace, h) + get(r.pace, a)
    eff_h = r.mu + get(r.off, h) + get(r.deff, a) + r.hca / 2 + r.b2b * hb + r.opp_b2b * ab
    eff_a = r.mu + get(r.off, a) + get(r.deff, h) - r.hca / 2 + r.b2b * ab + r.opp_b2b * hb
    return poss * eff_h / 100, poss * eff_a / 100, poss


@dataclass
class SimResult:
    home_reg: np.ndarray
    away_reg: np.ndarray
    home_pts: np.ndarray
    away_pts: np.ndarray

    @property
    def total(self) -> np.ndarray:
        return self.home_pts + self.away_pts

    @property
    def margin(self) -> np.ndarray:
        return self.home_pts - self.away_pts

    @property
    def p_home(self) -> float:
        return float(np.mean(self.home_pts > self.away_pts))

    @property
    def p_away(self) -> float:
        return float(np.mean(self.away_pts > self.home_pts))

    @property
    def p_overtime(self) -> float:
        return float(np.mean(self.home_reg == self.away_reg))

    def prob_cover(self, home_line: float) -> float:
        """P(local + línea > visitante); p. ej. línea −5,5 = el local gana por 6 o más."""
        return float(np.mean(self.home_pts + home_line > self.away_pts))

    def prob_over(self, line: float) -> float:
        return float(np.mean(self.total > line))

    def prob_team_over(self, side: str, line: float) -> float:
        pts = self.home_pts if side == "home" else self.away_pts
        return float(np.mean(pts > line))


def simulate(mu_home: float, mu_away: float, cov: np.ndarray, n: int, seed: int, ot_share: float) -> SimResult:
    """`n` partidos: marcadores reglamentarios correlacionados (redondeados) y prórrogas hasta desempatar."""
    rng = np.random.default_rng(seed)
    reg = np.rint(rng.multivariate_normal([mu_home, mu_away], cov, size=int(n)))
    home_reg, away_reg = reg[:, 0], reg[:, 1]
    home, away = home_reg.copy(), away_reg.copy()
    ot_cov = cov * ot_share
    tied = home == away
    for _ in range(MAX_OT):
        if not tied.any():
            break
        extra = np.rint(rng.multivariate_normal([mu_home * ot_share, mu_away * ot_share], ot_cov, size=int(tied.sum())))
        home[tied] += np.maximum(extra[:, 0], 0)
        away[tied] += np.maximum(extra[:, 1], 0)
        tied = home == away
    if tied.any():                      # tras MAX_OT prórrogas (prácticamente imposible): moneda al aire
        coin = rng.random(int(tied.sum())) < 0.5
        home[np.where(tied)[0][coin]] += 1
        away[np.where(tied)[0][~coin]] += 1
    return SimResult(home_reg=home_reg, away_reg=away_reg, home_pts=home, away_pts=away)
