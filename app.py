# app.py
"""
Football Analytics: orquestador delgado.

Flujo: login → cartelera del día → validación del partido → análisis (muestra últimos N,
atípicos, contexto, modelos con intervalos, jugadores, combinadas, dossier para IA).
La lógica vive en `analysis/` (sin Streamlit) y la presentación en `ui/`.
"""
from __future__ import annotations

import hmac
import os
import sys
import time
from datetime import date, datetime, timezone
from functools import partial
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import pandas as pd
import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

st.set_page_config(page_title="Football Analytics", page_icon="⚽", layout="wide", initial_sidebar_state="collapsed")

from ui import browser_odds, components, theme  # noqa: E402

UI_MODE = theme.current_mode()
components.inject_css(UI_MODE)

from analysis import league_table  # noqa: E402
from analysis.league import uses_full_league  # noqa: E402
from analysis.loaders import existing_match_ids  # noqa: E402
from analysis.match_info import fetch_day_games, fetch_game_detail, parse_fixtures  # noqa: E402
from analysis import odds as odds_api  # noqa: E402
from analysis.pipeline import AnalysisSettings, InsufficientDataError, kickoff_to_utc, run_analysis  # noqa: E402
from analysis.robust import OUTLIER_MODES  # noqa: E402
from analysis.text import plural  # noqa: E402
from analysis.strength import fetch_team_results  # noqa: E402
from core import browser_fetch, history_job  # noqa: E402
from core.absences import ENABLED  # noqa: E402
from core.squads import fetch_squads  # noqa: E402
from db import football_store  # noqa: E402
from db.database import init_db  # noqa: E402
from extract.api_client import data_config  # noqa: E402
from main import finished_match_ids, process_team_matches, run_full_pipeline  # noqa: E402
from sports.http import StopRun  # noqa: E402
from transform.reprocess import needs_reprocess, reprocess_all_from_bronze  # noqa: E402
from transform.silver_to_gold import (  # noqa: E402
    compute_competition_tiers, compute_dim_referee, compute_rolling_averages, generate_dim_date,
)
from ui.page_context import render_context  # noqa: E402
from ui.page_export import render_export  # noqa: E402
from ui.page_fixtures import render_fixtures  # noqa: E402
from ui.page_form import render_form  # noqa: E402
from ui.page_history import render_history  # noqa: E402
from ui.page_ladders import render_ladders  # noqa: E402
from ui.page_overview import render_overview  # noqa: E402
from ui.page_parlays import render_parlays  # noqa: E402
from ui.page_players import render_players  # noqa: E402
from ui.page_value import render_value  # noqa: E402
from ui.page_home import render_home  # noqa: E402
from ui.page_sport import render_sport_app  # noqa: E402
from sports.config import load_sport  # noqa: E402

MAX_SAMPLE = int(data_config()["max_sample"])
OUTLIER_LABELS = {"marcar": "Marcar", "atenuar": "Atenuar (recomendado)", "excluir": "Excluir"}

init_db()


# ==============================================================================
# MIGRACIÓN DE DATOS (una vez por sesión)
# ==============================================================================
def run_reprocess(label: str) -> None:
    with st.status(label, expanded=True) as status:
        bar = st.progress(0, text="Reprocesando desde Bronze...")

        def cb(i, t, d):
            bar.progress(int(i / max(t, 1) * 100), text=f"[{i}/{t}] {d}")

        n = reprocess_all_from_bronze(cb)
        status.update(label=f"Base actualizada: {plural(n, 'partido reprocesado', 'partidos reprocesados')}.", state="complete", expanded=False)
    st.session_state.pop("analysis_cache", None)


if "reprocess_checked" not in st.session_state:
    if needs_reprocess():
        run_reprocess("Actualizando la base de datos a la versión nueva del esquema (una sola vez)...")
    st.session_state["reprocess_checked"] = True


# ==============================================================================
# AUTENTICACIÓN
# ==============================================================================
def get_credentials() -> tuple[str, str, bool]:
    """(usuario, clave, usa_valores_por_defecto). Secrets → variables de entorno → por defecto."""
    user = pwd = None
    try:
        user = st.secrets.get("AUTH_USER")
        pwd = st.secrets.get("AUTH_PASSWORD")
    except Exception:
        pass
    user = user or os.getenv("AUTH_USER")
    pwd = pwd or os.getenv("AUTH_PASSWORD")
    is_default = not (user and pwd)
    return (user or "admin"), (pwd or "futbol2026"), is_default


def check_authentication() -> bool:
    if st.session_state.get("authenticated", False):
        return True
    valid_user, valid_pass, is_default = get_credentials()
    _, col, _ = st.columns([1, 1.1, 1])
    with col, st.container(key="login_card"):
        st.markdown("<div class='login'><div class='brand'><b>Football Analytics</b></div>"
                    "<h3>Acceso restringido</h3><p>Ingresa tus credenciales para abrir el analizador.</p></div>",
                    unsafe_allow_html=True)
        if is_default:
            st.warning("Credenciales por defecto activas. Configura AUTH_USER y AUTH_PASSWORD en secrets o variables de entorno.")
        with st.form("login_form", border=False):
            user_in = st.text_input("Usuario")
            pass_in = st.text_input("Contraseña", type="password")
            if st.form_submit_button("Iniciar sesión", width="stretch", type="primary"):
                if hmac.compare_digest(user_in.strip(), str(valid_user).strip()) and hmac.compare_digest(pass_in.strip(), str(valid_pass).strip()):
                    st.session_state["authenticated"] = True
                    st.session_state["current_user"] = user_in.strip()
                    st.rerun()
                else:
                    st.error("Credenciales incorrectas.")
    return False


if not check_authentication():
    st.stop()

for key, default in (("selected_match", None), ("analysis_confirmed", False), ("n_history", 20), ("force_redownload", False)):
    st.session_state.setdefault(key, default)


# ==============================================================================
# API CON CACHÉ
# ==============================================================================
@st.fragment(run_every="5m")
def lineup_watch(kickoff) -> None:
    """Con la página abierta y cerca del inicio, repite el análisis solo: cuotas nuevas y alineación oficial."""
    left = (kickoff - datetime.now(timezone.utc)).total_seconds() / 60 if kickoff is not None else None
    before, st.session_state["lineup_watch_at"] = st.session_state.get("lineup_watch_at"), datetime.now(timezone.utc)
    timer = before is not None and (st.session_state["lineup_watch_at"] - before).total_seconds() >= 280     # no por un clic
    if timer and left is not None and 0 < left <= 75:
        st.rerun()


@st.cache_data(ttl=180)
def fetch_day_fixtures(date_str: str) -> list:
    """Cartelera del día. La categoría (Programado / En Vivo / Finalizado) sale de `statusGroup`, no del texto."""
    data, problem = fetch_day_games(date_str)
    if data is None:
        st.error(f"Error consultando partidos: {problem}")
        return []
    return parse_fixtures(data)


class DetailUnavailable(Exception):
    """La ficha del partido no llegó: no se guarda en caché, así el siguiente análisis la vuelve a pedir."""


@st.cache_data(ttl=1800)
def _received_detail(game_id: int) -> dict:
    detail = fetch_game_detail(game_id)
    if detail is None:
        raise DetailUnavailable
    return detail


def cached_game_detail(game_id: int) -> dict | None:
    """Ficha del partido (30 min): árbitro, estadio, bajas y alineación. None si no llega."""
    try:
        return _received_detail(game_id)
    except DetailUnavailable:
        return None


class TeamResultsUnavailable(Exception):
    """El historial no llegó (no se guarda en caché, así el siguiente intento vuelve a consultar)."""

    def __init__(self, problem):
        super().__init__(problem or "sin partidos")
        self.problem = problem


@st.cache_data(ttl=600)
def cached_team_results(team_id: int) -> list:
    """Historial del equipo (10 min). Reintenta 2 veces ante tiempo agotado, red o 5xx (2 s y 4 s), nunca ante 403/429.
    Si no llega nada lanza `TeamResultsUnavailable`: las excepciones no quedan en caché."""
    from analysis import strength as _strength

    problem = None
    for wait in (0, 2, 4):
        if wait:
            time.sleep(wait)
        games = _strength.fetch_team_results(team_id, timeout=15)
        if games:
            return games
        problem = _strength.last_problem(team_id)
        if not _strength.retryable(problem):
            break
    raise TeamResultsUnavailable(problem)


@st.cache_data(ttl=600)
def cached_team_history(team_id: int, official_target: int) -> list:
    """Resultados más antiguos que los de `cached_team_results`, página por página (10 min). Una historia a medias lanza
    `TeamResultsUnavailable`: no queda en caché."""
    from analysis import strength as _strength

    games = _strength.fetch_team_history(team_id, official_target, max_pages=int(data_config()["max_history_pages"]))
    if _strength.last_problem(team_id):
        raise TeamResultsUnavailable(_strength.last_problem(team_id))
    return games


@st.cache_data(ttl=300, show_spinner=False)
def cached_odds(home: str, away: str, start_iso: str, event_id, competition=None, _player_names: tuple = ()):
    """Cuotas Rushbet / BetPlay (5 min). Clave: nombres, inicio UTC y partido elegido a mano; los jugadores no
    entran a la clave (son los mismos para el mismo partido). `get_odds` nunca lanza ante fallos de red."""
    start = kickoff_to_utc(start_iso) if start_iso else None
    return odds_api.get_odds(home, away, start, event_id=event_id, player_names=list(_player_names or ()), competition=competition)


def odds_fetcher(home, away, start_utc, event_id=None, player_names=None, competition=None):
    """Solo se guarda en caché un resultado "ok": un fallo pasajero de la casa (sin respuesta, partido no encontrado)
    se borra de la caché para que el siguiente análisis vuelva a consultar."""
    if browser_fetch.current() is not None:                    # las trae el navegador: nada que guardar en la caché del servidor
        return odds_api.get_odds(home, away, start_utc, event_id=event_id, player_names=list(player_names or ()), competition=competition)
    start_iso = start_utc.isoformat() if start_utc is not None else ""
    players = tuple(player_names or ())
    result = cached_odds(home, away, start_iso, event_id, competition, players)
    if result is None or getattr(result, "status", None) != odds_api.STATUS_OK:
        cached_odds.clear(home, away, start_iso, event_id, competition, players)
    return result


@st.cache_data(ttl=300, show_spinner=False)
def cached_reference(game_id: int):
    """Cuotas de bwin del partido (5 min). Un fallo lanza y no queda en caché."""
    from analysis.reference_football import fetch

    return fetch(game_id)


def refresh_odds() -> None:
    cached_odds.clear()
    cached_reference.clear()
    browser_odds.forget()
    st.session_state.pop("analysis_cache", None)


# ==============================================================================
# ENLACE DIRECTO  ?home=<id>&away=<id>&game=<id>&n=<N>
# ==============================================================================
def _category_from_group(group) -> str:
    return "Finalizado" if group == 4 else ("Programado" if group == 2 else "En Vivo")


def _discard_deep_link(message: str, kind: str = "error") -> None:
    """Muestra el problema una sola vez y limpia la URL para que no se repita en cada rerun."""
    (st.error if kind == "error" else st.warning)(message)
    st.session_state["deep_link_done"] = True
    try:
        for key in ("home", "away", "game", "n"):
            st.query_params.pop(key, None)
    except Exception:
        pass


def apply_deep_link() -> None:
    """Si la URL trae un partido y no hay uno elegido, lo selecciona y confirma el análisis.

    Los ids de los equipos se toman del detalle del partido (fuente de verdad); los de la URL solo sirven de
    respaldo y, si difieren, se avisa.
    """
    qp = st.query_params
    if st.session_state.get("selected_match") or st.session_state.get("deep_link_done"):
        return
    if not all(k in qp for k in ("home", "away", "game")):
        return
    try:
        url_home, url_away, game_id = int(qp["home"]), int(qp["away"]), int(qp["game"])
        n = int(qp.get("n", st.session_state.get("n_history", 20)))
    except (TypeError, ValueError):
        _discard_deep_link("El enlace directo trae parámetros inválidos. Elige un partido en la cartelera.", "warning")
        return
    detail = cached_game_detail(game_id) if game_id > 0 else None
    game = (detail or {}).get("game") or {}
    home, away = game.get("homeCompetitor") or {}, game.get("awayCompetitor") or {}
    if not home.get("name") or not away.get("name"):
        _discard_deep_link("No se encontró el partido del enlace directo. Elige uno en la cartelera.")
        return
    home_id = int(home.get("id") or url_home)
    away_id = int(away.get("id") or url_away)
    if (home_id, away_id) != (url_home, url_away):
        st.warning("Los ids de equipo del enlace no coinciden con el partido; se usan los identificadores del partido.")
    st.session_state["deep_link_done"] = True
    start_raw = game.get("startTime") or ""
    st.session_state.selected_match = {
        "game_id": game_id, "home_id": home_id, "away_id": away_id,
        "home_name": home.get("name"), "away_name": away.get("name"),
        "competition": game.get("competitionDisplayName") or "", "Torneo": game.get("competitionDisplayName") or "",
        "Hora": start_raw.split("T")[1][:5] if "T" in start_raw else "--:--",
        "Estado": game.get("statusText") or "", "Categoría": _category_from_group(game.get("statusGroup")),
        "start_time": start_raw,
    }
    st.session_state.n_history = max(3, min(MAX_SAMPLE, n))
    st.session_state.analysis_confirmed = True


def write_deep_link(m: dict, n: int) -> None:
    try:
        st.query_params.update({"home": str(m["home_id"]), "away": str(m["away_id"]), "game": str(m.get("game_id") or ""), "n": str(n)})
    except Exception:
        pass


apply_deep_link()


# ==============================================================================
# DEPORTE (inicio con botones; fútbol sigue su flujo de siempre)
# ==============================================================================
SPORT_KEYS = ("futbol", "nba", "nhl")


def resolve_sport():
    """Deporte activo: un partido de fútbol elegido (o un enlace directo) manda; si no, la sesión o `?sport=`."""
    if st.session_state.get("selected_match"):
        st.session_state["sport"] = "futbol"
    elif not st.session_state.get("sport") and st.query_params.get("sport") in SPORT_KEYS:
        st.session_state["sport"] = st.query_params.get("sport")
    return st.session_state.get("sport")


def go_home() -> None:
    for k in ("selected_match", "sport_match", "odds_event_id"):
        st.session_state[k] = None
    st.session_state["sport"] = None
    st.session_state["analysis_confirmed"] = False
    st.query_params.clear()


SPORT = resolve_sport()


# ==============================================================================
# ENCABEZADO
# ==============================================================================
h1, h2 = st.columns([2.6, 1.8])  # a 1024 px el botón "Volver a la cartelera" cabe sin recortarse
with h1:
    st.markdown("<div class='brand'><b>Football Analytics</b> · probabilidades con intervalo, atípicos marcados, contexto de equipos, dossier para IA</div>", unsafe_allow_html=True)
with h2:
    b0, b1, b2 = st.columns([1, 1.6, 1])
    with b0:
        if SPORT and st.button("Inicio", key="go_home", width="stretch"):
            go_home()
            st.rerun()
    with b1:
        if st.session_state.selected_match and st.button("Volver a la cartelera", width="stretch"):
            st.session_state.selected_match = None
            st.session_state.analysis_confirmed = False
            st.session_state.pop("odds_event_id", None)
            st.query_params.clear()
            st.rerun()
    with b2:
        if st.button("Salir", width="stretch"):
            for k in ("authenticated", "selected_match", "analysis_confirmed", "analysis_cache"):
                st.session_state.pop(k, None)
            st.rerun()


if not SPORT:
    picked_sport = render_home()
    if picked_sport:
        st.session_state["sport"] = picked_sport
        st.query_params["sport"] = picked_sport
        st.rerun()
    st.stop()
if SPORT in ("nba", "nhl"):
    render_sport_app(load_sport(SPORT))
    st.stop()


# ==============================================================================
# PASO 1: CARTELERA
# ==============================================================================
if not st.session_state.selected_match:
    picked = render_fixtures(fetch_day_fixtures)
    if picked:
        st.session_state.selected_match = picked
        st.session_state.analysis_confirmed = False
        st.session_state.pop("odds_event_id", None)  # la elección manual de cuotas es de cada partido
        st.rerun()


# ==============================================================================
# PASO 2: VALIDACIÓN
# ==============================================================================
if st.session_state.selected_match and not st.session_state.analysis_confirmed:
    m = st.session_state.selected_match
    e = components.esc
    st.markdown(
        f"<div class='match-card'><div class='meta'>"
        f"<span>{e(m.get('competition', ''))}</span><span>{e(m.get('Hora', '--:--'))} · {e(m.get('Estado', ''))}</span></div>"
        f"<div class='vs'><span class='team-title'>{e(m['home_name'])}</span>"
        f"<span style='margin:0 18px;color:var(--home);font-weight:800'>vs</span><span class='team-title'>{e(m['away_name'])}</span></div></div>",
        unsafe_allow_html=True,
    )
    v1, v2, v3 = st.columns([2, 1.5, 1.5])
    with v1:
        n_hist = st.slider("Partidos históricos por equipo", 3, MAX_SAMPLE, int(st.session_state.n_history))
    with v2:
        force = st.checkbox("Volver a procesar los partidos guardados", value=False,
                            help="No los descarga otra vez: cada partido terminado se baja una sola vez.")
    with v3:
        st.write("")
        confirm = st.button("Confirmar y analizar", type="primary", width="stretch")
    if st.button("Cancelar y elegir otro"):
        st.session_state.selected_match = None
        st.session_state.pop("odds_event_id", None)
        st.rerun()
    if confirm:
        st.session_state.n_history = n_hist
        st.session_state.force_redownload = force
        st.session_state.analysis_confirmed = True
        write_deep_link(m, n_hist)
        st.rerun()


# ==============================================================================
# PASO 3: ANÁLISIS
# ==============================================================================
def _data_problem(team_id: int, text) -> None:
    problems = st.session_state.setdefault("data_problems", {})
    if text:
        problems[int(team_id)] = text
    else:
        problems.pop(int(team_id), None)


def update_league(game: dict, competition: str, force: bool, bar) -> None:
    """Resultados que falten de la liga del partido: dan su promedio de goles y la tabla anterior al partido. Un problema se
    avisa y el análisis sigue con lo guardado."""
    if not game.get("competitionId") or not uses_full_league(competition):
        return

    def show(page: int) -> None:
        bar.progress(97, text=f"Resultados de la liga, página {page} (la primera vez de una liga tarda un par de minutos)...")

    try:
        new, problem = league_table.sync_if_due(int(game["competitionId"]), force=force, progress=show)
    except SQLAlchemyError as exc:
        new, problem = 0, f"no se pudo guardar ({type(exc).__name__})"
    if new:
        st.session_state.pop("analysis_cache", None)
    if problem:
        st.sidebar.caption(f"Liga sin actualizar: {problem}.")


def ensure_team_data(team_id: int, name: str, n: int, force: bool, bar, offset: float) -> bool:
    try:
        games = cached_team_results(team_id)
    except TeamResultsUnavailable as exc:
        _data_problem(team_id, f"365Scores: {exc.problem}")
        return False
    _data_problem(team_id, None)
    if len(finished_match_ids(games, n)) < n:           # la primera página no alcanza para la muestra pedida
        try:
            games = cached_team_history(team_id, n)
        except TeamResultsUnavailable as exc:
            _data_problem(team_id, f"365Scores: {exc.problem}")
    before = existing_match_ids(team_id)

    def cb(i, t, d):
        bar.progress(min(int((offset + (i / max(t, 1)) * 0.5) * 100), 100), text=f"[{name}] {i} de {t}: {d}")

    try:
        done = process_team_matches(team_id, n, progress_callback=cb, games=games, force=force)
    except StopRun as exc:      # 403/429 o la base compartida no responde: se analiza con lo ya guardado y se avisa
        _data_problem(team_id, str(exc))
        return force or existing_match_ids(team_id) != before
    wanted = finished_match_ids(games, n)
    if wanted and not existing_match_ids(team_id):
        _data_problem(team_id, f"365Scores: la API dio {len(wanted)} partidos, pero no se pudo guardar ninguno")
    return done > 0


def show_data_problems(teams: list) -> None:
    """Qué partidos no se pudieron traer: el análisis sigue con los guardados, que pueden ser menos."""
    problems = st.session_state.get("data_problems") or {}
    for team_id, name in teams:
        if problems.get(int(team_id)):
            st.sidebar.caption(f"Partidos de {name} sin actualizar: {problems[int(team_id)]}.")
    if football_store.problem():
        st.sidebar.caption(f"Aviso: {football_store.problem()}. Lo que se descargue ahora no queda compartido entre el PC y la nube.")


if st.session_state.selected_match and st.session_state.analysis_confirmed:
    m = st.session_state.selected_match
    home_id, away_id, home_name, away_name = m["home_id"], m["away_id"], m["home_name"], m["away_name"]

    with st.sidebar:
        st.toggle("Vista para celular", value=components.is_compact(), key="sb_compact",
                  help="Gráficos con etiquetas en dos líneas y tablas con lo decisivo primero. Se activa sola en el celular.")
        st.markdown("### Ajustes del análisis")
        n_matches = st.slider("Últimos N partidos por equipo", 3, MAX_SAMPLE, int(st.session_state.n_history), key="sb_n")
        half_life = st.slider("Vida media de recencia (partidos)", 3, 12, 6, key="sb_hl",
                              help="Cada N partidos hacia atrás, el peso se reduce a la mitad. Los remates, tiros a puerta y córners de "
                                   "equipo en partidos de liga, y las tasas de remates y tiros a puerta de jugadores, usan siempre "
                                   "12 partidos (la que mejor predijo partidos no vistos). Este control sigue moviendo lo demás, incluidos "
                                   "los minutos esperados de cada jugador y el nivel Alta/Media/Baja de todas las líneas.")
        mode_label = st.selectbox("Partidos atípicos", [OUTLIER_LABELS[mo] for mo in OUTLIER_MODES], index=1, key="sb_mode")
        outlier_mode = next(k for k, v in OUTLIER_LABELS.items() if v == mode_label)
        adjust_strength = st.toggle("Ajustar por fuerza del rival", value=True, key="sb_strength")
        st.caption("Siempre se marcan los atípicos en los gráficos; el modo decide cuánto pesan. En remates, tiros a puerta y "
                   "córners de liga cuentan completos.")
        st.divider()
        st.markdown("**Liga y árbitro**")
        use_league_prior = st.toggle("Usar promedio de la liga", value=True, key="sb_league_prior",
                                     help="Parte de los goles típicos de la competición del partido en vez de un promedio global.")
        adjust_cross = st.toggle("Corregir ligas distintas", value=True, key="sb_cross_league",
                                 help="Si los equipos vienen de ligas de distinto nivel, corrige los goles esperados.")
        adjust_referee = st.toggle("Ajustar por árbitro", value=True, key="sb_referee",
                                   help="Escala tarjetas, faltas y expulsión según el historial del árbitro.")
        manual_referee = st.text_input("Árbitro (manual)", "", key="sb_ref_name",
                                       help="Úsalo si la API no trae el árbitro o quieres probar otro.").strip()
        manual_cards = st.number_input("Tarjetas por partido del árbitro", min_value=0.0, max_value=15.0, value=None,
                                       step=0.1, key="sb_ref_cards", placeholder="Sin dato",
                                       help="Si lo conoces, tiene prioridad sobre el historial de la base.")
        st.divider()
        st.markdown("**Cuotas**")
        fetch_odds = st.toggle("Buscar cuotas (Rushbet / BetPlay)", value=True, key="sb_odds",
                               help="Solo para partidos programados. Se guardan 5 minutos.")
        if st.button("Actualizar cuotas", width="stretch", disabled=not fetch_odds):
            refresh_odds()
            st.rerun()
        st.divider()
        if st.button("Actualizar los N partidos", width="stretch",
                     help="Baja los que falten y vuelve a procesar los guardados, sin descargarlos otra vez."):
            st.session_state.force_redownload = True
            st.session_state.pop("analysis_cache", None)
            st.rerun()
        if st.button("Reprocesar todo desde Bronze", width="stretch", help="Reconstruye Silver y Gold desde el JSON crudo guardado."):
            run_reprocess("Reprocesando toda la base desde Bronze...")
            st.rerun()
    st.session_state.n_history = n_matches

    # --- datos: descarga incremental (si el partido ya se jugó, se pide uno más porque se excluirá) ---
    is_finished = m.get("Categoría") == "Finalizado"
    n_download = n_matches + 1 if is_finished else n_matches
    force = bool(st.session_state.get("force_redownload", False))
    teams = [(home_id, home_name), (away_id, away_name)]
    history_job.stop_others(teams)
    bar = st.progress(0, text="Verificando datos de ambos equipos...")
    downloaded = ensure_team_data(home_id, home_name, n_download, force, bar, 0.0)
    downloaded = ensure_team_data(away_id, away_name, n_download, force, bar, 0.5) or downloaded
    if downloaded:
        bar.progress(95, text="Calculando promedios móviles, árbitros y competiciones...")
        compute_rolling_averages()
        compute_dim_referee()
        compute_competition_tiers()
        generate_dim_date()
        st.session_state.pop("analysis_cache", None)
    game_json = cached_game_detail(int(m["game_id"])) if m.get("game_id") else None
    # Nombre de la competición en el formato de Gold ("España, LaLiga"): el del detalle del partido manda sobre el
    # de la cartelera, que puede venir sin país.
    game = (game_json or {}).get("game") or {}
    competition_name = game.get("competitionDisplayName") or m.get("competition") or None
    update_league(game, competition_name, force, bar)
    st.session_state.force_redownload = False
    bar.empty()
    show_data_problems(teams)

    exclude = int(m["game_id"]) if (is_finished and m.get("game_id")) else None
    fixture_dt = None
    try:
        fixture_dt = datetime.fromisoformat(str(m.get("start_time", ""))[:19]) if m.get("start_time") else None
    except ValueError:
        fixture_dt = None
    # Partido ya jugado: análisis "como se veía antes", solo con partidos anteriores a esa fecha
    before_date = fixture_dt if (is_finished and fixture_dt is not None) else None

    is_scheduled = m.get("Categoría") == "Programado"
    kickoff = kickoff_to_utc(m.get("start_time"))
    odds_event_id = st.session_state.get("odds_event_id")
    settings = AnalysisSettings(n_matches=n_matches, half_life=float(half_life), outlier_mode=outlier_mode,
                                adjust_strength=adjust_strength, bootstrap_b=400, exclude_match_id=exclude,
                                before_date=before_date, use_league_prior=use_league_prior,
                                adjust_cross_league=adjust_cross, adjust_referee=adjust_referee,
                                manual_referee=manual_referee or None, manual_referee_cards=manual_cards,
                                fetch_odds=fetch_odds, odds_event_id=odds_event_id, adjust_absences=ENABLED["football"])
    cache_key = (home_id, away_id, m.get("game_id"), n_matches, float(half_life), outlier_mode, adjust_strength, exclude,
                 before_date, use_league_prior, adjust_cross, adjust_referee, manual_referee, manual_cards, fetch_odds,
                 odds_event_id)
    cache = st.session_state.get("analysis_cache")
    if cache and cache.get("key") == cache_key and is_scheduled and fetch_odds:
        # Cerca del inicio las cuotas y la alineación envejecen rápido: se reconsultan solas (como mucho cada 10 minutos)
        # y cada consulta queda guardada, así el movimiento de cuotas se ve en el paquete.
        from analysis import freshness

        state = freshness.check_result(cache["result"])
        last_auto = st.session_state.get("auto_refresh_at")
        waited = last_auto is None or (datetime.now() - last_auto).total_seconds() > 600
        if (state["stale"] or state["lineup_pending"]) and waited:
            st.session_state["auto_refresh_at"] = datetime.now()
            _received_detail.clear()
            refresh_odds()
            st.toast("Cuotas y alineación reconsultadas: la consulta anterior ya era vieja para la hora del partido.")
            st.rerun()
    if cache and cache.get("key") == cache_key:
        result = cache["result"]
    else:
        odds_key, ask_odds = f"futbol_{m.get('game_id')}_{odds_event_id}", partial(odds_fetcher, competition=competition_name)
        if is_scheduled and fetch_odds and not browser_odds.ready(
                odds_key, lambda: ask_odds(home_name, away_name, kickoff, event_id=odds_event_id)):
            st.stop()
        try:
            with browser_odds.context(odds_key), st.spinner(
                    "Consultando rivales y calculando modelos, intervalos y jugadores. Con rivales nuevos tarda 1 o 2 minutos..."):
                result = run_analysis(home_id, away_id, home_name, away_name, settings, game_json=game_json,
                                      fixture_date=fixture_dt,
                                      reference_fetcher=cached_reference, squad_fetcher=fetch_squads,
                                      odds_fetcher=ask_odds,
                                      competition_name=competition_name, is_scheduled=is_scheduled,
                                      match_id=int(m["game_id"]) if m.get("game_id") else None, kickoff_utc=kickoff)
        except InsufficientDataError as e:
            tid = home_id if e.team_name == home_name else away_id
            problem = (st.session_state.get("data_problems") or {}).get(int(tid))
            if problem:
                st.error(f"Sin partidos disponibles para {e.team_name}. {problem[0].upper()}{problem[1:]}. Espera unos minutos y "
                         "pulsa «Actualizar los N partidos» en el panel lateral.")
            else:
                st.error(f"Sin partidos disponibles para {e.team_name}. La API no devolvió historial reciente de ese equipo.")
            st.stop()
        st.session_state["analysis_cache"] = {"key": cache_key, "result": result}

    if is_scheduled and fetch_odds:
        lineup_watch(kickoff)
    components.match_header(result, UI_MODE)
    tabs = st.tabs(["Resumen", "Cuotas y valor", "Mercados", "Jugadores", "Rendimiento", "Contexto", "Combinadas",
                    "Historial", "Exportar"])
    with tabs[0]:
        render_overview(result)
    with tabs[1]:
        render_value(result, on_refresh=refresh_odds)
    with tabs[2]:
        render_ladders(result)
    with tabs[3]:
        render_players(result)
    with tabs[4]:
        render_form(result)
    with tabs[5]:
        render_context(result)
    with tabs[6]:
        render_parlays(result)
    with tabs[8]:                                        # antes que el historial, que descarga y liquida partidos jugados
        render_export(result)
    with tabs[7]:
        render_history(downloader=run_full_pipeline)
    history_job.start(teams)                             # hasta los 40 oficiales, con el análisis ya en pantalla
    history_note = history_job.status_text(teams)
    if history_note:
        st.sidebar.caption(history_note)
