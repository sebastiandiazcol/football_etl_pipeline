# sports/service.py
"""Lo que la interfaz de NBA/NHL necesita: cartelera del día, vista del partido, últimos partidos de un equipo y la
descarga del historial de los dos equipos. Sin Streamlit."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

import pandas as pd

from core.names import GOALKEEPERS
from core.return_text import return_text
from sports.config import SportConfig
from sports.http import BASE, BASE_PARAMS

STATUS_ES = {"Missing": "Baja", "Doubtful": "Duda"}

log = logging.getLogger(__name__)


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
    injuries, starters = [], {}
    checked = _local_hhmm(fetched_at, cfg.timezone)
    for key, side in (("home", "homeCompetitor"), ("away", "awayCompetitor")):
        comp = game.get(side) or {}
        sides[key] = {"id": comp.get("id"), "name": comp.get("name"), "record": _record(comp),
                      "score": score_value(comp.get("score")) if game.get("statusGroup") != 2 else None}
        lineup = comp.get("lineups") or {}
        starters[key] = [m for m in lineup.get("members") or [] if m.get("statusText") == "Starting"]
        for m in lineup.get("members") or []:
            status = STATUS_ES.get(m.get("statusText"))
            if not status:
                continue
            injury = m.get("injury") or {}
            injuries.append({"team": comp.get("name"), "player": names.get(m.get("id")) or "Desconocido", "status": status,
                             "reason": injury.get("reason"), "expected_return": return_text(injury.get("expectedReturn")),
                             "checked_at": checked})
    stage = game.get("stageNum")
    start_utc, start_local = _parse_start(game.get("startTime") or "", cfg.timezone)
    periods = [(st.get("name"), score_value(st.get("homeCompetitorScore")), score_value(st.get("awayCompetitorScore")))
               for st in game.get("stages") or [] if st.get("name") and st.get("name") != "Resultado"]
    return {"game_id": game.get("id"), "home": sides["home"], "away": sides["away"], "start_local": start_local,
            "start_utc": start_utc,
            "venue": (game.get("venue") or {}).get("name"), "status_text": game.get("statusText"),
            "status_group": game.get("statusGroup"),
            "game_type": cfg.stage_types.get(int(stage), "desconocido") if stage is not None else "desconocido",
            "lineup": "oficial" if all(starters.values()) else None,
            "goalies": {k: _starting_goalie(v) for k, v in starters.items()},
            "injuries": injuries, "periods": periods if game.get("statusGroup") != 2 else []}


def _starting_goalie(members: List[dict]) -> Optional[dict]:
    """El portero de la alineación publicada; None si no hay alineación. Nunca se adivina ni se pide confirmarlo."""
    g = [m for m in members if str((m.get("position") or {}).get("name") or "").lower() in GOALKEEPERS]
    return {"player_id": g[0].get("id"), "status": "confirmado"} if len(g) == 1 else None


def team_recent(cfg: SportConfig, team_id: int, n: int) -> pd.DataFrame:
    """Últimos `n` partidos del equipo en Gold (la base externa si hay, si no la local), listos para mostrar.
    Vacío si todavía no hay datos."""
    from sports.remote import read_team_games, team_names

    tg = read_team_games(cfg, int(team_id))
    if tg.empty:
        return pd.DataFrame()
    teams = team_names(cfg)
    tg = tg.sort_values("start_utc", ascending=False).head(int(n))
    own, opp = ("pts", "opp_pts") if cfg.key == "nba" else ("goals_final", "opp_goals_final")

    def result(r) -> str:
        if pd.isna(r[own]) or pd.isna(r[opp]):
            return "—"
        return f"{int(r[own])}-{int(r[opp])} {'G' if r[own] > r[opp] else 'P'}"

    out = pd.DataFrame({
        "Fecha": tg["start_local"].str[:10], "Rival": tg["opp_id"].map(teams), "Sede": tg["is_home"].map(lambda h: "Casa" if bool(h) else "Fuera"),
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


def _last_game_day(tg: pd.DataFrame, team_id: int, as_of: pd.Timestamp, tz: str):
    rows = tg[(tg["team_id"].astype(int) == int(team_id)) & (pd.to_datetime(tg["start_utc"]) < as_of)]
    if rows.empty:
        return None
    last = rows.sort_values("start_utc").iloc[-1]
    if "start_local" in rows.columns and isinstance(last.get("start_local"), str) and len(last["start_local"]) >= 10:
        return pd.Timestamp(last["start_local"][:10]).date()
    return (pd.Timestamp(last["start_utc"]).tz_localize("UTC").tz_convert(tz)).date()


def project_game(cfg: SportConfig, home_id: int, away_id: int, start_utc) -> dict:
    """Proyección NBA del partido con el modelo de equipo (EN PRUEBA, sin ajuste por bajas).
    `status`: "ok", "sin_datos" (no hay Gold) o "pocos_datos" (algún equipo con menos de `min_prior_games`)."""
    import math

    import numpy as np

    from sports import remote
    from sports.basketball.model import expected_points, fit_ratings, simulate

    mc = cfg.raw.get("model", {})
    tg = remote.read_all_team_games(cfg)
    if tg is None or tg.empty:
        return {"status": "sin_datos"}
    as_of = pd.Timestamp(start_utc)
    if as_of.tzinfo is not None:
        as_of = as_of.tz_convert("UTC").tz_localize(None)
    hl, ridge = float(mc["default_half_life_days"]), float(mc["default_ridge"])
    r = fit_ratings(tg, as_of, hl, ridge)
    h, a = int(home_id), int(away_id)
    need = int(mc["min_prior_games"])
    if r.n_games < int(mc.get("min_league_games", 0)):
        return {"status": "pocos_datos", "min_prior": need, "n_home": r.games_by_team.get(h, 0),
                "n_away": r.games_by_team.get(a, 0), "league_games": r.n_games,
                "min_league_games": int(mc.get("min_league_games", 0))}
    if r.games_by_team.get(h, 0) < need or r.games_by_team.get(a, 0) < need:
        return {"status": "pocos_datos", "min_prior": need, "n_home": r.games_by_team.get(h, 0),
                "n_away": r.games_by_team.get(a, 0)}
    game_day = as_of.tz_localize("UTC").tz_convert(cfg.timezone).date()
    flags = {}
    for side, team in (("home", h), ("away", a)):
        last = _last_game_day(tg, team, as_of, cfg.timezone)
        flags[side] = None if last is None else (game_day - last).days == 1
    mh, ma, poss = expected_points(r, h, a, flags["home"], flags["away"])
    n = int(mc["simulations"])
    sim = simulate(mh, ma, r.cov, n, int(mc["seed"]) + h * 1000 + a,
                   cfg.ot_minutes / (cfg.regulation_periods * cfg.period_minutes))
    half = lambda x: math.floor(float(x)) + 0.5  # noqa: E731
    spread_line = -half(np.median(sim.margin))
    total_line = half(np.median(sim.total))
    home_line, away_line = half(np.median(sim.home_pts)), half(np.median(sim.away_pts))
    return {"status": "ok", "p_home": sim.p_home, "p_away": sim.p_away, "exp_home": float(sim.home_pts.mean()),
            "exp_away": float(sim.away_pts.mean()), "exp_total": float(sim.total.mean()), "exp_poss": float(poss),
            "spread_line": spread_line, "p_cover": sim.prob_cover(spread_line),
            "total_line": total_line, "p_over": sim.prob_over(total_line),
            "home_total_line": home_line, "p_home_over": sim.prob_team_over("home", home_line),
            "away_total_line": away_line, "p_away_over": sim.prob_team_over("away", away_line),
            "p_overtime": sim.p_overtime, "home_b2b": flags["home"], "away_b2b": flags["away"], "simulations": n,
            "half_life": hl, "n_games": r.n_games}


# ----------------------------------------------------------------------------- cuotas

ODDS_MARKETS = {"moneyline": "Ganador", "match_3way": "1X2", "spread": "Hándicap", "total": "Total",
                "team_total_home": "Total {home}", "team_total_away": "Total {away}"}
ODDS_SCOPES = {"h1": "1.ª mitad", "h2": "2.ª mitad", "q1": "1.er cuarto", "p1": "1.er período", "p2": "2.º período",
               "p3": "3.er período"}


def _scope_text(scope: str, ot: bool, so: bool) -> str:
    if scope == "game":
        return "Con prórroga y penaltis" if so else "Con prórroga"
    if scope == "regulation":
        return "60 minutos (sin prórroga)"
    return ODDS_SCOPES.get(scope, scope) + " (sin prórroga)"


def odds_table(markets: pd.DataFrame, home: str, away: str) -> pd.DataFrame:
    """Líneas principales de equipo, una referencia Kambi, con el alcance (prórroga sí/no) siempre a la vista."""
    cols = ["Mercado", "Alcance", "Lado", "Línea", "Prob. sin margen", "Mejor cuota", "Casa"]
    if markets is None or markets.empty:
        return pd.DataFrame(columns=cols)
    m = markets[markets["is_main"] & markets["family"].isin(ODDS_MARKETS)]
    sides = {"home": home, "away": away, "draw": "Empate", "over": "Más de", "under": "Menos de"}
    order = {f: i for i, f in enumerate(ODDS_MARKETS)}
    m = m.assign(_o=m["family"].map(order), _s=m["scope"].map(lambda x: (x != "game", x != "regulation", x)))
    rows = [[ODDS_MARKETS[r.family].format(home=home, away=away), _scope_text(r.scope, r.includes_ot, r.includes_so),
             sides.get(r.side, r.side), None if pd.isna(r.line) else f"{r.line:+g}" if r.family == "spread" else f"{r.line:g}",
             None if pd.isna(r.fair) else f"{r.fair * 100:.1f} %", f"{r.best_odds:.2f}", r.best_house]
            for r in m.sort_values(["_s", "_o"]).itertuples()]
    return pd.DataFrame(rows, columns=cols)


# ----------------------------------------------------------------------------- dossier

def _fresh_view(cfg: SportConfig, view: dict, client) -> dict:
    """El partido vuelto a leer (estado, hora, bajas y récord); la vista de la app puede tener hasta 10 minutos."""
    data = fetch_game(cfg, int(view["game_id"]), client)
    game = (data or {}).get("game") or {}
    if game.get("id") is None or not game.get("startTime"):
        return view
    return match_view(cfg, data, datetime.now(timezone.utc).replace(tzinfo=None))


def _sample_reasons(cfg: SportConfig, view: dict, tg: pd.DataFrame, fresh: Optional[dict]) -> List[str]:
    """Muestra que no cuadra: contra el récord de 365Scores y contra la más alta vista antes."""
    from analysis.sample_guard import check_drop, record_shortfall
    from db import database
    from sports.compare import season_games

    games = season_games(cfg, tg)
    known = (fresh or {}).get("missing") or []
    season = tg["season_num"].max() if "season_num" in tg.columns else "sin temporada"
    samples, labels, reasons = {"liga": len(games)}, {"liga": f"{cfg.label}, partidos de la temporada"}, []
    for side in ("home", "away"):
        tid, name = int(view[side]["id"]), view[side]["name"]
        n = int(((games["home_id"] == tid) | (games["away_id"] == tid)).sum())
        samples[f"equipo:{tid}"], labels[f"equipo:{tid}"] = n, name
        missing = sum(tid in (m.get("home_id"), m.get("away_id")) for m in known)
        reasons.append(record_shortfall(name, view[side].get("record"), n, missing))
    from sports import remote

    drops = check_drop(remote.remote_engine() or database.engine_tracking, cfg.key, season, samples, labels)
    return [r for r in reasons if r] + drops


def _reference(cfg: SportConfig, game_id: int, client) -> pd.DataFrame:
    """Cuotas de la segunda casa; vacío si no responde (el dossier dice que solo hay un proveedor)."""
    from sports.reference_odds import COLUMNS, fetch

    try:
        return fetch(cfg, game_id, client)
    except Exception as exc:  # noqa: BLE001 - la segunda casa nunca impide exportar
        log.warning("Sin cuotas de la segunda casa: %s", type(exc).__name__)
        return pd.DataFrame(columns=COLUMNS)


def _loggable(rows: List[dict]) -> List[dict]:
    """Filas que el registro de predicciones sabe guardar: las del modelo del dossier. El registro pone una sola versión
    de modelo a todas y liquida solo el partido entero, así que las de otro cálculo (mitad y cuarto de NBA, que traen
    `model_name`) no entran hasta que guarde el modelo de cada fila y liquide periodos."""
    return [r for r in rows if "model_name" not in r]


def export_dossier(cfg: SportConfig, view: dict, client=None, progress_cb=None, check_data: bool = True,
                   now: Optional[datetime] = None) -> dict:
    """Primero baja los partidos que falten de los dos equipos y de sus últimos rivales (`sports.freshness`); luego
    consulta y guarda las cuotas (con su hora), arma el dossier y guarda las predicciones (prueba B). Con datos
    desactualizados ninguna fila pasa y las predicciones se guardan marcadas como excluidas de la prueba.

    No exporta («bloqueado», con `reasons`) si el partido ya empezó o si la base del historial no responde. Si la muestra es
    menor de lo que debería sin explicación, el archivo sale sin selecciones y con el motivo en la primera línea.
    {"status": "ok"|"sin_datos"|"bloqueado", "reasons", "dossier", "odds", "saved_odds", "saved_predictions", "progress",
    "freshness"}."""
    from analysis.sample_guard import started_reason
    from sports import odds as sodds
    from sports import remote
    from sports.dossier import build_dossier
    from sports.http import ApiClient, StopRun
    from sports.odds_store import price_label, save_snapshot
    from sports.prediction_log import evidence_rows, log_predictions, progress

    clock = lambda: now or datetime.now(timezone.utc)  # noqa: E731
    blocked = lambda reasons, fresh=None: {"status": "bloqueado", "reasons": reasons, "freshness": fresh}  # noqa: E731
    client = client or ApiClient(cfg.ui_pause_s, cfg.max_requests)
    if check_data:
        try:
            view = _fresh_view(cfg, view, client)
        except StopRun as exc:
            log.warning("Sin releer el partido antes de exportar: %s", exc)
    started = started_reason(view.get("start_utc"), clock(), view.get("status_group"))
    if started:
        return blocked([started])
    if remote.problem():
        return blocked([remote.problem()])
    home, away = view["home"], view["away"]
    fresh = None
    try:
        if check_data:
            from sports.freshness import check_and_update

            try:
                fresh = check_and_update(cfg, int(home["id"]), int(away["id"]), client, progress=progress_cb)
            except remote.RemoteUnavailable:
                raise
            except Exception as exc:  # noqa: BLE001 - sin poder comprobar: se avisa como desactualizado
                log.exception("No se pudo comprobar si faltan partidos")
                fresh = {"stale": True, "missing": [], "last_date": None, "downloaded": 0, "error": str(exc)}
        tg = remote.read_all_team_games(cfg, strict=True)
        if tg is None or tg.empty:
            return {"status": "sin_datos", "freshness": fresh}
        reasons = _sample_reasons(cfg, view, tg, fresh)       # no se oculta el archivo: sale sin selecciones y con el motivo
        pg = remote.read_player_games(cfg, [int(home["id"]), int(away["id"])], strict=True)
    except remote.RemoteUnavailable as exc:
        return blocked([str(exc)], fresh)
    if cfg.key == "nhl" and check_data:
        from sports.hockey import starters

        view = starters.fill(view, pg)
    if cfg.key == "nhl":                                          # conteos esperados del motor de equipos (información)
        from sports.hockey import team_block

        view = team_block.fill(cfg, view, tg, pg, team_block.local_plays(cfg))
    o = sodds.get_sport_odds(cfg, home["name"], away["name"], view["start_utc"])
    if o.status == "ok" and check_data:
        o.reference = _reference(cfg, int(view["game_id"]), client)
    started = started_reason(view.get("start_utc"), clock())      # descargar lo que faltaba puede tardar minutos
    if started:
        return blocked([started], fresh)
    saved = save_snapshot(cfg, int(view["game_id"]), view["start_utc"], o) if o.status == "ok" else 0
    from analysis.odds_raw import save_raw_safe

    save_raw_safe(cfg.key, int(view["game_id"]), o, view["start_utc"])
    from core import mixing, name_store
    from core.squads import fetch_squads
    from sports import player_bridge

    ids = (int(home["id"]), int(away["id"]))
    aliases: Dict[int, list] = {}
    for house_key, row in name_store.load(cfg.key, ids).items():
        aliases.setdefault(int(row["player_id"]), []).append(house_key)
    d = build_dossier(cfg, view, tg, pg, o, names=remote.team_names(cfg), freshness=fresh, now=clock(),
                      weights=mixing.weights(cfg.key, view["start_utc"], evidence_rows(cfg)),
                      squads=fetch_squads(ids, client) if check_data else None, aliases=aliases, sample_reasons=reasons,
                      player_extras=player_bridge.load_extras(cfg))
    name_store.save(cfg.key, ids, d["names"].values())
    label = price_label(o.fetched_at if o.status == "ok" else None, view["start_utc"],
                        float(cfg.odds.get("closing_window_minutes", 15)))
    skip = "datos desactualizados" if fresh and fresh.get("stale") else "muestra incompleta" if reasons else None
    fetched = o.fetched_at if o.status == "ok" else None
    n_pred = log_predictions(cfg, int(view["game_id"]), view["start_utc"], _loggable(d["json"]["markets"]), label, fetched, excluded=skip)
    from sports import config as sport_config, player_log

    # las líneas de jugador van a su propio registro, cada una con el nombre del modelo que la hizo (el otro no cambia)
    n_players = (player_log.log_safe(cfg, view, d["json"]["props"], label, fetched, clock(), skip)
                 if sport_config.stores(cfg, "player_log") else 0)
    return {"status": "ok", "dossier": d, "odds": o, "saved_odds": saved, "saved_predictions": n_pred,
            "saved_player_predictions": n_players, "progress": progress(cfg), "freshness": fresh,
            "start_utc": view["start_utc"]}
