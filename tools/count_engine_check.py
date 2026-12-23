# tools/count_engine_check.py
"""Motor de conteos (`analysis/count_engine.py`) contra el promedio ponderado, en partidos ya descargados.

Uso:  python tools/count_engine_check.py [--n 20] [--min-prior 8] [--limit 0] [--jobs 6]

Cada partido se analiza dos veces completo (con y sin motor), solo con partidos anteriores y sin llamar a la API. Imprime el
error Brier de las líneas de tiros, tiros a puerta y córners (equipo, total y quién tiene más; menos es mejor), con
intervalo 90 % por remuestreo de partidos, y los valores típicos que van en `config/sports/football.toml`.
"""
from __future__ import annotations

import argparse
import copy
import os
import sys
import warnings
from multiprocessing import Pool

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from scipy.stats import nbinom, poisson

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
warnings.filterwarnings("ignore")

from analysis import count_engine as ce  # noqa: E402

PERIODS = {"ft": "", "ht": "_ht", "2h": "_2h"}
SUPPORT = np.arange(60) + 0.5                  # P(más de 0.5), P(más de 1.5)…: se eligen las líneas al comparar
LINE_QUANTILES = (0.3, 0.5, 0.7)               # líneas cerca de lo habitual, como las de las casas
RESAMPLES = 4000


def _over(pmf: np.ndarray) -> list:
    return (1.0 - np.cumsum(pmf))[: len(SUPPORT)].tolist()


def match_rows(match_id: int, kind: str, with_engine, without, actual: dict) -> list:
    """Una fila por familia, período y bando: lo que pasó y la probabilidad de superar cada línea según los dos modelos."""
    out = []
    for period, suffix in PERIODS.items():
        for family, col in ce.FAMILIES.items():
            new, old = (r.aux["counts"][period].get(family) for r in (with_engine, without))
            if not new or not old or new["source"] != "regresión":
                continue
            home, away = (pd.to_numeric(actual.get(f"{col}{suffix}_{side}"), errors="coerce") for side in ("for", "against"))
            more = None if pd.isna(home) or pd.isna(away) else "1" if home > away else "2" if home < away else "X"
            for scope, y in (("home", home), ("away", away), ("total", home + away)):
                if pd.notna(y):
                    out.append(dict(match_id=match_id, kind=kind, period=period, family=family, scope=scope, y=float(y),
                                    mean=float(new[scope]["mean"]), engine=_over(new[scope]["pmf"]), average=_over(old[scope]["pmf"]),
                                    more=more, more_engine=new["most"], more_average=old["most"]))
    return out


def compare(rows: pd.DataFrame, seed: int = 7) -> dict:
    """Brier de los dos modelos sobre los mismos aciertos (`y` 0/1) y su diferencia con intervalo 90 % por partidos."""
    err = pd.DataFrame({m: (rows[m] - rows["y"]) ** 2 for m in ("average", "engine")}).groupby(rows["match_id"]).agg(["sum", "count"])
    diff, n = (err["engine"]["sum"] - err["average"]["sum"]).to_numpy(), err["engine"]["count"].to_numpy()
    pick = np.random.default_rng(seed).integers(0, len(n), (RESAMPLES, len(n)))
    draws = diff[pick].sum(axis=1) / n[pick].sum(axis=1)
    return dict(matches=len(n), average=float(err["average"]["sum"].sum() / n.sum()), engine=float(err["engine"]["sum"].sum() / n.sum()),
                diff=float(diff.sum() / n.sum()), low=float(np.quantile(draws, 0.05)), high=float(np.quantile(draws, 0.95)))


def line_hits(rows: pd.DataFrame) -> pd.DataFrame:
    """Una fila por línea, con las líneas en los cuantiles de lo que pasó."""
    parts = []
    for line in np.unique(np.floor(np.quantile(rows["y"], LINE_QUANTILES))).astype(int):
        parts.append(pd.DataFrame({"match_id": rows["match_id"], "y": (rows["y"] > line).astype(float),
                                   **{m: [p[line] for p in rows[m]] for m in ("average", "engine")}}))
    return pd.concat(parts, ignore_index=True)


def more_hits(rows: pd.DataFrame) -> pd.DataFrame:
    """Quién tiene más (local, igual, visitante): una fila por salida."""
    one = rows.drop_duplicates("match_id")
    one = one[one["more"].notna()]                         # con un bando sin dato no se sabe quién tuvo más
    return pd.concat([pd.DataFrame({"match_id": one["match_id"], "y": (one["more"] == k).astype(float),
                                    **{m: [p[k] for p in one[f"more_{m}"]] for m in ("average", "engine")}}) for k in ("1", "X", "2")],
                     ignore_index=True)


def choose_dispersion(y, mu) -> tuple:
    """(dispersión que se usa, la mejor, cuánto baja el log loss, su error). Binomial negativa solo si gana por más de un
    error estándar; si casi empatan, Poisson (0)."""
    y, mu = np.asarray(y, float), np.asarray(mu, float)
    loss = lambda a: -(poisson.logpmf(y, mu) if a < 1e-6 else nbinom.logpmf(y, 1 / a, 1 / (1 + a * mu)))  # noqa: E731
    best = float(minimize_scalar(lambda a: loss(a).mean(), bounds=(0, 0.6), method="bounded").x)
    gain = loss(0) - loss(best)
    error = float(gain.std(ddof=1) / np.sqrt(len(gain)))
    return (best if gain.mean() > error else 0.0), best, float(gain.mean()), error


def typical_values(d: pd.DataFrame) -> dict:
    """Ventaja de local y parte del 1T de cada familia, con todos los partidos de liga que tienen estadísticas."""
    d = d[(d["tier"] == 1) & (pd.to_numeric(d["stats_missing"], errors="coerce").fillna(0) == 0)]
    out = {}
    for family, col in ce.FAMILIES.items():
        by = d.groupby("is_home")[f"{col}_for"].mean()
        halves = d[[f"{col}_ht_for", f"{col}_for"]].dropna().sum()
        out[family] = {"home_edge": float(np.log(by[1] / by[0])), "first_half": float(halves.iloc[0] / halves.iloc[1])}
    return out


def _shard(job: tuple) -> list:
    n, min_prior, limit, part, parts = job
    from sqlalchemy import text

    from analysis.context import competition_tier
    from analysis.pipeline import AnalysisSettings, run_analysis
    from db.database import engine_gold
    from tools import backtest as bt

    everywhere = {**copy.deepcopy(ce.config()), "tiers": [1, 2, 3, 4]}           # también fuera de liga, para saber si ampliarlo
    ce.config = lambda: everywhere
    matches, out = bt.eligible_matches(min_prior), []
    for m in (matches.tail(limit) if limit else matches).iloc[part::parts].itertuples(index=False):
        date = pd.to_datetime(str(int(m.date_key)), format="%Y%m%d")
        try:
            both = [run_analysis(int(m.team_id), int(m.opponent_id), "Local", "Visitante",
                                 AnalysisSettings(n_matches=n, bootstrap_b=0, exclude_match_id=int(m.match_id), before_date=date,
                                                  fetch_odds=False, log_prediction=False, count_engine=on),
                                 game_json=bt.stored_game_json(int(m.match_id)), strength_fetcher=bt.db_strength_fetcher(date),
                                 competition_name=m.competition_name, is_scheduled=False) for on in (True, False)]
        except Exception as e:  # noqa: BLE001 - un partido que no se puede analizar no detiene la prueba
            print(f"partido {m.match_id} fuera: {type(e).__name__}: {e}")
            continue
        actual = pd.read_sql(text("SELECT * FROM fact_team_match WHERE match_id = :m AND is_home = 1"), engine_gold,
                             params={"m": int(m.match_id)}).iloc[0]
        kind = "liga" if competition_tier(m.competition_name) == 1 else "copas y Europa"
        if int(pd.to_numeric(actual.get("stats_missing"), errors="coerce") or 0) != 1:
            out += [dict(r, competition=m.competition_name) for r in match_rows(int(m.match_id), kind, *both, actual.to_dict())]
    return out


def run(n: int = 20, min_prior: int = 8, limit: int = 0, jobs: int = 6) -> pd.DataFrame:
    with Pool(jobs) as pool:
        return pd.DataFrame([r for part in pool.map(_shard, [(n, min_prior, limit, i, jobs) for i in range(jobs)]) for r in part])


def report(rows: pd.DataFrame) -> str:
    lines = []
    for kind, part in [("liga", rows[rows["kind"] == "liga"]), ("copas y Europa", rows[rows["kind"] != "liga"])]:
        lines.append(f"\n{kind}: {part['match_id'].nunique()} partidos    promedio  motor   diferencia [intervalo 90 %]")
        for (family, period), g in part.groupby(["family", "period"], sort=False):
            for name, hits in (("por equipo", line_hits(g[g["scope"] != "total"])), ("total", line_hits(g[g["scope"] == "total"])),
                               ("quién tiene más", more_hits(g))):
                r = compare(hits)
                lines.append(f"  {ce.FAMILY_NAMES[family]:15s}{period:3s} {name:16s} {r['average']:.4f}   {r['engine']:.4f}  "
                             f"{r['diff']:+.4f} [{r['low']:+.4f}, {r['high']:+.4f}]")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name, default in (("--n", 20), ("--min-prior", 8), ("--limit", 0), ("--jobs", 6)):
        ap.add_argument(name, type=int, default=default)
    a = ap.parse_args()
    from db.database import engine_gold

    rows = run(a.n, a.min_prior, a.limit, a.jobs)
    print(report(rows))
    typical = typical_values(pd.read_sql("SELECT f.*, c.tier FROM fact_team_match f JOIN dim_competition c "
                                         "ON c.competition_id = f.competition_id", engine_gold))
    print("\nvalores típicos (0 = Poisson)")
    for family, t in typical.items():
        g = rows[(rows["family"] == family) & (rows["kind"] == "liga")]
        spread = {(p, s): choose_dispersion(x["y"], x["mean"]) for p in PERIODS for s, x in
                  (("equipo", g[(g["period"] == p) & (g["scope"] != "total")]), ("total", g[(g["period"] == p) & (g["scope"] == "total")]))}
        print(f"  {family}: ventaja de local {t['home_edge']:.3f}, parte del 1T {t['first_half']:.3f}, dispersión " + ", ".join(
            f"{p} {s} {used:.3f} (mejor {best:.3f}, gana {gain:.4f} ± {error:.4f})" for (p, s), (used, best, gain, error) in spread.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
