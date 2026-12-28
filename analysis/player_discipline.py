# analysis/player_discipline.py
"""Faltas cometidas, faltas recibidas y tarjeta de cada jugador, con sus últimos partidos.

Tres ideas, medidas con `tools/discipline_check.py` en partidos ya jugados, cada uno calculado solo con lo anterior a su día:
- La tasa del jugador por 90 minutos se acerca a la de su posición tanto más cuanto menos ha jugado (`prior_strength`: cuántos
  partidos completos pesa la posición). Una entrada de suplente cuenta sus minutos más unos fijos (`substitute_minutes`):
  el que entra juega el final del partido, descuento incluido, que es donde más faltas y tarjetas hay.
- El partido de hoy mueve la tasa: lo que se espera de su equipo hoy (rival y árbitro incluidos, de
  `analysis.discipline_engine`) contra lo que su equipo viene haciendo.
- Los minutos de hoy no se saben: se usan los que jugó en ese papel (titular o suplente) mezclados con los típicos de su
  posición, y la probabilidad es el promedio sobre todos esos casos, no la del promedio de minutos.
La tarjeta sale de un riesgo por 90 minutos: el de su posición, movido por sus faltas, por sus tarjetas y por las amarillas
que se esperan de su equipo hoy.

Aquí no hay mínimo de partidos: a quién se le da probabilidad lo decide `analysis.players.gets_probability`, el mismo sitio
de las demás probabilidades de jugador. Con pocos partidos jugados el número se acerca al de su posición. Un dato nulo no es
0: ese partido no entra en la tasa de esa estadística. Los parámetros están en `[players]` de
`config/sports/football_discipline.toml`.
Todas las probabilidades son «si juega» en el papel indicado (titular, suplente, o mezcla si no hay alineación).

RESULTADO (2026-12-23, segunda ronda; filas que el análisis publica, de jugadores que jugaron). Con los partidos de antes del
28 de noviembre, que sirvieron para elegir (347 filas, 31 partidos), la tarjeta empata con la fórmula anterior en Brier (0,1127 a
0,1111) y la mejora en pérdida logarítmica. En los de después (2.113 filas, 110 partidos; ya se leyeron varias veces y no valen
como veredicto): tarjeta 0,1152 a 0,1113 [-0,0055; -0,0023], de lo que un tercio lo daría también un freno más fuerte en la
fórmula anterior; 1 o más faltas recibidas 0,2156 a 0,2107 [-0,0078; -0,0020] contra la fórmula anterior aplicada a esa
estadística, y 2 o más empata. Las faltas cometidas de este módulo empatan con las de producción: se calculan y no se muestran.
Conectado al análisis en `analysis.pipeline._player_discipline`.
Informe: docs/superpowers/reports/2026-12-23-futbol-faltas-tarjetas-medicion.md
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.stats import nbinom, poisson

from analysis import discipline_engine
from analysis import players as plr
from analysis.players import position_label

STATS = ("fouls", "fouled", "card")
PREFIX = {"fouls": "foul", "fouled": "fouled"}                                    # columnas p_foul_1, p_fouled_1…
CONTEXT = {"fouls": ("fouls_today", "fouls_usual"), "fouled": ("fouls_drawn_today", "fouls_drawn_usual")}
ROLES = {True: "titular", False: "suplente", None: "sin alineación"}
PMF_SUPPORT = 15
TABLE_COLUMNS = ["player_id", "team_id", "position", "role", "played", "starts", "expected_minutes", "foul_rate_p90", "fouls_mean",
                 "p_foul_1", "p_foul_2", "fouled_rate_p90", "fouled_mean", "p_fouled_1", "p_fouled_2", "card_risk_p90", "p_card",
                 "foul_ratio", "card_ratio", "team_cards_ratio", "card_model", "fouled_model", "model",
                 "p_card_lo", "p_card_hi", "p_fouled_1_lo", "p_fouled_1_hi", "p_fouled_2_lo", "p_fouled_2_hi", "card_match_factor"]
# Lo que `for_match` pone en la tabla de jugadores del análisis: (columna allí, columna de `TABLE_COLUMNS`)
ANALYSIS_COLUMNS = (("p_card", "p_card"), ("p_card_lo", "p_card_lo"), ("p_card_hi", "p_card_hi"),
                    ("p_fouled_1", "p_fouled_1"), ("p_fouled_1_lo", "p_fouled_1_lo"), ("p_fouled_1_hi", "p_fouled_1_hi"),
                    ("p_fouled_2", "p_fouled_2"), ("p_fouled_2_lo", "p_fouled_2_lo"), ("p_fouled_2_hi", "p_fouled_2_hi"),
                    ("fouled_rate_p90", "fouled_rate_p90"), ("discipline_played", "played"), ("card_match_factor", "card_match_factor"),
                    ("card_model", "card_model"), ("fouled_model", "fouled_model"))
MATCH_MODEL, PLAYER_MODEL, NO_POSITION = "jugador + partido", "jugador", " (sin posición)"
# Los tres papeles de «Escenarios por jugador» (`analysis.player_scenarios.BASES`): la fila trae `p_card_<clave>` de cada uno
SCENARIO_ROLES = (("starter", True), ("sub", False), ("history", None))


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
    typical: dict = field(default_factory=dict)                        # mixes: (equipo, jugador) -> estadística -> (pesos, medias)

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


def _exposure(minutes: np.ndarray, substitute: np.ndarray, stat_cfg: dict) -> np.ndarray:
    """Partidos completos «de titular» que vale cada tramo jugado. El de un suplente cuenta sus minutos más unos fijos
    (`substitute_minutes`: el reloj no le cuenta el descuento del final, que es donde más pasa)."""
    return (minutes + np.where(substitute, float(stat_cfg["substitute_minutes"]), 0.0)) / 90.0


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
        plain, rate, support, moved = {}, {}, {}, {stat: False for stat in STATS}
        for stat in STATS:
            s, y = c[stat], g[stat].to_numpy(float)
            ok = np.isfinite(y)
            events = float(w[ok] @ y[ok])
            exposure = float(w[ok] @ _exposure(minutes[ok], ~started[ok], s))
            prior, strength = float(s["rate"][pos]), float(s["prior_strength"])
            plain[stat], support[stat] = (events + strength * prior) / (exposure + strength), exposure + strength
            rate[stat] = plain[stat]
            if stat in CONTEXT:                                     # nivel de su equipo y lo que cambia el partido de hoy
                level = _ratio(ctx, CONTEXT[stat][1], float(c["typical_team_fouls"]), clip)
                move = _ratio(ctx, *CONTEXT[stat], clip)
                if level is not None and move is not None:
                    rate[stat] = (events + strength * prior * level) / (exposure + strength) * move
                    moved[stat] = True
        card = c["card"]
        foul_ratio, card_ratio = plain["fouls"] / float(c["fouls"]["rate"][pos]), plain["card"] / float(card["rate"][pos])
        team_ratio = _ratio(ctx, "yellow_today", float(c["typical_team_yellow"]), (1e-3, 1e3))
        moved["card"], team_ratio = team_ratio is not None, team_ratio or 1.0
        rate["card"] = float(np.exp(card["base"][pos]) * foul_ratio ** card["foul_power"] * card_ratio ** card["card_power"]
                             * team_ratio ** card["team_power"])
        weights, mins, sub, start_share = _scenarios(g, pos, role, c)
        means = {stat: rate[stat] * _exposure(mins, sub, c[stat]) for stat in STATS}
        played = int(len(g))
        row = {"player_id": player, "team_id": team, "position": label, "role": ROLES[role], "played": played,
               "starts": int(started.sum()), "expected_minutes": float(weights @ mins),
               "foul_rate_p90": rate["fouls"], "fouls_mean": float(weights @ means["fouls"]),
               "fouled_rate_p90": rate["fouled"], "fouled_mean": float(weights @ means["fouled"]), "card_risk_p90": rate["card"],
               "foul_ratio": foul_ratio, "card_ratio": card_ratio, "team_cards_ratio": team_ratio,
               "card_match_factor": float(team_ratio ** card["team_power"])}     # lo que el partido de hoy multiplica su riesgo
        for stat, name in PREFIX.items():
            for k in (1, 2):
                row[f"p_{name}_{k}"] = float(weights @ _tail(means[stat], k, float(c[stat].get("shape", 0.0))))
        row["p_card"] = float(weights @ _tail(means["card"], 1, 0.0))
        # Banda del 90 %: lo segura que es su propia tasa, por los partidos que la sostienen (los que pesa su posición incluidos)
        shape = float(c["fouled"].get("shape", 0.0))
        for side, edge in zip(("lo", "hi"), plr._rate_interval(rate["fouled"], support["fouled"])):
            for k in (1, 2):
                row[f"p_fouled_{k}_{side}"] = float(weights @ _tail(means["fouled"] * edge / rate["fouled"], k, shape))
        for side, edge in zip(("lo", "hi"), plr._rate_interval(plain["card"], support["card"])):
            row[f"p_card_{side}"] = float(weights @ _tail(means["card"] * (edge / plain["card"]) ** card["card_power"], 1, 0.0))
        mixes[(team, player)] = {stat: (weights, means[stat]) for stat in STATS}
        unknown = "" if label in c["fouls"]["rate"] else NO_POSITION           # sin posición: el promedio de todos, y se dice
        row["card_model"] = (MATCH_MODEL if moved["card"] else PLAYER_MODEL) + unknown
        row["fouled_model"] = (MATCH_MODEL if moved["fouled"] else PLAYER_MODEL) + unknown
        names = {"fouls": "faltas", "fouled": "recibidas", "card": "tarjeta"}
        today_text = ("ajustada a lo que se espera de su equipo hoy (" + ", ".join(names[k] for k in STATS if moved[k]) + ")"
                      if any(moved.values()) else "sin ajuste por el partido de hoy (falta el cálculo del equipo)")
        role_text = ROLES[role] if role is not None else f"sin alineación: mezcla de titular ({start_share:.0%}) y suplente"
        towards = f"la de su posición ({label})" if not unknown else "el promedio de todos los jugadores (posición desconocida)"
        head = f"Tasa propia de {played} partidos acercada a {towards}" if played else f"Sin partidos jugados en la muestra: vale {towards}"
        row["model"] = f"{head}, {today_text}; {role_text}"
        rows.append(row)
    return PlayerDiscipline(table=pd.DataFrame(rows, columns=TABLE_COLUMNS), mixes=mixes, typical=c)


MODEL_COLUMN = "Modelo de tarjeta y recibidas (partidos con minutos)"
MODEL_LEGEND = ("P(tarjeta) y faltas recibidas salen del modelo de jugadores, medido en partidos ya jugados: la tasa propia del "
                "jugador, acercada a la de su posición tanto más cuantos menos partidos con minutos tiene (el número entre "
                "paréntesis de la columna Modelo), y movida por lo que se espera de su equipo hoy, rival y árbitro incluidos: "
                "«jugador + partido». Sin el cálculo del equipo queda «jugador» (el siguiente más simple, sin el ajuste de hoy); "
                "«(sin posición)» = se acerca al promedio de todos los jugadores; «fórmula anterior» = este modelo no se aplicó. "
                "Para un suplente la tarjeta, las faltas recibidas, los remates y los tiros a puerta son «si entra» al partido; gol y "
                "faltas cometidas usan los minutos esperados, que en un suplente ya cuentan que puede no entrar. Las faltas recibidas no tienen mercado en la casa: "
                "son informativas. Las faltas cometidas siguen con la fórmula de siempre: en partidos ya jugados, P(≥1 falta) de "
                "70 % o más ha salido unos 5 puntos alta (dijo 77 %, pasó 72 %, 419 casos).")


# El resumen para la IA tiene un tope de tamaño y cada byte de la tabla de jugadores le quita filas: allí, todo en corto
MD_COLUMNS = ("Recibe ≥1/≥2 faltas (%)", "Modelo tarjeta/recibidas")
MD_LEGEND = ("P(tarjeta) y «Recibe faltas» salen del modelo de jugadores (su tasa, acercada a la de su posición). Modelo: J+P = movida "
             "además por lo que se espera de su equipo hoy; J = sin eso; s/p = sin posición conocida; ant. = fórmula anterior; el "
             "número = sus partidos con minutos. En suplentes, estas, remates y tiros a puerta son «si entra»; gol y falta ya cuentan que puede no entrar. "
             "Faltas recibidas: sin mercado en la casa. P(≥1 falta) de 70 % o más ha salido unos 5 puntos alta (dijo 77 %, pasó "
             "72 %, 419 casos).")


def _getter(row):
    return row.get if isinstance(row, dict) else (lambda key: getattr(row, key, None))


def _model(row, short: bool) -> str:
    get = _getter(row)
    card, fouled, played = get("card_model"), get("fouled_model"), pd.to_numeric(get("discipline_played"), errors="coerce")
    if not isinstance(card, str):
        old = pd.notna(pd.to_numeric(get("p_card"), errors="coerce"))
        return ("ant." if short else "fórmula anterior") if old else "—"
    if not short:
        n = f" ({int(played)})" if pd.notna(played) else ""
        return f"{card}{n}" if card == fouled else f"tarjeta: {card}; recibidas: {fouled}{n}"
    code = lambda m: str(m).replace(MATCH_MODEL, "J+P").replace(PLAYER_MODEL, "J").replace(NO_POSITION, " s/p")  # noqa: E731
    n = f" {int(played)}" if pd.notna(played) else ""
    return f"{code(card)}{n}" if card == fouled else f"tarjeta {code(card)}; recibidas {code(fouled)}{n}"


def model_text(row) -> str:
    """Modelo usado en la tarjeta y en las faltas recibidas de una fila de la tabla del análisis, con los partidos con minutos
    que lo sostienen. «fórmula anterior» si este modelo no se aplicó y la fila tiene número; «—» si no lo tiene."""
    return _model(row, short=False)


def model_code(row) -> str:
    """Lo mismo que `model_text`, en corto: «J+P 16», «J 16», «J+P s/p 16», «ant.» (se explica en `MD_LEGEND`)."""
    return _model(row, short=True)


def fouled_text(row) -> str:
    """«45/12»: probabilidad, en %, de recibir 1 o más y 2 o más faltas; «—» si la fila no tiene número."""
    get = _getter(row)
    p1, p2 = (pd.to_numeric(get(f"p_fouled_{k}"), errors="coerce") for k in (1, 2))
    return f"{p1 * 100:.0f}/{p2 * 100:.0f}" if pd.notna(p1) and pd.notna(p2) else "—"


def for_match(players: pd.DataFrame, players_raw: Optional[pd.DataFrame], context: Optional[Dict[int, dict]] = None,
              settings: Optional[dict] = None) -> pd.DataFrame:
    """La tabla de jugadores del análisis (`players.player_rates`) con la tarjeta y las faltas recibidas de este modelo.

    Las filas son las mismas y reciben número las mismas que ya lo tenían (`players.gets_probability`): por este cálculo no
    aparece ni desaparece nadie. `p_card` y su banda pasan a ser las de este modelo; la fórmula anterior queda en
    `p_card_simple`. Se añaden `p_fouled_1`, `p_fouled_2` con su banda, `fouled_rate_p90`, el modelo usado en cada una
    (`card_model`, `fouled_model`) y los partidos con minutos que lo sostienen (`discipline_played`). Las faltas cometidas no
    se tocan. Papel de hoy: si su equipo tiene alineación, titular o suplente («si entra»); si no, mezcla de los dos.
    La tarjeta va además en los tres papeles (`p_card_starter`, `p_card_sub`, `p_card_history`), para «Escenarios por jugador».
    `players_raw`: las filas de `loaders.load_players` de la muestra; `context`: `DisciplineEngine.player_context()`."""
    out = players.copy()
    out["p_card_simple"] = out["p_card"] if "p_card" in out.columns else np.nan
    for name, _ in ANALYSIS_COLUMNS:
        if name not in out.columns:
            out[name] = None if name.endswith("_model") else np.nan
    for key, _ in SCENARIO_ROLES:
        out[f"p_card_{key}"] = np.nan
    if out.empty:
        return out
    eligible = np.array([plr.gets_probability(a, m) for a, m in zip(out["apps"], out["expected_minutes"])], bool)
    if not eligible.any():
        return out
    who = out[eligible]
    with_lineup = set(out.loc[out["probable_starter"].astype(bool), "team_id"].astype(int))
    roles, n = [role for _, role in SCENARIO_ROLES], len(who)
    today = pd.DataFrame({"player_id": np.tile(who["player_id"].astype(int).to_numpy(), len(roles)),
                          "team_id": np.tile(who["team_id"].astype(int).to_numpy(), len(roles)),
                          "starter": [role for role in roles for _ in range(n)]})
    every = build(players_raw, today, context, settings).table         # `build` devuelve las filas en el orden pedido: n por papel
    mine = [bool(s) if int(t) in with_lineup else None for s, t in zip(who["probable_starter"], who["team_id"])]
    table = every.iloc[[roles.index(role) * n + i for i, role in enumerate(mine)]]
    for name, source in ANALYSIS_COLUMNS:
        out[name] = out[name].astype(object) if name.endswith("_model") else out[name].astype(float)
        out.loc[eligible, name] = table[source].to_numpy()
    for i, (key, _) in enumerate(SCENARIO_ROLES):
        out.loc[eligible, f"p_card_{key}"] = every["p_card"].to_numpy()[i * n:(i + 1) * n]
    return out


CALC_COLUMN = {"card": "card_model"}                                   # tipo de mercado de jugador -> columna con su modelo


def calculation(kind: str, row: dict) -> Optional[Tuple[str, str, str]]:
    """Para la columna «Cálculo» de las selecciones: (nombre corto, qué cálculo es, por qué ese) del mercado de jugador `kind`
    («card») si su número lo puso este modelo; None si no (otro mercado, o la fila quedó con la fórmula anterior)."""
    model = row.get(CALC_COLUMN[kind]) if kind in CALC_COLUMN else None
    if not isinstance(model, str):
        return None
    with_match = model.startswith(MATCH_MODEL)
    towards = "al promedio de todos los jugadores (posición desconocida)" if model.endswith(NO_POSITION) else "a las de su posición"
    name = (f"riesgo de tarjeta del jugador con sus tarjetas y sus faltas, acercadas {towards}"
            + (", y con las tarjetas que se esperan de su equipo hoy" if with_match else ""))
    why = "hay cálculo de su equipo para hoy" if with_match else "falta el cálculo de su equipo para hoy: es el siguiente más simple"
    basis = str(row.get("minutes_basis") or "").strip()
    if basis:
        why += f"; minutos: {basis}" + (", «si entra»" if "suplente" in basis else "")
    return f"tarjeta: {model}", name, why
