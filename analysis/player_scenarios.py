# analysis/player_scenarios.py
"""Escenarios por jugador (sección 10 de la especificación): titular, suplente y sin alineación publicada.

Entre un escenario y otro solo cambian los minutos esperados. Las tasas del jugador y el ajuste por rival son los de
`analysis.players.player_rates`, y la probabilidad sale de su misma cuenta (`scenario_probs`): el escenario «titular» de
un archivo sin alineación dice lo que diría el archivo exportado con ese jugador de titular.
"""
from __future__ import annotations

import math
from typing import Iterable, List, Optional

import pandas as pd

from analysis.odds import normalize_player
from analysis.players import PROP_MARKETS, scenario_probs

# (clave, cómo se llama en el archivo, columna de minutos de `player_rates`)
BASES = (("starter", "titular", "minutes_starter"), ("sub", "suplente", "minutes_sub"),
         ("history", "sin alineación", "minutes_history"))
# Jugadores en la tabla del resumen (a datos_completos.json van todos los que tienen cuota). Cada fila ocupa unos 150
# bytes y el resumen de fútbol ya llega a su tope de tamaño: con 5 la tabla cuesta lo que cinco jugadores de la sección 9.
LIMIT = 5
TITLE = "### Escenarios por jugador: titular / suplente / sin alineación publicada"


def _today(basis: str) -> Optional[str]:
    """Cuál de las tres bases usa hoy el archivo, según `minutes_basis`; None si el jugador no juega."""
    if "titular" in basis:
        return "starter"
    if "suplente" in basis:
        return "sub"
    return "history" if "historial" in basis else None


def _short(label: str) -> str:
    """«{name}: 2+ remates» → «2+ remates»; «{name} marca» → «Marca»."""
    text = label.replace("{name}: ", "").replace("{name} ", "")
    return text[:1].upper() + text[1:]


def _num(x) -> Optional[float]:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else float(x)


def _own(r: dict, col: str, key: str) -> Optional[float]:
    """La probabilidad `col` en la base `key` si la fila ya la trae calculada para ese papel (`p_card_starter`…): la de un
    modelo que no es «tasa × minutos», como la tarjeta de `analysis.player_discipline`. None si no la trae."""
    x = pd.to_numeric(r.get(f"{col}_{key}"), errors="coerce")
    return None if pd.isna(x) else float(x)


def _cells(r: dict, col: str, probs: dict) -> dict:
    """Probabilidad de `col` en cada base y `by_role`: si son las de un modelo por papel. Donde la cuenta de siempre no da
    número (0 minutos esperados en esa base), tampoco se da."""
    usual = {key: _num(probs[key][col]) for key, _, _ in BASES}
    own = {key: _own(r, col, key) for key, _, _ in BASES}
    if any(v is None for v in own.values()):
        return dict(by_role=False, **usual)
    return dict(by_role=True, **{key: own[key] if usual[key] is not None else None for key in usual})


def rows(players: Optional[pd.DataFrame], market_keys: Iterable[str], first: Iterable[str] = ()) -> List[dict]:
    """Una fila por jugador disponible con cuota hoy: sus minutos en las tres bases y, de cada mercado suyo con cuota, la
    probabilidad con cada una. Orden: los de `first` (jugadores de una selección impresa) y después de más a menos minutos
    esperados. Vacío si el análisis es anterior a las tres bases."""
    if players is None or players.empty or any(col not in players.columns for _, _, col in BASES):
        return []
    priced: dict = {}                                                   # nombre normalizado -> {(tipo, n): clave del mercado}
    for k in market_keys:
        parts = str(k).split(".")
        if parts[0] == "player" and len(parts) >= 4:
            priced.setdefault(".".join(parts[2:-1]), {})[(parts[1], parts[-1])] = str(k)
    ahead = [normalize_player(str(n)) for n in first]
    out = []
    for r in players.to_dict("records"):
        norm = normalize_player(str(r["player_name"]))
        basis = str(r.get("minutes_basis") or "")
        today = _today(basis)
        if norm not in priced or not r.get("available", True) or today is None:
            continue
        probs = {key: scenario_probs(r, float(r[col])) for key, _, col in BASES}
        markets = [dict(market_key=priced[norm][(kind, str(n))], label=_short(label), column=col, **_cells(r, col, probs))
                   for col, kind, n, label in PROP_MARKETS if (kind, str(n)) in priced[norm]]
        if not any(m[key] is not None for m in markets for key, _, _ in BASES):
            continue                                                    # sin partidos suficientes: no hay probabilidad
        out.append(dict(player=str(r["player_name"]), team=r.get("team_name"), today=today, official="oficial" in basis,
                        expected_minutes=_num(float(r["expected_minutes"])),
                        minutes={key: _num(float(r[col])) for key, _, col in BASES}, markets=markets,
                        _rank=(ahead.index(norm) if norm in ahead else len(ahead), -float(r["expected_minutes"]))))
    out.sort(key=lambda x: x["_rank"])
    return [{k: v for k, v in r.items() if k != "_rank"} for r in out]


def _triple(d: dict, scale: float) -> str:
    """«titular/suplente/sin alineación»; una base sin probabilidad (0 minutos esperados) dice «sin dato»."""
    return "/".join("sin dato" if d.get(key) is None else f"{d[key] * scale:.0f}" for key, _, _ in BASES)


def markdown(found: List[dict]) -> str:
    """Tabla del resumen: hasta LIMIT jugadores cuya alineación todavía no es oficial. Con alineación oficial, quién sale ya
    es un hecho y el archivo usa esa base: no queda nada que comparar. Solo columnas de mercados con cuota hoy."""
    shown = [r for r in found if not r["official"]][:LIMIT]
    if not shown:
        return ""
    names = {key: name for key, name, _ in BASES}
    cols = [(col, _short(label)) for col, _, _, label in PROP_MARKETS if any(m["column"] == col for r in shown for m in r["markets"])]
    by_role = [label for col, label in cols if any(m["column"] == col and m.get("by_role") for r in shown for m in r["markets"])]
    lines = [TITLE, "",
             f"Jugadores con cuota hoy (hasta {LIMIT}) sin alineación oficial. Celdas: titular/suplente/sin alineación (minutos "
             "esperados; lo demás, probabilidad en %). Mismas tasas y ajuste por rival de la tabla de arriba: solo cambian los minutos. "
             "«Hoy» = la base que usa el archivo. Con la alineación oficial vale la que corresponda; si no es convocado, se descarta."
             + (f" {', '.join(by_role)}: la del modelo de jugadores en cada papel, no la misma tasa con otros minutos; de suplente, "
                "«si entra»." if by_role else ""), "",
             "| " + " | ".join(["Jugador", "Hoy", "Minutos", *[label for _, label in cols]]) + " |", "|" + "---|" * (3 + len(cols))]
    for r in shown:
        by = {m["column"]: m for m in r["markets"]}
        cells = [f"{r['player']} ({r['team']})", names[r["today"]], _triple(r["minutes"], 1.0),
                 *[_triple(by[col], 100.0) if col in by else "—" for col, _ in cols]]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
