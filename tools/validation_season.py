# tools/validation_season.py
"""Una temporada de revisiones: cuánto riesgo y cuánta potencia tiene la regla conectada (`core.validation.gate`).

La regla mira cada familia el día 1 de cada mes. Aquí se repite ese año miles de veces para contar:

  risk     familias INVENTADAS sin ventaja (ningún dato real): ¿cuántas veces alguna recibe la etiqueta en algún mes?
           Dos situaciones: el modelo no añade nada al mercado, y la frontera (la mezcla vale exactamente lo mismo que
           el mercado, que es donde más fácil resulta equivocarse). El peso w se va calculando como lo hace la app.
  lines    familias inventadas cuyas «selecciones» son varias líneas vecinas del mismo partido (casi la misma apuesta):
           ¿las hace pasar eso sin tener ventaja?
  real     las filas REALES de la evidencia, con el signo de la diferencia de cada partido echado a suertes (así ninguna
           familia tiene ventaja, pero los tamaños y las rarezas son los de verdad): con su calendario y alargadas a un año.
  now      a cada familia real, con la muestra que tiene HOY, se le planta una ventaja (el modelo solo mejor que el
           mercado en `--edge` de Brier): ¿cuántas veces pasaría una revisión hecha con lo guardado?
  power    lo mismo a lo largo de un año al ritmo de partidos que lleva cada familia: cuántas veces gana la etiqueta
           y cuánto tarda.

Las piezas del veredicto son las de la app: `core.validation.resample`, `p_not_better` y el reparto de `look_verdict`
(las pruebas comprueban que el camino rápido de aquí da lo mismo). Todo con semillas fijas.

Uso: python -m tools.validation_season [risk] [lines] [real] [now] [power] [--replications N] [--boot 2000] [--evidence archivo.csv]
     [--edge 0.010]. Sin argumentos corre los cinco (unos 12 minutos). `--evidence`: sumas por partido como las de
     `core.mixing.daily_sums`; por defecto, `config/w_evidence.csv`.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import mixing  # noqa: E402
from core import validation as V  # noqa: E402

MONTHS, DAYS = 12, 30                    # un año de revisiones; cada mes, 30 días de partidos
NONE, BOUNDARY, EDGE = "el modelo no añade nada", "frontera: la mezcla vale lo mismo que el mercado", "ventaja real"
MARKET_NOISE = 0.03                      # error propio del mercado, en probabilidad (lo que ni el modelo ni él saben)
WIDE, NEAR = 0.9, 0.12                   # separación (en logit) entre las líneas de un partido: alejadas, o vecinas (unos 3 puntos)
# nombre, partidos al mes, líneas por partido, separación: ¿hacen pasar a una familia sin ventaja las líneas casi repetidas?
LINE_CASES = (("1 línea por partido, 200 partidos al mes", 200, 1, WIDE),
              ("3 líneas vecinas por partido, 67 partidos al mes", 67, 3, NEAR),
              ("3 líneas vecinas por partido, 97 partidos al mes (como NBA en diciembre)", 97, 3, NEAR),
              ("7 líneas vecinas por partido, 30 partidos al mes (lo mínimo que admiten los suelos)", 30, 7, NEAR))
# deporte, familia, partidos al mes, selecciones por partido, (modelo − mercado)² medio por selección: medidos el
# 23/12/2026 en la prueba histórica contra bwin (los tres primeros de fútbol-nuevos y los de NBA/NHL, en 2 a 7 semanas)
FAMILIES = (("football", "ganador", 50, 3, 0.0077), ("football", "total", 50, 4, 0.0043), ("football", "ambos marcan", 70, 2, 0.0044),
            ("football", "corners", 70, 1, 0.0072), ("football", "hándicap", 68, 1, 0.0173),
            ("nba", "ganador", 182, 1, 0.0113), ("nba", "hándicap", 197, 3, 0.0118), ("nba", "total", 195, 2, 0.0083),
            ("nhl", "ganador", 199, 1, 0.0034), ("nhl", "hándicap", 230, 3, 0.0069), ("nhl", "total", 224, 2, 0.0044))
SCHEMES = {"la regla: día 1 de cada mes, 5 %/12 por revisión y un tercio por deporte": dict(looks=MONTHS, sports=len(V.SPORTS), every=1),
           "cada 3 meses, 5 %/4 por revisión y un tercio por deporte": dict(looks=4, sports=len(V.SPORTS), every=3),
           "sin repartir: 5 % en cada revisión mensual y en cada deporte": dict(looks=1, sports=1, every=1)}


# ----------------------------------------------------------------------------- piezas comunes

def calendar(pace: float, months: int = MONTHS) -> Tuple[np.ndarray, np.ndarray]:
    """(día de cada partido, partidos jugados antes de cada revisión) con `pace` partidos al mes repartidos por igual."""
    days = np.arange(months * DAYS + 1)
    played = np.floor(days * pace / DAYS).astype(int)                 # partidos jugados antes de cada día
    return np.repeat(days[:-1], np.diff(played)), played[DAYS::DAYS]


def look_p(d: np.ndarray, n: np.ndarray, n_boot: int, seed: int) -> np.ndarray:
    """p de «la mezcla no es mejor que el mercado» en cada réplica, con los partidos que se le dan. `d` (réplicas,
    partidos): mezcla − mercado sumado por partido; `n`: selecciones por partido (un vector si son las mismas en
    todas las réplicas, o con la forma de `d`). NaN por debajo de los suelos. Es la cuenta de `core.validation.gate`:
    remuestreo de partidos, error típico con su ajuste y t de Student."""
    groups, counts = d.shape[1], np.asarray(n, float)
    total = counts.sum(axis=-1)
    if groups < V.MIN_MATCHES:
        return np.full(len(d), np.nan)
    draws = V.resample(d.T, counts[:, None] if counts.ndim == 1 else counts.T, n_boot=n_boot, seed=seed)
    p = V.p_not_better(d.sum(axis=1) / total, draws.std(axis=0) * np.sqrt(groups / (groups - 1.0)), groups)
    return np.where(total >= V.MIN_SELECTIONS, p, np.nan)


def holm_labels(p: np.ndarray, level: float) -> np.ndarray:
    """`core.validation.look_verdict` para muchas revisiones a la vez: Holm sobre el último eje, al nivel `level`."""
    q = np.where(np.isnan(p), np.inf, p)
    order = np.argsort(q, axis=-1, kind="stable")
    ranked = np.take_along_axis(q, order, axis=-1)
    left = np.isfinite(q).sum(axis=-1, keepdims=True) - np.arange(q.shape[-1])          # familias que quedan por juzgar
    passed = np.logical_and.accumulate(ranked * np.maximum(left, 1) <= level, axis=-1)
    out = np.zeros(q.shape, bool)
    np.put_along_axis(out, order, passed, axis=-1)
    return out


def season_labels(p: np.ndarray, better: np.ndarray, sports: Sequence[str], alpha: float = V.ALPHA, looks: int = V.LOOKS,
                  split: int = len(V.SPORTS), every: int = 1) -> np.ndarray:
    """(réplicas, revisiones, familias): quién lleva la etiqueta tras cada revisión. `p` y `better` (mezcla
    estrictamente mejor), con esa forma; Holm dentro de cada deporte al nivel `alpha` / (`looks` × `split`). Con
    `every` = 3 solo se revisa cada tres meses y el veredicto se mantiene entre revisiones."""
    out, sports = np.zeros(p.shape, bool), np.asarray(sports)
    for s in dict.fromkeys(sports.tolist()):
        own = sports == s
        out[..., own] = holm_labels(p[..., own], alpha / (looks * split)) & better[..., own]
    if every > 1:
        last = np.zeros(p.shape[0:1] + p.shape[2:], bool)
        for k in range(p.shape[1]):
            last = out[:, k] if (k + 1) % every == 0 else last
            out[:, k] = last
    return out


# ----------------------------------------------------------------------------- 1. familias inventadas

def _shape(rows: int, width: float = WIDE) -> Tuple[np.ndarray, float]:
    """Desplazamiento (en logit) de cada selección de un partido y el factor que lleva (modelo − mercado)² a su media."""
    shifts = np.linspace(-width, width, rows) if rows > 1 else np.zeros(1)
    f = 1.0 / (1.0 + np.exp(-(np.log(np.linspace(0.25, 0.75, 2001) / (1 - np.linspace(0.25, 0.75, 2001)))[:, None] + shifts)))
    return shifts, float(((4 * f * (1 - f)) ** 2).mean())


def simulate_family(pace: float, rows: int, x2: float, scenario: str, rng: np.random.Generator, replications: int,
                    months: int = MONTHS, edge: float = 0.010, width: float = WIDE) -> dict:
    """Un año de una familia inventada, día a día. Cada partido trae `rows` selecciones que se mueven juntas (un solo
    resultado de fondo; `width` = lo separadas que están sus líneas: con `NEAR` son casi la misma apuesta): el mercado
    dice f, el modelo f + x, la verdad es f + w*·x + u (u: lo que no sabe nadie) y el resultado sale de esa verdad. w* es cuánto del desvío del modelo es cierto: 0 = el modelo no añade nada; la mitad
    del peso que la app usa ese día = frontera (la mezcla vale lo mismo que el mercado); (1 + edge / x2) / 2 = el modelo
    solo gana al mercado por `edge` de Brier. El peso de cada día es el de la app (`core.mixing.fitted_w`) con lo
    anterior. Devuelve `d` (réplicas, partidos: mezcla − mercado), `n` (selecciones por partido), `upto` (partidos
    antes de cada revisión), `w` (peso medio del último día) y `alone` (Brier modelo − mercado conseguido)."""
    day, upto = calendar(pace, months)
    shifts, factor = _shape(rows, width)
    spread, r = np.sqrt(x2 / factor), replications
    known = np.zeros((4, r))                                           # n, partidos, sxy, sxx antes de hoy
    d, alone, w = np.empty((r, len(day))), np.zeros(r), np.full(r, mixing.DEFAULT_W)
    for t in np.unique(day):
        cols = np.flatnonzero(day == t)
        w = mixing.fitted_w(*known)
        star = {NONE: np.zeros(r), BOUNDARY: w / 2.0}.get(scenario, np.full(r, (1.0 + edge / x2) / 2.0))
        base = rng.uniform(0.25, 0.75, (r, len(cols), 1))
        f = 1.0 / (1.0 + np.exp(-(np.log(base / (1.0 - base)) + shifts)))
        scale = 4.0 * f * (1.0 - f)
        x = spread * rng.normal(size=(r, len(cols), 1)) * scale
        truth = np.clip(f + star[:, None, None] * x + MARKET_NOISE * rng.normal(size=(r, len(cols), 1)) * scale, 0.01, 0.99)
        y = rng.uniform(size=(r, len(cols), 1)) < truth
        sxy, sxx = (x * (y - f)).sum(axis=2), (x * x).sum(axis=2)
        d[:, cols] = w[:, None] ** 2 * sxx - 2.0 * w[:, None] * sxy
        alone += (sxx - 2.0 * sxy).sum(axis=1)
        known += np.array([np.full(r, rows * len(cols)), np.full(r, len(cols)), sxy.sum(axis=1), sxx.sum(axis=1)])
    return dict(d=d, n=np.full(len(day), float(rows)), upto=upto, w=float(w.mean()), alone=float(alone.mean() / (rows * len(day))))


def season_p(d: np.ndarray, n: np.ndarray, upto: Sequence[int], n_boot: int, seed: int) -> Tuple[np.ndarray, np.ndarray]:
    """(réplicas, revisiones): p y «mezcla estrictamente mejor» de una familia en cada revisión."""
    counts = np.asarray(n, float)
    p = np.stack([look_p(d[:, :g], counts[..., :g], n_boot, seed) for g in upto], axis=1)
    better = np.stack([d[:, :g].sum(axis=1) < 0 for g in upto], axis=1)
    return p, better


def risk_study(replications: int = 4000, n_boot: int = 2000, families: Sequence[tuple] = FAMILIES, scenarios: Sequence[str] = (NONE, BOUNDARY),
               schemes: Optional[dict] = None, months: int = MONTHS, seed: int = V.SEED) -> pd.DataFrame:
    """Por situación y esquema: `ever` = parte de los años en que ALGUNA familia sin ventaja lleva la etiqueta algún mes;
    `worst_family` = la familia que más veces la lleva; `months` = meses con etiqueta, de media, por familia y año;
    `mean_diff` = diferencia media conseguida (0 en la frontera, positiva si el modelo no añade nada)."""
    schemes = SCHEMES if schemes is None else schemes
    out = []
    for scenario in scenarios:
        p, better, diff = [], [], []
        for j, (_, _, per_month, rows, x2) in enumerate(families):
            rng = np.random.default_rng([seed, 4, (NONE, BOUNDARY, EDGE).index(scenario), j])
            sim = simulate_family(per_month, rows, x2, scenario, rng, replications, months)
            one = season_p(sim["d"], sim["n"], sim["upto"], n_boot, seed + j)
            p.append(one[0]), better.append(one[1]), diff.append(sim["d"].sum() / (sim["n"].sum() * replications))
        p, better = np.stack(p, axis=2), np.stack(better, axis=2)
        for name, k in schemes.items():
            label = season_labels(p, better, [f[0] for f in families], looks=k["looks"], split=k["sports"], every=k["every"])
            ever = label.any(axis=1)
            out.append(dict(scenario=scenario, scheme=name, ever=float(ever.any(axis=1).mean()), worst_family=float(ever.mean(axis=0).max()),
                            months=float(label.sum(axis=1).mean()), mean_diff=float(np.mean(diff)), replications=replications))
    return pd.DataFrame(out)


def lines_study(replications: int = 40000, year_replications: int = 8000, n_boot: int = 2000, x2: float = 0.0083,
                cases: Sequence[tuple] = LINE_CASES, seed: int = V.SEED, chunk: int = 4000) -> pd.DataFrame:
    """Líneas casi repetidas del mismo partido: ¿hacen pasar a una familia que no es mejor que el mercado? Cada caso es
    una familia inventada en la frontera (la mezcla vale lo mismo que el mercado), sola en su deporte (el listón más
    bajo posible). `first` = parte de las veces con etiqueta en la primera revisión, la que la examina con menos
    partidos (`games_first`); lo que la regla admite ahí es `level`. `year` = con etiqueta en algún mes de un año; lo
    que puede gastar el deporte entero es `budget`."""
    level, out = V.ALPHA / (V.LOOKS * len(V.SPORTS)), []
    for i, (name, per_month, rows, width) in enumerate(cases):
        hits = {1: [0, 0], MONTHS: [0, 0]}                                # meses simulados: [etiquetas, réplicas]
        for months, total in ((1, replications), (MONTHS, year_replications)):
            for start in range(0, total, chunk):
                r = min(chunk, total - start)
                sim = simulate_family(per_month, rows, x2, BOUNDARY, np.random.default_rng([seed, 8, i, months, start]), r, months, width=width)
                p, better = season_p(sim["d"], sim["n"], sim["upto"], n_boot, seed + i)
                label = (np.nan_to_num(p, nan=np.inf) <= level) & better
                hits[months][0] += int(label.any(axis=1).sum())
                hits[months][1] += r
        out.append(dict(case=name, games_first=int(calendar(per_month, 1)[1][0]), selections_first=int(calendar(per_month, 1)[1][0] * rows),
                        first=hits[1][0] / hits[1][1], level=level, year=hits[MONTHS][0] / hits[MONTHS][1], budget=V.ALPHA / len(V.SPORTS),
                        replications=hits[1][1], year_replications=hits[MONTHS][1]))
    return pd.DataFrame(out)


# ----------------------------------------------------------------------------- 2. filas reales con el signo al azar

def real_matches(evidence: pd.DataFrame) -> Dict[tuple, pd.DataFrame]:
    """{(deporte, familia): una fila por partido, en orden de fecha, con day, n, sxy, sxx y d} a partir de la evidencia
    (`core.mixing.SUM_COLUMNS`). `d` = mezcla − mercado con el peso que la app tenía ese día (`core.validation.mixture_sums`)."""
    mix = V.mixture_sums(evidence)
    ident = evidence["match_id"].astype(object).where(evidence["match_id"].notna(), "día " + evidence["day"].astype(str))
    raw = evidence.assign(match_id=ident).groupby(["sport", "family", "match_id"], sort=False)[["sxy", "sxx"]].sum().reset_index()
    t = mix.merge(raw, on=["sport", "family", "match_id"]).sort_values(["sport", "family", "day"], kind="stable")
    return {key: g.rename(columns={"diff": "d"})[["day", "n", "sxy", "sxx", "d"]].reset_index(drop=True) for key, g in t.groupby(["sport", "family"], sort=True)}


def pace(g: pd.DataFrame) -> Tuple[float, float]:
    """(partidos al mes, selecciones por partido) que lleva una familia real. Si su evidencia va por día (sin partido),
    son días con partidos al mes y selecciones por día."""
    days = (pd.Timestamp(g["day"].max()) - pd.Timestamp(g["day"].min())).days + 1
    return len(g) / (max(days, 7) / 30.44), float(g["n"].sum() / len(g))


def _month_starts(days: pd.Series) -> list:
    first = pd.Timestamp(days.min()).to_period("M") + 1
    last = pd.Timestamp(days.max()).to_period("M") + 1
    return [str(p.start_time.date()) for p in pd.period_range(first, last, freq="M")]


def real_study(evidence: pd.DataFrame, replications: int = 4000, n_boot: int = 2000, months: int = MONTHS, seed: int = V.SEED) -> pd.DataFrame:
    """Las familias reales sin ventaja a la fuerza: el signo de la diferencia de cada partido se echa a suertes.
    `calendario real`: las revisiones que de verdad ha habido (día 1 de cada mes desde el primer dato). `un año`: cada
    familia sigue jugando 12 meses al ritmo que lleva, sacando sus partidos de los reales con reemplazo. `ever`, como
    en `risk_study`, con la regla y sin repartir el riesgo."""
    fams = real_matches(evidence)
    keys, out = list(fams), []
    all_days = pd.concat([g["day"] for g in fams.values()])
    checks = _month_starts(all_days)
    for mode in ("calendario real", "un año al ritmo de hoy"):
        p, better = [], []
        for j, key in enumerate(keys):
            g, rng = fams[key], np.random.default_rng([seed, 5, j, int(mode == "calendario real")])
            d, n = g["d"].to_numpy(float), g["n"].to_numpy(float)
            if mode == "calendario real":
                upto = [int((g["day"] < c).sum()) for c in checks]
                pick = np.broadcast_to(np.arange(len(g)), (replications, len(g)))
            else:
                _, upto = calendar(pace(g)[0], months)
                pick = rng.integers(0, len(g), (replications, int(upto[-1])))
            signs = rng.choice([-1.0, 1.0], pick.shape)
            one = season_p(signs * d[pick], n[pick], upto, n_boot, seed + j)
            p.append(one[0]), better.append(one[1])
        p, better = np.stack(p, axis=2), np.stack(better, axis=2)
        for name, k in SCHEMES.items():
            if k["every"] > 1:
                continue
            label = season_labels(p, better, [key[0] for key in keys], looks=k["looks"], split=k["sports"])
            ever = label.any(axis=1)
            out.append(dict(mode=mode, scheme=name, looks=p.shape[1], examined=int((~np.isnan(p[0, -1])).sum()), ever=float(ever.any(axis=1).mean()),
                            worst_family=float(ever.mean(axis=0).max()), replications=replications))
    return pd.DataFrame(out)


# ----------------------------------------------------------------------------- 3. potencia

def examined_by_look(paces: Dict[tuple, Tuple[float, float]], months: int = MONTHS) -> Dict[str, np.ndarray]:
    """{deporte: cuántas de sus familias han llegado a los suelos en cada revisión}, con (partidos al mes, selecciones
    por partido) de cada familia."""
    out: Dict[str, np.ndarray] = {}
    for (sport, _), (pace, rows) in paces.items():
        upto = calendar(pace, months)[1]
        out[sport] = out.get(sport, np.zeros(months, int)) + ((upto >= V.MIN_MATCHES) & (upto * rows >= V.MIN_SELECTIONS))
    return out


def _target(g: pd.DataFrame, edge: float, measured: bool) -> Tuple[float, float]:
    """(w* que hoy se le mide a la familia, w* que se le planta): el medido si `measured`; si no, el que hace al
    modelo solo mejor que el mercado en `edge` de Brier."""
    seen = float(g["sxy"].sum() / g["sxx"].sum())
    return seen, seen if measured else (1.0 + edge * float(g["n"].sum()) / float(g["sxx"].sum())) / 2.0


def _planted(g: pd.DataFrame, seen: float, star: float, day: np.ndarray, replications: int, rng: np.random.Generator) -> tuple:
    """Partidos de la familia sacados con reemplazo y puestos en los días `day` (uno por partido, en orden), con la
    ventaja plantada (su acierto pasa de `seen` a `star`). El peso de cada día es el de la app con lo anterior.
    Devuelve (mezcla − mercado por partido, selecciones por partido, peso de cada partido), cada uno (réplicas, partidos)."""
    n, sxy, sxx = (g[c].to_numpy(float) for c in ("n", "sxy", "sxx"))
    pick = rng.integers(0, len(g), (replications, len(day)))
    n_s, sxx_s = n[pick], sxx[pick]
    sxy_s = sxy[pick] + (star - seen) * sxx_s
    start = np.searchsorted(day, day)                                                 # primer partido del mismo día
    before = lambda a: np.concatenate([np.zeros((replications, 1)), np.cumsum(a, axis=1)], axis=1)[:, start]  # noqa: E731
    w = mixing.fitted_w(before(n_s), before(np.ones_like(n_s)), before(sxy_s), before(sxx_s))
    return w ** 2 * sxx_s - 2.0 * w * sxy_s, n_s, w


def power_now(evidence: pd.DataFrame, edge: float = 0.010, replications: int = 2000, n_boot: int = 2000, measured: bool = False,
              seed: int = V.SEED) -> pd.DataFrame:
    """Con la muestra de HOY: cada familia real con sus mismos partidos (sacados con reemplazo, en sus mismos días) y la
    ventaja plantada. `power` = parte de las veces en que pasaría una revisión hecha con todo lo guardado; `examined` =
    llega a los suelos (si no, no hay prueba y no puede pasar). Listón: el nivel del deporte entre las familias del
    deporte que hoy llegan a los suelos (`counted`)."""
    fams = real_matches(evidence)
    floors = {key: bool(g["n"].sum() >= V.MIN_SELECTIONS and len(g) >= V.MIN_MATCHES) for key, g in fams.items()}
    out = []
    for j, (key, g) in enumerate(fams.items()):
        seen, star = _target(g, edge, measured)
        if measured and seen <= 0:
            continue
        counted, power = sum(ok for k, ok in floors.items() if k[0] == key[0]), 0.0
        if floors[key]:
            d, n_s, _ = _planted(g, seen, star, pd.factorize(g["day"], sort=True)[0], replications, np.random.default_rng([seed, 7, j]))
            p = look_p(d, n_s, n_boot, seed + j)
            power = float(((np.nan_to_num(p, nan=np.inf) <= V.ALPHA / (V.LOOKS * len(V.SPORTS)) / counted) & (d.sum(axis=1) < 0)).mean())
        out.append(dict(sport=key[0], family=key[1], matches=len(g), n=int(g["n"].sum()), examined=floors[key], counted=counted, w_star=star,
                        edge_alone=float((2 * star - 1) * g["sxx"].sum() / g["n"].sum()), power=power, replications=replications))
    return pd.DataFrame(out)


def power_study(evidence: pd.DataFrame, edge: float = 0.010, replications: int = 2000, n_boot: int = 2000, months: int = MONTHS,
                extra: int = 0, measured: bool = False, seed: int = V.SEED) -> pd.DataFrame:
    """Por familia real: se le planta la ventaja (el modelo solo mejor que el mercado en `edge` de Brier; con
    `measured`, la que hoy se le mide, si es positiva) y juega un año a su ritmo, sacando sus partidos de los reales con
    reemplazo; el peso se va calculando como en la app. Las demás familias de su deporte no tienen ventaja: su listón es
    el nivel del deporte entre las familias que han llegado a los suelos (más `extra`, familias que cuentan sin poder
    llevar etiqueta, como las de jugadores): el primer escalón de Holm, el más exigente. `at_3`, `at_6`, `at_12`: parte
    de los años con etiqueta tras la revisión de ese mes; `ever`: en alguna; `first`: mes típico de la primera etiqueta;
    `w_star`: parte del desvío del modelo que hace falta que sea cierta; `edge_mix_end`: lo que la mezcla le saca al
    mercado en el último mes."""
    fams = real_matches(evidence)
    paces = {key: pace(g) for key, g in fams.items()}
    counted, out = examined_by_look(paces, months), []
    for j, (key, g) in enumerate(fams.items()):
        (seen, star), n, sxx = _target(g, edge, measured), g["n"].to_numpy(float), g["sxx"].to_numpy(float)
        if measured and seen <= 0:                                                    # hoy el desvío del modelo no acierta: nada que encontrar
            continue
        day, upto = calendar(paces[key][0], months)
        d, n_s, w = _planted(g, seen, star, day, replications, np.random.default_rng([seed, 6, j]))
        p, better = season_p(d, n_s, upto, n_boot, seed + j)
        bar = (V.ALPHA / (V.LOOKS * len(V.SPORTS))) / np.maximum(counted[key[0]] + extra, 1)
        label = (np.nan_to_num(p, nan=np.inf) <= bar) & better
        first = np.where(label.any(axis=1), label.argmax(axis=1) + 1, np.nan)
        out.append(dict(sport=key[0], family=key[1], matches_month=paces[key][0], w_star=star, edge_alone=float((2 * star - 1) * sxx.sum() / n.sum()),
                        edge_mix_end=float(-(d[:, -int(paces[key][0]):].sum() / n_s[:, -int(paces[key][0]):].sum())), w_end=float(w[:, -1].mean()),
                        counted_end=int(counted[key[0]][-1] + extra), at_3=float(label[:, 2].mean()), at_6=float(label[:, 5].mean()),
                        at_12=float(label[:, -1].mean()), ever=float(label.any(axis=1).mean()),
                        first=float(np.nanmedian(first)) if label.any() else np.nan, replications=replications))
    return pd.DataFrame(out)


# ----------------------------------------------------------------------------- texto

SPORT_LABELS = {"football": "Fútbol", "nba": "NBA", "nhl": "NHL"}


def _pct(x, digits: int = 1) -> str:
    return "—" if pd.isna(x) else f"{100 * x:.{digits}f} %"


def _num(x, digits: int = 4, sign: bool = False) -> str:
    return "—" if pd.isna(x) else f"{x:{'+' if sign else ''}.{digits}f}".replace("-", "−")


def _names(r) -> list:
    return [SPORT_LABELS.get(r["sport"], r["sport"]), mixing.LABELS.get(r["family"], r["family"])]


def _md(head: Sequence[str], rows: Sequence[Sequence]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]) + "\n"


def _power_rows(t: pd.DataFrame) -> list:
    return [_names(r) + [f"{r['matches_month']:.0f}", _num(r["w_star"], 2), _num(r["edge_alone"]), _num(r["edge_mix_end"]), _num(r["w_end"], 2),
                         r["counted_end"], _pct(r["at_3"]), _pct(r["at_6"]), _pct(r["at_12"]), _pct(r["ever"]),
                         "—" if pd.isna(r["first"]) else f"{r['first']:.0f}"] for _, r in t.iterrows()]


NOW_HEAD = ["Deporte", "Familia", "Partidos (o días) hoy", "Selecciones", "Llega a los suelos", "Familias que cuentan en su deporte",
            "Parte del desvío que debe ser cierta (w*)", "Ventaja del modelo solo", "Pasaría una revisión con lo de hoy"]


def _now_rows(t: pd.DataFrame) -> list:
    return [_names(r) + [r["matches"], r["n"], "sí" if r["examined"] else "no", r["counted"], _num(r["w_star"], 2), _num(r["edge_alone"]),
                         _pct(r["power"]) if r["examined"] else "no se examina"] for _, r in t.iterrows()]


POWER_HEAD = ["Deporte", "Familia", "Partidos (o días con partidos) al mes", "Parte del desvío que debe ser cierta (w*)", "Ventaja del modelo solo", "Ventaja de la mezcla al final",
              "Peso w al final", "Familias que cuentan en su deporte", "Con etiqueta al mes 3", "Al mes 6", "Al mes 12", "Algún mes", "Mes típico de la primera"]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Riesgo y potencia de la regla a lo largo de un año de revisiones.")
    parser.add_argument("studies", nargs="*", default=["risk", "lines", "real", "now", "power"])
    parser.add_argument("--replications", type=int, help="años simulados (por defecto 4000 en risk y real, 2000 en power)")
    parser.add_argument("--boot", type=int, default=2000, help="remuestreos por revisión")
    parser.add_argument("--evidence", help="sumas por partido (por defecto config/w_evidence.csv)")
    parser.add_argument("--edge", type=float, default=0.010, help="ventaja del modelo solo, en Brier, que se planta en power")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    reps = {} if args.replications is None else {"replications": args.replications}
    evidence = (pd.read_csv(args.evidence) if args.evidence else mixing.historical()).reindex(columns=mixing.SUM_COLUMNS)
    if "risk" in args.studies:                                   # cada situación se imprime en cuanto termina
        print(f"## Familias inventadas sin ventaja, un año de revisiones ({len(FAMILIES)} familias en tres deportes)\n", flush=True)
        for scenario in (NONE, BOUNDARY):
            t = risk_study(n_boot=args.boot, scenarios=(scenario,), **reps)
            print(_md(["Situación", "Esquema", "Años simulados", "Alguna familia con etiqueta algún mes", "La familia que más",
                       "Meses con etiqueta por familia y año", "Diferencia media mezcla − mercado"],
                      [[r["scenario"], r["scheme"], r["replications"], _pct(r["ever"], 2), _pct(r["worst_family"], 2), f"{r['months']:.4f}",
                        _num(r["mean_diff"], 5, True)] for _, r in t.iterrows()]), flush=True)
    if "lines" in args.studies:
        t = lines_study(n_boot=args.boot, **({} if args.replications is None else {"replications": args.replications,
                                                                                   "year_replications": max(1, args.replications // 5)}))
        print("## Líneas casi repetidas del mismo partido: familia sin ventaja, sola en su deporte\n")
        print(_md(["Caso", "Partidos en la primera revisión", "Selecciones", "Con etiqueta en esa revisión", "Lo que admite la regla ahí",
                   "Con etiqueta algún mes del año", "Lo que puede gastar el deporte en un año", "Repeticiones (primera / año)"],
                  [[r["case"], r["games_first"], r["selections_first"], _pct(r["first"], 3), _pct(r["level"], 3), _pct(r["year"], 2), _pct(r["budget"], 2),
                    f"{r['replications']} / {r['year_replications']}"] for _, r in t.iterrows()]), flush=True)
    if "real" in args.studies:
        t = real_study(evidence, n_boot=args.boot, **reps)
        print(f"## Filas reales con el signo de cada partido al azar ({int(t['replications'].iloc[0])} repeticiones)\n")
        print(_md(["Calendario", "Esquema", "Revisiones", "Familias examinadas al final", "Alguna familia con etiqueta alguna vez", "La familia que más"],
                  [[r["mode"], r["scheme"], r["looks"], r["examined"], _pct(r["ever"], 2), _pct(r["worst_family"], 2)] for _, r in t.iterrows()]), flush=True)
    if "now" in args.studies:
        for title, kw in ((f"ventaja del modelo solo de {args.edge:.3f} de Brier", {}),
                          ("lo que hoy se le mide a cada familia (solo aquellas en las que el desvío del modelo acierta en algo: w* > 0)", dict(measured=True))):
            t = power_now(evidence, edge=args.edge, n_boot=args.boot, **reps, **kw)
            print(f"## Con la muestra de hoy: {title} ({int(t['replications'].iloc[0]) if len(t) else 0} repeticiones por familia)\n")
            print(_md(NOW_HEAD, _now_rows(t)), flush=True)
    if "power" in args.studies:
        for title, kw in ((f"ventaja del modelo solo de {args.edge:.3f} de Brier", {}),
                          ("la misma ventaja, con 2 familias más que cuentan en cada deporte (jugadores, total por equipo)", dict(extra=2)),
                          ("lo que hoy se le mide a cada familia (solo aquellas en las que el desvío del modelo acierta en algo: w* > 0)", dict(measured=True))):
            t = power_study(evidence, edge=args.edge, n_boot=args.boot, **reps, **kw)
            print(f"## Potencia por familia real: {title} ({int(t['replications'].iloc[0]) if len(t) else 0} años por familia)\n")
            print(_md(POWER_HEAD, _power_rows(t)), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
