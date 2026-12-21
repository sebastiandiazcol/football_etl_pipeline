# core/names.py
"""Empareja los nombres de jugador de la casa con las plantillas de los dos equipos del partido. Sin confirmaciones.

Regla de oro: solo se acepta si hay UN candidato posible. Si hay dos, o el nombre de pila contradice, el jugador queda
excluido con su motivo; nunca se adivina. Vale igual para los tres deportes.

Cada jugador se compara con todas las formas en que lo escribe la fuente (365Scores): `name` y `nameForURL`, que suele ser
el nombre popular («Juan Camilo Hernández» / `cucho-hernandez`), y el apodo de una sola palabra.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from typing import Dict, Iterable, List, Optional

_LETTERS = str.maketrans({"ø": "o", "Ø": "O", "đ": "d", "Đ": "D", "ð": "d", "Ð": "D", "ł": "l", "Ł": "L", "ı": "i", "ß": "ss",
                          "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "þ": "th", "Þ": "Th"})
_APOSTROPHES = re.compile(r"[’'`´ʼ‘]")
_TAG = re.compile(r"\(([^)]*)\)")
_SUFFIX = {"jr": "jr", "junior": "jr", "sr": "sr", "senior": "sr", "ii": "ii", "iii": "iii", "iv": "iv"}
_PARTICLES = {"de", "da", "do", "dos", "das", "del", "la", "las", "los", "van", "von", "der", "den", "di", "el", "al", "y", "e"}
STAFF_POSITIONS = {"Dirección"}
GOALKEEPERS = {"portero", "goalie", "goalkeeper"}
SCORER_MARKETS = {"goal", "shots", "sot", "player_goal", "player_shots", "player_points"}

EXACT, SAME, GIVEN, SPELLING, SINGLE = 1.0, 0.95, 0.90, 0.85, 0.80
METHODS = {EXACT: "mismo nombre", SAME: "nombre y apellido, sin segundos nombres", GIVEN: "apellido y nombre equivalente",
           SPELLING: "diferencia de escritura", SINGLE: "un solo nombre, único en las plantillas"}

# Diminutivos y formas cortas generales (no son jugadores). Los que son prefijo («Alex», «Cam», «Fran») no hacen falta.
_SHORT_FORMS = [
    ("francisco", "paco", "pancho", "curro", "kiko", "xisco", "chico"), ("jose", "pepe", "pepito", "ze", "josep", "chema"),
    ("ignacio", "nacho", "inaki", "nasio"), ("manuel", "manolo", "lolo", "manu"), ("jesus", "chus", "suso"),
    ("luis", "lucho", "lluis"), ("alberto", "beto", "berto"), ("roberto", "beto", "robert", "bob", "bobby", "rob", "robbie"),
    ("enrique", "quique", "kike"), ("eduardo", "edu", "lalo", "ed", "eddie"), ("santiago", "santi", "yago", "tiago"),
    ("sergio", "checo", "sergi"), ("guillermo", "memo", "willy", "guille"), ("rafael", "rafa", "rapha"),
    ("sebastian", "seba", "bastian"), ("joaquin", "quino", "ximo"), ("alejandro", "ale", "alex", "jano"), ("antonio", "tono", "toni", "tony"),
    ("william", "bill", "billy", "will", "liam", "willie"), ("robert", "bob", "bobby", "rob", "robbie"),
    ("richard", "rick", "ricky", "dick", "rich", "richie"), ("james", "jim", "jimmy", "jamie", "jimbo"), ("john", "jack", "johnny", "jon"),
    ("charles", "charlie", "chuck", "chas"), ("edward", "ed", "eddie", "ted", "teddy", "ned"), ("michael", "mike", "mikey", "mick", "mikael"),
    ("anthony", "tony", "ant"), ("henry", "hank", "harry"), ("theodore", "ted", "teddy", "theo"), ("lawrence", "larry"),
    ("nicholas", "nick", "nic", "nicky", "nico", "nicolas"), ("christopher", "chris", "topher", "kit"), ("matthew", "matt", "matty"),
    ("thomas", "tom", "tommy", "tomas"), ("zachary", "zach", "zack", "zac"), ("joshua", "josh"), ("jacob", "jake", "jakob"),
    ("patrick", "pat", "paddy", "patric", "patrik"), ("kenneth", "ken", "kenny"), ("ronald", "ron", "ronnie"), ("daniel", "dan", "danny", "dani"),
    ("david", "dave", "davey"), ("joseph", "joe", "joey"), ("samuel", "sam", "sammy"), ("steven", "steve", "stephen", "stephon"),
    ("gregory", "greg", "gregg"), ("jeffrey", "jeff", "geoff", "geoffrey"), ("phillip", "phil", "philip"), ("alexander", "alex", "sasha", "xander", "aleksandar", "aleksandr", "alexandre", "aleksanteri", "aliaksandr", "oleksandr"),
    ("yevgeny", "evgeni", "evgeny", "evgenii"), ("aleksei", "alexei", "alexey", "aliaksei", "oleksii"), ("nikolai", "nikolay", "nicolai"), ("dmitri", "dmitry", "dmitrii"),
    ("mohamed", "mohammed", "muhammad", "mohammad", "mo"), ("yusuf", "youssef", "yousef"), ("ibrahim", "ibra", "ibrahima"), ("vinicius", "vini"),
    ("gabriel", "gabi", "gabe"), ("ricardo", "richi", "ricky"), ("mitchell", "mitch"), ("maximilian", "max", "maxi"),
]
_FORM_GROUPS: Dict[str, set] = {}
for _i, _g in enumerate(_SHORT_FORMS):
    for _n in _g:
        _FORM_GROUPS.setdefault(_n, set()).add(_i)


@dataclass
class Match:
    house_name: str
    player_id: Optional[int] = None
    player_name: Optional[str] = None
    team_id: Optional[int] = None
    confidence: float = 0.0
    method: Optional[str] = None
    reason: Optional[str] = None                 # motivo de la exclusión; None si se resolvió
    candidates: List[str] = field(default_factory=list)
    participant_id: Optional[int] = None
    reused: bool = False

    @property
    def ok(self) -> bool:
        return self.reason is None

    def as_dict(self) -> dict:
        return asdict(self)


def tokens(name: Optional[str]) -> List[str]:
    text = _APOSTROPHES.sub("", _TAG.sub(" ", str(name or "")).translate(_LETTERS))
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()
    text = re.sub(r"\b(?:[a-z]\.\s?){2,}", lambda m: re.sub(r"[.\s]", "", m.group()) + " ", text)      # «J.B.» = «JB»
    return re.sub(r"[^a-z0-9]+", " ", text).split()


def key(name: Optional[str]) -> str:
    return " ".join(tokens(name))


def _split(name: Optional[str]) -> tuple:
    """(palabras del nombre, sufijo generacional o None)."""
    t = tokens(name)
    if len(t) > 1 and t[-1] in _SUFFIX:
        return t[:-1], _SUFFIX[t[-1]]
    return t, None


def _close(a: str, b: str) -> bool:
    return min(len(a), len(b)) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.85


def _sound(t: str) -> str:
    """Grafías de un mismo nombre entre idiomas: «Viktor»/«Victor», «Erik»/«Eric», «Christoph»/«Kristof»."""
    for old, new in (("ph", "f"), ("ch", "k"), ("ck", "k"), ("c", "k"), ("y", "i"), ("w", "v")):
        t = t.replace(old, new)
    return re.sub(r"(.)\1", r"\1", t)


def _given_match(a: str, b: str) -> bool:
    """¿Dos nombres de pila pueden ser el mismo? Igual, inicial, forma corta por prefijo, diminutivo o errata."""
    if a == b or min(len(a), len(b)) >= 4 and _sound(a) == _sound(b):
        return True
    short, long_ = sorted((a, b), key=len)
    if len(short) == 1:
        return long_.startswith(short)
    if len(short) >= 3 and long_.startswith(short):
        return True
    return bool(_FORM_GROUPS.get(a, set()) & _FORM_GROUPS.get(b, set())) or _close(a, b)


def _level(house: str, form: str, has_full_name: bool = False) -> float:
    """Fuerza del parecido entre el nombre de la casa y UNA forma del jugador; 0 = no puede ser. `has_full_name`: de ese
    jugador se conoce nombre y apellido, así que su forma corta no basta."""
    (h, hs), (p, ps) = _split(house), _split(form)
    if not h or not p or (hs and ps and hs != ps):
        return 0.0
    if sorted(h) == sorted(p) or "".join(h) == "".join(p):
        return EXACT if hs == ps or not (hs or ps) else SAME
    core_h, core_p = [t for t in h if t not in _PARTICLES] or h, [t for t in p if t not in _PARTICLES] or p
    common = set(core_h) & set(core_p)
    if len(core_h) == 1 or len(core_p) == 1:
        if len(core_h) > 1 and has_full_name:
            return 0.0                          # «Gabriel» de «Gabriel Magalhães» no es «Gabriel Jesus»
        one, other = (core_h[0], core_p) if len(core_h) == 1 else (core_p[0], core_h)
        return SINGLE if len(one) >= 3 and any(one == t or _close(one, t) and len(one) >= 5 for t in other) else 0.0
    if len(common) >= 2 and (set(core_h) <= set(core_p) or set(core_p) <= set(core_h)):
        return SAME
    surnames = [(x, y) for x in core_h[1:] for y in core_p[1:] if x == y or _close(x, y) and len(x) >= 5]
    if not surnames:
        # «Hwang Hee-chan» / «Hee-chan Hwang»: mismo apellido en la otra punta, con el nombre equivalente
        flipped = core_h[0] == core_p[-1] or core_p[0] == core_h[-1]
        return SPELLING if flipped and len(common) >= 2 else 0.0
    exact_surname = any(x == y for x, y in surnames)
    last_h, last_p = {x for x, _ in surnames}, {y for _, y in surnames}
    given_h = [t for t in core_h if t not in last_h] or core_h[:1]
    given_p = [t for t in core_p if t not in last_p] or core_p[:1]
    if any(_given_match(a, b) for a in given_h for b in given_p):
        return GIVEN if exact_surname else SPELLING
    return 0.0                                  # solo coincide el apellido: puede ser otra persona


def player_forms(player: dict) -> List[str]:
    """Formas en que la fuente escribe a un jugador, sin repetir."""
    forms = [player.get("name"), str(player.get("url") or "").replace("-", " ")]
    short = str(player.get("short") or "")
    if short and len(tokens(short)) == 1 and len(short) >= 4:
        forms.append(short)
    return list(dict.fromkeys(f for f in forms if f and tokens(f)))


def _team_tag(house: str, player: dict) -> bool:
    """«Sebastian Aho (CAR)»: la etiqueta descarta a los jugadores del otro equipo cuando se reconoce."""
    tag = _TAG.search(house or "")
    if not tag or not player.get("team_name"):
        return True
    t = key(tag.group(1)).replace(" ", "")
    team = tokens(player["team_name"])
    joined, initials = "".join(team), "".join(w[0] for w in team)
    return not t.isalpha() or len(t) > 4 or joined.startswith(t) or initials.startswith(t) or t.startswith(initials)


def resolve(house_players: Iterable, roster: Iterable[dict], stored: Optional[Dict[str, dict]] = None) -> Dict[str, Match]:
    """{nombre en la casa: Match}. `house_players`: textos o dicts {"name", "participant_id", "markets"}. `roster`: dicts
    {"id", "name", "url", "short", "team_id", "team_name", "position", "aliases"} de los DOS equipos (lesionados
    incluidos); `aliases` = nombres de la casa ya guardados para ese jugador (`core.name_store`)."""
    people = [dict(p) for p in roster if p.get("name") and p.get("position") not in STAFF_POSITIONS]
    items = [x if isinstance(x, dict) else {"name": x} for x in house_players]
    merged: Dict[str, dict] = {}
    for x in items:                                                        # el mismo nombre en dos casas es un solo jugador
        if x.get("name") and tokens(x["name"]):
            old = merged.get(x["name"], {})
            merged[x["name"]] = {**x, "markets": set(old.get("markets") or ()) | set(x.get("markets") or ())}
    items = list(merged.values())
    stored = stored or {a: {"player_id": p.get("id")} for p in people for a in p.get("aliases") or ()}
    scores: Dict[str, List[tuple]] = {}
    for it in items:
        row = []
        for i, p in enumerate(people):
            forms = player_forms(p)
            full = any(len(_split(f)[0]) > 1 for f in forms)
            level = max((_level(it["name"], f, full) for f in forms), default=0.0)
            if level and level < SAME and str(p.get("position") or "").lower() in GOALKEEPERS and set(it.get("markets") or ()) & SCORER_MARKETS:
                level = 0.0                                                # un portero no tiene mercado de goles ni remates
            if level:
                row.append((level, i))
        tagged = [x for x in row if _team_tag(it["name"], people[x[1]])]
        scores[it["name"]] = sorted(tagged or row, key=lambda x: -x[0])
    out: Dict[str, Match] = {}
    taken: Dict[int, str] = {}

    def accept(it: dict, i: int, level: float, reused: bool = False) -> None:
        p = people[i]
        taken[i] = it["name"]
        out[it["name"]] = Match(it["name"], p.get("id"), p["name"], p.get("team_id"), level, METHODS[level],
                                participant_id=it.get("participant_id"), reused=reused)

    for it in items:                                                       # 1) idénticos y únicos
        exact = [i for lv, i in scores[it["name"]] if lv == EXACT]
        if len(exact) == 1 and exact[0] not in taken:
            accept(it, exact[0], EXACT)
    for it in items:                                                       # 2) equivalencias ya guardadas, si siguen siendo posibles
        old = stored.get(key(it["name"]))
        if it["name"] in out or not old:
            continue
        hit = [i for i, p in enumerate(people) if p.get("id") is not None and p["id"] == old.get("player_id") and i not in taken]
        rivals = [i for _, i in scores[it["name"]] if i not in taken and i not in hit]
        if len(hit) == 1 and not rivals:                                   # sirve aunque hoy falte el nombre popular en la plantilla
            now = next((lv for lv, i in scores[it["name"]] if i == hit[0]), 0.0)
            kept = old.get("confidence") if old.get("confidence") in METHODS else GIVEN
            accept(it, hit[0], now or kept, reused=True)
    pending: Dict[int, List[tuple]] = {}
    for it in items:                                                       # 3) un único candidato posible
        if it["name"] in out:
            continue
        free = [(lv, i) for lv, i in scores[it["name"]] if i not in taken]
        if len(free) == 1:
            pending.setdefault(free[0][1], []).append((it, free[0][0]))
        else:
            all_ = scores[it["name"]]
            names = [people[i]["name"] for _, i in (free or all_)][:4]
            reason = ("varios candidatos posibles" if free else
                      f"su único candidato ya corresponde a otro nombre de la casa ({taken[all_[0][1]]})" if all_ else
                      "no está en las plantillas de los dos equipos")
            out[it["name"]] = Match(it["name"], reason=reason, candidates=names, participant_id=it.get("participant_id"))
    for i, claims in pending.items():                                      # dos nombres de la casa no pueden ser la misma persona
        best = max(lv for _, lv in claims)
        top = [c for c in claims if c[1] == best]
        for it, lv in claims:
            if lv == best and len(top) == 1:
                accept(it, i, lv)
            else:
                out[it["name"]] = Match(it["name"], reason="otro nombre de la casa apunta al mismo jugador",
                                        candidates=[people[i]["name"]], participant_id=it.get("participant_id"))
    return out
