# sports/hockey/skater_engine.py
"""Motor de patinadores NHL: cuánto se espera de cada jugador de campo en un partido, y con qué probabilidad pasa una línea.

Entra la tabla de `sports.hockey.skater_features.skater_table` con los partidos ANTERIORES al que se quiere proyectar
(quien llama decide el corte; aquí no se mira ninguna fecha). Sale, por jugador y estadística (tiros a puerta,
bloqueos, puntos, asistencias, golpes, goles): la media, la distribución del conteo, la probabilidad de pasar
cualquier línea, un intervalo, los partidos usados y el nombre del modelo con el porqué.

La cuenta, paso a paso:

1. Tasa por minuto. De cada jugador se toman sus últimos `max_games` partidos. Sus tasas por minuto (tiros a puerta,
   tiros fallados, tiros bloqueados, goles, asistencias, bloqueos, golpes...) forman un vector, y ese vector se acerca
   a la media de su posición TODO JUNTO: cuánto se acerca cada número depende de los minutos jugados (pocos minutos:
   casi la media de la posición) y de cómo se mueven juntas las estadísticas entre jugadores (quien intenta muchos
   tiros suele tirar más a puerta aunque en pocos partidos no se haya visto). Esa relación entre estadísticas se mide
   con todos los jugadores de la posición y se resume en `rank` rasgos más lo propio de cada estadística. Es un Bayes
   empírico multivariante: tasa = media + S (S + D)^-1 (observado - media), con S la covarianza entre jugadores y D el
   ruido de conteo del jugador (media / minutos).
2. Minutos esperados: media de sus partidos anteriores con más peso a los recientes.
3. Entorno del partido (`GameContext`): lo que se espera hoy del equipo dividido por lo que suele hacer. Por defecto
   solo mueve lo que la medición mostró que ayuda; el motor de equipos puede sustituirlo.
4. Media = tasa x minutos x entorno. Conteo: Poisson, o binomial negativa con un alfa por mercado y posición.

Si falta algo se usa el modelo más simple que siga y se dice: sin jugada a jugada, el vector de la caja; con pocos
jugadores para medir la relación entre estadísticas, la contracción simple de cada estadística hacia su posición.
Con menos de `min_games` partidos (del jugador o de un equipo) hay media pero no probabilidad.

Cómo son las posiciones (paso 1) hay que medirlo con la liga entera. Para no cargar todas sus filas en cada análisis,
eso se calcula aparte (`league_reference`), cabe en un JSON de pocos kB (`LeagueReference`) y se le pasa al motor
junto con los partidos de los jugadores de los dos equipos: da lo mismo que con la liga entera.

Desde la app, un partido se proyecta con `game_projections`: los dos equipos, cada jugador con el entorno del suyo.
"""
from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from scipy.stats import nbinom, poisson

from sports.config import CONFIG_DIR

STATS = ("sog", "blocks", "points", "assists", "hits", "goals")
PARTS = {"points": ("goals", "assists")}                    # puntos = goles + asistencias, cada tasa por su lado
DRIVER = {"sog": "sog", "goals": "goals", "assists": "goals", "points": "goals", "blocks": "blocks", "hits": "hits"}
DRIVER_COLUMNS = {"sog": "sog", "goals": "goals_final", "blocks": "blocks", "hits": "hits", "pp_chances": "pp_opps"}
POSITIONS = ("F", "D")
ORDER = ["start_utc", "game_id", "team_id", "player_id"]
Z90 = 1.645


# ----------------------------------------------------------------------------- parámetros

@dataclass(frozen=True)
class SkaterParams:
    """Parámetros del motor (`config/sports/nhl_players.toml`). `variant`: «joint» (normal) o «simple» (para medir)."""
    name: str
    max_games: int
    min_games: int
    minutes_half_life: float
    components_pbp: Tuple[str, ...]
    components_box: Tuple[str, ...]
    use_minutes: bool
    rank: Optional[int]
    min_minutes: float
    min_players: int
    min_teams: int
    rate_floor: float
    simple_k: Mapping[str, float]
    opponent_k: float
    context: Mapping[str, Tuple[str, ...]]
    dispersion: Mapping[str, Mapping[str, float]]
    lines: Mapping[str, Tuple[float, ...]]
    display: Tuple[str, ...]                # mercados validados para mostrarse
    held_back: Tuple[str, ...]              # mercados que se calculan pero todavía no se muestran
    variant: str = "joint"


def load_params(path=None) -> SkaterParams:
    """Lee `config/sports/nhl_players.toml` (u otro archivo con la misma forma). ValueError si las dos listas de
    mercados (`display` y `held_back`) no reparten las seis estadísticas, cada una en una sola lista."""
    with open(path or CONFIG_DIR / "nhl_players.toml", "rb") as fh:
        d = tomllib.load(fh)
    j, c = d["joint"], d["context"]
    display, held_back = tuple(d["markets"]["display"]), tuple(d["markets"]["held_back"])
    wrong = sorted(s for s in set(STATS) | set(display) | set(held_back) if (display + held_back).count(s) != 1 or s not in STATS)
    if wrong:
        raise ValueError(f"[markets] de {path or 'nhl_players.toml'}: cada mercado va en una sola lista y solo los de {STATS}; "
                         f"revisar {wrong}")
    return SkaterParams(
        display=display, held_back=held_back,
        name=str(d["name"]), max_games=int(d["window"]["max_games"]), min_games=int(d["window"]["min_games"]),
        minutes_half_life=float(d["minutes"]["half_life_games"]),
        components_pbp=tuple(j["components_pbp"]), components_box=tuple(j["components_box"]),
        use_minutes=bool(j["use_minutes"]), rank=int(j["rank"]) or None, min_minutes=float(j["min_minutes"]),
        min_players=int(j["min_players"]), min_teams=int(j["min_teams"]), rate_floor=float(j["rate_floor"]),
        simple_k={k: float(v) for k, v in d["simple"]["k_minutes"].items()}, opponent_k=float(c["opponent_k"]),
        context={k: tuple(v) for k, v in c["factors"].items()},
        dispersion={k: {pos: float(a) for pos, a in v.items()} for k, v in d["dispersion"].items()},
        lines={k: tuple(float(x) for x in v) for k, v in d["lines"].items()})


# ----------------------------------------------------------------------------- contracción conjunta

@dataclass(frozen=True)
class Prior:
    """Cómo son los jugadores de una posición: media de cada tasa por minuto (y de los minutos por partido, al final,
    si `use_minutes`), covarianza entre jugadores y cuánto varían los minutos de un jugador de un partido a otro."""
    components: Tuple[str, ...]
    mean: np.ndarray
    cov: np.ndarray
    minutes_var: float
    use_minutes: bool
    players: int


def _psd(m: np.ndarray, floor: float = 1e-12) -> np.ndarray:
    w, v = np.linalg.eigh((m + m.T) / 2.0)
    return (v * np.clip(w, floor, None)) @ v.T


def _low_rank(cov: np.ndarray, rank: int) -> np.ndarray:
    """Deja `rank` rasgos comunes y lo propio de cada estadística: las varianzas no cambian, las relaciones se alisan."""
    scale = np.sqrt(np.diag(cov))
    w, v = np.linalg.eigh(cov / np.outer(scale, scale))
    top = np.argsort(w)[::-1][:rank]
    common = (v[:, top] * w[top]) @ v[:, top].T
    return (common + np.diag(np.clip(1.0 - np.diag(common), 0.0, None))) * np.outer(scale, scale)


def fit_prior(counts, minutes, games, minutes_sq, components: Sequence[str], *, use_minutes: bool = True,
              rank: Optional[int] = 2, min_minutes: float = 100.0, min_players: int = 30) -> Optional[Prior]:
    """Media y covarianza entre jugadores de las tasas por minuto, por momentos y pesando por minutos.

    Una fila por jugador: `counts` (jugadores x estadísticas), `minutes`, `games` y `minutes_sq` (suma de los minutos
    de cada partido al cuadrado). A la covarianza observada se le resta el ruido de conteo esperado (Poisson) para
    quedarse con la diferencia real entre jugadores. None si hay menos de `min_players` con `min_minutes`."""
    counts, minutes = np.asarray(counts, float), np.asarray(minutes, float)
    games, minutes_sq = np.asarray(games, float), np.asarray(minutes_sq, float)
    keep = minutes >= min_minutes
    if int(keep.sum()) < min_players:
        return None
    c, m, n, m2 = counts[keep], minutes[keep], games[keep], minutes_sq[keep]
    weight = m / m.sum()
    mean = c.sum(axis=0) / m.sum()
    observed = c / m[:, None]
    noise = mean * (weight / m).sum()
    per_game = m / n
    minutes_var = float(max((m2 - n * per_game ** 2).sum(), 0.0) / max((n - 1.0).sum(), 1.0))
    if use_minutes:
        observed = np.column_stack([observed, per_game])
        mean = np.r_[mean, (weight * per_game).sum()]
        noise = np.r_[noise, minutes_var * (weight / n).sum()]
    dev = observed - mean
    cov = _psd((weight[:, None] * dev).T @ dev - np.diag(noise))
    if rank and rank < len(mean):
        cov = _low_rank(cov, int(rank))
    return Prior(tuple(components), mean, cov, minutes_var, bool(use_minutes), int(keep.sum()))


def shrink(prior: Prior, counts, minutes: float, games: float) -> Tuple[np.ndarray, np.ndarray]:
    """Tasas del jugador acercadas a su posición en conjunto: (media, covariancia de lo que aún no se sabe de él)."""
    k = len(prior.components)
    observed = np.asarray(counts, float) / minutes
    noise = prior.mean[:k] / minutes
    if prior.use_minutes:
        observed = np.r_[observed, minutes / games]
        noise = np.r_[noise, prior.minutes_var / games]
    total = prior.cov + np.diag(noise + 1e-15)
    try:
        gain = prior.cov @ np.linalg.inv(total)
    except np.linalg.LinAlgError:
        gain = prior.cov @ np.linalg.pinv(total)
    return prior.mean + gain @ (observed - prior.mean), prior.cov - gain @ prior.cov


# ----------------------------------------------------------------------------- probabilidad

def prob_over(mean, line: float, alpha=0.0):
    """P(conteo > línea): Poisson, o binomial negativa con varianza media + alfa·media² donde alfa > 0. Vectorizada."""
    mu = np.clip(np.asarray(mean, float), 1e-9, None)
    a = np.broadcast_to(np.asarray(alpha, float), mu.shape)
    k = math.floor(line)
    safe = np.where(a > 0, a, 1.0)
    return np.where(a > 0, nbinom.sf(k, 1.0 / safe, 1.0 / (1.0 + safe * mu)), poisson.sf(k, mu))


def fit_dispersion(y, mean) -> float:
    """Alfa de la binomial negativa (varianza = media + alfa·media²) por máxima verosimilitud con TODA la muestra que
    se le pase (un mercado y una posición). 0.0 si Poisson explica igual de bien."""
    y, mu = np.asarray(y, float), np.clip(np.asarray(mean, float), 1e-9, None)
    if len(y) == 0:
        return 0.0
    fit = minimize_scalar(lambda a: -nbinom.logpmf(y, 1.0 / a, 1.0 / (1.0 + a * mu)).sum(), bounds=(1e-4, 3.0),
                          method="bounded", options={"xatol": 1e-4})
    return float(fit.x) if fit.fun < -poisson.logpmf(y, mu).sum() else 0.0


@dataclass(frozen=True)
class Projection:
    """Lo que el motor dice de un jugador y una estadística. Sin `publishable` no hay probabilidad (regla de los 15)."""
    player_id: int
    name: Optional[str]
    position: Optional[str]
    stat: str
    mean: Optional[float]
    mean_interval: Optional[Tuple[float, float]]     # intervalo aproximado del 90 % de la MEDIA (tasa y minutos)
    alpha: float                                     # 0 = Poisson
    expected_minutes: Optional[float]
    multiplier: float                                # entorno del partido aplicado
    games_used: int
    model: str
    why: str
    publishable: bool
    display: bool = False                            # el mercado está validado para mostrarse (`[markets] display`)

    def _dist(self):
        if self.alpha > 0:
            return nbinom(1.0 / self.alpha, 1.0 / (1.0 + self.alpha * self.mean))
        return poisson(self.mean)

    def prob_over(self, line: float) -> Optional[float]:
        """Probabilidad de pasar la línea (más de `line`); None si no se puede publicar."""
        if not self.publishable or self.mean is None:
            return None
        return float(prob_over(self.mean, line, self.alpha))

    def prob_interval(self, line: float) -> Optional[Tuple[float, float]]:
        """La probabilidad de pasar la línea con la media en cada extremo de su intervalo del 90 % (aproximado, como
        él): lo que acompaña a la probabilidad en el dossier. None si no se puede publicar."""
        if not self.publishable or self.mean is None or self.mean_interval is None:
            return None
        low, high = self.mean_interval
        return float(prob_over(low, line, self.alpha)), float(prob_over(high, line, self.alpha))

    def pmf(self, max_count: Optional[int] = None) -> Optional[np.ndarray]:
        """Probabilidad de cada conteo 0, 1, 2...; None si no se puede publicar."""
        if not self.publishable or self.mean is None:
            return None
        d = self._dist()
        top = int(max_count) if max_count is not None else int(max(d.ppf(1.0 - 1e-9), 10))
        return d.pmf(np.arange(top + 1))

    def count_interval(self, level: float = 0.90) -> Optional[Tuple[int, int]]:
        """Entre qué conteos cae el partido con probabilidad de al menos `level`."""
        if not self.publishable or self.mean is None:
            return None
        d = self._dist()
        return int(d.ppf((1.0 - level) / 2.0)), int(d.ppf(1.0 - (1.0 - level) / 2.0))


# ----------------------------------------------------------------------------- entorno del partido

@dataclass(frozen=True)
class GameContext:
    """Todo lo que el motor de jugadores necesita saber del partido, para UN equipo (la costura con el motor de equipos).

    `usual` es lo que el equipo suele hacer por partido y `expected` lo que se espera HOY, con las mismas claves:
    `sog` (tiros a puerta), `attempts` (intentos de tiro), `goals`, `blocks`, `hits`, `pp_chances` (superioridades).
    El motor multiplica la media de cada jugador por esperado / habitual de la clave que mueve su estadística
    (`DRIVER`); una clave que falte no cambia nada. Descanso y bajas viajan aquí para quien los quiera usar: hoy no
    mueven la media (medido: no mejoraban)."""
    team_id: int
    opponent_id: int
    is_home: bool
    team_games: int
    opponent_games: int
    usual: Mapping[str, float]
    expected: Mapping[str, float]
    rest_days: Optional[float] = None
    back_to_back: Optional[bool] = None
    absent_player_ids: Tuple[int, ...] = ()
    source: str = "a mano"

    def multiplier(self, driver: str) -> float:
        usual, expected = self.usual.get(driver), self.expected.get(driver)
        if usual is None or expected is None or not (np.isfinite(usual) and np.isfinite(expected)) or usual <= 0:
            return 1.0
        return float(expected) / float(usual)


def counted_games(team_games: pd.DataFrame) -> pd.DataFrame:
    """Filas de Gold `team_game` que cuentan para el modelo: sin pretemporada (`in_model` = 1) y solo de la temporada
    más reciente. Es la regla del dossier de hoy (`sports.dossier._team_rows`) y la de la medición
    (`sports.compare.season_games`): quien pasa Gold tal cual recibe lo mismo que quien filtra antes. Una tabla sin
    esas columnas se devuelve entera."""
    t = team_games
    if "in_model" in t.columns:
        t = t[pd.to_numeric(t["in_model"], errors="coerce") == 1]
    if "season_num" in t.columns and t["season_num"].notna().any():
        t = t[t["season_num"] == t["season_num"].max()]
    return t


def default_context(team_games: pd.DataFrame, team_id: int, opponent_id: int, is_home: bool, params: SkaterParams, *,
                    rest_days: Optional[float] = None, back_to_back: Optional[bool] = None,
                    absent_player_ids: Iterable[int] = ()) -> GameContext:
    """Entorno por defecto con lo guardado en Gold `team_game` (filas ANTERIORES al partido, de todos los equipos).

    Habitual = media del equipo en sus últimos `max_games` partidos. Esperado = habitual por los factores de
    `params.context`: «opponent» (lo que al rival de hoy le hacen, acercado a la media de la liga con `opponent_k`
    partidos) y «home» (la diferencia de la liga entre casa y fuera). La pretemporada y las temporadas anteriores no
    cuentan (`counted_games`), tampoco para la regla de los 15 partidos de cada equipo."""
    usual: Dict[str, float] = {}
    expected: Dict[str, float] = {}
    n_team = n_opp = 0
    team_games = counted_games(team_games)
    if len(team_games):
        t = team_games.sort_values(["start_utc", "game_id", "team_id"])
        cols = [c for c in DRIVER_COLUMNS.values() if c in t.columns]
        rival = t[["game_id", "team_id"] + cols].rename(columns={"team_id": "opp_id", **{c: f"{c}_against" for c in cols}})
        t = t.merge(rival, on=["game_id", "opp_id"], how="left")
        own = t[t["team_id"] == team_id].tail(params.max_games)
        opp = t[t["team_id"] == opponent_id].tail(params.max_games)
        n_team, n_opp = len(own), len(opp)
        venue = pd.to_numeric(t["is_home"], errors="coerce") == int(bool(is_home))
        for driver, col in DRIVER_COLUMNS.items():
            if col not in t.columns:
                continue
            league, base = t[col].mean(), own[col].mean()
            if not (np.isfinite(league) and league > 0 and np.isfinite(base)):
                continue
            factor = 1.0
            for name in params.context.get(driver, ()):
                if name == "opponent":
                    against = opp[f"{col}_against"].dropna()
                    factor *= (against.sum() + params.opponent_k * league) / (len(against) + params.opponent_k) / league
                elif name == "home" and np.isfinite(t.loc[venue, col].mean()):
                    factor *= t.loc[venue, col].mean() / league
            usual[driver], expected[driver] = float(base), float(base * factor)
    return GameContext(int(team_id), int(opponent_id), bool(is_home), int(n_team), int(n_opp), usual, expected, rest_days,
                       back_to_back, tuple(int(x) for x in absent_player_ids), "por defecto (Gold team_game)")


# ----------------------------------------------------------------------------- referencia de la liga

REFERENCE_FORMAT = 1


def _plain(value) -> Optional[float]:
    return None if value is None or not np.isfinite(value) else float(value)


@dataclass(frozen=True)
class LeagueReference:
    """Lo que el motor toma de TODA la liga, en pequeño, para no cargar las filas de todos los jugadores en cada
    análisis. Por posición: la media y la covarianza entre jugadores de las tasas (`priors`), la tasa por minuto de cada
    estadística (`position_rate`, para la contracción simple) y cuánto varían los minutos de un jugador de un partido
    a otro (`minutes_var`). Lo demás dice de dónde salió: modelo, corte (`as_of`: solo partidos que empezaron antes),
    vector usado, y cuántos equipos, partidos y filas entraron.

    Se calcula con `league_reference` (necesita la tabla de la liga entera), se guarda como JSON con `to_dict` y se
    vuelve a leer con `from_dict` sin perder un decimal."""
    model: str
    as_of: Optional[str]
    vector: str
    components: Tuple[str, ...]
    priors: Mapping[str, Optional[Prior]]
    minutes_var: Mapping[str, float]
    position_rate: Mapping[str, Mapping[str, float]]
    players: Mapping[str, int]
    teams: int
    games: int
    rows: int
    last_game: Optional[str]

    def to_dict(self) -> dict:
        """Datos planos (números, textos, listas y diccionarios) que `json.dumps` acepta tal cual; lo que falta va como null."""
        positions = {}
        for pos in POSITIONS:
            prior = self.priors.get(pos)
            positions[pos] = {
                "players": int(self.players.get(pos, 0)), "minutes_var": _plain(self.minutes_var.get(pos)),
                "rates": {stat: _plain(by_pos.get(pos)) for stat, by_pos in self.position_rate.items()},
                "prior": None if prior is None else {
                    "mean": [float(x) for x in prior.mean], "cov": [[float(x) for x in row] for row in prior.cov],
                    "minutes_var": float(prior.minutes_var), "use_minutes": bool(prior.use_minutes), "players": int(prior.players)}}
        return {"format": REFERENCE_FORMAT, "model": self.model, "as_of": self.as_of, "vector": self.vector,
                "components": list(self.components), "positions": positions, "teams": int(self.teams),
                "games": int(self.games), "rows": int(self.rows), "last_game": self.last_game}

    @classmethod
    def from_dict(cls, data: Mapping) -> "LeagueReference":
        """Lo contrario de `to_dict`. ValueError si el formato no es el de esta versión."""
        if data.get("format") != REFERENCE_FORMAT:
            raise ValueError(f"formato de la referencia de la liga desconocido: {data.get('format')!r}")
        components = tuple(str(c) for c in data["components"])
        priors, minutes_var, players = {}, {}, {}
        rates: Dict[str, Dict[str, float]] = {}
        for pos, d in data["positions"].items():
            players[pos] = int(d["players"])
            if d.get("minutes_var") is not None:
                minutes_var[pos] = float(d["minutes_var"])
            for stat, rate in d["rates"].items():
                if rate is not None:
                    rates.setdefault(stat, {})[pos] = float(rate)
            pr = d.get("prior")
            priors[pos] = None if pr is None else Prior(components, np.asarray(pr["mean"], float), np.asarray(pr["cov"], float),
                                                        float(pr["minutes_var"]), bool(pr["use_minutes"]), int(pr["players"]))
        return cls(str(data["model"]), data.get("as_of"), str(data["vector"]), components, priors, minutes_var, rates, players,
                   int(data["teams"]), int(data["games"]), int(data["rows"]), data.get("last_game"))


def _window(table: pd.DataFrame, p: SkaterParams) -> pd.DataFrame:
    """Partidos jugados (minutos > 0) en orden de tiempo, los últimos `max_games` de cada jugador, con dos columnas de
    trabajo: `_one` (1 por partido) y `_sq` (minutos al cuadrado)."""
    t = table[pd.to_numeric(table["minutes"], errors="coerce") > 0]
    t = t.sort_values(ORDER, kind="mergesort").reset_index(drop=True)
    t = t.groupby("player_id", sort=False).tail(p.max_games)
    return t.assign(_one=1.0, _sq=t["minutes"] ** 2)


def _vector(rows: pd.DataFrame, p: SkaterParams) -> Tuple[str, Tuple[str, ...]]:
    """Qué estadísticas se contraen juntas: con jugada a jugada en la tabla, el vector largo; si no, el de la caja."""
    pbp_ok = all(c in rows.columns for c in p.components_pbp) and bool(rows[list(p.components_pbp)].notna().all(axis=1).any())
    return ("conjunto-jugadas", tuple(p.components_pbp)) if pbp_ok else ("conjunto-caja", tuple(p.components_box))


def _player_sums(rows: pd.DataFrame, components: Sequence[str]) -> pd.DataFrame:
    """Sumas por jugador de sus partidos con TODAS las estadísticas del vector (un nulo deja fuera el partido)."""
    comps = list(components)
    valid = rows[rows[comps].notna().all(axis=1)]
    return valid.groupby("player_id")[comps + ["minutes", "_one", "_sq"]].sum()


def _reference(rows: pd.DataFrame, p: SkaterParams, vector: str, components: Sequence[str],
               sums: Optional[pd.DataFrame], as_of=None) -> LeagueReference:
    """Lo que dicen de la liga las filas de `_window`. Las posiciones (`priors`) solo se miden si llegan las sumas por
    jugador (`sums`) y la tabla trae al menos `min_teams` equipos: con dos equipos no se mide una liga."""
    pos_of = rows.drop_duplicates("player_id", keep="last").set_index("player_id")["pos"].astype(str)
    per = rows.groupby("player_id")[["minutes", "_one", "_sq"]].sum()
    per["pos"] = pos_of
    minutes_var = {}
    for pos, g in per.groupby("pos"):
        within = (g["_sq"] - g["minutes"] ** 2 / g["_one"]).sum()
        minutes_var[pos] = float(max(within, 0.0) / max((g["_one"] - 1.0).sum(), 1.0))
    rates = {}
    for stat in STATS:
        if stat in rows.columns:
            total = rows[rows[stat].notna()].groupby("pos")[[stat, "minutes"]].sum()
            rates[stat] = (total[stat] / total["minutes"].where(total["minutes"] > 0)).to_dict()
    teams = int(rows["team_id"].nunique()) if "team_id" in rows.columns else 0
    priors: Dict[str, Optional[Prior]] = {pos: None for pos in POSITIONS}
    if sums is not None and teams >= p.min_teams:
        comps, where = list(components), sums.index.map(pos_of)
        for pos in POSITIONS:
            g = sums[where == pos]
            priors[pos] = fit_prior(g[comps].to_numpy(), g["minutes"].to_numpy(), g["_one"].to_numpy(), g["_sq"].to_numpy(),
                                    comps, use_minutes=p.use_minutes, rank=p.rank, min_minutes=p.min_minutes,
                                    min_players=p.min_players)
    stamp = lambda x: None if x is None or pd.isna(x) else pd.Timestamp(x).isoformat()  # noqa: E731
    return LeagueReference(p.name, stamp(as_of), vector, tuple(components), priors, minutes_var, rates,
                           {pos: int((pos_of == pos).sum()) for pos in POSITIONS}, teams, int(rows["game_id"].nunique()),
                           int(len(rows)), stamp(rows["start_utc"].max()) if len(rows) else None)


def league_reference(table: pd.DataFrame, params: SkaterParams, as_of=None) -> LeagueReference:
    """La referencia de la liga con la tabla de patinadores de TODA la liga (`skater_features.skater_table`), usando
    solo los partidos que empezaron antes de `as_of` (None: todos los de la tabla). Es lo que hay que guardar para
    que el motor trabaje después con las filas de dos equipos: `SkaterEngine(filas, params, league=referencia)`.

    ValueError si la tabla trae menos de `min_teams` equipos: con una tabla parcial saldría una referencia falsa."""
    rows = table if as_of is None else table[pd.to_datetime(table["start_utc"]) < pd.Timestamp(as_of)]
    t = _window(rows, params)
    teams = int(t["team_id"].nunique())
    if teams < params.min_teams:
        raise ValueError(f"la tabla trae {teams} equipos y hacen falta {params.min_teams}: "
                         "la referencia de la liga se calcula con la liga entera")
    vector, components = _vector(t, params)
    return _reference(t, params, vector, components, _player_sums(t, components), as_of)


def _misfit(league: LeagueReference, p: SkaterParams) -> Optional[str]:
    """Por qué una referencia guardada no sirve para estos parámetros; None si sirve."""
    if league.model != p.name:
        return f"la referencia de la liga guardada es de otro modelo ({league.model})"
    if tuple(league.components) not in (tuple(p.components_pbp), tuple(p.components_box)):
        return "la referencia de la liga guardada se midió con otras estadísticas"
    return None


# ----------------------------------------------------------------------------- motor

def _games_text(used: int) -> str:
    """Con cuántos partidos se hizo la cuenta, para el porqué que lee el usuario."""
    return "su único partido" if used == 1 else f"últimos {used} partidos"


class SkaterEngine:
    """Ajusta lo necesario con la tabla de partidos anteriores y proyecta a quien se le pida.

    Lo que el motor necesita saber de la liga (cómo son las posiciones) sale de `league`, la referencia guardada
    (`league_reference`): con ella basta que `table` traiga los partidos de los jugadores de los dos equipos. Sin
    `league` se mide en la propia tabla, que entonces tiene que traer la liga entera; si trae menos de `min_teams`
    equipos no hay modelo conjunto: contracción simple, y cada proyección lo dice."""

    def __init__(self, table: pd.DataFrame, params: SkaterParams, league: Optional[LeagueReference] = None):
        self.params = p = params
        t = _window(table, p)
        self._rows = t
        last = t.drop_duplicates("player_id", keep="last").set_index("player_id")
        self._pos: Dict[int, str] = {int(k): str(v) for k, v in last["pos"].items()}
        self._name = {int(k): v for k, v in last["name"].items()} if "name" in last.columns else {}
        self._team = {int(k): int(v) for k, v in last["team_id"].items()} if "team_id" in last.columns else {}
        pid = t["player_id"]
        weight = 0.5 ** (t.groupby("player_id").cumcount(ascending=False) / p.minutes_half_life)
        w_sum = weight.groupby(pid).sum()
        self._minutes = (weight * t["minutes"]).groupby(pid).sum() / w_sum
        self._minutes_share = (weight ** 2).groupby(pid).sum() / w_sum ** 2          # varianza de esa media / varianza de un partido
        # la liga: la referencia guardada si sirve; si no, lo que diga la propia tabla
        misfit = None if league is None else _misfit(league, p)
        stored = league is not None and misfit is None
        vector, components = (league.vector, tuple(league.components)) if stored else _vector(t, p)
        complete = all(c in t.columns for c in components)
        self._sums = _player_sums(t, components) if p.variant == "joint" and complete else None
        self.league = league if stored else _reference(t, p, vector, components, self._sums)
        self.reference_source = "guardada" if stored else "tabla"
        self.components, self.vector = components, vector
        self._minutes_var = dict(self.league.minutes_var)
        self._pos_rate = self.league.position_rate
        self._priors: Dict[str, Optional[Prior]] = dict(self.league.priors) if self._sums is not None else {}
        self._off: Optional[str] = None                  # por qué el modelo conjunto no se usa con nadie (None: se usa)
        if p.variant != "joint":
            self._off = "variante simple pedida"
        elif not complete:
            self._off = "modelo simple porque en la tabla faltan estadísticas con las que se midió la referencia de la liga"
        elif not stored and self.league.teams < p.min_teams:
            self._off = (f"modelo simple porque {misfit or 'falta la referencia de la liga'} y la tabla solo trae "
                         f"{self.league.teams} equipos (la media de cada posición sale solo de ellos)")
        # contracción simple: sumas por jugador, estadística por estadística
        self._own = {}
        for stat in STATS:
            if stat in t.columns:
                self._own[stat] = t[t[stat].notna()].groupby("player_id")[[stat, "minutes", "_one"]].sum()

    # -- consultas
    def expected_minutes(self, player_id: int) -> Optional[float]:
        """Minutos esperados: sus partidos anteriores con el último pesando 1 y la mitad cada `half_life_games`."""
        return float(self._minutes[player_id]) if player_id in self._minutes.index else None

    def roster(self, team_id: int, last_games: int = 5) -> List[int]:
        """Quién jugó con el equipo en sus últimos `last_games` partidos (la misma regla que usa el dossier de hoy)."""
        t = self._rows[self._rows["team_id"] == team_id]
        recent = t.drop_duplicates("game_id", keep="last")["game_id"].tail(last_games)
        return sorted(int(x) for x in t.loc[t["game_id"].isin(recent), "player_id"].unique())

    # -- proyección
    def _joint(self, player_id: int, pos: str):
        prior = self._priors.get(pos)
        if prior is None or self._sums is None or player_id not in self._sums.index:
            return None
        row = self._sums.loc[player_id]
        if row["minutes"] <= 0:
            return None
        mean, cov = shrink(prior, row[list(self.components)].to_numpy(float), float(row["minutes"]), float(row["_one"]))
        return prior, mean, cov, int(row["_one"])

    def _simple(self, player_id: int, pos: str, stat: str):
        own, base = self._own.get(stat), self._pos_rate.get(stat, {}).get(pos)
        if own is None or player_id not in own.index or base is None or not np.isfinite(base):
            return None
        row, k = own.loc[player_id], float(self.params.simple_k[stat])
        shape = float(row[stat]) + k * base
        rate = shape / (float(row["minutes"]) + k)
        return rate, (rate ** 2 / shape if shape > 0 else 0.0), int(row["_one"])

    def project(self, player_id: int, context: Optional[GameContext] = None, stats: Sequence[str] = STATS) -> Dict[str, Projection]:
        """Proyección de un jugador en cada estadística. `context`: entorno del partido para su equipo (None = neutro)."""
        p, pid = self.params, int(player_id)
        if pid not in self._pos:
            return {s: Projection(pid, None, None, s, None, None, 0.0, None, 1.0, 0, f"{p.name}/sin-datos",
                                  "sin partidos anteriores: sin proyección", False, s in p.display) for s in stats}
        pos, minutes = self._pos[pid], float(self._minutes[pid])
        minutes_rel = self._minutes_var.get(pos, 0.0) * float(self._minutes_share[pid]) / minutes ** 2
        joint = self._joint(pid, pos)
        teams_ok = context is None or min(context.team_games, context.opponent_games) >= p.min_games
        out = {}
        for stat in stats:
            if joint is not None:
                prior, theta, cov, used = joint
                idx = [prior.components.index(c) for c in PARTS.get(stat, (stat,))]
                rate = float(sum(max(theta[i], p.rate_floor * prior.mean[i]) for i in idx))
                var = float(cov[np.ix_(idx, idx)].sum())
                model = f"{p.name}/{self.vector}"
                why = (f"{len(self.components)} estadísticas de la caja y del jugada a jugada" if self.vector == "conjunto-jugadas"
                       else f"sin jugada a jugada: {len(self.components)} estadísticas de la caja")
                why = f"tasas acercadas a su posición en conjunto ({why}), {_games_text(used)}"
            else:
                simple = self._simple(pid, pos, stat)
                if simple is None:
                    out[stat] = Projection(pid, self._name.get(pid), pos, stat, None, None, 0.0, minutes, 1.0, 0,
                                           f"{p.name}/sin-datos", "sin datos de esta estadística: sin proyección", False,
                                           stat in p.display)
                    continue
                rate, var, used = simple
                model = f"{p.name}/simple"
                reason = self._off or ("pocos jugadores de su posición para medir la relación entre estadísticas"
                                       if self._priors.get(pos) is None else "sin partidos con todas las estadísticas")
                why = f"{reason}: cada estadística se acerca sola a la media de su posición, {_games_text(used)}"
            if self.reference_source == "guardada":
                why += "; referencia de la liga guardada" + (f", con partidos hasta el {self.league.last_game[:10]}"
                                                             if self.league.last_game else "")
            mult = 1.0 if context is None else context.multiplier(DRIVER[stat])
            mean = rate * minutes * mult
            spread = Z90 * math.sqrt(max(var, 0.0) / rate ** 2 + minutes_rel) if rate > 0 else 0.0
            if mult != 1.0:
                why += f"; entorno del partido x{mult:.2f}"
            publishable = used >= p.min_games and teams_ok
            if used < p.min_games:
                why += f"; menos de {p.min_games} partidos: sin probabilidad"
            elif not teams_ok:
                why += f"; un equipo con menos de {p.min_games} partidos: sin probabilidad"
            out[stat] = Projection(pid, self._name.get(pid), pos, stat, mean, (mean * max(1.0 - spread, 0.0), mean * (1.0 + spread)),
                                   float(p.dispersion.get(stat, {}).get(pos, 0.0)), minutes, mult, used, model, why, publishable,
                                   stat in p.display)
        return out

    def frame(self, player_ids: Iterable[int], context: Optional[GameContext] = None, stats: Sequence[str] = STATS) -> pd.DataFrame:
        """Las proyecciones de varios jugadores en una tabla (una fila por jugador y estadística)."""
        rows = [dict(player_id=x.player_id, stat=x.stat, mean=x.mean, alpha=x.alpha, expected_minutes=x.expected_minutes,
                     multiplier=x.multiplier, games_used=x.games_used, model=x.model, publishable=x.publishable,
                     display=x.display)
                for pid in player_ids for x in self.project(pid, context, stats).values()]
        return pd.DataFrame(rows, columns=["player_id", "stat", "mean", "alpha", "expected_minutes", "multiplier",
                                           "games_used", "model", "publishable", "display"])


def game_projections(engine: SkaterEngine, team_games: pd.DataFrame, home_id: int, away_id: int, *,
                     contexts: Optional[Mapping[int, GameContext]] = None, last_games: int = 5,
                     stats: Sequence[str] = STATS) -> Dict[int, Dict[str, Projection]]:
    """Un partido entero en una llamada: la proyección de cada patinador que jugó alguno de los últimos `last_games`
    partidos de su equipo, cada uno con el entorno de SU equipo. Es la manera de usar el motor desde la app: el
    entorno lleva también la regla de los 15 partidos de cada equipo, que se pierde si se proyecta sin él.

    `team_games`: Gold `team_game` de TODOS los equipos, con los partidos anteriores al que se proyecta (de ahí salen
    la media de la liga y lo que concede el rival). `contexts` = {team_id: GameContext} sustituye el entorno por
    defecto de ese equipo (por ejemplo, con el del motor de equipos). Quien jugó hace poco con los dos sale una
    vez, con el equipo de su último partido. Devuelve {player_id: {estadística: Projection}}."""
    contexts = dict(contexts or {})
    out: Dict[int, Dict[str, Projection]] = {}
    for team, rival, is_home in ((int(home_id), int(away_id), True), (int(away_id), int(home_id), False)):
        context = contexts.get(team) or default_context(team_games, team, rival, is_home, engine.params)
        for player_id in engine.roster(team, last_games):
            if engine._team.get(player_id, team) == team:
                out[player_id] = engine.project(player_id, context, stats)
    return out
