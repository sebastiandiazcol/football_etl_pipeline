# sports/service.py
"""Lo que la interfaz de NBA/NHL necesita: cartelera del día, vista del partido, últimos partidos de un equipo y la
descarga del historial de los dos equipos. Sin Streamlit."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

import pandas as pd

from sports.config import SportConfig
from sports.http import BASE, BASE_PARAMS

STATUS_ES = {"Missing": "Baja", "Doubtful": "Duda"}


def day_fixtures(cfg: SportConfig, date_str: str, client) -> List[dict]:
    """Partidos del día (`DD/MM/AAAA`) de las competiciones del deporte, con las claves de la cartelera de fútbol."""
    from analysis.match_info import parse_fixtures

    params = dict(BASE_PARAMS, sports=cfg.sport_id, startDate=date_str, endDate=date_str, showOdds="false")
    _, data = client.get_json(f"{BASE}/games/allscores/", params)
    return parse_fixtures(data, sport_id=cfg.sport_id, competition_ids=set(cfg.competition_ids))


def _record(comp: dict) -> Optional[str]:
    rec = comp.get("record") or {}
    if rec.get("wins") is None or rec.get("loses") is None:
        return None
    parts = [rec["wins"], rec["loses"]] + ([rec["otl"]] if rec.get("otl") is not None else [])
    return "-".join(str(int(x)) for x in parts)


def _local_hhmm(ts: datetime, tz: str) -> str:
    ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(ZoneInfo(tz)).strftime("%H:%M")


def match_view(cfg: SportConfig, game_json: dict, fetched_at: datetime) -> dict:
    """Datos del partido para la tarjeta: equipos, récord, hora local, sede, estado, tipo, bajas con hora de consulta
    y marcador por período si ya empezó. `fetched_at` en UTC."""
    from sports.silver import _parse_start, score_value

    game = (game_json or {}).get("game") or {}
    names = {m.get("id"): m.get("name") for m in game.get("members") or []}
    sides = {}
    injuries = []
    checked = _local_hhmm(fetched_at, cfg.timezone)
    for key, side in (("home", "homeCompetitor"), ("away", "awayCompetitor")):
        comp = game.get(side) or {}
        sides[key] = {"id": comp.get("id"), "name": comp.get("name"), "record": _record(comp),
                      "score": score_value(comp.get("score")) if game.get("statusGroup") != 2 else None}
        for m in (comp.get("lineups") or {}).get("members") or []:
            status = STATUS_ES.get(m.get("statusText"))
            if not status:
                continue
            injury = m.get("injury") or {}
            injuries.append({"team": comp.get("name"), "player": names.get(m.get("id")) or "Desconocido", "status": status,
                             "reason": injury.get("reason"), "expected_return": injury.get("expectedReturn"),
                             "checked_at": checked})
    stage = game.get("stageNum")
    _, start_local = _parse_start(game.get("startTime") or "", cfg.timezone)
    periods = [(st.get("name"), score_value(st.get("homeCompetitorScore")), score_value(st.get("awayCompetitorScore")))
               for st in game.get("stages") or [] if st.get("name") and st.get("name") != "Resultado"]
    return {"game_id": game.get("id"), "home": sides["home"], "away": sides["away"], "start_local": start_local,
            "venue": (game.get("venue") or {}).get("name"), "status_text": game.get("statusText"),
            "status_group": game.get("statusGroup"),
            "game_type": cfg.stage_types.get(int(stage), "desconocido") if stage is not None else "desconocido",
            "injuries": injuries, "periods": periods if game.get("statusGroup") != 2 else []}


def team_recent(cfg: SportConfig, team_id: int, n: int) -> pd.DataFrame:
    """Últimos `n` partidos del equipo en Gold, listos para mostrar. Vacío si todavía no hay datos."""
    from sqlalchemy import inspect

    from sports.storage import ensure_sport_schema, get_engines

    ensure_sport_schema(cfg.key)
    eng = get_engines(cfg.key)
    if "team_game" not in inspect(eng.gold).get_table_names():
        return pd.DataFrame()
    tg = pd.read_sql("select * from team_game where team_id = ?", eng.gold, params=(int(team_id),))
    if tg.empty:
        return pd.DataFrame()
    teams = pd.read_sql("select team_id, name from team", eng.silver).set_index("team_id")["name"]
    tg = tg.sort_values("start_utc", ascending=False).head(int(n))
    own, opp = ("pts", "opp_pts") if cfg.key == "nba" else ("goals_final", "opp_goals_final")

    def result(r) -> str:
        if pd.isna(r[own]) or pd.isna(r[opp]):
            return "—"
        return f"{int(r[own])}-{int(r[opp])} {'G' if r[own] > r[opp] else 'P'}"

    out = pd.DataFrame({
        "Fecha": tg["start_local"].str[:10], "Rival": tg["opp_id"].map(teams), "Sede": tg["is_home"].map(lambda h: "Casa" if h else "Fuera"),
        "Resultado": tg.apply(result, axis=1), "Tipo": tg["game_type"],
    })
    if cfg.key == "nba":
        out["Pace"], out["ORtg"], out["DRtg"] = tg["pace"].round(1), tg["off_rtg"].round(1), tg["def_rtg"].round(1)
    else:
        out["SOG"] = tg["sog"]
        out["PP"] = [f"{int(g)}/{int(o)}" if pd.notna(g) and pd.notna(o) else "—" for g, o in zip(tg["pp_goals"], tg["pp_opps"])]
        out["Sv%"] = tg["save_pct"].round(3)
    return out.reset_index(drop=True)


def ensure_teams_history(cfg: SportConfig, team_ids: List[int], last_n: int, client,
                         progress: Optional[Callable[[int, int, str], None]] = None):
    """Descarga los últimos `last_n` partidos de cada equipo que falten y actualiza Silver y Gold."""
    from sports.extract import fetch_team_schedule, latest_finished, record_schedule, run_ingest

    ids: List[int] = []
    for tid in team_ids:
        schedule = fetch_team_schedule(client, cfg, int(tid), int(last_n))
        record_schedule(cfg, schedule, coverage_team_ids=[int(tid)], source="team")
        for g in latest_finished(cfg, schedule, int(last_n)):
            if int(g["id"]) not in ids:
                ids.append(int(g["id"]))
    return run_ingest(cfg, ids, client, progress)


def fetch_game(cfg: SportConfig, game_id: int, client) -> Optional[dict]:
    """Detalle del partido (`game/`); None si la API no responde."""
    _, data = client.get_json(f"{BASE}/game/", dict(BASE_PARAMS, gameId=int(game_id)))
    return data
