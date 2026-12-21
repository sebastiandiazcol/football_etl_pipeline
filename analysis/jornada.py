# analysis/jornada.py
"""Archivo de jornada: las mejores candidatas de varios partidos y las dobles entre partidos.

Cada partido analizado aporta una entrada (`entry_from_result`) con sus candidatas (filtro del apostador, orden por
menor costo). Las dobles combinan una selección de un partido con una de otro: la cuota y las probabilidades se
multiplican (partidos distintos = independencia) y el costo acumulado es Π(prob. mercado × cuota) − 1.
"""
from __future__ import annotations

from itertools import combinations
from typing import Dict, Iterable, List, Optional

import numpy as np
import pandas as pd

from analysis import value as val

ENTRY_COLUMNS = ["label", "period", "odd", "house", "required_prob", "prob", "fair_market", "fair_estimated", "obs_home_hits",
                 "obs_home_n", "obs_away_hits", "obs_away_n", "obs_rate", "agreement", "agreement_of", "cost", "ev", "flag",
                 "opinion", "market_key"]
DOUBLE_COLUMNS = ["leg_a", "match_a", "odd_a", "leg_b", "match_b", "odd_b", "odd", "required_prob", "prob_model",
                  "prob_market", "cost", "ev_model", "agreement_min"]
TOP_PER_MATCH = 5
LEGS_PER_MATCH_FOR_DOUBLES = 2
TOP_DOUBLES = 12


def _thresholds(settings) -> Dict[str, float]:
    return {"min_prob": float(getattr(settings, "target_min_prob", val.TARGET_MIN_PROB)),
            "odd_min": float(getattr(settings, "target_odd_min", val.TARGET_ODD_MIN)),
            "odd_max": float(getattr(settings, "target_odd_max", val.TARGET_ODD_MAX)),
            "odd_floor": float(getattr(settings, "target_odd_floor", val.TARGET_ODD_FLOOR))}


def entry_from_result(result, top: int = TOP_PER_MATCH) -> dict:
    """Entrada de un partido para la jornada: nombre, fecha, competición y sus mejores candidatas (una por opinión)."""
    th = _thresholds(result.settings)
    cand = val.candidates(result.value, th["min_prob"], th["odd_min"], th["odd_max"])
    total = len(cand)
    if not cand.empty:
        cand = cand.drop_duplicates("opinion", keep="first").head(top)  # ya vienen por menor costo
    info = result.match_info or {}
    odds = getattr(result, "odds", None)
    start = info.get("start_time") or (pd.Timestamp(result.fixture_date).isoformat() if result.fixture_date is not None else None)
    return {
        "key": f"{result.home.name} vs {result.away.name} | {str(start)[:10]}",
        "match": f"{result.home.name} vs {result.away.name}",
        "start": start,
        "competition": info.get("competition") or getattr(result, "competition_name", None),
        "has_odds": bool(odds is not None and odds.status == "ok"),
        "n_candidates": int(total),
        "candidates": cand[[c for c in ENTRY_COLUMNS if c in cand.columns]].reset_index(drop=True),
        "guard": list(val.value_guard(result.value)["warnings"]),
        "freshness": _fresh_message(result),
        "thresholds": th,
    }


def _fresh_message(result) -> str:
    try:
        from analysis import freshness

        return freshness.check_result(result)["message"]
    except Exception:  # noqa: BLE001
        return ""


def doubles(entries: Iterable[dict], per_match: int = LEGS_PER_MATCH_FOR_DOUBLES, top: int = TOP_DOUBLES) -> pd.DataFrame:
    """Dobles entre partidos distintos con las `per_match` mejores candidatas de cada uno, por menor costo acumulado."""
    legs: List[dict] = []
    for e in entries:
        c = e.get("candidates")
        if c is None or c.empty:
            continue
        for r in c.head(per_match).to_dict("records"):
            if not (np.isfinite(r.get("odd", np.nan)) and np.isfinite(r.get("prob", np.nan))):
                continue
            legs.append({**r, "_match": e["match"]})
    rows = []
    for a, b in combinations(legs, 2):
        if a["_match"] == b["_match"]:
            continue
        odd = float(a["odd"]) * float(b["odd"])
        fa, fb = a.get("fair_market", np.nan), b.get("fair_market", np.nan)
        market = float(fa) * float(fb) if np.isfinite(fa) and np.isfinite(fb) else float("nan")
        model = float(a["prob"]) * float(b["prob"])
        rows.append({"leg_a": a["label"], "match_a": a["_match"], "odd_a": float(a["odd"]),
                     "leg_b": b["label"], "match_b": b["_match"], "odd_b": float(b["odd"]),
                     "odd": odd, "required_prob": 1.0 / odd, "prob_model": model, "prob_market": market,
                     "cost": market * odd - 1.0, "ev_model": model * odd - 1.0,
                     "agreement_min": min(int(a.get("agreement", 0) or 0), int(b.get("agreement", 0) or 0))})
    out = pd.DataFrame(rows, columns=DOUBLE_COLUMNS)
    if out.empty:
        return out
    return out.sort_values(["cost", "prob_model"], ascending=[False, False], na_position="last", kind="stable").head(top).reset_index(drop=True)


# ----------------------------------------------------------------------------- Markdown
def _pct(x) -> str:
    return "—" if x is None or not np.isfinite(x) else f"{float(x) * 100:.1f}%"


def _signed(x) -> str:
    return "—" if x is None or not np.isfinite(x) else f"{float(x) * 100:+.1f}%"


def _obs(r: dict) -> str:
    n = int((r.get("obs_home_n") or 0) + (r.get("obs_away_n") or 0))
    if n <= 0:
        return "—"
    hits = int((r.get("obs_home_hits") or 0) + (r.get("obs_away_hits") or 0))
    return f"{hits} de {n} ({hits / n * 100:.1f}%)"


def _table(headers: List[str], rows: List[list]) -> str:
    if not rows:
        return "_Sin filas._\n"
    cell = lambda x: str(x).replace("|", "/").replace("\n", " ")  # noqa: E731
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return "\n".join(out) + "\n"


def _now_bogota() -> pd.Timestamp:
    return pd.Timestamp.now(tz="America/Bogota")


def jornada_filename(entries: Iterable[dict], day: Optional[str] = None) -> str:
    days = sorted({str(e.get("start"))[:10] for e in entries if e.get("start")})
    tag = (day or (days[0] if days else _now_bogota().strftime("%Y-%m-%d"))).replace("-", "")
    return f"jornada_{tag}.md"


def build_jornada_markdown(entries: Iterable[dict], prompt: Optional[str] = None) -> str:
    """Un solo Markdown con las candidatas de cada partido y las dobles entre partidos."""
    entries = sorted(list(entries), key=lambda e: (str(e.get("start") or ""), e["match"]))
    th = entries[0]["thresholds"] if entries else _thresholds(None)
    parts = ["# Jornada: candidatas y dobles"]
    if prompt:
        parts.append("\n".join(f"> {line}" if line else ">" for line in prompt.split("\n")) + "\n")
    without = [e["match"] for e in entries if not e["has_odds"]]
    if without:
        parts.append("**Atención: sin cuotas en la casa para " + "; ".join(without) + ".** Esos partidos no aportan candidatas ni dobles.\n")
    parts.append(f"_Generado {_now_bogota().strftime('%Y-%m-%d %H:%M')} (hora de Bogotá). {len(entries)} partidos analizados en esta sesión. "
                 f"Filtro: probabilidad del modelo ≥ {th['min_prob'] * 100:.0f}% y cuota entre {th['odd_min']:.2f} y {th['odd_max']:.2f}; "
                 "orden por menor costo frente a la casa; una fila por opinión y por partido._\n")
    parts.append("## Candidatas por partido")
    for e in entries:
        head = f"### {e['match']}" + (f" — {e['competition']}" if e.get("competition") else "") + (f" — {str(e['start'])[:16]}" if e.get("start") else "")
        parts.append(head)
        if e.get("freshness"):
            parts.append(f"- **Atención, datos por refrescar:** {e['freshness']}")
        for w in e.get("guard") or []:
            parts.append(f"- **Atención, distancia al mercado:** {w}.")
        c = e["candidates"]
        if c is None or c.empty:
            parts.append("_Ninguna fila cumple el filtro._\n" if e["has_odds"] else "_Sin cuotas para este partido._\n")
            continue
        rows = [[r["label"], r["period"], f"{r['odd']:.2f}", r["house"], _pct(r["required_prob"]), _pct(r["prob"]),
                 ("≈ " if r.get("fair_estimated") is True else "") + _pct(r["fair_market"]), _obs(r),
                 f"{int(r['agreement'])} de {int(r['agreement_of'])}", _signed(r["cost"]), _signed(r["ev"]), r["flag"]]
                for r in c.to_dict("records")]
        parts.append(f"{e['n_candidates']} filas cumplen el filtro; se muestran las mejores {len(rows)}.\n")
        parts.append(_table(["Selección", "Período", "Cuota", "Casa", "Exige", "Modelo", "Mercado", "Observado (ambos equipos)",
                             "Acuerdo", "Costo", "Ventaja según modelo", "Bandera"], rows))
    parts.append("## Dobles entre partidos")
    d = doubles(entries)
    if d.empty:
        parts.append("_Hacen falta candidatas en al menos dos partidos para armar dobles._\n")
    else:
        parts.append("Cada doble une una selección de un partido con una de otro (las dos mejores de cada partido). Cuota = producto de cuotas; "
                     "probabilidades = producto (partidos distintos se tratan como independientes); Exige = 1 / cuota total; "
                     "Costo acumulado = prob. mercado conjunta × cuota total − 1: los costos de cada pata se acumulan, así que una doble "
                     "siempre es más cara que sus patas. Ordenadas por menor costo acumulado.\n")
        rows = [[f"{r.leg_a} ({r.match_a}, {r.odd_a:.2f})", f"{r.leg_b} ({r.match_b}, {r.odd_b:.2f})", f"{r.odd:.2f}", _pct(r.required_prob),
                 _pct(r.prob_model), _pct(r.prob_market), _signed(r.cost), _signed(r.ev_model), int(r.agreement_min)]
                for r in d.itertuples(index=False)]
        parts.append(_table(["Pata 1", "Pata 2", "Cuota total", "Exige", "Prob. modelo", "Prob. mercado", "Costo acumulado",
                             "Ventaja según modelo", "Acuerdo mínimo de las patas"], rows))
    return "\n".join(parts)
