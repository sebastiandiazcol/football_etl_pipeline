# analysis/strength.py
"""Fuerza de rivales a partir de marcadores recientes (API 365scores, endpoint de resultados).

- `fetch_team_results`: lista de resultados de un equipo (1 llamada, solo marcadores).
- `summarize_strength`: ppg / gf_pg / ga_pg / gd_pg de los últimos N finalizados.
- `rivals_by_priority`: en qué orden se piden los rivales de las dos muestras.
- `get_opponent_strengths`: caché en Gold (`dim_team_strength`, TTL 7 días) + consultas de a una, con tope de tiempo.
- `adjust_for_opponent`: ajuste multiplicativo por fuerza del rival (strength of schedule).
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sqlalchemy import bindparam, text

RESULTS_URL = "https://webws.365scores.com/web/games/results/"
BASE_PARAMS = {"appTypeId": 5, "langId": 14, "timezoneName": "America/Bogota"}

STRENGTH_COLUMNS = ["team_id", "team_name", "matches_n", "ppg", "gf_pg", "ga_pg", "gd_pg", "fetched_at"]
ADJ_CLIP = (0.6, 1.6)
DEFAULT_TTL_DAYS = 7
DEFAULT_LAST_N = 15
LEAGUE_AVG_GOALS = 1.35       # goles por equipo y partido, referencia cuando hay pocos rivales
MIN_RIVALS_FOR_MEAN = 5
WAIT_BASE_S, WAIT_PER_RIVAL_S = 40.0, 4.0     # tope por defecto: el cliente de fútbol va de 2 a 3 s por petición


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


_PROBLEMS: Dict[int, Optional[str]] = {}


NO_RESPONSE = "sin respuesta a tiempo o error de red"
NO_GAMES = "la API respondió sin partidos"


def results_page(client, url: str, params: Optional[dict] = None) -> Tuple[Dict, Optional[str]]:
    """(JSON de una página de resultados, None) o ({}, motivo). Un 403/429 bloquea la fuente y no se reintenta."""
    from sports.http import StopRun

    try:
        status, data = client.get_json(url, params)
    except StopRun as exc:
        return {}, str(exc)
    if status == 0:
        return {}, NO_RESPONSE
    if status != 200:
        return {}, f"HTTP {status}"
    return (data, None) if data is not None else ({}, "respuesta no válida")


def fetch_team_results(team_id: int, timeout: float = 8.0, client=None) -> List[Dict]:
    """Lista `games` de los últimos resultados de un equipo, por el cliente de fútbol con pausa (`timeout` queda por
    compatibilidad: manda el del cliente). Vacía si la API falla; la causa queda en `last_problem(team_id)` (None si
    respondió con partidos)."""
    from extract.api_client import football_client

    data, problem = results_page(client or football_client(), RESULTS_URL, dict(BASE_PARAMS, competitors=int(team_id)))
    games = data.get("games") or []
    _PROBLEMS[int(team_id)] = problem or (None if games else NO_GAMES)
    return games


def fetch_team_history(team_id: int, official_target: int = 40, client=None, max_pages: int = 6) -> List[Dict]:
    """Resultados de un equipo hacia atrás, siguiendo la página anterior hasta reunir `official_target` partidos oficiales
    terminados (los amistosos vienen, pero no cuentan), sin repetidos. Si una página falla devuelve lo reunido y la causa
    queda en `last_problem(team_id)`: esa historia está incompleta."""
    from analysis.context import is_official
    from extract.api_client import SITE, football_client, is_finished

    client = client or football_client()
    found: Dict[int, Dict] = {}
    url, params = RESULTS_URL, dict(BASE_PARAMS, competitors=int(team_id))
    for _ in range(int(max_pages)):
        data, problem = results_page(client, url, params)
        for game in data.get("games") or []:
            if game.get("id"):
                found.setdefault(int(game["id"]), game)
        previous = (data.get("paging") or {}).get("previousPage")
        official = sum(is_finished(g) and is_official(g.get("competitionDisplayName")) for g in found.values())
        if problem or not previous or official >= official_target:
            break
        url, params = SITE + previous, None
    _PROBLEMS[int(team_id)] = problem or (None if found else NO_GAMES)
    return list(found.values())


def last_problem(team_id: int) -> Optional[str]:
    """Por qué la última consulta de resultados de ese equipo no trajo todo lo pedido; None si lo trajo."""
    return _PROBLEMS.get(int(team_id))


def retryable(problem: Optional[str]) -> bool:
    """Vale la pena reintentar: tiempo agotado, error de red o error del servidor (5xx). Nunca ante 403/429."""
    if not problem:
        return False
    return problem in ("sin respuesta a tiempo", "error de red", NO_RESPONSE) or (problem.startswith("HTTP 5"))


def summarize_strength(games: List[Dict], team_id: int, last_n: int = DEFAULT_LAST_N) -> Optional[Dict]:
    """ppg, gf_pg, ga_pg, gd_pg del equipo en sus últimos `last_n` partidos finalizados (desde su perspectiva)."""
    from extract.api_client import is_finished

    finished = [g for g in games if is_finished(g)]                  # un aplazado llega con marcador −1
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


def results_before(games: Optional[List[Dict]], day) -> List[Dict]:
    """Los partidos anteriores a ese día (sin fecha no se sabe: fuera). Un análisis retrospectivo no usa lo que pasó después."""
    cut = pd.Timestamp(day).strftime("%Y%m%d")
    return [g for g in games or [] if str(g.get("startTime") or "9")[:10].replace("-", "") < cut]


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


def rivals_by_priority(*samples: pd.DataFrame) -> List[int]:
    """Rivales distintos de las muestras: antes los de partidos de liga, que son los únicos que se ajustan, y en cada grupo del
    más reciente al más antiguo. Si el tiempo no alcanza, falta lo que menos pesa."""
    rows = pd.concat([pd.DataFrame({"team": s["opponent_id"], "league": league_rows(s), "date": s["match_date"]}) for s in samples])
    rows = rows.dropna(subset=["team"]).sort_values(["league", "date"], ascending=False, kind="stable")
    return rows["team"].astype(int).drop_duplicates().tolist()


def get_opponent_strengths(
    opponent_ids: List[int],
    names: Dict[int, str],
    ttl_days: int = DEFAULT_TTL_DAYS,
    budget_s: Optional[float] = None,
    fetcher: Callable[[int], List[Dict]] = fetch_team_results,
    use_cache: bool = True,
    clock: Callable[[], float] = time.monotonic,
) -> pd.DataFrame:
    """Fuerza de cada rival: usa caché vigente en Gold y pide a la API solo lo vencido o ausente, de a una petición, en el
    orden recibido y con `budget_s` como tope real (lo que no alcanza queda sin fuerza). El tope por defecto da tiempo a
    todos: con menos, el primer análisis de un partido y el siguiente darían probabilidades distintas. `use_cache=False`
    (análisis retrospectivo): ni lee ni escribe el caché, que guarda la fuerza de hoy."""
    ids = list(dict.fromkeys(int(t) for t in opponent_ids if t is not None and not (isinstance(t, float) and np.isnan(t))))
    cached = _read_cached(ids) if use_cache else pd.DataFrame(columns=STRENGTH_COLUMNS)
    now = _utcnow()
    fresh_cutoff = now - timedelta(days=ttl_days)
    fresh = cached[cached["fetched_at"].notna() & (cached["fetched_at"] >= fresh_cutoff)] if not cached.empty else cached
    to_fetch = [t for t in ids if t not in set(fresh["team_id"].astype(int).tolist())] if not fresh.empty else ids

    new_rows: List[Dict] = []
    if to_fetch:
        pool = ThreadPoolExecutor(max_workers=1)    # un solo hilo: nunca dos peticiones a la vez
        deadline = clock() + (WAIT_BASE_S + WAIT_PER_RIVAL_S * len(to_fetch) if budget_s is None else float(budget_s))
        try:
            for tid in to_fetch:
                left = deadline - clock()
                if left <= 0:
                    break
                try:
                    games = pool.submit(fetcher, tid).result(timeout=left)
                except TimeoutError:            # presupuesto agotado: no se espera la petición en curso
                    break
                except Exception:  # noqa: BLE001 - un rival que falla queda sin fuerza
                    continue
                summary = summarize_strength(games or [], tid)
                if summary:
                    # fecha como texto ISO: evita el adaptador datetime de sqlite3 (deprecado en 3.12)
                    new_rows.append({"team_id": tid, "team_name": names.get(tid),
                                     "fetched_at": now.isoformat(sep=" ", timespec="seconds"), **summary})
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        if use_cache:
            _write_cache(new_rows)

    frames = [fresh[STRENGTH_COLUMNS]] if not fresh.empty else []
    if new_rows:
        frames.append(pd.DataFrame(new_rows)[STRENGTH_COLUMNS])
    if not frames:
        return pd.DataFrame(columns=STRENGTH_COLUMNS)
    out = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["team_id"], keep="last")
    out["team_name"] = out["team_name"].where(out["team_name"].notna(), out["team_id"].map(names))
    return out.reset_index(drop=True)


def league_rows(df: pd.DataFrame) -> pd.Series:
    """True en las filas de liga (tier 1). Copas, internacionales y amistosos (tier 2-4) dan False: la fuerza de un
    rival de otra división o de otro país se mide contra otra liga y no es comparable con la del equipo."""
    if df.empty:
        return pd.Series(dtype=bool, index=df.index)
    if "competition_tier" in df.columns:
        tier = pd.to_numeric(df["competition_tier"], errors="coerce")
    else:
        tier = pd.Series(np.nan, index=df.index)
    if "competition_name" in df.columns and tier.isna().any():
        from analysis.context import competition_tier

        tier = tier.fillna(df["competition_name"].map(competition_tier))
    return tier.fillna(1).astype(int).eq(1)


def adjust_for_opponent(df: pd.DataFrame, strengths: pd.DataFrame) -> pd.DataFrame:
    """Añade has_strength, strength_skipped, gf_adj, ga_adj, xg_adj, xga_adj con factores acotados a [0.6, 1.6].

    Las filas que no son de liga (copa, internacional, amistoso) no se ajustan: factor 1.0, `has_strength = False` y
    `strength_skipped = True` (los goles por partido de un rival de otra división no son comparables)."""
    out = df.copy()
    out["strength_skipped"] = ~league_rows(out) if not out.empty else pd.Series(dtype=bool)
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
    skipped = out["strength_skipped"].astype(bool)
    out["has_strength"] = opp_gf.notna() & opp_ga.notna() & ~skipped

    def _factor(numer: float, denom: pd.Series) -> pd.Series:
        f = numer / denom.replace(0, np.nan)
        return f.clip(*ADJ_CLIP).fillna(1.0).where(~skipped, 1.0)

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
    """Fracción del peso de las filas ajustables (de liga) cuyas filas tienen datos de fuerza del rival.

    Las filas de copa o de otra competición quedan fuera del denominador: no se ajustan a propósito."""
    if df.empty or "has_strength" not in df.columns:
        return 0.0
    weights = np.asarray(w, dtype=float)
    if "strength_skipped" in df.columns:
        weights = np.where(df["strength_skipped"].to_numpy(dtype=bool), 0.0, weights)
    total = weights.sum()
    if total <= 0:
        return 0.0
    return float(weights[df["has_strength"].to_numpy(dtype=bool)].sum() / total)
