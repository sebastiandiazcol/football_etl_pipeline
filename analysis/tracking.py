# analysis/tracking.py
"""Registro de predicciones, movimiento de cuotas y calibración del modelo (tablas en Gold).

Las predicciones solo se registran para partidos programados. Al estar el partido en Gold se liquida cada clave con
`outcome(market_key, fila_local) -> 1 | 0 | None` (None = nula o dato faltante). Fechas como texto ISO.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd
from sqlalchemy import bindparam, text

from analysis.parlays import parse_key

LOG_COLUMNS = ["match_id", "market_key", "label", "family", "period", "prob", "p05", "p95", "tier", "odd", "house",
               "fair_market", "flag", "created_at", "home_name", "away_name", "fixture_date", "outcome", "settled_at"]
_COUNT_BASES = {"sot": "shots_on_target", "shots": "total_shots", "corners": "corners", "fouls": "fouls",
                "cards": "yellow_cards"}
_SUFFIXES = ("_ht", "_2h")
_EPS = 1e-12


def _now() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="microseconds")


def _clean(value):
    """NaN/NaT/numpy -> valores nativos aceptados por SQLite (None para faltantes)."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, np.generic):
        return value.item()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


# ----------------------------------------------------------------------------- resultado de un mercado

def _num(row: pd.Series, col: str) -> Optional[float]:
    if col not in row.index:
        return None
    value = pd.to_numeric(row[col], errors="coerce")
    return None if pd.isna(value) else float(value)


def _goals(row: pd.Series, period: str):
    suffix = {"ft": "", "ht": "_ht", "2h": "_2h"}[period]
    h, a = _num(row, f"goals{suffix}_for"), _num(row, f"goals{suffix}_against")
    return (h, a) if h is not None and a is not None else None


def _split_count_scope(scope: str):
    """'corners_total_ht' -> ('corners', 'total', '_ht'); None si no es una familia de conteo conocida."""
    suffix = ""
    for s in _SUFFIXES:
        if scope.endswith(s):
            scope, suffix = scope[: -len(s)], s
            break
    fam, _, kind = scope.partition("_")
    if fam not in _COUNT_BASES or kind not in ("total", "home", "away", "1x2"):
        return None
    return fam, kind, suffix


def _side(value: float, line: float, side: str) -> int:
    return int(value > line) if side == "over" else int(value < line)


def _outcome_count(key: str, row: pd.Series) -> Optional[int]:
    k = parse_key(key)
    if k["family"].startswith("red_card"):
        if _num(row, "stats_missing") == 1:
            return None
        rf, ra = _num(row, "red_cards_for"), _num(row, "red_cards_against")
        if rf is None or ra is None:
            return None
        return int(rf + ra > 0) if k["side"] == "yes" else int(rf + ra == 0)
    parsed = _split_count_scope(k["family"])
    if parsed is None:
        return None
    fam, kind, suffix = parsed
    if _num(row, f"stats_missing{suffix}") == 1:
        return None
    base = _COUNT_BASES[fam]
    h, a = _num(row, f"{base}{suffix}_for"), _num(row, f"{base}{suffix}_against")
    if h is None or a is None:
        return None
    if kind == "1x2":
        return int({"1": h > a, "X": h == a, "2": h < a}[k["side"]])
    value = {"total": h + a, "home": h, "away": a}[kind]
    return _side(value, k["line"], k["side"])


def _outcome_goals(key: str, row: pd.Series) -> Optional[int]:
    k = parse_key(key)
    period, fam, sel, line = k["period"], k["family"], k["side"], k["line"]
    g = _goals(row, period)
    if g is None:
        return None
    H, A = g
    if fam == "1x2":
        return int({"1": H > A, "X": H == A, "2": H < A}[sel])
    if fam == "dc":
        return int({"1X": H >= A, "12": H != A, "X2": H <= A}[sel])
    if fam == "dnb":
        return None if H == A else int((H > A) == (sel == "1"))
    if fam == "btts":
        both = H > 0 and A > 0
        return int(both if sel == "yes" else not both)
    if fam == "ou":
        return _side(H + A, line, sel)
    if fam == "home_totals":
        return _side(H, line, sel)
    if fam == "away_totals":
        return _side(A, line, sel)
    if fam == "ah":
        diff = H + line - A
        if diff == 0:
            return None
        return int(diff > 0) if sel == "home" else int(diff < 0)
    if fam == "h3w":
        diff = H + line - A
        return int({"1": diff > 0, "X": diff == 0, "2": diff < 0}[sel])
    if fam == "clean_sheet":
        return int(A == 0) if sel == "home" else int(H == 0)
    if fam == "win_to_nil":
        return int(A == 0 and H > 0) if sel == "home" else int(H == 0 and A > 0)
    return None


def _outcome_htft(key: str, row: pd.Series) -> Optional[int]:
    k = parse_key(key)
    ht, ft, h2 = _goals(row, "ht"), _goals(row, "ft"), _goals(row, "2h")
    fam, sel = k["family"], k["side"]
    if fam == "ht_ft":
        if ht is None or ft is None:
            return None
        res = lambda g: "1" if g[0] > g[1] else "2" if g[0] < g[1] else "X"  # noqa: E731
        return int(f"{res(ht)}/{res(ft)}" == sel)
    if fam == "both_halves":
        if ht is None or h2 is None:
            return None
        return int(ht[0] > ht[1] and h2[0] > h2[1]) if sel == "home" else int(ht[0] < ht[1] and h2[0] < h2[1])
    if fam == "goal_both_halves":
        if ht is None or h2 is None:
            return None
        return int(sum(ht) > 0 and sum(h2) > 0)
    return None


def outcome(market_key: str, home_row: pd.Series) -> Optional[int]:
    """1 si el mercado se cumplió, 0 si no, None si es nulo (push), falta el dato o la clave no se sabe liquidar."""
    try:
        if market_key.startswith("player."):
            return None
        period = market_key.split(".")[0]
        if period == "count":
            return _outcome_count(market_key, home_row)
        if period == "htft":
            return _outcome_htft(market_key, home_row)
        if period in ("ft", "ht", "2h"):
            return _outcome_goals(market_key, home_row)
    except (KeyError, ValueError, TypeError, IndexError):
        return None
    return None


# ----------------------------------------------------------------------------- registro

def log_predictions(match_id: Optional[int], fixture_date, home_name: str, away_name: str,
                    markets: pd.DataFrame, value: pd.DataFrame, is_scheduled: bool) -> int:
    """Guarda los mercados rankeados y los que tienen cuota. Re-analizar reemplaza lo no liquidado del partido."""
    from db.database import engine_gold

    if not is_scheduled or match_id is None or markets is None or markets.empty:
        return 0
    mez = markets[markets["variant"] == "mezcla"].drop_duplicates("market_key")
    has_value = value is not None and not value.empty
    priced = set(value["market_key"]) if has_value else set()
    ranked = mez["ranked"].eq(True) if "ranked" in mez.columns else pd.Series(False, index=mez.index)
    mez = mez[ranked | mez["market_key"].isin(priced)]
    if mez.empty:
        return 0
    extra = value.set_index("market_key") if has_value else pd.DataFrame()
    now, date_text = _now(), _clean(fixture_date)
    rows = []
    for r in mez.itertuples(index=False):
        e = extra.loc[r.market_key] if r.market_key in priced else None
        pick = lambda col: _clean(e[col]) if e is not None and col in e.index else None  # noqa: E731
        rows.append({
            "match_id": int(match_id), "market_key": r.market_key, "label": _clean(r.label),
            "family": _clean(r.family), "period": _clean(r.period), "prob": _clean(r.prob),
            "p05": _clean(getattr(r, "p05", None)), "p95": _clean(getattr(r, "p95", None)),
            "tier": _clean(getattr(r, "tier", None)), "odd": pick("odd"), "house": pick("house"),
            "fair_market": pick("fair_market"), "flag": pick("flag"), "created_at": now,
            "home_name": home_name, "away_name": away_name, "fixture_date": date_text,
        })
    sql = text(
        "INSERT OR REPLACE INTO prediction_log (match_id, market_key, label, family, period, prob, p05, p95, tier, odd, "
        "house, fair_market, flag, created_at, home_name, away_name, fixture_date, outcome, settled_at) VALUES "
        "(:match_id, :market_key, :label, :family, :period, :prob, :p05, :p95, :tier, :odd, :house, :fair_market, :flag, "
        ":created_at, :home_name, :away_name, :fixture_date, NULL, NULL)"
    )
    with engine_gold.begin() as conn:
        conn.execute(text("DELETE FROM prediction_log WHERE match_id = :m AND settled_at IS NULL"), {"m": int(match_id)})
        conn.execute(sql, rows)
    return len(rows)


def log_odds_snapshot(match_id: Optional[int], odds: Optional[pd.DataFrame]) -> int:
    """Agrega las cuotas mapeadas actuales (solo inserta). Devuelve las filas escritas."""
    from db.database import engine_gold

    if match_id is None or odds is None or odds.empty:
        return 0
    od = odds[odds["mapped"].eq(True) & odds["market_key"].notna() & odds["odd"].notna()]
    if od.empty:
        return 0
    last = pd.read_sql(text("SELECT house, market_key, odd FROM odds_snapshot WHERE match_id = :m ORDER BY fetched_at, id"),
                       engine_gold, params={"m": int(match_id)})
    latest = {(r.house, r.market_key): r.odd for r in last.itertuples(index=False)}
    od = od[[latest.get((r.house, r.market_key)) != float(r.odd) for r in od.itertuples(index=False)]]
    if od.empty:
        return 0
    now = _now()
    rows = [{"m": int(match_id), "h": r.house, "k": r.market_key, "o": float(r.odd), "t": now}
            for r in od.itertuples(index=False)]
    with engine_gold.begin() as conn:
        conn.execute(text("INSERT INTO odds_snapshot (match_id, house, market_key, odd, fetched_at) "
                          "VALUES (:m, :h, :k, :o, :t)"), rows)
    return len(rows)


def odds_movement(match_id: int) -> pd.DataFrame:
    """Primera y última cuota observada por (mercado, casa); `change_pct` en porcentaje."""
    from db.database import engine_gold

    cols = ["market_key", "house", "first_odd", "last_odd", "change_pct"]
    snap = pd.read_sql(text("SELECT market_key, house, odd, fetched_at, id FROM odds_snapshot WHERE match_id = :m "
                            "ORDER BY fetched_at, id"), engine_gold, params={"m": int(match_id)})
    if snap.empty:
        return pd.DataFrame(columns=cols)
    g = snap.groupby(["market_key", "house"], sort=True)["odd"]
    out = pd.DataFrame({"first_odd": g.first(), "last_odd": g.last()}).reset_index()
    out["change_pct"] = (out["last_odd"] / out["first_odd"] - 1.0) * 100.0
    return out[cols]


# ----------------------------------------------------------------------------- liquidación

def settle_pending() -> int:
    """Liquida filas del registro cuyo partido ya está en Gold (fila local). Devuelve filas liquidadas."""
    from db.database import engine_gold

    with engine_gold.connect() as conn:
        pending = conn.execute(text("SELECT DISTINCT match_id FROM prediction_log WHERE settled_at IS NULL")).scalars().all()
    if not pending:
        return 0
    stmt = text("SELECT * FROM fact_team_match WHERE is_home = 1 AND match_id IN :ids").bindparams(
        bindparam("ids", expanding=True))
    homes = pd.read_sql(stmt, engine_gold, params={"ids": [int(m) for m in pending]})
    homes = homes.drop_duplicates("match_id")
    homes = homes[homes["goals_for"].notna() & homes["goals_against"].notna()].set_index("match_id")
    if homes.empty:
        return 0
    ids = [int(m) for m in homes.index]
    stmt = text("SELECT match_id, market_key FROM prediction_log WHERE settled_at IS NULL AND match_id IN :ids").bindparams(
        bindparam("ids", expanding=True))
    keys = pd.read_sql(stmt, engine_gold, params={"ids": ids})
    now = _now()
    updates = [{"o": outcome(r.market_key, homes.loc[r.match_id]), "t": now, "m": int(r.match_id), "k": r.market_key}
               for r in keys.itertuples(index=False)]
    with engine_gold.begin() as conn:
        conn.execute(text("UPDATE prediction_log SET outcome = :o, settled_at = :t WHERE match_id = :m AND market_key = :k"),
                     updates)
    return len(updates)


# ----------------------------------------------------------------------------- exportar / importar

def load_log() -> pd.DataFrame:
    from db.database import engine_gold

    return pd.read_sql(text(f"SELECT {', '.join(LOG_COLUMNS)} FROM prediction_log ORDER BY match_id, market_key"),
                       engine_gold)


def import_log(df: pd.DataFrame) -> int:
    """Inserta o reemplaza filas del registro (clave match_id + market_key). Devuelve filas procesadas."""
    from db.database import engine_gold

    if df is None or df.empty or not {"match_id", "market_key", "prob"} <= set(df.columns):
        return 0
    rows = []
    for rec in df.to_dict("records"):
        if pd.isna(rec.get("match_id")) or pd.isna(rec.get("market_key")):
            continue
        row = {c: _clean(rec.get(c)) for c in LOG_COLUMNS}
        row["match_id"] = int(row["match_id"])
        if row["outcome"] is not None:
            row["outcome"] = int(row["outcome"])
        rows.append(row)
    if not rows:
        return 0
    sql = text(f"INSERT OR REPLACE INTO prediction_log ({', '.join(LOG_COLUMNS)}) "
               f"VALUES ({', '.join(':' + c for c in LOG_COLUMNS)})")
    with engine_gold.begin() as conn:
        conn.execute(sql, rows)
    return len(rows)


# ----------------------------------------------------------------------------- calibración

def _roi(outcome_s: pd.Series, odd: pd.Series) -> float:
    ok = odd.notna() & (pd.to_numeric(odd, errors="coerce") > 0)
    return float((outcome_s[ok] * odd[ok] - 1.0).mean()) if ok.any() else float("nan")


def calibration(log: pd.DataFrame, bins: int = 5) -> dict:
    """Brier, log loss, curva de calibración y rendimiento por familia y por etiqueta (solo filas liquidadas)."""
    bin_cols = ["bin_low", "bin_high", "n", "expected", "observed"]
    fam_cols, flag_cols = ["family", "n", "hit_rate", "avg_prob", "roi"], ["flag", "n", "hit_rate", "roi"]
    empty = {"n": 0, "brier": None, "log_loss": None, "bins": pd.DataFrame(columns=bin_cols),
             "by_family": pd.DataFrame(columns=fam_cols), "by_flag": pd.DataFrame(columns=flag_cols)}
    if log is None or log.empty:
        return empty
    df = log.copy()
    df["outcome"] = pd.to_numeric(df["outcome"], errors="coerce")
    df["prob"] = pd.to_numeric(df["prob"], errors="coerce")
    df = df[df["outcome"].isin([0, 1]) & df["prob"].notna()].reset_index(drop=True)
    if df.empty:
        return empty
    p, y = df["prob"].clip(0, 1), df["outcome"]
    pc = p.clip(_EPS, 1 - _EPS)
    brier = float(((p - y) ** 2).mean())
    logloss = float(-(y * np.log(pc) + (1 - y) * np.log(1 - pc)).mean())

    edges = np.linspace(0.0, 1.0, bins + 1)
    idx = np.minimum((p.to_numpy() * bins).astype(int), bins - 1)
    rows = []
    for b in range(bins):
        m = idx == b
        if m.any():
            rows.append({"bin_low": float(edges[b]), "bin_high": float(edges[b + 1]), "n": int(m.sum()),
                         "expected": float(p[m].mean()), "observed": float(y[m].mean())})
    odd = pd.to_numeric(df["odd"], errors="coerce") if "odd" in df.columns else pd.Series(np.nan, index=df.index)
    df["_odd"] = odd

    def summarize(group_col: str, with_prob: bool) -> pd.DataFrame:
        recs = []
        for key, g in df.groupby(group_col, dropna=False, sort=True):
            rec = {group_col: key, "n": len(g), "hit_rate": float(g["outcome"].mean())}
            if with_prob:
                rec["avg_prob"] = float(g["prob"].mean())
            rec["roi"] = _roi(g["outcome"], g["_odd"])
            recs.append(rec)
        return pd.DataFrame(recs, columns=fam_cols if with_prob else flag_cols)

    df["family"] = df["family"].fillna("sin familia") if "family" in df.columns else "sin familia"
    df["flag"] = df["flag"].fillna("Sin cuota") if "flag" in df.columns else "Sin cuota"
    return {"n": len(df), "brier": brier, "log_loss": logloss, "bins": pd.DataFrame(rows, columns=bin_cols),
            "by_family": summarize("family", True), "by_flag": summarize("flag", False)}
