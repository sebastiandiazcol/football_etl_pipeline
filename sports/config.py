# sports/config.py
"""Configuración por deporte: todo parámetro vive en `config/sports/<sport>.toml`."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Optional, Tuple

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config" / "sports"
SPORTS: Tuple[str, ...] = ("nba", "nhl")
NO_FILTER = -1  # en el TOML, el período sin filterId se escribe -1


@dataclass(frozen=True)
class SportConfig:
    key: str
    label: str
    sport_id: int
    competition_ids: Tuple[int, ...]
    stats_filters: Dict[str, Optional[int]]
    stage_types: Dict[int, str]
    model_types: Tuple[str, ...]
    regulation_periods: int
    period_minutes: float
    ot_minutes: float
    timezone: str
    pause_s: float
    ui_pause_s: float
    max_requests: int
    seasons_back: int
    kambi_path: str
    stat_names: Dict[str, str]
    raw: dict

    def __hash__(self) -> int:  # los dict internos no son hashables; la clave identifica el deporte
        return hash(self.key)

    @property
    def kambi_markets(self) -> Dict[str, str]:
        """Comienzo del englishLabel de Kambi -> familia de mercado ([kambi_markets] del TOML)."""
        return dict(self.raw.get("kambi_markets", {}))

    @property
    def kambi_ladders(self) -> Dict[str, str]:
        """Texto de una escalera «N+ …» de Kambi, con {n} donde va el número -> familia de la línea normal
        ([kambi_ladders] del TOML; vacío si el deporte no tiene)."""
        return dict(self.raw.get("kambi_ladders", {}))

    @property
    def odds(self) -> dict:
        """Parámetros de cuotas ([odds] del TOML): casas, ventana de «cierre»."""
        return dict(self.raw.get("odds", {}))


@lru_cache(maxsize=None)
def load_sport(key: str) -> SportConfig:
    """Lee `config/sports/<key>.toml`. ValueError si el deporte no existe."""
    if key not in SPORTS:
        raise ValueError(f"Deporte desconocido: {key!r}. Opciones: {', '.join(SPORTS)}")
    with open(CONFIG_DIR / f"{key}.toml", "rb") as fh:
        data = tomllib.load(fh)
    return SportConfig(
        key=data["key"], label=data["label"], sport_id=int(data["sport_id"]),
        competition_ids=tuple(int(c) for c in data["competition_ids"]),
        stats_filters={k: (None if int(v) == NO_FILTER else int(v)) for k, v in data["stats_filters"].items()},
        stage_types={int(k): str(v) for k, v in data.get("stage_types", {}).items()},
        model_types=tuple(data["model_types"]), regulation_periods=int(data["regulation_periods"]),
        period_minutes=float(data["period_minutes"]), ot_minutes=float(data["ot_minutes"]), timezone=data["timezone"],
        pause_s=float(data["pause_s"]), ui_pause_s=float(data["ui_pause_s"]), max_requests=int(data["max_requests"]),
        seasons_back=int(data["seasons_back"]), kambi_path=data["kambi_path"],
        stat_names=dict(data.get("stat_names", {})), raw=data,
    )


def stores(cfg, what: str) -> bool:
    """¿Está encendida esa escritura nueva en la base real? ([store_new] del TOML; lo que no está declarado, no). Se
    encienden cuando el usuario las aprueba; las escrituras de siempre no pasan por aquí."""
    return bool((getattr(cfg, "raw", None) or {}).get("store_new", {}).get(what, False))
