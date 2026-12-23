"""Motor de equipos de NHL: tiros a puerta, márgenes del partido, periodos y el entorno para el motor de jugadores.

Qué hace, en palabras llanas:
- Goles del partido: son los de producción (`sports.simple_model.project`), sin tocar. Nada de lo probado los mejoró.
- Por cuántos goles se gana (hándicap, «gana por uno exacto»): quién gana es lo de producción; «por cuántos» se corrige
  con lo que se equivocó su propia tabla en los partidos anteriores (`sports/hockey/team_margins.py`).
- Tiros a puerta, intentos de tiro y superioridades de cada equipo: el mismo método de producción (promedio reciente
  del equipo, corregido por el rival y acercado a la liga) aplicado a esas columnas, más la forma de la curva medida
  para cada mercado (cuánto se abren los resultados alrededor de lo esperado). Las superioridades se llevan además al
  nivel de la liga de los últimos 30 días, porque se pitan menos según avanza la temporada.
- Atajadas del portero: no las da. El modelo propio perdía contra el método directo y nada lo usa (segunda ronda).
- Periodos: lo esperado del partido repartido con la parte que le toca a cada periodo en la liga.
- Entorno para el motor de patinadores (`TeamEngineResult.environment`): por equipo, lo que suele hacer y lo que se
  espera hoy, con las claves que ese motor entiende.
- Si falta la jugada a jugada reciente, los intentos pasan a «tiros a puerta esperados × intentos por tiro de la
  liga» y la nota lo dice. Las partes y niveles de la liga salen solo de la temporada actual, como en producción.

Solo usa partidos anteriores a `as_of`. Con menos de 15 partidos de alguno de los dos equipos no da probabilidades.
Los parámetros viven en `config/sports/nhl_team.toml`; la medición, en
`docs/superpowers/reports/2026-12-23-nhl-equipos-medicion.md`.
"""
from __future__ import annotations

import dataclasses
import math
import tomllib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.stats import binom, nbinom, poisson

from sports.compare import walk_simple
from sports.config import CONFIG_DIR
from sports.hockey import goalies as G
from sports.hockey.team_margins import MarginDist, margin_dist
from sports.simple_model import Projection, market_prob, project

PARAMS_FILE = CONFIG_DIR / "nhl_team.toml"
PERIODS = (1, 2, 3)
PERIOD_SCOPES = {f"p{p}": p for p in PERIODS}
MAX_PERIOD_GOALS = 10
MIN_LEVEL_ROWS = 60                             # filas equipo-partido recientes para fiarse del nivel reciente de la liga
_NO_WALK = pd.DataFrame()                       # los conteos no usan la corrección de empates de los goles


def load_params(path: Optional[str] = None) -> dict:
    """Parámetros del motor (`config/sports/nhl_team.toml`)."""
    with open(path or PARAMS_FILE, "rb") as fh:
        return tomllib.load(fh)


# ----------------------------------------------------------------------------- curvas de conteo

def count_over(mean: float, dispersion: float, line: float) -> float:
    """P(conteo > línea) con varianza = media + d × media². d = 0: Poisson. d > 0: binomial negativa (resultados más
    abiertos). d < 0: binomial con 1/|d| ocasiones (resultados más cerrados que Poisson, como las superioridades)."""
    k = math.floor(line)
    if dispersion > 1e-9:
        return float(nbinom.sf(k, 1.0 / dispersion, 1.0 / (1.0 + dispersion * mean)))
    if dispersion < -1e-9:
        n = max(int(round(-1.0 / dispersion)), 1)
        return float(binom.sf(k, n, min(mean / n, 1.0)))
    return float(poisson.sf(k, mean))


@dataclass(frozen=True)
class CountDist:
    """Lo esperado de un conteo y cómo se abre. `mean` None = sin dato (y `note` dice por qué).

    Lo que se abre tiene dos partes: de un partido a otro (`dispersion`) y lo que puede estar equivocada la propia
    media (`mean_se`, su error estándar). La probabilidad usa las dos; con `mean_se` 0 queda solo la primera."""
    mean: Optional[float]
    dispersion: float
    n: int                                      # partidos del equipo con ese dato
    model: str
    note: str = ""
    mean_se: float = 0.0

    @property
    def spread(self) -> float:
        """Dispersión total de lo que puede pasar: la de partido a partido más la de la media."""
        return self.dispersion + ((self.mean_se / self.mean) ** 2 if self.mean and self.mean_se else 0.0)

    @property
    def sd(self) -> Optional[float]:
        return None if self.mean is None else math.sqrt(max(self.mean + self.spread * self.mean ** 2, 0.0))

    def over(self, line: float) -> Optional[float]:
        return None if self.mean is None else count_over(self.mean, self.spread, line)

    def summary(self) -> dict:
        return dict(mean=self.mean, sd=self.sd, dispersion=self.dispersion, mean_se=self.mean_se, n=self.n, model=self.model,
                    note=self.note)


@dataclass(frozen=True)
class TeamEngineResult:
    status: str                                 # ok | muestra_insuficiente | sin_datos
    reason: str
    model: str
    home_id: int
    away_id: int
    as_of: pd.Timestamp
    goals: Projection                           # la proyección de producción, sin la corrección de «por cuántos»
    shots: Dict[str, CountDist] = field(default_factory=dict)            # "home" / "away"
    attempts: Dict[str, CountDist] = field(default_factory=dict)
    pp_chances: Dict[str, CountDist] = field(default_factory=dict)
    period_goals: Dict[int, Tuple[float, float]] = field(default_factory=dict)       # periodo -> (local, visitante)
    period_shots: Dict[int, Dict[str, CountDist]] = field(default_factory=dict)
    period_shots_note: str = ""                 # por qué no hay tiros por periodo, cuando no los hay
    margins: Optional[MarginDist] = None        # por cuántos goles se gana (hándicap, «gana por uno exacto»)
    rest: Dict[str, Optional[bool]] = field(default_factory=dict)        # ¿jugó ayer? None = sin partidos previos
    rest_days: Dict[str, Optional[float]] = field(default_factory=dict)  # días desde su partido anterior
    usual: Dict[str, Dict[str, float]] = field(default_factory=dict)     # lado -> lo que el equipo suele hacer por partido
    notes: Tuple[str, ...] = ()                 # avisos del partido que no son de un conteo concreto

    def environment(self) -> Dict[int, dict]:
        """Lo que consume el motor de patinadores: {id del equipo: los campos de su `GameContext`}.

        Campos de cada equipo: `team_id`, `opponent_id`, `is_home`, `team_games`, `opponent_games` (partidos que
        cuentan de cada uno), `usual` y `expected` con las mismas claves, `rest_days`, `back_to_back`,
        `absent_player_ids` (vacío: el motor de equipos no sabe de bajas) y `source` (el modelo y sus avisos).
        Claves de `usual` / `expected`: `sog` (tiros a puerta), `attempts` (intentos), `goals` (goles a 60 minutos en
        los dos) y `pp_chances` (superioridades). `usual` es la media simple de los últimos partidos del equipo
        (ventana del TOML, la misma que usa ese motor) y `expected` lo que este motor espera hoy. Una clave que no se
        puede dar no viaja (allí no cambia nada). Sin muestra suficiente van solo los partidos de cada equipo."""
        counts = {"home": int(self.goals.n_h), "away": int(self.goals.n_a)}
        notes = list(dict.fromkeys([*self.notes, *(d.note for d in self.attempts.values() if d.note)]))
        out = {}
        for side, other, team, rival in (("home", "away", self.home_id, self.away_id), ("away", "home", self.away_id, self.home_id)):
            usual: Dict[str, float] = {}
            expected: Dict[str, float] = {}
            if self.status == "ok":
                today = {"sog": self.shots.get(side), "attempts": self.attempts.get(side),
                         "goals": self.goals.mu_h if side == "home" else self.goals.mu_a, "pp_chances": self.pp_chances.get(side)}
                for key, value in today.items():
                    value = value.mean if isinstance(value, CountDist) else value
                    base = self.usual.get(side, {}).get(key)
                    if value is not None and base is not None and math.isfinite(value) and math.isfinite(base):
                        usual[key], expected[key] = float(base), float(value)
            out[team] = dict(team_id=team, opponent_id=rival, is_home=side == "home", team_games=counts[side],
                             opponent_games=counts[other], usual=usual, expected=expected, rest_days=self.rest_days.get(side),
                             back_to_back=self.rest.get(side), absent_player_ids=(), source="; ".join([self.model, *notes]))
        return out


# ----------------------------------------------------------------------------- piezas

def _naive(ts) -> pd.Timestamp:
    ts = pd.Timestamp(ts)
    return ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts


def rest_flag(cfg, tg: pd.DataFrame, team_id: int, start) -> Optional[bool]:
    """¿Jugó el día anterior (hora local)? None si no tiene partidos previos. Misma regla que el dossier de producción."""
    st = pd.to_datetime(tg.loc[tg["team_id"].astype(int) == int(team_id), "start_utc"])
    ts = _naive(start)
    prev = st[st < ts]
    if prev.empty:
        return None
    day = lambda x: x.tz_localize("UTC").tz_convert(cfg.timezone).date()  # noqa: E731
    return (day(ts) - day(prev.max())).days == 1


def rest_days(tg: pd.DataFrame, team_id: int, start) -> Optional[float]:
    """Días desde el partido anterior del equipo. None si no tiene partidos previos."""
    st = pd.to_datetime(tg.loc[tg["team_id"].astype(int) == int(team_id), "start_utc"])
    prev = st[st < _naive(start)]
    return None if prev.empty else float((_naive(start) - prev.max()).total_seconds() / 86400.0)


def counted(before: pd.DataFrame) -> pd.DataFrame:
    """Filas que cuentan: sin pretemporada (`in_model` = 1) y solo de la temporada más reciente, la misma regla de
    producción (`sports.compare.season_games`)."""
    t = before[pd.to_numeric(before["in_model"], errors="coerce") == 1]
    if "season_num" in t.columns and t["season_num"].notna().any():
        t = t[t["season_num"] == t["season_num"].max()]
    return t


def _with_rival(table: pd.DataFrame, col: str) -> pd.DataFrame:
    """Añade `opp_<col>` (lo del rival en el mismo partido) si falta y se puede sacar de la propia tabla."""
    name = f"opp_{col}"
    if name in table.columns or any(c not in table.columns for c in (col, "opp_id", "game_id", "team_id")):
        return table
    rival = table[["game_id", "team_id", col]].rename(columns={"team_id": "opp_id", col: name})
    return table.merge(rival, on=["game_id", "opp_id"], how="left")


def _last_games(played: pd.DataFrame, team_id: int, window: int) -> pd.DataFrame:
    mine = played[pd.to_numeric(played["team_id"], errors="coerce") == int(team_id)]
    return mine.sort_values("start_utc").tail(int(window))


def _missing_recent(played: pd.DataFrame, teams: Tuple[int, int], col: str, window: int) -> int:
    """En cuántos de sus últimos `window` partidos le falta `col` al equipo que peor está de los dos."""
    return max(int(pd.to_numeric(_last_games(played, t, window)[col], errors="coerce").isna().sum()) for t in teams)


def _usual(played: pd.DataFrame, team_id: int, window: int, columns: Dict[str, str]) -> Dict[str, float]:
    """Media simple de cada columna en los últimos `window` partidos del equipo (los que tienen el dato)."""
    last, out = _last_games(played, team_id, window), {}
    for key, col in columns.items():
        values = pd.to_numeric(last[col], errors="coerce").dropna() if col in last.columns else []
        if len(values):
            out[key] = float(values.mean())
    return out


def _stat_cfg(cfg, own: str, rival: str):
    """La configuración de producción apuntando a otra pareja de columnas (a favor, en contra)."""
    c = {**cfg.raw["compare"], "score_reg": [own, rival], "score_final": [own, rival]}
    return dataclasses.replace(cfg, raw={**cfg.raw, "compare": c})


def _count_pair(cfg, params: dict, before: pd.DataFrame, home_id: int, away_id: int, as_of, own: str, rival: str,
                dispersion: float, rest: dict, missing: str, mean_error: bool = True) -> Dict[str, CountDist]:
    """Lo esperado de una columna para los dos equipos con el método de producción. Sin dato: media vacía y el motivo.
    `mean_error`: guarda también el error estándar de esa media (el del método de producción)."""
    m = params["model"]
    name = m["name"]
    if own not in before.columns or rival not in before.columns:
        return {s: CountDist(None, dispersion, 0, name, missing) for s in ("home", "away")}
    usable = before.dropna(subset=[own, rival])
    p = project(_stat_cfg(cfg, own, rival), usable, home_id, away_id, as_of, float(m["half_life_games"]), float(m["k"]),
                walk=_NO_WALK, features=("b2b",), b2b_h=rest.get("home"), b2b_a=rest.get("away"), min_games=int(m["min_games"]))
    if p.status != "ok":
        note = missing if p.n_h == 0 or p.n_a == 0 else f"menos de {int(m['min_games'])} partidos con este dato"
        return {"home": CountDist(None, dispersion, p.n_h, name, note), "away": CountDist(None, dispersion, p.n_a, name, note)}
    se_h, se_a = (float(p.se_h), float(p.se_a)) if mean_error else (0.0, 0.0)
    return {"home": CountDist(max(float(p.mu_h), 0.05), dispersion, p.n_h, name, mean_se=se_h),
            "away": CountDist(max(float(p.mu_a), 0.05), dispersion, p.n_a, name, mean_se=se_a)}


def _recent_level(pair: Dict[str, CountDist], played: pd.DataFrame, col: str, as_of, days: int) -> Dict[str, CountDist]:
    """Lleva lo esperado al nivel de la liga en los últimos `days` días (la liga pita menos según avanza la temporada y
    el promedio de toda la temporada se queda alto). 0 días o pocos partidos en la ventana = sin ajuste."""
    if days <= 0 or col not in played.columns or pair["home"].mean is None:
        return pair
    values = pd.to_numeric(played[col], errors="coerce")
    recent = values[played["start_utc"] >= as_of - pd.Timedelta(days=days)].dropna()
    whole = float(values.mean())
    if len(recent) < MIN_LEVEL_ROWS or not whole > 0:
        return pair
    factor = float(recent.mean()) / whole
    note = f"nivel de la liga de los últimos {days} días (×{factor:.3f})"
    return {s: dataclasses.replace(d, mean=d.mean * factor, mean_se=d.mean_se * factor, note=note) for s, d in pair.items()}


def _rows_with(before: pd.DataFrame, columns: List[str]) -> int:
    """Filas equipo-partido que traen todas esas columnas."""
    return 0 if any(c not in before.columns for c in columns) else int(len(before.dropna(subset=columns)))


def _shares(before: pd.DataFrame, parts: List[str], whole: str, min_rows: int = 1) -> Optional[List[float]]:
    """Qué parte del total de la liga cae en cada columna (p. ej. goles de cada periodo sobre los goles del partido).
    None si no hay al menos `min_rows` filas equipo-partido con todas las columnas."""
    if _rows_with(before, [*parts, whole]) < max(int(min_rows), 1):
        return None
    d = before.dropna(subset=[*parts, whole])
    total = float(d[whole].sum())
    return [float(d[c].sum()) / total for c in parts] if total > 0 else None


# ----------------------------------------------------------------------------- el motor

def predict(cfg, params: dict, tg: pd.DataFrame, pg: Optional[pd.DataFrame], home_id: int, away_id: int, as_of, start=None,
            walk: Optional[pd.DataFrame] = None, starters: Tuple[Optional[int], Optional[int]] = (None, None)) -> TeamEngineResult:
    """Todo lo del partido local-visitante con lo jugado antes de `as_of`.

    `tg`: `team_game` de Gold, mejor si pasó por `team_features.add_team_features` (sin eso no hay intentos ni tiros
    por periodo, y el resultado lo dice). `pg`: `player_game` (filas de porteros) y `starters`: portero titular
    confirmado de cada equipo; solo sirven para el ajuste de portero que producción aplica a los goles.
    `start`: hora del partido para saber si alguno jugó ayer (por defecto `as_of`). `walk`: recorrido de producción ya
    hecho (`sports.compare.walk_simple`); None = se calcula."""
    as_of = _naive(as_of)
    m, disp, d = params["model"], params["dispersion"], cfg.raw["dossier"]
    home_id, away_id = int(home_id), int(away_id)
    before = tg.assign(start_utc=pd.to_datetime(tg["start_utc"]))
    before = before[before["start_utc"] < as_of]
    if walk is None:                            # el mismo recorrido que haría producción, una sola vez
        walk = walk_simple(cfg, before, float(d["half_life_games"]), float(d["k"]), features=tuple(d["features"]))
    elif len(walk) and "start_utc" in walk.columns:
        walk = walk[pd.to_datetime(walk["start_utc"]) < as_of]                      # nunca partidos de `as_of` en adelante
    when = start if start is not None else as_of
    rest = {"home": rest_flag(cfg, before, home_id, when), "away": rest_flag(cfg, before, away_id, when)}
    days = {"home": rest_days(before, home_id, when), "away": rest_days(before, away_id, when)}
    min_games = max(int(m["min_games"]), int(d.get("min_games_publish", 0) or 0))
    factors, notes = [], []
    seen = G._before(pg, as_of)                 # porteros con partidos antes de hoy (los que conoce producción)
    for team, gid in ((home_id, starters[0]), (away_id, starters[1])):
        factors.append(1.0 if gid is None else G.factor(pg, team, int(gid), as_of, float(d["goalie_k_shots"])))
        if gid is None:
            continue
        his = seen[seen["player_id"] == int(gid)]
        if his.empty:
            notes.append(f"portero {int(gid)} sin partidos esta temporada: los goles van sin ajuste de portero")
        elif not (his["team_id"].astype(float) == float(team)).any():
            notes.append(f"portero {int(gid)} sin partidos con el equipo {team}: su ajuste usa lo que hizo con otro equipo; "
                         "confirma que es el titular")
    goals = project(cfg, before, home_id, away_id, as_of, float(d["half_life_games"]), float(d["k"]), walk=walk,
                    features=tuple(d["features"]), b2b_h=rest["home"], b2b_a=rest["away"], min_games=min_games,
                    goalies=tuple(factors))
    # el valor de liga guardado en la configuración es para el dossier; aquí «por cuántos» se aprende de los partidos
    # anteriores (`margins`), para poder medirlo sin mirar adelante, y los goles quedan como los publicados
    goals = dataclasses.replace(goals, margin_shift=None, margin_games=0, margin_until=None)
    base = dict(model=m["name"], home_id=home_id, away_id=away_id, as_of=as_of, goals=goals, rest=rest, rest_days=days,
                notes=tuple(notes))
    if goals.status != "ok":
        reason = (f"menos de {min_games} partidos de alguno de los dos equipos: sin probabilidad" if goals.status == "muestra_insuficiente"
                  else "no hay partidos anteriores")
        return TeamEngineResult(status=goals.status, reason=reason, **base)

    before = _with_rival(before, "pp_opps")     # las superioridades del rival no necesitan la jugada a jugada
    played = counted(before)                    # sin pretemporada y solo la temporada actual, como producción
    teams, name = (home_id, away_id), m["name"]
    rival_sog = "opp_sog" if "opp_sog" in played.columns else "shots_against"
    no_pbp = "sin jugada a jugada: falta este dato"
    count = lambda own, rival, dsp, why, se=True: _count_pair(cfg, params, before, home_id, away_id, as_of, own, rival, float(dsp), rest, why, se)  # noqa: E731
    shots = count("sog", rival_sog, disp["sog"], "faltan los tiros a puerta en los datos")
    attempts = count("att", "opp_att", disp["attempts"], no_pbp)
    pp = _recent_level(count("pp_opps", "opp_pp_opps", disp["pp_chances"], "faltan las superioridades en los datos", False), played,
                       "pp_opps", as_of, int(params.get("pp_chances", {}).get("level_window_days", 0)))

    # jugada a jugada que falta: el siguiente modelo más simple, y la nota lo dice
    window, allowed = int(params["play_by_play"]["recent_games"]), int(params["play_by_play"]["max_missing"])
    gap = lambda col: (f"faltan los datos jugada a jugada de {_missing_recent(played, teams, col, window)} de los últimos {window} "  # noqa: E731
                       "partidos de uno de los equipos") if col in played.columns and _missing_recent(played, teams, col, window) else ""
    ratio = None                                # intentos por tiro a puerta de la liga, si hace falta el respaldo
    if "att" in played.columns and shots["home"].mean is not None:
        short, late = attempts["home"].mean is None, _missing_recent(played, teams, "att", window)
        if short or late > allowed:
            known = played.dropna(subset=["att", "sog"])
            if len(known) >= MIN_LEVEL_ROWS and float(known["sog"].sum()) > 0:
                ratio = float(known["att"].sum()) / float(known["sog"].sum())
                why = f"menos de {int(m['min_games'])} partidos con jugada a jugada de uno de los equipos" if short else gap("att")
                note = f"{why}: se usan los tiros a puerta esperados × los intentos por tiro a puerta de la liga ({ratio:.2f})"
                attempts = {s: CountDist(shots[s].mean * ratio, float(disp["attempts"]), shots[s].n,
                                         f"{name}: tiros a puerta × relación de la liga", note, mean_se=shots[s].mean_se * ratio)
                            for s in ("home", "away")}
        elif late:
            note = f"{gap('att')}: la media sale de los partidos que sí los tienen"
            attempts = {s: dataclasses.replace(x, note=note) for s, x in attempts.items()}

    goal_share = _shares(played, [f"p{p}" for p in PERIODS], "goals_reg")
    period_goals = {p: (goals.mu_h * goal_share[i], goals.mu_a * goal_share[i]) for i, p in enumerate(PERIODS)} if goal_share else {}
    by_period = [f"sog_p{p}" for p in PERIODS]
    shot_share = _shares(played, by_period, "sog", MIN_LEVEL_ROWS)      # de la jugada a jugada: pocas filas no dan un reparto
    period_shots, period_note = {}, ""
    if shots["home"].mean is None:
        period_note = shots["home"].note
    elif not shot_share:
        have = _rows_with(played, [*by_period, "sog"])
        period_note = no_pbp if have == 0 else (f"jugada a jugada de solo {have} filas equipo-partido de la liga (hacen falta "
                                                f"{MIN_LEVEL_ROWS}): no hay reparto por periodo del que fiarse")
    if shot_share and shots["home"].mean is not None:
        old = gap("sog_p1")
        note = f"{old}: el reparto por periodo es el de la liga en los partidos que sí los tienen" if old else ""
        for i, p in enumerate(PERIODS):
            period_shots[p] = {s: CountDist(shots[s].mean * shot_share[i], float(disp[f"sog_p{p}"]), shots[s].n, name, note,
                                            mean_se=shots[s].mean_se * shot_share[i])
                               for s in ("home", "away")}

    # lo habitual de cada equipo para el motor de patinadores (media simple de sus últimos partidos)
    columns = {"sog": "sog", "attempts": "att", "goals": cfg.raw["compare"]["score_reg"][0], "pp_chances": "pp_opps"}
    usual = {s: _usual(played, team, int(params["environment"]["usual_window_games"]), columns)
             for s, team in (("home", home_id), ("away", away_id))}
    if ratio is not None:                       # con el respaldo, lo habitual se hace igual que lo esperado
        for values in usual.values():
            values.pop("attempts", None)
            if "sog" in values:
                values["attempts"] = values["sog"] * ratio

    margins = (margin_dist(goals, walk, params["margins"], name)
               if cfg.raw["compare"].get("evaluate_totals_on") == "regulation" else None)
    return TeamEngineResult(status="ok", reason="", shots=shots, attempts=attempts, pp_chances=pp, period_goals=period_goals,
                            period_shots=period_shots, period_shots_note=period_note, margins=margins, usual=usual, **base)


def goal_prob(res: TeamEngineResult, family: str, scope: str, side: str, line: Optional[float] = None) -> Optional[float]:
    """Probabilidad de un mercado de goles. Partido y 60 minutos: la de producción; en el hándicap, con «por cuántos»
    corregido con lo aprendido en `res.margins` (el mismo cálculo publicado, así la línea entera devuelve la apuesta
    igual que allí). Periodos (`p1`, `p2`, `p3`): Poisson independiente con lo esperado del periodo. None si no hay
    modelo o muestra."""
    if res.status != "ok":
        return None
    if scope not in PERIOD_SCOPES:
        if family == "spread" and res.margins is not None:
            return market_prob(dataclasses.replace(res.goals, margin_shift=res.margins.shift), family, scope, side, line)
        return market_prob(res.goals, family, scope, side, line)
    means = res.period_goals.get(PERIOD_SCOPES[scope])
    if means is None:
        return None
    x = np.arange(MAX_PERIOD_GOALS + 1)
    grid = np.outer(poisson.pmf(x, max(means[0], 0.01)), poisson.pmf(x, max(means[1], 0.01)))
    grid = grid / grid.sum()
    h, a = np.indices(grid.shape)
    if family == "match_3way":
        mask = {"home": h > a, "draw": h == a, "away": h < a}.get(side)
        return None if mask is None else float(grid[mask].sum())
    if family == "spread" and line is not None:
        home_line = line if side == "home" else -line
        cover = float(grid[(h - a + home_line) > 0].sum())
        return cover if side == "home" else 1.0 - cover if side == "away" else None
    if family in ("total", "team_total_home", "team_total_away") and line is not None:
        value = h + a if family == "total" else h if family == "team_total_home" else a
        over = float(grid[value > line].sum())
        return over if side == "over" else 1.0 - over if side == "under" else None
    return None
