# sports/basketball/team_markets.py
"""Paso 1: mercados de equipo NBA alrededor de las medias del modelo publicado.

El dossier tiene una sola fuente de medias del partido: el modelo publicado (`sports.simple_model.project`). Este módulo
no toca nada del partido entero (ganador, hándicap, total y total de cada equipo siguen con la cuenta publicada). Con
esas dos medias y la distribución del motor de equipos (`sports/basketball/team_engine.py`) saca lo que hoy no existe: el
hándicap, el total y el total de cada equipo de la 1.ª mitad y del 1.er cuarto. Media = la del modelo publicado × la
parte de los puntos que cae ahí en la liga.

Lo decidido el 23/12/2026 con lo medido (`docs/superpowers/reports/2026-12-23-nba-equipos-medicion.md`):
- el total de cada equipo del partido se queda con la cuenta publicada: la del paso 1 empata en log loss y la otra ya está;
- el ganador con empate y el «empate no apuesta» de un periodo esperan: el motor los calcula, pero cómo los rotula y los
  liquida la casa no está en ninguna respuesta guardada y no se adivina;
- las filas de mitad y cuarto son solo información (no pueden ser CON VALOR ni CANDIDATA): eso lo decide el dossier
  (`sports/dossier.py: selections`), no este módulo.

La dispersión es la misma medida del motor (`team_typical.measure_distribution`), pero hecha con los errores del modelo
publicado: vive en el bloque `[published]` de `config/sports/nba_team.toml`, con la versión, el freno y la vida media del
modelo con el que se midió. Si el modelo publicado cambia en cualquiera de los tres hay que medirla otra vez
(`tools/nba_team_check.py --typical`); mientras tanto no se da ninguna probabilidad. Las posesiones esperadas (para el
motor de jugadores) son las de la regresión de ritmo del motor: el modelo publicado no tiene ese dato.

`shown_scopes` dice qué alcances se publican (los que vende la casa antes del partido); los demás se calculan igual y no
se enseñan. `PeriodMarkets` es lo mismo en el idioma del dossier: filas, texto y resumen.
"""
from __future__ import annotations

import dataclasses
import logging
import math
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from typing import List, Optional, Tuple

import numpy as np

from sports.basketball import team_engine as TE

log = logging.getLogger(__name__)

SHOWN_FAMILIES = ("spread", "total", "team_total_home", "team_total_away")       # lo que se publica de cada alcance de la lista
GAME_SCOPES = ("game", "regulation")                                   # el partido entero es del modelo publicado
SCOPE_TEXT = {"h1": "la 1.ª mitad", "h2": "la 2.ª mitad", "q1": "el 1.er cuarto", "q2": "el 2.º cuarto", "q3": "el 3.er cuarto",
              "q4": "el 4.º cuarto"}
SCOPE_LABEL = {"h1": "1.ª mitad", "h2": "2.ª mitad", "q1": "1.er cuarto", "q2": "2.º cuarto", "q3": "3.er cuarto", "q4": "4.º cuarto"}

# Lo medido en 191 partidos (informe del 23/12/2026), en una frase por mercado. Va en la fila y en el texto del dossier.
LEAGUE_NOTE = "no predice mejor que el promedio de la liga (191 partidos medidos)"
WORSE_NOTE = "en los 82 de prueba predijo peor (log loss +0.027, intervalo 90 % de +0.003 a +0.053)"
TIES = {"h1": ("3.2 %", "4.7 %"), "q1": ("4.3 %", "5.8 %")}             # empates del periodo: lo que dice el cálculo y lo ocurrido
TIES_NOTE = "empates del periodo sin corregir, salen unos 1.5 puntos porcentuales por debajo de lo ocurrido"


@dataclass(frozen=True, eq=False)
class Published:
    """Lo que el paso 1 necesita además de las dos medias."""
    params: TE.TeamParams                # los del motor, con la dispersión medida alrededor de las medias publicadas
    means_model: str                     # versión del modelo publicado con la que se midió
    shown_scopes: Tuple[str, ...]        # alcances que se publican
    games: int                           # partidos con los que se midió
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
    """¿Publica el paso 1 este mercado? Hándicap, total y total de cada equipo de los alcances de la lista. Del partido
    entero, nada: es del modelo publicado, esté o no en la lista."""
    shown = (settings or load_published()).shown_scopes
    return scope in shown and scope not in GAME_SCOPES and family in SHOWN_FAMILIES


def _read(projection: TE.TeamProjection, family: str, scope: str, side: str, line: Optional[float]) -> Optional[float]:
    """La probabilidad del motor, leída como lee el modelo publicado una línea entera: los puntos son enteros, así que se
    gana desde línea + 0,5 y se pierde hasta línea − 0,5; si cae justo, la casa devuelve. Se da la probabilidad de ganar
    entre los casos en que no devuelve, y los dos lados suman 1. Con media línea es la del motor tal cual."""
    if line is None or not float(line).is_integer() or not projection.ok:
        return projection.market_prob(family, scope, side, line)
    if side in ("away", "under"):
        first = _read(projection, family, scope, "home" if side == "away" else "over", -line if side == "away" else line)
        return None if first is None else 1.0 - first
    harder = -0.5 if family == "spread" else 0.5                  # ganar pide medio punto más: de total, o de ventaja
    win, not_lose = (projection.market_prob(family, scope, side, line + step) for step in (harder, -harder))
    if win is None or not_lose is None:
        return None
    return win / (win + 1.0 - not_lose)


def market_prob(projection: TE.TeamProjection, family: str, scope: str, side: str, line: Optional[float],
                settings: Optional[Published] = None) -> Optional[float]:
    """Probabilidad del paso 1 para (familia, alcance, lado, línea), con la firma de `sports.simple_model.market_prob`.
    None si no hay probabilidad o si ese mercado no lo publica el paso 1."""
    if not covers(family, scope, settings):
        return None
    return _read(projection, family, scope, side, line)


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
    found = [_read(dataclasses.replace(projection, mu_home=projection.mu_home + home, mu_away=projection.mu_away + away),
                   family, scope, side, line) for home, away in shifts]
    if any(p is None for p in found):
        return TE.NAN, TE.NAN
    return min(found), max(found)


def _number(x: float, digits: int = 1) -> str:
    """Con punto decimal, como el resto del dossier."""
    return f"{x:.{digits}f}"


def source(projection: TE.TeamProjection, family: str, scope: str, settings: Optional[Published] = None) -> Optional[str]:
    """De dónde sale el número de un mercado del paso 1, en una frase para el dossier. None si no lo publica."""
    s = settings or load_published()
    if not projection.ok or not covers(family, scope, s):
        return None
    return (f"Media: la del modelo publicado ({s.means_model}) × la parte de los puntos que cae en {SCOPE_TEXT[scope]} en la liga "
            f"({_number(100 * _share(projection, scope))} %). Dispersión: lo que ese modelo falló en esa parte del partido en "
            f"{s.games} partidos ya jugados. Modelo: {projection.model}.")


def _share(projection: TE.TeamProjection, scope: str) -> float:
    return float(projection.params.shares[list(TE.SCOPES[scope])].sum())


def note(family: str, scope: str) -> Optional[str]:
    """Lo que se midió de ese mercado y hay que saber al leerlo; None si no hay nada que avisar."""
    if family == "total" and scope in ("h1", "q1"):
        return LEAGUE_NOTE + (f"; {WORSE_NOTE}" if scope == "q1" else "")
    if family == "spread" and scope in TIES:
        return f"{TIES_NOTE} ({TIES[scope][0]} dicho, {TIES[scope][1]} ocurrido)"
    return None


# ----------------------------------------------------------------------------- en el idioma del dossier

@dataclass(frozen=True, eq=False)
class PeriodMarkets:
    """El paso 1 de un partido tal como lo pide el dossier: lo que pone en una fila de mercado, las líneas del resumen y el
    bloque de `datos_completos.json`."""
    projection: TE.TeamProjection
    settings: Optional[Published]        # None solo si el cálculo falló antes de leerlos (`period_markets`)

    def _scopes(self) -> List[str]:
        return [s for s in self.settings.shown_scopes if s not in GAME_SCOPES and s in TE.SCOPES]

    def row(self, family: str, scope: str, side: str, line: Optional[float]) -> Optional[dict]:
        """Probabilidad, intervalo del 90 %, nombre del modelo, de dónde sale el número y la nota de lo medido. None si el
        mercado no es del paso 1 o no hay probabilidad: esa fila se queda como estaba."""
        if not self.projection.ok:
            return None
        model = market_prob(self.projection, family, scope, side, line, self.settings)
        if model is None:
            return None
        return dict(model=model, ci90=market_interval(self.projection, family, scope, side, line, self.settings),
                    model_name=self.projection.model, source=source(self.projection, family, scope, self.settings),
                    note=note(family, scope))

    def text(self, home: str, away: str) -> List[str]:
        """Líneas para el resumen: una por alcance publicado con lo esperado y lo que se desvía un partido, de dónde sale
        y lo medido. Sin probabilidad, una sola línea que dice por qué."""
        p, s = self.projection, self.settings
        if not p.ok:
            return [f"- Mitad y cuarto: sin probabilidad: {p.reason}."]
        scopes = self._scopes()
        pair = lambda scope, variable: "{} ± {}".format(*map(_number, p.moments(scope, variable)))  # noqa: E731
        gap = lambda scope: "{:+.1f} ± {}".format(p.moments(scope, "margin")[0], _number(p.moments(scope, "margin")[1]))  # noqa: E731
        out = [f"- {SCOPE_LABEL[scope]}: total esperado {pair(scope, 'total')}; {home} {pair(scope, 'home')}, {away} "
               f"{pair(scope, 'away')}; {home} menos {away} {gap(scope)}." for scope in scopes]
        shares = ", ".join(f"{SCOPE_LABEL[scope]} {_number(100 * _share(p, scope))} %" for scope in scopes)
        out += ["- «±» es lo que se desvía el resultado de un partido (una desviación típica), no el error de la media.",
                f"- De dónde sale: media del modelo publicado ({s.means_model}) × la parte de los puntos que cae en cada periodo en "
                f"la liga ({shares}); dispersión: lo que ese modelo falló en esa parte del partido en {s.games} partidos ya jugados. "
                f"Modelo: {p.model}."]
        if any(scope in ("h1", "q1") for scope in scopes):
            out.append(f"- Totales por periodo: {LEAGUE_NOTE.replace('predice', 'predicen')}"
                       + (f"; el del 1.er cuarto, {WORSE_NOTE}." if "q1" in scopes else "."))
        tied = "; ".join(f"{SCOPE_LABEL[scope]} {TIES[scope][0]} dicho y {TIES[scope][1]} ocurrido" for scope in scopes if scope in TIES)
        if tied:
            out.append(f"- Hándicap por periodo: {TIES_NOTE} ({tied}); pesa sobre todo en la línea ±0.5.")
        return out

    def summary(self) -> dict:
        """Lo mismo en datos: modelo, estado, motivo y, por alcance publicado, media y desviación de total, margen (local
        menos visitante) y cada equipo."""
        p, s = self.projection, self.settings
        out = dict(model=p.model, status=p.status, reason=p.reason, families=list(SHOWN_FAMILIES),
                   games=None if s is None else s.games, scopes={}, notes=[])
        if not p.ok:
            return out
        for scope in self._scopes():
            block = {"label": SCOPE_LABEL[scope], "share": _share(p, scope)}
            for variable in TE.VARIABLES:
                mean, sd = p.moments(scope, variable)
                block[variable] = {"mean": mean, "sd": sd}
            out["scopes"][scope] = block
            out["notes"] += [f"{SCOPE_LABEL[scope]}, {family}: {note(family, scope)}" for family in SHOWN_FAMILIES
                             if note(family, scope)]
        return out


def period_markets(published, team_game, home_id: int, away_id: int, as_of, version: str,
                   settings: Optional[Published] = None) -> PeriodMarkets:
    """El paso 1 alrededor de la proyección que ya tiene el dossier (`published`, de la versión `version`).

    Es un bloque que solo informa: si su cálculo falla, no tumba el dossier. Queda escrito en el registro del programa y
    devuelve «sin probabilidad» con el motivo. Quien mide llama a `around`, que sí deja ver el error."""
    s = None
    try:
        s = settings or load_published()
        return PeriodMarkets(around(published, team_game, home_id, away_id, as_of, s, version=version), s)
    except Exception as exc:  # noqa: BLE001 - mitad y cuarto nunca impiden sacar el dossier
        log.exception("Paso 1 de NBA (mitad y cuarto) sin calcular")
        return PeriodMarkets(TE.TeamProjection("sin_modelo", f"el cálculo falló ({type(exc).__name__}: {exc})"), s)
