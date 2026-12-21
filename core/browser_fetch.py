# core/browser_fetch.py
"""Consultas que hace el navegador de quien usa la app, no el servidor.

Kambi (Rushbet y BetPlay) no atiende a servidores de centros de datos: responde 410. La nube de Streamlit es uno. Sus
direcciones sí admiten consultas desde cualquier página web, así que la app le pide al navegador las respuestas que faltan.
Aquí solo está el intercambio: `using` guarda lo que el navegador ya trajo y anota en `wanted` lo que falta. La parte visual
está en `ui/browser_odds.py`. No se usan proxies ni se cambia de dirección para esquivar el bloqueo."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional


@dataclass
class Asker:
    responses: Dict[str, dict] = field(default_factory=dict)      # {dirección: {"status": int, "body": texto}}
    at: Optional[datetime] = None                                 # cuándo respondió el navegador
    wanted: List[str] = field(default_factory=list)

    def get(self, url: str) -> Optional[dict]:
        found = self.responses.get(url)
        if found is None and url not in self.wanted:
            self.wanted.append(url)
        return found


_CURRENT: ContextVar[Optional[Asker]] = ContextVar("browser_fetch", default=None)


def current() -> Optional[Asker]:
    return _CURRENT.get()


@contextmanager
def using(responses: Dict[str, dict], at: Optional[datetime] = None):
    asker = Asker(responses, at)
    token = _CURRENT.set(asker)
    try:
        yield asker
    finally:
        _CURRENT.reset(token)


def accept(wanted: List[str], got) -> Dict[str, dict]:
    """Solo lo que se pidió y con la forma esperada; lo que falte cuenta como fallo del navegador."""
    got = got if isinstance(got, dict) else {}
    out = {}
    for url in wanted:
        r = got.get(url)
        ok = isinstance(r, dict) and isinstance(r.get("status"), int) and isinstance(r.get("body"), str)
        out[url] = {"status": r["status"], "body": r["body"]} if ok else {"status": 0, "body": ""}
    return out
