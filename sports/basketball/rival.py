# sports/basketball/rival.py
"""Ajuste por rival para los mercados de jugador NBA: cuánto más (o menos) de lo normal concede el rival.

Misma idea que el motor de conteos de fútbol (`analysis/count_engine.py`), con los últimos partidos de los DOS equipos:
cada partido da dos filas (lo que hizo cada equipo), y una regresión de conteos con freno reparte ese total entre "lo
que produce quien ataca" y "lo que concede quien defiende". El efecto de defensa del rival, pasado a multiplicador, es
el ajuste: 1.05 quiere decir que a ese rival le hacen un 5 % más de lo normal. El freno lo acerca a 1 cuando hay pocos
partidos. "Lo normal" es el promedio de esa muestra (los partidos de los dos equipos), no el de toda la liga. La regresión
es la común del repositorio (`core.count_regression.fit_counts`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, Tuple

import numpy as np
import pandas as pd

from core.count_regression import CountFitError, fit_counts

FREE_RIDGE = 1e-6           # el nivel general y la ventaja de local no se frenan
REGULATION = 240.0          # minutos de equipo en un partido sin prórroga


@dataclass(frozen=True)
class RivalFactor:
    value: float            # multiplicador para los jugadores del equipo (1.0 = sin ajuste)
    games: int              # partidos del rival con dato que entraron
    note: str               # por qué vale eso, en palabras


def _sample(tg: pd.DataFrame, pair: Tuple[int, int], start_utc, max_games: int) -> pd.DataFrame:
    """Las dos filas de cada uno de los últimos `max_games` partidos de cada equipo, anteriores a `start_utc`."""
    past = tg[(tg["in_model"] == 1) & (pd.to_datetime(tg["start_utc"]) < pd.Timestamp(start_utc))]
    keep: set = set()
    for team in pair:
        own = past[past["team_id"] == team].sort_values(["start_utc", "game_id"]).tail(int(max_games))
        keep |= set(own["game_id"])
    rows = past[past["game_id"].isin(keep)]
    return rows[rows.groupby("game_id")["team_id"].transform("size") == 2]


def _defence_effects(rows: pd.DataFrame, column: str, ridge: float) -> Dict[int, float]:
    """Efecto de defensa (en logaritmo) de cada equipo: positivo = concede más de lo normal."""
    teams = sorted(set(rows["team_id"]) | set(rows["opp_id"]))
    place = {team: i for i, team in enumerate(teams)}
    n, k = len(rows), len(teams)
    X = np.zeros((n, 2 + 2 * k))
    X[:, 0] = 1.0
    X[:, 1] = np.where(rows["is_home"].to_numpy() == 1, 0.5, -0.5)
    X[np.arange(n), 2 + rows["team_id"].map(place).to_numpy()] = 1.0            # lo que produce quien ataca
    X[np.arange(n), 2 + k + rows["opp_id"].map(place).to_numpy()] = 1.0        # lo que concede quien defiende
    brake = np.concatenate([[FREE_RIDGE, FREE_RIDGE], np.full(2 * k, float(ridge))])
    minutes = rows["minutes"].fillna(REGULATION).to_numpy(float) if "minutes" in rows else np.full(n, REGULATION)
    fit = fit_counts(X, rows[column].to_numpy(float), np.ones(n), brake, offset=np.log(minutes / REGULATION),
                     groups=rows["game_id"].to_numpy())
    return {team: float(fit.theta[2 + k + place[team]]) for team in teams}


# cómo se le dice al usuario cada columna de `team_game`
COLUMN_NAMES = {"fg3a": "triples intentados", "fg3m": "triples", "pts": "puntos", "reb": "rebotes",
                "oreb": "rebotes ofensivos", "dreb": "rebotes defensivos", "ast": "asistencias", "fga": "tiros intentados",
                "fgm": "tiros anotados", "fta": "tiros libres intentados", "ftm": "tiros libres", "tov": "balones perdidos"}


def rival_factors(tg: pd.DataFrame, home_id: int, away_id: int, start_utc, columns: Iterable[str], ridge: float,
                  max_games: int = 40, min_games: int = 15) -> Dict[Tuple[int, str], RivalFactor]:
    """Multiplicador por (equipo, columna de `team_game`) para los JUGADORES de ese equipo: lo que concede su rival.
    Sin `min_games` partidos del rival con dato, o si la regresión no es fiable, el multiplicador es 1.0 y la nota lo dice."""
    pair = (int(home_id), int(away_id))
    sample = _sample(tg, pair, start_utc, max_games)
    out: Dict[Tuple[int, str], RivalFactor] = {}
    for column in columns:
        rows = sample[sample[column].notna()] if column in sample else sample.iloc[0:0]
        rows = rows[rows.groupby("game_id")["team_id"].transform("size") == 2]
        effects: Dict[int, float] = {}
        failure = ""
        try:
            if len(rows):
                effects = _defence_effects(rows, column, ridge)
        except CountFitError as exc:
            failure = f"regresión del rival no fiable ({exc}): sin ajuste de rival"
        for team, rival in (pair, pair[::-1]):
            games = int((rows["opp_id"] == rival).sum())
            if games < int(min_games):
                out[(team, column)] = RivalFactor(1.0, games, f"rival con menos de {int(min_games)} partidos con dato "
                                                                f"({games}): sin ajuste de rival")
            elif failure:
                out[(team, column)] = RivalFactor(1.0, games, failure)
            else:
                value = float(np.exp(effects[rival]))
                out[(team, column)] = RivalFactor(value, games, f"rival x{value:.2f} por los {COLUMN_NAMES.get(column, column)} "
                                                                 f"que concede ({games} partidos del rival)")
    return out
