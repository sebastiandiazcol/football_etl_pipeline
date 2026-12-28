# sports/basketball/player_engine.py
"""Motor de mercados de jugador NBA (rebotes, asistencias, triples, puntos y combinadas).

Entrada: los últimos partidos (hasta 40) de los dos equipos que juegan y de sus jugadores. Salida, por jugador y
estadística: media, distribución (probabilidad de cada conteo), probabilidad de pasar cualquier línea, modelo usado y por
qué, partidos usados e intervalos.

Cómo se arma cada número (lo que se midió de cada pieza está en el informe de medición):

1. Minutos esperados: 0.7 × media reciente (vida media de 2 partidos) + 0.3 × media de la ventana, en escala de 48 minutos.
   Si se confirman bajas, lo que venían jugando se reparte entre los presentes según el margen de cada uno; si se da la
   lista completa de quién juega, sus minutos se ajustan para llenar los 240 del partido.
2. Los minutos no se saben: se usan 20 escenarios (nodos) medidos de la historia, más abiertos cuanto menos juega el jugador.
3. Tasa por minuto de cada pieza (rebotes, asistencias, triples intentados, dobles, libres) encogida hacia la tasa de su
   posición. Triples = intentos × acierto, con el acierto encogido hacia el de la liga.
4. Rival: APAGADO en el archivo de parámetros desde el 2026-12-23 (mejoraba en los partidos de selección y no en los no
   vistos). Encendido, ajusta por lo que concede el rival (triples intentados y puntos) con una regresión de conteos
   sobre los partidos de los dos equipos.
5. Sabidos los minutos, cada pieza es Poisson. Puntos = 3 × triples + 2 × dobles + libres, y las combinadas se suman
   DENTRO de cada escenario de minutos: así comparten los minutos, que es lo que las mueve juntas.

Con menos de 15 partidos no hay probabilidad, y tampoco con menos de 15 desde que el jugador volvió de una ausencia
larga o cambió de rol (la misma regla que el modelo de hoy): queda la media, con el motivo. Un dato que falta deja esa
estadística vacía, nunca en 0. No baja nada de internet ni escribe en disco: recibe tablas y devuelve objetos.
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

import numpy as np
import pandas as pd

from sports.basketball import player_math as pm
from sports.basketball.rival import REGULATION, RivalFactor, rival_factors

PARAMS_PATH = Path(__file__).resolve().parents[2] / "config" / "sports" / "nba_players.toml"
PIECES = ("reb", "ast", "fg3m", "fg2m", "ftm")                  # lo que se modela; lo demás se compone
RECIPES: Dict[str, Dict[str, int]] = {                          # cada mercado como suma de piezas
    "reb": {"reb": 1}, "ast": {"ast": 1}, "fg3m": {"fg3m": 1},
    "pts": {"fg3m": 3, "fg2m": 2, "ftm": 1},
    "pra": {"fg3m": 3, "fg2m": 2, "ftm": 1, "reb": 1, "ast": 1},
    "pr": {"fg3m": 3, "fg2m": 2, "ftm": 1, "reb": 1},
    "pa": {"fg3m": 3, "fg2m": 2, "ftm": 1, "ast": 1},
    "ra": {"reb": 1, "ast": 1},
}
# cómo se le dice al usuario cada pieza y cada posición
PIECE_NAMES = {"reb": "rebotes", "ast": "asistencias", "fg3m": "triples", "fg2m": "dobles", "ftm": "tiros libres"}
STAT_NAMES = {"reb": "rebotes", "ast": "asistencias", "fg3m": "triples", "pts": "puntos", "pra": "puntos+rebotes+asistencias",
              "pr": "puntos+rebotes", "pa": "puntos+asistencias", "ra": "rebotes+asistencias"}
POSITION_NAMES = {"PG": "base", "SG": "escolta", "SF": "alero", "PF": "ala-pívot", "C": "pívot"}
NO_PROBABILITY = "sin_probabilidad"
LOCAL_OFFSET_HOURS = 5                                           # día de juego = hora UTC − 5 h, como el resto del proyecto
Z90 = 1.645


@dataclass(frozen=True)
class PlayerParams:
    model: str
    max_games: int                      # tope de partidos del equipo que se miran hacia atrás
    min_games: int                      # menos partidos con minutos que esto: sin probabilidad
    candidate_games: int                # se proyecta a quien jugó alguno de los últimos N partidos del equipo
    half_life: float                    # partidos; peso de lo reciente en los minutos
    recent_weight: float
    ceiling: float                      # minutos que casi nadie pasa: mide el margen al repartir ausencias
    edges: tuple                        # cortes de minutos esperados que separan los tramos de `nodes`
    nodes: tuple                        # por tramo, multiplicadores de minutos (media 1): los escenarios
    k: Mapping[str, float]              # minutos de peso de la posición por pieza
    fg3_pct_k: float                    # intentos de peso de la liga en el acierto de triples
    rival_ridge: float
    rival_columns: Mapping[str, str]    # pieza -> columna de team_game cuyo "concedido por el rival" la ajusta
    priors: Mapping[str, Mapping[str, float]]   # posición -> tasas por minuto y acierto de triples
    position_column: Optional[str] = None       # columna de `player_game` con la posición (PG, SG, SF, PF, C), si existe
    absence_games: int = 3              # partidos del equipo sin jugar que cuentan como ausencia larga
    role_games: int = 10                # con menos partidos no se mira el cambio de rol
    role_recent: int = 5                # partidos recientes que se comparan con los anteriores
    role_shift: float = 0.6             # cambio en la parte de titularidades que cuenta como cambio de rol
    new_absence_share: float = 0.0      # parte de los minutos de una baja nueva que toman sus compañeros
    new_absence_same_position: float = 1.0      # peso de quien comparte la posición de la baja al repartirlos
    new_absence_minutes: float = 24.0   # minutos esperados desde los que un jugador es figura en ese escenario
    new_absence_games: int = 10         # partidos con minutos que hacen falta para serlo
    ladder: Mapping[str, tuple] = field(default_factory=dict)   # mercado -> escalones «N o más» que vende la casa
    typical_cut: Optional[str] = None   # día (UTC) del último partido con que se midieron los valores típicos


def load_params(path: Optional[Path] = None) -> PlayerParams:
    """Lee `config/sports/nba_players.toml` (o el archivo que se le pase)."""
    with open(path or PARAMS_PATH, "rb") as fh:
        raw = tomllib.load(fh)
    minutes, rival, change = raw["minutes"], raw.get("rival", {}), raw.get("abstention", {})
    fresh = raw.get("new_absence", {})
    return PlayerParams(
        model=raw["model"], max_games=int(raw["max_games"]), min_games=int(raw["min_games"]),
        candidate_games=int(raw["candidate_games"]), half_life=float(minutes["half_life"]),
        recent_weight=float(minutes["recent_weight"]), ceiling=float(minutes["ceiling"]),
        edges=tuple(float(x) for x in minutes["edges"]), nodes=tuple(tuple(float(x) for x in row) for row in minutes["nodes"]),
        k={key: float(value) for key, value in raw["rates"]["k"].items()}, fg3_pct_k=float(raw["rates"]["fg3_pct_k"]),
        rival_ridge=float(rival.get("ridge", 0.0)),
        rival_columns=dict(rival.get("columns", {})) if rival.get("enabled", False) else {},
        priors={pos: {key: float(value) for key, value in row.items()} for pos, row in raw["prior"].items()},
        position_column=raw.get("position_column"), absence_games=int(change.get("absence_games", 3)),
        role_games=int(change.get("role_games", 10)), role_recent=int(change.get("role_recent", 5)),
        role_shift=float(change.get("role_shift", 0.6)),
        new_absence_share=float(fresh.get("share", 0.0)), new_absence_same_position=float(fresh.get("same_position", 1.0)),
        new_absence_minutes=float(fresh.get("min_minutes", 24.0)), new_absence_games=int(fresh.get("min_games", 10)),
        ladder={stat: tuple(int(n) for n in levels) for stat, levels in raw.get("ladder", {}).items()},
        typical_cut=str(raw["typical_cut"]) if raw.get("typical_cut") else None)


@dataclass(frozen=True)
class GameContext:
    """Lo que el motor de jugadores necesita saber del partido. Es la costura con el motor de equipos: quien tenga una
    mejor estimación la pone aquí. El motor de jugadores usa `start_utc`, los equipos, `absent`, `playing` y
    `team_factors`. Posesiones, puntos esperados, ventaja, paliza y descanso viajan para el motor de equipos y el dossier:
    medidos, hoy no mejoran estos mercados (ver el informe)."""
    home_id: int
    away_id: int
    start_utc: pd.Timestamp
    game_id: Optional[int] = None
    possessions: Optional[float] = None                 # posesiones esperadas por equipo en 48 minutos
    team_points: Mapping[int, float] = field(default_factory=dict)      # puntos esperados de cada equipo
    home_margin: Optional[float] = None                 # ventaja esperada del local, en puntos
    blowout_prob: Optional[float] = None                # probabilidad de paliza; sin motor de equipos, vacío
    rest_days: Mapping[int, Optional[int]] = field(default_factory=dict)   # días desde su último partido (1 = jugó ayer)
    b2b: Mapping[int, Optional[bool]] = field(default_factory=dict)
    absent: frozenset = frozenset()                     # bajas confirmadas (player_id); el resto, como de costumbre
    out_today: frozenset = frozenset()                  # bajas NUEVAS (jugaron el último partido): escenario «falta un compañero»
    playing: Optional[Mapping[int, frozenset]] = None   # por equipo: lista COMPLETA de quién juega (manda sobre `absent`)
    team_factors: Mapping[Tuple[int, str], float] = field(default_factory=dict)   # (equipo, pieza) -> multiplicador
    source: str = "datos guardados"


def _local_day(ts) -> pd.Timestamp:
    return (pd.Timestamp(ts) - pd.Timedelta(hours=LOCAL_OFFSET_HOURS)).normalize()


def _team_window(tg: pd.DataFrame, team_id: int, start, max_games: int) -> pd.DataFrame:
    own = tg[(tg["team_id"] == team_id) & (tg["in_model"] == 1) & (pd.to_datetime(tg["start_utc"]) < pd.Timestamp(start))]
    return own.sort_values(["start_utc", "game_id"]).tail(int(max_games))


def default_context(tg: pd.DataFrame, home_id: int, away_id: int, start_utc, game_id: Optional[int] = None,
                    absent: Iterable[int] = (), playing: Optional[Mapping[int, Iterable[int]]] = None,
                    max_games: int = 40) -> GameContext:
    """Contexto con lo que dan los datos guardados: descanso, ritmo y puntos medios de los últimos partidos."""
    start = pd.Timestamp(start_utc)
    windows = {team: _team_window(tg, int(team), start, max_games) for team in (home_id, away_id)}
    rest: Dict[int, Optional[int]] = {}
    scored: Dict[int, float] = {}
    conceded: Dict[int, float] = {}
    pace: List[float] = []
    for team, own in windows.items():
        if own.empty:
            rest[int(team)] = None
            continue
        rest[int(team)] = int((_local_day(start) - _local_day(own["start_utc"].iloc[-1])).days)
        scale = REGULATION / own["minutes"].fillna(REGULATION)
        if "pts" in own and "opp_pts" in own:
            scored[int(team)], conceded[int(team)] = float((own["pts"] * scale).mean()), float((own["opp_pts"] * scale).mean())
        if "poss" in own:
            pace.append(float((own["poss"] * scale).mean()))
    points = {}
    if len(scored) == 2:
        points = {int(home_id): (scored[int(home_id)] + conceded[int(away_id)]) / 2.0,
                  int(away_id): (scored[int(away_id)] + conceded[int(home_id)]) / 2.0}
    return GameContext(
        home_id=int(home_id), away_id=int(away_id), start_utc=start, game_id=game_id,
        possessions=float(np.mean(pace)) if len(pace) == 2 else None, team_points=points,
        home_margin=(points[int(home_id)] - points[int(away_id)]) if points else None,
        rest_days=rest, b2b={team: (None if days is None else days == 1) for team, days in rest.items()},
        absent=frozenset(int(p) for p in absent),
        playing=None if playing is None else {int(t): frozenset(int(p) for p in ids) for t, ids in playing.items()},
        source="datos guardados: medias de los últimos partidos de cada equipo")


@dataclass
class StatProjection:
    stat: str
    mean: Optional[float]               # valor esperado; vacío si falta un dato
    pmf: Optional[np.ndarray]           # probabilidad de cada conteo 0, 1, 2…; vacío si no hay probabilidad
    model: str
    why: str
    games: int
    interval: Optional[Tuple[int, int]] = None              # entre qué conteos cae 9 de cada 10 veces
    mean_interval: Optional[Tuple[float, float]] = None     # margen de error de la media (90 %), por la tasa

    def prob_over(self, line: float) -> Optional[float]:
        return None if self.pmf is None else pm.prob_over(self.pmf, line)

    def at_least(self, count: int) -> Optional[float]:
        """Probabilidad de llegar a `count` o más: la oferta «N+» de la casa. Es «más de N − 0.5»."""
        return self.prob_over(float(count) - 0.5)

    def prob_under(self, line: float) -> Optional[float]:
        if self.pmf is None:
            return None
        return float(min(max(self.pmf[:int(np.ceil(float(line)))].sum(), 0.0), 1.0))


@dataclass
class PlayerProjection:
    player_id: int
    team_id: int
    name: str
    position: Optional[str]
    status: str                         # "ok" o "muestra_insuficiente"
    games: int
    minutes: float                      # minutos esperados
    minutes_nodes: np.ndarray           # los escenarios de minutos
    stats: Dict[str, StatProjection]
    node_means: Dict[str, np.ndarray] = field(default_factory=dict, repr=False)   # media de cada pieza en cada escenario
    rates: Dict[str, float] = field(default_factory=dict, repr=False)             # tasa por minuto de cada pieza con dato
    usual: Optional[float] = None       # minutos contando como 0 los partidos del equipo que no jugó (para «¿juega hoy?»)
    _ends: Dict[str, tuple] = field(default_factory=dict, repr=False, compare=False)   # distribuciones de `prob_interval`

    def prob_interval(self, stat: str, line: float) -> Optional[Tuple[float, float]]:
        """Entre qué valores queda la probabilidad de pasar `line` si la media del jugador está en un extremo o en el otro de
        su margen de error (90 %). Mide la duda sobre la tasa del jugador, no la suerte del partido: es el equivalente al
        intervalo que el dossier muestra hoy junto a cada probabilidad. Vacío si no hay probabilidad. Las dos
        distribuciones (una por extremo) se arman una vez por mercado y sirven para todas sus líneas y escalones."""
        s = self.stats.get(stat)
        if s is None or s.pmf is None or not s.mean or s.mean_interval is None:
            return None
        if stat not in self._ends:
            self._ends[stat] = tuple(
                _stat_pmfs({piece: self.node_means[piece] * (bound / s.mean) for piece in RECIPES[stat]})[stat]
                for bound in s.mean_interval)
        ends = [pm.prob_over(pmf, line) for pmf in self._ends[stat]]
        return min(ends), max(ends)

    def sample(self, n: int, rng: np.random.Generator) -> Optional[Dict[str, np.ndarray]]:
        """`n` partidos simulados del jugador, con todas sus estadísticas a la vez (comparten los minutos). Sirve para
        cualquier combinación que no esté en la lista. Vacío si no hay probabilidad o falta alguna pieza."""
        if self.status != "ok" or set(self.node_means) != set(PIECES):
            return None
        pick = rng.integers(0, len(self.minutes_nodes), int(n))
        out = {"min": self.minutes_nodes[pick]}
        for piece in PIECES:
            out[piece] = rng.poisson(self.node_means[piece][pick])
        for stat, recipe in RECIPES.items():
            if stat not in out:
                out[stat] = sum(weight * out[piece] for piece, weight in recipe.items())
        return out


def _piece_rates(rows: pd.DataFrame, prior: Mapping[str, float], par: PlayerParams) -> Dict[str, Optional[Tuple[float, float]]]:
    """Por pieza: (tasa por minuto, error relativo de la tasa), o vacío si falta el dato en algún partido."""
    exposure = float(rows["_min"].sum())
    counts: Dict[str, Optional[pd.Series]] = {}
    for column in ("reb", "ast", "fg3a", "fg3m", "ftm"):
        counts[column] = rows[column] if column in rows and rows[column].notna().all() else None
    made = rows["fgm"] if "fgm" in rows and rows["fgm"].notna().all() else None
    counts["fg2m"] = None if made is None or counts["fg3m"] is None else made - counts["fg3m"]
    out: Dict[str, Optional[Tuple[float, float]]] = {}
    for piece in ("reb", "ast", "fg2m", "ftm"):
        if counts[piece] is None:
            out[piece] = None
            continue
        rate, shape, _ = pm.shrunk_rate(counts[piece].sum(), exposure, prior[piece], par.k[piece])
        out[piece] = (rate, 1.0 / np.sqrt(shape) if shape > 0 else 0.0)
    if counts["fg3a"] is None or counts["fg3m"] is None:
        out["fg3m"] = None
    else:
        tries, shape, _ = pm.shrunk_rate(counts["fg3a"].sum(), exposure, prior["fg3a"], par.k["fg3a"])
        share, a, b = pm.shrunk_share(counts["fg3m"].sum(), counts["fg3a"].sum(), prior["fg3_pct"], par.fg3_pct_k)
        share_var = a * b / ((a + b) ** 2 * (a + b + 1.0))
        relative = np.sqrt((1.0 / shape if shape > 0 else 0.0) + (share_var / share ** 2 if share > 0 else 0.0))
        out["fg3m"] = (tries * share, float(relative))
    return out


def _stat_pmfs(node_means: Dict[str, np.ndarray]) -> Dict[str, np.ndarray]:
    """Distribución de cada mercado: piezas Poisson por escenario, compuestas dentro del escenario y promediadas."""
    by_node = {piece: pm.poisson_by_node(means, pm.support_size(float(means.max()))) for piece, means in node_means.items()}
    have = lambda *pieces: all(p in by_node for p in pieces)
    if have("fg3m", "fg2m", "ftm"):
        by_node["pts"] = pm.convolve_nodes(pm.convolve_nodes(pm.dilate(by_node["fg3m"], 3), pm.dilate(by_node["fg2m"], 2)),
                                           by_node["ftm"])
    for stat, parts in (("pr", ("pts", "reb")), ("pa", ("pts", "ast")), ("ra", ("reb", "ast"))):
        if have(*parts):
            by_node[stat] = pm.convolve_nodes(by_node[parts[0]], by_node[parts[1]])
    if have("pr", "ast"):
        by_node["pra"] = pm.convolve_nodes(by_node["pr"], by_node["ast"])
    return {stat: by_node[stat].mean(axis=0) for stat in RECIPES if stat in by_node}


def _bucket_nodes(minutes: float, par: PlayerParams) -> np.ndarray:
    return np.asarray(par.nodes[int(np.searchsorted(np.asarray(par.edges, float), minutes, side="right"))], float)


def _project_player(player_id: int, info: dict, minutes: float, par: PlayerParams, position: Optional[str],
                    factors: Dict[str, Tuple[float, str]], team_notes: List[str]) -> PlayerProjection:
    """Un jugador. Además de sus mercados deja lo que la simulación conjunta (`game_sim`) necesita de cualquiera que
    pueda pisar la cancha, tenga o no probabilidad: su tasa por minuto de cada pieza y sus minutos habituales."""
    rows, games = info["rows"], int(len(info["rows"]))
    prior = par.priors.get(position) if position else None
    where = (f"tasa encogida hacia la de su posición ({POSITION_NAMES.get(position, position)})" if prior
             else "posición desconocida: tasa encogida hacia la media de la liga")
    prior = prior or par.priors["all"]
    rates = _piece_rates(rows, prior, par)
    nodes = _bucket_nodes(minutes, par)
    means, relative, node_means = {}, {}, {}
    for piece in PIECES:
        if rates[piece] is None:
            continue
        means[piece] = rates[piece][0] * minutes * factors.get(piece, (1.0, ""))[0]
        relative[piece] = rates[piece][1]
        node_means[piece] = means[piece] * nodes
    since, change = info.get("since", games), info.get("change")
    enough = min(games, since) >= par.min_games
    pmfs = _stat_pmfs(node_means) if enough else {}
    base = f"{games} partidos; minutos esperados {minutes:.1f}; {where}"
    stats: Dict[str, StatProjection] = {}
    for stat, recipe in RECIPES.items():
        lacking = [piece for piece in recipe if piece not in means]
        if lacking:
            named = ", ".join(PIECE_NAMES[piece] for piece in lacking)
            stats[stat] = StatProjection(stat, None, None, NO_PROBABILITY, f"falta el dato de {named} en algún partido: sin "
                                         f"número (no se rellena con 0)", games)
            continue
        mean = float(sum(weight * means[piece] for piece, weight in recipe.items()))
        error = float(np.sqrt(sum((weight * means[piece] * relative[piece]) ** 2 for piece, weight in recipe.items())))
        notes = [base]
        if "fg3m" in recipe:
            notes.append("triples = intentos por acierto, con el acierto encogido hacia el de la liga")
        if stat == "pts":
            notes.append("puntos = triples, dobles y libres por separado")
        elif len(recipe) > 1:
            notes.append("suma dentro de cada escenario de minutos")
        notes += [note for note in dict.fromkeys(factors[piece][1] for piece in recipe if piece in factors) if note]
        notes += team_notes
        if not enough:
            short = (f"menos de {par.min_games} partidos con minutos ({games})" if games < par.min_games else
                     f"{change}; lleva {since} partidos desde entonces y hacen falta {par.min_games}")
            stats[stat] = StatProjection(stat, mean, None, NO_PROBABILITY, f"{short}: sin probabilidad; " + "; ".join(notes),
                                         games)
            continue
        pmf = pmfs[stat]
        stats[stat] = StatProjection(stat, mean, pmf, par.model, "; ".join(notes), games,
                                     interval=(pm.quantile(pmf, 0.05), pm.quantile(pmf, 0.95)),
                                     mean_interval=(max(mean - Z90 * error, 0.0), mean + Z90 * error))
    per_minute = {piece: float(rates[piece][0] * factors.get(piece, (1.0, ""))[0]) for piece in PIECES if rates[piece] is not None}
    return PlayerProjection(int(player_id), int(info["team_id"]), info["name"], position if position in par.priors else None,
                            "ok" if enough else "muestra_insuficiente", games, float(minutes), minutes * nodes, stats,
                            node_means if enough else {}, per_minute, float(info.get("usual", minutes)))


def _roster(pg: pd.DataFrame, window: pd.DataFrame, team_id: int, par: PlayerParams) -> Dict[int, dict]:
    """Jugadores con minutos en la ventana del equipo, con sus minutos esperados (si juega) y su parte habitual del equipo."""
    order = {int(gid): i for i, gid in enumerate(window["game_id"])}
    team_minutes = dict(zip(window["game_id"].astype(int), window["minutes"].fillna(REGULATION).astype(float)))
    rows = pg[(pg["team_id"] == team_id) & pg["game_id"].isin(list(order)) & (pg["seconds"] > 0)].copy()
    rows["_i"] = rows["game_id"].map(order)
    rows["_min"] = rows["seconds"] / 60.0
    rows["_m48"] = rows["_min"] * REGULATION / rows["game_id"].map(team_minutes)
    # para medir ausencias solo cuentan los partidos del equipo con filas de jugadores: un hueco de datos no es una ausencia
    rank = {i: r for r, i in enumerate(sorted(set(rows["_i"])))}
    out: Dict[int, dict] = {}
    for player_id, g in rows.groupby("player_id"):
        g = g.sort_values("_i")
        since, change = pm.since_change(g["_i"].map(rank).to_numpy(), g["started"].to_numpy(float) if "started" in g else None,
                                        par.absence_games, par.role_games, par.role_recent, par.role_shift)
        every_game = np.zeros(len(order))
        every_game[g["_i"].to_numpy()] = g["_m48"].to_numpy()
        name = str(g["name"].iloc[-1]) if "name" in g else str(player_id)
        out[int(player_id)] = dict(
            rows=g, team_id=team_id, name=name, last=int(g["_i"].max()), since=since, change=change,
            expected=pm.expected_minutes(g["_m48"].to_numpy(), par.half_life, par.recent_weight),
            usual=pm.expected_minutes(every_game, par.half_life, par.recent_weight))      # cuenta como 0 lo que no jugó
    return out


def _project_team(pg, tg, ctx: GameContext, par: PlayerParams, positions: Mapping[int, str], team_id: int,
                  rivals: Dict[Tuple[int, str], RivalFactor]) -> List[PlayerProjection]:
    window = _team_window(tg, team_id, ctx.start_utc, par.max_games)
    if window.empty:
        return []
    roster = _roster(pg, window, team_id, par)
    listed = ctx.playing.get(team_id) if ctx.playing else None
    weights = None
    if listed is not None:
        # lista completa de quién juega: sus minutos tienen que llenar el partido entero
        available = [p for p in roster if p in listed]
        expected = np.array([roster[p]["expected"] for p in available])
        spare, told = REGULATION - float(expected.sum()), "lista confirmada de quién juega"
    elif set(ctx.out_today) & set(roster):
        gone = set(ctx.out_today) & set(roster)
        available = [p for p in roster if p not in gone and roster[p]["last"] >= len(window) - par.candidate_games]
        expected = np.array([roster[p]["expected"] for p in available])
        spots = {positions.get(p) for p in gone} - {None}
        weights = np.array([par.new_absence_same_position if positions.get(p) in spots else 1.0 for p in available])
        spare = par.new_absence_share * float(sum(roster[p]["expected"] for p in gone))
        told = "si falta " + ", ".join(roster[p]["name"] for p in sorted(gone))
    else:
        # solo bajas: se reparte lo que los ausentes venían jugando (contando como 0 los partidos que ya se perdieron)
        absent = set(ctx.absent) & set(roster)
        available = [p for p in roster if p not in absent and roster[p]["last"] >= len(window) - par.candidate_games]
        expected = np.array([roster[p]["expected"] for p in available])
        spare, told = float(sum(roster[p]["usual"] for p in absent)), "ausencias confirmadas del equipo"
    minutes = pm.share_spare(expected, spare, par.ceiling, weights) if len(available) else expected
    factors: Dict[str, Tuple[float, str]] = {}
    for piece in PIECES:
        if (team_id, piece) in ctx.team_factors:
            value = float(ctx.team_factors[(team_id, piece)])
            factors[piece] = (value, f"ajuste del motor de equipos x{value:.2f} en {PIECE_NAMES[piece]}")
        elif piece in par.rival_columns and (team_id, par.rival_columns[piece]) in rivals:
            found = rivals[(team_id, par.rival_columns[piece])]
            factors[piece] = (found.value, found.note)
    out = []
    for player_id, final, usual in zip(available, minutes, expected):
        notes = [f"{told}: {final - usual:+.1f} min"] if spare else []
        out.append(_project_player(player_id, roster[player_id], float(final), par, positions.get(player_id), factors, notes))
    return sorted(out, key=lambda p: -p.minutes)


def project_game(pg: pd.DataFrame, tg: pd.DataFrame, ctx: GameContext, params: Optional[PlayerParams] = None,
                 positions: Optional[Mapping[int, str]] = None) -> List[PlayerProjection]:
    """Proyección de los jugadores de los dos equipos para el partido de `ctx`.

    `pg`: filas de `player_game` de los dos equipos; `tg`: filas de `team_game` (con las de sus rivales, para el ajuste por
    rival). Solo cuentan los partidos `in_model` que empezaron antes de `ctx.start_utc`. `positions`: player_id ->
    PG/SG/SF/PF/C. Si no se pasa, se lee de la columna `par.position_column` de `pg` cuando existe (el último valor de
    cada jugador). Sin posición, o con un valor que no es uno de esos cinco, la tasa se encoge hacia la media de la liga
    y la explicación lo dice."""
    par = params or load_params()
    if positions is None and par.position_column and par.position_column in pg.columns:
        known = pg[pg[par.position_column].notna()].sort_values("start_utc")
        positions = {int(k): str(v) for k, v in known.groupby("player_id")[par.position_column].last().items()}
    columns = sorted(set(par.rival_columns.values()))
    rivals = rival_factors(tg, ctx.home_id, ctx.away_id, ctx.start_utc, columns, par.rival_ridge, par.max_games,
                           par.min_games) if columns else {}
    out: List[PlayerProjection] = []
    for team_id in (int(ctx.home_id), int(ctx.away_id)):
        out.extend(_project_team(pg, tg, ctx, par, positions or {}, team_id, rivals))
    return out
