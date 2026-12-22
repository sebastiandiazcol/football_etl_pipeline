# analysis/odds.py
"""Cuotas de casas de apuestas (Rushbet, BetPlay) desde el JSON público del proveedor Kambi.

Flujo: lista completa del país (o, sin país, la general, que solo cubre unas 24 horas) -> emparejar por nombres + hora -> ofertas del partido -> claves de mercado del modelo
(`<periodo>.<familia>[.<línea>].<lado>`) -> probabilidad justa sin margen. Todo fallo de red deja la casa sin cuotas y
dice el motivo (`OddsResult.missing`).
"""
from __future__ import annotations

import json
import math
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import List, Optional, Tuple

import pandas as pd
import requests

from core import browser_fetch
from core import names as N
from core.market import valid_sum

BASE_URL = "https://us1.offering-api.kambicdn.com/offering/v2018"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/124.0 Safari/537.36"}
PARAMS = {"lang": "es_CO", "market": "CO"}

HOUSES = {"rsico": "Rushbet", "betplay": "BetPlay"}
ODDS_COLUMNS = ["house", "market_key", "line", "odd", "implied", "fair_market", "overround",
                "offer_id", "criterion", "mapped", "approx", "status", "opta"]   # opta: Kambi liquida con datos de Opta

STATUS_OK, STATUS_NO_MATCH, STATUS_NO_RESPONSE = "ok", "sin_partido", "sin_respuesta"

RETRY_WAITS_S = (0.6, 1.5)          # esperas entre reintentos de un fallo pasajero (red o error 5xx de la casa)
REGIONS_TTL_S = 3600.0
REGION_KICKOFF_GAP = timedelta(minutes=15)
REGION_SPELLING_SIM = 0.85          # «Akhdoud» / «Akhdood»; por debajo ya caben clubes distintos de la misma ciudad

MIN_AVG, MIN_TEAM, MIN_AVG_NO_START = 0.72, 0.55, 0.85
MAX_KICKOFF_GAP = timedelta(hours=3)
CANDIDATE_WINDOW = timedelta(hours=12)
MAX_CANDIDATES = 8

_STOP_TOKENS = {
    "fc", "cf", "sc", "ac", "cd", "ca", "afc", "aif", "if", "ik", "fk", "bk", "sk", "jk", "sv", "tsv", "vfb", "vfl",
    "fsv", "ssc", "ss", "as", "us", "rc", "rcd", "ud", "sd", "cs", "cp", "se", "ec", "fbc", "club", "deportivo", "de",
    "calcio", "futbol", "football", "ad",
}
# Sufijos de nombre de club que una fuente pone y la otra no («Coventry» / «Coventry City»). No incluye palabras que
# distinguen clubes o filiales («Castilla», «Atletic», «Rangers»: Queen's Park y QPR son clubes distintos).
_CLUB_SUFFIXES = {"city", "town", "united", "utd", "athletic", "rovers", "wanderers", "county", "albion", "hotspur", "argyle",
                  "academical", "thistle"}
SUFFIX_SIMILARITY = 0.95
_KEEP_SINGLE = {"f", "w", "b"}  # categorías (femenino, mujeres, filial); el resto de letras sueltas viene de "S.C."
_MARKER_RE = re.compile(r"^(u\d{2}|f|w|ii|iii|b|women|femenino|reserves|reserve)$")
_YOUTH_RE = re.compile(r"\b(?:sub|u)[\s-]*(\d{2})\b", re.I)      # «Sub21», «Sub-21» y «U21» son la misma categoría
_INITIALS_RE = re.compile(r"\b(?:[a-z]\.){2,}", re.I)            # «N.E.C.» = «NEC»
_WOMEN = {"w", "women", "femenino", "femenina"}
_RESERVE_WORDS = {"castilla", "atletic", "promesas", "mestalla", "vetusta", "reservas", "reserves", "reserve", "juvenil"}


@dataclass
class OddsResult:
    status: str
    event_id: Optional[int] = None
    event_name: Optional[str] = None
    match_score: float = 0.0
    candidates: list = field(default_factory=list)
    odds: pd.DataFrame = field(default_factory=lambda: _empty_odds())
    fetched_at: Optional[datetime] = None
    names: dict = field(default_factory=dict)             # {nombre en la casa: core.names.Match}
    raw: dict = field(default_factory=dict)               # {"event": evento Kambi, "responses": {casa: JSON completo}}
    missing: dict = field(default_factory=dict)           # {casa: motivo} de las casas que no dieron cuotas
    saved: bool = False                                   # True: última cuota guardada, no una consulta de ahora


def _empty_odds() -> pd.DataFrame:
    return pd.DataFrame(columns=ODDS_COLUMNS)


# ----------------------------------------------------------------------------- nombres y emparejamiento

def _tokens(text: str) -> List[str]:
    text = unicodedata.normalize("NFKD", text or "").replace("ı", "i")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", text).split()


def normalize_team(name: str) -> str:
    """Minúsculas, sin tildes ni signos, sin afijos genéricos de club (fc, sc, aif, as, club...) ni letras sueltas de siglas."""
    text = _INITIALS_RE.sub(lambda m: m.group().replace(".", "") + " ", name or "")
    tokens = ["f" if t in _WOMEN else "united" if t == "utd" else t for t in _tokens(_YOUTH_RE.sub(r"u\1", text))]
    kept = [t for t in tokens if t not in _STOP_TOKENS and (len(t) > 1 or t in _KEEP_SINGLE or t.isdigit())]
    return " ".join(kept or tokens)          # «RC Deportivo»: todo son afijos, se conserva entero


def _alias_index(groups=None) -> dict:
    """{nombre normalizado: conjunto de nombres normalizados del mismo club} desde `config.team_aliases`."""
    if groups is None:
        try:
            from config.team_aliases import TEAM_ALIASES as groups
        except ImportError:  # sin archivo de alias: solo similitud de texto
            groups = []
    index: dict = {}
    for group in groups:
        names = {normalize_team(n) for n in group if normalize_team(n)}
        for n in names:
            index.setdefault(n, set()).update(names)
    return index


_ALIASES: Optional[dict] = None


def team_aliases(name: str) -> set:
    """Nombres alternativos (normalizados) del equipo, incluido el propio."""
    global _ALIASES
    if _ALIASES is None:
        _ALIASES = _alias_index()
    norm = normalize_team(name)
    return _ALIASES.get(norm, set()) | {norm}


def _team_similarity(a: str, b: str) -> float:
    """Similitud de nombres; 1.0 si son alias declarados del mismo club (`config/team_aliases.py`)."""
    na, nb = normalize_team(a), normalize_team(b)
    if na and nb and na != nb and nb in team_aliases(a):
        return 1.0
    return _text_similarity(a, b)


def _text_similarity(a: str, b: str) -> float:
    ta, tb = normalize_team(a).split(), normalize_team(b).split()
    if not ta or not tb:
        return 0.0
    # Categorías distintas (femenino, sub-19, reservas) nunca son el mismo equipo
    if {t for t in ta if _MARKER_RE.match(t)} != {t for t in tb if _MARKER_RE.match(t)}:
        return min(0.5, SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio())
    ratio = SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    # Los números sueltos ("04") no cuentan como palabras extra; un equipo cuyas palabras son un subconjunto
    # estricto de las del otro ("Real Madrid" vs "Real Madrid Castilla") penaliza cuadráticamente las sobrantes.
    wa, wb = {t for t in ta if not t.isdigit()}, {t for t in tb if not t.isdigit()}
    if wa and wb and wa != wb and (wa < wb or wb < wa):
        if (wa ^ wb) <= _CLUB_SUFFIXES:
            return SUFFIX_SIMILARITY
        return 0.9 * (len(wa & wb) / max(len(wa), len(wb))) ** 2
    for short, long_ in ((ta, tb), (tb, ta)):            # siglas: «QPR» = «Queens Park Rangers», «PSG»
        if len(short) == 1 and len(long_) >= 3 and len(short[0]) == len(long_) and short[0] == "".join(t[0] for t in long_):
            return SUFFIX_SIMILARITY
    return ratio


def _parse_start(value) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _is_virtual(event: dict) -> bool:
    """Partidos de e-sports. Decide la ruta de Kambi; sin ruta, un apodo entre paréntesis (no marcas como '(F)')."""
    if event.get("path"):
        return any(str(p.get("termKey") or "").startswith("esports") for p in event["path"])
    for side in (event.get("homeName"), event.get("awayName")):
        for inner in re.findall(r"\(([^)]*)\)", side or ""):
            if not _MARKER_RE.match(inner.strip().lower()):
                return True
    return False


def match_event(events: list, home: str, away: str, start_utc: Optional[datetime]) -> Tuple[Optional[dict], float, list]:
    """Mejor partido de `events` para (home, away, inicio). Devuelve (evento | None, puntaje, candidatos)."""
    start = _parse_start(start_utc) if start_utc is not None else None
    scored = []
    for item in events or []:
        event = item.get("event", item) if isinstance(item, dict) else None
        if not event or event.get("state") not in (None, "NOT_STARTED") or _is_virtual(event):
            continue
        kickoff = _parse_start(event.get("start"))
        if start is not None and (kickoff is None or abs(kickoff - start) > CANDIDATE_WINDOW):
            continue
        sim_h = _team_similarity(home, event.get("homeName") or "")
        sim_a = _team_similarity(away, event.get("awayName") or "")
        score = (sim_h + sim_a) / 2
        ok = min(sim_h, sim_a) >= MIN_TEAM
        if start is not None:
            ok = ok and score >= MIN_AVG and abs(kickoff - start) <= MAX_KICKOFF_GAP
        else:
            ok = ok and score >= MIN_AVG_NO_START
        scored.append((score, ok, event))
    scored.sort(key=lambda s: -s[0])
    candidates = [{"event_id": e.get("id"), "name": e.get("name"), "start": e.get("start"), "score": round(s, 3)}
                  for s, _, e in scored[:MAX_CANDIDATES]]
    best = next(((s, e) for s, ok, e in scored if ok), None)
    if best is None:
        return None, (scored[0][0] if scored else 0.0), candidates
    return best[1], best[0], candidates


def _same_category(a: str, b: str) -> bool:
    """Misma categoría: femenino, juvenil y filial coinciden en los dos nombres."""
    ta, tb = set(normalize_team(a).split()), set(normalize_team(b).split())
    marks = lambda t: {x for x in t if _MARKER_RE.match(x)}  # noqa: E731
    return marks(ta) == marks(tb) and not ((ta ^ tb) & _RESERVE_WORDS)


def _region_evidence(a: str, b: str) -> bool:
    """Mismo nombre, un nombre contenido en el otro o casi la misma escritura."""
    bare = lambda x: " ".join(t for t in normalize_team(x).split() if not _MARKER_RE.match(t))  # noqa: E731
    a, b = bare(a), bare(b)                  # la categoría ya se comparó en `_same_category`
    if _team_similarity(a, b) >= REGION_SPELLING_SIM:
        return True
    wa, wb = ({t for t in x.split() if not t.isdigit()} for x in (a, b))
    return bool(wa and wb and (wa <= wb or wb <= wa))


def match_in_region(events: list, home: str, away: str, start_utc: Optional[datetime]) -> Optional[dict]:
    """Partido de una lista del MISMO país o torneo cuando los nombres difieren («Viking» / «Viking Stavanger»).

    Exige misma hora (15 min), misma categoría y que en los dos equipos un nombre contenga al otro o casi coincida.
    Si cumple más de un partido no elige ninguno: mejor sin cuotas que con las de otro partido.
    """
    start = _parse_start(start_utc) if start_utc is not None else None
    if start is None:
        return None
    found = []
    for event in events or []:
        kickoff = _parse_start(event.get("start"))
        if event.get("state") not in (None, "NOT_STARTED") or _is_virtual(event) or kickoff is None:
            continue
        pairs = ((home, event.get("homeName") or ""), (away, event.get("awayName") or ""))
        if abs(kickoff - start) <= REGION_KICKOFF_GAP and all(_same_category(a, b) and _region_evidence(a, b) for a, b in pairs):
            found.append(event)
    return found[0] if len(found) == 1 else None


# ----------------------------------------------------------------------------- mapeo de mercados

_SETTLED_RE = re.compile(r"\s*\(Settled using Opta data\)", re.I)
_HALF_RE = re.compile(r" - (1st|2nd) Half$", re.I)
_PERIOD_OF = {"1st": "ht", "2nd": "2h"}

_RESULT_LABELS = {"full time": "ft", "half time": "ht", "2nd half": "2h"}
_GOAL_FAMILIES = {"total goals": "ou", "total goals by {home}": "home_totals", "total goals by {away}": "away_totals",
                  "double chance": "dc", "draw no bet": "dnb", "both teams to score": "btts"}
_COUNT_STATS = {"corners": "total corners", "cards": "total cards", "shots": "total shots",
                "sot": "total shots on target", "fouls": "total fouls conceded"}


def _build_count_scopes() -> dict:
    scopes = {"total fouls committed": "fouls_total", "total fouls committed by {home}": "fouls_home",
              "total fouls committed by {away}": "fouls_away"}
    for stat, base in _COUNT_STATS.items():
        sep = " - " if stat == "cards" else " by "
        scopes[base] = f"{stat}_total"
        scopes[f"{base}{sep}{{home}}"] = f"{stat}_home"
        scopes[f"{base}{sep}{{away}}"] = f"{stat}_away"
    return scopes


_COUNT_SCOPES = _build_count_scopes()
_COUNT_MOST = {"most corners": "corners_1x2", "most cards": "cards_1x2", "most shots on target": "sot_1x2"}

_PLAYER_LABELS = [
    (re.compile(r"^to score(?: at least \d+ goals)?$", re.I), "goal"),
    (re.compile(r"^to get a card$", re.I), "card"),
    (re.compile(r"^player[’']?s shots on target$", re.I), "sot"),
    (re.compile(r"^player[’']?s shots$", re.I), "shots"),
    (re.compile(r"^player[’']?s fouls (?:conceded|committed)$", re.I), "fouls"),
]

_TYPE_1X2 = {"OT_ONE": "1", "OT_CROSS": "X", "OT_TWO": "2"}
_TYPE_DC = {"OT_ONE_OR_CROSS": "1X", "OT_ONE_OR_TWO": "12", "OT_CROSS_OR_TWO": "X2"}
_TYPE_SIDE = {"OT_OVER": "over", "OT_UNDER": "under"}
_TYPE_YN = {"OT_YES": "yes", "OT_NO": "no"}


def _fmt(line: float) -> str:
    return f"{line + 0.0:g}"


def _is_half_line(line: Optional[float]) -> bool:
    return line is not None and abs(line * 2 - round(line * 2)) < 1e-9 and abs(line % 1 - 0.5) < 1e-9


def _is_int_line(line: Optional[float]) -> bool:
    return line is not None and abs(line - round(line)) < 1e-9


def normalize_player(name: str) -> str:
    """Nombre de jugador para las claves `player.<tipo>.<nombre>.<n>`: minúsculas, sin tildes ni signos."""
    return " ".join(_tokens(name))


def _outcome_value(outcome: dict, key: str) -> Optional[float]:
    value = outcome.get(key)
    return None if value is None else value / 1000.0


def english_names(event: dict) -> Tuple[Optional[str], Optional[str]]:
    """Local y visitante en inglés desde `englishName` ("Nice - Toulouse"). Con `lang=es_CO`, `homeName` llega en
    español ("Niza") pero las etiquetas `englishLabel` usan el nombre inglés: sin esto el mercado del equipo se pierde."""
    parts = (event.get("englishName") or "").split(" - ")
    if len(parts) != 2 or not all(x.strip() for x in parts):
        return None, None
    return parts[0].strip(), parts[1].strip()


def _map_offer(offer: dict, home: str, away: str, names: Optional[dict],
               home_en: Optional[str] = None, away_en: Optional[str] = None):
    """Devuelve (lista de (clave | None) por resultado, approx) para una oferta. Clave None = sin mapear."""
    criterion = offer.get("criterion") or {}
    outcomes = offer.get("outcomes") or []
    none = [None] * len(outcomes)
    label = _SETTLED_RE.sub("", criterion.get("englishLabel") or "").strip()
    teams = [(home, "{home}"), (away, "{away}"), (home_en, "{home}"), (away_en, "{away}")]
    for name, token in sorted(teams, key=lambda p: -len(p[0] or "")):
        if name:
            label = label.replace(name, token)
    low = label.lower()
    mid = lambda o: o.get("type")  # noqa: E731 - alias corto para legibilidad de las tablas

    # Resultado 1X2 de partido / mitades
    if low in _RESULT_LABELS:
        p = _RESULT_LABELS[low]
        return [f"{p}.1x2.{_TYPE_1X2[mid(o)]}" if mid(o) in _TYPE_1X2 else None for o in outcomes], False

    half = _HALF_RE.search(label)
    period = _PERIOD_OF[half.group(1).lower()] if half else "ft"
    base = (label[:half.start()] if half else label).lower()
    suffix = {"ft": "", "ht": "_ht", "2h": "_2h"}[period]

    if base in _GOAL_FAMILIES:
        fam = _GOAL_FAMILIES[base]
        if fam == "dc":
            return [f"{period}.dc.{_TYPE_DC[mid(o)]}" if mid(o) in _TYPE_DC else None for o in outcomes], False
        if fam == "dnb":
            return [f"{period}.dnb.{_TYPE_1X2[mid(o)]}" if mid(o) in ("OT_ONE", "OT_TWO") else None
                    for o in outcomes], False
        if fam == "btts":
            return [f"{period}.btts.{_TYPE_YN[mid(o)]}" if mid(o) in _TYPE_YN else None for o in outcomes], False
        keys = []
        for o in outcomes:
            line = _outcome_value(o, "line")
            ok = mid(o) in _TYPE_SIDE and _is_half_line(line)
            keys.append(f"{period}.{fam}.{_fmt(line)}.{_TYPE_SIDE[mid(o)]}" if ok else None)
        return keys, False

    if base in _COUNT_SCOPES:
        scope = _COUNT_SCOPES[base]
        keys = []
        for o in outcomes:
            line = _outcome_value(o, "line")
            ok = mid(o) in _TYPE_SIDE and _is_half_line(line)
            keys.append(f"count.{scope}{suffix}.{_fmt(line)}.{_TYPE_SIDE[mid(o)]}" if ok else None)
        return keys, scope.startswith("cards")

    if base in _COUNT_MOST:
        scope = _COUNT_MOST[base]
        return ([f"count.{scope}{suffix}.{_TYPE_1X2[mid(o)]}" if mid(o) in _TYPE_1X2 else None for o in outcomes],
                scope.startswith("cards"))

    if base == "asian handicap":
        home_line = next((_outcome_value(o, "line") for o in outcomes
                          if o.get("participant") == home and home), None)
        if home_line is None or abs(home_line * 2 - round(home_line * 2)) > 1e-9:
            return none, False
        keys = []
        for o in outcomes:
            side = "home" if o.get("participant") == home else "away" if o.get("participant") == away else None
            keys.append(f"{period}.ah.{_fmt(home_line)}.{side}" if side else None)
        return keys, False

    if label.lower() == "3-way handicap":
        line = next((_outcome_value(o, "line") for o in outcomes), None)
        if not _is_int_line(line) or line == 0:
            return none, False
        return [f"ft.h3w.{_fmt(line)}.{_TYPE_1X2[mid(o)]}" if mid(o) in _TYPE_1X2 else None for o in outcomes], False

    if low == "half time/full time":
        return [f"htft.ht_ft.{o.get('label')}" if re.fullmatch(r"[1X2]/[1X2]", o.get("label") or "") else None
                for o in outcomes], False
    if low == "goal in both halves":
        return [f"htft.goal_both_halves.{_TYPE_YN[mid(o)]}" if mid(o) in _TYPE_YN else None for o in outcomes], False
    if low == "red card given":
        return [f"count.red_card.{_TYPE_YN[mid(o)]}" if mid(o) in _TYPE_YN else None for o in outcomes], False
    if low in ("{home} to win to nil", "{away} to win to nil"):
        side = "home" if low.startswith("{home}") else "away"
        return [(f"ft.win_to_nil.{side}" if mid(o) == "OT_YES" else None) for o in outcomes], False

    # Jugadores: solo tiempo completo y solo si el nombre empareja con la base
    if criterion.get("lifetime") == "FULL_TIME" and not half:
        for pattern, kind in _PLAYER_LABELS:
            if pattern.match(label):
                keys = []
                for o in outcomes:
                    line = _outcome_value(o, "line")
                    match = (names or {}).get(o.get("participant"))
                    player = normalize_player(match.player_name) if match is not None and match.ok else None
                    ok = mid(o) in ("OT_YES", "OT_OVER") and player and line is not None and line > 0
                    keys.append(f"player.{kind}.{player}.{math.ceil(line)}" if ok else None)
                # la casa cuenta cualquier tarjeta (también la roja directa); el modelo, amarillas: comparación aproximada
                return keys, kind == "card"
    return none, False


def _display(offer: dict, outcome: dict) -> str:
    parts = [(offer.get("criterion") or {}).get("label") or "", outcome.get("participant") or outcome.get("label") or ""]
    line = _outcome_value(outcome, "line")
    if line is not None:
        parts.append(_fmt(line))
    return " | ".join(p for p in parts if p)


def _player_participants(offers: list) -> List[dict]:
    """Jugadores de las ofertas de props (`_PLAYER_LABELS`): nombre, identificador en la casa y mercados en que sale."""
    out: dict = {}
    for offer in offers or []:
        label = _SETTLED_RE.sub("", (offer.get("criterion") or {}).get("englishLabel") or "").strip()
        kind = next((k for rx, k in _PLAYER_LABELS if rx.match(label)), None)
        for o in offer.get("outcomes") or [] if kind else []:
            if o.get("participant"):
                item = out.setdefault(o["participant"], {"name": o["participant"], "participant_id": o.get("participantId"),
                                                         "markets": set()})
                item["markets"].add(kind)
    return list(out.values())


def resolve_players(participants: List[dict], players: Optional[list]) -> dict:
    """{nombre en la casa: Match}. `players`: plantilla de los dos equipos (`core.squads.roster`) o solo los nombres."""
    roster = [p if isinstance(p, dict) else {"name": p} for p in players or []]
    return N.resolve(participants, roster) if roster else {}


def parse_offers(offers: list, home_kambi: str, away_kambi: str, house: str,
                 player_names: Optional[list] = None, home_en: Optional[str] = None,
                 away_en: Optional[str] = None, names: Optional[dict] = None) -> pd.DataFrame:
    """Una fila por resultado abierto con cuota. `fair_market` queda NaN si a la oferta le falta algún resultado.
    `names` = jugadores ya resueltos; si falta, se resuelven aquí contra `player_names`."""
    rows, incomplete = [], set()
    if names is None:
        names = resolve_players(_player_participants(offers), player_names)
    for offer in offers or []:
        keys, approx = _map_offer(offer, home_kambi, away_kambi, names, home_en, away_en)
        opta = bool(_SETTLED_RE.search((offer.get("criterion") or {}).get("englishLabel") or ""))
        for outcome, key in zip(offer.get("outcomes") or [], keys):
            if outcome.get("status") != "OPEN" or not outcome.get("odds"):
                incomplete.add(offer.get("id"))
                continue
            line = _outcome_value(outcome, "line")
            rows.append({"house": house, "market_key": key, "line": float("nan") if line is None else line,
                         "odd": outcome["odds"] / 1000.0, "implied": float("nan"), "fair_market": float("nan"),
                         "overround": float("nan"), "offer_id": offer.get("id"), "criterion": _display(offer, outcome),
                         "mapped": key is not None, "approx": bool(approx and key is not None), "status": "OPEN",
                         "opta": opta})
    df = devig(pd.DataFrame(rows, columns=ODDS_COLUMNS))
    if incomplete:
        cut = df["offer_id"].isin(incomplete)
        df.loc[cut, ["fair_market", "overround"]] = float("nan")
    return df


def devig(df: pd.DataFrame) -> pd.DataFrame:
    """Rellena `implied`, `fair_market` y `overround` por oferta (house, offer_id).

    Resultados mutuamente excluyentes: justa = (1/cuota) / Σ(1/cuota). Doble oportunidad paga si ocurre uno de
    dos de los tres resultados, así que sus probabilidades suman 2. Ofertas de un solo resultado: NaN.
    """
    out = df.copy()
    if out.empty:
        return out
    out["implied"] = 1.0 / out["odd"].astype(float)
    group = out.groupby(["house", "offer_id"])["implied"]
    total = group.transform("sum")
    size = group.transform("size")
    is_dc = out["market_key"].fillna("").str.contains(r"\.dc\.", regex=True).astype(float)
    target = 1.0 + is_dc.groupby([out["house"], out["offer_id"]]).transform("max")  # por oferta, no por fila
    complete = (size >= 2) & valid_sum(total / target)
    out["fair_market"] = (out["implied"] / total * target).where(complete)
    out["overround"] = (total / target - 1.0).where(complete)
    return out


# ----------------------------------------------------------------------------- red

class KambiError(Exception):
    """La casa no dio datos; el texto es el motivo que ve el usuario. `code`: estado HTTP si lo hubo."""

    def __init__(self, reason: str, code: Optional[int] = None):
        super().__init__(reason)
        self.code = code


def _reason(exc: Exception) -> str:
    return str(exc) if isinstance(exc, KambiError) else "error al leer la respuesta"


BLOCK_TTL_S = 3600.0
_BLOCK: dict = {"at": None}
PAUSE_S = 1.0                  # pausa mínima entre consultas de este servidor a la casa (más azar hasta la mitad)
COOLDOWN_429_S = 900.0         # ante un 429 no se le pide nada a la casa desde este servidor durante 15 minutos


def _pacer():
    """Pausa y parada comunes a todas las consultas de este proceso a Kambi (Rushbet, BetPlay)."""
    from sports.http import shared_pacer

    return shared_pacer("kambi", PAUSE_S, COOLDOWN_429_S, label="La casa")
_ERRORS = {0: "tu navegador no pudo consultar la casa", 403: "acceso rechazado (403)", 404: "la casa no ofrece este partido (404)",
           410: "la casa no atiende a servidores en la nube (410)", 429: "límite de consultas (429)"}


def server_blocked() -> bool:
    """La casa respondió 410 a este servidor hace menos de una hora: no se insiste, pregunta el navegador."""
    return _BLOCK["at"] is not None and time.monotonic() - _BLOCK["at"] < BLOCK_TTL_S


def check_server() -> None:
    """Una consulta pequeña para saber si la casa atiende a este servidor (deja anotado el bloqueo en `server_blocked`)."""
    try:
        kambi_json(f"{BASE_URL}/rsico/group.json", PARAMS, 6.0)
    except KambiError:
        pass


def _http_error(code: int) -> KambiError:
    return KambiError(_ERRORS.get(code, f"error {code} de la casa"), code)


def _from_browser(asker, url: str, params: dict) -> dict:
    full = requests.Request("GET", url, params=params).prepare().url
    found = asker.get(full)
    if found is None:
        raise KambiError("esperando a tu navegador")
    if found["status"] != 200:
        raise _http_error(found["status"])
    try:
        return json.loads(found["body"]) or {}
    except ValueError as exc:
        raise KambiError("respuesta ilegible de la casa") from exc


def kambi_json(url: str, params: dict, timeout: float = 10.0) -> dict:
    """JSON de Kambi. Pausa `PAUSE_S` entre consultas del proceso; reintenta solo fallos pasajeros (red, 5xx); ante
    cualquier otro rechazo para de inmediato, y tras un 429 no consulta durante `COOLDOWN_429_S`. Dentro de
    `core.browser_fetch.using` no sale a la red: usa lo que trajo el navegador."""
    asker = browser_fetch.current()
    if asker is not None:
        return _from_browser(asker, url, params)
    if server_blocked():
        raise _http_error(410)
    pacer = _pacer()
    if pacer.blocked():                         # pidió parar: no se insiste ni se pasa al navegador
        raise _http_error(429)
    for wait in (*RETRY_WAITS_S, None):
        pacer.wait()
        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
            response.raise_for_status()
            return response.json() or {}
        except requests.HTTPError as exc:
            code = getattr(exc.response, "status_code", None) or 0
            error = _http_error(code) if code else KambiError("error de la casa")
            if code == 429:
                pacer.block("HTTP 429")
            if code == 410 and "/betoffer/" not in url:  # bloqueo de centros de datos; en un partido suelto puede ser que ya cerró
                _BLOCK["at"] = time.monotonic()
            if code < 500:
                raise error from exc
        except requests.Timeout:
            error = KambiError("tiempo de espera agotado")
        except (requests.RequestException, ValueError):
            error = KambiError("error de red")
        if wait is None:
            raise error
        time.sleep(wait)
    raise KambiError("error de red")


def _events(payload: dict) -> list:
    return [item["event"] for item in payload.get("events") or [] if item.get("event")]


def fetch_event_list(op: str, timeout: float = 10.0) -> list:
    """Lista general de fútbol de la casa. Solo trae las próximas ~24 horas. Lanza `KambiError` si no responde."""
    return _events(kambi_json(f"{BASE_URL}/{op}/listView/football.json", dict(PARAMS, useCombined="true"), timeout))


def fetch_region_list(op: str, region: str, timeout: float = 10.0) -> list:
    """Todos los partidos abiertos de un país o torneo (`spain`, `champions_league`), también los de otras semanas."""
    return _events(kambi_json(f"{BASE_URL}/{op}/listView/football/{region}/all/all/matches.json", PARAMS, timeout))


def fetch_regions(op: str = "rsico", timeout: float = 10.0) -> dict:
    """{nombre normalizado del país o torneo: clave de Kambi} de lo que la casa ofrece ahora en fútbol."""
    groups = (kambi_json(f"{BASE_URL}/{op}/group.json", PARAMS, timeout).get("group") or {}).get("groups") or []
    football = next((g for g in groups if g.get("termKey") == "football"), {})
    return {" ".join(_tokens(g.get("name"))): g["termKey"] for g in football.get("groups") or [] if g.get("termKey")}


_REGIONS: dict = {"at": None, "names": {}}
_REGION_ALIASES = {"arabia saudita": "arabia saudi", "eau": "emiratos arabes unidos", "catar": "qatar", "holanda": "paises bajos",
                   "chequia": "republica checa", "uefa champions league": "champions league",
                   "uefa europa league": "europa league", "uefa conference league": "conference league",
                   "uefa europa conference league": "conference league"}


def known_regions() -> dict:
    """`fetch_regions` con una hora de memoria; vacío si la casa no responde (se usa la lista general)."""
    if browser_fetch.current() is not None:              # lo que trae un navegador solo sirve a esa sesión: no pasa a la memoria común
        try:
            return fetch_regions()
        except Exception:  # noqa: BLE001
            return _REGIONS["names"]
    now = time.monotonic()
    if _REGIONS["at"] is None or now - _REGIONS["at"] > REGIONS_TTL_S:
        try:
            _REGIONS["names"], _REGIONS["at"] = fetch_regions(), now
        except Exception:  # noqa: BLE001
            return _REGIONS["names"]
    return _REGIONS["names"]


def region_of(competition: Optional[str], names: dict) -> Optional[str]:
    """Clave de Kambi del país o torneo de «España, LaLiga» o «UEFA Champions League»; None si no se reconoce."""
    key = " ".join(_tokens((competition or "").split(",")[0]))
    return names.get(key) or names.get(_REGION_ALIASES.get(key, ""))


def fetch_event_raw(op: str, event_id: int, timeout: float = 10.0) -> dict:
    """Respuesta completa de Kambi para un partido (`betOffers`, `events`...). Lanza `KambiError` si no responde."""
    return kambi_json(f"{BASE_URL}/{op}/betoffer/event/{int(event_id)}.json", PARAMS, timeout)


def _offers_and_raw(fetcher, op: str, event_id) -> tuple:
    """(ofertas, respuesta completa). Acepta fetchers que devuelven el JSON completo o solo la lista de ofertas."""
    res = fetcher(op, event_id)
    if isinstance(res, dict):
        return list(res.get("betOffers") or []), res
    offers = list(res or [])
    return offers, ({"betOffers": offers} if offers else {})


def _collect(fetcher, ops, problems: dict, *args) -> list:
    """Partidos de todas las casas sin repetir; anota en `problems` {casa: motivo} las que fallan."""
    events, seen = [], set()
    for op in ops:
        try:
            found = list(fetcher(op, *args) or [])
        except Exception as exc:  # noqa: BLE001 - la red nunca debe romper el análisis
            problems[HOUSES.get(op, op)] = _reason(exc)
            continue
        for event in found:
            if event.get("id") not in seen:
                seen.add(event.get("id"))
                events.append(event)
    return events


def get_odds(home: str, away: str, start_utc: Optional[datetime], ops=("rsico", "betplay"),
             event_id: Optional[int] = None, player_names: Optional[list] = None,
             list_fetcher=fetch_event_list, offers_fetcher=fetch_event_raw, competition: Optional[str] = None,
             region_fetcher=fetch_region_list, regions_fetcher=known_regions) -> OddsResult:
    """Cuotas del partido en cada casa. `event_id` fuerza la elección manual (omite el emparejamiento).

    Con `competition` («España, LaLiga») busca primero en la lista completa de ese país; si no aparece, en la general.

    Limitación: si `event_id` no está en la lista de la casa, los nombres de local y visitante para separar el
    hándicap asiático son los recibidos (`home`, `away`); deben coincidir con los de la casa o ese mercado queda sin mapear.
    """
    problems: dict = {}
    region = region_of(competition, regions_fetcher() or {}) if competition else None
    regional = _collect(region_fetcher, ops, problems, region) if region else []

    def pick(events: list) -> tuple:
        if event_id is not None:
            return next((e for e in events if e.get("id") == event_id), None), 1.0, []
        return match_event(events, home, away, start_utc)

    event, score, candidates = pick(regional)
    if event is None and regional and event_id is None:
        event = match_in_region(regional, home, away, start_utc)
    if event is None:
        general = _collect(list_fetcher, ops, problems)
        event, score, more = pick(general)
        known = {c["event_id"] for c in candidates}
        candidates = sorted(candidates + [c for c in more if c["event_id"] not in known],
                            key=lambda c: -c["score"])[:MAX_CANDIDATES]
        if event is None and event_id is None:
            if not regional and not general:
                return OddsResult(STATUS_NO_RESPONSE, missing=problems)
            return OddsResult(STATUS_NO_MATCH, match_score=score, candidates=candidates, missing=problems)
    event = event or {"id": event_id}

    home_k, away_k = event.get("homeName") or home, event.get("awayName") or away
    home_en, away_en = english_names(event)
    offered, participants, responses, missing = [], [], {}, {}
    for op in ops:
        house = HOUSES.get(op, op)
        try:
            offers, full = _offers_and_raw(offers_fetcher, op, event["id"])
        except Exception as exc:  # noqa: BLE001
            missing[house] = _reason(exc)
            continue
        if not offers:
            missing[house] = "sin mercados abiertos para este partido"
            continue
        responses[house] = full
        offered.append((house, offers))
        participants += _player_participants(offers)
    names = resolve_players(participants, player_names)          # con los nombres de todas las casas a la vez
    frames = [parse_offers(offers, home_k, away_k, house, None, home_en, away_en, names) for house, offers in offered]
    if not frames:
        return OddsResult(STATUS_NO_RESPONSE, event["id"], event.get("name"), score, candidates, missing=missing)
    return OddsResult(STATUS_OK, event["id"], event.get("name"), score, candidates,
                      pd.concat(frames, ignore_index=True), asked_at(),
                      names,
                      {"event": event, "responses": responses, "player_names": list(player_names or [])}, missing)


def asked_at() -> datetime:
    """Hora de la consulta: la del navegador si las trajo él."""
    asker = browser_fetch.current()
    return asker.at if asker is not None and asker.at else datetime.now(timezone.utc)


def missing_text(result) -> str:
    """«BetPlay: tiempo de espera agotado»; vacío si respondieron todas."""
    return "; ".join(f"{house}: {reason}" for house, reason in (getattr(result, "missing", None) or {}).items())


def use_saved(result: Optional[OddsResult], snapshot: Optional[pd.DataFrame], kickoff_utc, now=None) -> Optional[OddsResult]:
    """Si la consulta falló, la última cuota guardada, solo si aún es reciente para la hora del partido (`freshness`)."""
    from analysis.freshness import check

    if (result is not None and result.status == STATUS_OK) or kickoff_utc is None or snapshot is None or snapshot.empty:
        return result
    saved = odds_from_snapshot(snapshot, kickoff_utc)
    if saved.status != STATUS_OK or check(saved.fetched_at, kickoff_utc, now=now)["stale"]:
        return result
    saved.saved, saved.missing = True, dict(getattr(result, "missing", None) or {})
    return saved


_OWN_OFFER = {"win_to_nil", "clean_sheet", "both_halves"}       # «gana A sin recibir gol» y «gana B...» no son contrarias


def _snapshot_offer(market_key: str) -> str:
    """Oferta a la que pertenece una fila guardada: la clave sin el lado («ft.ou.2.5.over» → «ft.ou.2.5»). Las de
    jugador y las de `_OWN_OFFER` son su propia oferta: el otro lado no es el resultado contrario."""
    key = str(market_key)
    parts = key.split(".")
    return key if parts[0] == "player" or len(parts) > 1 and parts[1] in _OWN_OFFER else key.rsplit(".", 1)[0]


def _offer_size(offer: str) -> int:
    """Resultados que tiene completa una oferta guardada: con menos, no se puede quitar el margen."""
    parts = offer.split(".")
    if "ht_ft" in parts:
        return 9
    return 3 if {"1x2", "dc", "h3w"} & set(parts) or any("_1x2" in p for p in parts) else 2


def odds_from_snapshot(snapshot: pd.DataFrame, kickoff_utc) -> OddsResult:
    """Cuotas de un partido a partir de las guardadas (`odds_snapshot`): la última de cada casa y mercado antes del
    inicio, con el margen quitado por oferta. No consulta a las casas ni rellena lo que no se guardó."""
    if snapshot is None or snapshot.empty:
        return OddsResult(STATUS_NO_MATCH)
    kick = pd.Timestamp(kickoff_utc)
    kick = kick.tz_localize("UTC") if kick.tzinfo is None else kick.tz_convert("UTC")
    s = snapshot.copy()
    s["fetched_at"] = pd.to_datetime(s["fetched_at"], utc=True)
    s = s[s["fetched_at"] <= kick].sort_values("fetched_at")
    if s.empty:
        return OddsResult(STATUS_NO_MATCH)
    s = s.drop_duplicates(["house", "market_key"], keep="last")
    rows = pd.DataFrame({"house": s["house"], "market_key": s["market_key"], "line": float("nan"),
                         "odd": pd.to_numeric(s["odd"], errors="coerce"), "implied": float("nan"),
                         "fair_market": float("nan"), "overround": float("nan"),
                         "offer_id": s["market_key"].map(_snapshot_offer), "criterion": s["market_key"],
                         "mapped": True, "approx": s["market_key"].str.startswith("count.cards"), "status": "OPEN",
                         "opta": None})                       # lo guardado no trae el texto de Kambi: sin dato
    df = devig(rows[ODDS_COLUMNS].reset_index(drop=True))
    size = df.groupby(["house", "offer_id"])["market_key"].transform("size")
    df.loc[size != df["offer_id"].map(_offer_size), ["fair_market", "overround"]] = float("nan")
    return OddsResult(STATUS_OK, None, "cuotas guardadas", 1.0, [], df, s["fetched_at"].max().to_pydatetime())
