# analysis/player_discipline.py
"""Faltas cometidas, faltas recibidas y tarjeta de cada jugador, con sus últimos partidos.

Tres ideas, medidas con `tools/discipline_check.py` en partidos que el cálculo no había visto:
- La tasa del jugador por 90 minutos se acerca a la de su posición tanto más cuanto menos ha jugado (`prior_strength`: cuántos
  partidos completos pesa la posición). Un minuto de suplente cuenta más que uno de titular, porque el que entra comete y
  recibe más por minuto.
- El partido de hoy mueve la tasa: lo que se espera de su equipo hoy (rival y árbitro incluidos, de
  `analysis.discipline_engine`) contra lo que su equipo viene haciendo.
- Los minutos de hoy no se saben: se usan los que jugó en ese papel (titular o suplente) mezclados con los típicos de su
  posición, y la probabilidad es el promedio sobre todos esos casos, no la del promedio de minutos.
La tarjeta sale de un riesgo por 90 minutos: el de su posición, movido por sus faltas, por sus tarjetas y por las amarillas
que se esperan de su equipo hoy.

Con menos de `min_matches` partidos jugados en la muestra no hay probabilidad. Un dato nulo no es 0: ese partido no entra en
la tasa de esa estadística. Los parámetros están en `[players]` de `config/sports/football_discipline.toml`.
Todas las probabilidades son «si juega» en el papel indicado (titular, suplente, o mezcla si no hay alineación).

RESULTADO (2026-12-23, 108 partidos no vistos, jugadores con 15 o más partidos): la tarjeta mejora a producción (Brier
0,1052 a 0,1010); las faltas cometidas empatan; las faltas recibidas no existían y mejoran al promedio de la posición. En
habituales que entran de suplentes las faltas salen altas (dice 33 %, pasó 21 %). No está conectado al análisis.
Informe: docs/superpowers/reports/2026-12-23-futbol-faltas-tarjetas-medicion.md
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.stats import nbinom, poisson

from analysis import discipline_engine
from analysis.players import position_label

STATS = ("fouls", "fouled", "card")
PREFIX = {"fouls": "foul", "fouled": "fouled"}                                    # columnas p_foul_1, p_fouled_1…
CONTEXT = {"fouls": ("fouls_today", "fouls_usual"), "fouled": ("fouls_drawn_today", "fouls_drawn_usual")}
ROLES = {True: "titular", False: "suplente", None: "sin alineación"}
PMF_SUPPORT = 15
TABLE_COLUMNS = ["player_id", "team_id", "position", "role", "played", "starts", "expected_minutes", "foul_rate_p90", "fouls_mean",
                 "p_foul_1", "p_foul_2", "fouled_rate_p90", "fouled_mean", "p_fouled_1", "p_fouled_2", "card_risk_p90", "p_card",
                 "foul_ratio", "card_ratio", "team_cards_ratio", "model"]


def config() -> dict:
    """Parámetros de jugadores (`[players]` del archivo de configuración)."""
    return discipline_engine._file()["players"]


def _tail(mean: np.ndarray, k: int, shape: float) -> np.ndarray:
    """P(k o más) con esa media: Poisson, o binomial negativa si `shape` > 0 (varianza = media + media² / shape)."""
    mean = np.asarray(mean, float)
    return poisson.sf(k - 1, mean) if shape <= 0 else nbinom.sf(k - 1, shape, shape / (shape + mean))


@dataclass(frozen=True)
class PlayerDiscipline:
    table: pd.DataFrame                                                           # una fila por jugador de hoy (`TABLE_COLUMNS`)
    mixes: Dict[Tuple[int, int], Dict[str, Tuple[np.ndarray, np.ndarray]]] = field(default_factory=dict)
    typical: dict = field(default_factory=dict)                                   # mixes: (equipo, jugador) -> estadística -> (pesos, medias)

    def _mix(self, player_id: int, stat: str, team_id: Optional[int]):
        for (team, player), by_stat in self.mixes.items():
            if player == int(player_id) and (team_id is None or team == int(team_id)):
                return by_stat[stat]
        return None

    def prob_at_least(self, player_id: int, stat: str, k: int, team_id: Optional[int] = None) -> Optional[float]:
        """P(k o más) de `stat` («fouls», «fouled» o «card»); None si el jugador no tiene probabilidad."""
        mix = self._mix(player_id, stat, team_id)
        if mix is None:
            return None
        shape = 0.0 if stat == "card" else float(self.typical[stat].get("shape", 0.0))
        return float(mix[0] @ _tail(mix[1], k, shape))

    def pmf(self, player_id: int, stat: str = "fouls", team_id: Optional[int] = None, support: int = PMF_SUPPORT) -> Optional[np.ndarray]:
        """Probabilidad de 0, 1, 2… (la última casilla junta «`support` o más»). Para la tarjeta: [sin tarjeta, con tarjeta]."""
        if self._mix(player_id, stat, team_id) is None:
            return None
        if stat == "card":
            p = self.prob_at_least(player_id, stat, 1, team_id)
            return np.array([1.0 - p, p])
        tails = np.array([self.prob_at_least(player_id, stat, k, team_id) for k in range(support + 1)])
        return np.r_[tails[:-1] - tails[1:], tails[-1]]


def _clean(history: Optional[pd.DataFrame], half_life: float) -> pd.DataFrame:
    """Partidos jugados (con minutos, sin prórroga) con lo que hace falta: peso por recencia, minutos a 90, papel y datos."""
    cols = ["team_id", "player_id", "rank", "minutes", "starter", "fouls", "fouled", "card", "position_name", "w"]
    if history is None or len(history) == 0:
        return pd.DataFrame(columns=cols)
    h = history.reset_index(drop=True)
    if "rank_recent" not in h.columns:                                  # 0 = partido más reciente del equipo, como en producción
        order = (h.groupby(["team_id", "match_id"], as_index=False)["match_date"].max()
                 .sort_values(["team_id", "match_date", "match_id"], ascending=[True, False, False]))
        order["rank_recent"] = order.groupby("team_id").cumcount()
        h = h.merge(order[["team_id", "match_id", "rank_recent"]], on=["team_id", "match_id"], how="left")
    num = lambda col, default=np.nan: pd.to_numeric(h.get(col, pd.Series(default, index=h.index)), errors="coerce")  # noqa: E731
    yellow, red = num("yellow_cards"), num("red_cards")
    out = pd.DataFrame({
        "team_id": num("team_id"), "player_id": num("player_id"), "rank": num("rank_recent").fillna(0.0),
        "minutes": num("minutes_played").clip(upper=90.0), "starter": num("is_starter").fillna(0) > 0,
        "fouls": num("fouls_committed"), "fouled": num("fouls_received"),
        "card": ((yellow.fillna(0) + red.fillna(0)) > 0).astype(float).where(yellow.notna() | red.notna()),
        "position_name": h["position_name"] if "position_name" in h.columns else None})
    out = out[(num("extra_time", 0).fillna(0) != 1) & (out["minutes"] > 0) & out["team_id"].notna() & out["player_id"].notna()]
    return out.assign(w=np.power(0.5, out["rank"].to_numpy(float) / float(half_life)))


def _scenarios(g: pd.DataFrame, pos: str, role: Optional[bool], c: dict) -> Tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Casos de minutos de hoy: (pesos que suman 1, minutos, si es de suplente, parte de titular). Los suyos en ese papel
    más los deciles típicos de su posición, que pesan `minutes_prior` partidos. Sin alineación: los dos papeles, según
    cuántas veces fue titular."""
    w, started, minutes = g["w"].to_numpy(float), g["starter"].to_numpy(bool), g["minutes"].to_numpy(float)
    start_share = float((w[started].sum() + 1.0) / (w.sum() + 2.0))
    parts = []
    for as_starter, share in (((True, start_share), (False, 1.0 - start_share)) if role is None else ((role, 1.0),)):
        own = started == as_starter
        typical = np.asarray(c["minutes"]["starter" if as_starter else "substitute"][pos], float)
        weights = np.r_[w[own], np.full(len(typical), float(c["minutes_prior"]) / len(typical))]
        parts.append((share * weights / weights.sum(), np.r_[minutes[own], typical], np.full(len(weights), not as_starter)))
    weights, minutes, sub = (np.concatenate(x) for x in zip(*parts))
    return weights, minutes, sub, (start_share if role is None else float(role))


def _ratio(ctx: dict, top: str, bottom, clip) -> Optional[float]:
    """ctx[top] / bottom (otro dato del contexto o un número), dentro del tope; None si falta algo."""
    a, b = ctx.get(top), (ctx.get(bottom) if isinstance(bottom, str) else bottom)
    if a is None or b is None or not np.isfinite(a) or not np.isfinite(b) or a <= 0 or b <= 0:
        return None
    return float(np.clip(a / b, *clip))


def build(history: Optional[pd.DataFrame], today: Optional[pd.DataFrame] = None, context: Optional[Dict[int, dict]] = None,
          settings: Optional[dict] = None) -> PlayerDiscipline:
    """Jugadores del partido de hoy.

    `history`: filas de jugador de los últimos partidos de los dos equipos, anteriores al de hoy, como las de
    `loaders.load_players` (minutos, titular, posición, faltas cometidas y recibidas, tarjetas; `rank_recent` o `match_date`).
    `today`: jugadores a calcular (`player_id`, `team_id`; `starter` True/False/None si se sabe la alineación; `position_name`
    opcional). Sin él, todos los de la muestra y sin alineación.
    `context`: lo que da `DisciplineEngine.player_context()`, por `team_id`. Si viene y no es de ningún equipo de hoy, falla
    (antes se perdía el ajuste del partido sin avisar).
    `settings` cambia parámetros sueltos de `[players]` (lo usa la herramienta de medición)."""
    c = {**config(), **(settings or {})}
    h = _clean(history, c["half_life"])
    if today is None:
        today = h[["player_id", "team_id"]].drop_duplicates().assign(starter=None)
    if context and len(today) and not {int(t) for t in today["team_id"]} & set(context):
        raise ValueError(f"El contexto no es de los equipos de hoy: trae {sorted(map(str, context))}")
    groups = {k: g.sort_values("rank") for k, g in h.groupby(["team_id", "player_id"], sort=False)}
    clip, rows, mixes = tuple(c["context_clip"]), [], {}
    for t in today.to_dict("records"):
        team, player = int(t["team_id"]), int(t["player_id"])
        g = groups.get((team, player), h.iloc[0:0])
        starter = t.get("starter")
        role = None if starter is None or pd.isna(starter) else bool(starter)
        names = [t.get("position_name")] + list(g["position_name"])
        label = position_label(next((n for n in names if isinstance(n, str) and n.strip()), None))
        pos = label if label in c["fouls"]["rate"] else "other"
        ctx = (context or {}).get(team) or {}
        w, minutes, started = g["w"].to_numpy(float), g["minutes"].to_numpy(float), g["starter"].to_numpy(bool)
        plain, rate, adjusted = {}, {}, False
        for stat in STATS:
            s, y = c[stat], g[stat].to_numpy(float)
            ok = np.isfinite(y)
            events = float(w[ok] @ y[ok])
            exposure = float(w[ok] @ (minutes[ok] / 90.0 * np.where(started[ok], 1.0, float(s["substitute"]))))
            prior, strength = float(s["rate"][pos]), float(s["prior_strength"])
            plain[stat] = (events + strength * prior) / (exposure + strength)
            rate[stat] = plain[stat]
            if stat in CONTEXT:                                     # nivel de su equipo y lo que cambia el partido de hoy
                level = _ratio(ctx, CONTEXT[stat][1], float(c["typical_team_fouls"]), clip)
                move = _ratio(ctx, *CONTEXT[stat], clip)
                if level is not None and move is not None:
                    rate[stat] = (events + strength * prior * level) / (exposure + strength) * move
                    adjusted = adjusted or stat == "fouls"
        card = c["card"]
        foul_ratio, card_ratio = plain["fouls"] / float(c["fouls"]["rate"][pos]), plain["card"] / float(card["rate"][pos])
        team_ratio = _ratio(ctx, "yellow_today", float(c["typical_team_yellow"]), (1e-3, 1e3)) or 1.0
        rate["card"] = float(np.exp(card["base"][pos]) * foul_ratio ** card["foul_power"] * card_ratio ** card["card_power"]
                             * team_ratio ** card["team_power"])
        weights, mins, sub, start_share = _scenarios(g, pos, role, c)
        means = {stat: rate[stat] * np.where(sub, float(c[stat]["substitute"]), 1.0) * mins / 90.0 for stat in STATS}
        played = int(len(g))
        row = {"player_id": player, "team_id": team, "position": label, "role": ROLES[role], "played": played,
               "starts": int(started.sum()), "expected_minutes": float(weights @ mins),
               "foul_rate_p90": rate["fouls"], "fouls_mean": float(weights @ means["fouls"]),
               "fouled_rate_p90": rate["fouled"], "fouled_mean": float(weights @ means["fouled"]), "card_risk_p90": rate["card"],
               "foul_ratio": foul_ratio, "card_ratio": card_ratio, "team_cards_ratio": team_ratio}
        if played < c["min_matches"]:
            row.update({k: float("nan") for k in ("p_foul_1", "p_foul_2", "p_fouled_1", "p_fouled_2", "p_card")})
            row["model"] = f"Sin probabilidad: {played} partidos jugados en la muestra (mínimo {c['min_matches']})"
        else:
            for stat, name in PREFIX.items():
                for k in (1, 2):
                    row[f"p_{name}_{k}"] = float(weights @ _tail(means[stat], k, float(c[stat].get("shape", 0.0))))
            row["p_card"] = float(weights @ _tail(means["card"], 1, 0.0))
            mixes[(team, player)] = {stat: (weights, means[stat]) for stat in STATS}
            today_text = ("ajustada a lo que se espera de su equipo hoy" if adjusted
                          else "sin ajuste por el partido de hoy (falta el cálculo del equipo)")
            role_text = ROLES[role] if role is not None else f"sin alineación: mezcla de titular ({start_share:.0%}) y suplente"
            row["model"] = (f"Tasa propia de {played} partidos acercada a la de su posición ({label}), {today_text}; {role_text}")
        rows.append(row)
    return PlayerDiscipline(table=pd.DataFrame(rows, columns=TABLE_COLUMNS), mixes=mixes, typical=c)
