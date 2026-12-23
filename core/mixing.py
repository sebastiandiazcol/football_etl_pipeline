# core/mixing.py
"""mezcla = w · modelo + (1 − w) · mercado, igual para los tres deportes.

w sale, por deporte y familia de mercado, de selecciones ya liquidadas con cuota y conocidas ANTES del partido: es el
peso que habría dado el menor error cuadrático (Brier) a la mezcla, contraído hacia `DEFAULT_W` según la muestra (unos
cientos de selecciones dejan un intervalo de w casi tan ancho como [0, 1]) y limitado a [0, 1]. Con menos de
`MIN_SELECTIONS` selecciones o `MIN_MATCHES` partidos distintos se usa `DEFAULT_W`. Se recalcula solo en cada análisis.

Dos fuentes que se suman: el registro de la app y la prueba histórica (`config/w_evidence.csv`, `tools/market_backtest.py`),
guardada como sumas por día y partido para poder cortar en cualquier fecha y contar cada partido una sola vez
(`evidence`): si un partido está en las dos, vale lo que dijo el registro.

Que una familia pueda llevar etiqueta de valor (`Weight.beats_market`) no lo decide w: lo decide la prueba de
`core.validation.gate`, que `weights` consulta.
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
SUM_COLUMNS = ["sport", "family", "day", "source", "match_id", "n", "matches", "sxy", "sxx", "se_model", "se_market"]
ROW_COLUMNS = ["family", "match_id", "known_at", "model", "fair", "y"]
RECORD = "registro"                     # fuente de las filas que salen del registro de la app
PERIOD_GROUP = "por periodo"            # NBA/NHL: mercados de equipo de una mitad, un cuarto o un período


class Weight(NamedTuple):
    w: float
    n: int = 0
    matches: int = 0
    estimated: bool = False                 # False = se usa el valor por defecto
    brier_model: Optional[float] = None
    brier_market: Optional[float] = None
    proven: bool = False                    # la familia superó la prueba contra el mercado en la última revisión

    @property
    def beats_market(self) -> bool:
        """¿La familia ha demostrado que supera al mercado? Solo si pasó la prueba de `core.validation.gate` (200+
        selecciones, 30+ partidos, la mezcla mejor que el mercado más allá del azar). Tener menos error no basta."""
        return bool(self.proven)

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


def fitted_w(n, matches, sxy, sxx):
    """El peso que la app usa con esa evidencia (números o vectores): `DEFAULT_W` por debajo de `MIN_SELECTIONS` o
    `MIN_MATCHES`; después, el de menor error cuadrático, contraído hacia `DEFAULT_W` y limitado a [0, 1]."""
    n, matches, sxy, sxx = (np.asarray(v, float) for v in (n, matches, sxy, sxx))
    fit = np.clip((sxy + PRIOR * DEFAULT_W) / (sxx + PRIOR), 0.0, 1.0)
    return np.where((n < MIN_SELECTIONS) | (matches < MIN_MATCHES) | (sxx <= 0), DEFAULT_W, fit)


def daily_sums(sport: str, rows: pd.DataFrame, source: str) -> pd.DataFrame:
    """Sumas por familia, día y partido de lo que hace falta para w y los dos Brier (`SUM_COLUMNS`; `matches` = 1 en
    cada fila). Filas sin modelo, mercado o resultado: fuera."""
    if rows is None or rows.empty:
        return pd.DataFrame(columns=SUM_COLUMNS)
    d = rows.assign(**{c: pd.to_numeric(rows[c], errors="coerce") for c in ("model", "fair", "y")})
    d = d.dropna(subset=["model", "fair", "y", "known_at"])
    if d.empty:
        return pd.DataFrame(columns=SUM_COLUMNS)
    diff, err = d["model"] - d["fair"], d["y"] - d["fair"]
    d = d.assign(day=pd.to_datetime(d["known_at"], utc=True).dt.strftime("%Y-%m-%d"), sxy=diff * err, sxx=diff ** 2,
                 se_model=(d["model"] - d["y"]) ** 2, se_market=err ** 2)
    out = d.groupby(["family", "day", "match_id"], as_index=False, dropna=False).agg(
        n=("y", "size"), sxy=("sxy", "sum"), sxx=("sxx", "sum"), se_model=("se_model", "sum"), se_market=("se_market", "sum"))
    return out.assign(sport=sport, source=source, matches=out["match_id"].notna().astype(int))[SUM_COLUMNS]


@lru_cache(maxsize=1)
def historical() -> pd.DataFrame:
    """La prueba histórica guardada. El archivo antiguo no trae `match_id` (sumas por día): se lee igual, sin partido."""
    return (pd.read_csv(EVIDENCE) if EVIDENCE.exists() else pd.DataFrame()).reindex(columns=SUM_COLUMNS)


def _ids(s: pd.Series) -> list:
    """Identificador de cada partido como texto (123, 123.0 y «123» son el mismo partido); None donde falta."""
    def one(v):
        if v is None or v is pd.NA or (isinstance(v, float) and np.isnan(v)):
            return None
        return str(int(v)) if isinstance(v, (int, float, np.integer, np.floating)) and float(v) == int(v) else str(v)
    return [one(v) for v in s.tolist()]


def evidence(sport: str, live: Optional[pd.DataFrame] = None, history: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Toda la evidencia que se puede contar (`SUM_COLUMNS`): la prueba histórica de los tres deportes más el registro
    de `sport` (`live`: filas `ROW_COLUMNS`), con cada partido UNA sola vez por familia. Si un partido está en el
    archivo y en el registro vale la fila del registro, que es lo que la app dijo de verdad antes del partido. El
    archivo antiguo no guarda el partido, solo el día: ahí el registro sustituye al día entero de esa familia (se pierde
    algo de evidencia; nunca se cuenta dos veces). `matches` queda en 0 cuando un partido ya salió en un día anterior."""
    hist = (historical() if history is None else history).reindex(columns=SUM_COLUMNS)
    rec = daily_sums(sport, live, RECORD)
    if not rec.empty and not hist.empty:
        family = rec["family"].astype(str).tolist()
        logged, days = set(zip(family, _ids(rec["match_id"]))), set(zip(family, rec["day"].astype(str).tolist()))
        rows = zip(hist["sport"].tolist(), hist["family"].astype(str).tolist(), _ids(hist["match_id"]), hist["day"].astype(str).tolist())
        hist = hist[[not (s == sport and ((f, d) in days if i is None else (f, i) in logged)) for s, f, i, d in rows]]
    parts = [p for p in (hist, rec) if not p.empty]
    if not parts:
        return pd.DataFrame(columns=SUM_COLUMNS)
    t = pd.concat([p.astype({"match_id": object}) for p in parts], ignore_index=True)
    t = t.assign(day=t["day"].astype(str)).sort_values(["sport", "family", "day"], kind="stable").reset_index(drop=True)
    ids = _ids(t["match_id"])
    seen = pd.Series(list(zip(t["sport"].astype(str).tolist(), t["family"].astype(str).tolist(), ids)), index=t.index).duplicated().to_numpy()
    again = seen & np.array([i is not None for i in ids], bool)
    return t.assign(matches=np.where(again, 0, pd.to_numeric(t["matches"], errors="coerce").fillna(0)).astype(int))


def _fit(g: pd.DataFrame, proven: bool = False) -> Weight:
    n, matches = int(g["n"].sum()), int(g["matches"].sum())
    if not n:
        return Weight(DEFAULT_W)
    brier = float(g["se_model"].sum() / n), float(g["se_market"].sum() / n)
    sxy, sxx = float(g["sxy"].sum()), float(g["sxx"].sum())
    estimated = n >= MIN_SELECTIONS and matches >= MIN_MATCHES and sxx > 0
    return Weight(float(fitted_w(n, matches, sxy, sxx)), n, matches, estimated, *brier, proven=bool(proven))


def weights(sport: str, before, live: Optional[pd.DataFrame] = None, history: Optional[pd.DataFrame] = None) -> Dict[str, Weight]:
    """{familia: Weight} con lo conocido antes del DÍA del partido (UTC). `live`: filas `ROW_COLUMNS` del registro.
    `Weight.proven` sale de la última revisión mensual de `core.validation.gate`, que mira los tres deportes."""
    day = pd.Timestamp(before)
    day = (day.tz_localize("UTC") if day.tzinfo is None else day.tz_convert("UTC")).strftime("%Y-%m-%d")
    known = evidence(sport, live, history)
    t = known[(known["sport"] == sport) & (known["day"] < day)]
    if t.empty:
        return {}
    from core import validation               # aquí y no arriba: `core.validation` importa este módulo

    proven = validation.proven(known, before)
    return {str(f): _fit(g, (sport, str(f)) in proven) for f, g in t.groupby("family")}


def weight_for(table: Optional[Dict[str, Weight]], family: str) -> Weight:
    return (table or {}).get(family, Weight(DEFAULT_W))


def rule_text(table: Optional[Dict[str, Weight]] = None) -> str:
    """Qué debe demostrar una familia para que sus selecciones lleven etiqueta de valor, en palabras llanas, y cuáles lo
    cumplen hoy (`core.validation.rule_text`). Es la frase que imprimen los dossiers."""
    from core import validation

    return validation.rule_text(table)


LABELS = {"corners": "córners", "cards": "tarjetas", "fouls": "faltas", "shots": "remates", "sot": "tiros a puerta", "red": "tarjeta roja",
          "ht_ft": "descanso/final", "goal_both_halves": "gol en ambas mitades", "win_to_nil": "gana sin recibir gol",
          "both_halves": "gana ambas mitades", "clean_sheet": "portería a cero"}


def rows_text(table: Dict[str, Weight]) -> List[list]:
    """Filas (familia, w, n, partidos, Brier modelo, Brier mercado) para el archivo y la app."""
    num = lambda x: "sin dato" if x is None else f"{x:.4f}"  # noqa: E731
    return [[LABELS.get(f, f), f"{w.w:.2f}" + ("" if w.estimated else " (por defecto)"), w.n, w.matches, num(w.brier_model),
             num(w.brier_market)] for f, w in sorted(table.items())]
