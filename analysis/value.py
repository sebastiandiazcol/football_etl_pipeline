# analysis/value.py
"""Valor del modelo frente al mercado: une probabilidades (variante mezcla) con cuotas reales.

Reglas de etiqueta, en este orden: sin cuota no hay fila; `|prob − justa| > 0.15` → Revisar; `ev_low > 0`, nivel ≠ Baja
y comparación no aproximada → Valor firme; `ev_blend > 0.02` y nivel ≠ Baja → Valor posible; si no, Sin valor.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from analysis.odds import HOUSES

NICHE_FAMILIES = {"corners", "tarjetas", "faltas", "tiros", "mitades", "equipo", "handicap", "jugadores"}
VALUE_COLUMNS = ["market_key", "label", "family", "period", "prob", "p05", "p95", "tier", "odd", "house",
                 "odd_rushbet", "odd_betplay", "implied", "fair_market", "overround", "edge", "ev", "ev_low",
                 "prob_blend", "ev_blend", "kelly_quarter", "approx", "niche", "flag"]
FLAGS = ("Valor firme", "Valor posible", "Revisar", "Sin valor")
CONTRADICTION = 0.15
BLEND_MIN_EV = 0.02


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=VALUE_COLUMNS)


def _flag(prob: float, fair: float, ev_low: float, ev_blend: float, tier: str, approx: bool) -> str:
    if np.isfinite(fair) and abs(prob - fair) > CONTRADICTION:
        return "Revisar"
    if np.isfinite(ev_low) and ev_low > 0 and tier != "Baja" and not approx:
        return "Valor firme"
    if np.isfinite(ev_blend) and ev_blend > BLEND_MIN_EV and tier != "Baja":
        return "Valor posible"
    return "Sin valor"


def value_table(markets: pd.DataFrame, odds: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Una fila por `market_key` con cuota mapeada; la mejor cuota entre casas (se conservan ambas)."""
    if markets is None or markets.empty or odds is None or odds.empty:
        return _empty()
    mk = markets[markets["variant"] == "mezcla"].drop_duplicates("market_key").copy()
    for col, default in (("p05", np.nan), ("p95", np.nan), ("tier", "Baja")):
        if col not in mk.columns:
            mk[col] = default
    od = odds[odds["mapped"].eq(True) & odds["market_key"].notna()].copy()
    od = od[pd.to_numeric(od["odd"], errors="coerce") > 1.0]
    if mk.empty or od.empty:
        return _empty()
    od["odd"] = od["odd"].astype(float)
    od = od.sort_values(["odd", "house"], ascending=[False, True], kind="stable")
    best = od.drop_duplicates("market_key", keep="first")
    by_house = od.pivot_table(index="market_key", columns="house", values="odd", aggfunc="max")
    best = best.set_index("market_key")
    odd_cols = ["house", "odd", "implied", "fair_market", "overround", "approx"]
    df = mk.drop(columns=[c for c in odd_cols if c in mk.columns]).set_index("market_key").join(best[odd_cols], how="inner")
    if df.empty:
        return _empty()
    for house in HOUSES.values():
        df[f"odd_{house.lower()}"] = by_house[house].reindex(df.index) if house in by_house else np.nan
    df = df.reset_index()
    df["family"] = np.where(df["market_key"].str.startswith("player."), "jugadores", df["family"])
    for col in ("prob", "p05", "p95", "implied", "fair_market", "overround", "odd"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)
    df["approx"] = df["approx"].eq(True)
    df["edge"] = df["prob"] - df["fair_market"]
    df["ev"] = df["prob"] * df["odd"] - 1.0
    df["ev_low"] = df["p05"] * df["odd"] - 1.0
    ref = df["fair_market"].where(df["fair_market"].notna(), df["implied"])
    df["prob_blend"] = (df["prob"] + ref) / 2.0
    df["ev_blend"] = df["prob_blend"] * df["odd"] - 1.0
    b = df["odd"] - 1.0
    df["kelly_quarter"] = (((b * df["prob_blend"] - (1.0 - df["prob_blend"])) / b).clip(lower=0.0) / 4.0)
    df["niche"] = df["family"].isin(NICHE_FAMILIES)
    df["flag"] = [_flag(r.prob, r.fair_market, r.ev_low, r.ev_blend, r.tier, r.approx) for r in df.itertuples()]
    return df[VALUE_COLUMNS].reset_index(drop=True)


def blue_oceans(value: pd.DataFrame, top: int = 10) -> pd.DataFrame:
    """Valor firme o posible en familias nicho, por `ev_low` descendente (NaN al final)."""
    if value is None or value.empty:
        return _empty()
    sel = value[value["niche"] & value["flag"].isin(("Valor firme", "Valor posible"))]
    return sel.sort_values("ev_low", ascending=False, na_position="last", kind="stable").head(top).reset_index(drop=True)


def unmapped_offers(odds: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Ofertas de la casa que el modelo no sabe mapear (para mostrarlas sin comparar)."""
    cols = ["house", "criterion", "odd"]
    if odds is None or odds.empty:
        return pd.DataFrame(columns=cols)
    return odds[~odds["mapped"].eq(True)][cols].reset_index(drop=True)
