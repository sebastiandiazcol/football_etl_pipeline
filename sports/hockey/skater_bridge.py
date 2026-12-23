# sports/hockey/skater_bridge.py
"""Puente entre el dossier y el motor de patinadores NHL (`sports.hockey.skater_engine`).

Es lo que NHL declara en su configuración para `sports.player_bridge` (el puente común de NBA y NHL):

- `with_engine` (`[dossier] player_bridge`): recibe las filas de jugador que arma `sports.dossier.player_props` (línea
  de la casa, cuota, aciertos contra esa línea y la probabilidad del modelo simple) y pone en ellas lo que dice el
  motor: probabilidad a la línea de la fila, intervalo, proyección y partidos usados, con el nombre del modelo y el
  porqué. No añade ni quita filas y no toca la línea, las cuotas ni los aciertos.
- `load_extras` (`[dossier] player_extras`): la referencia de la liga guardada, con su antigüedad.
- `players_table`: la tabla de jugadores con una sola fuente por columna.
- `notes`: lo que el dossier dice del motor (de cuándo es la referencia, avisos y de dónde sale cada columna).

Quién recibe probabilidad no cambia: la regla del dossier de hoy manda (15 partidos con el dato desde su vuelta o su
cambio de rol). El motor puede estimar con toda la temporada, pero solo publica donde el dossier ya publicaba.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import pandas as pd

from sports.hockey import skater_engine as SE, skater_features as SF

MAX_AGE_DAYS = 7                  # referencia de la liga más vieja que esto: se sigue usando y el dossier dice cuántos días tiene
MISSING = "falta la referencia de la liga"
NOT_VALIDATED = "el motor de patinadores todavía no tiene validado este mercado"
SOURCE_ROW = "Referencia de la liga (motor de patinadores)"
# Sección 10 del dossier («Cálculo» de cada selección): qué cálculo es cada modelo del motor, en una frase. El puente
# común (`sports.player_bridge.calculation`) lo lee de la fila y lo imprime en la leyenda de las secciones 5 y 6, una
# entrada por texto distinto: aquí no va nada de un jugador en particular (eso sigue en `why`).
CALC_HOW = {"conjunto-caja": "acercadas a su posición en conjunto (estadísticas de la caja)",
            "conjunto-jugadas": "acercadas a su posición en conjunto (estadísticas de la caja y del jugada a jugada)",
            "simple": "cada una acercada sola a la media de su posición"}
CALC_WHY = "el motor tiene validado este mercado y partidos de este jugador"


def _naive_utc(value) -> pd.Timestamp:
    """La hora en UTC y sin zona, como la guarda Gold."""
    ts = pd.Timestamp(value)
    return ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts


def _now() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")


def _simple_name(cfg) -> str:
    """Nombre del modelo simple del deporte (el cálculo que ya hacía el dossier), como lo llama el puente común."""
    from sports import player_bridge

    return player_bridge.simple_name(cfg)


def _today(cfg, row: dict, reason: str) -> dict:
    """La fila tal como la dejó el modelo simple, con su nombre y por qué no se usó el motor (texto del puente común)."""
    from sports import player_bridge

    return player_bridge.fallback(cfg, [row], reason)[0]


def _reference(cfg, extras: Optional[dict]) -> Tuple[Optional[SE.LeagueReference], Optional[str]]:
    """(referencia de la liga que sirve, por qué falta). `extras` es lo que devuelve `load_extras`; None si el puente
    común no pudo ni llamarlo (su motivo está en `player_bridge.extras_reason`)."""
    if extras is None:
        from sports import player_bridge

        return None, player_bridge.extras_reason(cfg)
    stored = extras.get("reference")
    if not stored:
        return None, (str(extras["problem"]) if extras.get("problem") else None)
    try:
        return SE.LeagueReference.from_dict(stored), None
    except (KeyError, TypeError, ValueError):
        return None, "la referencia de la liga guardada no se pudo leer"


def _old(league: Optional[SE.LeagueReference], extras: Optional[dict]) -> Optional[int]:
    """Días que tiene la referencia, solo si pasa de `MAX_AGE_DAYS`. La antigüedad nunca apaga el modelo."""
    age = (extras or {}).get("age_days")
    return int(age) if league is not None and age is not None and age > MAX_AGE_DAYS else None


def _game(cfg, pg: pd.DataFrame, tg: pd.DataFrame, view: dict, extras: Optional[dict]):
    """El partido entero según el motor: ({player_id: {estadística: Projection}}, nota de la referencia, partidos que
    le faltan a cada jugador que cambió de equipo).

    Solo entran los partidos que empezaron ANTES del que se analiza. `extras` es lo que devuelve `load_extras`: la
    referencia de la liga guardada en `reference` (datos planos de `LeagueReference.to_dict`) con su antigüedad en
    `age_days` y, en `moved`, quién jugó con más de un equipo (`league_store.moved_skaters`); si no hay referencia, el
    motivo en `problem`. Sin referencia que sirva el motor usa su modelo de reserva y cada proyección lo dice; la nota
    añade por qué falta. La antigüedad no apaga nada: pasados `MAX_AGE_DAYS` días la nota dice cuántos tiene."""
    params = SE.load_params()
    lacking = [c for c in ("game_id", "team_id", "player_id", "start_utc", "position", cfg.raw["dossier"]["minutes_col"])
               if c not in pg.columns]
    if lacking:
        raise ValueError(f"faltan columnas en las filas de jugadores: {', '.join(lacking)}")
    start = _naive_utc(view["start_utc"])
    tg = tg[pd.to_datetime(tg["start_utc"]) < start]
    pg = pg[pd.to_datetime(pg["start_utc"]) < start]
    league, problem = _reference(cfg, extras)
    old = _old(league, extras)
    note = f"la referencia de la liga tiene {old} días" if old else (problem or "")
    here = {int(t) for t in pd.unique(pg["team_id"])} if len(pg) else set()
    missing = {int(player): sum(int(n) for team, n in by_team.items() if int(team) not in here)
               for player, by_team in ((extras or {}).get("moved") or {}).items()}
    engine = SE.SkaterEngine(SF.skater_table(cfg, pg, tg), params, league=league)
    return SE.game_projections(engine, tg, int(view["home"]["id"]), int(view["away"]["id"])), note, missing


def _moved_text(games: int) -> str:
    """Límite conocido: de quien cambió de equipo solo llegan los partidos con el de ahora."""
    lost = "su partido con el anterior no cuenta" if games == 1 else f"sus {games} partidos con el anterior no cuentan"
    return f"cambió de equipo: {lost}, solo los de su equipo de ahora"


def _held(row: dict, min_games: int) -> str:
    """Por qué el dossier no publica una probabilidad que el motor sí daría (la regla de hoy manda)."""
    if row["n"] < min_games:
        return (f"el dossier cuenta solo los partidos desde su vuelta o su cambio de rol y hay {row['n']} con el dato "
                f"(mínimo {min_games})")
    return str(row.get("discarded") or "el dossier de hoy no la publica")


def _why_not(x: Optional[SE.Projection], params: SE.SkaterParams, today_ok: bool) -> Optional[str]:
    """Por qué un número NO sale del motor y se queda el modelo simple; None si sale del motor.

    `today_ok`: el modelo simple tiene muestra para publicar (15 partidos con el dato desde su vuelta o cambio de
    rol). Si la tiene y el motor no puede dar probabilidad, se queda el simple: así nadie pierde la que ya tenía."""
    if x is None:
        return ("el motor de patinadores no tiene partidos de este jugador (no es jugador de campo o no jugó los "
                "últimos partidos de su equipo)")
    if x.mean is None:
        return f"el motor de patinadores no lo proyecta ({x.why})"
    if today_ok and not x.publishable:
        if x.games_used < params.min_games:
            return (f"el motor de patinadores solo tiene {x.games_used} partidos completos de este jugador "
                    f"(mínimo {params.min_games})")
        return f"uno de los dos equipos tiene menos de {params.min_games} partidos y el motor no da probabilidad"
    return None


def _engine_why(x: SE.Projection, note: str, lost: Optional[int]) -> str:
    """El porqué de un número del motor: el del motor, la nota de la referencia y, si cambió de equipo, lo que no cuenta."""
    return x.why + (f"; {note}" if note else "") + (f"; {_moved_text(lost)}" if lost else "")


def _calc(x: SE.Projection, params: SE.SkaterParams) -> dict:
    """`calc_name` (qué cálculo es) y `calc_why` (por qué ese) de una fila del motor, iguales para todas las filas de un
    mismo modelo. El modelo simple del motor dice por qué no se usó el conjunto al principio de su porqué."""
    variant = x.model.rsplit("/", 1)[-1]
    name = (f"motor de patinadores {x.model}: tasas por minuto de sus últimos {params.max_games} partidos como mucho, "
            f"{CALC_HOW.get(variant, variant)}, × minutos esperados × entorno del partido")
    return dict(calc_name=name, calc_why=x.why.split(": cada estadística", 1)[0] if variant == "simple" else CALC_WHY)


def with_engine(cfg, props: List[dict], pg: pd.DataFrame, tg: pd.DataFrame, view: dict, extras: Optional[dict] = None) -> List[dict]:
    """Las filas de `player_props` con los números del motor en los mercados que el motor tiene validados
    (`[markets] display` de `config/sports/nhl_players.toml`). Devuelve las mismas filas, en el mismo orden; todas
    salen con `model_name` y `why`, y las del motor también con `calc_name` y `calc_why` (lo que dice de ellas la
    leyenda de las secciones 5 y 6).

    - Fila que hoy lleva probabilidad: probabilidad a la línea de la fila, intervalo, proyección y partidos usados
      pasan a ser los del motor.
    - Fila que hoy NO la lleva (menos de 15 partidos desde su vuelta o cambio de rol, línea incoherente): sigue sin
      ella; solo cambia la proyección.
    - Mercado sin validar, jugador que el motor no proyecta, o fila que hoy lleva probabilidad y a la que el motor no
      puede dársela: se queda entera como hoy, a nombre del modelo simple, y lo dice."""
    params = SE.load_params()
    game, note, missing = _game(cfg, pg, tg, view, extras)
    d = cfg.raw["dossier"]
    min_games = int(d["min_games_publish"])
    out = []
    for row in props:
        cols = d["prop_stats"].get(row["family"]) or []
        if len(cols) != 1 or cols[0] not in params.display:
            out.append(_today(cfg, row, NOT_VALIDATED))
            continue
        x = game.get(int(row["player_id"]), {}).get(cols[0])
        reason = _why_not(x, params, row["n"] >= min_games and row.get("proj") is not None)
        if reason:
            out.append(_today(cfg, row, reason))
            continue
        why = _engine_why(x, note, missing.get(int(row["player_id"])))
        if row["model"] is None:
            if x.publishable:
                why += f"; sin probabilidad: {_held(row, min_games)}"
            out.append({**row, "proj": x.mean, "model_name": x.model, "why": why, **_calc(x, params)})
            continue
        line = float(row["line"])
        out.append({**row, "proj": x.mean, "model": x.prob_over(line), "ci90": x.prob_interval(line), "n": x.games_used,
                    "model_name": x.model, "why": why, **_calc(x, params)})
    return out


def _join(words: List[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " y " + words[-1]


def players_table(cfg, plist: List[dict], props: List[dict], pg: pd.DataFrame, tg: pd.DataFrame, view: dict,
                  extras: Optional[dict] = None) -> List[dict]:
    """La lista de jugadores del dossier (`sports.dossier.players`) con UNA fuente por columna y su nombre.

    En las estadísticas que el motor tiene validadas (tiros a puerta, puntos y asistencias) la proyección pasa a ser la
    del motor para todo jugador que el motor proyecta. `props` son las líneas de hoy ya pasadas por el puente: donde
    hay línea, la tabla enseña la proyección y el modelo de esa línea, así el mismo jugador nunca muestra dos números
    de lo mismo. Las demás columnas (goles) y los jugadores que el motor no proyecta (porteros) se quedan con el
    modelo simple. Cada estadística sale con `model_name` y `why`, y cada jugador también. Los promedios (últimos 5,
    10 y temporada), los minutos esperados, las muestras y las marcas no cambian."""
    params = SE.load_params()
    game, note, missing = _game(cfg, pg, tg, view, extras)
    d = cfg.raw["dossier"]
    simple = _simple_name(cfg)
    used_simple = lambda reason: f"Se usó el modelo simple ({simple}): {reason}."  # noqa: E731 - el texto del puente común
    min_games = int(d["min_games_publish"])
    lines = {(int(r["player_id"]), cols[0]): r for r in props
             for cols in [d["prop_stats"].get(r["family"]) or []] if len(cols) == 1}
    out = []
    for p in plist:
        pid = int(p["player_id"])
        lost = missing.get(pid)
        stats: Dict[str, Optional[dict]] = {}
        for stat, today in p["stats"].items():
            if today is None:
                stats[stat] = None
                continue
            line = lines.get((pid, stat))
            if line is not None and line.get("model_name") == simple:          # la línea de hoy se quedó como estaba: la tabla igual
                stats[stat] = {**today, "model_name": simple, "why": line["why"]}
                continue
            x = game.get(pid, {}).get(stat)
            reason = (NOT_VALIDATED if stat not in params.display else
                      _why_not(x, params, today.get("n", 0) >= min_games and today.get("proj") is not None))
            if reason:
                stats[stat] = {**today, "model_name": simple, "why": used_simple(reason)}
                continue
            stats[stat] = {**today, "proj": x.mean if line is None else line["proj"],
                           "model_name": x.model if line is None else line["model_name"], "why": _engine_why(x, note, lost)}
        mine = [c for c, _ in d["player_stats"] if stats.get(c) and stats[c]["model_name"] != simple]
        if mine:
            rest = [lab for c, lab in d["player_stats"] if stats.get(c) and c not in mine]
            used = game[pid][mine[0]].games_used
            games = "su único partido" if used == 1 else f"sus últimos {used} partidos"
            why = (f"{_join([lab for c, lab in d['player_stats'] if c in mine])}: motor de patinadores con {games}"
                   + (f" ({_moved_text(lost)})" if lost else "")
                   + (f"; {_join(rest)}: modelo simple ({simple})" if rest else "") + ".")
            out.append({**p, "stats": stats, "model_name": stats[mine[0]]["model_name"], "why": why})
        else:
            shown = [stats[c] for c in params.display if stats.get(c)] or [s for s in stats.values() if s]
            out.append({**p, "stats": stats, "model_name": simple,
                        "why": shown[0]["why"] if shown else used_simple("no hay estadísticas de este jugador")})
    return out


def notes(cfg, plist: List[dict], props: List[dict], extras: Optional[dict] = None, now=None) -> dict:
    """Lo que el dossier dice del motor de patinadores, en tres sitios:

    - `sources`: fila para «De dónde sale cada dato»: hasta qué partido llega la referencia de la liga y cuántos días
      tiene (junto a la fecha de los datos);
    - `alerts`: avisos para la sección 3 (referencia de más de `MAX_AGE_DAYS` días, o que falta);
    - `method`: párrafo para la sección de jugadores: de qué modelo sale cada columna de la tabla.

    `plist` y `props` son los que ya pasaron por `players_table` y `with_engine`: las notas cuentan lo que el archivo
    trae de verdad. `now` no se usa: los días de la referencia vienen de `load_extras`, igual que en las filas."""
    from sports.dossier import local_day

    d = cfg.raw["dossier"]
    params = SE.load_params()
    simple = _simple_name(cfg)
    league, problem = _reference(cfg, extras)
    engine_names = sorted({r["model_name"] for r in [*plist, *props] if r.get("model_name") and r["model_name"] != simple})
    sources, alerts, method = [], [], []
    if league is not None:
        age = (extras or {}).get("age_days")
        day = f"{local_day(cfg, league.last_game):%d/%m/%Y}" if league.last_game else "sin dato"
        when = "" if age is None else " (hace menos de un día)" if age <= 0 else " (hace 1 día)" if age == 1 else f" (hace {int(age)} días)"
        sources.append((SOURCE_ROW, "cálculo propio con los partidos de toda la liga",
                        f"partidos hasta el {day}{when}; {league.games} partidos de {league.teams} equipos"))
        old = _old(league, extras)
        if old and engine_names:
            alerts.append(f"- Jugadores: la referencia de la liga del motor de patinadores tiene {old} días (partidos hasta el "
                          f"{day}; compara con «Datos hasta»). Se sigue usando: la actualización diaria la refresca.")
    else:
        problem = problem or MISSING
        sources.append((SOURCE_ROW, "sin dato", f"{problem}: el motor de patinadores usa su modelo simple"))
        if engine_names:
            alerts.append(f"- Jugadores: {problem}. El motor de patinadores usa su modelo simple ({params.name}/simple): cada "
                          "estadística se acerca sola a la media de su posición en estos dos equipos.")
    if not plist:
        return {"sources": sources, "alerts": alerts, "method": method}
    if not engine_names:
        method = [f"**Motor de patinadores.** No se usó en este archivo: todas las proyecciones de jugador salen del modelo "
                  f"simple ({simple}), el del párrafo anterior.", ""]
        return {"sources": sources, "alerts": alerts, "method": method}
    mine = [lab for c, lab in d["player_stats"] if c in params.display]
    rest = [lab for c, lab in d["player_stats"] if c not in params.display]
    priced = sum(1 for p in plist if p.get("model_name") and p["model_name"] != simple)
    left = len(plist) - priced
    how = ("acerca sus números a los de su posición con la referencia de toda la liga" if league is not None else
           f", como {problem}, acerca cada estadística por separado a la media de su posición en estos dos equipos")
    text = (f"**Motor de patinadores.** En la tabla de abajo, {_join(mine)} salen del motor de patinadores "
            f"({' y '.join(engine_names)}) en {priced} de {len(plist)} jugadores: mira hasta los últimos {params.max_games} "
            f"partidos de cada jugador en la temporada y{'' if how.startswith(',') else ' '}{how}.")
    if rest:
        text += f" {_join(rest)} {'sale' if len(rest) == 1 else 'salen'} siempre del modelo simple ({simple}), el del párrafo anterior"
        if left:
            who = "del jugador" if left == 1 else f"de los {left} jugadores"
            text += f"; también todo lo {who} que el motor no proyecta (porteros, o quien no jugó los últimos partidos de su equipo)"
        text += "."
    text += (" Promedios y minutos esperados no cambian. En «Líneas de jugador de hoy» la probabilidad sale para los mismos "
             f"jugadores que antes: hacen falta {int(d['min_games_publish'])} partidos con el dato desde su vuelta o su cambio "
             "de rol.")
    return {"sources": sources, "alerts": alerts, "method": [text, ""]}


def load_extras(cfg, now=None) -> dict:
    """Lo que el puente necesita además de las filas: la referencia de la liga guardada (`league_store`), quién jugó
    con más de un equipo y cuántos días tiene la referencia (del último partido que incluye a hoy).

    Nunca lanza. Si no hay referencia o no se pudo leer devuelve `reference` = None y el motivo en `problem`, para que
    cada fila lo diga; de un fallo de la base solo cuenta el tipo de error (su texto puede traer la conexión)."""
    from sports.hockey import league_store

    try:
        stored = league_store.load(cfg, SE.load_params().name)
    except Exception as exc:  # noqa: BLE001 - sin referencia el motor usa su modelo de reserva y lo dice
        return {"reference": None, "problem": f"no se pudo leer la referencia de la liga guardada ({type(exc).__name__})"}
    if stored is None:
        return {"reference": None, "problem": "no hay referencia de la liga guardada"}
    today = _naive_utc(now if now is not None else _now())
    last = pd.to_datetime(stored.get("last_game"), errors="coerce")
    age = None if pd.isna(last) else max(int((today - _naive_utc(last)).days), 0)
    return {**stored, "age_days": age, "problem": None}
