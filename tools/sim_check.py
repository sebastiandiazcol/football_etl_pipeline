"""La simulación conjunta contra las fórmulas de hoy, familia por familia, en partidos ya jugados.

Dos pasos (desde la raíz del repo, con FOOTBALL_DATA_DIR apuntando a una copia de los datos):

    python tools/sim_check.py build <carpeta>      # el análisis real de cada partido pasado, viendo solo lo anterior (lento)
    python tools/sim_check.py compare <carpeta>    # simula cada partido y compara, familia por familia

`build` guarda un archivo por tanda en <carpeta>/cache y se puede retomar. `compare` escribe <carpeta>/predicciones.csv
(partido, fecha, clave del mercado, familia, probabilidad de hoy, probabilidad simulada, qué pasó, si la app publica) y
muestra por familia: error de hoy (log loss), diferencia de la simulación con su intervalo del 90 % (remuestreo de partidos
completos), qué se dijo y qué pasó entre 60 % y 85 %, y las filas que entran o salen de la zona de 70 % o más.

Dos cortes: todos los partidos de liga no vistos (desde `UNSEEN_FROM`) y, de esos, donde la app publica (los dos equipos con
15 o más partidos oficiales). Negativo = la simulación predice mejor. Un empate pasa: un solo mecanismo es el sistema más simple.

«Hoy» es siempre la cuenta de antes de la simulación (cada mitad en su propia tabla, el total de conteos aparte): `build`
analiza dentro de `formulas_before_simulation`, aunque la app ya publique lo nuevo. Los goles se leen de la cuenta exacta
(`match_sim.goal_law`, lo que la app publica); los conteos, de las vueltas.
"""
from __future__ import annotations

import argparse
import contextlib
import glob
import os
import pickle
import sys
import time
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

sys.path.insert(0, ".")

from analysis import confidence as conf  # noqa: E402
from analysis import match_sim as sim  # noqa: E402
from analysis import tracking  # noqa: E402

UNSEEN_FROM = 20261128          # misma frontera que los informes de goles y mitades: antes se elige, desde aquí solo se mira
MIN_OFFICIAL = 15
RESAMPLES = 4000
CLIP = 1e-6
PERIOD_GROUP = {"ft": "goles partido", "ht": "goles 1T", "2h": "goles 2T", "htft": "descanso/final y ambas mitades"}
SCOPE_NAME = {"home": "equipo", "away": "equipo", "total": "total", "1x2": "quién más"}
PAIRS = {"ou": "over", "home_totals": "over", "away_totals": "over", "total": "over", "home": "over", "away": "over",
         "btts": "yes", "goal_both_halves": "yes", "ah": "home", "dnb": "1"}          # mercados de dos lados: cuenta este lado
MULTI = ("1x2", "h3w", "ht_ft")


# ----------------------------------------------------------------------------- claves

def group_of(market_key: str) -> Optional[str]:
    """Familia en la que se juzga una clave (None = no se simula)."""
    parts = market_key.split(".")
    if parts[0] in PERIOD_GROUP:
        return PERIOD_GROUP[parts[0]]
    if parts[0] == "player":
        return f"jugador: {parts[1]}"
    if parts[0] != "count" or parts[1].startswith("red_card"):
        return None
    scope, when = parts[1], "partido"
    for suffix in ("_ht", "_2h"):
        if scope.endswith(suffix):
            scope, when = scope[: -len(suffix)], "mitades"
    family, _, kind = scope.partition("_")
    return f"{family}: {SCOPE_NAME[kind]}, {when}" if kind in SCOPE_NAME else None


def _market(market_key: str):
    """(mercado, tipo): 'multi' = varias salidas de las que pasa una; 'par' = lado que cuenta de una pareja; 'otro lado' = no cuenta."""
    parts = market_key.split(".")
    side = parts[-1]
    if parts[0] == "player":
        return market_key, "par"
    kind = parts[1]
    if parts[0] == "count":                                          # corners_1x2_ht -> 1x2
        for suffix in ("_ht", "_2h"):
            kind = kind[: -len(suffix)] if kind.endswith(suffix) else kind
        kind = kind.partition("_")[2]
    if kind in MULTI:
        return ".".join(parts[:-1]), "multi"
    if kind in PAIRS:
        return ".".join(parts[:-1]), "par" if side == PAIRS[kind] else "otro lado"
    return market_key, "par"                                         # doble oportunidad, portería a cero, gana ambas mitades…


@contextlib.contextmanager
def formulas_before_simulation():
    """Dentro de este bloque `compute_all_markets` calcula como antes de la simulación: es la referencia de la comparación."""
    switches = [name for name in ("HALVES_FROM_MATCH", "COUNTS_FROM_RUNS") if hasattr(conf, name)]
    before = {name: getattr(conf, name) for name in switches}
    try:
        for name in switches:
            setattr(conf, name, False)
        yield
    finally:
        for name, value in before.items():
            setattr(conf, name, value)


# ----------------------------------------------------------------------------- un partido

def record_of(match_id: int, date_key: int, tier: int, official: List[int], markets: pd.DataFrame, aux: dict, actual_team: dict) -> dict:
    """Lo que se guarda de un partido: las probabilidades de hoy, las entradas de la simulación y lo que pasó."""
    blend = markets[markets["variant"] == "mezcla"].drop_duplicates("market_key")
    return {
        "match_id": int(match_id), "date_key": int(date_key), "tier": int(tier), "official": [int(x) for x in official],
        "markets": blend[["market_key", "prob"]].reset_index(drop=True),
        "lambdas": {p: {k: float(aux["lambdas"][p]["mezcla"][k]) for k in ("lam_home", "lam_away")} for p in ("ft", "ht", "2h")},
        "mats": {p: np.asarray(aux["mats"][p], dtype=float) for p in ("ft", "ht", "2h")},
        "counts": {period: {family: {who: {"pmf": np.asarray(d[who]["pmf"], dtype=float), "mean": float(d[who]["mean"])} for who in ("home", "away")}
                            for family, d in families.items()} for period, families in (aux.get("counts") or {}).items()},
        "actual_team": dict(actual_team),
    }


def _aux(record: dict) -> dict:
    return {"mats": record["mats"], "lambdas": {p: {"mezcla": lam} for p, lam in record["lambdas"].items()},
            "counts": record.get("counts")}


def match_table(record: dict, runs: int = sim.RUNS) -> pd.DataFrame:
    """Una fila por clave de mercado del partido: probabilidad de hoy, probabilidad simulada y qué pasó (None = nula o sin dato)."""
    inputs = sim.inputs_from_analysis(_aux(record), seed=record["match_id"])
    drawn, law = sim.simulate(inputs, runs=runs), sim.goal_law(inputs.goal_table, inputs.goal_first_half)
    home_row = pd.Series(record["actual_team"])
    rows = []
    for key, today in zip(record["markets"]["market_key"], record["markets"]["prob"]):
        group, simulated = group_of(key), (drawn if key.startswith("count.") else law).prob(key)
        if group is None or simulated is None or not np.isfinite(today):
            continue
        rows.append(dict(market_key=key, group=group, today=float(today), sim=simulated, outcome=tracking.outcome(key, home_row)))
    table = pd.DataFrame(rows, columns=["market_key", "group", "today", "sim", "outcome"])
    table["outcome"] = pd.to_numeric(table["outcome"], errors="coerce")
    table.insert(0, "match_id", record["match_id"])
    table.insert(1, "date_key", record["date_key"])
    table.insert(2, "league", record["tier"] == 1)
    table.insert(3, "publishes", min(record["official"]) >= MIN_OFFICIAL)
    return table


# ----------------------------------------------------------------------------- comparación

def _loss(p: pd.Series, y: pd.Series) -> pd.Series:
    p = p.clip(CLIP, 1 - CLIP)
    return -np.log(np.where(y == 1, p, 1 - p))


def verdict_rows(table: pd.DataFrame) -> pd.DataFrame:
    """Filas que cuentan para el veredicto: cada mercado una vez, con el error (−log de lo que se dio a lo que pasó)."""
    known = table[table["outcome"].notna()].copy()
    parsed = [_market(k) for k in known["market_key"]]
    known["market"], known["kind"] = [p[0] for p in parsed], [p[1] for p in parsed]
    pairs = known[known["kind"] == "par"]
    out = [pd.DataFrame(dict(match_id=pairs["match_id"], group=pairs["group"], market=pairs["market"],
                             loss_today=_loss(pairs["today"], pairs["outcome"]), loss_sim=_loss(pairs["sim"], pairs["outcome"])))]
    multi = known[known["kind"] == "multi"]
    hit = multi[multi["outcome"] == 1].drop_duplicates(["match_id", "market"], keep=False)       # exactamente una salida pasó
    out.append(pd.DataFrame(dict(match_id=hit["match_id"], group=hit["group"], market=hit["market"],
                                 loss_today=-np.log(hit["today"].clip(CLIP, 1)), loss_sim=-np.log(hit["sim"].clip(CLIP, 1)))))
    return pd.concat(out, ignore_index=True)


def compare(rows: pd.DataFrame, seed: int = 7) -> dict:
    """Error medio de hoy y de la simulación en las mismas filas, y la diferencia con intervalo del 90 % por partidos completos."""
    by_match = rows.groupby("match_id")[["loss_today", "loss_sim"]].agg(["sum", "count"])
    today, simulated = by_match["loss_today"]["sum"].to_numpy(), by_match["loss_sim"]["sum"].to_numpy()
    n = by_match["loss_today"]["count"].to_numpy()
    diff = simulated - today
    pick = np.random.default_rng(seed).integers(0, len(n), (RESAMPLES, len(n)))
    draws = diff[pick].sum(axis=1) / n[pick].sum(axis=1)
    return dict(matches=int(len(n)), rows=int(n.sum()), today=float(today.sum() / n.sum()), sim=float(simulated.sum() / n.sum()),
                diff=float(diff.sum() / n.sum()), low=float(np.quantile(draws, 0.05)), high=float(np.quantile(draws, 0.95)))


def verdict(result: dict) -> str:
    """«peor» solo si todo el intervalo queda por encima de cero; «mejor» si todo queda por debajo; si no, empate."""
    return "peor" if result["low"] > 0 else "mejor" if result["high"] < 0 else "empate"


def zone(table: pd.DataFrame, model: str, low: float = 0.60, high: float = 0.85) -> dict:
    """Entre 60 % y 85 % (donde apuesta el usuario): cuánto se dijo de media y cuánto pasó."""
    inside = table[table["outcome"].notna() & table[model].between(low, high)]
    if inside.empty:
        return dict(rows=0, said=float("nan"), happened=float("nan"))
    return dict(rows=int(len(inside)), said=float(inside[model].mean()), happened=float(inside["outcome"].mean()))


def crossings(table: pd.DataFrame, bar: float = 0.70) -> dict:
    """Filas que con la simulación entran a la zona de 70 % o más, y las que salen, con lo que les pasó."""
    known = table[table["outcome"].notna()]
    out = {}
    for name, moved, said in (("enter", (known["sim"] >= bar) & (known["today"] < bar), "sim"),
                              ("leave", (known["sim"] < bar) & (known["today"] >= bar), "today")):
        part = known[moved]
        out[name] = dict(rows=int(len(part)), said=float(part[said].mean()) if len(part) else float("nan"),
                         happened=float(part["outcome"].mean()) if len(part) else float("nan"))
    return out


def summary(table: pd.DataFrame) -> pd.DataFrame:
    """Una fila por familia y corte."""
    lines = []
    unseen = table[table["league"] & (table["date_key"] >= UNSEEN_FROM)]
    cuts = (("liga, no vistos", unseen), ("donde publica", unseen[unseen["publishes"]]),
            ("liga, elección", table[table["league"] & (table["date_key"] < UNSEEN_FROM)]))
    for cut, part in cuts:
        for group, rows in part.groupby("group", sort=False):
            scored = verdict_rows(rows)
            if scored.empty:
                continue
            r, z_today, z_sim, moved = compare(scored), zone(rows, "today"), zone(rows, "sim"), crossings(rows)
            lines.append(dict(corte=cut, familia=group, partidos=r["matches"], filas=r["rows"], hoy=r["today"], dif=r["diff"], bajo=r["low"],
                              alto=r["high"], veredicto=verdict(r), max_dif_prob=float((rows["sim"] - rows["today"]).abs().max()),
                              zona_hoy=f"{z_today['said']:.3f}/{z_today['happened']:.3f} ({z_today['rows']})",
                              zona_sim=f"{z_sim['said']:.3f}/{z_sim['happened']:.3f} ({z_sim['rows']})",
                              entran=f"{moved['enter']['rows']}: {moved['enter']['said']:.3f}/{moved['enter']['happened']:.3f}",
                              salen=f"{moved['leave']['rows']}: {moved['leave']['said']:.3f}/{moved['leave']['happened']:.3f}"))
    return pd.DataFrame(lines)


# ----------------------------------------------------------------------------- los dos pasos

def load(folder: str) -> List[dict]:
    records: List[dict] = []
    for path in sorted(glob.glob(os.path.join(folder, "cache", "wf_*.pkl"))):
        with open(path, "rb") as fh:
            records += pickle.load(fh)
    return sorted(records, key=lambda r: (r["date_key"], r["match_id"]))


def _analyse(match, n: int) -> dict:
    """El análisis real de un partido pasado, viendo solo lo anterior (`before_date`, `exclude_match_id`)."""
    from sqlalchemy import text

    from analysis.context import competition_tier
    from analysis.pipeline import AnalysisSettings, run_analysis
    from analysis.selection_football import MINOR_TIER
    from db.database import engine_gold
    from tools import backtest as bt

    match_id = int(match.match_id)
    date = pd.to_datetime(str(int(match.date_key)), format="%Y%m%d")
    settings = AnalysisSettings(n_matches=n, bootstrap_b=0, exclude_match_id=match_id, before_date=date, fetch_odds=False, log_prediction=False)
    with formulas_before_simulation():
        res = run_analysis(int(match.team_id), int(match.opponent_id), "Local", "Visitante", settings, game_json=bt.stored_game_json(match_id),
                           strength_fetcher=bt.db_strength_fetcher(date), competition_name=match.competition_name, is_scheduled=False)
    official = [int((pd.to_numeric(b.sample.get("competition_tier"), errors="coerce") != MINOR_TIER).sum()) for b in (res.home, res.away)]
    actual = pd.read_sql(text("SELECT * FROM fact_team_match WHERE match_id = :m AND is_home = 1"), engine_gold, params={"m": match_id})
    return record_of(match_id, int(match.date_key), int(competition_tier(match.competition_name)), official, res.markets, res.aux,
                     actual.iloc[0].to_dict())


def build(folder: str, n: int = 20, min_prior: int = 8, shard: int = 40) -> None:
    from tools import backtest as bt

    out = os.path.join(folder, "cache")
    os.makedirs(out, exist_ok=True)
    matches = list(bt.eligible_matches(min_prior).itertuples(index=False))
    for start in range(0, len(matches), shard):
        path = os.path.join(out, f"wf_n{n}_{start:04d}.pkl")
        if os.path.exists(path):
            continue
        part, clock = [], time.process_time()
        for match in matches[start:start + shard]:
            try:
                part.append(_analyse(match, n))
            except Exception as exc:  # noqa: BLE001 - un partido que no se puede analizar no detiene la tanda
                print(f"partido {int(match.match_id)} fuera: {type(exc).__name__}: {exc}", flush=True)
        with open(path + ".tmp", "wb") as fh:
            pickle.dump(part, fh, protocol=4)
        os.replace(path + ".tmp", path)
        print(f"{os.path.basename(path)}: {len(part)} partidos, {time.process_time() - clock:.0f} s de CPU", flush=True)


def run_compare(folder: str, runs: int = sim.RUNS) -> pd.DataFrame:
    records = load(folder)
    clock = time.process_time()
    table = pd.concat([match_table(r, runs=runs) for r in records], ignore_index=True)
    print(f"{len(records)} partidos simulados en {time.process_time() - clock:.0f} s de CPU (simular y leer todas las claves)")
    with open(os.path.join(folder, "predicciones.csv"), "w", encoding="utf-8", newline="") as fh:
        table.to_csv(fh, index=False, lineterminator="\n")
    result = summary(table)
    with open(os.path.join(folder, "veredictos.csv"), "w", encoding="utf-8", newline="") as fh:
        result.to_csv(fh, index=False, lineterminator="\n")
    with pd.option_context("display.width", 250, "display.max_columns", 30, "display.max_rows", 500, "display.float_format", "{:.4f}".format):
        print(result.to_string(index=False))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("step", choices=("build", "compare"))
    parser.add_argument("folder")
    parser.add_argument("--n", type=int, default=20)
    parser.add_argument("--min-prior", type=int, default=8)
    parser.add_argument("--runs", type=int, default=sim.RUNS)
    args = parser.parse_args()
    if args.step == "build":
        build(args.folder, args.n, args.min_prior)
    else:
        run_compare(args.folder, args.runs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
