# analysis/selection_football.py
"""B3 fútbol: columnas CON VALOR / CANDIDATA con las mismas reglas que NBA/NHL (`core.selection.classify`).

Por fila de la tabla de valor: mezcla, valor, costo, diferencia modelo-mercado, observado total y por sede, valor con
promedio simple (todos los partidos oficiales al mismo peso, sin la regresión de conteos), MISMO SESGO y, en jugadores, titular,
historial y minutos. Umbrales en `config/sports/football.toml`.
"""
from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
from scipy.stats import poisson

from analysis import count_engine as ce
from analysis import player_discipline as pdis
from analysis import player_shots as pshots
from analysis import value as V
from analysis.odds import normalize_player
from core import confirm, mixing, quality
from core.selection import CANDIDATE, RANK, classify, limit_candidates, utc_text

CONFIG = Path(__file__).resolve().parents[1] / "config" / "sports" / "football.toml"
MINOR_TIER = 4


@lru_cache(maxsize=1)
def football_cfg() -> SimpleNamespace:
    with open(CONFIG, "rb") as fh:
        return SimpleNamespace(key="football", label="Fútbol", raw=tomllib.load(fh))


def simple_weights(sample: pd.DataFrame, weights: pd.DataFrame) -> pd.DataFrame:
    """Pesos del «promedio simple»: 1 para cada partido oficial (0 amistosos y competiciones menores); en conteos
    se respeta el 0 de los partidos sin estadísticas. Sin recencia, sede ni atenuación de atípicos."""
    tier = pd.to_numeric(sample.get("competition_tier", pd.Series(np.nan, index=sample.index)), errors="coerce")
    official = (tier != MINOR_TIER).to_numpy(dtype=float)
    out = pd.DataFrame(index=weights.index)
    for col in weights.columns:
        base = pd.to_numeric(weights[col], errors="coerce").fillna(0).to_numpy(dtype=float)
        keep_zero = col != "w" and col not in ("w_goals", "w_xg")      # conteos: sin estadísticas sigue en 0
        out[col] = official * (np.where(base > 0, 1.0, 0.0) if keep_zero else 1.0)
    return out


PLAYER_STAT = {"sot": ("shots_on_target",), "goal": ("goals",), "shots": ("total_shots",),
               "fouls": ("fouls_committed",), "card": ("yellow_cards", "red_cards")}
PLAYER_OBS_GAMES = 10


def player_observed(players_raw: Optional[pd.DataFrame], keys, home_id: int) -> Dict[str, dict]:
    """Por prop `player.<tipo>.<nombre>.<n>`: en sus últimos 10 partidos con minutos y con ese dato, cuántas veces
    llegó a n (total) y cuántas en la sede de hoy (su equipo local → partidos de local)."""
    out: Dict[str, dict] = {}
    if players_raw is None or players_raw.empty or "player_name" not in players_raw.columns:
        return out
    raw = players_raw.copy()
    raw["_norm"] = raw["player_name"].astype(str).map(normalize_player)
    raw["_min"] = pd.to_numeric(raw.get("minutes_played"), errors="coerce").fillna(0)
    raw = raw[raw["_min"] > 0].sort_values("match_date")
    for key in dict.fromkeys(str(k) for k in keys):
        parts = key.split(".")
        if len(parts) < 4 or parts[0] != "player" or parts[1] not in PLAYER_STAT:
            continue
        kind, norm, n = parts[1], ".".join(parts[2:-1]), parts[-1]
        g = raw[raw["_norm"] == norm]
        cols = [c for c in PLAYER_STAT[kind] if c in g.columns]
        if g.empty or not cols:
            continue
        val = g[cols].apply(pd.to_numeric, errors="coerce").sum(axis=1, min_count=len(cols))
        g, val = g[val.notna()].tail(PLAYER_OBS_GAMES), val[val.notna()].tail(PLAYER_OBS_GAMES)
        if g.empty:                                  # sin el dato no hay historial: no es «0 de 10»
            continue
        hit = val >= float(n)
        today_home = int(pd.to_numeric(g["team_id"], errors="coerce").iloc[-1]) == int(home_id)
        venue = pd.to_numeric(g.get("is_home"), errors="coerce") == (1 if today_home else 0)
        p_simple = float(poisson.sf(float(n) - 1, max(float(val.mean()), 1e-9)))   # promedio simple por partido
        out[key] = dict(obs_total=float(hit.mean()), n_total=int(len(g)),
                        obs_venue=float(hit[venue].mean()) if venue.any() else None, n_venue=int(venue.sum()),
                        p_simple=p_simple)
    return out


def _over_opinions(value: pd.DataFrame, home: str, away: str, limit: float) -> set:
    """Opiniones del lado que el modelo sobreestima (ganador o total) frente al mercado sin margen."""
    out = set()
    probs = value.drop_duplicates("market_key").set_index("market_key")
    gap = lambda k: (float(probs.loc[k, "prob"]) - float(probs.loc[k, "fair_market"])  # noqa: E731
                     if k in probs.index and pd.notna(probs.loc[k, "fair_market"]) else None)
    cands = [(g, k) for k in ("ft.1x2.1", "ft.1x2.2") if (g := gap(k)) is not None and abs(g) > limit]
    if cands:
        g, k = max(cands, key=lambda c: abs(c[0]))
        team_is_home = k == "ft.1x2.1"
        favoured_home = team_is_home if g > 0 else not team_is_home
        out.add(f"A favor de {home if favoured_home else away}")
    t = gap("ft.ou.2.5.over")
    if t is not None and abs(t) > limit:
        out.add("Más goles" if t > 0 else "Menos goles")
    return out


IDEA_COUNTS = ("shots", "sot", "corners")


def ideas_of(market_key: str, home: str, away: str) -> List[str]:
    """MISMA IDEA (19/12): goles, remates, tiros a puerta y córners de un equipo en una dirección son una sola idea
    («más ataque de X» / «menos ataque de X»), en cualquier mitad. Los córners de un equipo también expresan la idea
    contraria del rival (más córners de A = menos ataque de B). Mercados sin equipo o de otra cosa: sin idea."""
    parts = str(market_key).split(".")
    if len(parts) < 3 or parts[-1] not in ("over", "under"):
        return []
    more = parts[-1] == "over"
    team = None
    if parts[0] in ("ft", "ht", "2h") and parts[1] in ("home_totals", "away_totals"):
        team, base = parts[1].split("_")[0], "goals"
    elif parts[0] == "count":
        fam = parts[1]
        for suffix in ("_ht", "_2h"):
            if fam.endswith(suffix):
                fam = fam[: -len(suffix)]
        base, _, side = fam.partition("_")
        if base in IDEA_COUNTS and side in ("home", "away"):
            team = side
    if team is None:
        return []
    name, rival = (home, away) if team == "home" else (away, home)
    out = [f"{'más' if more else 'menos'} ataque de {name}"]
    if base == "corners":
        out.append(f"{'menos' if more else 'más'} ataque de {rival}")
    return out


def _player_info(players: Optional[pd.DataFrame]) -> Dict[str, dict]:
    if players is None or players.empty or "player_name" not in players.columns:
        return {}
    return {normalize_player(str(r["player_name"])): r for r in players.to_dict("records")}


def _opta(x) -> Optional[bool]:
    """Resuelto con Opta según el texto de Kambi: True / False; None si no se sabe (cuotas guardadas sin el texto)."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    return bool(x)


def _calc(tag: str, name: str, why: Optional[str]) -> dict:
    return dict(calc=tag, calc_name=name, calc_why=why)


def _half_split() -> tuple:
    """(qué cálculo, por qué) de los goles por mitad, según el reparto que usa hoy `analysis.models` (HALF_SPLIT)."""
    from analysis import models as m

    if m.HALF_SPLIT == "match":
        share = m.first_half_goal_share()
        return (f"los goles esperados del partido por la parte típica de cada mitad (1T {share * 100:.0f} %, 2T "
                f"{(1 - share) * 100:.0f} %), la misma para los dos equipos",
                "entre equipos esa parte no se distingue del azar")
    if m.HALF_SPLIT == "team":
        return ("los goles esperados del partido repartidos con la parte de cada mitad de cada equipo, acercada a la típica",
                "no hay xG por mitad")
    return "los goles esperados del partido repartidos por mitad según los goles de cada mitad", "no hay xG por mitad"


def _match_split() -> tuple:
    """(qué cálculo, por qué) de los goles por mitad cuando salen del marcador del partido completo (futbol-v10)."""
    from analysis import models as m

    share = m.first_half_goal_share()
    return (f"el marcador del partido completo repartido gol a gol entre las dos mitades (cada gol cae en el 1T con probabilidad "
            f"{share * 100:.0f} %, la misma para los dos equipos)",
            "así 1T y 2T suman siempre lo que dice el partido completo")


JOINT_COUNTS = ("regresión+simulación",
                "regresión con los partidos de los dos equipos; el total, «quién tiene más» y las mitades se leen de 20.000 partidos "
                "simulados con los dos equipos ligados como se midió",
                "partido de liga con datos suficientes; así el total no contradice a los dos equipos")


def calculation(key: str, aux: dict, player: Optional[dict] = None) -> dict:
    """«Modelo usado y por qué» de una fila, con lo que el análisis ya sabe: `calc` (nombre corto para la tabla),
    `calc_name` (qué cálculo es) y `calc_why` (por qué fue ese y no otro). No calcula nada."""
    parts = str(key).split(".")
    if parts[0] == "player":
        basis = str((player or {}).get("minutes_basis") or "").strip()
        kind = parts[1] if len(parts) > 1 else ""
        own = pdis.calculation(kind, player or {}) or pshots.calculation(kind, player or {})      # tarjeta y remates: modelo propio
        if own is not None:
            return _calc(*own)
        return _calc("jugador", "tasa del jugador por 90 minutos × sus minutos esperados hoy",
                     f"minutos: {basis}" if basis else "único cálculo de jugadores")
    if parts[0] == "count" and len(parts) > 1:
        fam = parts[1]
        period = "ht" if fam.endswith("_ht") else "2h" if fam.endswith("_2h") else "ft"
        base = fam.split("_")[0]
        if base == "red":
            return _calc("expulsión", "parte de los últimos partidos de los dos equipos con alguna roja", "único cálculo de expulsión")
        block = ((aux.get("counts") or {}).get(period) or {}).get(base) or {}
        source = block.get("source")
        if source == "regresión":
            scope = (fam.split("_") + [""])[1]                               # total, home, away o 1x2 («quién tiene más»)
            if ("most" if scope == "1x2" else scope) in (block.get("joint") or ()):
                return _calc(*JOINT_COUNTS)                                  # esa fila se leyó de la simulación conjunta
            return _calc("regresión", "regresión con los partidos de los dos equipos", "partido de liga con datos suficientes")
        if source == "promedio":
            name = "promedio ponderado de lo que hace un equipo y lo que recibe el otro"
            if base not in ce.FAMILIES:
                return _calc("promedio", name, "único cálculo de faltas y tarjetas")
            engine = aux.get("count_engine")
            why = (engine.skipped.get(base) if engine is not None else None) or "el cálculo nuevo no se pidió en este análisis"
            return _calc("promedio (respaldo)", name, f"no se usó la regresión: {why}")
        return _calc("conteos", "conteo esperado con los últimos partidos de los dos equipos", None)
    split = aux.get("halves") == "partido"                                   # futbol-v10: las mitades salen del marcador del partido
    if parts[0] in ("ht", "2h"):
        if split:
            return _calc("reparto 1T" if parts[0] == "ht" else "reparto 2T", *_match_split())
        return _calc("goles 1T" if parts[0] == "ht" else "goles 2T", *_half_split())
    if parts[0] == "htft":
        if split:
            return _calc("reparto 1T+2T", *_match_split())
        return _calc("1T+2T", "combinación de los cálculos de las dos mitades", "único cálculo de descanso/final")
    full = (aux.get("lambdas") or {}).get("ft")
    if full is None:
        return _calc("goles", "goles esperados de cada equipo con sus últimos partidos", None)
    if "xg" in full:
        return _calc("goles+xG", "goles esperados de cada equipo con sus goles y su xG recientes", "hay xG suficiente")
    return _calc("solo goles", "goles esperados de cada equipo con sus goles recientes, sin xG", "no hay xG suficiente en la muestra")


def selection_rows(result) -> List[dict]:
    """Una fila por selección con cuota y probabilidad: columnas de B3 y los filtros que falla. Cada fila dice además
    con qué se calculó y por qué, de cuándo es su cuota y cómo le ha ido a su familia de mercado (sección 10)."""
    value = getattr(result, "value", None)
    if value is None or value.empty:
        return []
    cfg = football_cfg()
    c = cfg.raw["selection"]
    aux = getattr(result, "aux", None) or {}
    simple = aux.get("simple_prob") or {}
    pobs = aux.get("player_obs") or {}
    home, away = V.team_names(value, result.home.name, result.away.name)
    over = _over_opinions(value, home, away, float(c["same_bias"]))
    pinfo = _player_info(getattr(result, "players", None))
    odds = getattr(result, "odds", None)
    times, fetched = getattr(odds, "times", None) or {}, getattr(odds, "fetched_at", None)
    weights = aux.get("weights") or {}
    out = []
    for r in value.drop_duplicates("market_key").to_dict("records"):
        key = str(r["market_key"])
        fair, odd, prob = r.get("fair_market"), r.get("odd"), r.get("prob")
        if any(x is None or not np.isfinite(float(x)) for x in (fair, odd, prob)):
            continue
        fair, odd, prob = float(fair), float(odd), float(prob)
        ps = simple.get(key, (pobs.get(key) or {}).get("p_simple"))
        ps = float(ps) if ps is not None and np.isfinite(ps) else None
        ci = (r.get("p05"), r.get("p95"))
        ci = tuple(float(x) for x in ci) if all(x is not None and np.isfinite(float(x)) for x in ci) else None
        main = any(key.startswith(p + ".") for p in c["main_families"])
        sel = dict(market_key=key, label=r.get("label"), family=r.get("family"),
                   main=main, side=None, model=prob, fair=fair, odds=odd, house=r.get("house"), p_simple=ps, ci90=ci,
                   w=r.get("w"), w_n=r.get("w_n"), w_matches=r.get("w_matches"), w_estimated=r.get("w_estimated"),
                   family_ok=r.get("family_ok"), same_bias=r.get("opinion") in over, opinion=r.get("opinion"), tier=r.get("tier"),
                   opta_settled=_opta(r.get("opta")), ideas=ideas_of(key, home, away))
        group = mixing.group("football", r.get("family"), key)
        record = weights.get(group)
        sel.update(odds_at=utc_text(times.get((r.get("house"), key), fetched)), w_family=mixing.LABELS.get(group, group),
                   w_brier_model=record.brier_model if record else None, w_brier_market=record.brier_market if record else None,
                   player=None, team=None)
        if key.startswith("player."):
            norm = key.split(".")[2] if key.count(".") >= 3 else ""
            info = pinfo.get(norm, {})
            sel.update(calculation(key, aux, info), player=info.get("player_name"), team=info.get("team_name") or None)
            ob = pobs.get(key, {})
            apps = pd.to_numeric(info.get("apps"), errors="coerce")
            sel.update(kind="player", sample=int(apps) if pd.notna(apps) else 0, starter=bool(info.get("probable_starter", False)),
                       has_history=bool(pd.notna(apps) and apps >= float(c.get("player_min_apps", 5))),
                       exp_minutes=float(info.get("expected_minutes") or 0.0),
                       obs_total=ob.get("obs_total"), n_total=ob.get("n_total", 0),
                       obs_venue=ob.get("obs_venue"), n_venue=ob.get("n_venue", 0))
        else:
            sel.update(calculation(key, aux))
            n_tot = int((r.get("obs_home_n") or 0) + (r.get("obs_away_n") or 0))
            sel.update(kind="team", sample=min(len(result.home.sample), len(result.away.sample)), obs_total=r.get("obs_rate") if n_tot else None, n_total=n_tot,
                       obs_venue=r.get("obs_venue_rate") if r.get("obs_venue_n") else None,
                       n_venue=int(r.get("obs_venue_n") or 0))
        for k in ("obs_total", "obs_venue"):
            if sel[k] is not None and not np.isfinite(float(sel[k])):
                sel[k] = None
        sel["fair_estimated"] = bool(r.get("fair_estimated"))
        res = classify(cfg, sel)
        if bool(r.get("approx")):                  # amarilla 1 / roja 2: la casa puede liquidar distinto
            sel["label"] = f"{sel['label']} (liquidación aprox.)"
            res["failed_value"] = list(res["failed_value"]) + ["liquidación aproximada"]
            if res["column"] == "CON VALOR":
                res["column"] = None if res["failed_fun"] else CANDIDATE
        if bool(r.get("fair_estimated")):          # oferta de un solo lado: mercado sin margen con margen supuesto
            sel["label"] = f"{sel['label']} (mercado estimado)"
        out.append({**sel, **res})
    out = limit_candidates(out, cfg)
    return sorted(out, key=lambda x: (RANK[x["column"]], not x["shown"], -(x["value"] if x["value"] is not None else -9)))


def quality_checks(result, start) -> quality.Checks:
    """Lo que el control común necesita saber de un partido de fútbol."""
    info, odds = getattr(result, "match_info", None) or {}, getattr(result, "odds", None)
    ok = odds is not None and getattr(odds, "status", None) == "ok"
    small, missing = [], []
    for block in (result.home, result.away):
        tier = pd.to_numeric(block.sample.get("competition_tier", pd.Series(np.nan, index=block.sample.index)), errors="coerce")
        n = int((tier != MINOR_TIER).sum())
        if n < quality.MIN_GAMES:
            small.append(f"{block.name} n={n}")
        gaps = int((pd.to_numeric(block.sample.get("stats_missing", 0), errors="coerce") == 1).sum())
        if gaps:
            missing.append(f"{block.name}: {gaps} de {len(block.sample)} partidos sin estadísticas (nulos, no cuentan)")
    return quality.Checks(start_utc=start, has_odds=ok, odds_fetched_at=odds.fetched_at if ok else None, small_samples=small,
                          missing=missing, names=list((getattr(odds, "names", None) or {}).values()), lineup=lineup_state(info),
                          providers=providers(result), odds_note=_odds_note(odds) if ok else None)


def lineup_state(info: Optional[dict]) -> Optional[str]:
    """"oficial", "probable" o None (alguna de las dos alineaciones sin publicar)."""
    sides = [(info or {}).get(s) or {} for s in ("home", "away")]
    published = [s for s in sides if s.get("starting")]
    return None if len(published) < 2 else "probable" if any(s.get("is_probable") for s in published) else "oficial"


def providers(result) -> int:
    """Proveedores de cuotas distintos: Kambi (Rushbet y BetPlay) y, si hay cuotas de contraste, bwin."""
    ref = getattr(result, "reference", None)
    return 2 if ref is not None and not ref.empty else 1


def confirm_facts(result) -> confirm.Facts:
    """Lo que hay que confirmar fuera del archivo en un partido de fútbol: alineación, dudas, bajas y cuotas guardadas."""
    info = getattr(result, "match_info", None) or {}
    blocks = [info.get(s) or {} for s in ("home", "away")]
    return confirm.Facts(
        lineup=lineup_state(info), providers=providers(result), saved_odds=bool(getattr(getattr(result, "odds", None), "saved", False)),
        doubts=[dict(team=b.get("name"), player=p.get("name")) for b in blocks for p in b.get("doubtful") or []],
        missing={str(b.get("name")): len(b.get("missing") or []) for b in blocks if b.get("missing")})


def _odds_note(odds) -> Optional[str]:
    """Aviso de calidad si alguna casa no respondió ahora: con cuotas guardadas hay que confirmarlas en la casa."""
    from analysis.odds import missing_text

    why = missing_text(odds)
    if getattr(odds, "saved", False):
        at = pd.Timestamp(odds.fetched_at).tz_convert("America/Bogota").strftime("%H:%M")
        return f"la consulta de cuotas falló ({why or 'sin respuesta'}): son las guardadas a las {at}, confírmalas en la casa"
    return f"una casa no respondió ({why})" if why else None
