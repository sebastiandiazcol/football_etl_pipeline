# config/team_aliases.py
"""Alias de equipos para emparejar el nombre de la fuente de estadísticas con el de la casa de apuestas.

Cada grupo reúne nombres del mismo club tal como aparecen en una u otra fuente. No importa el orden ni las
mayúsculas, tildes o afijos (FC, CF, Club...): se comparan ya normalizados. Editable: si un partido sale como
"no encontrado" y en la lista de candidatos ves al equipo con otro nombre, añade aquí el par.
"""
from __future__ import annotations

TEAM_ALIASES = [
    ("Inter Milan", "Inter", "Internazionale", "Inter de Milán"),
    ("Brujas", "Club Brugge", "Club Brujas"),
    ("Estrella Roja", "Crvena Zvezda", "Red Star Belgrade", "Estrella Roja de Belgrado"),
    ("Colonia", "FC Köln", "Köln", "1. FC Köln"),
    ("Nápoles", "Napoli"),
    ("Bayern Munich", "Bayern München", "Bayern de Múnich"),
    ("Olympique de Marsella", "Marsella", "Marseille", "Olympique Marseille"),
    ("Olympiacos", "Olympiakos Piraeus", "Olympiakos"),
    ("Sporting de Lisboa", "Sporting CP", "Sporting Lisbon", "Sporting Lisboa"),
    ("Atlético de Madrid", "Atlético Madrid", "Atl. Madrid"),
    ("PSG", "Paris Saint-Germain", "Paris SG", "Paris Saint Germain"),
    ("AC Milan", "Milan"),
    ("Oporto", "FC Porto", "Porto"),
    ("Mónaco", "AS Monaco", "Monaco"),
    ("Slavia Praga", "Slavia Prague", "SK Slavia Praha"),
    ("Sparta Praga", "Sparta Prague", "AC Sparta Praha"),
    ("Dinamo Zagreb", "GNK Dinamo Zagreb", "Dinamo de Zagreb"),
    ("Shakhtar Donetsk", "Shakhtar", "Shajtar Donetsk"),
    ("Copenhague", "FC Copenhagen", "FC København", "Copenhagen"),
    ("Union St. Gilloise", "Royale Union Saint-Gilloise", "Union Saint-Gilloise", "Union SG"),
    ("Manchester United", "Man United", "Man Utd"),
    ("Manchester City", "Man City"),
    ("Borussia Mönchengladbach", "Mönchengladbach", "M'gladbach", "Gladbach"),
    ("Eintracht Frankfurt", "Eintracht Fráncfort", "Frankfurt"),
    ("Atlético Nacional", "Nacional", "Atl. Nacional"),
    ("Independiente Medellín", "DIM", "Medellín", "Deportivo Independiente Medellín"),
    ("Independiente Santa Fe", "Santa Fe"),
    ("América de Cali", "América", "America de Cali"),
    ("Athletic Club", "Athletic Bilbao", "Athletic de Bilbao"),
    ("RC Deportivo", "Deportivo A Coruña", "Deportivo La Coruña", "Deportivo de La Coruña"),
    ("Racing de Santander", "Racing Santander"),
    ("Wolves", "Wolverhampton Wanderers", "Wolverhampton"),
    ("Ittihad Jeddah", "Al Ittihad (KSA)"),
    ("Damac", "Al Dhamk"),
    ("Petrol Asyut", "Asyut Petroleum"),
    ("RSB Berkane", "Renaissance Sportive De Berkane"),
    ("Junior", "Junior de Barranquilla", "Atlético Junior", "Junior FC"),
]
