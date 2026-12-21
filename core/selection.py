"""Selecciones de los tres deportes: columnas CON VALOR y DIVERSIÓN, con el filtro que falla en cada fila.

mezcla = w · modelo + (1 − w) · mercado sin margen (`core.mixing`) · valor = mezcla × cuota − 1 · costo = 1 − mercado × cuota.
MISMO SESGO: si el modelo se separa del mercado más de `same_bias` en ganador o total, toda selección que favorezca el
lado sobreestimado queda fuera de ambas columnas. Umbrales en `[selection]` del TOML del deporte.
"""
from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from core.mixing import DEFAULT_W, MIN_SELECTIONS, mix as blend
from sports.compare import season_games

CON_VALOR, DIVERSION = "CON VALOR", "DIVERSIÓN"
FAMILY_NOTE = f"familia sin error ≤ mercado en {MIN_SELECTIONS}+ selecciones"


def _num(x) -> Optional[float]:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(v) else v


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
    if value < dv["min_value"]:
        ff.append("valor < 0 %")
    if cost > dv["max_cost"]:
        ff.append(f"costo > {dv['max_cost'] * 100:g} %")
    if diff > dv["max_diff"]:
        ff.append(f"diferencia > {dv['max_diff'] * 100:g} puntos")
    if s.get("same_bias"):
        ff.append("MISMO SESGO")
    if not dv["min_odds"] <= odds <= dv["max_odds"]:
        ff.append("cuota fuera de rango")
    if player:
        if not s.get("starter"):
            ff.append("no titular")
        if (_num(s.get("exp_minutes")) or 0) < float(c["player_min_minutes"]):
            ff.append("minutos bajos")
    out.update(failed_value=fv, failed_fun=ff, column=CON_VALOR if not fv else DIVERSION if not ff else None)
    return out


# ----------------------------------------------------------------------------- MISMO SESGO

def _opinion(s: dict) -> str:
    """La idea de fondo de una fila: la de fútbol (`opinion`) o, en NBA/NHL, familia y lado (sin el periodo) en
    equipo y la etiqueta sin la línea en jugadores."""
    if s.get("opinion"):
        return str(s["opinion"])
    if s.get("kind") == "player":
        return str(s.get("label", "")).rsplit(" más de ", 1)[0]
    return f"{s.get('family')}:{s.get('side')}"


def limit_diversion(sels: List[dict], cfg) -> List[dict]:
    """Filas visibles. MISMA IDEA (`ideas`, fútbol): como mucho una fila por idea, contando CON VALOR y DIVERSIÓN
    juntas; gana CON VALOR y, dentro de cada columna, la de más valor. DIVERSIÓN además: una por opinión (las de CON
    VALOR ya ocupan la suya), por valor de mayor a menor, no más de `max_per_type` del mismo tipo de mercado (familia)
    y como mucho `max_per_match` por partido. Las demás quedan con `shown = False` y el motivo en `hidden_reason` (van
    al JSON, no al resumen). Mismo orden de entrada."""
    dv = cfg.raw["selection"]["diversion"]
    per_match, per_type = int(dv.get("max_per_match", 6)), int(dv.get("max_per_type", 2))
    out = [{**s, "shown": True, "hidden_reason": None} for s in sels]
    by_value = lambda s: -(s["value"] if s.get("value") is not None else -9)  # noqa: E731
    ideas: set = set()

    def idea_clash(s) -> Optional[str]:
        hit = next((i for i in s.get("ideas") or [] if i in ideas), None)
        return f"misma idea que otra fila mostrada ({hit})" if hit else None

    for s in sorted((s for s in out if s.get("column") == CON_VALOR), key=by_value):
        reason = idea_clash(s)
        if reason:
            s.update(shown=False, hidden_reason=reason)
        else:
            ideas.update(s.get("ideas") or [])
    used = {_opinion(s) for s in out if s.get("column") == CON_VALOR and s["shown"]}
    by_type: Dict[str, int] = {}
    shown = 0
    for s in sorted((s for s in out if s.get("column") == DIVERSION), key=by_value):
        op, fam = _opinion(s), str(s.get("family"))
        reason = ("misma opinión que otra fila mostrada" if op in used
                  else idea_clash(s)
                  or (f"ya hay {per_type} de {fam}" if by_type.get(fam, 0) >= per_type
                      else f"límite de {per_match} por partido" if shown >= per_match else None))
        if reason:
            s.update(shown=False, hidden_reason=reason)
            continue
        used.add(op)
        ideas.update(s.get("ideas") or [])
        by_type[fam] = by_type.get(fam, 0) + 1
        shown += 1
    return out


def bias_sides(rows: List[dict], limit: float) -> Dict[str, Optional[str]]:
    """Lado sobreestimado por el modelo en ganador (moneyline, partido completo) y total (línea principal)."""
    out: Dict[str, Optional[str]] = {"winner": None, "total": None}
    for r in rows:
        m, fr = _num(r.get("model")), _num(r.get("fair"))
        if m is None or fr is None:
            continue
        if r["family"] == "moneyline" and r.get("scope") == "game" and r["side"] == "home" and abs(m - fr) > limit:
            out["winner"] = "home" if m > fr else "away"
        if r["family"] == "total" and r["side"] == "over" and out["total"] is None and abs(m - fr) > limit:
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


def observed_team(cfg, tg: pd.DataFrame, home_id: int, away_id: int, r: dict) -> dict:
    """Frecuencia de la selección en la temporada: local con sus partidos (como «local» del cálculo) y visitante con
    los suyos invertidos. Total = todos; sede = local en casa y visitante fuera."""
    c = cfg.raw["compare"]
    own, opp = c["score_final"] if r.get("scope") == "game" else c["score_reg"]
    g = tg[tg["game_id"].isin(season_games(cfg, tg)["game_id"])]          # filas por equipo de la temporada
    line = _num(r.get("line"))
    parts_t, parts_v = [], []
    for team, flip in ((home_id, False), (away_id, True)):
        t = g[g["team_id"].astype(int) == int(team)]
        a, b = pd.to_numeric(t[own], errors="coerce"), pd.to_numeric(t[opp], errors="coerce")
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
