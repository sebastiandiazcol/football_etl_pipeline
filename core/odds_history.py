# core/odds_history.py
"""Antecedentes por tramo de cuota: cuánto habría dejado apostar SIEMPRE lo mismo a todo lo que paga una cuota.

Medido el 21/12/2026 con resultados y cuotas públicas de fútbol (football-data.co.uk, copia de
github.com/xgabora/Club-Football-Match-Data-2000-2025): 1X2 y más/menos de 2.5 goles, partidos desde 2010. «Precio normal» es el
de una casa; «mejor precio», el más alto entre muchas casas (no siempre alcanzable)."""
from __future__ import annotations

from typing import List

MATCHES = 179_810
# (desde, hasta, apuestas, acierto %, acierto necesario %, resultado por 100 a precio normal, ídem al mejor precio)
BANDS = [
    (1.30, 1.45, 18_024, 70.3, 72.0, -2.4, 1.2),
    (1.45, 1.60, 41_303, 62.4, 65.0, -4.0, -0.4),
    (1.65, 1.80, 76_008, 54.9, 57.9, -5.2, -1.3),
    (1.75, 1.85, 54_079, 52.5, 55.5, -5.4, -1.3),
    (1.95, 2.05, 51_782, 47.5, 50.0, -5.0, -0.7),
    (2.15, 2.35, 62_142, 41.6, 44.6, -6.8, -2.1),
]
# Combinadas simuladas con esas mismas apuestas, de partidos distintos: (qué, cuota media, gana %, resultado por 100 a precio normal)
COMBOS = [
    ("Simple de 1.65–1.80", 1.73, 54.9, -5.2),
    ("Doble de dos favoritos (1.20–1.45 cada uno) que suma 1.65–1.80", 1.73, 55.7, -3.4),
    ("Simple de 3.60–4.00", 3.77, 24.3, -8.5),
    ("Doble de 1.75–2.15 cada una que suma 3.60–4.00", 3.79, 23.6, -10.5),
    ("Cuatro de 1.35–1.45", 3.93, 22.9, -10.2),
    ("Triple de 1.65–1.80 cada una", 5.16, 16.6, -14.8),
]
COMBO_HEAD = ["Jugada", "Cuota media", "Gana", "Resultado por 100"]


def combo_rows() -> List[list]:
    return [[name, f"{o:.2f}", f"{win:.1f} %", f"{r:+.1f}"] for name, o, win, r in COMBOS]


def rows_text() -> List[list]:
    return [[f"{a:.2f}–{b:.2f}", n, f"{hit:.1f} %", f"{need:.1f} %", f"{r:+.1f}", f"{best:+.1f}"] for a, b, n, hit, need, r, best in BANDS]


HEAD = ["Cuota", "Apuestas", "Acertó", "Debía acertar", "Resultado por 100", "Ídem al mejor precio"]
