# analysis/models.py
"""Modelos probabilísticos del partido.

Goles: lambdas ponderadas con shrinkage hacia un prior de liga, matriz Dixon-Coles,
mercados derivados de la matriz, reparto de los goles entre mitades y frecuencias empíricas.
Las probabilidades viven en [0, 1]; la UI formatea. Sin Streamlit.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.special import gammaln, xlogy

from analysis.probabilities import dixon_coles_tau

PRIORS: Dict[str, Tuple[float, float]] = {"ft": (1.40, 1.15), "ht": (0.62, 0.50), "2h": (0.78, 0.65)}
RHO = -0.10
MAX_GOALS = 10
GOAL_LINES = {"ft": (0.5, 1.5, 2.5, 3.5, 4.5, 5.5), "ht": (0.5, 1.5, 2.5, 3.5), "2h": (0.5, 1.5, 2.5, 3.5)}
TEAM_LINES = {"ft": (0.5, 1.5, 2.5, 3.5), "ht": (0.5, 1.5, 2.5), "2h": (0.5, 1.5, 2.5)}
AH_LINES = tuple(x / 2 for x in range(-7, 8))  # -3.5 … +3.5, perspectiva del local
H3W_LINES = (-3, -2, -1, 1, 2, 3)
SHRINK_K = 3.0
# Ajustes del modelo de goles que la prueba retrospectiva (tools/backtest.py) puede variar:
GOAL_SHRINK_K = 1.5             # peso del promedio de liga en los goles esperados (partidos equivalentes)
GOAL_COMBINE = "split"          # "additive": (ataque + defensa rival) / 2; "multiplicative": ataque × defensa rival / media
                                # de liga; "split": reparto multiplicativo con el total de goles de la aditiva
XG_MIN_COVERAGE = 0.70
VENUE_FALLBACK_HOME = 1.10
VENUE_FALLBACK_AWAY = 0.91
MIN_LAMBDA = 0.05


# ----------------------------------------------------------------------------
# Estadística ponderada
# ----------------------------------------------------------------------------
def _arrays(x, w) -> Tuple[np.ndarray, np.ndarray]:
    dt = getattr(x, "dtype", None)
    if isinstance(dt, np.dtype) and dt.kind in "fiub":  # camino rápido: dtype numpy numérico (no Int64/Float64 con NA)
        xv = np.asarray(x, dtype=float).ravel()
    else:
        xv = pd.to_numeric(pd.Series(np.asarray(x, dtype=object).ravel()), errors="coerce").to_numpy(dtype=float)
    wv = np.asarray(w, dtype=float).ravel()
    if wv.shape != xv.shape:
        raise ValueError("x y w deben tener la misma longitud")
    mask = ~np.isnan(xv) & ~np.isnan(wv) & (wv > 0)
    return xv[mask], wv[mask]


def weighted_mean(x, w) -> float:
    xv, wv = _arrays(x, w)
    total = wv.sum()
    if total <= 0:
        return float("nan")
    return float(np.sum(xv * wv) / total)


def weighted_var(x, w) -> float:
    xv, wv = _arrays(x, w)
    total = wv.sum()
    if total <= 0:
        return float("nan")
    mean = np.sum(xv * wv) / total
    return float(np.sum(wv * (xv - mean) ** 2) / total)


def effective_n(x, w) -> float:
    """Suma de pesos de las filas con valor válido."""
    _, wv = _arrays(x, w)
    return float(wv.sum())


def shrink(lam_data: float, n_eff: float, prior: float, k: float = SHRINK_K) -> float:
    if n_eff is None or not np.isfinite(n_eff) or n_eff <= 0 or lam_data is None or not np.isfinite(lam_data):
        return float(prior)
    return float((n_eff * lam_data + k * prior) / (n_eff + k))


# ----------------------------------------------------------------------------
# Lambdas
# ----------------------------------------------------------------------------
def period_columns(period: str, kind: str = "goals") -> Tuple[str, str]:
    if kind == "xg":
        return ("xg_for", "xg_against")
    suffix = {"ft": "", "ht": "_ht", "2h": "_2h"}[period]
    return (f"goals{suffix}_for", f"goals{suffix}_against")


def _adjusted_columns(kind: str) -> Tuple[str, str]:
    return ("xg_adj", "xga_adj") if kind == "xg" else ("gf_adj", "ga_adj")


def _select(df: pd.DataFrame, w: pd.Series, period: str) -> Tuple[pd.DataFrame, np.ndarray]:
    wv = np.asarray(w, dtype=float)
    if period != "ft" and "ht_available" in df.columns:
        keep = pd.to_numeric(df["ht_available"], errors="coerce").fillna(0).to_numpy() == 1
        return df[keep], wv[keep]
    return df, wv


def estimate_lambdas(
    home_df: pd.DataFrame,
    away_df: pd.DataFrame,
    w_home: pd.Series,
    w_away: pd.Series,
    period: str = "ft",
    kind: str = "goals",
    adjusted: bool = False,
    priors: Optional[Tuple[float, float]] = None,
) -> dict:
    """λ_local = (ataque local + defensa visitante) / 2, λ_visitante simétrico; shrinkage al prior.

    `priors` = (local, visitante) del período; por defecto `PRIORS[period]`.
    """
    prior_home, prior_away = priors if priors is not None else PRIORS[period]
    result = {
        "period": period, "kind": kind, "available": False, "venue_fallback": False,
        "lam_home": prior_home, "lam_away": prior_away, "n_eff_home": 0.0, "n_eff_away": 0.0,
    }
    if home_df.empty or away_df.empty:
        return result

    h_df, wh = _select(home_df, w_home, period)
    a_df, wa = _select(away_df, w_away, period)
    if h_df.empty or a_df.empty:
        return result

    for_col, ag_col = period_columns(period, kind)
    if for_col not in h_df.columns or ag_col not in h_df.columns or for_col not in a_df.columns or ag_col not in a_df.columns:
        return result
    if adjusted and (kind in ("goals", "xg")) and (period == "ft"):
        adj_for, adj_ag = _adjusted_columns(kind)
        if adj_for in h_df.columns and adj_ag in h_df.columns and adj_for in a_df.columns and adj_ag in a_df.columns:
            for_col, ag_col = adj_for, adj_ag

    h_for, h_ag = h_df[for_col], h_df[ag_col]
    a_for, a_ag = a_df[for_col], a_df[ag_col]

    n_home, n_away = effective_n(h_for, wh), effective_n(a_for, wa)
    result["n_eff_home"], result["n_eff_away"] = n_home, n_away
    if kind == "xg":
        total_h, total_a = float(np.sum(wh)), float(np.sum(wa))
        cov_h = n_home / total_h if total_h > 0 else 0.0
        cov_a = n_away / total_a if total_a > 0 else 0.0
        if min(cov_h, cov_a) < XG_MIN_COVERAGE:
            return result
    if n_home <= 0 or n_away <= 0:
        return result

    attack_home, defense_home = weighted_mean(h_for, wh), weighted_mean(h_ag, wh)
    attack_away, defense_away = weighted_mean(a_for, wa), weighted_mean(a_ag, wa)
    league_mean = (prior_home + prior_away) / 2.0
    lam_home_raw = (attack_home + defense_away) / 2.0
    lam_away_raw = (attack_away + defense_home) / 2.0
    if GOAL_COMBINE in ("multiplicative", "split") and league_mean > 0:
        # Un ataque fuerte contra una defensa débil se potencian en vez de promediarse (no comprime a los favoritos)
        mult_home = attack_home * defense_away / league_mean
        mult_away = attack_away * defense_home / league_mean
        total_add, total_mult = lam_home_raw + lam_away_raw, mult_home + mult_away
        if GOAL_COMBINE == "split" and total_mult > 0:
            # "split": el reparto entre equipos sale de la forma multiplicativa; el total de goles, de la aditiva
            mult_home, mult_away = mult_home * total_add / total_mult, mult_away * total_add / total_mult
        lam_home_raw, lam_away_raw = mult_home, mult_away

    venue_fallback = False
    if "is_home" in h_df.columns:
        home_venue_weight = float(np.sum(wh[pd.to_numeric(h_df["is_home"], errors="coerce").fillna(0).to_numpy() == 1]))
        if home_venue_weight <= 0:
            lam_home_raw *= VENUE_FALLBACK_HOME
            venue_fallback = True
    if "is_home" in a_df.columns:
        away_venue_weight = float(np.sum(wa[pd.to_numeric(a_df["is_home"], errors="coerce").fillna(0).to_numpy() == 0]))
        if away_venue_weight <= 0:
            lam_away_raw *= VENUE_FALLBACK_AWAY
            venue_fallback = True

    n_eff = (n_home + n_away) / 2.0
    result.update(
        {
            "available": True,
            "venue_fallback": bool(venue_fallback),
            "lam_home": max(shrink(lam_home_raw, n_eff, prior_home, GOAL_SHRINK_K), MIN_LAMBDA),
            "lam_away": max(shrink(lam_away_raw, n_eff, prior_away, GOAL_SHRINK_K), MIN_LAMBDA),
        }
    )
    return result


def lambda_variants(
    home_df: pd.DataFrame, away_df: pd.DataFrame, w_home: pd.Series, w_away: pd.Series,
    period: str, adjusted: bool,
) -> Dict[str, dict]:
    """Variantes 'goles', 'xg' (solo FT y con cobertura) y 'mezcla' (titular)."""
    goles = estimate_lambdas(home_df, away_df, w_home, w_away, period, "goals", adjusted)
    out = {"goles": goles}
    if period == "ft":
        xg = estimate_lambdas(home_df, away_df, w_home, w_away, period, "xg", adjusted)
        if xg["available"]:
            out["xg"] = xg
    if "xg" in out:
        mezcla = dict(goles)
        mezcla.update(
            {
                "kind": "mezcla",
                "lam_home": (goles["lam_home"] + out["xg"]["lam_home"]) / 2.0,
                "lam_away": (goles["lam_away"] + out["xg"]["lam_away"]) / 2.0,
            }
        )
    else:
        mezcla = dict(goles)
    out["mezcla"] = mezcla
    return out


# Cómo se reparten entre 1T y 2T los goles esperados del partido:
#   "match": cada mitad = lo esperado del partido × su parte típica, la misma para todos los equipos (`first_half_goal_share`).
#            En 223 partidos de liga predijo mejor que estimar cada mitad aparte, casi todo por los equipos con menos de 15
#            partidos previos: los goles por mitad de 20 partidos saltan mucho y entre equipos la parte del 1T no se distingue
#            del azar. Con 15 o más (cuando la app publica) empata en conjunto; las filas que pone en 70 % o más se cumplen y las
#            que solo ponía el reparto anterior no; en totales de goles del 1T tiende a ser algo peor
#            (docs/superpowers/reports/2026-12-23-futbol-mitades-medicion.md, sección 10).
#   "model": cada mitad estimada con sus propios goles y reescalada para sumar el partido (lo anterior; queda para poder comparar).
#   "team":  reparto propio de cada equipo, acercado a la parte típica.
HALF_SPLIT = "match"
HALF_SHARE_K = 10.0             # reparto "team": goles equivalentes que pesa la parte típica


def first_half_goal_share() -> float:
    """Parte de los goles de un partido que cae en el primer tiempo: `[goals] first_half_share` de `config/sports/football.toml`."""
    from analysis.selection_football import football_cfg

    return float(football_cfg().raw["goals"]["first_half_share"])


def first_half_share_sd() -> float:
    """Lo que no se sabe de esa parte en un equipo concreto, como desviación: `[goals] first_half_share_sd`."""
    from analysis.selection_football import football_cfg

    return float(football_cfg().raw["goals"]["first_half_share_sd"])


def draw_first_half_shares(rng: np.random.Generator, centre: Optional[Tuple[float, float]] = None) -> Tuple[float, float]:
    """Parte del 1T del local y del visitante en una vuelta del remuestreo: la típica (o `centre`, si quien llama trae la suya) más lo
    que no se sabe de ella, una por equipo."""
    centre = np.asarray(centre if centre is not None else (first_half_goal_share(),) * 2, dtype=float)
    home, away = np.clip(centre + first_half_share_sd() * rng.standard_normal(2), 0.05, 0.95)
    return float(home), float(away)


def first_half_share(scorer_df: pd.DataFrame, w_scorer, conceder_df: pd.DataFrame, w_conceder) -> float:
    """Fracción de los goles de un equipo que caen en el primer tiempo: sus goles a favor por mitad y los goles en
    contra por mitad del rival (ponderados), encogidos hacia el valor típico. Solo partidos con dato por mitad."""
    typical = first_half_goal_share()
    first = total = 0.0
    for df, w, col in ((scorer_df, w_scorer, "for"), (conceder_df, w_conceder, "against")):
        if df is None or df.empty or f"goals_ht_{col}" not in df.columns or f"goals_2h_{col}" not in df.columns:
            continue
        part, wv = _select(df, w, "ht")
        h1 = pd.to_numeric(part[f"goals_ht_{col}"], errors="coerce")
        h2 = pd.to_numeric(part[f"goals_2h_{col}"], errors="coerce")
        ok = (h1.notna() & h2.notna()).to_numpy()
        first += float(np.sum(wv[ok] * h1.to_numpy()[ok]))
        total += float(np.sum(wv[ok] * (h1.to_numpy()[ok] + h2.to_numpy()[ok])))
    return float((first + typical * HALF_SHARE_K) / (total + HALF_SHARE_K))


def rescale_halves(ft: Tuple[float, float], ht: Tuple[float, float], h2: Tuple[float, float]) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Reescala 1T y 2T para que sumen FT conservando su proporción; sin goles por mitad, con la parte típica del 1T."""
    out_ht, out_2h = [], []
    typical = first_half_goal_share()
    for f, h, s in zip(ft, ht, h2):
        total = h + s
        if total <= 0:
            out_ht.append(f * typical)
            out_2h.append(f * (1.0 - typical))
        else:
            out_ht.append(f * h / total)
            out_2h.append(f * s / total)
    return (out_ht[0], out_ht[1]), (out_2h[0], out_2h[1])


# ----------------------------------------------------------------------------
# Matrices de marcador
# ----------------------------------------------------------------------------
def _poisson_pmf(k: np.ndarray, mean: float) -> np.ndarray:
    """pmf de Poisson vectorizada (más rápida que scipy.stats en el bucle del bootstrap)."""
    return np.exp(xlogy(k, mean) - mean - gammaln(k + 1.0))


def poisson_matrix(lam_h: float, lam_a: float, max_goals: int = MAX_GOALS) -> np.ndarray:
    k = np.arange(max_goals + 1)
    ph = _poisson_pmf(k, max(lam_h, MIN_LAMBDA))
    pa = _poisson_pmf(k, max(lam_a, MIN_LAMBDA))
    mat = np.outer(ph, pa)
    return mat / mat.sum()


def dixon_coles_matrix(lam_h: float, lam_a: float, rho: float = RHO, max_goals: int = MAX_GOALS) -> np.ndarray:
    mat = poisson_matrix(lam_h, lam_a, max_goals)
    for x in (0, 1):
        for y in (0, 1):
            mat[x, y] *= dixon_coles_tau(x, y, max(lam_h, MIN_LAMBDA), max(lam_a, MIN_LAMBDA), rho)
    mat = np.clip(mat, 0.0, None)
    return mat / mat.sum()


def goal_markets_from_matrix(
    mat: np.ndarray,
    lines: Optional[Tuple[float, ...]] = None,
    team_lines: Optional[Tuple[float, ...]] = None,
    period: str = "ft",
) -> dict:
    """Mercados derivados de la matriz (local × visitante). Líneas por defecto según el período.

    `ah[línea]` desde la perspectiva del local: cubre si H + línea > A; en línea entera el empate ajustado
    es `push` y local/visitante se renormalizan sin él. `h3w` (hándicap 3 vías) solo en FT.
    """
    lines = GOAL_LINES[period] if lines is None else lines
    team_lines = TEAM_LINES[period] if team_lines is None else team_lines
    n = mat.shape[0]
    idx = np.arange(n)
    # distribuciones marginales: una sola pasada sobre la matriz
    p_home, p_away = mat.sum(axis=1), mat.sum(axis=0)
    p_total = np.bincount((idx[:, None] + idx[None, :]).ravel(), weights=mat.ravel(), minlength=2 * n - 1)
    p_diff = np.bincount((idx[:, None] - idx[None, :] + n - 1).ravel(), weights=mat.ravel(), minlength=2 * n - 1)  # D = H - A
    c_home, c_away, c_total, c_diff = np.cumsum(p_home), np.cumsum(p_away), np.cumsum(p_total), np.cumsum(p_diff)
    p1 = float(p_diff[n:].sum())
    px = float(p_diff[n - 1])
    p2 = float(p_diff[: n - 1].sum())
    btts = float(mat[1:, 1:].sum())
    cs_home = float(p_away[0])
    cs_away = float(p_home[0])
    denom = p1 + p2

    def _ou(cdf: np.ndarray, ls: Tuple[float, ...]) -> Dict[float, Dict[str, float]]:
        out = {}
        for line in ls:
            under = float(cdf[int(np.floor(line))]) if line >= 0 else 0.0
            out[float(line)] = {"over": 1.0 - under, "under": under}
        return out

    def _diff_mass(shift: float) -> Tuple[float, float, float]:
        """(P(D + shift > 0), P(D + shift == 0), P(D + shift < 0)) con shift entero o semientero."""
        if shift % 1 != 0:  # media línea: nunca hay empate
            k = int(np.floor(-shift))  # D > -shift  <=>  D >= k + 1
            lose = float(c_diff[k + n - 1]) if 0 <= k + n - 1 < len(c_diff) else (0.0 if k + n - 1 < 0 else 1.0)
            return 1.0 - lose, 0.0, lose
        k = int(-shift) + n - 1
        eq = float(p_diff[k]) if 0 <= k < len(p_diff) else 0.0
        below = float(c_diff[k - 1]) if 1 <= k <= len(c_diff) else (0.0 if k < 1 else 1.0)
        return max(1.0 - below - eq, 0.0), eq, below

    ah = {}
    for line in AH_LINES:
        win, push, lose = _diff_mass(line)
        live = win + lose
        home = win / live if live > 0 else 0.5
        ah[float(line)] = {"home": home, "away": 1.0 - home, "push": push}
    out = {
        "1x2": {"1": p1, "X": px, "2": p2},
        "double_chance": {"1X": p1 + px, "12": p1 + p2, "X2": px + p2},
        "dnb": {"1": p1 / denom if denom > 0 else 0.5, "2": p2 / denom if denom > 0 else 0.5},
        "btts": {"yes": btts, "no": 1.0 - btts},
        "ou": _ou(c_total, lines),
        "home_totals": _ou(c_home, team_lines),
        "away_totals": _ou(c_away, team_lines),
        "ah": ah,
        "clean_sheet": {"home": cs_home, "away": cs_away},
        "win_to_nil": {"home": float(mat[1:, 0].sum()), "away": float(mat[0, 1:].sum())},
    }
    if period == "ft":
        h3w = {}
        for line in H3W_LINES:
            win, eq, lose = _diff_mass(float(line))
            h3w[line] = {"1": win, "X": eq, "2": lose}
        out["h3w"] = h3w
    flat = mat.ravel()
    order = np.argsort(-flat, kind="stable")[:6]
    out["top_scores"] = [(int(i // n), int(i % n), float(flat[i])) for i in order]
    return out


# ----------------------------------------------------------------------------
# Frecuencias empíricas ponderadas
# ----------------------------------------------------------------------------
def _weighted_rate(flag: pd.Series, w) -> float:
    xv, wv = _arrays(flag.astype(float), w)
    total = wv.sum()
    return float(np.sum(xv * wv) / total) if total > 0 else float("nan")


def empirical_rates(df: pd.DataFrame, w) -> dict:
    if df.empty:
        return {}
    gf = pd.to_numeric(df["goals_for"], errors="coerce")
    ga = pd.to_numeric(df["goals_against"], errors="coerce")
    total = gf + ga
    out = {
        "btts": _weighted_rate((gf > 0) & (ga > 0), w),
        "over_1_5": _weighted_rate(total > 1, w),
        "over_2_5": _weighted_rate(total > 2, w),
        "over_3_5": _weighted_rate(total > 3, w),
        "clean_sheet": _weighted_rate(ga == 0, w),
        "scored": _weighted_rate(gf > 0, w),
    }
    if "total_goals_ht" in df.columns and "ht_available" in df.columns:
        avail = pd.to_numeric(df["ht_available"], errors="coerce").fillna(0) == 1
        tht = pd.to_numeric(df["total_goals_ht"], errors="coerce")
        wv = np.asarray(w, dtype=float) * avail.to_numpy(dtype=float)
        out["over_0_5_ht"] = _weighted_rate((tht > 0).fillna(False), wv)
    return out


# ----------------------------------------------------------------------------
# Conteos (tiros, remates, córners, faltas, tarjetas): Binomial Negativa / Poisson
# ----------------------------------------------------------------------------
SUPPORT = 60
OVERDISPERSION_RATIO = 1.1
MIN_NB_R = 0.5
MIN_ROWS_FOR_PERIOD_COUNTS = 4
RED_PRIOR = 0.17
RED_K = 5.0

COUNT_FAMILIES: Dict[str, Tuple[str, str]] = {
    "sot": ("shots_on_target_for", "shots_on_target_against"),
    "shots": ("total_shots_for", "total_shots_against"),
    "corners": ("corners_for", "corners_against"),
    "fouls": ("fouls_for", "fouls_against"),
    "cards": ("card_points_for", "card_points_against"),
}
COUNT_FAMILY_LABELS = {"sot": "Tiros a puerta", "shots": "Remates", "corners": "Córners", "fouls": "Faltas",
                       "cards": "Tarjetas (amarilla 1, roja 2)"}
RED_CARD_POINTS = 2.0


def add_card_points(df: pd.DataFrame) -> pd.DataFrame:
    """Añade `card_points[_ht|_2h]_for/_against` = amarillas + 2 × rojas (así liquidan las casas el total de tarjetas).

    En los datos la segunda amarilla cuenta como roja y no como amarilla: una expulsión por doble amarilla suma 3.
    Sin columna de rojas se asume 0; amarillas o rojas sin dato dejan el resultado sin dato. No pisa columnas existentes.
    """
    if df is None or df.empty and not len(df.columns):
        return df
    out = None
    for suffix in ("", "_ht", "_2h"):
        for side in ("for", "against"):
            y, r, target = f"yellow_cards{suffix}_{side}", f"red_cards{suffix}_{side}", f"card_points{suffix}_{side}"
            if target in df.columns or y not in df.columns:
                continue
            if out is None:
                out = df.copy()
            red = pd.to_numeric(df[r], errors="coerce") if r in df.columns else 0.0
            out[target] = pd.to_numeric(df[y], errors="coerce") + RED_CARD_POINTS * red
    return df if out is None else out


def count_pmf(mean: float, var: Optional[float], support: int = SUPPORT) -> Tuple[np.ndarray, str]:
    """pmf en 0..support. NB si var > 1.1·mean (r = mean²/(var−mean), r ≥ 0.5); si no Poisson."""
    k = np.arange(support + 1)
    if mean is None or not np.isfinite(mean) or mean <= 0:
        pmf = np.zeros(support + 1)
        pmf[0] = 1.0
        return pmf, "none"
    if var is not None and np.isfinite(var) and var > OVERDISPERSION_RATIO * mean:
        r = max(mean ** 2 / (var - mean), MIN_NB_R)
        p = r / (r + mean)
        pmf = np.exp(gammaln(k + r) - gammaln(r) - gammaln(k + 1.0) + r * np.log(p) + xlogy(k, 1.0 - p))
        kind = "nb"
    else:
        pmf = _poisson_pmf(k, mean)
        kind = "poisson"
    pmf = np.clip(np.asarray(pmf, dtype=float), 0.0, None)
    total = pmf.sum()
    if total > 0:
        pmf = pmf / total
    return pmf, kind


def count_pmf_from_sample(x, w) -> dict:
    xv, wv = _arrays(x, w)  # una sola conversión para media, varianza y n efectivo
    total = wv.sum()
    if total > 0:
        mean = float(np.sum(xv * wv) / total)
        var = float(np.sum(wv * (xv - mean) ** 2) / total)
    else:
        mean = var = float("nan")
    n_eff = float(total)
    pmf, kind = count_pmf(mean, var)
    return {"pmf": pmf, "kind": kind, "mean": mean, "var": var, "n_eff": n_eff}


def convolve_pmf(p1: np.ndarray, p2: np.ndarray, support: int = SUPPORT) -> np.ndarray:
    full = np.convolve(np.asarray(p1, dtype=float), np.asarray(p2, dtype=float))
    out = np.zeros(support + 1)
    n = min(len(full), support + 1)
    out[:n] = full[:n]
    if len(full) > support + 1:
        out[-1] += full[support + 1:].sum()
    total = out.sum()
    return out / total if total > 0 else out


def ou_from_pmf(pmf: np.ndarray, lines) -> Dict[float, Dict[str, float]]:
    cdf = np.cumsum(pmf)
    out = {}
    for line in lines:
        k = int(np.floor(line))
        under = float(cdf[k]) if 0 <= k < len(cdf) else (0.0 if k < 0 else 1.0)
        out[float(line)] = {"over": 1.0 - under, "under": under}
    return out


def quantiles_from_pmf(pmf: np.ndarray, qs=(0.05, 0.25, 0.5, 0.75, 0.95)) -> Dict[float, int]:
    cdf = np.cumsum(pmf)
    out = {}
    for q in qs:
        idx = int(np.searchsorted(cdf, q, side="left"))
        out[float(q)] = min(idx, len(pmf) - 1)
    return out


def main_lines(mean: float) -> list:
    """Tres líneas .5 centradas en la media; nunca por debajo de 0.5."""
    if mean is None or not np.isfinite(mean):
        return [0.5, 1.5, 2.5]
    k = int(np.floor(mean))
    frac = mean - k
    lines = [k - 0.5, k + 0.5, k + 1.5] if frac >= 0.5 else [k - 1.5, k - 0.5, k + 0.5]
    while lines[0] < 0.5:
        lines = [l + 1.0 for l in lines]
    return [float(l) for l in lines]


def ladder_lines(pmf: np.ndarray, mean: float, lo: float = 0.03, hi: float = 0.97, max_lines: int = 14) -> list:
    """Todas las líneas .5 con lo <= P(más de) <= hi; siempre incluye `main_lines(mean)`.

    Si hay más de `max_lines` se conservan las más cercanas a la media (las principales siempre entran).
    """
    over = 1.0 - np.cumsum(np.asarray(pmf, dtype=float))[:-1]  # over[k] = P(X > k + 0.5)
    ks = np.nonzero((over >= lo) & (over <= hi))[0]
    main = main_lines(mean)
    lines = sorted(set(float(k) + 0.5 for k in ks) | set(main))
    if len(lines) > max_lines:
        center = mean if mean is not None and np.isfinite(mean) else main[1]
        extra = sorted((l for l in lines if l not in main), key=lambda l: (abs(l - center), l))
        lines = sorted(main + extra[: max(max_lines - len(main), 0)])
    return lines


def red_card_probability(home_df: pd.DataFrame, away_df: pd.DataFrame, w_home, w_away,
                         prior: float = RED_PRIOR, k: float = RED_K) -> float:
    """Proporción ponderada de partidos con alguna roja (ambos equipos), con shrinkage al prior."""
    flags, weights = [], []
    for df, w in ((home_df, w_home), (away_df, w_away)):
        if df is None or df.empty:
            continue
        rf = pd.to_numeric(df.get("red_cards_for", pd.Series(0, index=df.index)), errors="coerce").fillna(0)
        ra = pd.to_numeric(df.get("red_cards_against", pd.Series(0, index=df.index)), errors="coerce").fillna(0)
        flags.append(((rf + ra) > 0).to_numpy(dtype=float))
        weights.append(np.asarray(w, dtype=float))
    if not flags:
        return float(prior)
    f = np.concatenate(flags)
    wv = np.concatenate(weights)
    n_eff = float(wv.sum())
    if n_eff <= 0:
        return float(prior)
    p_data = float(np.sum(f * wv) / n_eff)
    return shrink(p_data, n_eff, prior, k)


def _family_weights(weights, family: str, n: int) -> np.ndarray:
    if isinstance(weights, dict):
        w = weights.get(family)
        if w is None:
            w = weights.get("w_counts", np.ones(n))
    else:
        w = weights
    return np.asarray(w, dtype=float)


PERIOD_SUFFIX = {"ft": "", "ht": "_ht", "2h": "_2h"}


def most_probabilities(pmf_home: np.ndarray, pmf_away: np.ndarray) -> Dict[str, float]:
    """'Más X': P(local > visitante), P(igual), P(local < visitante) para dos conteos independientes."""
    n = min(len(pmf_home), len(pmf_away))
    ph, pa = np.asarray(pmf_home[:n], dtype=float), np.asarray(pmf_away[:n], dtype=float)
    cdf_a_below = np.concatenate(([0.0], np.cumsum(pa)[:-1]))  # P(A < h)
    p1 = float(np.dot(ph, cdf_a_below))
    px = float(np.dot(ph, pa))
    total = float(ph.sum() * pa.sum())
    p2 = max(total - p1 - px, 0.0)
    norm = p1 + px + p2
    if norm <= 0:
        return {"1": 1 / 3, "X": 1 / 3, "2": 1 / 3}
    return {"1": p1 / norm, "X": px / norm, "2": p2 / norm}


def count_markets(home_df: pd.DataFrame, away_df: pd.DataFrame, w_home_counts, w_away_counts,
                  period: str = "ft", lines_override: Optional[Dict[str, Dict[str, list]]] = None,
                  mean_factors: Optional[Dict[str, float]] = None, engine=None) -> dict:
    """Mercados de conteo por familia (total, local, visitante) para FT, 1T o 2T.

    `engine` (`count_engine.CountEngine`): las familias que trae toman de ahí lo esperado y su varianza; las demás salen
    del promedio ponderado de lo que hace un equipo y lo que recibe el otro. `source` dice cuál se usó.

    `lines_override[family] = {"total": [...], "home": [...], "away": [...]}` fija las líneas (el bootstrap
    lo usa para evaluar siempre las mismas líneas del estimador puntual). Sin override se usa la escalera
    completa (`ladder_lines`). `mean_factors[family]` multiplica la media de ambos equipos (varianza × factor²).
    Cada familia incluye `most` = {"1","X","2"}: quién tiene más.
    """
    suffix = PERIOD_SUFFIX[period]
    out = {}
    if home_df.empty or away_df.empty:
        return out
    home_df, away_df = add_card_points(home_df), add_card_points(away_df)
    for family, (for_col, ag_col) in COUNT_FAMILIES.items():
        base = for_col[: -len("_for")]
        f_col, a_col = f"{base}{suffix}_for", f"{base}{suffix}_against"
        if any(c not in home_df.columns or c not in away_df.columns for c in (f_col, a_col)):
            continue
        wh = _family_weights(w_home_counts, family, len(home_df)).copy()
        wa = _family_weights(w_away_counts, family, len(away_df)).copy()
        if period != "ft":
            flag = f"stats_missing{suffix}"
            for df, w in ((home_df, wh), (away_df, wa)):
                if flag in df.columns:
                    w *= (pd.to_numeric(df[flag], errors="coerce").fillna(0).to_numpy() != 1).astype(float)
        if period != "ft":
            # filas útiles: peso > 0 y valor finito en la columna del período (un NaN sin bandera de faltante no cuenta)
            valid_h = (wh > 0) & np.isfinite(pd.to_numeric(home_df[f_col], errors="coerce").to_numpy(dtype=float))
            valid_a = (wa > 0) & np.isfinite(pd.to_numeric(away_df[f_col], errors="coerce").to_numpy(dtype=float))
            if valid_h.sum() < MIN_ROWS_FOR_PERIOD_COUNTS or valid_a.sum() < MIN_ROWS_FOR_PERIOD_COUNTS:
                continue
        h_for, h_ag = count_pmf_from_sample(home_df[f_col], wh), count_pmf_from_sample(home_df[a_col], wh)
        a_for, a_ag = count_pmf_from_sample(away_df[f_col], wa), count_pmf_from_sample(away_df[a_col], wa)
        if not all(np.isfinite(v) for v in (h_for["mean"], h_ag["mean"], a_for["mean"], a_ag["mean"])):
            continue
        own_home, own_away, var_total = h_for["mean"], a_for["mean"], None
        fitted = engine.moments(family, period) if engine is not None else None
        if fitted:
            (mean_home, var_home), (mean_away, var_away), (_, var_total) = (fitted[s] for s in ("home", "away", "total"))
            if period == "ft":
                own_home, own_away = engine.own_mean[family]
        else:
            mean_home = (h_for["mean"] + a_ag["mean"]) / 2.0
            var_home = (h_for["var"] + a_ag["var"]) / 2.0
            mean_away = (a_for["mean"] + h_ag["mean"]) / 2.0
            var_away = (a_for["var"] + h_ag["var"]) / 2.0
        factor = float((mean_factors or {}).get(family, 1.0))
        if factor != 1.0:
            mean_home, mean_away = mean_home * factor, mean_away * factor
            var_home, var_away = var_home * factor ** 2, var_away * factor ** 2
        pmf_home, kind_home = count_pmf(mean_home, var_home)
        pmf_away, kind_away = count_pmf(mean_away, var_away)
        mean_total = mean_home + mean_away
        pmf_total = convolve_pmf(pmf_home, pmf_away) if var_total is None else count_pmf(mean_total, var_total * factor ** 2)[0]
        fixed = (lines_override or {}).get(family)
        if fixed:
            lines_total, lines_home, lines_away = list(fixed["total"]), list(fixed["home"]), list(fixed["away"])
        else:
            lines_total = ladder_lines(pmf_total, mean_total)
            lines_home = ladder_lines(pmf_home, mean_home)
            lines_away = ladder_lines(pmf_away, mean_away)
        out[family] = {
            "label": COUNT_FAMILY_LABELS[family],
            "period": period,
            "source": "regresión" if fitted else "promedio",
            "home": {"pmf": pmf_home, "kind": kind_home, "mean": mean_home, "var": var_home,
                     "for_mean": own_home},               # media propia ponderada: base del factor de jugadores
            "away": {"pmf": pmf_away, "kind": kind_away, "mean": mean_away, "var": var_away,
                     "for_mean": own_away},
            "total": {"pmf": pmf_total, "mean": mean_total},
            "lines_total": lines_total, "lines_home": lines_home, "lines_away": lines_away,
            "ou_total": ou_from_pmf(pmf_total, lines_total),
            "ou_home": ou_from_pmf(pmf_home, lines_home),
            "ou_away": ou_from_pmf(pmf_away, lines_away),
            "most": most_probabilities(pmf_home, pmf_away),
            "quantiles_total": quantiles_from_pmf(pmf_total),
            "n_eff_home": h_for["n_eff"], "n_eff_away": a_for["n_eff"],
        }
    return out


# ----------------------------------------------------------------------------
# HT/FT conjunto: matriz 1T (DC) convolucionada con matriz 2T (Poisson)
# ----------------------------------------------------------------------------
HT_FT_KEYS = ("1/1", "1/X", "1/2", "X/1", "X/X", "X/2", "2/1", "2/X", "2/2")


def _result_code(h: np.ndarray, a: np.ndarray) -> np.ndarray:
    return np.where(h > a, "1", np.where(h == a, "X", "2"))


def ht_ft_joint(mat_ht: np.ndarray, mat_2h: np.ndarray) -> dict:
    """Distribución conjunta de (marcador al descanso, marcador del 2T) → mercados HT/FT y derivados."""
    n = mat_ht.shape[0]
    idx = np.arange(n)
    joint = np.einsum("ij,kl->ijkl", mat_ht, mat_2h)
    H1, A1, H2, A2 = np.meshgrid(idx, idx, idx, idx, indexing="ij")
    HF, AF = H1 + H2, A1 + A2
    ht_code, ft_code = _result_code(H1, A1), _result_code(HF, AF)

    ht_ft = {}
    for key in HT_FT_KEYS:
        h_res, f_res = key.split("/")
        ht_ft[key] = float(joint[(ht_code == h_res) & (ft_code == f_res)].sum())

    ft_matrix = np.zeros((n, n))
    np.add.at(ft_matrix, (np.minimum(HF, n - 1).ravel(), np.minimum(AF, n - 1).ravel()), joint.ravel())
    total = ft_matrix.sum()
    if total > 0:
        ft_matrix /= total

    return {
        "ht_ft": ht_ft,
        "home_wins_both_halves": float(joint[(H1 > A1) & (H2 > A2)].sum()),
        "away_wins_both_halves": float(joint[(H1 < A1) & (H2 < A2)].sum()),
        "goal_in_both_halves": float(joint[((H1 + A1) > 0) & ((H2 + A2) > 0)].sum()),
        "ft_matrix": ft_matrix,
    }
