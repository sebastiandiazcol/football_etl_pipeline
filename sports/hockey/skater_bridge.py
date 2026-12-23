# sports/hockey/skater_bridge.py
"""Puente entre el dossier y el motor de patinadores NHL (`sports.hockey.skater_engine`).

El dossier arma hoy sus filas de jugador con `sports.dossier.player_props` (línea de la casa, cuota, aciertos contra
esa línea y la probabilidad del cálculo de hoy). `with_engine` recibe esas filas y pone en ellas lo que dice el motor:
probabilidad a la línea de la fila, intervalo, proyección y partidos usados, con el nombre del modelo y el porqué.
No añade ni quita filas y no toca la línea, las cuotas ni los aciertos.
"""
from __future__ import annotations

from typing import Dict, List, Optional

import pandas as pd

from sports.hockey import skater_engine as SE, skater_features as SF

TODAY = "cálculo de hoy"          # nombre del cálculo que ya hacía el dossier (`sports.dossier.player_props`)


def _naive_utc(value) -> pd.Timestamp:
    """La hora en UTC y sin zona, como la guarda Gold."""
    ts = pd.Timestamp(value)
    return ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts


MAX_AGE_DAYS = 7                  # referencia de la liga más vieja que esto: se sigue usando y la fila dice cuántos días tiene


def _game(cfg, pg: pd.DataFrame, tg: pd.DataFrame, view: dict, extras: Optional[dict]):
    """El partido entero según el motor: ({player_id: {estadística: Projection}}, nota de la referencia, partidos que
    le faltan a cada jugador que cambió de equipo).

    Solo entran los partidos que empezaron ANTES del que se analiza. `extras` es lo que devuelve `load_extras`: la
    referencia de la liga guardada en `reference` (datos planos de `LeagueReference.to_dict`) con su antigüedad en
    `age_days` y, en `moved`, quién jugó con más de un equipo (`league_store.moved_skaters`); si no hay referencia, el motivo en
    `problem`. Sin referencia que sirva el motor usa su modelo de reserva y cada proyección lo dice; la nota añade por
    qué falta. La antigüedad no apaga nada: pasados `MAX_AGE_DAYS` días la nota dice cuántos tiene."""
    params = SE.load_params()
    extras = extras or {}
    start = _naive_utc(view["start_utc"])
    tg = tg[pd.to_datetime(tg["start_utc"]) < start]
    pg = pg[pd.to_datetime(pg["start_utc"]) < start]
    league, note = None, str(extras.get("problem") or "")
    if extras.get("reference"):
        try:
            league = SE.LeagueReference.from_dict(extras["reference"])
        except (KeyError, TypeError, ValueError):
            note = "la referencia de la liga guardada no se pudo leer"
    age = extras.get("age_days")
    if league is not None and age is not None and age > MAX_AGE_DAYS:
        note = f"la referencia de la liga tiene {int(age)} días"
    here = {int(t) for t in pd.unique(pg["team_id"])} if len(pg) else set()
    missing = {int(player): sum(int(n) for team, n in by_team.items() if int(team) not in here)
               for player, by_team in (extras.get("moved") or {}).items()}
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
    """Por qué un número NO sale del motor y se queda el cálculo de hoy; None si sale del motor.

    `today_ok`: el cálculo de hoy tiene muestra para publicar (15 partidos con el dato desde su vuelta o cambio de
    rol). Si la tiene y el motor no puede dar probabilidad, se queda el de hoy: así nadie pierde la que ya tenía."""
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


def _today(row: dict, reason: str) -> dict:
    """La fila tal como la dejó el cálculo de hoy, con su nombre y por qué no se usó el motor."""
    return {**row, "model_name": TODAY, "why": f"últimos 15 partidos acercados a su temporada y a su posición, porque {reason}"}


def with_engine(cfg, props: List[dict], pg: pd.DataFrame, tg: pd.DataFrame, view: dict, extras: Optional[dict] = None) -> List[dict]:
    """Las filas de `player_props` con los números del motor en los mercados que el motor tiene validados
    (`[markets] display` de `config/sports/nhl_players.toml`). Devuelve las mismas filas, en el mismo orden; todas
    salen con `model_name` y `why`.

    - Fila que hoy lleva probabilidad: probabilidad a la línea de la fila, intervalo, proyección y partidos usados
      pasan a ser los del motor.
    - Fila que hoy NO la lleva (menos de 15 partidos desde su vuelta o cambio de rol, línea incoherente): sigue sin
      ella; solo cambia la proyección.
    - Mercado sin validar, jugador que el motor no proyecta, o fila que hoy lleva probabilidad y a la que el motor no
      puede dársela: se queda entera como hoy, y lo dice."""
    params = SE.load_params()
    game, note, missing = _game(cfg, pg, tg, view, extras)
    d = cfg.raw["dossier"]
    min_games = int(d["min_games_publish"])
    out = []
    for row in props:
        cols = d["prop_stats"].get(row["family"]) or []
        if len(cols) != 1 or cols[0] not in params.display:
            out.append(_today(row, "el motor de patinadores todavía no tiene validado este mercado"))
            continue
        x = game.get(int(row["player_id"]), {}).get(cols[0])
        reason = _why_not(x, params, row["n"] >= min_games and row.get("proj") is not None)
        if reason:
            out.append(_today(row, reason))
            continue
        why = x.why + (f"; {note}" if note else "")
        if missing.get(int(row["player_id"])):
            why += "; " + _moved_text(missing[int(row["player_id"])])
        if row["model"] is None:
            if x.publishable:
                why += f"; sin probabilidad: {_held(row, min_games)}"
            out.append({**row, "proj": x.mean, "model_name": x.model, "why": why})
            continue
        line = float(row["line"])
        out.append({**row, "proj": x.mean, "model": x.prob_over(line), "ci90": x.prob_interval(line), "n": x.games_used,
                    "model_name": x.model, "why": why})
    return out


def players_table(cfg, plist: List[dict], pg: pd.DataFrame, tg: pd.DataFrame, view: dict, extras: Optional[dict] = None) -> List[dict]:
    """La lista de jugadores del dossier (`sports.dossier.players`) con UNA fuente por columna y su nombre.

    En las estadísticas que el motor tiene validadas (tiros a puerta, puntos y asistencias) la proyección pasa a ser la
    del motor para todo jugador que el motor proyecta, con la misma regla que las filas de `with_engine`: así la tabla
    de jugadores y la fila de la línea nunca enseñan dos números de lo mismo. Las demás columnas (goles) y los
    jugadores que el motor no proyecta (porteros) se quedan con el cálculo de hoy. Cada estadística sale con
    `model_name`; `why` solo cuando hay algo que explicar. Los promedios (últimos 5, 10 y temporada), los minutos
    esperados y las marcas no cambian."""
    params = SE.load_params()
    game, _, missing = _game(cfg, pg, tg, view, extras)
    min_games = int(cfg.raw["dossier"]["min_games_publish"])
    out = []
    for p in plist:
        stats = {}
        for stat, today in p["stats"].items():
            if today is None or stat not in params.display:
                stats[stat] = None if today is None else {**today, "model_name": TODAY}
                continue
            x = game.get(int(p["player_id"]), {}).get(stat)
            reason = _why_not(x, params, today.get("n", 0) >= min_games and today.get("proj") is not None)
            if reason:
                stats[stat] = {**today, "model_name": TODAY, **({"why": reason} if x is not None else {})}
                continue
            lost = missing.get(int(p["player_id"]))
            stats[stat] = {**today, "proj": x.mean, "model_name": x.model, **({"why": _moved_text(lost)} if lost else {})}
        out.append({**p, "stats": stats})
    return out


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
    today = _naive_utc(now if now is not None else pd.Timestamp.now(tz="UTC"))
    last = pd.to_datetime(stored.get("last_game"), errors="coerce")
    age = None if pd.isna(last) else max(int((today - _naive_utc(last)).days), 0)
    return {**stored, "age_days": age, "problem": None}
