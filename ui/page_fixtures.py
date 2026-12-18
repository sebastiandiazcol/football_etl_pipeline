# ui/page_fixtures.py
"""Cartelera del día: buscador, filtros y lista de partidos agrupada por torneo.

Cada partido es un botón a todo el ancho (una sola zona de toque, también en el celular). La etiqueta del botón es
Markdown: `hora` **local** *marcador* **visitante** :color[estado]; el CSS de `ui/components.py` la convierte en una
rejilla alineada.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from zoneinfo import ZoneInfo
from typing import Callable, Dict, List, Optional, Tuple

import streamlit as st

from analysis.text import plural
from ui import components

STATUS_OPTIONS = ["Todos", "Programado", "En Vivo", "Finalizado"]
STATUS_LABEL = {"Todos": "Todos", "Programado": "Por jugar", "En Vivo": "En vivo", "Finalizado": "Finalizados"}
STATUS_LABEL_SHORT = {"Todos": "Todos", "Programado": "Próx.", "En Vivo": "Vivo", "Finalizado": "Fin"}
ALL_LEAGUES = "Todos los torneos"
PAGE_SIZE = 60
_WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
_MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
_FILTER_KEYS = ("fx_q", "fx_date", "fx_status", "fx_league")


def fold(text: str) -> str:
    """Minúsculas sin tildes, para que «atletico» encuentre «Atlético»."""
    norm = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(c for c in norm if not unicodedata.combining(c)).lower().strip()


def long_date(d: date) -> str:
    return f"{_WEEKDAYS[d.weekday()]} {d.day} de {_MONTHS[d.month - 1]}"


def filter_fixtures(fixtures: List[dict], status: Optional[str] = None, league: Optional[str] = None, query: str = "") -> List[dict]:
    out = fixtures or []
    if status and status != "Todos":
        out = [g for g in out if g.get("Categoría") == status]
    if league and league != ALL_LEAGUES:
        out = [g for g in out if g.get("Torneo") == league]
    words = fold(query).split()
    if words:
        def hit(g: dict) -> bool:
            hay = fold(f"{g.get('Equipo Local', '')} {g.get('Equipo Visitante', '')} {g.get('Torneo', '')}")
            return all(w in hay for w in words)
        out = [g for g in out if hit(g)]
    return out


def status_counts(fixtures: List[dict]) -> Dict[str, int]:
    counts = {"Todos": len(fixtures or [])}
    for cat in STATUS_OPTIONS[1:]:
        counts[cat] = sum(1 for g in fixtures or [] if g.get("Categoría") == cat)
    return counts


def group_by_league(fixtures: List[dict]) -> List[Tuple[str, List[dict]]]:
    """Torneos más importantes primero (popularidad que informa la API); dentro de cada uno, por hora."""
    groups: Dict[str, List[dict]] = {}
    for g in fixtures or []:
        groups.setdefault(g.get("Torneo") or "Torneo", []).append(g)
    ordered = [(name, sorted(rows, key=lambda g: g.get("Hora") or "")) for name, rows in groups.items()]
    # la API da la popularidad de cada torneo (mayor = más seguido); sin ese dato quedan al final, en su orden
    return sorted(ordered, key=lambda item: -max(float(g.get("popularity") or 0) for g in item[1]))


def _md(text: str) -> str:
    """Escapa lo que Markdown interpretaría dentro de la etiqueta de un botón."""
    return re.sub(r"([\\`*_\[\]:~$])", r"\\\1", str(text or "")).strip() or "?"


def row_label(g: dict) -> str:
    cat = g.get("Categoría")
    state = _md(g.get("Estado") or "")
    if cat == "En Vivo":
        state = f":green[En vivo · {state}]" if state else ":green[En vivo]"
    elif cat == "Programado":
        state = ":gray[Por jugar]"
    else:
        state = ":gray[Final]"
    hora = re.sub(r"[^0-9:\-]", "", str(g.get("Hora") or "--:--")) or "--:--"
    score = re.sub(r"[^0-9a-z \-]", "", str(g.get("Marcador") or "vs")) or "vs"
    return f"`{hora}` **{_md(g.get('Equipo Local'))}** *{score}* **{_md(g.get('Equipo Visitante'))}** {state}"


def _restore_filters() -> None:
    """Los filtros no se dibujan mientras se confirma un partido; al volver recuperan su valor."""
    saved = st.session_state.get("fx_saved") or {}
    for k in _FILTER_KEYS:
        if k not in st.session_state and k in saved:
            st.session_state[k] = saved[k]


def _save_filters() -> None:
    st.session_state["fx_saved"] = {k: st.session_state[k] for k in _FILTER_KEYS if k in st.session_state}


LOCAL_TZ = "America/Bogota"


def local_today(now: Optional[datetime] = None, tz: str = LOCAL_TZ) -> date:
    """Hoy en Colombia: el servidor en la nube corre en UTC y a las 19:00 de Bogotá ya sería mañana."""
    return (now or datetime.now(ZoneInfo(tz))).astimezone(ZoneInfo(tz)).date()


def render_fixtures(fetch: Callable[[str], List[dict]]) -> Optional[dict]:
    """Dibuja la cartelera y devuelve el partido elegido en este rerun (o None)."""
    _restore_filters()
    c1, c2 = st.columns([3, 1.2], vertical_alignment="bottom")
    with c1:
        query = st.text_input("Buscar equipo o torneo", key="fx_q", placeholder="Buscar equipo o torneo",
                              icon=":material/search:", label_visibility="collapsed")
    with c2:
        day = st.date_input("Fecha", local_today(), key="fx_date", format="DD/MM/YYYY", label_visibility="collapsed")
    fixtures = fetch(day.strftime("%d/%m/%Y")) or []

    counts = status_counts(fixtures)
    leagues = sorted({g["Torneo"] for g in fixtures if g.get("Torneo")})
    if st.session_state.get("fx_league") not in [ALL_LEAGUES] + leagues:
        st.session_state.pop("fx_league", None)  # el torneo elegido no juega ese día
    labels = STATUS_LABEL_SHORT if components.is_compact() else STATUS_LABEL
    c3, c4 = st.columns([3, 1.6], vertical_alignment="bottom")
    with c3:
        status = st.segmented_control("Estado", STATUS_OPTIONS, default="Todos", key="fx_status", label_visibility="collapsed",
                                      format_func=lambda s: f"{labels[s]} · {counts.get(s, 0)}") or "Todos"
    with c4:
        league = st.selectbox("Torneo", [ALL_LEAGUES] + leagues, key="fx_league", label_visibility="collapsed")
    _save_filters()

    shown = filter_fixtures(fixtures, status, league, query)
    groups = group_by_league(shown)
    title = "Partidos de hoy" if day == local_today() else f"Partidos del {long_date(day)}"
    summary = f"{plural(len(shown), 'partido', 'partidos')} en {plural(len(groups), 'torneo', 'torneos')}" if shown else "Sin partidos"
    hint = " · toca un partido para analizarlo" if shown else ""
    st.markdown(f"<div class='fx-head'><h2>{title}</h2><p>{summary}{hint}</p></div>", unsafe_allow_html=True)

    if not fixtures:
        st.info("No hay partidos cargados para ese día. Prueba con otra fecha.", icon=":material/event_busy:")
        return None
    if not shown:
        st.info("Ningún partido coincide con la búsqueda y los filtros. Borra el texto o cambia de estado o torneo.",
                icon=":material/search_off:")
        return None

    limit_key = f"fx_limit_{day.isoformat()}"
    limit = int(st.session_state.get(limit_key, PAGE_SIZE))
    chosen, drawn = None, 0
    with st.container(key="fx_list"):
        for i, (name, rows) in enumerate(groups):
            if drawn >= limit:
                break
            rows = rows[: limit - drawn]
            with st.container(key=f"fxg_{i}"):
                st.markdown(f"<div class='fx-league'><span>{_html(name)}</span><span class='n'>{len(rows)}</span></div>", unsafe_allow_html=True)
                for g in rows:
                    if st.button(row_label(g), key=f"fxrow_{g.get('game_id')}_{drawn}", width="stretch"):
                        chosen = g
                    drawn += 1
    rest = len(shown) - drawn
    if rest > 0 and st.button(f"Mostrar {plural(min(rest, PAGE_SIZE), 'partido', 'partidos')} más", key="fx_more", width="stretch"):
        st.session_state[limit_key] = limit + PAGE_SIZE
        st.rerun()
    return chosen


def _html(text: str) -> str:
    return str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
