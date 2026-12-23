"""Los mercados por periodo de la simulación de NHL (`sports/hockey/game_sim.py`) en el idioma del dossier: lo que pone en
una fila de mercado, las líneas del resumen y el bloque de `datos_completos.json`.

El partido entero no pasa por aquí: sus filas siguen con el número publicado, que la simulación reproduce. Las filas de
periodo solo informan: eso lo decide el dossier (`[selection] period_selection_enabled`). El intervalo es el de siempre:
las medias movidas ±1,645 errores estándar, puesto alrededor de la probabilidad simulada.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.stats import poisson

from sports.hockey import game_sim, team_engine
from sports.simple_model import Z90, Projection

log = logging.getLogger(__name__)

MODEL = "nhl-simulacion-v1"
LABELS = {"p1": "1.er periodo", "p2": "2.º periodo", "p3": "3.er periodo"}
CALC = (f"{game_sim.RUNS:,}".replace(",", ".") + " simulaciones del partido con los goles esperados del modelo; cada gol cae en un periodo según la "
        "parte de la liga, y los goles a portería vacía, en el 3.º")
# Medido el 23/12/2026 partido a partido (del 31/10 al 20/12; log loss frente al promedio de la liga, intervalo 90 %): quién
# gana el periodo −0.007 [−0.010, −0.003], goles de un equipo −0.004 [−0.007, −0.001], hándicap −0.008 [−0.012, −0.004], total
# +0.002 [−0.001, +0.005]. Repartir los goles sin simular predice igual: la simulación da coherencia, no acierto.
TOTAL_NOTE = "no predice mejor que el promedio de la liga (333 partidos medidos)"
OTHER_NOTE = "predice un poco mejor que el promedio de la liga (333 partidos medidos); sin comparar con la casa"
NOTES = {"total": TOTAL_NOTE, "match_3way": OTHER_NOTE, "spread": OTHER_NOTE, "team_total_home": OTHER_NOTE,
         "team_total_away": OTHER_NOTE}
MEASURED = [f"Total de goles del periodo: {TOTAL_NOTE}", f"Quién gana el periodo, hándicap y goles de cada equipo: {OTHER_NOTE}"]


def note(family: str) -> Optional[str]:
    return NOTES.get(family)


def _table_prob(mh: float, ma: float, family: str, side: str, line: Optional[float]) -> float:
    """La misma apuesta con goles independientes en el periodo: solo sirve para saber cuánto la mueve el error de las medias."""
    x = np.arange(team_engine.MAX_PERIOD_GOALS + 1)
    grid = np.outer(poisson.pmf(x, max(mh, 0.01)), poisson.pmf(x, max(ma, 0.01)))
    h, a = np.indices(grid.shape)
    if family == "match_3way":
        return float(grid[{"home": h > a, "draw": h == a, "away": h < a}[side]].sum())
    value = (h - a if side == "home" else a - h) + line if family == "spread" else \
        {"total": h + a, "team_total_home": h, "team_total_away": a}[family] - line
    value = -value if side == "under" else value
    win, lose = float(grid[value > 0].sum()), float(grid[value < 0].sum())
    return win / (win + lose) if win + lose > 0 else float("nan")


@dataclass(frozen=True, eq=False)
class SimMarkets:
    """La simulación de un partido como la pide el dossier. Sin simulación, `status` y `reason` dicen por qué."""
    proj: Projection
    sim: Optional[game_sim.GameSim]
    shares: Tuple[float, ...]
    status: str = "ok"
    reason: str = ""
    title: str = "Goles por periodo (simulación del partido)"
    short: bool = False                         # el resumen no tiene sitio: el detalle queda solo en datos_completos.json

    def _band(self, family: str, scope: str, side: str, line: Optional[float], p: float) -> Tuple[float, float]:
        s = self.shares[game_sim.PERIODS[scope]]
        mh, ma, eh, ea = (s * v for v in (self.proj.mu_h, self.proj.mu_a, self.proj.se_h, self.proj.se_a))
        both = float(np.hypot(eh, ea)) / 2
        at = lambda dh, da: _table_prob(mh + dh, ma + da, family, side, line)  # noqa: E731
        moved = [at(z * dh, z * da) for z in (-Z90, Z90) for dh, da in ((both, -both), (both, both), (eh, 0.0), (0.0, ea))]
        centre = at(0.0, 0.0)
        return max(p + min(moved) - centre, 0.0), min(p + max(moved) - centre, 1.0)

    def row(self, family: str, scope: str, side: str, line: Optional[float]) -> Optional[dict]:
        """Probabilidad, intervalo, modelo, origen y lo medido de una fila de periodo. None: la fila se queda como estaba."""
        if self.sim is None or scope not in game_sim.PERIODS:
            return None
        p = self.sim.prob(family, scope, side, line)
        if p is None:
            return None
        return dict(model=p, ci90=self._band(family, scope, side, line, p), model_name=MODEL, source=CALC, note=note(family),
                    calc_name=f"{CALC} ({MODEL})")

    def _scope(self, scope: str) -> dict:
        s = self.sim
        return dict(label=LABELS[scope], share=self.shares[game_sim.PERIODS[scope]],
                    home=float(s.goals("home", scope).mean()), away=float(s.goals("away", scope).mean()),
                    **{f"win_{k}": s.prob("match_3way", scope, k) for k in ("home", "draw", "away")},
                    **{f"over_{x}": s.prob("total", scope, "over", x) for x in (0.5, 1.5, 2.5)})

    def text(self, home: str, away: str) -> List[str]:
        if self.sim is None:
            return [f"- Goles por periodo: sin probabilidad: {self.reason}."]
        if self.short:
            return ["- No cabe en este resumen: está en datos_completos.json (`period_markets` y las filas de periodo de `selections`)."]
        pct = lambda x: f"{100 * x:.1f} %"  # noqa: E731
        out = [f"| Periodo | Goles {home} | Goles {away} | Gana {home} | Empate | Gana {away} | Más de 0.5 | Más de 1.5 | Más de 2.5 |",
               "|" + "---|" * 9]
        for scope in game_sim.PERIODS:
            b = self._scope(scope)
            out.append(f"| {b['label']} | {b['home']:.2f} | {b['away']:.2f} | " + " | ".join(
                pct(b[k]) for k in ("win_home", "win_draw", "win_away", "over_0.5", "over_1.5", "over_2.5")) + " |")
        return out + ["", f"- De dónde sale: {CALC}. Modelo: {MODEL}. El ganador, el total y el hándicap del partido de esas mismas "
                      "simulaciones son los publicados arriba (a centésimas de punto).",
                      *(f"- {text}." for text in MEASURED)]

    def shortened(self) -> "SimMarkets":
        return replace(self, short=True)

    def table(self, info: List[dict]) -> List[str]:
        """Las filas con cuota, los dos lados de cada línea juntos: el archivo tiene un tope de tamaño y lo observado, la casa
        y los filtros de cada fila ya van en datos_completos.json."""
        if self.short or not info:
            return []
        names = {"match_3way": "1X2", "spread": "Hándicap", "total": "Total", "team_total_home": "Total local",
                 "team_total_away": "Total visitante"}
        sides = {"home": "Local", "draw": "Empate", "away": "Visitante", "over": "Más", "under": "Menos"}
        groups: dict = {}
        for r in info:
            line = r["line"] if r["line"] is None or r["family"] != "spread" or r["side"] == "home" else -r["line"]
            groups.setdefault((r["scope"], list(names).index(r["family"]), line), []).append(r)
        number = lambda x: "—" if x is None else f"{100 * x:.1f}"  # noqa: E731

        def cell(r: dict) -> str:
            mine = "" if r["line"] is None else f" {r['line']:+g}" if r["family"] == "spread" else f" {r['line']:g}"
            lo, hi = r["ci90"]
            return f"{sides[r['side']]}{mine}: {number(r['model'])} ({100 * lo:.0f}–{100 * hi:.0f}) · {number(r['fair'])} · {r['odds']:.2f}"

        rows = [f"| {LABELS[k[0]]} | {names[g[0]['family']]} | "
                + " / ".join(cell(r) for r in sorted(g, key=lambda r: list(sides).index(r["side"]))) + " |"
                for k, g in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2] or 0.0))]
        return ["", "Con cuota, sin prórroga. Cada lado: modelo % (intervalo 90 %) · mercado sin margen % · cuota.", "",
                "| Periodo | Mercado | Lados |", "|---|---|---|", *rows]

    def summary(self) -> dict:
        ok = self.sim is not None
        return dict(model=MODEL, status=self.status, reason=self.reason, runs=self.sim.runs if ok else None,
                    scopes={s: self._scope(s) for s in game_sim.PERIODS} if ok else {}, notes=MEASURED if ok else [])


def sim_markets(proj: Projection, team_game: pd.DataFrame, start, game_id) -> SimMarkets:
    """La simulación del partido con la proyección del dossier y el reparto por periodo de la liga (partidos anteriores).
    Solo informa: si falla, el dossier sale igual y dice por qué."""
    try:
        if proj.status != "ok":
            return SimMarkets(proj, None, (), proj.status, "el modelo del partido no tiene muestra suficiente")
        before = team_game[pd.to_datetime(team_game["start_utc"]) < team_engine._naive(start)]
        shares = team_engine._shares(team_engine.counted(before), list(game_sim.PERIODS), "goals_reg", team_engine.MIN_LEVEL_ROWS)
        if not shares:
            return SimMarkets(proj, None, (), "sin_datos", "faltan los goles por periodo de la liga")
        sim = game_sim.simulate(proj, shares, seed=int(game_id or 0))
        return SimMarkets(proj, sim, tuple(shares)) if sim else SimMarkets(proj, None, (), "sin_modelo", "sin goles esperados")
    except Exception as exc:  # noqa: BLE001 - la simulación nunca impide sacar el dossier
        log.exception("Simulación de NHL sin calcular")
        return SimMarkets(proj, None, (), "sin_modelo", f"el cálculo falló ({type(exc).__name__})")
