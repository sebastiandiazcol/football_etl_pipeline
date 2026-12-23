# tools/validation_study.py
"""Estudios con datos inventados (ningún dato real) que sostienen el diseño de `core/validation.py`:

  size         ¿cuántas veces da por bueno un modelo que NO es mejor que el mercado? Compara tres formas de sacar el p.
  corrections  regla anterior (empate pasa), prueba sin corregir, Holm, Benjamini-Hochberg y contracción: etiquetas falsas y ventajas
               reales encontradas, con familias del tamaño de las de hoy.
  looks        qué pasa si la prueba se mira cada vez que llega un partido, durante una temporada.

Uso: python -m tools.validation_study [size] [corrections] [looks] [--replications N] [--boot 2000]
Sin argumentos corre los tres (unos 4 minutos). Todo con semillas fijas.
"""
from __future__ import annotations

import argparse
import sys
from functools import lru_cache
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.stats import poisson

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import validation as V  # noqa: E402

LINES = np.array([0.5, 1.5, 2.5, 3.5, 4.5, 5.5])       # líneas de «más de» sobre el total de goles de un partido
PATTERNS = ("1 fila", "3 filas", "1 a 6 filas")       # cuántas líneas trae cada partido
NULLS = ("modelo como el mercado", "modelo sesgado")   # dos situaciones sin ventaja; ver `simulate`
GOALS, SPREAD = 2.7, 0.25                             # goles esperados por partido y cuánto varían (en logaritmo)
MARKET_NOISE, MODEL_NOISE = 0.12, 0.06                # error del mercado y, en la nula asimétrica, ruido del modelo
CHOSEN = "t de Student con el error del remuestreo"
VARIANTS = ("percentil", "bootstrap-t", CHOSEN)
ALPHAS = (0.05, 0.01, 0.005)
FAMILIES = (("football", 200, 0.059), ("football", 200, 0.046), ("nba", 190, 0.101), ("nba", 100, 0.107), ("nba", 65, 0.086),
            ("nhl", 330, 0.056), ("nhl", 120, 0.055), ("nhl", 110, 0.073))   # deporte, partidos, desviación por partido (medidas hoy)
SCENARIOS = {"ninguna familia con ventaja": (0.0,) * 8,
             "una con ventaja real de 0.010": (0, 0, 0, 0, 0, 0.010, 0, 0),
             "tres con ventaja real de 0.010": (0, 0.010, 0, 0, 0, 0.010, 0.010, 0),
             "todas peores que el mercado por 0.005": (-0.005,) * 8}
OLD = "regla anterior"              # la que había antes de `core.validation.gate`: Brier del modelo ≤ el del mercado, sin prueba
RULES = (OLD, "prueba sin corregir", "Holm", "Benjamini-Hochberg", "contracción")
SHARED = 0.3                                          # parte de la variación que comparten las familias de un deporte


# ----------------------------------------------------------------------------- partidos inventados

def line_mask(matches: int, pattern: str) -> np.ndarray:
    """(partidos, líneas): qué líneas se evalúan en cada partido."""
    mask = np.zeros((matches, len(LINES)), bool)
    if pattern == "1 fila":
        mask[:, 2] = True
    elif pattern == "3 filas":
        mask[:, 1:4] = True
    else:
        mask[:] = np.arange(len(LINES))[None, :] < ((np.arange(matches) * 7 % 6) + 1)[:, None]
    return mask


@lru_cache(maxsize=None)
def model_bias(pattern: str) -> float:
    """Sesgo que hay que darle a un modelo con menos ruido que el mercado para que su Brier medio sea EXACTAMENTE el del
    mercado con las líneas de ese patrón. Así la diferencia esperada es 0 sin que modelo y mercado sean intercambiables."""
    z, wz = np.polynomial.hermite_e.hermegauss(40)
    wz = wz / wz.sum()
    lam = np.exp(np.log(GOALS) + SPREAD * z)[:, None, None]
    floor = np.floor(LINES)[None, :, None]
    truth = poisson.sf(floor, lam)
    share = line_mask(600, pattern).mean(axis=0)
    share = share / share.sum()

    def loss(shift: float, noise: float) -> float:
        p = poisson.sf(floor, lam * np.exp(shift + noise * z[None, None, :]))
        return float(wz @ ((((p - truth) ** 2) @ wz) @ share))

    market, low, high = loss(0.0, MARKET_NOISE), 0.0, 0.3
    for _ in range(50):
        mid = (low + high) / 2
        low, high = (mid, high) if loss(mid, MODEL_NOISE) < market else (low, mid)
    return (low + high) / 2


def simulate(matches: int, pattern: str, null: str, rng: np.random.Generator, replications: int) -> Tuple[np.ndarray, np.ndarray]:
    """(réplicas, partidos): suma por partido de (Brier del modelo − Brier del mercado) y número de filas. Cada partido
    tiene un solo marcador y todas sus líneas comparten el error del modelo y el del mercado: las filas de un partido se
    mueven juntas, como en los datos reales. En las dos situaciones el modelo NO es mejor que el mercado (diferencia
    media 0): en la primera se equivoca igual que él y por su cuenta; en la segunda tiene la mitad de ruido y un sesgo."""
    shape = (replications, matches)
    lam = np.exp(rng.normal(np.log(GOALS), SPREAD, shape))
    market = lam * np.exp(rng.normal(0, MARKET_NOISE, shape))
    shift = rng.normal(0, MARKET_NOISE, shape) if null == NULLS[0] else model_bias(pattern) + rng.normal(0, MODEL_NOISE, shape)
    model, total, mask = lam * np.exp(shift), rng.poisson(lam), line_mask(matches, pattern)
    sums = np.zeros(shape)
    for j, line in enumerate(LINES):
        use = mask[:, j]
        if use.any():
            y = (total[:, use] > line).astype(float)
            sums[:, use] += (poisson.sf(np.floor(line), model[:, use]) - y) ** 2 - (poisson.sf(np.floor(line), market[:, use]) - y) ** 2
    return sums, np.broadcast_to(mask.sum(axis=1).astype(float), shape).copy()


# ----------------------------------------------------------------------------- 1. tamaño de la prueba

def p_values(sums: np.ndarray, counts: np.ndarray, n_boot: int, seed: int) -> Dict[str, np.ndarray]:
    """p unilateral de «el modelo no es mejor», por réplica, con cada variante. El percentil y la elegida salen del
    remuestreo de `core.validation.resample`; el bootstrap-t necesita el error de cada remuestreo y lleva sus pesos."""
    groups = sums.shape[1]
    diff = sums.sum(axis=1) / counts.sum(axis=1)
    draws = V.resample(sums.T, counts.T, n_boot=n_boot, seed=seed)                     # (remuestreos, réplicas)
    se = draws.std(axis=0) * np.sqrt(groups / (groups - 1.0))
    out = {"percentil": (1 + (draws >= 0).sum(axis=0)) / (n_boot + 1.0), CHOSEN: V.p_not_better(diff, se, groups)}
    w = np.random.default_rng(seed + 1).multinomial(groups, np.full(groups, 1.0 / groups), size=n_boot).astype(float)
    den = w @ counts.T
    star = (w @ sums.T) / den
    var = groups / (groups - 1.0) * (w @ (sums ** 2).T - 2 * star * (w @ (sums * counts).T) + star ** 2 * (w @ (counts ** 2).T)) / den ** 2
    own = np.sqrt(groups / (groups - 1.0) * ((sums - diff[:, None] * counts) ** 2).sum(axis=1)) / counts.sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        out["bootstrap-t"] = (1 + ((star - diff) / np.sqrt(np.maximum(var, 0)) <= diff / own).sum(axis=0)) / (n_boot + 1.0)
    return {v: out[v] for v in VARIANTS}


def size_study(replications: int = 20_000, n_boot: int = 2000, matches: Sequence[int] = (30, 60, 150, 300),
               patterns: Sequence[str] = PATTERNS, nulls: Sequence[str] = NULLS, seed: int = V.SEED) -> pd.DataFrame:
    """Parte de las veces que cada variante da por bueno, al 5 %, 1 % y 0,5 %, un modelo que no es mejor que el mercado.
    Una prueba honrada se queda en el nivel nominal o por debajo."""
    out = []
    for null in nulls:
        for pattern in patterns:
            for groups in matches:
                rng = np.random.default_rng([seed, groups, PATTERNS.index(pattern), NULLS.index(null)])
                found: Dict[str, list] = {v: [] for v in VARIANTS}
                for chunk in range(10):                                    # diez tandas, cada una con otros remuestreos
                    sums, counts = simulate(groups, pattern, null, rng, max(1, replications // 10))
                    for v, p in p_values(sums, counts, n_boot, seed + 10 * chunk).items():
                        found[v].append(p)
                for v in VARIANTS:
                    p = np.concatenate(found[v])
                    out.append(dict(null=null, pattern=pattern, matches=groups, variant=v, **{k: float((p <= a).mean())
                                                                                              for k, a in zip(("at_5", "at_1", "at_05"), ALPHAS)}))
    return pd.DataFrame(out)


# ----------------------------------------------------------------------------- 2. correcciones entre familias

def corrections_study(replications: int = 2000, seed: int = V.SEED, families: Sequence[tuple] = FAMILIES,
                      scenarios: Optional[dict] = None) -> pd.DataFrame:
    """Por escenario y regla: `any_false` = parte de las veces que alguna familia SIN ventaja recibe la etiqueta,
    `false_mean` = cuántas de media, `power` = parte de las familias con ventaja real que la reciben. Las familias de un
    deporte comparten partidos, así que sus diferencias se mueven en parte juntas."""
    scenarios = SCENARIOS if scenarios is None else scenarios
    sports = [f[0] for f in families]
    matches, sd = np.array([f[1] for f in families]), np.array([f[2] for f in families])
    base = {"sport": sports, "family": [f"f{i}" for i in range(len(families))], "matches": matches,
            "n": np.maximum(V.MIN_SELECTIONS, 3 * matches), "brier_market": np.full(len(families), 0.25)}
    out = []
    for name, edges in scenarios.items():
        edge, rng = np.asarray(edges, float), np.random.default_rng([seed, len(out)])
        hits = {r: np.zeros((replications, len(families)), bool) for r in RULES}
        for i in range(replications):
            common = {s: rng.normal(size=int(matches.max())) for s in set(sports)}
            diff, se = np.empty(len(families)), np.empty(len(families))
            for j, (s, g, _) in enumerate(families):
                d = -edge[j] + sd[j] * (np.sqrt(SHARED) * common[s][:g] + np.sqrt(1 - SHARED) * rng.normal(size=g))
                diff[j], se[j] = d.mean(), d.std(ddof=1) / np.sqrt(g)
            t = V.family_tests(pd.DataFrame({**base, "brier_diff": diff, "brier_model": 0.25 + diff, "brier_se": se,
                                             "p_brier": V.p_not_better(diff, se, matches)}))
            hits[OLD][i], hits["prueba sin corregir"][i] = t["today"], t["today"] & (t["p_brier"] <= V.ALPHA)
            hits["Holm"][i], hits["Benjamini-Hochberg"][i], hits["contracción"][i] = t["passes"], t["passes_bh"], t["passes_shrink"]
        real = edge > 0
        for r in RULES:
            out.append(dict(scenario=name, rule=r, any_false=float(hits[r][:, ~real].any(axis=1).mean()),
                            false_mean=float(hits[r][:, ~real].sum(axis=1).mean()),
                            power=float(hits[r][:, real].mean()) if real.any() else np.nan))
    return pd.DataFrame(out)


# ----------------------------------------------------------------------------- 3. mirar cada día

def looks_study(replications: int = 10_000, start: int = 67, max_matches: int = 400, seed: int = V.SEED,
                examined: int = 6) -> pd.DataFrame:
    """Una familia SIN ventaja a la que se le repite la prueba cada vez que llega un partido, desde `start` hasta
    `max_matches`. `once` = parte de las veces que tiene la etiqueta en una sola mirada (la última); `share` = parte de los
    días que la tiene; `ever` = parte de las veces que la tuvo algún día."""
    rng = np.random.default_rng([seed, 3])
    x = rng.normal(size=(replications, max_matches))
    g = np.arange(1, max_matches + 1.0)
    mean = np.cumsum(x, axis=1) / g
    var = (np.cumsum(x ** 2, axis=1) - g * mean ** 2)[:, start - 1:] / (g[start - 1:] - 1.0)
    mean, g = mean[:, start - 1:], g[start - 1:]
    p = V.p_not_better(mean, np.sqrt(var / g), g)
    rules = {OLD: mean <= 0, "prueba al 5 %": p <= 0.05, f"prueba al {5 / examined:.2g} % ({examined} familias)": p <= 0.05 / examined,
             "prueba al 0.5 %": p <= 0.005}
    return pd.DataFrame([dict(rule=name, once=float(label[:, -1].mean()), share=float(label.mean()), ever=float(label.any(axis=1).mean()))
                         for name, label in rules.items()])


# ----------------------------------------------------------------------------- texto

def _pct(x, digits: int = 1) -> str:
    return "—" if pd.isna(x) else f"{100 * x:.{digits}f} %"


def _md(head: Sequence[str], rows: Sequence[Sequence]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Estudios con datos inventados que sostienen la validación por familia.")
    parser.add_argument("studies", nargs="*", default=["size", "corrections", "looks"])
    parser.add_argument("--replications", type=int, help="réplicas (por defecto: 20000 en size, 2000 en corrections, 10000 en looks)")
    parser.add_argument("--boot", type=int, default=2000, help="remuestreos por réplica en size")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    extra = {} if args.replications is None else {"replications": args.replications}
    if "size" in args.studies:
        t = size_study(n_boot=args.boot, **extra)
        print("## Tamaño de la prueba: veces que da por bueno un modelo que no es mejor que el mercado\n")
        wide = t.pivot_table(index=["null", "pattern", "matches"], columns="variant", values=["at_5", "at_05"], sort=False)
        print(_md(["Situación", "Filas por partido", "Partidos"] + [f"{v}, al {a}" for a in ("5 %", "0,5 %") for v in VARIANTS],
                  [list(k) + [_pct(r[(c, v)], 2) for c in ("at_5", "at_05") for v in VARIANTS] for k, r in wide.iterrows()]))
        worst = t.groupby(["matches", "variant"], sort=False)[["at_5", "at_1", "at_05"]].max().reset_index()
        print("Peor caso por número de partidos:\n")
        print(_md(["Partidos", "Variante", "Al 5 %", "Al 1 %", "Al 0,5 %"],
                  [[r["matches"], r["variant"], _pct(r["at_5"], 2), _pct(r["at_1"], 2), _pct(r["at_05"], 2)] for _, r in worst.iterrows()]))
    if "corrections" in args.studies:
        t = corrections_study(**extra)
        print("## Correcciones entre familias (8 familias del tamaño de las de hoy)\n")
        print(_md(["Escenario", "Regla", "Alguna etiqueta falsa", "Etiquetas falsas de media", "Ventajas reales encontradas"],
                  [[r["scenario"], r["rule"], _pct(r["any_false"]), f"{r['false_mean']:.2f}", _pct(r["power"])] for _, r in t.iterrows()]))
    if "looks" in args.studies:
        t = looks_study(**extra)
        print("## Una familia sin ventaja, mirada cada vez que llega un partido (del partido 67 al 400)\n")
        print(_md(["Regla", "Con etiqueta en una sola mirada", "Parte de los días con etiqueta", "Con etiqueta algún día"],
                  [[r["rule"], _pct(r["once"]), _pct(r["share"]), _pct(r["ever"])] for _, r in t.iterrows()]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
