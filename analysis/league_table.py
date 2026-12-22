# analysis/league_table.py
"""La liga tal como estaba antes de un partido: tabla de posiciones y promedios.

`sync_league_results` guarda el marcador de cada partido terminado de una liga desde los listados de 365Scores, que traen
unos 20 por petición y llegan hasta un año atrás. La tabla que da 365Scores es la de hoy: para un partido ya jugado
incluiría su propio resultado y los posteriores.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional, Tuple

import pandas as pd
from sqlalchemy import delete, insert, select, text

from db import database, football_store
from db.migrations import get_meta, set_meta
from db.models.gold_models import LeagueResult

log = logging.getLogger(__name__)

FRESH_S = 600.0                       # una liga recién consultada no se vuelve a pedir antes
RESULT_KNOWN = timedelta(hours=2)     # un partido que empezó menos de dos horas antes aún no había terminado
EXTRA_TIME = 120                      # minutos desde los que hubo prórroga: el marcador puede traer sus goles
STATS = ("corners", "yellow_cards", "fouls", "total_shots", "shots_on_target")
TABLE_COLUMNS = ["position", "team_id", "played", "won", "drawn", "lost", "gf", "ga", "gd", "points"]


def _utc(value) -> str:
    """Hora en texto ISO UTC, que ordenado como texto queda en orden de tiempo."""
    t = pd.Timestamp(value)
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


# ----------------------------------------------------------------------------
# Descarga
# ----------------------------------------------------------------------------
def _state(competition_id: int) -> dict:
    """Cómo quedó la descarga de esa liga: `complete`; `resume`, la página por la que iba si se cortó; `at` y `problem`, hora y
    problema de la última consulta."""
    return json.loads(get_meta(f"league_sync:{int(competition_id)}") or "{}")


def _note(competition_id: int, **changes) -> None:
    set_meta(f"league_sync:{int(competition_id)}", json.dumps({**_state(competition_id), **changes}))


def league_ready(competition_id: Optional[int]) -> bool:
    """Lo guardado de la liga no tiene huecos. Con huecos no hay tabla ni promedio: saldrían mal sin que se note."""
    return competition_id is not None and bool(_state(competition_id).get("complete"))


def _season(game: dict) -> int:
    return int(game.get("seasonNum") or 0)


def _row(game: dict, fetched_at: str) -> dict:
    home, away = game["homeCompetitor"], game["awayCompetitor"]
    return {"match_id": int(game["id"]), "competition_id": int(game["competitionId"]), "season_num": _season(game),
            "stage_num": game.get("stageNum"), "group_num": game.get("groupNum"),
            "round_num": game.get("roundNum"), "start_utc": _utc(game["startTime"]), "home_id": int(home["id"]), "away_id": int(away["id"]),
            "home_score": int(home["score"]), "away_score": int(away["score"]), "minutes": game.get("gameTime"),
            "fetched_at": fetched_at}


def _stored(rows: List[dict]) -> int:
    """Cuántos de esos partidos ya están guardados."""
    with database.engine_gold.connect() as conn:
        found = conn.execute(select(LeagueResult.match_id).where(LeagueResult.match_id.in_([r["match_id"] for r in rows])))
        return len(found.fetchall())


def _save(rows: List[dict], instead_of: Optional[int] = None) -> None:
    """Un marcador corregido reemplaza al que estaba. `instead_of`: competición de la que se borra lo demás."""
    if rows:
        with database.engine_gold.begin() as conn:
            conn.execute(delete(LeagueResult).where(LeagueResult.match_id.in_([r["match_id"] for r in rows])
                                                    | (LeagueResult.competition_id == instead_of)))
            conn.execute(insert(LeagueResult), rows)


def _take_shared(competition_id: int, force: bool) -> None:
    """Trae lo que otra máquina ya bajó de la liga, si es más nuevo que lo de aquí. Si aquí hay huecos, lo reemplaza: juntar los dos
    dejaría sin marcar el tramo que falte entre ellos."""
    state = _state(competition_id)
    ready = bool(state.get("complete"))
    try:
        rows = football_store.pull_league_results(competition_id, after=state.get("at") if ready else None)
    except football_store.StoreUnavailable:
        if ready or force:
            return
        raise                                    # sería bajar otra vez la liga entera
    if rows:
        _save(rows, None if ready else int(competition_id))
        _note(competition_id, complete=True, resume=None, at=max(r["fetched_at"] for r in rows))


def sync_league_results(competition_id: int, client=None, seasons_back: int = 2, max_pages: int = 60,
                        progress: Optional[Callable[[int], None]] = None, force: bool = False) -> int:
    """Guarda los resultados que falten de la liga en las últimas `seasons_back` temporadas, del más nuevo al más viejo, y
    devuelve cuántos eran nuevos. Se detiene en la primera página sin nada nuevo; si una descarga anterior se cortó, de ahí
    salta a la página por la que iba.

    Parte de lo que haya en la base compartida y al terminar sube lo nuevo. Si ella no responde y aquí la liga no está completa,
    lanza `StoreUnavailable`; con `force` la baja de todos modos."""
    from analysis.strength import RESULTS_URL, results_page
    from extract.api_client import BASE_PARAMS, SITE, football_client, is_finished

    client = client or football_client()
    _take_shared(competition_id, force)
    before, now = _state(competition_id), _utc(datetime.now(timezone.utc))
    seasons: set = set()
    new, problem, done = 0, None, False
    url, params = RESULTS_URL, dict(BASE_PARAMS, competitions=int(competition_id))
    for page in range(1, int(max_pages) + 1):
        if progress:
            progress(page)
        data, problem = results_page(client, url, params)
        if problem:
            break
        games = [g for g in data.get("games") or [] if is_finished(g)]
        seasons.update(_season(g) for g in games)
        wanted = sorted(seasons, reverse=True)[:seasons_back]
        rows = [_row(g, now) for g in games if _season(g) in wanted]
        known = _stored(rows)
        if rows and not known:      # aún no empalma con lo guardado: si se corta de aquí en adelante, falta un tramo
            _note(competition_id, complete=False, resume=url if params is None else None)
        _save(rows)
        new += len(rows) - known
        previous = (data.get("paging") or {}).get("previousPage")
        following = SITE + previous if previous and len(seasons) <= seasons_back else None
        if known == len(rows) and (before.get("complete") or before.get("resume")):
            following, before = before.get("resume"), {}
        if following is None:
            done = True
            break
        url, params = following, None
    _note(competition_id, at=now, problem=problem, **({"complete": True, "resume": None} if done else {}))
    if done:
        try:
            football_store.push_league_results(competition_id)
        except football_store.StoreUnavailable as exc:      # la próxima consulta sube lo que falte
            log.warning("Liga %s sin subir: %s", competition_id, exc)
    return new


def sync_if_due(competition_id: int, force: bool = False, progress: Optional[Callable[[int], None]] = None,
                client=None) -> Tuple[int, Optional[str]]:
    """(partidos nuevos, problema de la última consulta o None). No repite la consulta antes de `FRESH_S` segundos, salvo con
    `force`."""
    at, new = _state(competition_id).get("at"), 0
    if force or at is None or (pd.Timestamp.now(tz="UTC") - pd.Timestamp(at)).total_seconds() > FRESH_S:
        try:
            new = sync_league_results(competition_id, client=client, progress=progress, force=force)
        except football_store.StoreUnavailable as exc:
            return 0, str(exc)
    return new, _state(competition_id).get("problem")


# ----------------------------------------------------------------------------
# Antes del partido
# ----------------------------------------------------------------------------
def _results_before(competition_id: int, before_utc) -> pd.DataFrame:
    """Resultados de la liga que ya se conocían a esa hora; ninguno si lo guardado tiene huecos."""
    if not league_ready(competition_id):
        return pd.DataFrame(columns=LeagueResult.__table__.columns.keys())
    return pd.read_sql(select(LeagueResult).where(LeagueResult.competition_id == int(competition_id),
                                                  LeagueResult.start_utc <= _utc(pd.Timestamp(before_utc) - RESULT_KNOWN)),
                       database.engine_gold)


def standings_before(competition_id: int, season_num: int, before_utc, stage_num: Optional[int] = None,
                     group_num: Optional[int] = None) -> pd.DataFrame:
    """Tabla con los partidos anteriores a esa hora: 3 puntos por victoria y orden por puntos, diferencia y goles a favor.
    Vacía si no está guardada la primera jornada: faltarían partidos.

    `stage_num` y `group_num` separan Apertura, Clausura y grupos, que en 365Scores son etapas de una misma temporada. No
    replica los desempates propios de cada liga (partidos entre sí) ni los puntos quitados por sanción.
    """
    r = _results_before(competition_id, before_utc)
    for column, value in (("season_num", season_num), ("stage_num", stage_num), ("group_num", group_num)):
        if value is not None:
            r = r[r[column] == value]
    if not (r["round_num"] == 1).any():
        r = r.iloc[:0]
    sides = pd.concat([pd.DataFrame({"team_id": r["home_id"], "gf": r["home_score"], "ga": r["away_score"]}),
                       pd.DataFrame({"team_id": r["away_id"], "gf": r["away_score"], "ga": r["home_score"]})])
    sides = sides.assign(played=1, won=(sides["gf"] > sides["ga"]).astype(int), drawn=(sides["gf"] == sides["ga"]).astype(int),
                         lost=(sides["gf"] < sides["ga"]).astype(int))
    t = sides.groupby("team_id", as_index=False).sum()
    t = t.assign(gd=t["gf"] - t["ga"], points=3 * t["won"] + t["drawn"])
    t = t.sort_values(["points", "gd", "gf", "team_id"], ascending=[False, False, False, True], ignore_index=True)
    return t.assign(position=t.index + 1)[TABLE_COLUMNS]


def league_goal_means_before(competition_id: int, before_utc, min_matches: int = 40) -> Optional[dict]:
    """Goles medios de local y de visitante en la temporada del partido y la anterior, sin prórrogas; None con menos de
    `min_matches` partidos."""
    r = _results_before(competition_id, before_utc)
    r = r[(r["minutes"].fillna(90) < EXTRA_TIME) & r["season_num"].isin(sorted(r["season_num"].unique())[-2:])]
    if len(r) < max(1, int(min_matches)):
        return None
    return {"home": float(r["home_score"].mean()), "away": float(r["away_score"].mean()), "n": int(len(r))}


def league_stat_means_before(competition_id: int, before_utc, min_matches: int = 30) -> Dict[str, Optional[dict]]:
    """Promedio por equipo y partido de córners, amarillas, faltas y tiros en los días anteriores: {"mean", "n"}, o None con
    menos de `min_matches` partidos. Sale de los partidos completos guardados, que son los de los equipos analizados: no
    es la liga entera."""
    day = int(pd.Timestamp(before_utc).tz_convert("America/Bogota").strftime("%Y%m%d"))
    columns = ", ".join(f"{stat}_for AS {stat}" for stat in STATS)
    df = pd.read_sql(text(f"SELECT match_id, {columns} FROM fact_team_match "
                          "WHERE competition_id = :c AND date_key < :d"), database.engine_gold,
                     params={"c": int(competition_id), "d": day})
    out: Dict[str, Optional[dict]] = {}
    for stat in STATS:
        known = df.dropna(subset=[stat])
        n = int(known["match_id"].nunique())
        out[stat] = {"mean": float(known[stat].mean()), "n": n} if n >= max(1, int(min_matches)) else None
    return out
