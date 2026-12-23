"""Conexión del motor de jugadores NBA (`player_engine`) con el dossier, a través de `sports.player_bridge`.

`config/sports/nba.toml` lo declara en `[dossier]`:

    player_bridge = "sports.basketball.player_bridge:with_engine"         # líneas de jugador de hoy
    player_table  = "sports.basketball.player_bridge:table_with_engine"   # tabla de jugadores (sección 9)
    player_notes  = "sports.basketball.player_bridge:notes"               # lo que el archivo dice del motor

Reglas (del coordinador, 2026-12-23, con las medidas del informe
`docs/superpowers/reports/2026-12-23-nba-jugadores-medicion.md`; la de la posición la puso el autor de la conexión al
medir qué pasa sin ella, sección 15 del informe):

- Quién tiene probabilidad es exactamente quien la tiene hoy. Donde el modelo simple no publica (menos de 15 partidos
  desde una ausencia larga o un cambio de rol, o una línea que no cuadra con las otras del jugador) tampoco publica el
  motor: la fila conserva su motivo y lleva la proyección del motor.
- Un jugador sale entero con un solo modelo. Si el motor no puede dar alguno de sus números (no lo proyecta, le falta
  un dato, o se abstendría donde hoy hay probabilidad), todas sus filas y su fila de la tabla se quedan con los números
  de hoy, a nombre del modelo simple, y dicen por qué. Así la tabla de jugadores y la de líneas nunca muestran dos
  números distintos para lo mismo.
- Un mercado que el motor no cubre se queda con el número de hoy y lo dice; no arrastra a los demás.
- El motor solo lleva a un jugador si conoce su posición (columna `position_role` de Gold). Medido: sin ella el ritmo de
  rebotes se acerca a la media de toda la liga y sale alto en bases y escoltas y bajo en pívots (en sus «más de», entre 4
  y 11 puntos de más o de menos). Mientras Gold no traiga esa columna, todos los jugadores siguen con el modelo simple.
- Al motor no se le pasa la lista de bajas guardada: medido, con ella las probabilidades altas prometen de más.
- La línea, las cuotas y los aciertos no se tocan (lo comprueba `sports.player_bridge`).

- Con `[dossier] player_simulation = true` y el partido del motor de equipos (`view["team_projection"]`, lo pone el
  dossier), la probabilidad, la proyección y el rango de quien lleva el motor salen de la simulación conjunta
  (`game_sim`): los mismos sorteos para el partido y todos sus jugadores. El ancho del intervalo es el del motor. Si no
  se puede simular quedan los números del motor y el dossier lo dice.

`rungs` responde los escalones «N o más» de la casa («10+ puntos»). Todavía no salen en el dossier.
"""
from __future__ import annotations

import logging
import math
from collections import Counter
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

from sports import player_bridge as pb
from sports.basketball import game_sim as gs
from sports.basketball import player_engine as pe

log = logging.getLogger(__name__)

# Columnas de Gold que suma cada mercado -> nombre del mercado en el motor.
ENGINE_STAT = {frozenset({"pts"}): "pts", frozenset({"reb"}): "reb", frozenset({"ast"}): "ast", frozenset({"fg3m"}): "fg3m",
               frozenset({"pts", "reb", "ast"}): "pra", frozenset({"pts", "reb"}): "pr", frozenset({"pts", "ast"}): "pa",
               frozenset({"reb", "ast"}): "ra"}
LADDER_SUFFIX = "_ladder"       # así guarda el lector de escaleras la familia de un escalón
STALE_DAYS = 28                 # valores típicos más viejos que esto: aviso en el dossier
# Columnas que el motor lee como números; la base externa puede devolverlas como texto o como decimales.
NUMERIC = ("game_id", "team_id", "opp_id", "player_id", "in_model", "is_home", "minutes", "seconds", "started", "poss", "pts",
           "opp_pts", "reb", "ast", "fg3m", "fg3a", "fgm", "ftm")
TYPICAL = "Valores típicos del motor de jugadores (ritmos por posición y escenarios de minutos)"
OWN = "cálculo propio con los partidos guardados"
NO_POSITION = "el motor de jugadores no conoce la posición de este jugador"
NO_POSITION_WHY = "sin ella sus rebotes salen sesgados: altos en bases y escoltas, bajos en pívots"
# «Cálculo» de las selecciones del motor (columna y leyenda de las secciones 5 y 6): igual en todas sus filas.
CALC_NAME = ("motor de jugadores {model}: ritmo por minuto del jugador, acercado al de su posición cuando ha jugado poco, "
             "× minutos esperados, repetido en {nodes} escenarios de minutos")
CALC_WHY = "el motor conoce su posición y tiene los datos que pide; sus cautelas medidas están en la sección 9"
CAUTIONS = ("**Cautelas del motor de jugadores.** Medido en 78 partidos que no vio al ajustarse (24.245 líneas): en "
            "conjunto acierta más que el modelo simple, pero en titulares habituales (28 minutos o más) acierta lo mismo "
            "que la media de la temporada del jugador, no más. Cuando da 80 % o más promete de más: lo que pasó quedó "
            "unos 2 puntos por debajo de lo que decía (decía 94 %, pasó 92 %), sobre todo en rebotes y en las combinadas "
            "que los llevan; falta revisar con más partidos si también promete de más en triples de titulares. No usa "
            "noticias ni la lista de bajas: confirma quién juega. No se ha comparado con las cuotas de la casa: nada de "
            "esto prueba valor.")
NO_SIM = "Sin simulación conjunta"
SIM_ROW = "Leído en {runs} partidos simulados (los mismos partidos simulados para todos los jugadores), solo en los que juega."
SIM_CALC = ("simulación conjunta: {runs} partidos sorteados con el motor de equipos y el de jugadores a la vez; los minutos suman 240 "
            "y los puntos de los jugadores suman los de su equipo")
SIM_WHY = "el motor conoce su posición; medida en 78 partidos no vistos, la simulación empata con el motor por separado"
SIM_TEXT = ("**Simulación conjunta («+sim-v1»).** Las probabilidades de esas filas se leen en {runs} partidos sorteados enteros: en cada uno "
            "los minutos de cada equipo suman 240 (265 con prórroga), los titulares juegan menos si hay paliza, los puntos de los "
            "jugadores suman los de su equipo, no hay más asistencias que canastas y los rebotes siguen los tiros fallados. Medido en 78 "
            "partidos no vistos (24.245 líneas): empata con el motor por separado (log loss 0.6472 contra 0.6483, diferencia dentro del "
            "ruido); lo que añade es coherencia entre mercados, no acierto probado. El partido entero (ganador, hándicap, totales) sigue "
            "con el modelo publicado, a unas décimas de punto de lo que sale en los sorteos (2 puntos en el peor caso). Los «minutos "
            "esperados» de las tablas son los del motor.")
_LAST: dict = {}                # la última proyección: las líneas, la tabla y los escalones de un partido usan la misma


# ----------------------------------------------------------------------------- el motor, una vez por partido

def _when(ts) -> pd.Timestamp:
    """Hora UTC sin zona, como las tablas ya limpias."""
    t = pd.Timestamp(ts)
    return t.tz_convert("UTC").tz_localize(None) if t.tzinfo is not None else t


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    """Copia con las fechas en UTC sin zona y los números como números."""
    out = df.copy()
    if "start_utc" in out:
        try:
            out["start_utc"] = pd.to_datetime(out["start_utc"], utc=True, format="ISO8601").dt.tz_localize(None)
        except (ValueError, TypeError):
            out["start_utc"] = pd.to_datetime(out["start_utc"], utc=True).dt.tz_localize(None)
    for col in NUMERIC:
        if col in out and not pd.api.types.is_numeric_dtype(out[col]):
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


def _digest(df: pd.DataFrame) -> tuple:
    try:
        return len(df), int(pd.util.hash_pandas_object(df, index=False).sum())
    except Exception:  # noqa: BLE001 - una tabla que no se deja resumir no comparte proyección con ninguna otra
        return len(df), object()


def projection(pg: pd.DataFrame, tg: pd.DataFrame, view: dict) -> Tuple[pe.PlayerParams, Dict[int, pe.PlayerProjection]]:
    """(parámetros, {player_id: proyección del motor}) para el partido de `view`, con los datos guardados y sin bajas."""
    par = pe.load_params()
    home, away, start = int(view["home"]["id"]), int(view["away"]["id"]), _when(view["start_utc"])
    key = (home, away, str(start), view.get("game_id"), _digest(pg), _digest(tg), repr(par))
    entry = _LAST.get("entry")                              # (clave, jugadores): se guarda y se lee de una sola vez,
    if entry is None or entry[0] != key:                    # así dos sesiones a la vez no se cruzan los partidos
        clean_pg, clean_tg = _clean(pg), _clean(tg)
        ctx = pe.default_context(clean_tg, home, away, start, game_id=view.get("game_id"), max_games=par.max_games)
        entry = (key, {int(p.player_id): p for p in pe.project_game(clean_pg, clean_tg, ctx, par)})
        _LAST["entry"] = entry
    return par, entry[1]


def simulation(cfg, pg: pd.DataFrame, tg: pd.DataFrame, view: dict) -> Tuple[Optional[gs.GameSim], Optional[str]]:
    """(partido simulado, None) o (None, por qué no hay). Se calcula una vez por partido. (None, None): apagada."""
    if not cfg.raw["dossier"].get("player_simulation"):
        return None, None
    team = view.get("team_projection")
    if team is None or not team.ok:
        return None, "el motor de equipos no da este partido" + (f" ({team.reason})" if team is not None else "")
    par, players = projection(pg, tg, view)
    key = (team.mu_home, team.mu_away, team.pace)
    entry = _LAST.get("sim")                                # (jugadores, equipo, simulación, motivo)
    if entry is None or entry[0] is not players or entry[1] != key:
        try:
            seed = gs.seed_for(view.get("game_id"), view["home"]["id"], view["away"]["id"], _when(view["start_utc"]))
            entry = (players, key, gs.simulate(team, list(players.values()), seed, engine=par), "faltan jugadores conocidos en algún equipo")
        except Exception as exc:  # noqa: BLE001 - sin simulación quedan los números del motor
            log.exception("Simulación conjunta de NBA sin calcular")
            entry = (players, key, None, f"el cálculo falló ({type(exc).__name__})")
        _LAST["sim"] = entry
    return entry[2], (None if entry[2] is not None else entry[3])


def _stat(cfg, family) -> Optional[str]:
    """Mercado del motor para una familia de línea (`player_points` -> `pts`); None si el motor no lo cubre."""
    columns = (cfg.raw["dossier"].get("prop_stats") or {}).get(family)
    return ENGINE_STAT.get(frozenset(columns)) if columns else None


def _table_stats(cfg) -> List[tuple]:
    """[(columna, etiqueta, mercado del motor o None)] de la tabla de jugadores."""
    return [(col, label, ENGINE_STAT.get(frozenset({col}))) for col, label in cfg.raw["dossier"]["player_stats"]]


def _problem(cfg, player: Optional[pe.PlayerProjection], rows: Iterable[dict]) -> Optional[str]:
    """Por qué el motor no puede llevar a este jugador (None si puede): se decide por jugador, no por fila."""
    if player is None:
        return "el motor de jugadores no proyecta a este jugador (sin minutos en los últimos partidos de su equipo)"
    if player.position is None:
        return f"{NO_POSITION} ({NO_POSITION_WHY})"
    for _, label, stat in _table_stats(cfg):
        if stat is not None and player.stats[stat].mean is None:
            return f"al motor de jugadores le falta un dato de este jugador ({label.lower()})"
    for r in rows:
        stat = _stat(cfg, r["family"])
        if stat is None:
            continue
        s = player.stats.get(stat)
        if s is None or s.mean is None:
            return f"al motor de jugadores le falta un dato de este jugador ({pe.STAT_NAMES.get(stat, stat)})"
        if r.get("model") is not None and s.pmf is None:
            return f"el motor de jugadores no da probabilidad en {pe.STAT_NAMES.get(stat, stat)} y el modelo simple sí ({s.why})"
    return None


def _simple(cfg, row: dict, problem: str) -> dict:
    return {**row, "model_name": pb.simple_name(cfg), "why": pb.simple_why(cfg, problem)}


def _sd(s: pe.StatProjection) -> Optional[float]:
    if s.pmf is None:
        return None
    counts = np.arange(len(s.pmf))
    mean = float((counts * s.pmf).sum())
    return float(math.sqrt(max(float((counts * counts * s.pmf).sum()) - mean * mean, 0.0)))


# ----------------------------------------------------------------------------- líneas de jugador de hoy

def with_engine(cfg, props: List[dict], pg: pd.DataFrame, tg: pd.DataFrame, view: dict, extras=None) -> List[dict]:
    """Las filas de `sports.dossier.player_props` con la probabilidad, el intervalo, la proyección, la muestra y los
    minutos del motor, cada una con `model_name` y `why`."""
    par, players = projection(pg, tg, view)
    mine: Dict[int, List[dict]] = {}
    for r in props:
        mine.setdefault(int(r["player_id"]), []).append(r)
    problems = {pid: _problem(cfg, players.get(pid), rows) for pid, rows in mine.items()}
    led = any(not problems[int(r["player_id"])] and _stat(cfg, r["family"]) for r in props)
    sim, no_sim = simulation(cfg, pg, tg, view) if led else (None, None)
    out = []
    for r in props:
        stat, pid = _stat(cfg, r["family"]), int(r["player_id"])
        if stat is None:
            out.append(_simple(cfg, r, "el motor de jugadores no cubre este mercado"))
        elif problems[pid]:
            out.append(_simple(cfg, r, problems[pid]))
        else:
            row = _engine_row(r, players[pid], stat, par)
            if sim is not None:
                row = _simulated_row(row, sim, players[pid], stat, par)
            elif no_sim:
                row["why"] += f" {NO_SIM}: {no_sim}."
            out.append(row)
    return out


def _engine_row(r: dict, player: pe.PlayerProjection, stat: str, par: pe.PlayerParams) -> dict:
    s = player.stats[stat]
    row = {**r, "proj": float(s.mean), "n": int(s.games), "exp_minutes": float(player.minutes), "sd": None,
           "range90": list(s.interval) if s.interval else None, "model_name": par.model,
           "calc_name": CALC_NAME.format(model=par.model, nodes=len(par.nodes[0])), "calc_why": CALC_WHY}
    if r.get("model") is None:                              # hoy no hay probabilidad aquí: con el motor tampoco
        reason = r.get("discarded") or "muestra insuficiente"
        row.update(model=None, ci90=None,
                   why=f"Motor de jugadores ({par.model}): {s.why}. Sin probabilidad, igual que con el modelo simple: {reason}.")
    else:
        line = float(r["line"])
        row.update(model=float(s.prob_over(line)), ci90=_interval(player, stat, line), sd=_sd(s),
                   why=f"Motor de jugadores ({par.model}): {s.why}.")
    return row


def _simulated_row(row: dict, sim: gs.GameSim, player: pe.PlayerProjection, stat: str, par: pe.PlayerParams) -> dict:
    """La fila del motor leída en los partidos simulados. El intervalo conserva su ancho, alrededor del número simulado."""
    pid = player.player_id
    row = {**row, "proj": sim.mean(pid, stat), "model_name": sim_name(par, sim), "calc_name": SIM_CALC.format(runs=sim.runs),
           "calc_why": SIM_WHY, "why": f"{row['why']} {SIM_ROW.format(runs=sim.runs)}"}
    if player.stats[stat].pmf is not None:
        row["range90"] = list(sim.interval(pid, stat))
    if row.get("model") is not None:
        p, old = sim.prob_over(pid, stat, float(row["line"])), row["model"]
        ends = None if row["ci90"] is None else tuple(float(min(max(p + e - old, 0.0), 1.0)) for e in row["ci90"])
        row.update(model=p, ci90=ends, sd=sim.sd(pid, stat))
    return row


def sim_name(par: pe.PlayerParams, sim) -> str:
    return f"{par.model}+{sim.model}"


def _interval(player: pe.PlayerProjection, stat: str, line: float) -> Optional[Tuple[float, float]]:
    ends = player.prob_interval(stat, line)
    return None if ends is None else (float(ends[0]), float(ends[1]))


# ----------------------------------------------------------------------------- tabla de jugadores (sección 9)

def table_with_engine(cfg, plist: List[dict], props: List[dict], pg: pd.DataFrame, tg: pd.DataFrame, view: dict,
                      extras=None) -> List[dict]:
    """Los jugadores de `sports.dossier.players` con los minutos esperados y, en las columnas que el motor cubre, la
    proyección del motor y los partidos en que se apoya. `props`: las líneas ya pasadas por `with_engine`; quien tenga
    una con el modelo simple sale entero con el modelo simple."""
    par, players = projection(pg, tg, view)
    simple = pb.simple_name(cfg)
    demoted = {int(r["player_id"]) for r in props if r.get("model_name") == simple and _stat(cfg, r["family"]) is not None}
    problems = {int(p["player_id"]): _problem(cfg, players.get(int(p["player_id"])), ()) for p in plist}
    sim = simulation(cfg, pg, tg, view)[0] if any(v is None for v in problems.values()) else None
    out = []
    for p in plist:
        pid = int(p["player_id"])
        player = players.get(pid)
        problem = problems[pid]
        if problem is None and pid in demoted:
            problem = "una de sus líneas de hoy quedó con el modelo simple y un jugador no lleva dos modelos a la vez"
        if problem:
            out.append(_simple(cfg, p, problem))
            continue
        stats, kept = dict(p["stats"]), []
        for col, label, stat in _table_stats(cfg):
            if stat is None:
                kept.append(label.lower())
            elif stats.get(col) is not None:
                mean = player.stats[stat].mean if sim is None else sim.mean(pid, stat)
                stats[col] = {**stats[col], "proj": float(mean), "n": int(player.stats[stat].games)}
        why = f"Motor de jugadores ({par.model}): {player.stats['reb'].why}."
        if sim is not None:
            why += f" {SIM_ROW.format(runs=sim.runs)}"
        if kept:
            why += f" Siguen con el modelo simple ({simple}): {', '.join(kept)}."
        out.append({**p, "exp_minutes": float(player.minutes), "minutes_n": int(player.games), "stats": stats,
                    "model_name": par.model if sim is None else sim_name(par, sim), "why": why})
    return out


# ----------------------------------------------------------------------------- lo que el archivo dice del motor

def notes(cfg, plist: List[dict], props: List[dict], extras=None, now=None) -> dict:
    """Fila de frescura de los valores típicos, aviso si tienen más de `STALE_DAYS` días, y los dos párrafos de la
    sección 9 (qué modelo hace cada número y las cautelas medidas). Si ninguna fila usó el motor, solo el aviso."""
    par = pe.load_params()
    simple = pb.simple_name(cfg)
    rows = [*props, *plist]
    switched = bool(cfg.raw["dossier"].get("player_simulation"))
    used = [r for r in rows if str(r.get("model_name") or "").split("+")[0] == par.model]
    simulated = any("+" in r["model_name"] for r in used)
    if not used:
        whys = [str(r.get("why") or "") for r in rows]
        if not rows:
            return dict(alerts=[])
        if sum(NO_POSITION in w for w in whys) * 2 >= len(whys):       # Gold sin la columna de posición
            return dict(alerts=[f"- Motor de jugadores ({par.model}) sin usar en este archivo: estos datos no traen la "
                                f"posición de los jugadores (columna `{par.position_column or 'position_role'}`) y "
                                f"{NO_POSITION_WHY.replace('sus rebotes', 'los rebotes del motor')}. Las filas de jugador "
                                f"usan el modelo simple ({simple})."
                                + (" Tampoco se usa la simulación conjunta del partido, que parte de ese motor." if switched else "")])
        return dict(alerts=[f"- Motor de jugadores ({par.model}) sin usar en este archivo. "
                            f"{Counter(whys).most_common(1)[0][0]}".rstrip()])
    sources, alerts = _freshness(par, now or datetime.now(timezone.utc))
    if switched and not simulated:
        reason = next((r["why"].split(f"{NO_SIM}: ")[1] for r in used if f"{NO_SIM}: " in str(r.get("why"))), "no se pudo calcular.")
        alerts.append(f"- {NO_SIM} del partido: {reason} Las líneas de jugador usan el motor por separado.")
    recent = float(par.recent_weight)
    method = [f"**Qué modelo hace cada número de jugador.** Las filas con «{par.model}» en «Modelo usado» salen del motor "
              f"de jugadores, no del cálculo de arriba: minutos esperados = {recent * 100:.0f} % de la media reciente (cada "
              f"{par.half_life:g} partidos el peso baja a la mitad) + {(1 - recent) * 100:.0f} % de la media de sus partidos "
              f"(hasta los últimos {par.max_games} del equipo; el n junto a los minutos son los partidos del jugador que "
              f"entran). Cada estadística = ritmo por minuto del jugador, acercado al de su posición cuando ha jugado poco, "
              f"por los minutos, repetido en {len(par.nodes[0])} escenarios de minutos (de jugar mucho menos a mucho más de "
              "lo esperado): la probabilidad ya cuenta el riesgo de un partido corto. Triples = intentos × acierto, con el "
              "acierto acercado al de la liga; puntos = triples, dobles y tiros libres por separado; las combinadas se "
              "suman dentro de cada escenario. Quién tiene probabilidad es quien la tenía con el modelo simple (15 partidos "
              "desde una ausencia larga o un cambio de rol). El motor solo lleva a jugadores cuya posición conoce (sin ella "
              f"sus rebotes salen sesgados) y un jugador nunca lleva dos modelos a la vez: las filas con «{simple}» usan el "
              "cálculo de arriba y el motivo de cada una está en `why`, en el JSON. «Min. similares» se sigue contando "
              "alrededor de la media de los últimos 5 partidos, que puede diferir un poco de los minutos esperados del motor.",
              "", *([SIM_TEXT.format(runs=gs.load_params().runs), ""] if simulated else []), CAUTIONS, ""]
    return dict(sources=sources, alerts=alerts, method=method)


def _freshness(par: pe.PlayerParams, now) -> Tuple[list, list]:
    if not par.typical_cut:
        return ([(TYPICAL, OWN, "sin fecha de medición registrada")],
                ["- Los valores típicos del motor de jugadores no tienen fecha de medición: conviene volver a medirlos "
                 "(`tools/nba_player_check.py --typical`) antes de fiarse de las probabilidades de jugador."])
    cut = pd.Timestamp(par.typical_cut).normalize()
    age = int((_when(now).normalize() - cut).days)
    ago = f"hace {age} día{'' if age == 1 else 's'}"
    alerts = [f"- Los valores típicos del motor de jugadores (ritmos por posición y escenarios de minutos) se midieron con "
              f"partidos hasta el {cut:%d/%m/%Y}, {ago}: más de {STALE_DAYS}. Conviene volver a medirlos "
              "(`tools/nba_player_check.py --typical`) antes de fiarse de las probabilidades de jugador."] if age > STALE_DAYS else []
    # Edad negativa: un dossier armado con fecha anterior a la medición (rehacer un partido pasado). No se dice «hace −3 días».
    shown = "" if age < 0 else " (hoy)" if age == 0 else f" ({ago})"
    return [(TYPICAL, OWN, f"medidos con partidos hasta el {cut:%d/%m/%Y}{shown}")], alerts


# ----------------------------------------------------------------------------- escalones «N o más»

def rungs(cfg, offers, pg: pd.DataFrame, tg: pd.DataFrame, view: dict, names: Optional[dict] = None) -> List[dict]:
    """Una fila por oferta «N o más» guardada, en su mismo orden: probabilidad del motor de llegar a N (`model`), su
    intervalo (`ci90`), los partidos usados (`games`), el modelo y por qué.

    `offers`: filas (lista de dicts o tabla) con `participant` (nombre en la casa) o `player_id`; `family` (la de la
    línea normal, con o sin el sufijo `_ladder` del lector de escaleras); `n` o `line` (= N − 0,5); `odds`, `house` y
    `fetched_at`, que salen tal cual; y, si viene, `scope` (solo se calcula el partido completo, «game»).
    Una oferta sin `n` ni `line` sale sin número y no tumba a las demás.
    `names`: {nombre en la casa: `core.names.Match`} si ya se casaron los nombres.

    Sin número (`model` vacío) y con el motivo en `why`: jugador sin identificar, que el motor no proyecta o del que
    no conoce la posición, mercado que el motor no cubre, oferta de un cuarto o una mitad, dato que falta, o jugador sin
    probabilidad por la regla de los 15 partidos. Son ofertas de un solo lado: aquí no se opina del precio ni se le
    quita el margen a la casa."""
    items = offers.to_dict("records") if isinstance(offers, pd.DataFrame) else [dict(o) for o in offers]
    items = [{k: (None if _blank(v) else v) for k, v in o.items()} for o in items]
    if not items:
        return []
    par, players = projection(pg, tg, view)
    found = _player_ids(items, players, names)
    out = []
    for o in items:
        family = str(o.get("family") or "")
        family = family[:-len(LADDER_SUFFIX)] if family.endswith(LADDER_SUFFIX) else family
        n = _rung(o)
        pid = o.get("player_id") if o.get("player_id") is not None else found.get(o.get("participant"))
        stat = _stat(cfg, family)
        player = players.get(int(pid)) if pid is not None else None
        row = dict(player_id=None if pid is None else int(pid), participant=o.get("participant"),
                   name=player.name if player else None, team_id=player.team_id if player else None, family=family,
                   stat=stat, n=n, line=None if n is None else n - 0.5, odds=o.get("odds"), house=o.get("house"),
                   fetched_at=o.get("fetched_at"),
                   model=None, ci90=None, games=None, proj=None, exp_minutes=None, model_name=par.model, why=None)
        s = player.stats.get(stat) if player is not None and stat is not None else None
        if pid is None:
            row["why"] = "Sin número: no se pudo identificar al jugador entre los que el motor proyecta para los dos equipos."
        elif n is None:
            row["why"] = "Sin número: la oferta no dice cuántos (N)."
        elif o.get("scope") not in (None, "game"):
            row["why"] = "Sin número: el motor de jugadores solo calcula el partido completo."
        elif player is None:
            row["why"] = "Sin número: el motor de jugadores no proyecta a este jugador (sin minutos en los últimos partidos de su equipo)."
        elif player.position is None:
            row["why"] = f"Sin número: {NO_POSITION} ({NO_POSITION_WHY})."
        elif stat is None:
            row["why"] = "Sin número: el motor de jugadores no cubre este mercado."
        elif s is None or s.mean is None:
            row["why"] = f"Sin número: al motor de jugadores le falta un dato de este jugador ({pe.STAT_NAMES.get(stat, stat)})."
        else:
            row.update(games=int(s.games), proj=float(s.mean), exp_minutes=float(player.minutes),
                       why=f"Motor de jugadores ({par.model}): {s.why}.")
            if s.pmf is not None:
                row.update(model=float(s.at_least(n)), ci90=_interval(player, stat, n - 0.5))
        out.append(row)
    return out


def _blank(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))


def _rung(o: dict) -> Optional[int]:
    """N de una oferta «N o más»: viene en `n` o sale de la línea (N − 0,5). None si la oferta no trae ninguna."""
    if o.get("n") is not None:
        return int(o["n"])
    return None if o.get("line") is None else int(round(float(o["line"]) + 0.5))


def _player_ids(items: List[dict], players: Dict[int, pe.PlayerProjection], names: Optional[dict]) -> Dict[str, int]:
    """{nombre en la casa: player_id} de los que se pueden identificar sin duda."""
    wanted = sorted({str(o["participant"]) for o in items if o.get("player_id") is None and o.get("participant")})
    if not wanted:
        return {}
    if names is None:
        from core.names import resolve

        names = resolve(wanted, [dict(id=int(p.player_id), name=p.name, team_id=int(p.team_id)) for p in players.values()])
    return {name: int(m.player_id) for name, m in names.items() if m is not None and m.ok and m.player_id is not None}
