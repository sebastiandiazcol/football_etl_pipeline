# analysis/player_shots.py
"""Remates y tiros a puerta de cada jugador, con los minutos como rango (futbol-v11).

La fórmula anterior (`analysis.players.player_rates`) usa un solo número de minutos esperados. Para un suplente ese número ya
descuenta que puede no entrar, pero si no entra la casa anula la apuesta: la probabilidad salía muy corta (en los partidos de
elección, 1+ remate: decía 24 % y pasaba 36 %). Aquí:
- Los minutos son los que jugó en ese papel, mezclados con los típicos de su posición, y la probabilidad es el promedio sobre
  todos esos casos: «si juega» (titular) o «si entra» (suplente). Es la misma cuenta de la tarjeta (`analysis.player_discipline`).
- La tasa de remates por 90 minutos se acerca a la de su posición, y una entrada de suplente cuenta unos minutos de más.
- A puerta = sus remates × la parte que va a puerta, acercada a la de su posición: tiene menos azar que contar solo los tiros a puerta.
- El rival y la sede mueven la tasa con el mismo ajuste de siempre (`rival_factor_shots`, `rival_factor_sot`).

RESULTADO (2026-12-28; 61 partidos posteriores a los usados para elegir, con la alineación conocida; Brier, negativo = mejor):
remates −0,0034 [−0,0056; −0,0012]; tiros a puerta −0,0009 [−0,0023; +0,0005], un empate que quita promesas infladas (los de
70 % o más decían 76 % y pasaba 59 %). Casi toda la mejora está en los suplentes; en titulares es un empate.
Parámetros en `config/sports/football_player_shots.toml`. A quién se le da número lo decide `players.gets_probability`.
"""
from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
import pandas as pd
from scipy.stats import poisson

from analysis import player_discipline as pdis
from analysis import players as plr

CONFIG = Path(__file__).resolve().parents[1] / "config" / "sports" / "football_player_shots.toml"
MODEL = "minutos como rango"
COLUMNS = {"shots": (("p_shot_1", 1), ("p_shot_2", 2), ("p_shot_3", 3)), "sot": (("p_sot_1", 1), ("p_sot_2", 2))}
PROBS = [col for outs in COLUMNS.values() for col, _ in outs]


@lru_cache(maxsize=1)
def config() -> dict:
    with open(CONFIG, "rb") as fh:
        return tomllib.load(fh)


def _history(raw: pd.DataFrame, half_life: float) -> dict:
    """(equipo, jugador) -> sus partidos jugados sin prórroga, con peso por recencia, remates y tiros a puerta."""
    h = pdis._clean(raw, half_life)
    counts = raw.reset_index(drop=True).reindex(columns=["total_shots", "shots_on_target"]).apply(pd.to_numeric, errors="coerce")
    return {k: g for k, g in h.join(counts).groupby(["team_id", "player_id"], sort=False)}


def _probs(g: pd.DataFrame, r: dict, c: dict) -> Optional[dict]:
    """Las probabilidades de un jugador en cada papel (titular, suplente, mezcla) con su banda. None sin ningún partido con dato."""
    known = g[g["total_shots"].notna() & g["shots_on_target"].notna()]
    if known.empty:
        return None
    pos = r["position"] if r["position"] in c["shots"] else "other"
    w, extra = known["w"].to_numpy(float), float(c["substitute_minutes"])
    part = (known["minutes"].to_numpy(float) + np.where(known["starter"].to_numpy(bool), 0.0, extra)) / 90.0
    shots, on_target, strength = float(w @ known["total_shots"]), float(w @ known["shots_on_target"]), float(c["prior_strength"])
    exposure = float(w @ part) + strength
    rate = (shots + strength * float(c["shots"][pos])) / exposure
    typical, pull = float(c["on_target"][pos]) / float(c["shots"][pos]), float(c["accuracy_shots"])
    accuracy = (on_target + pull * typical) / (shots + pull)
    base = {"shots": rate, "sot": rate * accuracy}
    minutes_cfg, out = pdis.config(), {}
    typical_pos = pos if pos in minutes_cfg["fouls"]["rate"] else "other"
    for key, role in pdis.SCENARIO_ROLES:
        weights, minutes, sub, _ = pdis._scenarios(g, typical_pos, role, minutes_cfg)
        share = (minutes + np.where(sub, extra, 0.0)) / 90.0
        out[key] = {}
        for kind, outs in COLUMNS.items():
            mean = base[kind] * float(r[f"rival_factor_{kind}"]) * share
            lo, hi = plr._rate_interval(base[kind], exposure)
            for col, k in outs:
                out[key][col] = float(weights @ poisson.sf(k - 1, mean))
                out[key][f"{col}_lo"] = float(weights @ poisson.sf(k - 1, mean * lo / base[kind]))
                out[key][f"{col}_hi"] = float(weights @ poisson.sf(k - 1, mean * hi / base[kind]))
    return out


def for_match(players: pd.DataFrame, players_raw: Optional[pd.DataFrame]) -> pd.DataFrame:
    """La tabla de jugadores del análisis con los remates y tiros a puerta de este modelo.

    Reciben número las mismas filas que ya lo tenían. Cada probabilidad va también por papel (`p_shot_1_starter`, `_sub`,
    `_history`), para «Escenarios por jugador». `shot_model` dice en qué filas se usó; las demás (sin ningún partido con el
    dato) conservan la fórmula anterior. Papel de hoy: si su equipo tiene alineación, titular o suplente; si no, mezcla."""
    out = players.copy()
    out["shot_model"] = pd.Series([None] * len(out), index=out.index, dtype=object)
    for key, _ in pdis.SCENARIO_ROLES:
        for col in PROBS:
            out[f"{col}_{key}"] = np.nan
    if out.empty or players_raw is None or len(players_raw) == 0:
        return out
    c = config()
    history = _history(players_raw, c["half_life"])
    with_lineup = set(out.loc[out["probable_starter"].astype(bool), "team_id"].astype(int))
    for i, r in zip(out.index, players.to_dict("records")):
        games = history.get((int(r["team_id"]), int(r["player_id"])))
        if games is None or not plr.gets_probability(r["apps"], r["expected_minutes"]):
            continue
        found = _probs(games, r, c)
        if found is None:
            continue
        today = ("starter" if r["probable_starter"] else "sub") if int(r["team_id"]) in with_lineup else "history"
        for col, value in found[today].items():
            out.at[i, col] = value
        for key, probs in found.items():
            for col in PROBS:
                out.at[i, f"{col}_{key}"] = probs[col]
        out.at[i, "shot_model"] = MODEL
    return out


def calculation(kind: str, row: dict) -> Optional[Tuple[str, str, str]]:
    """Para la columna «Cálculo»: (nombre corto, qué cálculo es, por qué) del mercado de jugador `kind` («shots» o «sot») si su
    número lo puso este modelo; None si no."""
    if kind not in COLUMNS or not isinstance(row.get("shot_model"), str):
        return None
    name = "remates del jugador por 90 minutos, acercados a los de su posición, en cada caso de minutos que suele jugar"
    if kind == "sot":
        name += ", × la parte de sus remates que va a puerta"
    basis = str(row.get("minutes_basis") or "").strip()
    why = f"papel de hoy: {basis}" if basis else "papel de hoy sin confirmar"
    return "remates: " + MODEL, name, why + (", «si entra»" if "suplente" in basis else "")
