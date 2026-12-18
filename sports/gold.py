# sports/gold.py
"""Reconstrucción de Gold según el deporte."""
from __future__ import annotations

from typing import Dict

from sports.config import SportConfig


def build_gold(cfg: SportConfig) -> Dict[str, int]:
    if cfg.key == "nba":
        from sports.basketball.gold import build_nba_gold

        return build_nba_gold(cfg)
    if cfg.key == "nhl":
        from sports.hockey.gold import build_nhl_gold

        return build_nhl_gold(cfg)
    raise ValueError(f"Sin Gold para {cfg.key!r}")
