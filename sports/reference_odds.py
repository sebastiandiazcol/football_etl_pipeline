"""Segunda casa para NBA y NHL: bwin, a través de 365Scores (gratis, la misma API que ya usa la app).

Rushbet y BetPlay son el mismo proveedor (Kambi): dos precios, una sola opinión. bwin es de Entain. El consenso promedia
PROVEEDORES, no casas.

365Scores entrega los textos «Más de»/«Menos de» al revés en algunos partidos. El sentido se decide por coherencia: la
probabilidad de «más de» tiene que bajar cuando sube la línea. Si no se puede decidir, el total se descarta.
Verificado el 21/12/2026: el total de NHL incluye prórroga (6,5 en 5 partidos: a 1,3 puntos o menos de Kambi).
"""
from __future__ import annotations

from typing import List, Optional

import pandas as pd

from sports.http import BASE, BASE_PARAMS

COLOMBIA = 109             # sin país, 365Scores responde sin ninguna cuota
HOUSES = {4: "bwin"}
PROVIDERS = {"rsico": "Kambi", "betplay": "Kambi", "bwin": "Entain"}
FAMILIES = {16: "moneyline", 33: "moneyline", 48: "spread", 35: "spread", 45: "total", 34: "total"}
COLUMNS = ["house", "offer_id", "family", "scope", "side", "line", "odds", "opening", "fair", "overround", "participant"]
KEYS = ["family", "scope", "side", "line", "participant"]


def _rate(option: dict, key: str) -> Optional[float]:
    v = (option.get(key) or {}).get("decimal")
    return float(v) if v and float(v) > 1 else None


def _first_is_over(totals: List[dict]) -> Optional[bool]:
    """¿La primera opción es «más de»? None si las líneas no lo aclaran (menos de dos o sin orden)."""
    p = sorted((ln["line"], (1 / ln["a"]) / (1 / ln["a"] + 1 / ln["b"])) for ln in totals)
    steps = [b[1] - a[1] for a, b in zip(p, p[1:]) if b[0] > a[0]]
    if not steps:
        return None
    return True if all(s < 0 for s in steps) else False if all(s > 0 for s in steps) else None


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
    first_over = {h: _first_is_over([x for x in found if x["family"] == "total" and x["house"] == h])
                  for h in {x["house"] for x in found}}
    rows = []
    for x in found:
        sides, lines = ("home", "away"), (x["line"], None if x["line"] is None else -x["line"])
        if x["family"] == "total":
            if first_over[x["house"]] is None:
                continue
            sides, lines = (("over", "under") if first_over[x["house"]] else ("under", "over")), (x["line"], x["line"])
        total = 1 / x["a"] + 1 / x["b"]
        for side, line, odds, opening in zip(sides, lines, (x["a"], x["b"]), (x["a0"], x["b0"])):
            rows.append(dict(house=x["house"], offer_id=x["offer_id"], family=x["family"], scope="game", side=side,
                             line=line, odds=odds, opening=opening, fair=1 / odds / total, overround=total - 1,
                             participant=None))
    out = pd.DataFrame(rows, columns=COLUMNS)
    return out.astype({"line": float, "odds": float, "opening": float})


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
