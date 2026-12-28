# analysis/parlays.py
"""Combinadas con probabilidad conjunta.

Claves de mercado: "<periodo>.<familia>.<selección>", p. ej. "ft.1x2.1", "ft.ou.2.5.over",
"ft.home_totals.1.5.under", "ht.btts.yes", "count.corners_total.9.5.over",
"ft.ah.-1.5.home" (hándicap asiático, línea desde el local, puede ser negativa), "ft.h3w.-1.X".

Patas de goles del mismo período se resuelven exactamente con máscaras sobre la matriz de marcadores. Las demás (otro
período, conteos, jugadores) se leen juntas de las vueltas de la simulación (`analysis.same_match`); solo si no hay
vueltas se multiplican.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

GOAL_PERIODS = ("ft", "ht", "2h")
LINE_FAMILIES = {"ou", "home_totals", "away_totals", "ah", "h3w"}
TIER_RANK = {"Alta": 2, "Media": 1, "Baja": 0}
PRESET_MAX_LEG_PROB = 0.85


def parse_key(market_key: str) -> dict:
    parts = market_key.split(".")
    period, family = parts[0], parts[1]
    if family in LINE_FAMILIES or period == "count":
        # count.<family_side>.<line>.<side>  |  ft.ou.<line>.<side>; la línea "2.5" trae su propio punto
        side = parts[-1]
        line_text = ".".join(parts[2:-1])
        line = float(line_text) if line_text else None
        return {"period": period, "family": family, "line": line, "side": side}
    return {"period": period, "family": family, "line": None, "side": parts[2]}


def period_of(market_key: str) -> str:
    return market_key.split(".")[0]


def leg_mask(market_key: str, max_goals: int = 10) -> Optional[np.ndarray]:
    """Máscara booleana sobre la matriz (local × visitante) para patas de goles; None para conteos."""
    k = parse_key(market_key)
    if k["period"] not in GOAL_PERIODS:
        return None
    n = max_goals + 1
    H, A = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
    T = H + A
    fam, sel, line = k["family"], k["side"], k["line"]
    if fam == "1x2":
        return {"1": H > A, "X": H == A, "2": H < A}[sel]
    if fam in ("dc", "double_chance"):
        return {"1X": H >= A, "12": H != A, "X2": H <= A}[sel]
    if fam == "dnb":
        return {"1": H > A, "2": H < A}[sel]
    if fam == "btts":
        both = (H > 0) & (A > 0)
        return both if sel == "yes" else ~both
    if fam == "ou":
        over = T > line
        return over if sel == "over" else ~over
    if fam == "home_totals":
        over = H > line
        return over if sel == "over" else ~over
    if fam == "away_totals":
        over = A > line
        return over if sel == "over" else ~over
    if fam == "ah":
        # cubre si H + línea > A; en línea entera el empate ajustado (push) queda fuera de ambas máscaras
        return (H + line > A) if sel == "home" else (H + line < A)
    if fam == "h3w":
        return {"1": H + line > A, "X": H + line == A, "2": H + line < A}[sel]
    if fam == "clean_sheet":
        return A == 0 if sel == "home" else H == 0
    if fam == "win_to_nil":
        return ((A == 0) & (H > 0)) if sel == "home" else ((H == 0) & (A > 0))
    raise ValueError(f"Mercado desconocido: {market_key}")


def joint_probability(legs: List[str], mats: Dict[str, np.ndarray], count_probs: Dict[str, float]) -> Tuple[float, bool]:
    """(probabilidad conjunta, exacta). Exacta solo si todas las patas son de goles del mismo período, sin DNB ni hándicap de línea entera (push)."""
    if not legs:
        return 0.0, True
    exact = True
    prob = 1.0
    by_period: Dict[str, List[str]] = {}
    for leg in legs:
        period = period_of(leg)
        if period in GOAL_PERIODS:
            by_period.setdefault(period, []).append(leg)
        else:
            p = count_probs.get(leg)
            if p is None:
                raise KeyError(f"Sin probabilidad para la pata de conteo {leg}")
            prob *= float(p)
            exact = False
    if len(by_period) > 1:
        exact = False
    for period, period_legs in by_period.items():
        mat = mats[period]
        mask = np.ones(mat.shape, dtype=bool)
        for leg in period_legs:
            kl = parse_key(leg)
            if kl["family"] == "dnb" or (kl["family"] == "ah" and kl["line"] % 1 == 0):
                exact = False
            mask &= leg_mask(leg, mat.shape[0] - 1)
        prob *= float(mat[mask].sum())
    return prob, exact


def joint(legs: List[str], mats: Dict[str, np.ndarray], probs: Dict[str, float], same_match=None) -> Tuple[float, str]:
    """(probabilidad conjunta, cómo salió): «exacta» de la tabla de marcadores, «vueltas» de la simulación (`same_match`) o
    «multiplicada» si faltan las vueltas o alguna pata no está en ellas. `probs`: la probabilidad publicada de cada pata."""
    prob, exact = joint_probability(legs, mats, probs)
    if exact:
        return prob, "exacta"
    if same_match is None or any(leg not in probs for leg in legs):
        return prob, "multiplicada"
    return tuple(same_match.joint(legs, probs))


def _worst_tier(tiers: List[str]) -> str:
    if not tiers:
        return "Baja"
    return min(tiers, key=lambda t: TIER_RANK.get(t, 0))


def _ticket(rows: pd.DataFrame, mats, probs, same_match=None) -> Optional[dict]:
    if rows.empty:
        return None
    keys = rows["market_key"].tolist()
    prob, how = joint(keys, mats, probs, same_match)
    legs = [
        {
            "market_key": r.market_key,
            "label": r.label,
            "family": r.family,
            "period": getattr(r, "period", ""),
            "prob": float(r.prob),
            "p05": float(getattr(r, "p05", np.nan)),
            "p95": float(getattr(r, "p95", np.nan)),
            "tier": getattr(r, "tier", "Baja"),
        }
        for r in rows.itertuples(index=False)
    ]
    return {
        "legs": legs,
        "prob": prob,
        "fair_odd": (1.0 / prob) if prob > 0 else None,
        "exact": how == "exacta",
        "how": how,
        "tier": _worst_tier([l["tier"] for l in legs]),
    }


def _pick_distinct_families(cands: pd.DataFrame, n_legs: int) -> pd.DataFrame:
    chosen, seen = [], set()
    for idx, row in cands.iterrows():
        if row["family"] in seen:
            continue
        seen.add(row["family"])
        chosen.append(idx)
        if len(chosen) == n_legs:
            break
    return cands.loc[chosen] if len(chosen) == n_legs else cands.iloc[0:0]


def build_presets(signals: pd.DataFrame, mats: Dict[str, np.ndarray], probs: Dict[str, float], same_match=None) -> Dict[str, Optional[dict]]:
    """'conservadora' (2 patas) y 'equilibrada' (3 patas), familias distintas, pata ≤ 85%, orden por P05."""
    if signals is None or signals.empty:
        return {"conservadora": None, "equilibrada": None}
    cands = signals[pd.to_numeric(signals["prob"], errors="coerce") <= PRESET_MAX_LEG_PROB]
    sort_col = "p05" if "p05" in cands.columns else "prob"
    cands = cands.sort_values(sort_col, ascending=False)
    return {
        "conservadora": _ticket(_pick_distinct_families(cands, 2), mats, probs, same_match),
        "equilibrada": _ticket(_pick_distinct_families(cands, 3), mats, probs, same_match),
    }
