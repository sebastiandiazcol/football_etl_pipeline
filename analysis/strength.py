# analysis/strength.py
"""Fuerza de rivales a partir de marcadores recientes (API 365scores, endpoint de resultados).

- `fetch_team_results`: lista de resultados de un equipo (1 llamada, solo marcadores).
- `summarize_strength`: ppg / gf_pg / ga_pg / gd_pg de los últimos N finalizados.
- `get_opponent_strengths`: caché en Gold (`dim_team_strength`, TTL 7 días) + fetch en paralelo acotado.
- `adjust_for_opponent`: ajuste multiplicativo por fuerza del rival (strength of schedule).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional

import numpy as np
import pandas as pd
import requests
from sqlalchemy import bindparam, text

RESULTS_URL = "https://webws.365scores.com/web/games/results/"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
BASE_PARAMS = {"appTypeId": 5, "langId": 14, "timezoneName": "America/Bogota"}

STRENGTH_COLUMNS = ["team_id", "team_name", "matches_n", "ppg", "gf_pg", "ga_pg", "gd_pg", "fetched_at"]
ADJ_CLIP = (0.6, 1.6)
DEFAULT_TTL_DAYS = 7
DEFAULT_LAST_N = 15
LEAGUE_AVG_GOALS = 1.35       # goles por equipo y partido, referencia cuando hay pocos rivales
MIN_RIVALS_FOR_MEAN = 5


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def fetch_team_results(team_id: int, timeout: float = 8.0) -> List[Dict]:
    """Lista `games` de los últimos resultados de un equipo. Vacía si la API falla."""
    params = dict(BASE_PARAMS, competitors=int(team_id))
    try:
        response = requests.get(RESULTS_URL, params=params, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
        games = response.json().get("games", [])
        return games or []
    except (requests.RequestException, ValueError):
        return []


def summarize_strength(games: List[Dict], team_id: int, last_n: int = DEFAULT_LAST_N) -> Optional[Dict]:
    """ppg, gf_pg, ga_pg, gd_pg del equipo en sus últimos `last_n` partidos finalizados (desde su perspectiva)."""
    finished = [g for g in games if g.get("statusGroup") == 4]
    finished.sort(key=lambda g: g.get("startTime") or "", reverse=True)
    rows = []
    for g in finished:
        home, away = g.get("homeCompetitor") or {}, g.get("awayCompetitor") or {}
        if home.get("id") == team_id:
            gf, ga = home.get("score"), away.get("score")
        elif away.get("id") == team_id:
            gf, ga = away.get("score"), home.get("score")
        else:
            continue
        if gf is None or ga is None:
            continue
        rows.append((float(gf), float(ga)))
        if len(rows) >= last_n:
            break
    if not rows:
        return None
    n = len(rows)
    pts = sum(3 if gf > ga else 1 if gf == ga else 0 for gf, ga in rows)
    gf_total = sum(r[0] for r in rows)
    ga_total = sum(r[1] for r in rows)
    return {
        "matches_n": n,
        "ppg": round(pts / n, 3),
        "gf_pg": round(gf_total / n, 3),
        "ga_pg": round(ga_total / n, 3),
        "gd_pg": round((gf_total - ga_total) / n, 3),
    }


def _read_cached(team_ids: List[int]) -> pd.DataFrame:
    from db.database import engine_gold

    if not team_ids:
        return pd.DataFrame(columns=STRENGTH_COLUMNS)
    stmt = text(
        "SELECT team_id, team_name, matches_n, ppg, gf_pg, ga_pg, gd_pg, fetched_at "
        "FROM dim_team_strength WHERE team_id IN :ids"
    ).bindparams(bindparam("ids", expanding=True))
    df = pd.read_sql(stmt, engine_gold, params={"ids": [int(t) for t in team_ids]})
    if not df.empty:
        df["fetched_at"] = pd.to_datetime(df["fetched_at"], errors="coerce")
    return df


def _write_cache(rows: List[Dict]) -> None:
    from db.database import engine_gold

    if not rows:
        return
    sql = text(
        "INSERT INTO dim_team_strength (team_id, team_name, matches_n, ppg, gf_pg, ga_pg, gd_pg, fetched_at, source) "
        "VALUES (:team_id, :team_name, :matches_n, :ppg, :gf_pg, :ga_pg, :gd_pg, :fetched_at, 'api_results') "
        "ON CONFLICT(team_id) DO UPDATE SET team_name = excluded.team_name, matches_n = excluded.matches_n, "
        "ppg = excluded.ppg, gf_pg = excluded.gf_pg, ga_pg = excluded.ga_pg, gd_pg = excluded.gd_pg, "
        "fetched_at = excluded.fetched_at, source = excluded.source"
    )
    with engine_gold.begin() as conn:
        for r in rows:
            conn.execute(sql, r)


def get_opponent_strengths(
    opponent_ids: List[int],
    names: Dict[int, str],
    ttl_days: int = DEFAULT_TTL_DAYS,
    max_workers: int = 4,
    budget_s: float = 40.0,
    fetcher: Callable[[int], List[Dict]] = fetch_team_results,
) -> pd.DataFrame:
    """Fuerza de cada rival: usa caché vigente en Gold y pide a la API solo lo vencido o ausente."""
    ids = sorted({int(t) for t in opponent_ids if t is not None and not (isinstance(t, float) and np.isnan(t))})
    cached = _read_cached(ids)
    now = _utcnow()
    fresh_cutoff = now - timedelta(days=ttl_days)
    fresh = cached[cached["fetched_at"].notna() & (cached["fetched_at"] >= fresh_cutoff)] if not cached.empty else cached
    to_fetch = [t for t in ids if t not in set(fresh["team_id"].astype(int).tolist())] if not fresh.empty else ids

    new_rows: List[Dict] = []
    if to_fetch:
        pool = ThreadPoolExecutor(max_workers=max(1, max_workers))
        futures = {pool.submit(fetcher, tid): tid for tid in to_fetch}

        def _collect(fut, tid) -> None:
            try:
                games = fut.result()
            except Exception:
                return
            summary = summarize_strength(games or [], tid)
            if summary:
                # fecha como texto ISO: evita el adaptador datetime de sqlite3 (deprecado en 3.12)
                new_rows.append({"team_id": tid, "team_name": names.get(tid),
                                 "fetched_at": now.isoformat(sep=" ", timespec="seconds"), **summary})

        try:
            for fut in as_completed(futures, timeout=budget_s):
                _collect(fut, futures[fut])
        except TimeoutError:
            # presupuesto agotado: recoger lo que ya terminó y NO esperar al resto
            for fut, tid in futures.items():
                if fut.done() and not any(r["team_id"] == tid for r in new_rows):
                    _collect(fut, tid)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        _write_cache(new_rows)

    frames = [fresh[STRENGTH_COLUMNS]] if not fresh.empty else []
    if new_rows:
        frames.append(pd.DataFrame(new_rows)[STRENGTH_COLUMNS])
    if not frames:
        return pd.DataFrame(columns=STRENGTH_COLUMNS)
    out = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["team_id"], keep="last")
    out["team_name"] = out["team_name"].where(out["team_name"].notna(), out["team_id"].map(names))
    return out.reset_index(drop=True)


def adjust_for_opponent(df: pd.DataFrame, strengths: pd.DataFrame) -> pd.DataFrame:
    """Añade has_strength, gf_adj, ga_adj, xg_adj, xga_adj con factores acotados a [0.6, 1.6]."""
    out = df.copy()
    if strengths is None or strengths.empty or "opponent_id" not in out.columns:
        out["has_strength"] = False
        for src, dst in (("goals_for", "gf_adj"), ("goals_against", "ga_adj"), ("xg_for", "xg_adj"), ("xg_against", "xga_adj")):
            out[dst] = pd.to_numeric(out[src], errors="coerce") if src in out.columns else np.nan
        return out

    st = strengths.drop_duplicates("team_id").set_index("team_id")
    # Referencia "promedio": la media de los rivales con datos si son al menos MIN_RIVALS_FOR_MEAN;
    # con menos, el promedio de liga fijo (una muestra de 1-4 rivales no define lo "normal").
    if len(st) >= MIN_RIVALS_FOR_MEAN:
        mean_gf = float(pd.to_numeric(st["gf_pg"], errors="coerce").mean())
        mean_ga = float(pd.to_numeric(st["ga_pg"], errors="coerce").mean())
    else:
        mean_gf = mean_ga = LEAGUE_AVG_GOALS
    opp = pd.to_numeric(out["opponent_id"], errors="coerce")
    opp_gf = opp.map(st["gf_pg"])
    opp_ga = opp.map(st["ga_pg"])
    out["has_strength"] = opp_gf.notna() & opp_ga.notna()

    def _factor(numer: float, denom: pd.Series) -> pd.Series:
        f = numer / denom.replace(0, np.nan)
        return f.clip(*ADJ_CLIP).fillna(1.0)

    for_factor = _factor(mean_ga, opp_ga)      # lo marcado se escala por la defensa del rival
    against_factor = _factor(mean_gf, opp_gf)  # lo recibido se escala por el ataque del rival
    for src, dst, factor in (
        ("goals_for", "gf_adj", for_factor),
        ("goals_against", "ga_adj", against_factor),
        ("xg_for", "xg_adj", for_factor),
        ("xg_against", "xga_adj", against_factor),
    ):
        base = pd.to_numeric(out[src], errors="coerce") if src in out.columns else pd.Series(np.nan, index=out.index)
        out[dst] = base * factor
    return out


def strength_coverage(df: pd.DataFrame, w: pd.Series) -> float:
    """Fracción del peso total cuyas filas tienen datos de fuerza del rival."""
    if df.empty or "has_strength" not in df.columns:
        return 0.0
    weights = np.asarray(w, dtype=float)
    total = weights.sum()
    if total <= 0:
        return 0.0
    return float(weights[df["has_strength"].to_numpy(dtype=bool)].sum() / total)
