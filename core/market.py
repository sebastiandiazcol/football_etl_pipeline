# core/market.py
"""¿Es posible este mercado? Quitar el margen solo tiene sentido con TODOS los resultados de una misma apuesta.

La suma de 1/cuota de un mercado completo es 1 más el margen de la casa. Si da menos de 1 o un margen absurdo, faltan
resultados o se juntaron apuestas que no son contrarias: ese mercado queda sin probabilidad («sin dato»)."""
from __future__ import annotations

MIN_SUM, MAX_SUM = 0.995, 1.50          # el margen más alto visto en un mercado completo es 31 % (descanso/final, 9 resultados)
MAX_NEGATIVE_COST = 0.03                # dos casas pueden diferir un poco; más que esto es un mercado mal emparejado
BAD_MARKET = "mercado imposible: la cuota paga más que su probabilidad sin margen"


def valid_sum(total):
    """`total` = suma de 1/cuota (dividida entre 2 en doble oportunidad). Vale para un número o una serie."""
    return (total >= MIN_SUM) & (total <= MAX_SUM)


def impossible(fair: float, odds: float) -> bool:
    return fair * odds > 1 + MAX_NEGATIVE_COST
