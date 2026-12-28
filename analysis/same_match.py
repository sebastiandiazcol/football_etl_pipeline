# analysis/same_match.py
"""Combinadas de un mismo partido leídas de las vueltas de la simulación (`analysis.match_sim`), jugadores incluidos.

Las patas de un partido no son independientes: si un equipo remata mucho, sus jugadores también. Multiplicar las probabilidades
sirve solo si las patas no tienen relación. Aquí todas las patas se leen de las mismas 20.000 vueltas.

Los jugadores entran así: en cada vuelta el equipo ya tiene sus remates, tiros a puerta, goles, faltas y tarjetas. A cada jugador
de la combinada le toca una parte de los de su equipo (reparto binomial). Se midió que lo del jugador crece en la misma proporción que
lo del equipo (docs/superpowers/reports/2026-12-28-futbol-combinadas-mismo-partido.md). La tabla del reparto se ajusta para
que cada probabilidad suelta siga siendo la publicada: aquí no se cambia ninguna, solo se calcula cómo van juntas.
Solo se sortean los jugadores de la combinada, y se supone que juegan (si no juegan, la casa anula esa pata).
"""
from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.special import gammaln

from analysis import match_sim as sim
from analysis.odds import normalize_player

# tipo de la clave `player.<tipo>.<nombre>.<n>` -> (familia del equipo, columnas publicadas de 1 o más, 2 o más…)
KINDS = {"shots": ("shots", ("p_shot_1", "p_shot_2", "p_shot_3")), "sot": ("sot", ("p_sot_1", "p_sot_2")), "goal": ("goals", ("p_goal",)),
         "fouls": ("fouls", ("p_foul_1", "p_foul_2")), "card": ("cards", ("p_card",))}
ORDER = ("shots", "sot", "goal", "fouls", "card")        # los tiros a puerta salen de sus remates y el gol de sus tiros a puerta
MAX_SHARE = 0.95                                          # parte máxima de lo del equipo que se llevan los jugadores de la combinada


class Joint(NamedTuple):
    prob: float
    how: str                    # «vueltas» (todas leídas juntas) o «multiplicada» (alguna pata no está en las vueltas)


def _log_choose(top, bottom):
    return gammaln(top + 1) - gammaln(bottom + 1) - gammaln(top - bottom + 1)


def _binomial(total: np.ndarray, share: np.ndarray, top: int) -> np.ndarray:
    """Fila i: 0, 1… y «`top` o más» de `total[i]` sucesos cuando cada uno es del jugador con probabilidad `share[i]`."""
    n, k = total[:, None].astype(float), np.arange(top)[None, :]
    q = np.clip(share, 1e-12, MAX_SHARE)[:, None]
    low = np.where(k <= n, np.exp(_log_choose(n, np.minimum(k, n)) + k * np.log(q) + (n - k) * np.log1p(-q)), 0.0)
    return np.column_stack([low, np.clip(1.0 - low.sum(axis=1), 0.0, None)])


def _marked(total: np.ndarray, marked: np.ndarray, own: np.ndarray, top: int) -> np.ndarray:
    """Fila i: el equipo tiene `total[i]`, de los que `marked[i]` llevan una marca (a puerta, gol) y `own[i]` son del jugador:
    cuántos de los suyos la llevan (0, 1… y «`top` o más»), todos con la misma probabilidad."""
    n = np.maximum(total, np.maximum(marked, own)).astype(float)[:, None]
    m, x, k = marked[:, None].astype(float), own[:, None].astype(float), np.arange(top)[None, :]
    ok = (k <= x) & (k <= m) & (m - k <= n - x)
    kk, rest = np.where(ok, k, 0), np.where(ok, m - k, 0)
    low = np.where(ok, np.exp(_log_choose(x, kk) + _log_choose(n - x, rest) - _log_choose(n, m)), 0.0)
    return np.column_stack([low, np.clip(1.0 - low.sum(axis=1), 0.0, None)])


def _share(total: np.ndarray, at_least_one: float) -> float:
    """Parte del jugador con la que, repartiendo lo del equipo, sale su probabilidad publicada de 1 o más."""
    values, times = np.unique(total, return_counts=True)
    low, high = 0.0, MAX_SHARE
    for _ in range(40):
        q = (low + high) / 2
        if float(((1.0 - (1.0 - q) ** values) * times).sum() / len(total)) < at_least_one:
            low = q
        else:
            high = q
    return (low + high) / 2


class SameMatch:
    """Las vueltas de un partido con los jugadores que pida cada combinada. `players`: tabla del análisis (`result.players`)."""

    def __init__(self, runs: sim.Runs, players: Optional[pd.DataFrame], home_id: int, away_id: int):
        self.runs = runs
        self.players: Dict[str, dict] = {}
        for row in ([] if players is None else players.to_dict("records")):
            name = normalize_player(row["player_name"]) if isinstance(row.get("player_name"), str) else ""
            side = {int(home_id): sim.HOME, int(away_id): sim.AWAY}.get(int(row["team_id"]))
            if name and side is not None and bool(row.get("available", True)):
                self.players.setdefault(name, {**row, "side": side})             # el primero, como `player_market_rows`

    # -- sorteo de los jugadores
    def _target(self, name: str, kind: str) -> Optional[np.ndarray]:
        """Lo publicado del jugador: [0, 1, … «n o más»]; None si no tiene probabilidad."""
        tails = [pd.to_numeric(self.players[name].get(c), errors="coerce") for c in KINDS[kind][1]]
        if not all(np.isfinite(t) for t in tails):
            return None
        tails = np.minimum.accumulate(np.clip(np.asarray(tails, dtype=float), 0.0, 1.0))
        return np.r_[1.0 - tails[0], tails[:-1] - tails[1:], tails[-1]]

    def _team(self, kind: str, side: int) -> Optional[np.ndarray]:
        family = KINDS[kind][0]
        return self.runs._pair(family, "ft")[side] if family == "goals" or family in self.runs.counts else None

    def _draw(self, wanted: Sequence[Tuple[str, str]]) -> Dict[Tuple[str, str], np.ndarray]:
        """Lo de cada (jugador, tipo) en cada vuelta. Compañeros: el segundo se reparte lo que dejó el primero."""
        need = {name: {kind for other, kind in wanted if other == name} for name, _ in wanted}
        for kinds in need.values():                                              # del gol a sus tiros a puerta, y de ahí a sus remates
            kinds |= {"sot"} if "goal" in kinds else set()
            kinds |= {"shots"} if "sot" in kinds else set()
        out: Dict[Tuple[str, str], np.ndarray] = {}
        used = {(kind, side): (np.zeros(self.runs.n, dtype=np.int64), 0.0) for kind in ORDER for side in (sim.HOME, sim.AWAY)}
        for kind in ORDER:
            for name in sorted(need):
                side = self.players[name]["side"]
                target, team = self._target(name, kind), self._team(kind, side)
                if kind not in need[name] or target is None or team is None:
                    continue
                top = len(target) - 1
                taken, part = used[(kind, side)]
                left = np.maximum(team - taken, 0)
                before = {"sot": "shots", "goal": "sot"}.get(kind)
                own = out.get((name, before)) if before else None
                whole = self._team(before, side) if own is not None else None
                if own is None:
                    share = _share(team, 1.0 - target[0])
                    codes, group = np.unique(left, return_inverse=True)
                    kernel = _binomial(codes, np.full(len(codes), share / max(1.0 - part, 1.0 - MAX_SHARE)), top)
                    part = min(part + share, MAX_SHARE)
                else:
                    whole = np.maximum(whole - used[(before, side)][0] + own, 0)  # sin lo de los compañeros ya sorteados
                    codes, group = np.unique((whole * 100 + left) * 100 + own, return_inverse=True)
                    kernel = _marked(codes // 10000, (codes // 100) % 100, codes % 100, top)
                mass = np.bincount(group, minlength=len(codes)) / self.runs.n
                table, _ = sim.fit_conditional(kernel, mass, target)
                use = f"jugador.{kind}.{name}"
                value = sim._draw_within(group, sim._cdf(table), sim.Stream(self.runs.seed, f"clave.{use}").normal(self.runs.n),
                                         sim.Stream(self.runs.seed, f"turno.{use}").uniform(len(codes)))
                out[(name, kind)] = value
                used[(kind, side)] = (taken + value, part)
        return out

    # -- lectura
    @staticmethod
    def _leg(key: str) -> Optional[Tuple[str, str, int]]:
        parts = str(key).split(".")
        return (parts[2], parts[1], int(parts[3])) if parts[0] == "player" and len(parts) == 4 and parts[1] in KINDS else None

    def joint(self, legs: Sequence[str], published: Dict[str, float]) -> Joint:
        """Probabilidad de que se cumplan todas las patas. `published`: la probabilidad suelta de cada una, que es la que manda: de las
        vueltas sale cuánto más (o menos) probable es el conjunto que la multiplicación."""
        plain = float(np.prod([float(published[key]) for key in legs]))
        players = {key: leg for key in legs if (leg := self._leg(key)) and leg[0] in self.players}
        drawn = self._draw([(name, kind) for name, kind, _ in players.values()])
        hit, live = np.ones(self.runs.n, dtype=bool), np.ones(self.runs.n, dtype=bool)
        product, missing = 1.0, 0
        for key in legs:
            if key in players:
                name, kind, n = players[key]
                got = (drawn[(name, kind)] >= n, np.ones(self.runs.n, dtype=bool)) if (name, kind) in drawn else None
            else:
                got = self.runs.mask(key)
            alone = float((got[0] & got[1]).sum() / max(got[1].sum(), 1)) if got is not None else 0.0
            if alone <= 0.0:                                                     # no está en las vueltas: se multiplica
                missing += 1
                continue
            hit, live, product = hit & got[0], live & got[1], product * alone
        read = len(legs) - missing
        if read < 2:
            return Joint(plain, "multiplicada")
        together = float((hit & live).sum() / max(live.sum(), 1))
        probs = [float(published[key]) for key in legs]
        prob = float(np.clip(plain * together / product, max(0.0, sum(probs) - (len(probs) - 1)), min(probs)))
        return Joint(prob, "multiplicada" if missing else "vueltas")


def from_analysis(aux: dict, players: Optional[pd.DataFrame], home_id: int, away_id: int, runs: int = sim.RUNS) -> SameMatch:
    """Las vueltas con todos los conteos publicados del partido (también faltas y tarjetas, que `aux["runs"]` no trae)."""
    return SameMatch(sim.simulate(sim.inputs_from_analysis(aux, sim.seed_of(aux["mats"]["ft"])), runs=runs), players, home_id, away_id)
