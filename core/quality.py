# core/quality.py
"""Control automático antes de exportar, igual para los tres deportes.

Cada deporte entrega los mismos datos (`Checks`) y aquí se decide: un dato dudoso saca solo lo que toca (`excluded`); un
fallo esencial deja el archivo sin selecciones y su motivo va en la primera línea. Nunca pide confirmar nada.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional

import pandas as pd

from analysis.freshness import max_age_minutes
from core.market import BAD_MARKET, impossible

HIGH, MEDIUM, LOW = "ALTA", "MEDIA", "BAJA"
MAX_ODDS_AGE_H = 6.0
MIN_GAMES = 15
MAX_UNRESOLVED_SHARE = 0.25          # más nombres sin resolver que esto: la calidad baja a MEDIA
EXTREME = (0.05, 0.95)
EXTREME_MIN_N = 30                   # una probabilidad fuera de 5–95 % necesita al menos esta muestra
TOLERANCE = 1e-6
BAD_MATH = "cuentas que no cuadran"


@dataclass
class Quality:
    level: str = HIGH
    reasons: List[str] = field(default_factory=list)
    essential: List[str] = field(default_factory=list)
    excluded: List[dict] = field(default_factory=list)      # {"item", "reason"}
    hide_probabilities: bool = False                        # muestra de equipo insuficiente: no se publica ninguna

    def lines(self) -> List[str]:
        out = [f"**Calidad de datos: {self.level}**", ""]
        out += [f"- {r}." for r in [*self.essential, *self.reasons]] or ["- Sin fallos en el control automático."]
        if self.excluded:
            by = Counter(e["reason"] for e in self.excluded)
            out.append("- Excluidos por el control: " + "; ".join(f"{n} por «{r}»" for r, n in by.most_common()) + ".")
        return [*out, ""]

    def as_dict(self) -> dict:
        return dict(level=self.level, reasons=self.reasons, essential=self.essential, excluded=self.excluded)


@dataclass
class Checks:
    start_utc: object = None
    has_odds: bool = False
    odds_fetched_at: object = None
    sample_drops: List[str] = field(default_factory=list)   # caídas de muestra sin explicación o historial caído
    small_samples: List[str] = field(default_factory=list)  # equipos con menos de MIN_GAMES partidos
    missing: List[str] = field(default_factory=list)        # datos que faltan (nulos): baja la calidad
    blocking: List[str] = field(default_factory=list)       # otros fallos esenciales del deporte (portero, datos viejos)
    names: List[object] = field(default_factory=list)       # core.names.Match
    lineup: Optional[str] = None                            # "oficial", "probable" o None
    providers: int = 1
    odds_note: Optional[str] = None                         # la consulta de ahora falló (del todo o en una casa)


def _utc(x) -> Optional[pd.Timestamp]:
    t = pd.to_datetime(x, errors="coerce", utc=True) if x is not None else pd.NaT
    return None if pd.isna(t) else t


def _bad(x) -> bool:
    return x is None or (isinstance(x, float) and not math.isfinite(x))


def row_problem(r: dict) -> Optional[str]:
    """Motivo por el que una fila calculada no puede llegar a una selección; None si está bien."""
    from core.mixing import mix

    model, fair, odds, w = r.get("model"), r.get("fair"), r.get("odds"), r.get("w")
    if _bad(model):
        return None                                                    # sin probabilidad ya no pasa ningún filtro
    if not 0 < model < 1:
        return "probabilidad imposible"
    if not _bad(fair) and not 0 < fair < 1 or not _bad(odds) and odds <= 1:
        return "cuota o mercado imposible"
    n = r.get("sample")
    if n is not None and n < EXTREME_MIN_N and not EXTREME[0] <= model <= EXTREME[1]:
        return "probabilidad extrema con poca muestra"
    if not _bad(fair) and not _bad(odds) and impossible(fair, odds):
        return BAD_MARKET
    ci = r.get("ci90")
    if ci is not None and not any(_bad(x) for x in ci) and not ci[0] - 0.02 <= model <= ci[1] + 0.02:
        return "intervalo que no contiene la probabilidad"
    if r.get("mix") is None:
        return None
    m = mix(model, fair, w)
    if abs(m - r["mix"]) > TOLERANCE or abs(m * odds - 1 - r["value"]) > TOLERANCE or abs(1 - fair * odds - r["cost"]) > TOLERANCE:
        return BAD_MATH
    return None


def drop(rows: List[dict], reason_of, quality: Quality) -> List[dict]:
    """Saca de las columnas las filas con motivo y lo anota. Las filas se conservan para el JSON."""
    out = []
    for r in rows:
        why = reason_of(r)
        if why:
            if r.get("column") is not None or why in (BAD_MATH, BAD_MARKET):
                quality.excluded.append({"item": r.get("label"), "reason": why})
            r = _blocked(r, [why])
        out.append(r)
    return out


def _blocked(r: dict, reasons: List[str]) -> dict:
    return {**r, "column": None, "shown": False, "failed_value": [*reasons, *r.get("failed_value", [])],
            "failed_fun": [*reasons, *r.get("failed_fun", [])]}


def _unpublished(r: dict) -> dict:
    """La fila sin probabilidad ni nada que se calcule con ella (modelo, intervalo, mezcla y valor)."""
    return {**r, **{k: None for k in ("model", "ci90", "mix", "value", "value_simple", "p_simple", "diff") if k in r}}


def review(checks: Checks, rows: List[dict], now: Optional[datetime] = None) -> tuple:
    """(calidad, filas revisadas)."""
    q, now = Quality(), _utc(now or datetime.now(timezone.utc))
    start, fetched = _utc(checks.start_utc), _utc(checks.odds_fetched_at)
    if start is None:
        q.essential.append("no se conoce la hora de inicio")
    elif now >= start:
        q.essential.append("el partido ya empezó")
    q.essential += [*checks.sample_drops, *checks.blocking]
    if checks.has_odds:
        if fetched is None:
            q.essential.append("no se sabe la hora de las cuotas")
        else:
            age, limit = (now - fetched).total_seconds() / 60, MAX_ODDS_AGE_H * 60
            if start is not None:                                      # cerca del inicio caducan antes
                limit = min(limit, max_age_minutes((start - now).total_seconds() / 3600))
            span = lambda m: f"{m / 60:.0f} horas" if m >= 120 else f"{m:.0f} minutos"  # noqa: E731
            if age > limit:
                q.essential.append(f"cuotas de hace {span(age)} (máximo {span(limit)} a esta distancia del inicio)")
    q.essential += [f"muestra insuficiente: {s} (mínimo {MIN_GAMES} partidos)" for s in checks.small_samples]
    rows = drop(rows, row_problem, q)
    if q.essential:
        rows = [_blocked(r, q.essential) for r in rows]                   # ninguna fila pasa, y todas dicen por qué
    q.hide_probabilities = bool(checks.small_samples)
    few = [r.get("sample") is not None and r["sample"] < MIN_GAMES and not _bad(r.get("model")) for r in rows]
    if any(few) and not q.hide_probabilities:
        q.reasons.append(f"{sum(few)} mercados con menos de {MIN_GAMES} partidos de muestra: sin probabilidad")
    rows = [_unpublished(r if q.hide_probabilities else _blocked(r, [f"muestra menor de {MIN_GAMES} partidos"]))
            if hide or q.hide_probabilities else r for r, hide in zip(rows, few)]
    unresolved = [m for m in checks.names if not m.ok]
    q.excluded += [{"item": m.house_name, "reason": f"nombre sin resolver: {m.reason}"} for m in unresolved]
    if not checks.has_odds:
        q.reasons.append("sin cuotas: archivo solo informativo")
    if checks.odds_note:
        q.reasons.append(checks.odds_note)
    if checks.lineup != "oficial":
        q.reasons.append("alineación " + (checks.lineup or "sin publicar"))
    if checks.providers < 2 and checks.has_odds:
        q.reasons.append("un solo proveedor de cuotas (Rushbet y BetPlay son Kambi): el mercado no está contrastado")
    q.reasons += checks.missing
    if checks.names and len(unresolved) / len(checks.names) > MAX_UNRESOLVED_SHARE:
        q.reasons.append(f"{len(unresolved)} de {len(checks.names)} nombres de jugador sin resolver")
    wrong = sum(e["reason"] == BAD_MATH for e in q.excluded)
    if wrong:
        q.essential.append(f"{wrong} filas con cuentas que no cuadran")
        rows = [_blocked(r, q.essential[-1:]) for r in rows]
    q.level = LOW if q.essential else MEDIUM if q.reasons else HIGH
    return q, rows
