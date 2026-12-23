# sports/hockey/league_store.py
"""Referencia de la liga del motor de patinadores NHL, guardada en la base del registro.

El motor necesita saber cómo son las posiciones en TODA la liga (`skater_engine.LeagueReference`, un JSON de pocos
kB). La app solo lee las filas de los dos equipos del partido, así que la referencia se calcula aparte, se guarda aquí
y cada análisis la lee. Una tabla pequeña, con el patrón de `sports/update_log.py`: una fila por deporte y modelo; al
guardar se sustituye la anterior.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Dict, Optional

import pandas as pd
from sqlalchemy import inspect, text

from sports.hockey import skater_engine as SE

TABLE = "sport_league_reference"
_DDL = (f"CREATE TABLE IF NOT EXISTS {TABLE} (sport VARCHAR(16) NOT NULL, model VARCHAR(64) NOT NULL, "
        "saved_at VARCHAR(32) NOT NULL, last_game VARCHAR(32), games INTEGER, teams INTEGER, player_rows INTEGER, "
        "payload TEXT NOT NULL, moved TEXT NOT NULL)")


def _engine():
    from db import database
    from sports import remote

    return remote.remote_engine() or database.engine_tracking


def _stamp(value) -> str:
    ts = pd.Timestamp(value or datetime.now(timezone.utc))
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def save(cfg, reference: SE.LeagueReference, moved: dict, now=None) -> int:
    """Guarda la referencia (y quién jugó con más de un equipo, `moved_skaters`) en lugar de la que
    hubiera de ese deporte y modelo. Devuelve los bytes del JSON guardado."""
    payload = json.dumps(reference.to_dict())
    row = {"sport": cfg.key, "model": reference.model, "saved_at": _stamp(now), "last_game": reference.last_game,
           "games": int(reference.games), "teams": int(reference.teams), "player_rows": int(reference.rows),
           "payload": payload, "moved": json.dumps(moved or {})}
    with _engine().begin() as conn:
        conn.execute(text(_DDL))
        conn.execute(text(f"DELETE FROM {TABLE} WHERE sport = :sport AND model = :model"), row)
        conn.execute(text(f"INSERT INTO {TABLE} (sport, model, saved_at, last_game, games, teams, player_rows, payload, moved) "
                          "VALUES (:sport, :model, :saved_at, :last_game, :games, :teams, :player_rows, :payload, :moved)"), row)
    return len(payload)


def load(cfg, model: str) -> Optional[dict]:
    """La referencia guardada de ese deporte y modelo: {"reference" (datos planos para `LeagueReference.from_dict`),
    "moved", "saved_at", "last_game", "games", "teams"}; None si no hay ninguna. Si la base falla, lanza: quien llama
    decide qué decir («no hay» no es «no se pudo leer»)."""
    eng = _engine()
    if not inspect(eng).has_table(TABLE):
        return None
    with eng.connect() as conn:
        row = conn.execute(text(f"SELECT saved_at, last_game, games, teams, payload, moved FROM {TABLE} "
                                "WHERE sport = :sport AND model = :model ORDER BY saved_at DESC LIMIT 1"),
                           {"sport": cfg.key, "model": model}).mappings().first()
    if row is None:
        return None
    return {"reference": json.loads(row["payload"]), "moved": json.loads(row["moved"] or "{}"), "saved_at": row["saved_at"],
            "last_game": row["last_game"], "games": row["games"], "teams": row["teams"]}


def moved_skaters(table: pd.DataFrame, params: SE.SkaterParams) -> Dict[str, Dict[str, int]]:
    """Quién jugó con más de un equipo dentro de los partidos que el motor cuenta (los últimos `max_games` de cada
    jugador): {player_id: {team_id: partidos}}, con las claves como texto para guardarlo en JSON. Se calcula con la
    tabla de TODA la liga (`skater_features.skater_table`) y se guarda junto a la referencia: al dossier solo
    llegan las filas de dos equipos, y sin esto no se sabría a quién le faltan partidos."""
    t = table.sort_values(SE.ORDER, kind="mergesort").groupby("player_id", sort=False).tail(params.max_games)
    games = t.groupby(["player_id", "team_id"], sort=True).size()
    several = games.groupby(level="player_id").size()
    out: Dict[str, Dict[str, int]] = {}
    for (player_id, team_id), n in games[games.index.get_level_values("player_id").isin(several[several > 1].index)].items():
        out.setdefault(str(int(player_id)), {})[str(int(team_id))] = int(n)
    return out


def _columns(cfg) -> list:
    """Columnas de `player_game` que hacen falta para la referencia (con ellas sale la misma que con todas)."""
    from sports.hockey import skater_features as SF

    return ["team_id", "position", "is_goalie", "in_model", cfg.raw["dossier"]["minutes_col"], *SF.BOX_COUNTS]


def refresh(cfg, force: bool = False, now=None, dry_run: bool = False) -> dict:
    """Recalcula la referencia con la liga entera y la guarda. No baja nada de la API: lee Gold (base externa más
    local). Tienen que venir TODAS las filas de cada equipo en cada partido, porteros incluidos: los ceros que la API
    calla se deducen comparando la suma de los jugadores con el total del equipo.

    Si la guardada ya incluye el último partido guardado no hace nada (no se repite la lectura grande), salvo con
    `force` (después de un backfill, que puede añadir partidos antiguos). Con `dry_run` calcula y no escribe nada.
    Devuelve {"status": "guardada" | "calculada" | "al día" | "sin datos" | "liga incompleta", ...}. Se llama desde el
    trabajo diario y desde `tools/nhl_league_reference.py`; nunca desde `run_ingest`, que también corre en cada
    análisis de la app."""
    from sports import remote
    from sports.hockey import skater_features as SF

    params = SE.load_params()
    tg = remote.read_all_team_games(cfg, strict=True)
    games = SE.counted_games(tg) if tg is not None and len(tg) else None
    if games is None or games.empty:
        return {"status": "sin datos"}
    newest = pd.to_datetime(games["start_utc"]).max()
    stored = load(cfg, params.name)
    if stored and not force and stored["last_game"] and pd.Timestamp(stored["last_game"]) >= newest:
        return {"status": "al día", **{k: stored[k] for k in ("last_game", "games", "teams", "saved_at")}}
    pg = remote.read_all_player_games(cfg, _columns(cfg), strict=True)
    if pg.empty:
        return {"status": "sin datos"}
    table = SF.skater_table(cfg, pg, tg)
    try:
        reference = SE.league_reference(table, params)
    except ValueError as exc:                       # menos equipos de los que hacen falta: no se guarda una referencia falsa
        return {"status": "liga incompleta", "detail": str(exc)}
    moved = moved_skaters(table, params)
    size = len(json.dumps(reference.to_dict())) if dry_run else save(cfg, reference, moved, now)
    return {"status": "calculada" if dry_run else "guardada", "model": reference.model, "last_game": reference.last_game,
            "games": reference.games, "teams": reference.teams, "rows": reference.rows, "bytes": size, "moved": len(moved)}


def sentence(result: dict) -> str:
    """El resultado de `refresh` en una frase para quien mira el registro del trabajo diario o la consola."""
    status = result["status"]
    if status == "sin datos":
        return "sin partidos guardados: nada que calcular"
    if status == "al día":
        return f"al día: ya incluye el último partido guardado ({str(result['last_game'])[:10]})"
    if status == "liga incompleta":
        return f"no guardada: {result['detail']}"
    moved = result["moved"]
    return (f"{status}: {result['teams']} equipos, {result['games']} partidos hasta el {str(result['last_game'])[:10]}, "
            f"{result['bytes']} bytes, {moved} jugador{'' if moved == 1 else 'es'} con más de un equipo")


def daily(cfg) -> tuple:
    """Para el trabajo diario, después de publicar Gold: refresca si hay partidos nuevos. (salió bien, frase). Nunca
    lanza, y de un fallo solo cuenta el tipo: el texto del error puede traer la conexión a la base."""
    try:
        result = refresh(cfg)
    except Exception as exc:  # noqa: BLE001 - la referencia vieja se sigue usando; el dossier dice su antigüedad
        return False, f"no se pudo refrescar ({type(exc).__name__})"
    return result["status"] != "liga incompleta", sentence(result)
