"""Selecciones de los tres deportes: columnas CON VALOR y CANDIDATA, con el filtro que falla en cada fila.

CANDIDATA = lo que menos pierde de media (mezcla × cuota − 1) en su tramo de cuota, con costo bajo. No exige valor: es para
divertirse, y el archivo dice cuánto se pierde de media. Hasta el 21/12/2026 esa columna era DIVERSIÓN.

mezcla = w · modelo + (1 − w) · mercado sin margen (`core.mixing`) · valor = mezcla × cuota − 1 · costo = 1 − mercado × cuota.
MISMO SESGO: si el modelo se separa del mercado más de `same_bias` en ganador o total, toda selección que favorezca el
lado sobreestimado queda fuera de ambas columnas. Umbrales en `[selection]` del TOML del deporte.
"""
from __future__ import annotations

import math
import re
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from core.mixing import DEFAULT_W, mix as blend
from sports.compare import season_games

CON_VALOR, CANDIDATE, OLD_FUN = "CON VALOR", "CANDIDATA", "DIVERSIÓN"        # OLD_FUN: filas ya guardadas en el registro
RANK = {CON_VALOR: 0, CANDIDATE: 1, None: 2}
FAMILY_NOTE = "familia sin prueba superada frente al mercado"       # la regla: `core.validation.gate` y `rule_text`


def _num(x) -> Optional[float]:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(v) else v


def odds_range(dv: dict, odds) -> Optional[int]:
    """Tramo de cuota (posición en `ranges`) o None si queda fuera de todos."""
    return None if odds is None else next((i for i, (a, b) in enumerate(dv["ranges"]) if a <= odds <= b), None)


def ranges_text(dv: dict) -> str:
    return " o ".join(f"{a:.2f}–{b:.2f}" for a, b in dv["ranges"])


def classify(cfg, s: dict) -> dict:
    """`s`: kind (team/player), family, side, model, fair, odds, w, ci90 (intervalo del 90 % del modelo), p_simple,
    family_ok (`core.mixing.Weight.beats_market`), obs_total, obs_venue, same_bias y, en jugadores, starter, has_history, exp_minutes. Devuelve w, mix, value,
    value_simple, cost, diff, column, failed_value, failed_fun."""
    c = cfg.raw["selection"]
    cv, dv = c["con_valor"], c["diversion"]
    model, fair, odds = _num(s.get("model")), _num(s.get("fair")), _num(s.get("odds"))
    w = _num(s.get("w"))
    w = DEFAULT_W if w is None else w
    out = dict(w=w, mix=None, value=None, value_simple=None, cost=None, diff=None, column=None, failed_value=[],
               failed_fun=[])
    if model is None or fair is None or odds is None:
        out["failed_value"] = out["failed_fun"] = ["sin modelo" if model is None else "sin cuota o mercado"]
        return out
    mix = blend(model, fair, w)
    value, cost, diff = mix * odds - 1, 1 - fair * odds, abs(model - fair)
    ps = _num(s.get("p_simple"))
    vs = None if ps is None else blend(ps, fair, w) * odds - 1
    out.update(mix=mix, value=value, value_simple=vs, cost=cost, diff=diff)
    player = s.get("kind") == "player"
    main = bool(s["main"]) if "main" in s else s.get("family") in c["main_families"]   # fútbol pasa `main`
    fv: List[str] = []
    if not c.get("value_enabled", True):
        fv.append(c.get("disabled_note", "modelo sin ventaja demostrada"))
    if value < cv["min_value"]:
        fv.append(f"valor < {cv['min_value'] * 100:g} %")
    if not s.get("family_ok"):
        fv.append(FAMILY_NOTE)
    low = _num((s.get("ci90") or (None,))[0])
    if low is None:
        fv.append("sin intervalo")
    elif low <= fair:
        fv.append("mínimo del intervalo ≤ mercado")
    if cost > cv["max_cost"]:
        fv.append(f"costo > {cv['max_cost'] * 100:g} %")
    if diff > cv["max_diff"]:
        fv.append(f"diferencia > {cv['max_diff'] * 100:g} puntos")
    ot, ov = _num(s.get("obs_total")), _num(s.get("obs_venue"))
    if ot is None or ov is None:
        fv.append("observado sin dato")
    elif not (ot > 1 / odds and ov > 1 / odds):
        fv.append("observado ≤ 1/cuota")
    if vs is None or vs < cv["min_simple_value"]:
        fv.append("valor con promedio simple < 0" if vs is not None else "promedio simple sin dato")
    if s.get("same_bias"):
        fv.append("MISMO SESGO")
    in_range = cv["min_odds"] <= odds <= cv["max_odds"] or (
        main and cv["min_odds"] <= odds <= cv["max_odds_main"] and value >= cv["min_value_main"])
    if not in_range:
        fv.append("cuota fuera de rango")
    if player:
        if not c.get("player_value_enabled", True):
            fv.append(c.get("player_disabled_note", "props sin calibración medida"))
        if not s.get("starter"):
            fv.append("no titular")
        if not s.get("has_history"):
            fv.append("sin historial por partido")
    ff: List[str] = []
    if s.get("fair_estimated"):
        ff.append("margen de la casa supuesto (un solo lado)")
    if cost > dv["max_cost"]:
        ff.append(f"costo > {dv['max_cost'] * 100:g} %")
    if diff > dv["max_diff"]:
        ff.append(f"diferencia > {dv['max_diff'] * 100:g} puntos")
    if s.get("same_bias"):
        ff.append("MISMO SESGO")
    if odds_range(dv, odds) is None:
        ff.append("cuota fuera de rango")
    if player:
        if not s.get("starter"):
            ff.append("no titular")
        if (_num(s.get("exp_minutes")) or 0) < float(c["player_min_minutes"]):
            ff.append("minutos bajos")
    out.update(failed_value=fv, failed_fun=ff, column=CON_VALOR if not fv else CANDIDATE if not ff else None)
    return out


# ----------------------------------------------------------------------------- lo que se imprime de cada fila

def min_prices(cfg, s: dict) -> dict:
    """Cuotas mínimas de una fila ya clasificada (`mix` y `odds`); None si no tiene mezcla.

    `min_odds_value`: la más baja con la que el valor llega a su umbral de CON VALOR (`min_value`; `min_value_main` cuando
    paga más de `max_odds`, que solo se admite en mercados principales), redondeada hacia arriba al céntimo para que la
    cuota impresa lo cumpla. No mira los otros filtros que dependen de la cuota (costo, observado, promedio simple).
    `min_odds_even`: 1 ÷ mezcla, la cuota desde la que deja de perderse de media."""
    mix, odds = _num(s.get("mix")), _num(s.get("odds"))
    if mix is None or mix <= 0:
        return dict(min_odds_value=None, min_odds_even=None)
    c = cfg.raw["selection"]
    cv = c["con_valor"]
    main = bool(s["main"]) if "main" in s else s.get("family") in c["main_families"]      # igual que en `classify`
    low, high = (1 + cv["min_value"]) / mix, (1 + cv["min_value_main"]) / mix
    above = low > cv["max_odds"] or (odds is not None and odds > cv["max_odds"])
    floor = high if main and above and high > cv["max_odds"] else low
    return dict(min_odds_value=math.ceil(floor * 100 - 1e-9) / 100, min_odds_even=round(1 / mix, 2))


def utc_text(when) -> Optional[str]:
    """Una hora como texto en UTC (así va la hora de cada cuota en la fila y en el JSON); None si no hay."""
    if when is None:
        return None
    t = pd.Timestamp(when)
    return None if pd.isna(t) else (t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")).isoformat()


def refs_text(refs) -> str:
    """Referencias de filas en corto: «C1–C3, F1 y F4». Tres o más seguidas de la misma tabla se escriben como tramo."""
    runs: List[list] = []
    for ref in refs:
        m = re.fullmatch(r"([A-Z]+)(\d+)", str(ref))
        last = runs[-1] if runs else None
        if m and last and last[0] == m.group(1) and last[2] + 1 == int(m.group(2)):
            last[2] = int(m.group(2))
        else:
            runs.append([m.group(1), int(m.group(2)), int(m.group(2))] if m else [str(ref), None, None])
    parts: List[str] = []
    for letter, first, last in runs:
        if first is None:
            parts.append(letter)
        elif last - first >= 2:
            parts.append(f"{letter}{first}–{letter}{last}")
        else:
            parts += [f"{letter}{i}" for i in range(first, last + 1)]
    return " y ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 else "".join(parts)


# ----------------------------------------------------------------------------- MISMO SESGO

def _opinion(s: dict) -> str:
    """La idea de fondo de una fila: la de fútbol (`opinion`) o, en NBA/NHL, familia y lado (sin el periodo) en
    equipo y la etiqueta sin la línea en jugadores."""
    if s.get("opinion"):
        return str(s["opinion"])
    if s.get("kind") == "player":
        return re.split(r" (?:más|menos) de (?=\S+$)", str(s.get("label", "")))[0]
    return f"{s.get('family')}:{s.get('side')}"


def _market(s: dict) -> str:
    """El mercado sin el lado: «más de 2.5» y «menos de 2.5» son el mismo."""
    if s.get("market_key"):
        return str(s["market_key"]).rsplit(".", 1)[0] if s.get("kind") != "player" else str(s["market_key"])
    line = _num(s.get("line"))
    who = s.get("label") if s.get("kind") == "player" or line is None and s.get("family") not in ("moneyline", "match_3way") else ""
    return f"{s.get('family')}|{s.get('scope')}|{'' if line is None else abs(line)}|{who}"


def _player(s: dict) -> Optional[str]:
    """Jugador de una fila de props: sus puntos, sus rebotes y la suma de ambos son casi la misma apuesta."""
    if s.get("kind") != "player":
        return None
    key = str(s.get("market_key") or "").split(".")
    return key[2] if key[0] == "player" and len(key) > 3 else str(s.get("label", "")).split(" · ")[0]


def limit_candidates(sels: List[dict], cfg) -> List[dict]:
    """Filas visibles. MISMA IDEA (`ideas`, fútbol): como mucho una fila por idea, contando CON VALOR y CANDIDATA juntas; gana
    CON VALOR. Las CANDIDATA además: una por mercado, opinión y jugador, no más de `max_per_type` del mismo tipo y `max_per_range` por
    tramo de cuota, de mejor a peor resultado medio (`value`). Las demás quedan con `shown = False` y el motivo
    en `hidden_reason` (van al JSON, no al resumen). Mismo orden de entrada."""
    dv = cfg.raw["selection"]["diversion"]
    per_range, per_type = int(dv.get("max_per_range", 3)), int(dv.get("max_per_type", 2))
    out = [{**s, "shown": True, "hidden_reason": None} for s in sels]
    num = lambda s, k, default: default if s.get(k) is None else s[k]  # noqa: E731
    ideas: set = set()

    def idea_clash(s) -> Optional[str]:
        hit = next((i for i in s.get("ideas") or [] if i in ideas), None)
        return f"misma idea que otra fila mostrada ({hit})" if hit else None

    for s in sorted((s for s in out if s.get("column") == CON_VALOR), key=lambda s: -num(s, "value", -9)):
        reason = idea_clash(s)
        if reason:
            s.update(shown=False, hidden_reason=reason)
        else:
            ideas.update(s.get("ideas") or [])
    used = {_opinion(s) for s in out if s.get("column") == CON_VALOR and s["shown"]}
    markets = {_market(s) for s in out if s.get("column") == CON_VALOR and s["shown"]}
    players = {_player(s) for s in out if s.get("column") == CON_VALOR and s["shown"]} - {None}
    by_type: Dict[str, int] = {}
    by_range: Dict[Optional[int], int] = {}
    for s in sorted((s for s in out if s.get("column") == CANDIDATE), key=lambda s: -num(s, "value", -9)):
        op, fam, band = _opinion(s), str(s.get("family")), odds_range(dv, s.get("odds"))
        reason = ("otro lado del mismo mercado ya mostrado" if _market(s) in markets
                  else "misma opinión que otra fila mostrada" if op in used
                  else "ya hay una de ese jugador" if _player(s) in players
                  else idea_clash(s)
                  or (f"ya hay {per_type} de {fam}" if by_type.get(fam, 0) >= per_type
                      else f"ya hay {per_range} mejores en ese tramo de cuota" if by_range.get(band, 0) >= per_range else None))
        if reason:
            s.update(shown=False, hidden_reason=reason)
            continue
        used.add(op)
        markets.add(_market(s))
        players |= {_player(s)} - {None}
        ideas.update(s.get("ideas") or [])
        by_type[fam] = by_type.get(fam, 0) + 1
        by_range[band] = by_range.get(band, 0) + 1
    return out


def bias_sides(rows: List[dict], limit: float) -> Dict[str, Optional[str]]:
    """Lado sobreestimado por el modelo en ganador (moneyline, partido completo) y total (línea principal del partido: con
    prórroga o tiempo reglamentario; una fila de mitad, cuarto o período no lo fija)."""
    out: Dict[str, Optional[str]] = {"winner": None, "total": None}
    for r in rows:
        m, fr = _num(r.get("model")), _num(r.get("fair"))
        if m is None or fr is None:
            continue
        if r["family"] == "moneyline" and r.get("scope") == "game" and r["side"] == "home" and abs(m - fr) > limit:
            out["winner"] = "home" if m > fr else "away"
        whole = r.get("scope") in ("game", "regulation")
        if r["family"] == "total" and whole and r["side"] == "over" and out["total"] is None and abs(m - fr) > limit:
            out["total"] = "over" if m > fr else "under"
    return out


def favours(r: dict, sides: Dict[str, Optional[str]]) -> bool:
    """¿La selección favorece un lado sobreestimado? (solo mercados de equipo)."""
    fam, side = r["family"], r["side"]
    w, t = sides.get("winner"), sides.get("total")
    if w:
        if fam in ("moneyline", "match_3way", "spread") and side == w:
            return True
        other = "away" if w == "home" else "home"
        if fam == f"team_total_{w}" and side == "over" or fam == f"team_total_{other}" and side == "under":
            return True
    if t and fam in ("total", "team_total_home", "team_total_away") and side == t:
        return True
    return False


# ----------------------------------------------------------------------------- observado

def _outcome(fam: str, side: str, line: Optional[float], hs, as_):
    """Resultado desde el lado local del partido de hoy (hs = goles/puntos del «local», as_ = del «visitante»)."""
    if fam in ("moneyline", "match_3way"):
        return {"home": hs > as_, "away": as_ > hs, "draw": hs == as_}[side].astype(float)
    if line is None:
        return None
    if fam == "spread":
        d = (hs - as_ if side == "home" else as_ - hs) + line
        return (d > 0).astype(float).where(d != 0)
    v = hs + as_ if fam == "total" else hs if fam == "team_total_home" else as_ if fam == "team_total_away" else None
    if v is None:
        return None
    return (v > line if side == "over" else v < line).astype(float).where(v != line)


def _scores(cfg, t: pd.DataFrame, scope) -> Optional[tuple]:
    """(propios, del rival) de las filas `t` en el alcance del mercado: marcador final, tiempo reglamentario o, en una mitad
    o un cuarto, la suma de sus periodos (`[compare] period_scores`; los del rival llevan `opp_` delante). None si el alcance
    no se conoce o la tabla no trae esas columnas: «sin dato» antes que contar otro marcador."""
    c = cfg.raw["compare"]
    if scope in ("game", "regulation"):
        own, opp = c["score_final"] if scope == "game" else c["score_reg"]
        return pd.to_numeric(t[own], errors="coerce"), pd.to_numeric(t[opp], errors="coerce")
    own = (c.get("period_scores") or {}).get(scope)
    if not own or any(col not in t.columns for col in [*own, *(f"opp_{col}" for col in own)]):
        return None
    add = lambda cols: sum(pd.to_numeric(t[col], errors="coerce") for col in cols)  # noqa: E731 - sin un periodo, sin partido
    return add(own), add([f"opp_{col}" for col in own])


def observed_team(cfg, tg: pd.DataFrame, home_id: int, away_id: int, r: dict) -> dict:
    """Frecuencia de la selección en la temporada: local con sus partidos (como «local» del cálculo) y visitante con
    los suyos invertidos. Total = todos; sede = local en casa y visitante fuera. Cada mercado contra el marcador de su
    alcance (partido, tiempo reglamentario, mitad o cuarto); si no se conoce, «sin dato»."""
    g = tg[tg["game_id"].isin(season_games(cfg, tg)["game_id"])]          # filas por equipo de la temporada
    line = _num(r.get("line"))
    parts_t, parts_v = [], []
    for team, flip in ((home_id, False), (away_id, True)):
        t = g[g["team_id"].astype(int) == int(team)]
        found = _scores(cfg, t, r.get("scope"))
        if found is None:
            return dict(obs_total=None, n_total=0, obs_venue=None, n_venue=0)
        a, b = found
        hs, as_ = (b, a) if flip else (a, b)
        o = _outcome(r["family"], r["side"], line, hs, as_)
        if o is None:
            return dict(obs_total=None, n_total=0, obs_venue=None, n_venue=0)
        o = o[a.notna() & b.notna()]
        venue = t.loc[o.index, "is_home"].astype(float) == (0 if flip else 1)
        parts_t.append(o.dropna())
        parts_v.append(o[venue].dropna())
    tot, ven = pd.concat(parts_t), pd.concat(parts_v)
    return dict(obs_total=float(tot.mean()) if len(tot) else None, n_total=int(len(tot)),
                obs_venue=float(ven.mean()) if len(ven) else None, n_venue=int(len(ven)))
