# tools/market_backtest.py
"""Modelo contra mercado con los partidos ya jugados: qué peso w merece el modelo por familia (`core.mixing`).

Cada partido se proyecta SOLO con lo anterior a su inicio y se compara con las cuotas de bwin que conserva 365Scores
(`tools/bwin_history.py`). Se guarda una fila por mercado (un solo lado) en `data/market_backtest/`, y con `--write` las
sumas por día en `config/w_evidence.csv`, que es lo que lee la app.
Uso: python -m tools.market_backtest nba nhl football [--shard 0/8] · python -m tools.market_backtest --write
"""
from __future__ import annotations

import argparse
import gzip
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "data" / "market_backtest"
FOOTBALL_MIN_PRIOR, FOOTBALL_N = 8, 20
SKIP = (".under", ".no", ".away", ".2")          # el otro lado del mismo mercado


def stored_lines(sport: str) -> dict:
    conn = sqlite3.connect(f"file:{(ROOT / 'data' / 'bwin_history.db').as_posix()}?mode=ro", uri=True)
    return {int(g): json.loads(gzip.decompress(p)) for g, p in
            conn.execute("SELECT game_id, payload FROM bwin_lines WHERE sport = ? AND n_lines > 0", (sport,))}


def opening_fair(d: pd.DataFrame, group: str) -> pd.Series:
    """Probabilidad sin margen con las cuotas de apertura; nula si a algún lado le falta."""
    inv = 1 / d["opening"]
    return inv / inv.groupby(d[group]).transform(lambda s: s.sum(skipna=False))


def us_rows(sport: str, shard: tuple) -> pd.DataFrame:
    from sports.compare import season_games, walk_simple
    from sports.config import load_sport
    from sports.dossier import _b2b
    from sports.reference_odds import parse_lines
    from sports.simple_model import market_interval, market_prob, project
    from tools.nhl_margin_refresh import as_learned_before

    cfg = load_sport(sport)
    gold = sqlite3.connect(f"file:{(ROOT / 'data' / sport / 'gold.db').as_posix()}?mode=ro", uri=True)
    tg = pd.read_sql("SELECT * FROM team_game", gold, parse_dates=["start_utc"])
    d = cfg.raw["dossier"]
    hl, k, feats = float(d["half_life_games"]), float(d["k"]), tuple(d.get("features", []))
    walk = walk_simple(cfg, tg, hl, k, features=feats)                    # cada fila usa solo lo anterior a ella
    games, lines, rows = season_games(cfg, tg).sort_values("start_utc"), stored_lines(sport), []
    for i, g in enumerate(games.itertuples(index=False)):
        if i % shard[1] != shard[0] or int(g.game_id) not in lines:
            continue
        odds = parse_lines(cfg, lines[int(g.game_id)])
        if odds.empty:
            continue
        odds["fair_open"] = opening_fair(odds, "offer_id")
        before = walk[pd.to_datetime(walk["start_utc"]) < g.start_utc]
        p = project(cfg, tg, int(g.home_id), int(g.away_id), g.start_utc, hl, k, features=feats, min_games=15, walk=before,
                    b2b_h=_b2b(cfg, tg, int(g.home_id), g.start_utc), b2b_a=_b2b(cfg, tg, int(g.away_id), g.start_utc))
        if p.status != "ok":
            continue
        p = as_learned_before(cfg, p, before)     # NHL: el valor de liga del hándicap, aprendido solo con lo anterior
        for o in odds[odds["side"].isin(["home", "over"])].itertuples(index=False):
            line = None if pd.isna(o.line) else float(o.line)
            diff = {"moneyline": g.hf - g.af, "spread": g.hf - g.af + (line or 0), "total": g.hf + g.af - (line or 0)}[o.family]
            model = market_prob(p, o.family, o.scope, o.side, line)
            if diff == 0 or model is None:
                continue
            lo, hi = market_interval(p, o.family, o.scope, o.side, line)
            rows.append(dict(family=o.family, market_key=f"{o.family}.{line}", match_id=int(g.game_id), known_at=g.start_utc,
                             model=model, fair=o.fair, fair_open=o.fair_open, odd=o.odds, lo=lo, hi=hi, n=min(p.n_h, p.n_a),
                             y=float(diff > 0)))
    return pd.DataFrame(rows)


def football_rows(shard: tuple, **settings_kwargs) -> pd.DataFrame:
    from sqlalchemy import text

    from analysis import tracking
    from analysis.pipeline import AnalysisSettings, run_analysis
    from analysis.reference_football import parse
    from db.database import engine_gold
    from tools.backtest import db_strength_fetcher, eligible_matches, stored_game_json

    lines, rows = stored_lines("football"), []
    n = settings_kwargs.pop("n_matches", FOOTBALL_N)
    for i, m in enumerate(eligible_matches(FOOTBALL_MIN_PRIOR).itertuples(index=False)):
        mid = int(m.match_id)
        if i % shard[1] != shard[0] or mid not in lines:
            continue
        odds = parse(lines[mid])
        if odds.empty:
            continue
        date = pd.to_datetime(str(int(m.date_key)), format="%Y%m%d")
        settings = AnalysisSettings(n_matches=n, bootstrap_b=0, exclude_match_id=mid, before_date=date, fetch_odds=False,
                                    log_prediction=False, **settings_kwargs)
        try:
            res = run_analysis(int(m.team_id), int(m.opponent_id), "Local", "Visitante", settings,
                               game_json=stored_game_json(mid), strength_fetcher=db_strength_fetcher(date),
                               competition_name=m.competition_name, is_scheduled=False)
        except Exception as exc:  # noqa: BLE001 - un partido que no se puede analizar no detiene la prueba
            print(f"{mid}: {type(exc).__name__}", flush=True)
            continue
        mk = res.markets[res.markets["variant"] == "mezcla"].drop_duplicates("market_key").set_index("market_key")
        actual = pd.read_sql(text("SELECT * FROM fact_team_match WHERE match_id = :m AND is_home = 1"), engine_gold,
                             params={"m": mid}).iloc[0]
        odds["market"] = odds["market_key"].str.rsplit(".", n=1).str[0]
        odds["fair_open"] = opening_fair(odds, "market")
        for o in odds.itertuples(index=False):
            if o.market_key.endswith(SKIP) or ".dc." in o.market_key or o.market_key not in mk.index:
                continue
            y = tracking.outcome(o.market_key, actual)
            if y is not None:
                rows.append(dict(family=str(mk.loc[o.market_key, "family"]), market_key=o.market_key, match_id=mid, known_at=date,
                                 model=float(mk.loc[o.market_key, "prob"]), fair=o.fair, fair_open=o.fair_open, odd=o.odd,
                                 lo=np.nan, hi=np.nan, n=min(len(res.home.sample), len(res.away.sample)), y=float(y)))
    return pd.DataFrame(rows)


def load(sport: str) -> pd.DataFrame:
    from core.mixing import group

    parts = [pd.read_csv(p) for p in sorted(OUT.glob(f"{sport}_*.csv")) if p.stat().st_size > 5]
    if not parts:
        return pd.DataFrame()
    d = pd.concat(parts, ignore_index=True).drop_duplicates(["match_id", "market_key"])
    d["family"] = [group(sport, f, k if sport == "football" else None) for f, k in zip(d["family"], d["market_key"])]
    return d.dropna(subset=["model", "fair", "y"])


def write() -> pd.DataFrame:
    from core.mixing import EVIDENCE, daily_sums

    parts = [daily_sums(s, load(s), "prueba histórica bwin") for s in ("football", "nba", "nhl")]
    out = pd.concat([p for p in parts if not p.empty], ignore_index=True)
    out.round(8).to_csv(EVIDENCE, index=False, lineterminator="\n")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("sports", nargs="*", default=[])
    parser.add_argument("--shard", default="0/1")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    shard = tuple(int(x) for x in args.shard.split("/"))
    OUT.mkdir(parents=True, exist_ok=True)
    for sport in args.sports:
        d = football_rows(shard) if sport == "football" else us_rows(sport, shard)
        d.to_csv(OUT / f"{sport}_{shard[0]}.csv", index=False)
        print(f"{sport} {args.shard}: {len(d)} filas, {d['match_id'].nunique() if len(d) else 0} partidos", flush=True)
    if args.write:
        print(write().groupby(["sport", "family"])[["n", "matches"]].sum())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
