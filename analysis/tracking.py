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
from core.market_key import split_market_key

LOG_COLUMNS = ["match_id", "market_key", "label", "family", "period", "prob", "p05", "p95", "tier", "odd", "house",
               "fair_market", "flag", "created_at", "home_name", "away_name", "fixture_date", "outcome", "settled_at",
               "model_version", "w"]
_COUNT_BASES = {"sot": "shots_on_target", "shots": "total_shots", "corners": "corners", "fouls": "fouls",
                "cards": "card_points"}
RED_CARD_POINTS = 2.0
_SUFFIXES = ("_ht", "_2h")
_EPS = 1e-12


def _tracking_engine():
    """Base del registro: Postgres externa (Neon) si está configurada, si no Gold (ver `db.database`)."""
    from db import database

    return database.engine_tracking


def _delete_keys(conn, rows) -> None:
    """Borra las filas con la misma clave (match_id, market_key) antes de insertar: reemplazo válido en SQLite y Postgres."""
    keys = {(int(r["match_id"]), str(r["market_key"])) for r in rows}
    if keys:
        conn.execute(text("DELETE FROM prediction_log WHERE match_id = :m AND market_key = :k"),
                     [{"m": m, "k": k} for m, k in keys])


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
    if fam == "cards" and (h is None or a is None):  # fila sin la columna derivada: amarillas + 2 × rojas
        pts = []
        for side in ("for", "against"):
            y = _num(row, f"yellow_cards{suffix}_{side}")
            red = f"red_cards{suffix}_{side}"
            r = _num(row, red) if red in row.index else 0.0      # columna presente sin dato: no se liquida
            pts.append(None if y is None or r is None else y + RED_CARD_POINTS * r)
        h, a = pts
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
        both = sum(ht) > 0 and sum(h2) > 0
        return int(both) if sel == "yes" else int(not both)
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

VALUE_FLAGS = ("Valor firme", "Valor posible")
SIDE_FLAGS = VALUE_FLAGS + ("Sin prueba",)      # el lado al que apunta el cálculo, haya pasado o no la familia su prueba


def _log_group(market_key: str) -> tuple:
    """(grupo de mercado, varias salidas). Los lados de un mismo mercado comparten grupo; los mercados de 3 o más
    salidas (1X2, doble oportunidad, "más X", hándicap 3 vías, descanso/final) se marcan como varias salidas."""
    if market_key.startswith("player."):
        return market_key, False
    try:
        k = parse_key(market_key)
    except (IndexError, ValueError):
        return market_key, False
    period, fam = k["period"], k["family"]
    if period == "htft" and fam == "ht_ft":
        return "htft.ht_ft", True
    if period == "htft" and fam == "goal_both_halves":
        return "htft.goal_both_halves", False
    if fam in ("1x2", "dc") or fam.endswith("_1x2") or "_1x2_" in fam:
        return f"{period}.{fam}", True
    if fam == "h3w":
        return f"{period}.h3w.{k['line']:g}", True
    if fam == "dnb":
        return f"{period}.dnb", False
    if fam == "ah":
        return f"{period}.ah.{k['line']:g}", False
    if k["side"] in ("over", "under", "yes", "no"):
        line = f".{k['line']:g}" if k["line"] is not None else ""
        return f"{period}.{fam}{line}", False
    return market_key, False


def select_log_rows(markets: pd.DataFrame, value: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Filas mezcla a registrar: un lado por mercado (I-5).

    Entra todo mercado con algún lado rankeado o con cuota. Mercado de dos lados: el lado con valor (firme, posible o
    «Sin prueba», que es el mismo cálculo en una familia que aún no ha pasado su prueba) si lo hay; si no, el más
    probable (prob >= 0.5). Mercado de varias salidas: la más probable más cualquier salida con valor. Así n cuenta
    opiniones, no los dos lados complementarios de cada línea.
    """
    if markets is None or markets.empty:
        return pd.DataFrame(columns=getattr(markets, "columns", []))
    mez = markets[markets["variant"] == "mezcla"].drop_duplicates("market_key").copy()
    has_value = value is not None and not value.empty
    priced = set(value["market_key"]) if has_value else set()
    flagged = set(value.loc[value["flag"].isin(SIDE_FLAGS), "market_key"]) if has_value and "flag" in value.columns else set()
    ranked = mez["ranked"].eq(True) if "ranked" in mez.columns else pd.Series(False, index=mez.index)
    mez["_cand"] = ranked | mez["market_key"].isin(priced)
    groups = mez["market_key"].map(_log_group)
    mez["_group"] = groups.map(lambda g: g[0])
    mez["_multi"] = groups.map(lambda g: g[1])
    mez["_flagged"] = mez["market_key"].isin(flagged)
    mez["_prob"] = pd.to_numeric(mez["prob"], errors="coerce").fillna(-1.0)
    keep = []
    for _, g in mez.groupby("_group", sort=False):
        if not g["_cand"].any():
            continue
        top = g["_prob"].idxmax()
        if g["_multi"].iloc[0]:
            keep += sorted(set([top]) | set(g.index[g["_flagged"]]))
        elif g["_flagged"].any():
            keep += list(g.index[g["_flagged"]])
        else:
            keep.append(top)
    out = mez.loc[sorted(set(keep))]
    return out.drop(columns=["_cand", "_group", "_multi", "_flagged", "_prob"])


def log_predictions(match_id: Optional[int], fixture_date, home_name: str, away_name: str,
                    markets: pd.DataFrame, value: pd.DataFrame, is_scheduled: bool, version: Optional[str] = None) -> int:
    """Guarda un lado por mercado (ver `select_log_rows`) de los mercados rankeados y los que tienen cuota.
    Re-analizar reemplaza lo no liquidado del partido, salvo que ahora no haya ninguna cuota y lo guardado sí la tenga: sin
    cuota no se puede comparar con el mercado, así que se conserva lo anterior (devuelve 0)."""
    if not is_scheduled or match_id is None or markets is None or markets.empty:
        return 0
    has_value = value is not None and not value.empty
    priced = set(value["market_key"]) if has_value else set()
    mez = select_log_rows(markets, value)
    if mez.empty:
        return 0
    extra = value.drop_duplicates("market_key").set_index("market_key") if has_value else pd.DataFrame()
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
            "home_name": home_name, "away_name": away_name, "fixture_date": date_text, "version": version, "w": pick("w"),
        })
    sql = text(
        "INSERT INTO prediction_log (match_id, market_key, label, family, period, prob, p05, p95, tier, odd, "
        "house, fair_market, flag, created_at, home_name, away_name, fixture_date, outcome, settled_at, model_version, w) VALUES "
        "(:match_id, :market_key, :label, :family, :period, :prob, :p05, :p95, :tier, :odd, :house, :fair_market, :flag, "
        ":created_at, :home_name, :away_name, :fixture_date, NULL, NULL, :version, :w)"
    )
    with _tracking_engine().begin() as conn:
        if all(r["odd"] is None for r in rows) and conn.execute(
                text("SELECT COUNT(*) FROM prediction_log WHERE match_id = :m AND settled_at IS NULL AND odd IS NOT NULL"),
                {"m": int(match_id)}).scalar():
            return 0
        conn.execute(text("DELETE FROM prediction_log WHERE match_id = :m AND settled_at IS NULL"), {"m": int(match_id)})
        _delete_keys(conn, rows)
        conn.execute(sql, rows)
    return len(rows)


def version_number(version) -> int:
    """futbol-v7 → 7; sin versión guardada → 0."""
    tail = str(version or "").rpartition("-v")[2]
    return int(tail) if tail.isdigit() else 0


def evidence_rows(log: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Predicciones liquidadas con cuota, para calcular w (`core.mixing`). Cuentan en el día del partido. Una familia cuyo
    cálculo cambió (`evidence_since` en `football.toml`) empieza de cero en esa versión."""
    from analysis.selection_football import football_cfg
    from core import mixing

    log = load_log() if log is None else log
    if log is None or log.empty:
        return pd.DataFrame(columns=mixing.ROW_COLUMNS)
    d = log[log["outcome"].notna() & log["fair_market"].notna() & log["odd"].notna() & log["fixture_date"].notna()]
    day = pd.to_datetime(d["fixture_date"], errors="coerce").dt.tz_localize("America/Bogota").dt.tz_convert("UTC")
    out = pd.DataFrame({"family": [mixing.group("football", f, k) for f, k in zip(d["family"], d["market_key"])],
                        "match_id": d["match_id"], "known_at": day, "model": d["prob"], "fair": d["fair_market"],
                        "y": d["outcome"]}, columns=mixing.ROW_COLUMNS)
    since = football_cfg().raw["dossier"].get("evidence_since", {})
    versions = d["model_version"] if "model_version" in d else [None] * len(d)
    return out[[version_number(v) >= version_number(since.get(f)) for f, v in zip(out["family"], versions)]]


BETTABLE_SQL = "house IN ('Rushbet', 'BetPlay')"      # en `odds_snapshot` también está bwin, que es solo referencia


def log_odds_snapshot(match_id: Optional[int], odds: Optional[pd.DataFrame], only_changes: bool = True) -> int:
    """Agrega las cuotas mapeadas actuales (solo inserta). Devuelve las filas escritas. `only_changes=False` guarda
    también las que no cambiaron: así queda constancia de que ese era el precio al cierre."""
    if match_id is None or odds is None or odds.empty:
        return 0
    od = odds[odds["mapped"].eq(True) & odds["market_key"].notna() & odds["odd"].notna()]
    if od.empty:
        return 0
    if only_changes:
        last = pd.read_sql(text("SELECT house, market_key, odd FROM odds_snapshot WHERE match_id = :m ORDER BY fetched_at, id"),
                           _tracking_engine(), params={"m": int(match_id)})
        latest = {(r.house, r.market_key): r.odd for r in last.itertuples(index=False)}
        od = od[[latest.get((r.house, r.market_key)) != float(r.odd) for r in od.itertuples(index=False)]]
    if od.empty:
        return 0
    now = _now()
    rows = [{**split_market_key(r.market_key), "m": int(match_id), "h": r.house, "k": r.market_key, "o": float(r.odd), "t": now}
            for r in od.itertuples(index=False)]
    with _tracking_engine().begin() as conn:
        conn.execute(text("INSERT INTO odds_snapshot (match_id, house, market_key, period, line, odd, fetched_at) "
                          "VALUES (:m, :h, :k, :period, :line, :o, :t)"), rows)
    return len(rows)


def fill_snapshot_lines(engine) -> int:
    """Periodo y línea de las cuotas guardadas antes de tener esas columnas, o unidas desde otra base. Devuelve cuántas."""
    groups: dict = {}
    update = text("UPDATE odds_snapshot SET period = :p, line = :l WHERE period IS NULL AND market_key IN :keys"
                  ).bindparams(bindparam("keys", expanding=True))
    with engine.begin() as conn:
        for key in conn.execute(text("SELECT DISTINCT market_key FROM odds_snapshot WHERE period IS NULL")).scalars().all():
            d = split_market_key(key)
            if d["period"]:
                groups.setdefault((d["period"], d["line"]), []).append(key)
        return sum(conn.execute(update, {"p": period, "l": line, "keys": keys}).rowcount
                   for (period, line), keys in groups.items())


def log_reference(match_id: Optional[int], reference: Optional[pd.DataFrame], only_changes: bool = True) -> int:
    """Guarda las cuotas de bwin («bwin») y su apertura («bwin:apertura», sin hora real). Solo cambios."""
    if reference is None or reference.empty:
        return 0
    opening = reference.dropna(subset=["opening"]).assign(house=lambda d: d["house"] + ":apertura", odd=lambda d: d["opening"])
    return (log_odds_snapshot(match_id, reference.assign(mapped=True), only_changes)
            + log_odds_snapshot(match_id, opening.assign(mapped=True)))      # la apertura no cambia: una sola vez


def odds_history(match_id: int) -> pd.DataFrame:
    """Cuotas guardadas de Rushbet y BetPlay de un partido (casa, mercado, cuota y hora). bwin es solo referencia."""
    return pd.read_sql(text(f"SELECT house, market_key, odd, fetched_at FROM odds_snapshot WHERE match_id = :m AND {BETTABLE_SQL}"),
                       _tracking_engine(), params={"m": int(match_id)})


def odds_movement(match_id: int) -> pd.DataFrame:
    """Primera y última cuota observada por (mercado, casa); `change_pct` en porcentaje."""
    cols = ["market_key", "house", "first_odd", "last_odd", "change_pct"]
    snap = pd.read_sql(text(f"SELECT market_key, house, odd, fetched_at, id FROM odds_snapshot WHERE match_id = :m AND {BETTABLE_SQL} "
                            "ORDER BY fetched_at, id"), _tracking_engine(), params={"m": int(match_id)})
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

    with _tracking_engine().connect() as conn:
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
    keys = pd.read_sql(stmt, _tracking_engine(), params={"ids": ids})
    now = _now()
    try:
        pstats = _player_stats(ids) if keys["market_key"].str.startswith("player.").any() else {}
    except Exception:  # noqa: BLE001 - sin planilla de jugadores, sus filas quedan nulas
        pstats = {}

    def _settle(match_id, key):
        if key.startswith("player."):
            parts = key.split(".")
            return player_outcome(key, pstats.get((int(match_id), ".".join(parts[2:-1]))))
        return outcome(key, homes.loc[match_id])

    updates = [{"o": _settle(r.match_id, r.market_key), "t": now, "m": int(r.match_id), "k": r.market_key}
               for r in keys.itertuples(index=False)]
    with _tracking_engine().begin() as conn:
        conn.execute(text("UPDATE prediction_log SET outcome = :o, settled_at = :t WHERE match_id = :m AND market_key = :k"),
                     updates)
    return len(updates)


# ----------------------------------------------------------------------------- jugadores y cuota de cierre

_PLAYER_STAT = {"goal": ("goals",), "shots": ("total_shots",), "sot": ("shots_on_target",), "fouls": ("fouls_committed",),
                "card": ("yellow_cards", "red_cards")}


def player_outcome(market_key: str, stats: Optional[dict]) -> Optional[int]:
    """Liquida `player.<tipo>.<nombre>.<n>` con las estadísticas del jugador en el partido. None (nula) si no jugó,
    no aparece en la planilla o no se conoce esa estadística."""
    parts = str(market_key).split(".")
    if len(parts) < 4 or parts[0] != "player" or parts[1] not in _PLAYER_STAT or not stats:
        return None
    minutes = pd.to_numeric(stats.get("minutes_played"), errors="coerce")
    if not np.isfinite(minutes) or minutes <= 0:
        return None
    try:
        n = int(float(parts[-1]))
    except ValueError:
        return None
    values = [pd.to_numeric(stats.get(c), errors="coerce") for c in _PLAYER_STAT[parts[1]]]
    if any(pd.isna(v) for v in values):
        return None
    return int(sum(float(v) for v in values) >= n)


def _player_stats(match_ids) -> dict:
    """{(match_id, nombre normalizado): estadísticas} de los partidos dados."""
    from analysis.odds import normalize_player
    from db.database import engine_gold

    if not match_ids:
        return {}
    stmt = text("SELECT fp.match_id, dp.player_name, fp.minutes_played, fp.goals, fp.total_shots, fp.shots_on_target, "
                "fp.fouls_committed, fp.yellow_cards, fp.red_cards FROM fact_player_match fp JOIN dim_player dp ON dp.player_id = fp.player_id "
                "WHERE fp.match_id IN :ids").bindparams(bindparam("ids", expanding=True))
    df = pd.read_sql(stmt, engine_gold, params={"ids": [int(m) for m in match_ids]})
    out = {}
    for rec in df.to_dict("records"):
        name = rec.get("player_name")
        if isinstance(name, str):
            out[(int(rec["match_id"]), normalize_player(name))] = rec
    return out


CLOSING_COLUMNS = ["family", "n", "avg_clv", "beat_close", "avg_taken", "avg_close"]


def closing_line(log: pd.DataFrame) -> pd.DataFrame:
    """Primera cuota guardada contra la última del mismo mercado y casa (la de cierre si se reconsultó cerca del
    inicio), para las filas del registro. Se usa la primera consulta y no la cuota del registro porque re-analizar
    reemplaza esta por la más reciente. `avg_clv` = primera / cierre − 1 (positivo = el primer precio era mejor que
    el cierre); `beat_close` = fracción de filas con mejor precio que el cierre. Solo mercados con dos consultas o más."""
    empty = pd.DataFrame(columns=CLOSING_COLUMNS)
    if log is None or log.empty or "odd" not in log.columns:
        return empty
    taken = log[pd.to_numeric(log["odd"], errors="coerce") > 1].copy()
    if taken.empty:
        return empty
    try:
        stmt = text("SELECT match_id, house, market_key, odd, fetched_at, id FROM odds_snapshot WHERE match_id IN :ids "
                    "ORDER BY fetched_at, id").bindparams(bindparam("ids", expanding=True))
        snap = pd.read_sql(stmt, _tracking_engine(), params={"ids": [int(m) for m in taken["match_id"].unique()]})
    except Exception:  # noqa: BLE001 - sin tabla de cuotas no hay cierre
        return empty
    if snap.empty:
        return empty
    g = snap.groupby(["match_id", "house", "market_key"], sort=False)
    last = g.agg(first=("odd", "first"), close=("odd", "last"), n_snap=("odd", "size")).reset_index()
    m = taken.merge(last[last["n_snap"] >= 2], on=["match_id", "house", "market_key"], how="inner")
    if m.empty:
        return empty
    m["odd"] = m["first"]
    m["clv"] = m["odd"] / m["close"] - 1.0
    m["family"] = m["family"].fillna("sin familia")
    recs = [{"family": fam, "n": len(x), "avg_clv": float(x["clv"].mean()), "beat_close": float((x["clv"] > 1e-9).mean()),
             "avg_taken": float(pd.to_numeric(x["odd"]).mean()), "avg_close": float(x["close"].mean())}
            for fam, x in m.groupby("family", sort=True)]
    recs.append({"family": "Todas", "n": len(m), "avg_clv": float(m["clv"].mean()), "beat_close": float((m["clv"] > 1e-9).mean()),
                 "avg_taken": float(pd.to_numeric(m["odd"]).mean()), "avg_close": float(m["close"].mean())})
    return pd.DataFrame(recs, columns=CLOSING_COLUMNS)


# ----------------------------------------------------------------------------- exportar / importar

def load_log() -> pd.DataFrame:
    """Registro completo. En memoria mientras la tabla no cambie: cada clic lo pedía unas cinco veces a la base externa."""
    from db import read_cache

    return read_cache.read(_tracking_engine(),
                           f"SELECT {', '.join(LOG_COLUMNS)} FROM prediction_log ORDER BY match_id, market_key",
                           "SELECT COUNT(*), COUNT(settled_at), COUNT(outcome), MAX(created_at), MAX(settled_at) "
                           "FROM prediction_log")


NO_VERSION = "anteriores al 21/12/2026 (sin versión guardada)"


def by_version(log: pd.DataFrame, current: str) -> pd.DataFrame:
    """Una fila por versión del modelo, la actual primero. Cambiar de versión no borra ni mezcla lo anterior."""
    cols = ["version", "current", "matches", "n", "settled", "priced", "brier_model", "brier_market"]
    if log is None or log.empty:
        return pd.DataFrame([dict(version=current, current=True, matches=0, n=0, settled=0, priced=0, brier_model=None,
                                  brier_market=None)], columns=cols)
    d = log.assign(version=log["model_version"].fillna(NO_VERSION) if "model_version" in log else NO_VERSION)
    rows = []
    for v, g in d.groupby("version"):
        y = pd.to_numeric(g["outcome"], errors="coerce")
        p, m = pd.to_numeric(g["prob"], errors="coerce"), pd.to_numeric(g["fair_market"], errors="coerce")
        ok = y.notna() & p.notna() & m.notna()
        rows.append(dict(version=str(v), current=v == current, matches=int(g["match_id"].nunique()), n=len(g), settled=int(y.notna().sum()),
                         priced=int(ok.sum()), brier_model=float(((p - y)[ok] ** 2).mean()) if ok.any() else None,
                         brier_market=float(((m - y)[ok] ** 2).mean()) if ok.any() else None))
    if current not in set(d["version"]):
        rows.append(dict(version=current, current=True, matches=0, n=0, settled=0, priced=0, brier_model=None, brier_market=None))
    return pd.DataFrame(rows, columns=cols).sort_values(["current", "version"], ascending=[False, False]).reset_index(drop=True)


def import_log(df: pd.DataFrame) -> int:
    """Inserta o reemplaza filas del registro (clave match_id + market_key). Devuelve filas procesadas."""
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
    sql = text(f"INSERT INTO prediction_log ({', '.join(LOG_COLUMNS)}) "
               f"VALUES ({', '.join(':' + c for c in LOG_COLUMNS)})")
    with _tracking_engine().begin() as conn:
        _delete_keys(conn, rows)
        conn.execute(sql, rows)
    from db import read_cache

    read_cache.clear()                    # reemplaza filas sin que cambie su número
    return len(rows)


# ----------------------------------------------------------------------------- calibración

def _roi(outcome_s: pd.Series, odd: pd.Series) -> float:
    ok = odd.notna() & (pd.to_numeric(odd, errors="coerce") > 0)
    return float((outcome_s[ok] * odd[ok] - 1.0).mean()) if ok.any() else float("nan")


FLAG_ORDER = ("Valor firme", "Valor posible", "Sin prueba", "Sin intervalo", "Revisar", "Sin valor", "Sin cuota")  # = value.FLAGS + sin cuota


def _order_flags(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    rank = df["flag"].map(lambda f: FLAG_ORDER.index(f) if f in FLAG_ORDER else len(FLAG_ORDER))
    return df.assign(_r=rank).sort_values(["_r", "flag"], kind="stable").drop(columns="_r").reset_index(drop=True)


def calibration(log: pd.DataFrame, bins: int = 5) -> dict:
    """Brier, log loss, curva de calibración y rendimiento por familia y por etiqueta (solo filas liquidadas).

    `n` = predicciones liquidadas; `n_matches` = partidos distintos entre ellas (las filas de un partido no son
    independientes: el tamaño real de la muestra se parece más a `n_matches`)."""
    bin_cols = ["bin_low", "bin_high", "n", "expected", "observed"]
    fam_cols = ["family", "n", "hit_rate", "avg_prob", "roi", "gap", "brier", "n_market", "brier_model_priced", "brier_market"]
    flag_cols = ["flag", "n", "hit_rate", "roi"]
    empty = {"n": 0, "n_matches": 0, "brier": None, "log_loss": None, "bins": pd.DataFrame(columns=bin_cols),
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
    df["_fair"] = pd.to_numeric(df["fair_market"], errors="coerce") if "fair_market" in df.columns else np.nan

    def summarize(group_col: str, with_prob: bool) -> pd.DataFrame:
        recs = []
        for key, g in df.groupby(group_col, dropna=False, sort=True):
            rec = {group_col: key, "n": len(g), "hit_rate": float(g["outcome"].mean())}
            if with_prob:
                rec["avg_prob"] = float(g["prob"].mean())
                rec["gap"] = rec["hit_rate"] - rec["avg_prob"]            # > 0: el modelo se queda corto en esta familia
                rec["brier"] = float(((g["prob"].clip(0, 1) - g["outcome"]) ** 2).mean())
                priced = g[g["_fair"].notna()]                               # mismas filas para modelo y mercado
                rec["n_market"] = len(priced)
                rec["brier_model_priced"] = float(((priced["prob"].clip(0, 1) - priced["outcome"]) ** 2).mean()) if len(priced) else float("nan")
                rec["brier_market"] = float(((priced["_fair"].clip(0, 1) - priced["outcome"]) ** 2).mean()) if len(priced) else float("nan")
            rec["roi"] = _roi(g["outcome"], g["_odd"])
            recs.append(rec)
        return pd.DataFrame(recs, columns=fam_cols if with_prob else flag_cols)

    df["family"] = df["family"].fillna("sin familia") if "family" in df.columns else "sin familia"
    df["flag"] = df["flag"].fillna("Sin cuota") if "flag" in df.columns else "Sin cuota"
    n_matches = int(df["match_id"].nunique()) if "match_id" in df.columns else 0
    return {"n": len(df), "n_matches": n_matches, "brier": brier, "log_loss": logloss, "bins": pd.DataFrame(rows, columns=bin_cols),
            "by_family": summarize("family", True), "by_flag": _order_flags(summarize("flag", False))}
