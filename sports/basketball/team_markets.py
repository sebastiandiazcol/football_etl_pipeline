# sports/basketball/team_markets.py
"""Paso 1: mercados de equipo NBA alrededor de las medias del modelo publicado.

El dossier tiene una sola fuente de medias del partido: el modelo publicado (`sports.simple_model.project`). Este módulo
no toca su ganador, su hándicap ni su total. Con esas dos medias y la distribución del motor de equipos
(`sports/basketball/team_engine.py`) saca lo que hoy no existe:

- los mercados de la 1.ª mitad y del 1.er cuarto (hándicap, total, total de cada equipo, ganador con empate y «empate no
  apuesta»): media = la del modelo publicado × la parte de los puntos que cae ahí en la liga;
- el total de cada equipo en el partido entero con la dispersión que de verdad tiene (el modelo publicado reparte la del
  total a partes iguales y le sale más ancha de lo que falla).

La dispersión es la misma medida del motor (`team_typical.measure_distribution`), pero hecha con los errores del modelo
publicado: vive en el bloque `[published]` de `config/sports/nba_team.toml`, con la versión, el freno y la vida media del
modelo con el que se midió. Si el modelo publicado cambia en cualquiera de los tres hay que medirla otra vez
(`tools/nba_team_check.py --typical`); mientras tanto no se da ninguna probabilidad. Las posesiones esperadas (para el
motor de jugadores) son las de la regresión de ritmo del motor: el modelo publicado no tiene ese dato.

`shown_scopes` dice qué alcances se publican (los que vende la casa antes del partido); los demás se calculan igual y no
se enseñan.
"""
from __future__ import annotations

import dataclasses
import math
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional, Tuple

import numpy as np

from sports.basketball import team_engine as TE

GAME_FAMILIES = ("team_total_home", "team_total_away")           # en el partido entero, lo demás es del modelo publicado
PERIOD_FAMILIES = ("spread", "total", "team_total_home", "team_total_away", "match_3way", "draw_no_bet")
SCOPE_TEXT = {"h1": "la 1.ª mitad", "h2": "la 2.ª mitad", "q1": "el 1.er cuarto", "q2": "el 2.º cuarto", "q3": "el 3.er cuarto",
              "q4": "el 4.º cuarto"}


@dataclass(frozen=True, eq=False)
class Published:
    """Lo que el paso 1 necesita además de las dos medias."""
    params: TE.TeamParams                # los del motor, con la dispersión medida alrededor de las medias publicadas
    means_model: str                     # versión del modelo publicado con la que se midió
    shown_scopes: Tuple[str, ...]        # alcances que se publican
    games: int                           # partidos con los que se midió
    k: float                             # freno del modelo publicado con el que se midió
    half_life: float                     # y su vida media, en partidos
    k: float                             # freno del modelo publicado con el que se midió
    half_life: float                     # y su vida media, en partidos


@lru_cache(maxsize=None)
def load_published(path: Optional[str] = None) -> Published:
    """Lee el bloque `[published]` de `config/sports/nba_team.toml`; lo que no está ahí es lo del motor."""
    with open(path or TE.CONFIG, "rb") as fh:
        c = tomllib.load(fh)["published"]
    params = dataclasses.replace(
        TE.load_params(path), cov_total=np.array(c["cov_total"], float), cov_margin=np.array(c["cov_margin"], float),
        pace_cov_total=np.array(c["possessions_cov_total"], float), ot_tie_ratio=float(c["tie_ratio"]))
    return Published(params, str(c["model"]), tuple(str(s) for s in c["shown_scopes"]), int(c["games"]), float(c["k"]),
                     float(c["half_life_games"]))


def published_projection(team_game, home_id: int, away_id: int, as_of, cfg=None, walk=None) -> tuple:
    """(proyección del modelo publicado, su versión), con su propio código y llamado como lo llama el dossier
    (`sports/dossier.py: build_dossier`). Quien ya tenga esa proyección no necesita esta función."""
    from sports.config import load_sport
    from sports.dossier import _b2b
    from sports.simple_model import project

    cfg = cfg or load_sport("nba")
    d = cfg.raw["dossier"]
    projection = project(cfg, team_game, int(home_id), int(away_id), as_of, float(d["half_life_games"]), float(d["k"]),
                         walk=walk, features=tuple(d.get("features", [])), min_games=int(d["min_games_publish"]),
                         b2b_h=_b2b(cfg, team_game, int(home_id), as_of), b2b_a=_b2b(cfg, team_game, int(away_id), as_of))
    return projection, str(d["model_version"])


def around(published, team_game, home_id: int, away_id: int, as_of, settings: Optional[Published] = None,
           version: Optional[str] = None, min_games: Optional[int] = None) -> TE.TeamProjection:
    """El motor de equipos puesto alrededor de las dos medias de `published` (la proyección del modelo publicado).

    `version`: la del modelo publicado que dio esas medias. Si no es la que se usó para medir la dispersión, o si el freno
    o la vida media de `published` son otros, no hay probabilidad. Tampoco la hay si el modelo publicado no da medias o si
    a algún equipo le faltan partidos con datos."""
    s = settings or load_published()
    own = TE.project(team_game, home_id, away_id, as_of, s.params, min_games)       # partidos de cada uno, descanso y ritmo
    known = dict(home_id=own.home_id, away_id=own.away_id, n_home=own.n_home, n_away=own.n_away, rest=own.rest,
                 params=s.params, model=f"{s.means_model}+{TE.MODEL}")
    if version is not None and version != s.means_model:
        return TE.TeamProjection("sin_modelo", f"la dispersión se midió con las medias de {s.means_model} y el modelo publicado "
                                 f"es {version}: hay que medirla otra vez (tools/nba_team_check.py --typical)", **known)
    if published.status != "ok":
        return TE.TeamProjection(published.status, "el modelo publicado no da medias para este partido "
                                 f"({published.status.replace('_', ' ')})", **known)
    if abs(published.k - s.k) > 1e-9 or abs(published.half_life - s.half_life) > 1e-9:
        return TE.TeamProjection("sin_modelo", f"la dispersión se midió con el modelo publicado de k = {s.k:g} y vida media "
                                 f"{s.half_life:g} partidos, y este partido viene con k = {published.k:g} y vida media "
                                 f"{published.half_life:g}: hay que medirla otra vez (tools/nba_team_check.py --typical)", **known)
    if own.status in ("sin_datos", "muestra_insuficiente"):
        return TE.TeamProjection(own.status, own.reason, **known)
    pace, pace_se, tempo = own.pace, own.pace_se, "ritmo de la regresión del motor"
    if not own.ok:                                                # la regresión falló: el siguiente dato más simple
        rows = TE.season_rows(team_game, as_of)
        one = rows[~rows["game_id"].duplicated()]
        level = TE._pace_levels(one, one["start_utc"].iloc[:0], as_of, s.params.pace_level_half_life_days)[1]
        pace, pace_se, tempo = float(np.exp(level)), TE.NAN, "ritmo de la liga estos días (la regresión del motor no dio solución)"
    mu_home, mu_away = float(published.mu_h), float(published.mu_a)
    return TE.TeamProjection(
        "ok", f"medias del modelo publicado ({s.means_model}); reparto por mitades y cuartos y dispersión del motor de equipos, "
        f"medidos con los errores de ese modelo en {s.games} partidos; {tempo}", n_games=own.n_games, pace=pace, pace_se=pace_se,
        ppp_home=mu_home / pace, ppp_away=mu_away / pace, mu_home=mu_home, mu_away=mu_away, se_home=float(published.se_h),
        se_away=float(published.se_a), **known)


def covers(family: str, scope: str, settings: Optional[Published] = None) -> bool:
    """¿Publica el paso 1 este mercado? En el partido entero solo el total de cada equipo; en los alcances de la lista,
    todo lo de equipo. El ganador, el hándicap y el total del partido son del modelo publicado."""
    shown = (settings or load_published()).shown_scopes
    return scope in shown and family in (GAME_FAMILIES if scope == "game" else PERIOD_FAMILIES)


def market_prob(projection: TE.TeamProjection, family: str, scope: str, side: str, line: Optional[float],
                settings: Optional[Published] = None) -> Optional[float]:
    """Probabilidad del paso 1 para (familia, alcance, lado, línea), con la firma de `sports.simple_model.market_prob`.
    None si no hay probabilidad o si ese mercado no lo publica el paso 1."""
    if not covers(family, scope, settings):
        return None
    return projection.market_prob(family, scope, side, line)


def market_interval(projection: TE.TeamProjection, family: str, scope: str, side: str, line: Optional[float],
                    settings: Optional[Published] = None) -> Tuple[float, float]:
    """IC 90 % aprox. de esa probabilidad, hecho como el del modelo publicado (`sports.simple_model.market_interval`): la
    probabilidad con las dos medias movidas ±1,645 errores estándar. (nan, nan) si el paso 1 no publica ese mercado."""
    from sports.simple_model import Z90

    if not projection.ok or not covers(family, scope, settings):
        return TE.NAN, TE.NAN
    se_home, se_away = projection.se_home, projection.se_away
    both, shifts = math.hypot(se_home, se_away), []
    for z in (-Z90, Z90):
        shifts += [(z * both / 2, -z * both / 2), (z * both / 2, z * both / 2), (z * se_home, 0.0), (0.0, z * se_away)]
    found = [dataclasses.replace(projection, mu_home=projection.mu_home + home, mu_away=projection.mu_away + away)
             .market_prob(family, scope, side, line) for home, away in shifts]
    return min(found), max(found)


def _number(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def source(projection: TE.TeamProjection, family: str, scope: str, settings: Optional[Published] = None) -> Optional[str]:
    """De dónde sale el número de un mercado del paso 1, en una frase para el dossier. None si no lo publica."""
    s = settings or load_published()
    if not projection.ok or not covers(family, scope, s):
        return None
    if scope == "game":
        return (f"Media: la del modelo publicado ({s.means_model}), la misma del total y del hándicap. Dispersión: lo que ese "
                f"modelo falló por equipo en {s.games} partidos ya jugados (± {_number(projection.moments('regulation', 'home')[1])} "
                f"puntos en 48 minutos), no la del total repartida a partes iguales. Modelo: {projection.model}.")
    share = float(projection.params.shares[list(TE.SCOPES[scope])].sum())
    return (f"Media: la del modelo publicado ({s.means_model}) × la parte de los puntos que cae en {SCOPE_TEXT[scope]} en la liga "
            f"({_number(100 * share)} %). Dispersión: lo que ese modelo falló en esa parte del partido en {s.games} partidos ya "
            f"jugados. Modelo: {projection.model}.")
