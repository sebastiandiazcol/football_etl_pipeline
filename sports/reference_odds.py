"""Segunda casa para NBA y NHL: bwin, a través de 365Scores (gratis, la misma API que ya usa la app).

Rushbet y BetPlay son el mismo proveedor (Kambi): dos precios, una sola opinión. bwin es de Entain. El consenso promedia
PROVEEDORES, no casas.

365Scores llama «Menos de» a la primera opción de todos los totales, sea cual sea su precio: el texto no dice cuál es
cuál. El sentido se lee de los precios, línea por línea: «más de» no puede ser más probable con una línea más alta. La
línea que admite las dos lecturas queda fuera y se cuenta (`attrs["totals_left_out"]`); nunca se le pone el sentido de
las demás. Medido el 23/12/2026 en el historial guardado: quedan fuera 134 de 363 líneas de NHL y 64 de 275 de NBA, casi
siempre la más pareja del partido; la cuota de apertura de un total puede ser del otro lado y eso no se corrige aquí.
Verificado el 21/12/2026: el total de NHL incluye prórroga (6,5 en 5 partidos: a 1,3 puntos o menos de Kambi).
"""
from __future__ import annotations

from itertools import product
from typing import List, Optional

import pandas as pd

from sports.http import BASE, BASE_PARAMS

COLOMBIA = 109             # sin país, 365Scores responde sin ninguna cuota
HOUSES = {4: "bwin"}
PROVIDERS = {"rsico": "Kambi", "betplay": "Kambi", "bwin": "Entain"}
FAMILIES = {16: "moneyline", 33: "moneyline", 48: "spread", 35: "spread", 45: "total", 34: "total"}
COLUMNS = ["house", "offer_id", "family", "scope", "side", "line", "odds", "opening", "fair", "overround", "participant"]
KEYS = ["family", "scope", "side", "line", "participant"]
TOLERANCE = 0.01           # un punto, unas dos veces el redondeo de las cuotas: una diferencia menor no decide el sentido
MAX_TOTALS = 10            # más líneas que esto en un partido no se han visto (son 2 o 3); con más no se prueba nada


def _rate(option: dict, key: str) -> Optional[float]:
    v = (option.get(key) or {}).get("decimal")
    return float(v) if v and float(v) > 1 else None


def _first_is_over(totals: List[dict], tolerance: float = TOLERANCE) -> List[Optional[bool]]:
    """Por línea: ¿la primera opción es «más de»? None si los precios no lo aclaran.

    Se prueban las dos lecturas de cada línea y se descartan las combinaciones en que la probabilidad de «más de» sube
    con la línea más que `tolerance`. Una línea tiene sentido solo si todas las combinaciones que quedan la leen igual."""
    if not 0 < len(totals) <= MAX_TOTALS:
        return [None] * len(totals)
    share = [(1 / t["a"]) / (1 / t["a"] + 1 / t["b"]) for t in totals]
    pairs = [(i, j) for i, low in enumerate(totals) for j, high in enumerate(totals) if low["line"] < high["line"]]
    seen = [set() for _ in totals]
    for reading in product((True, False), repeat=len(totals)):
        over = [s if first else 1 - s for s, first in zip(share, reading)]
        if all(over[j] - over[i] <= tolerance for i, j in pairs):
            for found, first in zip(seen, reading):
                found.add(first)
    return [next(iter(found)) if len(found) == 1 else None for found in seen]


def parse_lines(cfg, payload: Optional[dict]) -> pd.DataFrame:
    """Una fila por lado de cada mercado: cuota, cuota de apertura (la primera que vio 365Scores) y prob. sin margen."""
    found = []
    for ln in (payload or {}).get("lines") or []:
        family, house = FAMILIES.get(ln.get("lineTypeId")), HOUSES.get(ln.get("bookmakerId"))
        opts = sorted(ln.get("options") or [], key=lambda o: o.get("num") or 0)
        if family is None or house is None or len(opts) != 2:
            continue
        a, b = _rate(opts[0], "rate"), _rate(opts[1], "rate")
        value = pd.to_numeric(ln.get("internalOptionValue"), errors="coerce")
        if a is None or b is None or (family != "moneyline" and pd.isna(value)):
            continue
        found.append(dict(house=house, offer_id=ln.get("lineId"), family=family, a=a, b=b, a0=_rate(opts[0], "originalRate"),
                          b0=_rate(opts[1], "originalRate"), line=None if family == "moneyline" else float(value)))
    for house in {x["house"] for x in found}:
        totals = [x for x in found if x["family"] == "total" and x["house"] == house]
        for x, first in zip(totals, _first_is_over(totals)):
            x["first_over"] = first
    rows, left_out = [], 0
    for x in found:
        sides, lines = ("home", "away"), (x["line"], None if x["line"] is None else -x["line"])
        openings = (x["a0"], x["b0"])
        if x["family"] == "total":
            if x["first_over"] is None and x["a"] != x["b"]:
                left_out += 1
                continue
            sides, lines = (("over", "under") if x["first_over"] else ("under", "over")), (x["line"], x["line"])
            if x["first_over"] is None:               # precios iguales: los dos lados valen lo mismo; la apertura no se puede repartir
                openings = (None, None)
        total = 1 / x["a"] + 1 / x["b"]
        for side, line, odds, opening in zip(sides, lines, (x["a"], x["b"]), openings):
            rows.append(dict(house=x["house"], offer_id=x["offer_id"], family=x["family"], scope="game", side=side,
                             line=line, odds=odds, opening=opening, fair=1 / odds / total, overround=total - 1,
                             participant=None))
    out = pd.DataFrame(rows, columns=COLUMNS).astype({"line": float, "odds": float, "opening": float})
    out.attrs["totals_left_out"] = left_out          # líneas de total sin sentido legible: no entran y aquí se cuentan
    return out


def fetch(cfg, game_id: int, client) -> pd.DataFrame:
    _, data = client.get_json(f"{BASE}/bets/lines/", dict(BASE_PARAMS, games=int(game_id), userCountryId=COLOMBIA))
    return parse_lines(cfg, data)


def consensus(by_house: pd.DataFrame) -> pd.DataFrame:
    """Probabilidad sin margen por mercado: promedio dentro de cada proveedor y luego entre proveedores."""
    d = by_house.dropna(subset=["fair"])
    if d.empty:
        return pd.DataFrame(columns=[*KEYS, "consensus", "n_providers", "providers"])
    d = d.assign(provider=d["house"].map(PROVIDERS).fillna(d["house"]))
    by = d.groupby([*KEYS, "provider"], dropna=False, as_index=False)["fair"].mean()
    return by.groupby(KEYS, dropna=False, as_index=False).agg(
        consensus=("fair", "mean"), n_providers=("provider", "nunique"), providers=("provider", lambda s: ", ".join(sorted(s))))
