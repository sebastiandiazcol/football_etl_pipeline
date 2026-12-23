"""Método simple aplicado a un partido por jugar: medias contraídas, probabilidades por mercado con su n e intervalo.

Mismo método que `sports.compare.walk_simple` (elegido en el paso 2). Intervalo «IC 90 % aprox.»: se mueven las medias
esperadas ±1,645 errores estándar de las medias de los equipos y se recalcula la probabilidad. Mide la incertidumbre de
las medias, no la del método.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np
import pandas as pd
from scipy.stats import norm, poisson

from sports.compare import _rest_effects, poisson_grid, recency_weights, season_games, shrink, walk_simple

Z90 = 1.645


@dataclass
class Projection:
    status: str                  # ok | muestra_insuficiente | sin_datos
    dist: str = "normal"
    mu_h: float = float("nan")
    mu_a: float = float("nan")
    se_h: float = float("nan")
    se_a: float = float("nan")
    n_h: int = 0
    n_a: int = 0
    n_league: int = 0
    q_ot_home: float = 0.5
    ot_pts: float = 0.0
    sd_margin: float = float("nan")
    sd_total: float = float("nan")
    half_life: float = float("nan")
    k: float = float("nan")
    min_prior: int = 5
    tie_ratio: float = 1.0
    b2b_h: Optional[bool] = None
    b2b_a: Optional[bool] = None
    features: tuple = ()
    margin_shift: Optional[float] = None    # hockey: valor de liga que corrige «por cuántos» se gana (logit); None = sin corregir
    margin_games: int = 0                   # partidos decididos en 60 minutos con los que se aprendió ese valor
    margin_until: Optional[str] = None      # día del último partido con el que se aprendió


def _team(train: pd.DataFrame, team: int, lh: float, la: float, half_life: float, k: float):
    home = train[train["home_id"] == team]
    away = train[train["away_id"] == team]
    d = pd.concat([pd.DataFrame({"t": home["start_utc"], "f": home["hr"] - lh, "a": home["ar"] - la}),
                   pd.DataFrame({"t": away["start_utc"], "f": away["ar"] - la, "a": away["hr"] - lh})]).sort_values("t")
    if d.empty:
        return 0.0, 0.0, 0, 0.0
    w = recency_weights(len(d), half_life)
    n_eff = float(w.sum() ** 2 / (w ** 2).sum())
    return (shrink(float(np.average(d["f"], weights=w)), n_eff, k), shrink(float(np.average(d["a"], weights=w)), n_eff, k),
            len(d), n_eff)


def project(cfg, tg: pd.DataFrame, home_id: int, away_id: int, as_of, half_life: float, k: float,
            walk: Optional[pd.DataFrame] = None, features: tuple = (), b2b_h: Optional[bool] = None,
            b2b_a: Optional[bool] = None, min_games: Optional[int] = None,
            goalies: Tuple[float, float] = (1.0, 1.0)) -> Projection:
    """Medias esperadas (tiempo reglamentario) y su error estándar con los partidos de la temporada antes de `as_of`.
    `features`: "tie" (corrección de empates aprendida), "b2b" (descanso; solo si `b2b_h`/`b2b_a` no son None).
    `goalies`: factor de los goles que recibe cada equipo con su portero de hoy (local, visitante)."""
    c = cfg.raw["compare"]
    games = season_games(cfg, tg)
    as_of = pd.Timestamp(as_of).tz_localize(None) if pd.Timestamp(as_of).tzinfo else pd.Timestamp(as_of)
    train = games[games["start_utc"] < as_of]
    min_prior = max(int(c["min_prior_games"]), int(min_games or 0))      # publicar pide más muestra que el backtest
    if train.empty:
        return Projection("sin_datos", min_prior=min_prior)
    lh, la = float(train["hr"].mean()), float(train["ar"].mean())
    ah, dh, nh, eh = _team(train, home_id, lh, la, half_life, k)
    aa, da, na, ea = _team(train, away_id, lh, la, half_life, k)
    # dispersión por partido de los residuos de un equipo (para el error estándar de su media)
    s = float(np.sqrt(((train["hr"] - lh) ** 2).mean() + ((train["ar"] - la) ** 2).mean()) / math.sqrt(2))
    se = lambda n_eff: s / math.sqrt(max(n_eff + k, 1.0))
    ties = train[train["hr"] == train["ar"]]
    g0 = float(c["ot_home_prior_games"])
    q = (float((ties["hf"] > ties["af"]).sum()) + g0 * 0.5) / (len(ties) + g0)
    ot_pts = float(((ties["hf"] + ties["af"]) - (ties["hr"] + ties["ar"])).mean()) if len(ties) else 0.0
    if walk is None:
        walk = walk_simple(cfg, tg[pd.to_datetime(tg["start_utc"]) < as_of], half_life, k, features=tuple(features))
    ratio = 1.0
    if "tie" in features and len(walk) and "p_tie_base" in walk.columns:
        prior = float(c.get("tie_prior", 10.0))
        ratio = (float((walk["margin"] == 0).sum()) + prior) / (float(walk["p_tie_base"].sum()) + prior)
    mu_h, mu_a = lh + ah + da, la + aa + dh
    if "b2b" in features and (b2b_h is not None or b2b_a is not None):
        eff_f, eff_a = _rest_effects(train, lh, la, float(c.get("rest_k", 30.0)))
        bh, ba = float(bool(b2b_h)), float(bool(b2b_a))
        mu_h, mu_a = mu_h + eff_f * bh + eff_a * ba, mu_a + eff_f * ba + eff_a * bh
    mu_h, mu_a = mu_h * goalies[1], mu_a * goalies[0]
    prior_sd, prior_n = float(c["prior_sd_margin"]), float(c["prior_sd_games"])
    if len(walk):
        rm = (walk["margin"] - walk["exp_margin"]).to_numpy(float)
        rt = (walk["total"] - walk["exp_total"]).to_numpy(float)
        sd_m = math.sqrt(((rm ** 2).sum() + prior_n * prior_sd ** 2) / (len(rm) + prior_n))
        sd_t = math.sqrt(((rt ** 2).sum() + prior_n * (prior_sd * 1.3) ** 2) / (len(rt) + prior_n))
    else:
        sd_m, sd_t = prior_sd, prior_sd * 1.3
    status = "ok" if nh >= min_prior and na >= min_prior else "muestra_insuficiente"
    return Projection(status, c["distribution"], mu_h, mu_a, math.hypot(se(eh), se(ea)),
                      math.hypot(se(ea), se(eh)), nh, na, len(train), q, ot_pts, sd_m, sd_t, half_life, k, min_prior,
                      ratio, b2b_h, b2b_a, tuple(features), **league_margins(cfg))


MAX_MARGIN_SHIFT = 3.0                  # en logit; el valor de liga ha estado entre 0,3 y 0,6: más que esto es un error de escritura


def league_margins(cfg) -> dict:
    """Hockey: el valor de liga que corrige «por cuántos» se gana, con los partidos y la fecha con que se aprendió
    (`[dossier] handicap_margins` del TOML del deporte). Si falta o está mal escrito (sin fecha legible, sin partidos,
    un número imposible), vacío: el hándicap sale de la tabla publicada, sin corregir."""
    value = cfg.raw.get("dossier", {}).get("handicap_margins") or {}
    try:
        shift, games, until = float(value["shift"]), int(value["games"]), str(value["learned_until"])
        usable = (not isinstance(value["shift"], bool) and abs(shift) <= MAX_MARGIN_SHIFT and games > 0
                  and not pd.isna(pd.Timestamp(until)))
    except (KeyError, TypeError, ValueError):
        return {}
    return dict(margin_shift=shift, margin_games=games, margin_until=until) if usable else {}


# ----------------------------------------------------------------------------- probabilidades por mercado


def _no_push(win: float, lose: float) -> float:
    """Probabilidad de ganar la apuesta entre los casos en que no se devuelve. Con media línea `win + lose` es 1."""
    return win / (win + lose) if win + lose > 0 else float("nan")


def market_prob(p: Projection, family: str, scope: str, side: str, line: Optional[float],
                mh: Optional[float] = None, ma: Optional[float] = None) -> Optional[float]:
    """Probabilidad del modelo para (familia, alcance, lado, línea). None si el método no cubre ese mercado.

    En línea entera (total 6, hándicap −1) el precio de dos lados de la casa devuelve la apuesta si el resultado cae
    justo en la línea; la probabilidad es la de ganar DADO que no cae en ella, y los dos lados suman 1."""
    mh = p.mu_h if mh is None else mh
    ma = p.mu_a if ma is None else ma
    if scope not in ("game", "regulation"):
        return None                                           # mitades, cuartos y períodos: sin modelo
    with_ot = scope == "game"
    if p.dist == "poisson":
        m = poisson_grid(mh, ma, p.tie_ratio)
        h, a = np.indices(m.shape)
        tie = h == a
        win_reg, p_tie = float(m[h > a].sum()), float(m[tie].sum())
        if family == "match_3way":
            return {"home": win_reg, "draw": p_tie, "away": float(m[h < a].sum())}.get(side)
        if family == "moneyline":
            ph = win_reg + p_tie * p.q_ot_home
            return ph if side == "home" else 1 - ph if side == "away" else None
        if family == "spread" and line is not None:
            if p.margin_shift:                                     # hockey: «por cuántos» corregido con el valor de liga
                from sports.hockey.team_margins import shift_grid

                m = shift_grid(m, p.margin_shift)                  # quién gana y el empate (`p_tie`) quedan igual
            hl = line if side == "home" else -line                 # línea del local
            diff = h - a + hl
            decided = ~tie if with_ot else np.ones_like(tie)       # con prórroga el empate a 60 minutos acaba en ±1
            win, lose = float(m[decided & (diff > 0)].sum()), float(m[decided & (diff < 0)].sum())
            if with_ot:
                for margin, share in ((1, p.q_ot_home), (-1, 1 - p.q_ot_home)):
                    win, lose = win + p_tie * share * (margin + hl > 0), lose + p_tie * share * (margin + hl < 0)
            cover = _no_push(win, lose)
            return cover if side == "home" else 1 - cover
        if family in ("total", "team_total_home", "team_total_away") and line is not None:
            if family == "total":
                val = h + a
                extra = tie.astype(float)                          # el desempate suma un gol
            elif family == "team_total_home":
                val, extra = h, tie * p.q_ot_home
            else:
                val, extra = a, tie * (1 - p.q_ot_home)
            if not with_ot:
                extra = np.zeros_like(m)
            over = _no_push(float((m * ((val > line) * (1 - extra) + ((val + 1) > line) * extra)).sum()),
                            float((m * ((val < line) * (1 - extra) + ((val + 1) < line) * extra)).sum()))
            return over if side == "over" else 1 - over if side == "under" else None
        return None
    # baloncesto: normal sobre margen y total reglamentarios. Los puntos son enteros: con línea entera se gana desde
    # línea + 0,5 y se pierde hasta línea − 0,5 (la misma lectura que ya tiene la media línea)
    d, t = mh - ma, mh + ma
    sd_m, sd_t = p.sd_margin, p.sd_total
    step = 0.5 if line is not None and float(line).is_integer() else 0.0
    p_tie = float(norm.cdf((0.5 - d) / sd_m) - norm.cdf((-0.5 - d) / sd_m))
    if family == "moneyline":
        ph = float(1 - norm.cdf((0.5 - d) / sd_m)) + p_tie * p.q_ot_home
        return ph if side == "home" else 1 - ph if side == "away" else None
    if family == "spread" and line is not None:
        hl = line if side == "home" else -line
        cover = _no_push(float(1 - norm.cdf((-hl + step - d) / sd_m)), float(norm.cdf((-hl - step - d) / sd_m)))
        return cover if side == "home" else 1 - cover
    if family in ("total", "team_total_home", "team_total_away") and line is not None:
        if family == "total":
            mu, sd, extra = t, sd_t, p.ot_pts
        else:
            mu = mh if family == "team_total_home" else ma
            sd, extra = sd_t / math.sqrt(2), p.ot_pts / 2
        def above(x: float) -> float:
            reg = float(1 - norm.cdf((x - mu) / sd))
            return (1 - p_tie) * reg + p_tie * float(1 - norm.cdf((x - extra - mu) / sd)) if with_ot else reg

        over = _no_push(above(line + step), 1 - above(line - step))
        return over if side == "over" else 1 - over if side == "under" else None
    return None


def market_interval(p: Projection, family: str, scope: str, side: str, line: Optional[float]) -> Tuple[float, float]:
    """IC 90 % aprox.: probabilidad con el margen, el total o la media de un equipo movidos ±1,645 errores estándar."""
    se_d = math.hypot(p.se_h, p.se_a)
    shifts = []
    for z in (-Z90, Z90):
        shifts += [(z * se_d / 2, -z * se_d / 2), (z * se_d / 2, z * se_d / 2), (z * p.se_h, 0.0), (0.0, z * p.se_a)]
    vals = [v for dh, da in shifts
            if (v := market_prob(p, family, scope, side, line, p.mu_h + dh, p.mu_a + da)) is not None]
    return (min(vals), max(vals)) if vals else (float("nan"), float("nan"))
