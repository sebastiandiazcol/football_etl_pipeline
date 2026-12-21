# ui/page_sport.py
"""NBA / NHL en la app: cartelera del día y vista del partido con bajas, descarga de datos y últimos partidos.
Modelo, cuotas y dossier llegan en las fases 2 a 5."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from sports import service
from sports.config import SportConfig, load_sport
from sports.http import ApiClient, StopRun
from ui import components
from ui.page_fixtures import render_fixtures

PHASE_NOTE = "Pendiente: aproximaciones (portero, sin un compañero), viajes y ajuste por bajas."
INJURY_COLUMNS = {"team": "Equipo", "player": "Jugador", "status": "Estado", "reason": "Motivo",
                  "expected_return": "Regreso estimado", "checked_at": "Consultado"}


def _client(cfg: SportConfig) -> ApiClient:
    return ApiClient(cfg.ui_pause_s, cfg.max_requests)


def _record_update(cfg: SportConfig, result: dict) -> None:
    from sports.update_log import record_update

    try:
        record_update(cfg, result, source="botón")
    except Exception:  # noqa: BLE001 - no poder anotar la hora no frena la app
        pass


@st.cache_data(ttl=180, show_spinner=False)
def _cached_fixtures(sport: str, date_str: str) -> list:
    cfg = load_sport(sport)
    try:
        return service.day_fixtures(cfg, date_str, _client(cfg))
    except StopRun:
        return []


@st.cache_data(ttl=600, show_spinner=False)
def _cached_game(sport: str, game_id: int):
    cfg = load_sport(sport)
    try:
        data = service.fetch_game(cfg, game_id, _client(cfg))
    except StopRun:
        data = None
    return data, datetime.now(timezone.utc).replace(tzinfo=None)


@st.cache_data(ttl=900, show_spinner=False)
def _cached_projection(sport: str, home_id: int, away_id: int, start_iso: str) -> dict:
    return service.project_game(load_sport(sport), home_id, away_id, start_iso)


@st.cache_data(ttl=900, show_spinner=False)
def _cached_goalies(sport: str, game_id: int, start_iso: str, _view: dict) -> dict:
    """Porteros de los dos equipos: cada clic del formulario no debe volver a leer la base externa."""
    return service.goalie_roster(load_sport(sport), _view)


def _pct(p: float) -> str:
    return f"{p * 100:.1f} %"


def _render_projection(cfg: SportConfig, view: dict) -> None:
    """Probabilidades del modelo NBA para un partido por jugar. Siempre «EN PRUEBA» y sin ajuste por bajas."""
    if cfg.key != "nba" or view.get("status_group") != 2 or not view.get("start_local"):
        return
    home, away = view["home"], view["away"]
    components.section("Proyección del modelo · EN PRUEBA", help="Modelo de equipo de la temporada actual: posesiones × eficiencia, "
                       "ajustado por rival, ventaja local y back-to-back, con 20.000 simulaciones (incluye prórroga).")
    try:
        p = _cached_projection(cfg.key, int(home["id"]), int(away["id"]), view["start_local"])
    except Exception:  # noqa: BLE001 - el modelo nunca rompe la vista del partido
        st.warning("No se pudo calcular la proyección en este momento.")
        return
    if p.get("status") == "sin_datos":
        st.info("Sin datos para proyectar todavía: usa «Descargar datos de ambos equipos».", icon=":material/insights:")
        return
    if p.get("status") == "pocos_datos" and p.get("league_games") is not None:
        st.info(f"Hay pocos partidos de la liga cargados ({p['league_games']}; el modelo pide {p['min_league_games']}). "
                "Hace falta la temporada descargada en la base, no solo los dos equipos.", icon=":material/insights:")
        return
    if p.get("status") == "pocos_datos":
        st.info(f"Hay pocos partidos de estos equipos (el modelo pide {p.get('min_prior')} de cada uno; hay "
                f"{p.get('n_home')} y {p.get('n_away')}). Usa «Descargar datos de ambos equipos».", icon=":material/insights:")
        return
    hn, an = home["name"], away["name"]
    sl = p["spread_line"]
    rows = [
        ("Gana " + hn, "—", _pct(p["p_home"])),
        ("Gana " + an, "—", _pct(p["p_away"])),
        ("Hándicap " + hn, f"{sl:+.1f}", _pct(p["p_cover"])),
        ("Hándicap " + an, f"{-sl:+.1f}", _pct(1 - p["p_cover"])),
        ("Total: más de", f"{p['total_line']:.1f}", _pct(p["p_over"])),
        ("Total: menos de", f"{p['total_line']:.1f}", _pct(1 - p["p_over"])),
        ("Puntos " + hn + ": más de", f"{p['home_total_line']:.1f}", _pct(p["p_home_over"])),
        ("Puntos " + an + ": más de", f"{p['away_total_line']:.1f}", _pct(p["p_away_over"])),
    ]
    st.markdown(f"**Marcador esperado:** {components.esc(hn)} {p['exp_home']:.0f} – {p['exp_away']:.0f} "
                f"{components.esc(an)} · total {p['exp_total']:.1f} · prórroga {p['p_overtime']:.0%}")
    st.dataframe(pd.DataFrame(rows, columns=["Mercado", "Línea", "Probabilidad"]), hide_index=True, width="stretch")
    b2b = [n for n, f in ((hn, p.get("home_b2b")), (an, p.get("away_b2b"))) if f]
    sims = f"{p['simulations']:,}".replace(",", ".")
    st.caption("EN PRUEBA: sin cuotas históricas todavía no se ha medido contra el mercado · sin ajuste por bajas · "
               f"{sims} simulaciones · vida media {p['half_life']:g} días · "
               f"{p['n_games']} partidos de entrenamiento"
               + (f" · back-to-back: {', '.join(b2b)}" if b2b else "")
               + ". Las líneas son las del propio modelo; compáralas con las de tu casa de apuestas.")


def _render_odds(cfg: SportConfig, view: dict) -> None:
    """Cuotas Kambi del partido por jugar. Cada consulta se guarda con su hora."""
    from sports import odds as sodds
    from sports.odds_store import price_label, save_snapshot

    if view.get("status_group") != 2 or not view.get("start_utc"):
        return
    home, away = view["home"]["name"], view["away"]["name"]
    components.section("Cuotas (Rushbet y BetPlay)", help="Kambi: Rushbet y BetPlay usan el mismo proveedor y cuentan como "
                       "una sola referencia. Probabilidad sin margen = promedio de las dos casas. Cada consulta se guarda.")
    key = f"sp_odds_{cfg.key}_{view['game_id']}"
    if st.button("Consultar cuotas", key="sp_odds"):
        o = sodds.get_sport_odds(cfg, home, away, view["start_utc"])
        saved = save_snapshot(cfg, int(view["game_id"]), view["start_utc"], o) if o.status == "ok" else 0
        from analysis.odds_raw import save_raw_safe     # respuesta completa, para repetir la prueba después

        save_raw_safe(cfg.key, int(view["game_id"]), o, view["start_utc"])
        st.session_state[key] = (o, saved)
    if key not in st.session_state:
        st.caption("Pulsa «Consultar cuotas» para leer Rushbet y BetPlay. Cada consulta queda guardada con su hora.")
        return
    o, saved = st.session_state[key]
    if o.status == "sin_respuesta":
        st.warning("Kambi no respondió. Intenta en unos minutos.")
        return
    if o.status == "sin_partido":
        st.info("Este partido no aparece en Rushbet ni en BetPlay todavía.")
        return
    st.dataframe(service.odds_table(o.markets, home, away), hide_index=True, width="stretch")
    window = float(cfg.odds.get("closing_window_minutes", 15))
    when = pd.Timestamp(o.fetched_at).tz_convert(cfg.timezone).strftime("%d/%m %H:%M")
    st.caption(f"Rushbet y BetPlay = una referencia · {price_label(o.fetched_at, view['start_utc'], window)} "
               f"({when}, Colombia) · {saved} cuotas guardadas · cada mercado dice si incluye prórroga.")


def _goalie_inputs(cfg: SportConfig, view: dict) -> dict:
    """El usuario confirma el portero titular: ninguna fuente gratuita y permitida lo da por API."""
    roster = _cached_goalies(cfg.key, int(view["game_id"]), str(view["start_utc"]), view)
    st.caption("Portero titular: confírmalo en la web o las redes del equipo. Sin los dos confirmados no hay selecciones.")
    out = {}
    for col, side in zip(st.columns(2), ("home", "away")):
        names = {r["player_id"]: f"{r['name']} ({r['starts']} titularidades)" for r in roster[side]}
        pid = col.selectbox(f"Portero de {view[side]['name']}", [None, *names], key=f"sp_goalie_{side}_{view['game_id']}",
                            format_func=lambda p, names=names: "Sin dato" if p is None else names[p])
        status = col.radio("Estado", ["probable", "confirmado"], key=f"sp_goalie_st_{side}_{view['game_id']}",
                           horizontal=True, disabled=pid is None)
        out[side] = None if pid is None else {"player_id": pid, "status": status}
    return out


def _render_export(cfg: SportConfig, view: dict) -> None:
    """Dossier para la IA: Markdown (≤ 60 KB) + datos_completos.json. Cada exportación guarda cuota y predicción."""
    import io
    import zipfile

    from sports.dossier import to_json

    if view.get("status_group") != 2 or not view.get("start_utc"):
        return
    from analysis.sample_guard import blocked_text, started_reason

    components.section("Dossier para la IA", help="Resumen en Markdown (máximo 60 KB) y detalle en datos_completos.json. "
                       "Cada exportación consulta y guarda la cuota con su hora y registra la predicción (prueba B).")
    key = f"sp_dossier_{cfg.key}_{view['game_id']}"
    started = started_reason(view["start_utc"])
    if started:                               # la vista guardada puede decir «programado» hasta 10 minutos después
        st.session_state.pop(key, None)
        st.error(blocked_text([started]), icon=":material/block:")
        return
    c_exp, c_upd = st.columns(2)
    if c_upd.button("Actualizar datos", key="sp_update", width="stretch", icon=":material/sync:",
                    help="Baja los partidos de la liga terminados desde el último guardado (solo los que faltan)."):
        from sports.freshness import update_recent

        with st.spinner("Buscando partidos terminados que falten..."):
            try:
                up = update_recent(cfg, _client(cfg))
            except StopRun as exc:
                st.warning(f"Actualización detenida: {exc}. Lo ya bajado quedó guardado.")
                _record_update(cfg, {"stopped": str(exc)})
            else:
                _record_update(cfg, up)
                st.success(f"Revisados {up['days']} días: faltaban {up['missing']} partidos, bajados {up['downloaded']}"
                           + (f", {up['failed']} sin datos completos" if up["failed"] else "") + ".")
                _cached_projection.clear()
                _cached_goalies.clear()
    goalies = _goalie_inputs(cfg, view) if cfg.key == "nhl" else None
    from sports.update_log import caption, last_update

    st.caption(caption(cfg, last_update(cfg)))
    if c_exp.button("Exportar dossier", key="sp_export", type="primary", width="stretch"):
        with st.spinner("Comprobando que no falten partidos y armando el dossier..."):
            st.session_state[key] = service.export_dossier(cfg, {**view, "goalies": goalies}, _client(cfg))
    res = st.session_state.get(key)
    if not res:
        return
    fresh = res.get("freshness") or {}
    if fresh.get("stale"):
        from sports.freshness import banner

        st.error(banner(fresh).replace("**", ""), icon=":material/warning:")
    elif fresh.get("downloaded"):
        st.caption(f"Antes de exportar se bajaron {fresh['downloaded']} partidos que faltaban.")
    if res["status"] == "bloqueado":
        st.error(blocked_text(res["reasons"]), icon=":material/block:")
        return
    if res["status"] != "ok":
        st.info("No hay partidos de la temporada en la base. Usa «Descargar datos de ambos equipos».")
        return
    d = res["dossier"]
    md, js = d["md"], to_json(d["json"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(d["filenames"]["md"], md)
        z.writestr(d["filenames"]["json"], js)
    c1, c2, c3 = st.columns(3)
    c1.download_button("Resumen (Markdown)", md.encode("utf-8"), file_name=d["filenames"]["md"], mime="text/markdown",
                       width="stretch", key="sp_dl_md")
    c2.download_button("datos_completos.json", js.encode("utf-8"), file_name=d["filenames"]["json"],
                       mime="application/json", width="stretch", key="sp_dl_json")
    c3.download_button("Ambos (ZIP)", buf.getvalue(), file_name=d["filenames"]["md"].replace(".md", ".zip"),
                       mime="application/zip", width="stretch", key="sp_dl_zip")
    pr = res["progress"]
    st.caption(f"Resumen {len(md.encode('utf-8')) / 1024:.0f} KB · {res['saved_odds']} cuotas guardadas · "
               f"{res['saved_predictions']} predicciones registradas · prueba B: {pr['games_settled']} de "
               f"{pr['target']} partidos con predicción, cuota y resultado ({pr['games_logged']} con predicción), "
               f"versión del modelo {pr['version']}; cada versión cuenta aparte y, si exportas varias veces, "
               "solo cuenta la última exportación antes del inicio.")
    if pr["ready"]:
        st.success("Ya hay 200 partidos con predicción, cuota y resultado: se puede hacer la prueba B (modelo vs casa).")


def _match_card(cfg: SportConfig, view: dict) -> None:
    e = components.esc
    start = (view.get("start_local") or "")[:16].replace("T", " ")
    home, away = view["home"], view["away"]
    score = (f"{int(home['score'])} - {int(away['score'])}" if home.get("score") is not None and away.get("score") is not None
             else "vs")
    rec = lambda s: f" <span style='color:var(--ink2);font-size:0.8rem'>({e(s['record'])})</span>" if s.get("record") else ""
    st.markdown(
        f"<div class='match-card'><div class='meta'><span>{e(cfg.label)} · {e(view.get('game_type') or '')}</span>"
        f"<span>{e(start)} (Colombia) · {e(view.get('venue') or 'Sede sin dato')} · {e(view.get('status_text') or '')}</span></div>"
        f"<div class='vs'><span class='team-title'>{e(home['name'])}</span>{rec(home)}"
        f"<span style='margin:0 18px;color:var(--home);font-weight:800'>{e(score)}</span>"
        f"<span class='team-title'>{e(away['name'])}</span>{rec(away)}</div></div>",
        unsafe_allow_html=True)


def _render_match(cfg: SportConfig, m: dict) -> None:
    if st.button("Volver a la cartelera", key="sp_back"):
        st.session_state["sport_match"] = None
        st.rerun()
    game_json, fetched_at = _cached_game(cfg.key, int(m["game_id"]))
    if not game_json:
        st.error("No se pudo leer el partido en la API. Vuelve a intentarlo en unos minutos.")
        return
    view = service.match_view(cfg, game_json, fetched_at)
    _match_card(cfg, view)
    if view["periods"]:
        st.dataframe(pd.DataFrame(view["periods"], columns=["Período", view["home"]["name"], view["away"]["name"]]),
                     hide_index=True, width="stretch")

    _render_projection(cfg, view)
    _render_odds(cfg, view)
    _render_export(cfg, view)

    components.section("Bajas y dudas", help="Lo que informa la API, con la hora de la consulta (Colombia).")
    if view["injuries"]:
        st.dataframe(pd.DataFrame(view["injuries"]).rename(columns=INJURY_COLUMNS), hide_index=True, width="stretch")
    else:
        st.caption("La API no informa bajas ni dudas para este partido.")

    components.section("Datos de los equipos", help="Descarga a la base propia del deporte los últimos partidos de cada "
                       "equipo (todas las estadísticas de equipo y jugador, por período y jugada a jugada).")
    c1, c2 = st.columns([2, 1.4], vertical_alignment="bottom")
    with c1:
        n = st.slider("Partidos por equipo", 5, 40, 20, key="sp_n")
    with c2:
        go = st.button("Descargar datos de ambos equipos", type="primary", width="stretch", key="sp_download")
    if go:
        bar = st.progress(0, text="Buscando partidos...")

        def progress(i, total, text):
            bar.progress(min(int(i / max(total, 1) * 100), 100), text=f"[{i}/{total}] {text}")

        try:
            rep = service.ensure_teams_history(cfg, [m["home_id"], m["away_id"]], n, _client(cfg), progress)
        except StopRun as exc:
            st.warning(f"Descarga detenida: {exc}. Lo ya bajado quedó guardado; intenta más tarde.")
        else:
            bar.empty()
            msg = f"{rep.downloaded} partidos nuevos, {rep.skipped} ya estaban, {rep.failed} sin datos completos."
            (st.warning(f"Descarga detenida: {rep.stopped}. {msg}") if rep.stopped else st.success(msg))
            _cached_projection.clear()        # la proyección debe ver lo recién descargado
            _cached_goalies.clear()
            if rep.published is False:
                st.warning("No se pudo guardar en la base externa: estos datos se pierden si la app se reinicia. "
                           "Vuelve a descargar más tarde.")
    for side in ("home", "away"):
        team = view[side]
        st.markdown(f"**Últimos partidos de {components.esc(team['name'])}**")
        recent = service.team_recent(cfg, int(team["id"]), int(st.session_state.get("sp_n", 20)))
        if recent.empty:
            st.caption("Sin datos todavía: usa «Descargar datos de ambos equipos».")
        else:
            st.dataframe(recent, hide_index=True, width="stretch")
    st.info(PHASE_NOTE, icon=":material/construction:")


TESTING_NOTE = ("{label} EN PRUEBA: modelo sin ventaja demostrada contra la casa. Úsalo solo para diversión; "
                "las probabilidades no son una recomendación de apuesta.")


def render_sport_app(cfg: SportConfig) -> None:
    st.warning(TESTING_NOTE.format(label=cfg.label))
    m = st.session_state.get("sport_match")
    if m:
        _render_match(cfg, m)
        return
    st.markdown(f"### {components.esc(cfg.label)}")
    picked = render_fixtures(lambda date_str: _cached_fixtures(cfg.key, date_str))
    if picked:
        st.session_state["sport_match"] = picked
        st.rerun()
