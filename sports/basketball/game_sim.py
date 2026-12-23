# sports/basketball/game_sim.py
"""Simulación conjunta de un partido NBA (sección 7): el partido y sus jugadores en los mismos sorteos.

El motor de equipos (`team_engine`) sortea partidos enteros: puntos de cada equipo por cuarto y prórroga. El motor de
jugadores (`player_engine`) da los minutos esperados de cada uno, cuánto varían y su ritmo por minuto. Aquí se juntan.
En CADA uno de los sorteos:

1. Quién juega: cada jugador entra con su probabilidad habitual, ajustada para que lo esperado llene los 240 minutos.
2. Minutos: los de cada uno salen de sus escenarios; los de los titulares bajan si el margen de ese sorteo es grande. Lo que
   sobra o falta para 240 (265 con prórroga) se reparte según lo que varía cada uno.
3. Puntos: los del equipo son los del sorteo. Se parten en triples, dobles y libres según lo que suelen meter los que
   están en pista, y cada canasta va a un jugador según sus minutos × su ritmo. Suman siempre los puntos del equipo.
4. Asistencias: nunca más que canastas del equipo. Rebotes: siguen los tiros fallados por los dos equipos en ese sorteo.

Las probabilidades de un jugador se leen solo en los sorteos en que juega (si no juega, la casa anula). No baja nada de
internet ni escribe en disco. Los parámetros viven en `config/sports/nba_simulation.toml`.
"""
from __future__ import annotations

import tomllib
import zlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.special import expit, logit
from scipy.stats import norm

from sports.basketball import player_engine as pe
from sports.basketball.team_engine import TeamProjection

CONFIG = Path(__file__).resolve().parents[2] / "config" / "sports" / "nba_simulation.toml"
FULL, OVERTIME_MINUTES, MOST = 240.0, 25.0, 48.0          # minutos de equipo, los de una prórroga y el tope de un jugador
LEAST = 0.25                                              # quien entra juega al menos quince segundos


@dataclass(frozen=True)
class SimParams:
    model: str
    runs: int
    closeness: Tuple[float, ...]
    margin_sd: float
    max_play: float
    min_play: float
    min_active: int
    fga_per_possession: float
    own_miss_share: float


@lru_cache(maxsize=None)
def load_params(path: Optional[str] = None) -> SimParams:
    with open(path or CONFIG, "rb") as fh:
        c = tomllib.load(fh)
    m, r = c["minutes"], c["rebounds"]
    return SimParams(str(c["model"]), int(c["runs"]), tuple(float(x) for x in m["closeness"]), float(m["margin_sd"]),
                     float(m["max_play"]), float(m["min_play"]), int(m["min_active"]), float(r["fga_per_possession"]),
                     float(r["own_miss_share"]))


def seed_for(game_id, home_id: int, away_id: int, start_utc) -> int:
    """La semilla de un partido: su identificador o, si no lo tiene, los dos equipos y la hora."""
    if game_id:
        return int(game_id)
    return zlib.crc32(f"{int(home_id)}|{int(away_id)}|{pd.Timestamp(start_utc):%Y-%m-%d %H:%M}".encode())


@dataclass
class TeamRuns:
    """Los sorteos de un equipo: una fila por partido simulado y una columna por jugador (`ids`)."""
    ids: List[int]
    points: np.ndarray                   # con prórroga
    quarters: np.ndarray                 # 4 cuartos, sin prórroga
    active: np.ndarray
    minutes: np.ndarray
    made: Dict[str, np.ndarray]          # reb, ast, fg3m, fg2m, ftm


@dataclass
class GameSim:
    model: str
    runs: int
    seed: int
    overtime: np.ndarray
    teams: Dict[int, TeamRuns]
    players: Dict[int, pe.PlayerProjection]

    def _where(self, player_id: int) -> Optional[Tuple[TeamRuns, int]]:
        p = self.players.get(int(player_id))
        return None if p is None else (self.teams[p.team_id], self.teams[p.team_id].ids.index(int(player_id)))

    def counts(self, player_id: int, stat: str) -> Optional[np.ndarray]:
        """Lo que hace el jugador en cada sorteo en que juega. Vacío si el motor no tiene ese dato."""
        found = self._where(player_id)
        if found is None or self.players[int(player_id)].stats[stat].mean is None:
            return None
        t, j = found
        on = t.active[:, j]
        return sum(weight * t.made[piece][on, j] for piece, weight in pe.RECIPES[stat].items())

    def mean(self, player_id: int, stat: str) -> Optional[float]:
        c = self.counts(player_id, stat)
        return None if c is None or not len(c) else float(c.mean())

    def minutes(self, player_id: int) -> Optional[float]:
        found = self._where(player_id)
        if found is None:
            return None
        t, j = found
        return float(t.minutes[t.active[:, j], j].mean())

    def prob_over(self, player_id: int, stat: str, line: float) -> Optional[float]:
        """P(más de `line`) si juega. Vacío donde el motor de jugadores tampoco da probabilidad."""
        c = self.counts(player_id, stat)
        if c is None or not len(c) or self.players[int(player_id)].stats[stat].pmf is None:
            return None
        return float((c > float(line)).mean())

    def interval(self, player_id: int, stat: str) -> Optional[Tuple[int, int]]:
        c = self.counts(player_id, stat)
        return None if c is None or not len(c) else tuple(int(x) for x in np.quantile(c, (0.05, 0.95), method="inverted_cdf"))

    def sd(self, player_id: int, stat: str) -> Optional[float]:
        c = self.counts(player_id, stat)
        return None if c is None or not len(c) else float(c.std())


# ----------------------------------------------------------------------------- minutos

def play_probs(expected: np.ndarray, usual: np.ndarray, par: SimParams) -> np.ndarray:
    """Con qué frecuencia juega cada uno, movida (todas a la vez, en escala logística) para que los minutos esperados llenen
    los 240. Si ni con todos llega, se quedan en el tope: a ese equipo le faltan jugadores conocidos."""
    base = logit(np.clip(usual / np.maximum(expected, 1e-9), par.min_play, par.max_play))
    probs = lambda shift: np.clip(expit(base + shift), par.min_play, par.max_play)  # noqa: E731
    low, high = -8.0, 8.0
    for _ in range(40):
        mid = (low + high) / 2
        low, high = (mid, high) if float(probs(mid) @ expected) < FULL else (low, mid)
    return probs((low + high) / 2)


def fill_minutes(raw: np.ndarray, active: np.ndarray, spread: np.ndarray) -> np.ndarray:
    """Lleva cada fila a 240 minutos: lo que sobra o falta se reparte según lo que varía cada jugador (`spread`, varianza),
    nadie por encima de 48 ni por debajo de quince segundos."""
    m = np.where(active, np.clip(raw, LEAST, MOST), 0.0)
    for _ in range(6):
        gap = FULL - m.sum(axis=1, keepdims=True)
        w = np.where(active & np.where(gap > 0, m < MOST, m > LEAST), spread, 0.0)
        total = w.sum(axis=1, keepdims=True)
        m = np.where(active, np.clip(m + gap * w / np.maximum(total, 1e-12), LEAST, MOST), 0.0)
    gap = FULL - m.sum(axis=1, keepdims=True)                          # lo que quede, exacto, donde haya sitio
    room = np.where(gap > 0, np.where(active, MOST - m, 0.0), m)
    return m + gap * room / np.maximum(room.sum(axis=1, keepdims=True), 1e-12)


def _minutes(players: List[pe.PlayerProjection], closeness: np.ndarray, extra: np.ndarray, par: SimParams, edges,
             rng: np.random.Generator) -> Tuple[np.ndarray, np.ndarray]:
    n, k = len(closeness), len(players)
    expected = np.array([p.minutes for p in players], float)
    probs = play_probs(expected, np.array([p.minutes if p.usual is None else p.usual for p in players], float), par)
    ticket = rng.random((n, k))
    active = ticket < probs
    short = active.sum(axis=1) < min(par.min_active, k)
    if short.any():                                                    # los más cerca de entrar completan la rotación
        rank = np.argsort(np.argsort(ticket[short] - probs, axis=1), axis=1)
        active[short] |= rank < min(par.min_active, k)
    raw, spread = np.empty((n, k)), np.empty(k)
    for j, p in enumerate(players):
        rho = par.closeness[int(np.searchsorted(np.asarray(edges, float), p.minutes, side="right"))]
        u = norm.cdf(rho * closeness + np.sqrt(1.0 - rho ** 2) * rng.standard_normal(n))
        nodes = np.sort(p.minutes_nodes)
        raw[:, j] = np.interp(u * len(nodes) - 0.5, np.arange(len(nodes)), nodes)
        spread[j] = float(nodes.var()) + 1e-6
    return fill_minutes(raw, active, spread) * (1.0 + extra[:, None]), active


# ----------------------------------------------------------------------------- canastas, asistencias y rebotes

def _split(total: np.ndarray, weights: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Reparte `total` (uno por sorteo) entre los jugadores según `weights`; siempre suma `total`."""
    out, left = np.zeros(weights.shape, int), np.asarray(total, int).copy()
    rest = np.cumsum(weights[:, ::-1], axis=1)[:, ::-1]                 # peso de cada uno y de los que faltan
    for j in range(weights.shape[1]):
        share = np.divide(weights[:, j], rest[:, j], out=np.zeros(len(left)), where=rest[:, j] > 0)
        out[:, j] = rng.binomial(left, np.clip(share, 0.0, 1.0))
        left -= out[:, j]
    return out


def _baskets(points: np.ndarray, rates: Mapping[str, np.ndarray], rng: np.random.Generator) -> Dict[str, np.ndarray]:
    """Triples, dobles y libres del equipo que suman `points` en cada sorteo. `rates`: lo que esperan entre todos los que
    juegan. Lo que el equipo se aparta de lo esperado va sobre todo a lo que más varía en puntos (los triples)."""
    worth = np.array([3.0, 2.0, 1.0])
    base = np.column_stack([rates[p] for p in ("fg3m", "fg2m", "ftm")])
    base = np.maximum(base * points.mean() / (base @ worth).mean(), 1e-6)
    noise = rng.standard_normal(base.shape) * np.sqrt(base)
    gap = points - (base + noise) @ worth
    x = base + noise + gap[:, None] * worth * base / (base @ worth ** 2)[:, None]
    threes = np.clip(np.rint(x[:, 0]), 0, points // 3)
    twos = np.clip(np.rint((points - 3 * threes - x[:, 2]) / 2.0), 0, (points - 3 * threes) // 2)
    return {"fg3m": threes.astype(int), "fg2m": twos.astype(int), "ftm": (points - 3 * threes - 2 * twos).astype(int)}


def simulate(team: TeamProjection, players: List[pe.PlayerProjection], seed: int, runs: Optional[int] = None,
             par: Optional[SimParams] = None, engine: Optional[pe.PlayerParams] = None) -> Optional[GameSim]:
    """`runs` partidos enteros de `team` con los jugadores de `players`. None si el motor de equipos no da el partido o a
    algún equipo le faltan jugadores."""
    par, engine = par or load_params(), engine or pe.load_params()
    n = int(runs or par.runs)
    squads = {int(t): [p for p in players if p.team_id == int(t) and p.minutes > 0] for t in (team.home_id, team.away_id)}
    if not team.ok or any(len(s) < par.min_active for s in squads.values()):
        return None
    game = team.draw(n, seed)
    rng = np.random.default_rng([int(seed), 7])
    overtime = game["overtime"]
    extra = overtime * OVERTIME_MINUTES / FULL
    margin = np.abs(game["home_quarters"].sum(axis=1) - game["away_quarters"].sum(axis=1))
    closeness = norm.ppf(np.clip(2.0 * norm.sf(margin / par.margin_sd), 1e-6, 1 - 1e-6))      # apretado alto, paliza bajo
    sides = {int(team.home_id): ("home_final", "home_quarters"), int(team.away_id): ("away_final", "away_quarters")}
    out: Dict[int, TeamRuns] = {}
    fallback = engine.priors["all"]
    prior = {"reb": fallback["reb"], "ast": fallback["ast"], "fg3m": fallback["fg3a"] * fallback["fg3_pct"],
             "fg2m": fallback["fg2m"], "ftm": fallback["ftm"]}          # pieza sin dato: solo para que el equipo sume
    wanted, field_goals = {}, {}
    for tid, squad in squads.items():
        minutes, active = _minutes(squad, closeness, extra, par, engine.edges, rng)
        load = {piece: minutes * np.array([p.rates.get(piece, prior[piece]) for p in squad]) for piece in pe.PIECES}
        points = game[sides[tid][0]].astype(int)
        baskets = _baskets(points, {p: load[p].sum(axis=1) for p in ("fg3m", "fg2m", "ftm")}, rng)
        made = {piece: _split(total, load[piece], rng) for piece, total in baskets.items()}
        goals = baskets["fg3m"] + baskets["fg2m"]
        assists = load["ast"].sum(axis=1)
        share = np.clip(assists / np.maximum(goals.mean() * (1.0 + extra) / (1.0 + extra.mean()), 1.0), 0.0, 0.97)
        made["ast"] = _split(rng.binomial(goals, share), load["ast"], rng)
        wanted[tid], field_goals[tid] = load["reb"], goals
        out[tid] = TeamRuns([p.player_id for p in squad], points, game[sides[tid][1]], active, minutes, made)
    shots = game["possessions"] * par.fga_per_possession * (1.0 + extra)
    for tid, other in ((team.home_id, team.away_id), (team.away_id, team.home_id)):
        own, rival = (np.maximum(shots - field_goals[int(t)], 15.0) for t in (tid, other))
        missed = (par.own_miss_share * own + (1.0 - par.own_miss_share) * rival) / (1.0 + extra)
        out[int(tid)].made["reb"] = rng.poisson(wanted[int(tid)] * (missed / missed.mean())[:, None])
    return GameSim(par.model, n, int(seed), overtime, out, {p.player_id: p for s in squads.values() for p in s})
