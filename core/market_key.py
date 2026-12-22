# core/market_key.py
"""Clave de un mercado de fútbol en sus partes: periodo, familia, línea y lado.

Formas: `<ft|ht|2h|htft>.<familia>[.<línea>].<lado>`, `count.<familia>[_ht|_2h][.<línea>].<lado>` y
`player.<estadística>.<jugador>.<mínimo>` (sin lado: «mínimo o más»). La línea trae su propio punto («2.5»).
"""
from __future__ import annotations

PERIODS = {"ft": "FT", "ht": "1T", "2h": "2T", "htft": "1T/FT", "count": "FT", "player": "FT"}


def split_market_key(key: str) -> dict:
    """{"period", "family", "line", "side"}; todo en None si la clave no tiene ninguna de esas formas."""
    unknown = {"period": None, "family": None, "line": None, "side": None}
    scope, *parts = str(key).split(".")
    if scope not in PERIODS or len(parts) < 2:
        return unknown
    family, *line, last = parts
    period = PERIODS[scope]
    try:
        if scope == "player":
            return {"period": period, "family": f"player_{family}", "line": float(last), "side": None}
        if scope == "count" and family.endswith(("_ht", "_2h")):
            family, _, half = family.rpartition("_")
            period = PERIODS[half]
        return {"period": period, "family": family, "line": float(".".join(line)) if line else None, "side": last}
    except ValueError:
        return unknown
