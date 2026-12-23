# sports/basketball/team_typical.py
"""Valores típicos del motor de equipos NBA (`sports/basketball/team_engine.py`), medidos con partidos anteriores.

Dos medidas, las dos solo con los partidos que se le pasan (quien llama decide hasta qué fecha):

- `measure_strength`: cuánto se separan de verdad los equipos de la liga en ritmo, ataque y defensa, y cuánto ruido tiene
  un partido. Es un Bayes empírico: se ajusta la liga entera con un freno, se mira cuánto se separan los equipos una vez
  descontado lo que es ruido, y con eso se vuelve a calcular el freno, hasta que no cambia. De ahí sale el freno del
  motor (ruido / separación²) sin elegirlo a mano.
- `measure_distribution`: el reparto de los puntos por cuartos, y cuánto falló el motor en el total y en el margen de
  cada cuarto en partidos que predijo sin haberlos visto. Esa es la dispersión que usan sus probabilidades. También
  cuenta los empates a 48 minutos de la liga frente a los que da la curva normal del margen, y mide las prórrogas.

Las dos medidas valen igual para otras medias: con las del modelo publicado en `pool` sale la dispersión del paso 1
(`sports/basketball/team_markets.py`).
"""
from __future__ import annotations

import dataclasses
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.linalg import cho_solve
from scipy.stats import norm

from core.count_regression import fit_counts
from sports.basketball.team_engine import MAX_RIDGE, QUARTERS, TeamParams

FREE = 1e-6                    # freno de lo que no se contrae (nivel, ventaja de local)
ITERATIONS = 40
TOLERANCE = 1e-10
MIN_OVERTIMES = 5              # con menos partidos empatados se dejan los valores de prórroga que ya había
OT_HOME_PRIOR_GAMES = 20.0     # prórrogas «de liga» al 50 % que acompañan a las observadas
OT_TIE_PRIOR = 10.0            # empates «de liga» que acompañan a los vistos y a los de la curva (como el modelo de hoy en hockey)
OPP_QUARTERS = tuple(f"opp_{q}" for q in QUARTERS)


def _spread(X, y, offset, groups, free: int, blocks: List[Tuple[int, int]], start: float) -> Tuple[np.ndarray, List[float], float]:
    """Ajuste de la liga con freno por bloques. Devuelve (efectos, separación de cada bloque, ruido).

    En cada vuelta: separación² = media de (efecto² + su incertidumbre); ruido = error² / esperado, por dato útil."""
    tau2, phi = [start ** 2] * len(blocks), 1.0
    for _ in range(ITERATIONS):
        ridge = np.full(X.shape[1], FREE)
        for (a, b), t2 in zip(blocks, tau2):
            ridge[a:b] = min(phi / max(t2, 1e-12), MAX_RIDGE)
        fit = fit_counts(X, y, np.ones(len(y)), ridge, offset, groups)
        mu = np.exp(fit.log_mean(X, offset))
        inverse = cho_solve((fit.factor, True), np.eye(X.shape[1]))
        new = [float((fit.theta[a:b] @ fit.theta[a:b] + phi * np.trace(inverse[a:b, a:b])) / (b - a)) for a, b in blocks]
        used = float(np.trace(inverse @ (X.T @ X.multiply(mu[:, None])).toarray()))          # parámetros que de verdad se gastan
        new_phi = float(((y - mu) ** 2 / mu).sum() / max(len(y) - used, 1.0))
        done = max(abs(n - o) for n, o in zip(new, tau2)) < TOLERANCE
        tau2, phi = new, new_phi
        if done:
            break
    return fit.theta[:free], [float(np.sqrt(t)) for t in tau2], phi


def measure_strength(rows: pd.DataFrame) -> Dict[str, float]:
    """Separación entre equipos y ruido en ritmo y en puntos por posesión, y la ventaja de local. `rows`: filas de
    `team_engine.season_rows` (toda la liga, sin pesos por recencia)."""
    teams = pd.Index(np.unique(np.r_[rows["team_id"], rows["opp_id"]]))
    k, n, r = len(teams), len(rows), np.arange(len(rows))
    venue = np.where(rows["is_home"].to_numpy(float) == 1, 0.5, -0.5)
    X = sp.hstack([sp.csr_matrix(np.c_[np.ones(n), venue]),
                   sp.csr_matrix((np.ones(n), (r, teams.get_indexer(rows["team_id"]))), shape=(n, k)),
                   sp.csr_matrix((np.ones(n), (r, teams.get_indexer(rows["opp_id"]))), shape=(n, k))]).tocsr()
    free, (tau_attack, tau_defence), eff_phi = _spread(
        X, rows["pts"].to_numpy(float), np.log(rows["game_poss"].to_numpy(float)), rows["game_id"].to_numpy(), 2,
        [(2, 2 + k), (2 + k, 2 + 2 * k)], 0.03)
    games = rows[~rows["game_id"].duplicated()]
    m, r = len(games), np.arange(len(games))
    P = sp.hstack([sp.csr_matrix(np.ones((m, 1))),
                   sp.csr_matrix((np.ones(2 * m), (np.r_[r, r], np.r_[teams.get_indexer(games["team_id"]),
                                                                     teams.get_indexer(games["opp_id"])])), shape=(m, k))]).tocsr()
    _, (pace_tau,), pace_phi = _spread(P, games["pace48"].to_numpy(float), np.zeros(m), None, 1, [(1, 1 + k)], 0.02)
    return {"pace_tau": pace_tau, "pace_phi": pace_phi, "eff_edge": float(free[1]), "eff_tau_attack": tau_attack,
            "eff_tau_defence": tau_defence, "eff_phi": eff_phi}


def measure_distribution(pool: pd.DataFrame, rows: pd.DataFrame, before: TeamParams) -> dict:
    """Reparto por cuartos, dispersión de los errores y prórrogas.

    `pool`: una fila por partido ya predicho sin haberlo visto (game_id, mu_home, mu_away, pace). `rows`: filas de
    `team_engine.season_rows` con lo que pasó en esos partidos y en el resto de la liga. `before`: de dónde salen los
    valores de prórroga si todavía hay pocos partidos empatados."""
    home = rows[rows["is_home"].to_numpy(float) == 1].dropna(subset=list(QUARTERS + OPP_QUARTERS))
    mine, theirs = home[list(QUARTERS)].to_numpy(float), home[list(OPP_QUARTERS)].to_numpy(float)
    shares = (mine.sum(axis=0) + theirs.sum(axis=0)) / (mine.sum() + theirs.sum())
    actual = home[["game_id", "pace48", *QUARTERS, *OPP_QUARTERS]]                # solo lo que pasó: Gold trae su propio `pace`
    d = pool[["game_id", "mu_home", "mu_away", "pace"]].merge(actual, on="game_id", how="inner")
    mine, theirs = d[list(QUARTERS)].to_numpy(float), d[list(OPP_QUARTERS)].to_numpy(float)
    mu_home, mu_away = d["mu_home"].to_numpy(float), d["mu_away"].to_numpy(float)
    totals = (mine + theirs) - np.outer(mu_home + mu_away, shares)                 # lo que pasó menos lo esperado
    margins = (mine - theirs) - np.outer(mu_home - mu_away, shares)
    pace = d["pace48"].to_numpy(float) - d["pace"].to_numpy(float)
    n = len(d)
    cov_margin = margins.T @ margins / n
    # empates a 48 minutos de toda la liga frente a los que da la curva normal con esta dispersión: en los partidos
    # predichos, alrededor de su margen esperado; en los demás, alrededor de la ventaja media del local
    real = (home["pts_reg"] - home["opp_pts_reg"]).to_numpy(float)
    expected = home["game_id"].map(dict(zip(d["game_id"], mu_home - mu_away))).fillna(float(real.mean())).to_numpy(float)
    sd = float(np.sqrt(cov_margin.sum()))
    curve = float((norm.cdf((0.5 - expected) / sd) - norm.cdf((-0.5 - expected) / sd)).sum())
    tied = home[home["pts_reg"] == home["opp_pts_reg"]]
    extra = (tied["pts"] + tied["opp_pts"] - tied["pts_reg"] - tied["opp_pts_reg"]).to_numpy(float)
    gap = (tied["pts"] - tied["opp_pts"]).to_numpy(float)
    if len(tied) >= MIN_OVERTIMES:
        ot = (float(extra.mean()), float(extra.std()), float(np.sqrt((gap ** 2).mean())))
    else:
        ot = (before.ot_points, before.ot_points_sd, before.ot_margin_sd)
    return {"shares": shares, "cov_total": totals.T @ totals / n, "cov_margin": cov_margin,
            "pace_sd": float(np.sqrt((pace ** 2).mean())), "pace_cov_total": totals.T @ pace / n,
            "ot_points": ot[0], "ot_points_sd": ot[1], "ot_margin_sd": ot[2],
            "ot_home_win": float(((gap > 0).sum() + OT_HOME_PRIOR_GAMES / 2.0) / (len(tied) + OT_HOME_PRIOR_GAMES)),
            "ot_tie_ratio": (len(tied) + OT_TIE_PRIOR) / (curve + OT_TIE_PRIOR), "ot_ties": len(tied), "ot_games": len(home)}


def typical(before: TeamParams, rows: pd.DataFrame, pool: pd.DataFrame) -> TeamParams:
    """Los parámetros de `before` con todos los valores típicos medidos de nuevo."""
    return dataclasses.replace(before, **measure_strength(rows), **measure_distribution(pool, rows, before))


def _row(values, digits: int = 2) -> str:
    return "[" + ", ".join(f"{x:.{digits}f}" for x in values) + "]"


def _matrix(m) -> str:
    return "[\n" + "".join(f"    {_row(v)},\n" for v in m) + "]"


def to_toml(p: TeamParams) -> str:
    """Los valores típicos como van en `config/sports/nba_team.toml` (sin los comentarios de cómo se midieron)."""
    return "\n".join([
        "[pace]", f"tau = {p.pace_tau:.4f}", f"phi = {p.pace_phi:.3f}", "",
        "[efficiency]", f"home_edge = {p.eff_edge:.4f}", f"tau_attack = {p.eff_tau_attack:.4f}",
        f"tau_defence = {p.eff_tau_defence:.4f}", f"phi = {p.eff_phi:.3f}", "",
        "[quarters]", f"shares = {_row(p.shares, 4)}", f"cov_total = {_matrix(p.cov_total)}",
        f"cov_margin = {_matrix(p.cov_margin)}", "",
        "[possessions]", f"sd = {p.pace_sd:.2f}", f"cov_total = {_row(p.pace_cov_total)}", "",
        "[overtime]", f"points = {p.ot_points:.1f}", f"points_sd = {p.ot_points_sd:.1f}",
        f"margin_sd = {p.ot_margin_sd:.1f}", f"home_win = {p.ot_home_win:.2f}", f"tie_ratio = {p.ot_tie_ratio:.3f}",
        f"ties = {p.ot_ties}", f"games = {p.ot_games}", ""])


def published_to_toml(p: TeamParams, model: str, games: int, shown_scopes, k: float, half_life: float) -> str:
    """El bloque `[published]` del mismo archivo: la dispersión medida alrededor de las medias del modelo publicado
    (`p`: los parámetros con esa medida), la versión, el freno y la vida media de ese modelo, con cuántos partidos se
    midió y qué alcances se publican (eso no se mide: se deja como estaba)."""
    return "\n".join([
        "[published]", f'model = "{model}"', f"k = {float(k):g}", f"half_life_games = {float(half_life):g}",
        "shown_scopes = [" + ", ".join(f'"{s}"' for s in shown_scopes) + "]",
        f"games = {int(games)}", f"cov_total = {_matrix(p.cov_total)}", f"cov_margin = {_matrix(p.cov_margin)}",
        f"possessions_cov_total = {_row(p.pace_cov_total)}", f"tie_ratio = {p.ot_tie_ratio:.3f}", ""])
