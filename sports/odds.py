"""Cuotas Kambi (Rushbet y BetPlay) para NBA y NHL.

Reglas:
- El alcance de cada mercado sale del sufijo del `criterion.englishLabel` de Kambi («Including Overtime»,
  «Including Overtime and Penalty Shootout», «Regular Time», «Excludes OT», «1st Half», «Quarter 1», «Period 1»).
  Si el sufijo no se reconoce, el mercado se descarta: nunca se exporta un mercado sin saber si incluye prórroga.
- Rushbet y BetPlay usan el mismo proveedor: cuentan como UNA referencia. La probabilidad sin margen es el promedio
  de las casas; la cuota mostrada es la mejor, con su casa.
- Solo se quita el margen en mercados con todos sus lados (local/visitante, más/menos, sí/no, 1X2).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Optional

import numpy as np
import pandas as pd

from analysis.odds import BASE_URL, HOUSES, PARAMS, asked_at, kambi_json, match_event
from core.market import valid_sum

TIMEOUT_S = 10.0
COLUMNS = ["house", "event_id", "offer_id", "family", "scope", "includes_ot", "includes_so", "label_en",
           "side", "line", "odds", "participant"]
SIDES = {"OT_ONE": "home", "OT_TWO": "away", "OT_CROSS": "draw", "OT_OVER": "over", "OT_UNDER": "under",
         "OT_YES": "yes", "OT_NO": "no"}
COMPLETE = [{"home", "away"}, {"over", "under"}, {"yes", "no"}, {"home", "draw", "away"}]
LINE_FAMILIES_FIRST_SIDE = {"spread": "home", "total": "over", "team_total_home": "over", "team_total_away": "over"}

_PERIOD = re.compile(r"^(quarter|period)\s*(\d)$")


def scope_of(label_en: str) -> tuple:
    """(alcance, incluye prórroga, incluye penaltis) según el sufijo; (None, None, None) si no se reconoce."""
    if " - " not in (label_en or ""):
        return None, None, None
    suffix = re.sub(r"\s+", " ", label_en.rsplit(" - ", 1)[1]).strip().lower().rstrip(".")
    if suffix.startswith("including overtime"):
        return "game", True, ("shootout" in suffix)
    if suffix.startswith("regular time") or suffix == "excludes ot":
        return "regulation", False, False
    if suffix == "1st half":
        return "h1", False, False
    if suffix == "2nd half":
        return "h2", False, False
    m = _PERIOD.match(suffix)
    if m:
        return ("q" if m.group(1) == "quarter" else "p") + m.group(2), False, False
    return None, None, None


def _family(cfg, base: str, home: str, away: str) -> Optional[str]:
    wanted = base.strip().lower()
    for pattern, family in (cfg.kambi_markets or {}).items():
        if pattern.format(home=home, away=away).lower() == wanted:
            return family
    return None


def parse_event(cfg, payload: dict, house: str) -> pd.DataFrame:
    """Filas por resultado de cada mercado reconocido (familia del TOML + alcance conocido + abierto)."""
    events = payload.get("events") or []
    event = events[0] if events else {}
    home, away = event.get("homeName") or "", event.get("awayName") or ""
    rows = []
    for offer in payload.get("betOffers") or []:
        label = (offer.get("criterion") or {}).get("englishLabel") or ""
        scope, ot, so = scope_of(label)
        if scope is None:
            continue
        family = _family(cfg, label.rsplit(" - ", 1)[0], home, away)
        if family is None:
            continue
        for oc in offer.get("outcomes") or []:
            side = SIDES.get(oc.get("type"))
            if side is None or oc.get("status", "OPEN") != "OPEN" or not oc.get("odds"):
                continue
            line = oc.get("line")
            rows.append({"house": house, "event_id": offer.get("eventId", event.get("id")), "offer_id": offer.get("id"),
                         "family": family, "scope": scope, "includes_ot": ot, "includes_so": so, "label_en": label,
                         "side": side, "line": None if line is None else line / 1000.0, "odds": oc["odds"] / 1000.0,
                         "participant": oc.get("participant") if family.startswith("player") else None})
    return pd.DataFrame(rows, columns=COLUMNS)


def devig(df: pd.DataFrame) -> pd.DataFrame:
    """Probabilidad sin margen (`fair`) y margen (`overround`) por mercado de cada casa; NaN si faltan lados."""
    out = df.reset_index(drop=True)
    out["implied"] = 1.0 / out["odds"]
    out["fair"], out["overround"] = np.nan, np.nan
    for _, g in out.groupby(["house", "offer_id"], sort=False):
        if set(g["side"]) in COMPLETE and len(g) == len(set(g["side"])):
            total = g["implied"].sum()
            if not valid_sum(total):
                continue
            out.loc[g.index, "fair"] = g["implied"] / total
            out.loc[g.index, "overround"] = total - 1.0
    return out


def combine(d: pd.DataFrame) -> pd.DataFrame:
    """Una sola referencia Kambi: probabilidad sin margen promedio de las casas, mejor cuota y su casa."""
    keys = ["family", "scope", "includes_ot", "includes_so", "side", "line", "participant"]
    rows = []
    for key, g in d.groupby(keys, dropna=False, sort=False):
        best = g.loc[g["odds"].idxmax()]
        rows.append(dict(zip(keys, key), label_en=g["label_en"].iloc[0], fair=g["fair"].mean(),
                         overround=g["overround"].mean(), best_odds=best["odds"],
                         best_house=HOUSES.get(best["house"], best["house"]), n_houses=g["house"].nunique()))
    cols = keys + ["label_en", "fair", "overround", "best_odds", "best_house", "n_houses"]
    out = pd.DataFrame(rows, columns=cols)
    out["line"] = out["line"].astype(float)
    return out


def main_lines(c: pd.DataFrame) -> pd.DataFrame:
    """Marca `is_main`: en mercados con línea, la más pareja (lado local/más más cercano a 50 %)."""
    out = c.copy()
    out["is_main"] = ~out["family"].isin(LINE_FAMILIES_FIRST_SIDE) & ~out["family"].str.startswith("player")
    pair = out["line"].where(out["side"] != "away", -out["line"])
    out["_pair"] = pair
    lined = out[~out["is_main"] & out["line"].notna()]
    for _, g in lined.groupby(["family", "scope", "includes_ot", "participant"], dropna=False, sort=False):
        first = LINE_FAMILIES_FIRST_SIDE.get(g["family"].iloc[0], "over")
        cand = g[(g["side"] == first) & g["fair"].notna()]
        if cand.empty:
            continue
        chosen = cand.loc[(cand["fair"] - 0.5).abs().idxmin(), "_pair"]
        both = g[g["_pair"] == chosen]
        if len(set(both["side"])) == 2:
            out.loc[both.index, "is_main"] = True
    return out.drop(columns="_pair")


def find_event(cfg, events: list, home: str, away: str, start_utc) -> Optional[dict]:
    """Evento Kambi de (local, visitante, inicio) o None; reutiliza el emparejamiento de fútbol."""
    event, _, _ = match_event(events, home, away, start_utc)
    return event


# ----------------------------------------------------------------------------- red

def fetch_list(cfg, op: str) -> list:
    """Ítems de listView del deporte (`basketball/nba`, `ice_hockey/nhl`). Lista vacía ante cualquier fallo."""
    try:
        return kambi_json(f"{BASE_URL}/{op}/listView/{cfg.kambi_path}.json", dict(PARAMS, useCombined="true"),
                          TIMEOUT_S).get("events") or []
    except Exception:  # noqa: BLE001 - la red nunca rompe la vista
        return []


def fetch_event(op: str, event_id: int) -> dict:
    try:
        return kambi_json(f"{BASE_URL}/{op}/betoffer/event/{int(event_id)}.json", PARAMS, TIMEOUT_S)
    except Exception:  # noqa: BLE001
        return {}


@dataclass
class SportOdds:
    status: str                      # ok | sin_partido | sin_respuesta
    event_id: Optional[int] = None
    event_name: Optional[str] = None
    fetched_at: Optional[datetime] = None
    markets: pd.DataFrame = field(default_factory=pd.DataFrame)   # combine + is_main
    by_house: pd.DataFrame = field(default_factory=pd.DataFrame)  # devig por casa (para guardar)
    reference: pd.DataFrame = field(default_factory=pd.DataFrame)  # otra casa con otro proveedor (`reference_odds`)
    raw: dict = field(default_factory=dict)                       # {"event", "responses": {casa: JSON completo}}
    ladders: pd.DataFrame = field(default_factory=pd.DataFrame)   # escalones «N+» combinados; fuera de `markets`
    ladder_summary: dict = field(default_factory=dict)            # {casa: resumen de `sports.ladders.read`}


def get_sport_odds(cfg, home: str, away: str, start_utc, list_fetcher: Callable = fetch_list,
                   event_fetcher: Callable = fetch_event, now: Callable = asked_at) -> SportOdds:
    houses = list((getattr(cfg, "odds", None) or {}).get("houses", ["rsico", "betplay"]))
    items: list = []
    for op in houses:
        for item in list_fetcher(cfg, op) or []:
            ev = item.get("event", item)
            if not any(i.get("event", i).get("id") == ev.get("id") for i in items):
                items.append(item)
    if not items:
        return SportOdds("sin_respuesta")
    event = find_event(cfg, items, home, away, start_utc)
    if event is None:
        return SportOdds("sin_partido")
    from sports import config as sport_config, ladders

    keep_rungs = sport_config.stores(cfg, "ladders")
    frames, rungs, responses, summaries = [], {}, {}, {}
    for op in houses:
        payload = event_fetcher(op, event["id"]) or {}
        if payload.get("betOffers"):
            responses[op] = payload
            frames.append(parse_event(cfg, payload, op))
            if keep_rungs:
                rungs[op], summaries[op] = ladders.read_safe(cfg, payload, op)     # escalones «N+»: nunca rompen la consulta
    if not frames:
        return SportOdds("sin_respuesta", event["id"], event.get("name"))
    full = [f for f in frames if not f.empty]                # una tabla vacía cambia los tipos de las columnas al unir
    two_sided = devig(pd.concat(full or frames[:1], ignore_index=True))        # igual que si no hubiera escaleras
    by_house, rung_rows = ladders.attach(two_sided, rungs, summaries)          # los escalones van después, sin tocarlas
    return SportOdds("ok", event["id"], event.get("name"), now(), main_lines(combine(two_sided)), by_house,
                     raw={"event": event, "responses": responses}, ladders=rung_rows, ladder_summary=summaries)
