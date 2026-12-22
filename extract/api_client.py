# extract/api_client.py
"""Cliente de 365Scores para fútbol. Toda petición de fútbol a 365Scores pasa por aquí: una pausa y un bloqueo
comunes a todo el proceso (`[http]` en config/sports/football.toml)."""
from __future__ import annotations

import os
import tomllib
from functools import lru_cache
from typing import Optional

from sports.http import BASE, BASE_PARAMS, SITE, ApiClient, Pacer, StopRun, shared_pacer

__all__ = ["BASE", "BASE_PARAMS", "SITE", "StopRun", "football_client", "football_pacer", "http_config"]

_CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "sports",
                            "football.toml")
_DEFAULTS = {"pause_s": 2.0, "cooldown_min": 15, "max_requests": 1500}


@lru_cache(maxsize=1)
def http_config() -> dict:
    with open(_CONFIG_PATH, "rb") as fh:
        found = tomllib.load(fh).get("http") or {}
    return {**_DEFAULTS, **found}


def football_pacer() -> Pacer:
    cfg = http_config()
    return shared_pacer("365scores", float(cfg["pause_s"]), float(cfg["cooldown_min"]) * 60, label="365Scores")


def football_client(max_requests: Optional[int] = None) -> ApiClient:
    cfg = http_config()
    limit = int(max_requests if max_requests is not None else cfg["max_requests"])
    return ApiClient(float(cfg["pause_s"]), limit, pacer=football_pacer())
