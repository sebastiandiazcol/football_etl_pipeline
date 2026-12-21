# ui/browser_odds.py
"""Cuotas de Rushbet y BetPlay por el navegador cuando la casa no atiende al servidor (ver `core/browser_fetch.py`)."""
from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import streamlit as st
import streamlit.components.v1 as components

from analysis import odds
from core import browser_fetch

TTL_S = 300.0
MAX_ROUNDS = 5                   # lista y países, lista del país, partido en cada casa; con margen
STORE = "browser_odds"

_component = components.declare_component("kambi_browser", path=str(Path(__file__).parent / "browser_odds_component"))


def _state(key: str) -> dict:
    store = st.session_state.setdefault(STORE, {})
    now = datetime.now(timezone.utc)
    state = store.get(key)
    if state is None or (now - state["at"]).total_seconds() > TTL_S:
        n = (state or {}).get("n", 0) + 1                      # `n`: el componente de una consulta nueva no reutiliza lo anterior
        state = store[key] = {"responses": {}, "at": now, "round": 0, "n": n, "skip": False}
    return state


def forget() -> None:
    """La próxima consulta vuelve a preguntar a las casas."""
    for state in st.session_state.get(STORE, {}).values():
        state["at"] = datetime.min.replace(tzinfo=timezone.utc)


def context(key: str):
    """Para repetir el cálculo con lo que ya trajo el navegador (sin volver a preguntar)."""
    state = st.session_state.get(STORE, {}).get(key)
    return browser_fetch.using(state["responses"], state["at"]) if odds.server_blocked() and state else nullcontext()


def ready(key: str, fetch: Callable[[], object]) -> bool:
    """¿Ya se puede calcular? Con True, calcular dentro de `context(key)`. Si la casa no atiende al servidor, `fetch` (la consulta
    completa, sin red) dice qué falta, se le pide al navegador y se devuelve False mientras responde."""
    if not odds.server_blocked():
        odds.check_server()
    if not odds.server_blocked():
        return True
    state = _state(key)
    with browser_fetch.using(state["responses"], state["at"]) as asker:
        fetch()
    if not asker.wanted or state["skip"] or state["round"] >= MAX_ROUNDS:
        return True
    got = _component(urls=asker.wanted, key=f"kambi_{key}_{state['n']}_{state['round']}", default=None)
    if got is None:
        st.info("Consultando Rushbet y BetPlay desde tu navegador. Tarda unos segundos.", icon=":material/sync:")
        if st.button("Seguir sin cuotas nuevas", key=f"kambi_skip_{key}"):
            state["skip"] = True
            st.rerun()
        return False
    state["responses"].update(browser_fetch.accept(asker.wanted, got))
    state.update(round=state["round"] + 1, at=datetime.now(timezone.utc))
    st.rerun()
    return False
