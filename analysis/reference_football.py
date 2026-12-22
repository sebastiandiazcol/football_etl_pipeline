# analysis/reference_football.py
"""Segunda opinión de precios en fútbol: bwin (Entain), a través de 365Scores.

Rushbet y BetPlay usan el mismo proveedor (Kambi): dos precios, una sola opinión. El consenso promedia PROVEEDORES.
Por ahora es informativo: no cambia probabilidades, valor ni selecciones, y bwin nunca se ofrece como cuota para apostar.
Verificado el 21/12/2026 en 20 partidos: frente a Kambi difiere 1-2 puntos de media y las etiquetas «Más/Menos» vienen bien
(en NHL llegan invertidas); aun así se comprueba que «más de» sea menos probable cuanto más alta la línea.
"""
from __future__ import annotations

from typing import List, Optional

import pandas as pd

from core.market import valid_sum

HOUSE = "bwin"
BOOKMAKER_ID = 4
COLUMNS = ["house", "market_key", "odd", "opening", "fair"]
CONSENSUS_COLUMNS = ["market_key", "kambi", "kambi_odd", "kambi_house", "bwin", "bwin_odd", "bwin_opening", "consensus",
                     "n_providers"]
_RESULT = {1: "ft", 5: "ht", 6: "2h"}
_YES_NO = {12: "ft.btts", 13: "2h.btts"}
_TOTALS = {3: "ft.ou", 9: "ht.ou", 137: "count.corners_total"}
_BLOCK_ORDER = ("ft.1x2.", "ft.dc.", "ft.dnb.", "ft.ou.", "ft.btts.", "ft.ah.", "ht.1x2.", "ht.ou.", "2h.", "count.corners_total.")


def _rate(option: dict, key: str = "rate") -> Optional[float]:
    value = (option.get(key) or {}).get("decimal")
    return float(value) if value and float(value) > 1 else None


def _keys(line: dict, options: List[dict]) -> Optional[List[str]]:
    """Claves de mercado del modelo, en el orden de las opciones; None si la línea no se usa."""
    kind, names = line.get("lineTypeId"), [str(o.get("name") or "").strip() for o in options]
    if kind in _RESULT and names == ["1", "X", "2"]:
        return [f"{_RESULT[kind]}.1x2.{n}" for n in names]
    if kind == 14 and sorted(names) == ["12", "1X", "X2"]:
        return [f"ft.dc.{n}" for n in names]
    if kind == 15 and names == ["Local", "Visitante"]:
        return ["ft.dnb.1", "ft.dnb.2"]
    if kind in _YES_NO and [n.lower() for n in names] in (["sí", "no"], ["si", "no"]):
        return [f"{_YES_NO[kind]}.yes", f"{_YES_NO[kind]}.no"]
    value = pd.to_numeric(line.get("internalOptionValue"), errors="coerce")
    if pd.isna(value):
        return None
    if kind == 11 and names == ["Local", "Visitante"] and options[0].get("lead") is not None:
        home_line = float(options[0]["lead"]) + 0.0
        return [f"ft.ah.{home_line:g}.home", f"ft.ah.{home_line:g}.away"]
    if kind in _TOTALS and sorted(names) == ["Menos de", "Más de"]:
        return [f"{_TOTALS[kind]}.{float(value):g}.{'over' if n == 'Más de' else 'under'}" for n in names]
    return None


def _labels_state(lines: List[dict]) -> Optional[bool]:
    """¿«Más de» baja al subir la línea? True = etiquetas bien, False = invertidas, None = no se puede saber."""
    points = sorted((float(x["value"]), x["fair_over"]) for x in lines)
    steps = [b[1] - a[1] for a, b in zip(points, points[1:]) if b[0] > a[0]]
    if not steps:
        return None
    return True if all(s < 0 for s in steps) else False if all(s > 0 for s in steps) else None


def parse(payload: Optional[dict]) -> pd.DataFrame:
    """Una fila por resultado: cuota, apertura (la primera que vio 365Scores, sin hora) y probabilidad sin margen."""
    found = []
    for line in (payload or {}).get("lines") or []:
        if line.get("bookmakerId") != BOOKMAKER_ID:
            continue
        options = sorted(line.get("options") or [], key=lambda o: o.get("num") or 0)
        keys, odds = _keys(line, options), [_rate(o) for o in options]
        if not keys or len(keys) != len(options) or None in odds:
            continue
        total, target = sum(1 / o for o in odds), 2.0 if line["lineTypeId"] == 14 else 1.0
        if not valid_sum(total / target):
            continue
        fair = [target / o / total for o in odds]
        item = dict(kind=line["lineTypeId"], keys=keys, odds=odds, opening=[_rate(o, "originalRate") for o in options], fair=fair)
        if line["lineTypeId"] in _TOTALS:
            item.update(value=line["internalOptionValue"], fair_over=next(p for k, p in zip(keys, fair) if k.endswith(".over")))
        found.append(item)
    totals = [x for x in found if "value" in x]
    state = {k: _labels_state([x for x in totals if x["kind"] == k]) for k in {x["kind"] for x in totals}}
    trusted = True in state.values() and False not in state.values()      # una línea suelta vale si las demás vienen bien
    rows = []
    for x in found:
        keys = x["keys"]
        if "value" in x:
            ok = state[x["kind"]]
            if ok is None and (not trusted or sum(t["kind"] == x["kind"] for t in totals) > 1):
                continue
            if ok is False:
                keys = [k[:-4] + "under" if k.endswith("over") else k[:-5] + "over" for k in keys]
        rows += [dict(house=HOUSE, market_key=k, odd=o, opening=op, fair=p) for k, o, op, p in zip(keys, x["odds"], x["opening"], x["fair"])]
    out = pd.DataFrame(rows, columns=COLUMNS).drop_duplicates("market_key").reset_index(drop=True)
    return out.astype({"odd": float, "opening": float, "fair": float})


def fetch(game_id: int, client=None) -> pd.DataFrame:
    """Cuotas de bwin de un partido. Lanza `StopRun` ante 403/429 (no se insiste)."""
    from extract.api_client import BASE, BASE_PARAMS, football_client
    from sports.reference_odds import COLOMBIA

    client = client or football_client(max_requests=3)
    _, data = client.get_json(f"{BASE}/bets/lines/", dict(BASE_PARAMS, games=int(game_id), userCountryId=COLOMBIA))
    return parse(data)


def consensus(kambi: Optional[pd.DataFrame], reference: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Por mercado: Kambi (media de sus casas y mejor cuota), bwin y la media de los proveedores que lo ofrecen."""
    left = pd.DataFrame(columns=["market_key", "kambi", "kambi_odd", "kambi_house"])
    if kambi is not None and not kambi.empty:
        k = kambi[kambi["mapped"].astype(bool) & kambi["market_key"].notna()].dropna(subset=["fair_market", "odd"])
        k = k.assign(fair_market=pd.to_numeric(k["fair_market"]), odd=pd.to_numeric(k["odd"]))
        best = k.sort_values("odd", ascending=False).drop_duplicates("market_key").set_index("market_key")
        left = (k.groupby("market_key")["fair_market"].mean().rename("kambi").to_frame()
                .join(best[["odd", "house"]].rename(columns={"odd": "kambi_odd", "house": "kambi_house"})).reset_index())
    right = pd.DataFrame(columns=["market_key", "bwin", "bwin_odd", "bwin_opening"])
    if reference is not None and not reference.empty:
        right = reference.rename(columns={"fair": "bwin", "odd": "bwin_odd", "opening": "bwin_opening"})[right.columns]
    if left.empty and right.empty:
        return pd.DataFrame(columns=CONSENSUS_COLUMNS)
    out = left.merge(right, on="market_key", how="outer")
    both = out[["kambi", "bwin"]].astype(float)
    return out.assign(consensus=both.mean(axis=1), n_providers=both.notna().sum(axis=1))[CONSENSUS_COLUMNS]


def block(table: pd.DataFrame, labels: dict) -> str:
    """Sección del dossier con los mercados que da bwin (o el aviso de que falta la segunda opinión)."""
    head = ["## Consenso de casas (sin margen)", "",
            "Rushbet y BetPlay comparten proveedor (Kambi): son UNA opinión. bwin (Entain) llega por 365Scores y solo sirve de "
            "comparación. Apertura = primera cuota que vio 365Scores, sin hora. Informativo: no cambia el valor ni las selecciones.", ""]
    if table.empty:
        return "\n".join(head + ["Este partido está sin cuotas de bwin ni de Kambi.", ""])
    known = table["market_key"].isin(list(labels)) | table["kambi"].notna()      # el resto queda en el JSON
    shown = table[table["bwin"].notna() & known]
    if shown.empty:
        return "\n".join(head + ["**Solo hay un proveedor (Kambi): no es una comparación independiente; confianza baja.**", ""])
    if shown["kambi"].isna().all():
        head += ["**Solo hay un proveedor (bwin): son precios de referencia, no de Rushbet ni BetPlay.**", ""]
    rank = {k: next((i for i, p in enumerate(_BLOCK_ORDER) if k.startswith(p)), len(_BLOCK_ORDER)) for k in shown["market_key"]}
    shown = shown.assign(_r=shown["market_key"].map(rank)).sort_values(["_r", "market_key"])
    pct = lambda v: "sin dato" if pd.isna(v) else f"{100 * float(v):.1f} %"  # noqa: E731
    odd = lambda v: "sin dato" if pd.isna(v) else f"{float(v):.2f}"  # noqa: E731
    rows = ["| Mercado | Kambi | Cuota Kambi | bwin | Cuota bwin | Apertura bwin | Consenso | Proveedores |",
            "|---|---|---|---|---|---|---|---|"]
    rows += [f"| {labels.get(r.market_key, r.market_key)} | {pct(r.kambi)} | {odd(r.kambi_odd)} | {pct(r.bwin)} | {odd(r.bwin_odd)} | "
             f"{odd(r.bwin_opening)} | {pct(r.consensus)} | {int(r.n_providers)} |" for r in shown.itertuples(index=False)]
    return "\n".join(head + rows + [""])
