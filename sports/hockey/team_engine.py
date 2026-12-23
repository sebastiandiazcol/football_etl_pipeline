"""Motor de equipos de NHL: tiros a puerta, atajadas por portero, periodos y el entorno para el motor de jugadores.

Qué hace, en palabras llanas:
- Goles del partido: son los de producción (`sports.simple_model.project`), sin tocar. Nada de lo probado los mejoró.
- Tiros a puerta, intentos de tiro y superioridades de cada equipo: el mismo método de producción (promedio reciente
  del equipo, corregido por el rival y acercado a la liga) aplicado a esas columnas, más la forma de la curva medida
  para cada mercado (cuánto se abren los resultados alrededor de lo esperado). Las superioridades se llevan además al
  nivel de la liga de los últimos 30 días, porque se pitan menos según avanza la temporada.
- Atajadas del portero: tiros esperados del rival × su % de atajadas acercado a la liga, un escenario por cada portero
  que puede salir, con el riesgo de que lo cambien a mitad de partido.
- Periodos: lo esperado del partido repartido con la parte que le toca a cada periodo en la liga.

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
class SaveScenario:
    """Atajadas de un portero si sale de titular."""
    goalie_id: int
    name: str
    confirmed: bool                             # True si quien llama dijo que este es el titular
    recent_starts: int                          # titularidades en los últimos partidos del equipo (ventana del TOML)
    shots_before: int                           # tiros que le han hecho esta temporada
    save_pct: float                             # su % de atajadas acercado a la liga
    mean_full: float                            # atajadas esperadas si juega el partido entero
    p_replaced: float                           # probabilidad de que lo cambien
    replaced_ratio: float                       # qué parte de sus atajadas hace cuando lo cambian
    mean: float                                 # atajadas esperadas contando ese riesgo
    dispersion: float
    replaced_dispersion: float
    model: str
    note: str = ""

    def over(self, line: float) -> float:
        full = count_over(self.mean_full, self.dispersion, line)
        short = count_over(self.mean_full * self.replaced_ratio, self.replaced_dispersion, line)
        return (1.0 - self.p_replaced) * full + self.p_replaced * short


@dataclass(frozen=True)
class TeamEngineResult:
    status: str                                 # ok | muestra_insuficiente | sin_datos
    reason: str
    model: str
    home_id: int
    away_id: int
    as_of: pd.Timestamp
    goals: Projection                           # la proyección de producción, sin cambios
    shots: Dict[str, CountDist] = field(default_factory=dict)            # "home" / "away"
    attempts: Dict[str, CountDist] = field(default_factory=dict)
    pp_chances: Dict[str, CountDist] = field(default_factory=dict)
    period_goals: Dict[int, Tuple[float, float]] = field(default_factory=dict)       # periodo -> (local, visitante)
    period_shots: Dict[int, Dict[str, CountDist]] = field(default_factory=dict)
    saves: Dict[str, List[SaveScenario]] = field(default_factory=dict)
    rest: Dict[str, Optional[bool]] = field(default_factory=dict)        # ¿jugó ayer? None = sin partidos previos
    league_save_pct: Optional[float] = None
    empty_net_rate: float = 0.0                 # goles a portería vacía que recibe un equipo por partido (liga)
    margins: Optional[MarginDist] = None        # por cuántos goles se gana (hándicap, «gana por uno exacto»)

    def environment(self) -> dict:
        """Lo que necesita el motor de jugadores, en un solo objeto."""
        ok = self.status == "ok"
        block = lambda d: {s: d[s].summary() for s in ("home", "away")} if ok and d else None  # noqa: E731
        return dict(status=self.status, reason=self.reason, model=self.model, home_id=self.home_id, away_id=self.away_id,
                    shots=block(self.shots), attempts=block(self.attempts), pp_chances=block(self.pp_chances),
                    goals=dict(home=self.goals.mu_h, away=self.goals.mu_a) if ok else None,
                    rest=dict(home_b2b=self.rest.get("home"), away_b2b=self.rest.get("away")))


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


def _shares(before: pd.DataFrame, parts: List[str], whole: str) -> Optional[List[float]]:
    """Qué parte del total de la liga cae en cada columna (p. ej. goles de cada periodo sobre los goles del partido)."""
    if any(c not in before.columns for c in [*parts, whole]):
        return None
    d = before.dropna(subset=[*parts, whole])
    total = float(d[whole].sum())
    return [float(d[c].sum()) / total for c in parts] if len(d) and total > 0 else None


def _goalie_rows(pg: Optional[pd.DataFrame], as_of) -> pd.DataFrame:
    cols = ["game_id", "team_id", "player_id", "name", "start_utc", "started", "saves", "shots_against"]
    if pg is None or pg.empty or any(c not in pg.columns for c in [*cols, "is_goalie"]):
        return pd.DataFrame(columns=cols)
    g = pg[pd.to_numeric(pg["is_goalie"], errors="coerce") == 1]
    if "in_model" in g.columns:
        g = g[pd.to_numeric(g["in_model"], errors="coerce") == 1]
    g = g.assign(start_utc=pd.to_datetime(g["start_utc"]), saves=pd.to_numeric(g["saves"], errors="coerce"),
                 shots_against=pd.to_numeric(g["shots_against"], errors="coerce"),
                 started=pd.to_numeric(g["started"], errors="coerce").fillna(0))
    return g[g["start_utc"] < _naive(as_of)].dropna(subset=["saves", "shots_against"])[cols]


def replacement_profile(g: pd.DataFrame, s: dict) -> Tuple[float, float]:
    """(probabilidad de que cambien al titular, parte de sus atajadas que hace entonces), con los partidos de `g`.

    Cambiado = otro portero del equipo recibió algún tiro en ese partido. Con pocos partidos pesan los valores de
    partida del TOML."""
    starts = g[g["started"] == 1].drop_duplicates(["game_id", "team_id"])
    others = g[g["started"] != 1].groupby(["game_id", "team_id"])["shots_against"].sum()
    faced_by_others = others.reindex(pd.MultiIndex.from_frame(starts[["game_id", "team_id"]])).fillna(0.0).to_numpy()
    replaced = faced_by_others >= 1
    n, n_rep = len(starts), int(replaced.sum())
    rate = (n_rep + float(s["replaced_prior_games"]) * float(s["replaced_rate_prior"])) / (n + float(s["replaced_prior_games"]))
    saves = starts["saves"].to_numpy(float)
    full = saves[~replaced].mean() if (~replaced).any() else float("nan")
    seen = saves[replaced].mean() / full if n_rep and full and full > 0 else float(s["replaced_ratio_prior"])
    w = float(s["replaced_ratio_prior_games"])
    ratio = (n_rep * seen + w * float(s["replaced_ratio_prior"])) / (n_rep + w)
    return float(rate), float(ratio)


def _saves(params: dict, g: pd.DataFrame, team_id: int, rival_shots: CountDist, starter: Optional[int],
           league_sv: float, empty_net: Optional[float], profile: Tuple[float, float]) -> List[SaveScenario]:
    """Un escenario por portero que puede salir (o solo el confirmado)."""
    if rival_shots.mean is None:
        return []
    s, name = params["saves"], params["model"]["name"]
    mine = g[g["team_id"].astype(float) == float(team_id)].sort_values("start_utc")
    last_games = mine.drop_duplicates("game_id", keep="last")["game_id"].tail(int(s["goalie_window_games"]))
    recent = mine[mine["game_id"].isin(last_games) & (mine["started"] == 1)].groupby("player_id").size()
    ids = [int(starter)] if starter is not None else [int(i) for i in recent.sort_values(ascending=False).index]
    totals = g.groupby("player_id")[["saves", "shots_against"]].sum()
    names = g.drop_duplicates("player_id", keep="last").set_index("player_id")["name"]
    rate, ratio = profile
    k = float(s["k_shots"])
    faced = max(rival_shots.mean - (empty_net or 0.0), 0.1)
    out = []
    for gid in ids:
        stopped, shots = (float(totals.loc[gid, "saves"]), float(totals.loc[gid, "shots_against"])) if gid in totals.index else (0.0, 0.0)
        sv = (stopped + k * league_sv) / (shots + k)
        notes = []
        if shots <= 0:
            notes.append("portero sin historial esta temporada: se usa el % de atajadas de la liga")
        if empty_net is None:
            notes.append("sin jugada a jugada: no se descuentan los goles a portería vacía")
        full = faced * sv
        out.append(SaveScenario(goalie_id=gid, name=str(names.get(gid, "")), confirmed=starter is not None,
                                recent_starts=int(recent.get(gid, 0)), shots_before=int(shots), save_pct=float(sv), mean_full=float(full),
                                p_replaced=rate, replaced_ratio=ratio, mean=float(full * (1.0 - rate + rate * ratio)),
                                dispersion=rival_shots.dispersion, replaced_dispersion=float(s["replaced_dispersion"]),
                                model=name, note="; ".join(notes)))
    return out


# ----------------------------------------------------------------------------- el motor

def predict(cfg, params: dict, tg: pd.DataFrame, pg: Optional[pd.DataFrame], home_id: int, away_id: int, as_of, start=None,
            walk: Optional[pd.DataFrame] = None, starters: Tuple[Optional[int], Optional[int]] = (None, None)) -> TeamEngineResult:
    """Todo lo del partido local-visitante con lo jugado antes de `as_of`.

    `tg`: `team_game` de Gold, mejor si pasó por `team_features.add_team_features` (sin eso no hay intentos, tiros por
    periodo ni descuento de portería vacía, y el resultado lo dice). `pg`: `player_game` (filas de porteros).
    `start`: hora del partido para saber si alguno jugó ayer (por defecto `as_of`). `walk`: recorrido de producción ya
    hecho (`sports.compare.walk_simple`); None = se calcula. `starters`: portero titular confirmado de cada equipo."""
    as_of = _naive(as_of)
    m, disp, d = params["model"], params["dispersion"], cfg.raw["dossier"]
    home_id, away_id = int(home_id), int(away_id)
    before = tg.assign(start_utc=pd.to_datetime(tg["start_utc"]))
    before = before[before["start_utc"] < as_of]
    if walk is None:                            # el mismo recorrido que haría producción, una sola vez
        walk = walk_simple(cfg, before, float(d["half_life_games"]), float(d["k"]), features=tuple(d["features"]))
    elif len(walk) and "start_utc" in walk.columns:
        walk = walk[pd.to_datetime(walk["start_utc"]) < as_of]                      # nunca partidos de `as_of` en adelante
    rest = {"home": rest_flag(cfg, before, home_id, start if start is not None else as_of),
            "away": rest_flag(cfg, before, away_id, start if start is not None else as_of)}
    min_games = max(int(m["min_games"]), int(d.get("min_games_publish", 0) or 0))
    factors = tuple(1.0 if gid is None else G.factor(pg, team, int(gid), as_of, float(d["goalie_k_shots"]))
                    for team, gid in ((home_id, starters[0]), (away_id, starters[1])))
    goals = project(cfg, before, home_id, away_id, as_of, float(d["half_life_games"]), float(d["k"]), walk=walk,
                    features=tuple(d["features"]), b2b_h=rest["home"], b2b_a=rest["away"], min_games=min_games, goalies=factors)
    base = dict(model=m["name"], home_id=home_id, away_id=away_id, as_of=as_of, goals=goals, rest=rest)
    if goals.status != "ok":
        reason = (f"menos de {min_games} partidos de alguno de los dos equipos: sin probabilidad" if goals.status == "muestra_insuficiente"
                  else "no hay partidos anteriores")
        return TeamEngineResult(status=goals.status, reason=reason, **base)

    played = before[pd.to_numeric(before["in_model"], errors="coerce") == 1]
    rival_sog = "opp_sog" if "opp_sog" in played.columns else "shots_against"
    no_pbp = "sin jugada a jugada: falta este dato"
    count = lambda own, rival, dsp, why, se=True: _count_pair(cfg, params, before, home_id, away_id, as_of, own, rival, float(dsp), rest, why, se)  # noqa: E731
    shots = count("sog", rival_sog, disp["sog"], "faltan los tiros a puerta en los datos")
    attempts = count("att", "opp_att", disp["attempts"], no_pbp)
    pp = _recent_level(count("pp_opps", "opp_pp_opps", disp["pp_chances"], "faltan las superioridades en los datos", False), played,
                       "pp_opps", as_of, int(params.get("pp_chances", {}).get("level_window_days", 0)))

    goal_share = _shares(played, [f"p{p}" for p in PERIODS], "goals_reg")
    period_goals = {p: (goals.mu_h * goal_share[i], goals.mu_a * goal_share[i]) for i, p in enumerate(PERIODS)} if goal_share else {}
    shot_share = _shares(played, [f"sog_p{p}" for p in PERIODS], "sog")
    period_shots = {}
    if shot_share and shots["home"].mean is not None:
        for i, p in enumerate(PERIODS):
            period_shots[p] = {s: CountDist(shots[s].mean * shot_share[i], float(disp[f"sog_p{p}"]), shots[s].n, m["name"],
                                            mean_se=shots[s].mean_se * shot_share[i])
                               for s in ("home", "away")}

    g = _goalie_rows(pg, as_of)
    faced_total = float(g["shots_against"].sum()) if len(g) else 0.0
    league_sv = float(g["saves"].sum()) / faced_total if faced_total > 0 else None
    en = played["opp_en_for"].dropna() if "opp_en_for" in played.columns else pd.Series(dtype=float)
    empty_net = float(en.mean()) if len(en) else None
    saves = {}
    if league_sv is not None:
        profile = replacement_profile(g, params["saves"])
        saves = {"home": _saves(params, g, home_id, shots["away"], starters[0], league_sv, empty_net, profile),
                 "away": _saves(params, g, away_id, shots["home"], starters[1], league_sv, empty_net, profile)}
    margins = (margin_dist(goals, walk, params["margins"], m["name"])
               if cfg.raw["compare"].get("evaluate_totals_on") == "regulation" else None)
    return TeamEngineResult(status="ok", reason="", shots=shots, attempts=attempts, pp_chances=pp, period_goals=period_goals,
                            period_shots=period_shots, saves=saves, league_save_pct=league_sv, empty_net_rate=empty_net or 0.0,
                            margins=margins, **base)


def goal_prob(res: TeamEngineResult, family: str, scope: str, side: str, line: Optional[float] = None) -> Optional[float]:
    """Probabilidad de un mercado de goles. Partido y 60 minutos: la de producción, salvo el hándicap, que sale de los
    márgenes corregidos (`res.margins`). Periodos (`p1`, `p2`, `p3`): Poisson independiente con lo esperado del
    periodo. None si no hay modelo o muestra."""
    if res.status != "ok":
        return None
    if scope not in PERIOD_SCOPES:
        if family == "spread" and line is not None and res.margins is not None and side in ("home", "away"):
            return res.margins.cover(side, line, scope)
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
