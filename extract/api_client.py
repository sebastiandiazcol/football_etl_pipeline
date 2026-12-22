# extract/api_client.py
"""Cliente de 365Scores para fútbol. Toda petición de fútbol a 365Scores pasa por aquí: una pausa y un bloqueo
comunes a todo el proceso (`[http]` en config/sports/football.toml; `[data]` dice qué se descarga)."""
from __future__ import annotations

import os
import tomllib
from functools import lru_cache
from typing import Optional

from sports.http import BASE, BASE_PARAMS, SITE, ApiClient, Pacer, StopRun, shared_pacer

__all__ = ["BASE", "BASE_PARAMS", "SITE", "StopRun", "data_config", "football_client", "football_pacer", "http_config",
           "is_finished"]

_CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "sports",
                            "football.toml")
_DEFAULTS = {"http": {"pause_s": 2.0, "cooldown_min": 15, "max_requests": 1500},
             "data": {"retry_incomplete_after_h": 6, "official_matches": 40, "max_history_pages": 6, "max_sample": 40}}


@lru_cache(maxsize=None)
def _section(name: str) -> dict:
    with open(_CONFIG_PATH, "rb") as fh:
        found = tomllib.load(fh).get(name) or {}
    return {**_DEFAULTS[name], **found}


def http_config() -> dict:
    return _section("http")


def data_config() -> dict:
    return _section("data")


def is_finished(game: Optional[dict]) -> bool:
    """Terminado y con marcador. Con statusGroup 4 llegan también uno «Aplazado» (marcador −1) y uno suspendido (menos de 90
    minutos)."""
    game = game or {}
    scores = [(game.get(side) or {}).get("score") for side in ("homeCompetitor", "awayCompetitor")]
    minute = game.get("gameTime")
    return (game.get("statusGroup") == 4 and all(s is not None and float(s) >= 0 for s in scores)
            and (minute is None or float(minute) >= 90))


def football_pacer() -> Pacer:
    cfg = http_config()
    return shared_pacer("365scores", float(cfg["pause_s"]), float(cfg["cooldown_min"]) * 60, label="365Scores")


def football_client(max_requests: Optional[int] = None) -> ApiClient:
    cfg = http_config()
    limit = int(max_requests if max_requests is not None else cfg["max_requests"])
    return ApiClient(float(cfg["pause_s"]), limit, pacer=football_pacer())
