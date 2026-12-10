# config/leagues.py
"""Tabla de ligas: medias de goles por partido y fuerza relativa.

Los valores son APROXIMADOS (valores típicos de temporadas recientes, elegidos con criterio general de fútbol) y
están pensados para editarse. `home`/`away` = goles medios del local/visitante; `strength` ∈ [0.55, 1.00] es la
calidad relativa de la competición (se usa solo como cociente entre dos ligas, no como valor absoluto).
La coincidencia se hace sobre el nombre completo normalizado de la competición ("España, LaLiga"): el país
desambigua nombres repetidos como "Primera División". Las entradas más específicas van primero.
"""
from __future__ import annotations

DEFAULT_PRIOR = (1.40, 1.15)

# alias de país (normalizados, sin tildes) además del campo `country` de cada entrada
COUNTRY_ALIASES = {
    "espana": ("espana", "spain"),
    "inglaterra": ("inglaterra", "england"),
    "alemania": ("alemania", "germany"),
    "italia": ("italia", "italy"),
    "francia": ("francia", "france"),
    "portugal": ("portugal",),
    "paises bajos": ("paises bajos", "holanda", "netherlands"),
    "belgica": ("belgica", "belgium"),
    "turquia": ("turquia", "turkey", "turkiye"),
    "escocia": ("escocia", "scotland"),
    "argentina": ("argentina",),
    "brasil": ("brasil", "brazil"),
    "colombia": ("colombia",),
    "mexico": ("mexico",),
    "estados unidos": ("estados unidos", "usa", "mls"),
    "chile": ("chile",),
    "ecuador": ("ecuador",),
    "peru": ("peru",),
    "uruguay": ("uruguay",),
    "paraguay": ("paraguay",),
    "arabia saudita": ("arabia saudita", "arabia saudi", "saudi"),
    "japon": ("japon", "japan"),
}


def _e(keywords, country, home, away, strength, second=False):
    """`second=True` marca segundas divisiones (las únicas que aceptan marcadores como "2" o "B" en el nombre)."""
    return {"keywords": tuple(keywords), "country": country, "home": home, "away": away, "strength": strength,
            "second": second}


LEAGUES = [
    # --- Top 5 de Europa
    _e(("laliga", "la liga"), "espana", 1.50, 1.15, 0.95),
    _e(("premier league",), "inglaterra", 1.65, 1.30, 1.00),
    _e(("bundesliga",), "alemania", 1.75, 1.40, 0.95),
    _e(("serie a",), "italia", 1.45, 1.15, 0.93),
    _e(("ligue 1",), "francia", 1.50, 1.20, 0.90),
    # --- Otras ligas europeas
    _e(("primeira liga", "liga portugal"), "portugal", 1.45, 1.10, 0.80),
    _e(("eredivisie",), "paises bajos", 1.80, 1.40, 0.80),
    _e(("pro league", "jupiler"), "belgica", 1.65, 1.30, 0.78),
    _e(("super lig",), "turquia", 1.55, 1.30, 0.75),
    _e(("premiership",), "escocia", 1.50, 1.25, 0.68),
    _e(("championship",), "inglaterra", 1.40, 1.10, 0.80, True),
    _e(("laliga 2", "la liga 2", "segunda division", "laliga hypermotion", "laliga smartbank"), "espana", 1.30, 0.95, 0.72, True),
    _e(("2 bundesliga",), "alemania", 1.65, 1.30, 0.74, True),
    _e(("serie b",), "italia", 1.30, 1.00, 0.72, True),
    _e(("ligue 2",), "francia", 1.35, 1.05, 0.70, True),
    # --- Sudamérica
    _e(("liga profesional", "primera division"), "argentina", 1.25, 0.95, 0.80),
    _e(("serie a", "brasileirao"), "brasil", 1.50, 1.05, 0.85),
    _e(("serie b",), "brasil", 1.30, 0.95, 0.70, True),
    _e(("liga betplay", "primera a", "liga dimayor", "categoria primera a"), "colombia", 1.35, 1.00, 0.72),
    _e(("torneo betplay", "primera b", "categoria primera b"), "colombia", 1.25, 0.95, 0.60, True),
    _e(("primera division",), "chile", 1.45, 1.10, 0.70),
    _e(("liga pro", "serie a"), "ecuador", 1.45, 1.10, 0.68),
    _e(("liga 1",), "peru", 1.50, 1.15, 0.65),
    _e(("primera division", "liga auf"), "uruguay", 1.40, 1.05, 0.70),
    _e(("primera division", "division profesional"), "paraguay", 1.35, 1.05, 0.65),
    # --- Norte y Centroamérica, Asia
    _e(("liga mx", "liga bbva", "apertura", "clausura"), "mexico", 1.55, 1.15, 0.80),
    _e(("mls", "major league soccer"), "estados unidos", 1.70, 1.35, 0.75),
    _e(("saudi pro league", "pro league", "liga profesional saudi"), "arabia saudita", 1.65, 1.30, 0.70),
    _e(("j1 league", "j-league", "j league"), "japon", 1.50, 1.15, 0.72),
    # --- Competiciones continentales de clubes (las más específicas primero)
    _e(("concacaf champions",), "", 1.55, 1.10, 0.75),
    _e(("afc champions",), "", 1.55, 1.15, 0.72),
    _e(("conference league",), "", 1.45, 1.20, 0.90),
    _e(("europa league",), "", 1.50, 1.20, 0.95),
    _e(("champions league",), "", 1.60, 1.25, 1.00),
    _e(("libertadores",), "", 1.40, 1.00, 0.95),
    _e(("sudamericana",), "", 1.35, 1.00, 0.88),
    # --- Copas nacionales relevantes
    _e(("copa betplay",), "colombia", 1.40, 1.00, 0.68),
    _e(("copa del rey",), "espana", 1.55, 1.20, 0.85),
    _e(("fa cup",), "inglaterra", 1.65, 1.30, 0.90),
    _e(("dfb pokal", "dfb-pokal"), "alemania", 1.80, 1.35, 0.88),
    _e(("coppa italia",), "italia", 1.50, 1.20, 0.85),
    _e(("coupe de france",), "francia", 1.55, 1.20, 0.80),
    _e(("copa do brasil",), "brasil", 1.40, 1.00, 0.80),
    _e(("copa argentina",), "argentina", 1.30, 0.95, 0.72),
]
