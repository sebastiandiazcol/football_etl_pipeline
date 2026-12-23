# core/mixing.py
"""mezcla = w · modelo + (1 − w) · mercado, igual para los tres deportes.

w sale, por deporte y familia de mercado, de selecciones ya liquidadas con cuota y conocidas ANTES del partido: es el
peso que habría dado el menor error cuadrático (Brier) a la mezcla, contraído hacia `DEFAULT_W` según la muestra (unos
cientos de selecciones dejan un intervalo de w casi tan ancho como [0, 1]) y limitado a [0, 1]. Con menos de
`MIN_SELECTIONS` selecciones o `MIN_MATCHES` partidos distintos se usa `DEFAULT_W`. Se recalcula solo en cada análisis.

Dos fuentes que se suman: el registro de la app y la prueba histórica (`config/w_evidence.csv`, `tools/market_backtest.py`),
guardada como sumas por día para poder cortar en cualquier fecha.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional

import numpy as np
import pandas as pd

DEFAULT_W, MIN_SELECTIONS, MIN_MATCHES = 0.15, 200, 30
PRIOR = 0.25 / 0.15 ** 2                # varianza de un resultado sí/no entre la de w alrededor de DEFAULT_W (0,15 de desviación)
EVIDENCE = Path(__file__).resolve().parents[1] / "config" / "w_evidence.csv"
SUM_COLUMNS = ["sport", "family", "day", "source", "n", "matches", "sxy", "sxx", "se_model", "se_market"]
ROW_COLUMNS = ["family", "match_id", "known_at", "model", "fair", "y"]
PERIOD_GROUP = "por periodo"            # NBA/NHL: mercados de equipo de una mitad, un cuarto o un período


class Weight(NamedTuple):
    w: float
    n: int = 0
    matches: int = 0
    estimated: bool = False                 # False = se usa el valor por defecto
    brier_model: Optional[float] = None
    brier_market: Optional[float] = None

    @property
    def beats_market(self) -> bool:
        """¿La familia tiene muestra suficiente y su error (Brier) es igual o menor que el del mercado?"""
        return bool(self.estimated and self.brier_model is not None and self.brier_model <= self.brier_market)

    @property
    def text(self) -> str:
        why = "" if self.estimated else ", por defecto"
        return f"{self.w:.2f} (n={self.n}, {self.matches} partidos{why})"


def mix(model: float, market: float, w: float) -> float:
    return w * model + (1.0 - w) * market


def group(sport: str, family: Optional[str], market_key: Optional[str] = None, scope: Optional[str] = None) -> str:
    """Familia de mercado para calcular w: la misma en el registro, en la prueba histórica y en el partido de hoy.
    NBA/NHL: con `scope` de una mitad, un cuarto o un período, el mercado de equipo va a su propio grupo: ni usa el peso de
    la familia del partido entero ni lo mueve. Sin `scope`, como siempre (fútbol agrupa por `market_key`)."""
    fam = str(family or "")
    if sport != "football":
        if fam.startswith("player"):
            return "jugadores"
        if scope is not None and scope not in ("game", "regulation"):
            return PERIOD_GROUP
        return {"moneyline": "ganador", "match_3way": "ganador", "spread": "hándicap", "total": "total"}.get(fam, "total por equipo")
    key = str(market_key or "")
    if key.startswith("player."):
        return "jugadores"
    if key.startswith("count."):
        return key.split(".")[1].split("_")[0]                       # corners, cards, fouls, shots, sot, red
    fam = key.split(".")[1] if key.count(".") >= 1 else fam
    return {"1x2": "ganador", "dc": "ganador", "dnb": "ganador", "ah": "hándicap", "h3w": "hándicap", "ou": "total",
            "btts": "ambos marcan", "home_totals": "total por equipo", "away_totals": "total por equipo"}.get(fam, fam or "otros")


def daily_sums(sport: str, rows: pd.DataFrame, source: str) -> pd.DataFrame:
    """Sumas por familia y día de lo que hace falta para w y los dos Brier. Filas sin modelo, mercado o resultado: fuera."""
    if rows is None or rows.empty:
        return pd.DataFrame(columns=SUM_COLUMNS)
    d = rows.assign(**{c: pd.to_numeric(rows[c], errors="coerce") for c in ("model", "fair", "y")})
    d = d.dropna(subset=["model", "fair", "y", "known_at"])
    if d.empty:
        return pd.DataFrame(columns=SUM_COLUMNS)
    diff, err = d["model"] - d["fair"], d["y"] - d["fair"]
    d = d.assign(day=pd.to_datetime(d["known_at"], utc=True).dt.strftime("%Y-%m-%d"), sxy=diff * err, sxx=diff ** 2,
                 se_model=(d["model"] - d["y"]) ** 2, se_market=err ** 2)
    out = d.groupby(["family", "day"], as_index=False).agg(
        n=("y", "size"), matches=("match_id", "nunique"), sxy=("sxy", "sum"), sxx=("sxx", "sum"),
        se_model=("se_model", "sum"), se_market=("se_market", "sum"))
    return out.assign(sport=sport, source=source)[SUM_COLUMNS]


@lru_cache(maxsize=1)
def historical() -> pd.DataFrame:
    return pd.read_csv(EVIDENCE) if EVIDENCE.exists() else pd.DataFrame(columns=SUM_COLUMNS)


def _fit(g: pd.DataFrame) -> Weight:
    n, matches = int(g["n"].sum()), int(g["matches"].sum())
    if not n:
        return Weight(DEFAULT_W)
    brier = float(g["se_model"].sum() / n), float(g["se_market"].sum() / n)
    sxx = float(g["sxx"].sum())
    if n < MIN_SELECTIONS or matches < MIN_MATCHES or sxx <= 0:
        return Weight(DEFAULT_W, n, matches, False, *brier)
    return Weight(float(np.clip((g["sxy"].sum() + PRIOR * DEFAULT_W) / (sxx + PRIOR), 0.0, 1.0)), n, matches, True, *brier)


def weights(sport: str, before, live: Optional[pd.DataFrame] = None, history: Optional[pd.DataFrame] = None) -> Dict[str, Weight]:
    """{familia: Weight} con lo conocido antes del DÍA del partido (UTC). `live`: filas `ROW_COLUMNS` del registro."""
    day = pd.Timestamp(before)
    day = (day.tz_localize("UTC") if day.tzinfo is None else day.tz_convert("UTC")).strftime("%Y-%m-%d")
    hist = historical() if history is None else history
    parts = [p for p in (hist[hist["sport"] == sport], daily_sums(sport, live, "registro")) if not p.empty]
    if not parts:
        return {}
    t = pd.concat(parts, ignore_index=True)
    t = t[t["day"].astype(str) < day]
    return {str(f): _fit(g) for f, g in t.groupby("family")}


def weight_for(table: Optional[Dict[str, Weight]], family: str) -> Weight:
    return (table or {}).get(family, Weight(DEFAULT_W))


LABELS = {"corners": "córners", "cards": "tarjetas", "fouls": "faltas", "shots": "remates", "sot": "tiros a puerta", "red": "tarjeta roja",
          "ht_ft": "descanso/final", "goal_both_halves": "gol en ambas mitades", "win_to_nil": "gana sin recibir gol",
          "both_halves": "gana ambas mitades", "clean_sheet": "portería a cero"}


def rows_text(table: Dict[str, Weight]) -> List[list]:
    """Filas (familia, w, n, partidos, Brier modelo, Brier mercado) para el archivo y la app."""
    num = lambda x: "sin dato" if x is None else f"{x:.4f}"  # noqa: E731
    return [[LABELS.get(f, f), f"{w.w:.2f}" + ("" if w.estimated else " (por defecto)"), w.n, w.matches, num(w.brier_model),
             num(w.brier_market)] for f, w in sorted(table.items())]
