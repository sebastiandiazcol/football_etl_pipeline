# core/absences.py
"""Ajuste automático por bajas: qué se probó en cada deporte y si está activo. Se activa solo si baja el error histórico.

Medido el 21/12/2026 en orden temporal (primera mitad para elegir, segunda para juzgar; intervalo del 95 %)."""
from __future__ import annotations

ENABLED = {"football": False, "nba": False, "nhl": False}
RESULT = {
    "football": "descontar la parte de goles y xG de los ausentes no mejoró: Brier 1X2 +0,0027 (de −0,0029 a +0,0084) en 155 partidos",
    "nba": "repartir los minutos y el uso de los ausentes no mejoró: error de minutos +0,04 (de −0,09 a +0,18) en la segunda mitad "
           "de la temporada; el ajuste por equipo tampoco",
    "nhl": "el portero titular entra al cálculo solo si la alineación publicada lo confirma; en la prueba histórica no cambió el error "
           "de forma demostrable",
}


def note(sport: str) -> str:
    return f"Ajuste por bajas {'activo' if ENABLED[sport] else 'desactivado'}: {RESULT[sport]}. Úsalas para descartar, no para subir probabilidades."
