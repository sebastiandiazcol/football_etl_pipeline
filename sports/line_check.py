"""Coherencia entre las líneas de un mismo jugador: puntos + asistencias debe parecerse a la suma de sus partes.

Una línea que no cuadra (la de un cuarto, otro jugador, un error de la casa) se descarta; nunca se corrige."""
from __future__ import annotations

from typing import Dict, Set

P, R, A = "player_points", "player_rebounds", "player_assists"
PA, PR, RA, PRA = "player_pa", "player_pr", "player_ra", "player_pra"
RELATIONS = ((PA, (P, A)), (PR, (P, R)), (RA, (R, A)), (PRA, (P, R, A)), (PRA, (P, RA)), (PRA, (PR, A)), (PRA, (PA, R)))
MIN_GAP, REL_GAP = 3.0, 0.15   # admitido: 3 puntos o 15 % de la combinada (en 787 comparaciones reales el máximo fue 2)
REASON = "línea incoherente con las otras del jugador"


def _broken(lines: Dict[str, float]) -> list:
    bad = []
    for total, parts in RELATIONS:
        if total not in lines:
            continue
        known = [lines[p] for p in parts if p in lines]
        if len(known) == len(parts) and abs(lines[total] - sum(known)) > max(MIN_GAP, REL_GAP * lines[total]):
            bad.append({total, *parts})
        else:
            bad += [{total, p} for p in parts if p in lines and lines[p] > lines[total]]   # la parte supera al total
    return bad


def incoherent(lines: Dict[str, float]) -> Set[str]:
    """Familias a descartar. Se quita la línea que rompe más relaciones y se repite; con empate se quitan todas."""
    left, out = {k: float(v) for k, v in lines.items() if v is not None}, set()
    while True:
        bad = _broken(left)
        if not bad:
            return out
        votes = {f: sum(f in b for b in bad) for f in set().union(*bad)}
        worst = {f for f, n in votes.items() if n == max(votes.values())}
        out |= worst
        left = {k: v for k, v in left.items() if k not in worst}
