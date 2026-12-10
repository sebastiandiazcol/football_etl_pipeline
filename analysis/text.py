# analysis/text.py
"""Ayudas de texto en español compartidas por `analysis/` y `ui/` (sin Streamlit)."""
from __future__ import annotations


def plural(n, one: str, many: str) -> str:
    """'1 partido', '0 partidos', '3 partidos'. `n` se muestra como entero."""
    try:
        k = int(round(float(n)))
    except (TypeError, ValueError):
        return f"{n} {many}"
    return f"{k} {one if k == 1 else many}"
