# config/player_aliases.py
"""Alias de jugadores confirmados por el usuario: nombre en la casa (Kambi) -> nombre en el plantel (365scores).

Solo pares confirmados: la app nunca adivina. Los emparejamientos dudosos aparecen en la exportación, en
«Nombres de jugador por confirmar»; si son el mismo jugador, añade aquí el par (mayúsculas y tildes dan igual).
"""
from __future__ import annotations

PLAYER_ALIASES = {
    "Pio Esposito": "Francesco Pio Esposito",
    "Alexander Freeman": "Alex Freeman",          # confirmado 19/12/2026 (Villarreal)
}
