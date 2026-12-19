# analysis/odds.py
"""Cuotas de casas de apuestas (Rushbet, BetPlay) desde el JSON público del proveedor Kambi.

Flujo: lista de partidos -> emparejar por nombres + hora -> ofertas del partido -> claves de mercado del modelo
(`<periodo>.<familia>[.<línea>].<lado>`) -> probabilidad justa sin margen. Todo fallo de red devuelve vacío.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import List, Optional, Tuple

import pandas as pd
import requests

BASE_URL = "https://us1.offering-api.kambicdn.com/offering/v2018"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/124.0 Safari/537.36"}
PARAMS = {"lang": "es_CO", "market": "CO"}

HOUSES = {"rsico": "Rushbet", "betplay": "BetPlay"}
ODDS_COLUMNS = ["house", "market_key", "line", "odd", "implied", "fair_market", "overround",
                "offer_id", "criterion", "mapped", "approx", "status", "opta"]   # opta: Kambi liquida con datos de Opta

STATUS_OK, STATUS_NO_MATCH, STATUS_NO_RESPONSE = "ok", "sin_partido", "sin_respuesta"

MIN_AVG, MIN_TEAM, MIN_AVG_NO_START = 0.72, 0.55, 0.85
MAX_KICKOFF_GAP = timedelta(hours=3)
CANDIDATE_WINDOW = timedelta(hours=12)
MAX_CANDIDATES = 8
PLAYER_MIN_SIM = 0.85
PLAYER_DOUBT_SIM = 0.55     # entre esto y PLAYER_MIN_SIM (o mismo apellido): emparejamiento dudoso, se lista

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


@dataclass
class OddsResult:
    status: str
    event_id: Optional[int] = None
    event_name: Optional[str] = None
    match_score: float = 0.0
    candidates: list = field(default_factory=list)
    odds: pd.DataFrame = field(default_factory=lambda: _empty_odds())
    fetched_at: Optional[datetime] = None
    player_review: list = field(default_factory=list)     # nombres de jugador dudosos (para confirmar)
    raw: dict = field(default_factory=dict)               # {"event": evento Kambi, "responses": {casa: JSON completo}}


def _empty_odds() -> pd.DataFrame:
    return pd.DataFrame(columns=ODDS_COLUMNS)


# ----------------------------------------------------------------------------- nombres y emparejamiento

def _tokens(text: str) -> List[str]:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", text).split()


def normalize_team(name: str) -> str:
    """Minúsculas, sin tildes ni signos, sin afijos genéricos de club (fc, sc, aif, as, club...) ni letras sueltas de siglas."""
    return " ".join(t for t in _tokens(name)
                    if t not in _STOP_TOKENS and (len(t) > 1 or t in _KEEP_SINGLE or t.isdigit()))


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
    """Partidos de e-sports: nombres con un apodo entre paréntesis (se distingue de marcas como '(F)')."""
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


def _player_aliases() -> dict:
    try:
        from config.player_aliases import PLAYER_ALIASES
    except ImportError:
        return {}
    return {normalize_player(k): normalize_player(v) for k, v in PLAYER_ALIASES.items()}


def _best_player(target: str, player_names: list) -> Tuple[Optional[str], Optional[str], float]:
    best, best_raw, best_sim = None, None, 0.0
    for name in player_names:
        norm = normalize_player(name)
        sim = SequenceMatcher(None, target, norm).ratio() if norm else 0.0
        if sim > best_sim:
            best, best_raw, best_sim = norm, name, sim
    return best, best_raw, best_sim


def doubtful_player_matches(participants, player_names: Optional[list]) -> List[dict]:
    """Nombres de la casa que NO se emparejaron pero se parecen a alguien del plantel (similitud ≥ 0.55 o mismo
    apellido). No se usan: se listan para que el usuario confirme y los añada a `config/player_aliases.py`."""
    out, seen = [], set()
    for part in participants or []:
        target = normalize_player(part or "")
        if not target or target in seen or not player_names or _match_player(part, player_names):
            continue
        seen.add(target)
        best, raw, sim = _best_player(target, player_names)
        same_last = bool(best) and target.split()[-1] == best.split()[-1]
        if best and (sim >= PLAYER_DOUBT_SIM or same_last):
            out.append({"kambi": part, "candidate": raw, "similarity": round(sim, 3)})
    return out


def _match_player(participant: Optional[str], player_names: Optional[list]) -> Optional[str]:
    target = normalize_player(participant or "")
    if not target or not player_names:
        return None
    alias = _player_aliases().get(target)
    if alias and alias in {normalize_player(n) for n in player_names}:
        return alias
    best, best_sim = None, 0.0
    for name in player_names:
        norm = normalize_player(name)
        sim = SequenceMatcher(None, target, norm).ratio() if norm else 0.0
        if sim > best_sim:
            best, best_sim = norm, sim
    return best if best_sim >= PLAYER_MIN_SIM else None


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


def _map_offer(offer: dict, home: str, away: str, player_names: Optional[list],
               home_en: Optional[str] = None, away_en: Optional[str] = None):
    """Devuelve (lista de (clave | None) por resultado, approx) para una oferta. Clave None = sin mapear."""
    criterion = offer.get("criterion") or {}
    outcomes = offer.get("outcomes") or []
    none = [None] * len(outcomes)
    label = _SETTLED_RE.sub("", criterion.get("englishLabel") or "").strip()
    names = [(home, "{home}"), (away, "{away}"), (home_en, "{home}"), (away_en, "{away}")]
    for name, token in sorted(names, key=lambda p: -len(p[0] or "")):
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
                    player = _match_player(o.get("participant"), player_names)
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


def _player_participants(offers: list) -> List[str]:
    """Nombres de jugador de las ofertas de props (las etiquetas de `_PLAYER_LABELS`)."""
    out = []
    for offer in offers or []:
        label = _SETTLED_RE.sub("", (offer.get("criterion") or {}).get("englishLabel") or "").strip()
        if any(rx.match(label) for rx, _ in _PLAYER_LABELS):
            out += [o["participant"] for o in offer.get("outcomes") or [] if o.get("participant")]
    return out


def parse_offers(offers: list, home_kambi: str, away_kambi: str, house: str,
                 player_names: Optional[list] = None, home_en: Optional[str] = None,
                 away_en: Optional[str] = None) -> pd.DataFrame:
    """Una fila por resultado abierto con cuota. `fair_market` queda NaN si a la oferta le falta algún resultado."""
    rows, incomplete = [], set()
    for offer in offers or []:
        keys, approx = _map_offer(offer, home_kambi, away_kambi, player_names, home_en, away_en)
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
    complete = size >= 2
    out["fair_market"] = (out["implied"] / total * target).where(complete)
    out["overround"] = (total / target - 1.0).where(complete)
    return out


# ----------------------------------------------------------------------------- red

def fetch_event_list(op: str, timeout: float = 10.0) -> list:
    """Eventos de fútbol de la casa (`event` de cada ítem de listView). Lista vacía ante cualquier fallo."""
    try:
        response = requests.get(f"{BASE_URL}/{op}/listView/football.json", params=dict(PARAMS, useCombined="true"),
                                headers=HEADERS, timeout=timeout)
        response.raise_for_status()
        return [item["event"] for item in response.json().get("events") or [] if item.get("event")]
    except Exception:  # noqa: BLE001 - la red nunca debe romper el análisis
        return []


def fetch_event_raw(op: str, event_id: int, timeout: float = 10.0) -> dict:
    """Respuesta completa de Kambi para un partido (`betOffers`, `events`...). Diccionario vacío ante cualquier fallo."""
    try:
        response = requests.get(f"{BASE_URL}/{op}/betoffer/event/{int(event_id)}.json", params=PARAMS,
                                headers=HEADERS, timeout=timeout)
        response.raise_for_status()
        return response.json() or {}
    except Exception:  # noqa: BLE001
        return {}


def fetch_event_offers(op: str, event_id: int, timeout: float = 10.0) -> list:
    """Ofertas (`betOffers`) de un partido. Lista vacía ante cualquier fallo."""
    return fetch_event_raw(op, event_id, timeout).get("betOffers") or []


def _offers_and_raw(fetcher, op: str, event_id) -> tuple:
    """(ofertas, respuesta completa). Acepta fetchers que devuelven el JSON completo o solo la lista de ofertas."""
    try:
        res = fetcher(op, event_id)
    except Exception:  # noqa: BLE001
        return [], {}
    if isinstance(res, dict):
        return list(res.get("betOffers") or []), res
    offers = list(res or [])
    return offers, ({"betOffers": offers} if offers else {})


def _safe(fetcher, *args) -> list:
    try:
        return list(fetcher(*args) or [])
    except Exception:  # noqa: BLE001
        return []


def get_odds(home: str, away: str, start_utc: Optional[datetime], ops=("rsico", "betplay"),
             event_id: Optional[int] = None, player_names: Optional[list] = None,
             list_fetcher=fetch_event_list, offers_fetcher=fetch_event_raw) -> OddsResult:
    """Cuotas del partido en cada casa. `event_id` fuerza la elección manual (omite el emparejamiento).

    Limitación: si `event_id` no está en la lista de la casa, los nombres de local y visitante para separar el
    hándicap asiático son los recibidos (`home`, `away`); deben coincidir con los de la casa o ese mercado queda sin mapear.
    """
    events: list = []
    for op in ops:
        for event in _safe(list_fetcher, op):
            if not any(e.get("id") == event.get("id") for e in events):
                events.append(event)
    if not events and event_id is None:
        return OddsResult(STATUS_NO_RESPONSE)

    if event_id is not None:
        event = next((e for e in events if e.get("id") == event_id), {"id": event_id})
        score, candidates = 1.0, []
    else:
        event, score, candidates = match_event(events, home, away, start_utc)
        if event is None:
            return OddsResult(STATUS_NO_MATCH, match_score=score, candidates=candidates)

    home_k, away_k = event.get("homeName") or home, event.get("awayName") or away
    home_en, away_en = english_names(event)
    frames, participants, responses = [], [], {}
    for op in ops:
        offers, full = _offers_and_raw(offers_fetcher, op, event["id"])
        if offers:
            responses[HOUSES.get(op, op)] = full
            frames.append(parse_offers(offers, home_k, away_k, HOUSES.get(op, op), player_names, home_en, away_en))
            participants += _player_participants(offers)
    if not frames:
        return OddsResult(STATUS_NO_RESPONSE, event["id"], event.get("name"), score, candidates)
    return OddsResult(STATUS_OK, event["id"], event.get("name"), score, candidates,
                      pd.concat(frames, ignore_index=True), datetime.now(timezone.utc),
                      doubtful_player_matches(participants, player_names),
                      {"event": event, "responses": responses, "player_names": list(player_names or [])})


def _snapshot_offer(market_key: str) -> str:
    """Oferta a la que pertenece una fila guardada: la clave sin el lado («ft.ou.2.5.over» → «ft.ou.2.5»). Las de
    jugador son de un solo resultado en Kambi (cada umbral es su propia oferta)."""
    key = str(market_key)
    return key if key.startswith("player.") else key.rsplit(".", 1)[0]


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
    return OddsResult(STATUS_OK, None, "cuotas guardadas", 1.0, [], df, s["fetched_at"].max().to_pydatetime())
