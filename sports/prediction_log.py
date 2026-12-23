"""Registro de predicciones NBA/NHL para la prueba B (modelo vs casa): cada exportación guarda la predicción del
modelo, la cuota, la hora y la versión del modelo; el resultado se cruza después con Gold. La prueba cuenta 200 partidos
liquidados POR VERSIÓN (no se mezclan antes y después de una corrección) y, si un partido se exportó varias veces, solo
la última exportación anterior al inicio."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, Optional

import numpy as np
import pandas as pd
from sqlalchemy import inspect, text

from sports.odds_store import _iso, _local_engine
from sports.remote import read_all_team_games, remote_engine, remote_table

TABLE = "prediction_log"
TARGET_GAMES = 200
COLUMNS = ["created_at", "game_id", "start_utc", "family", "scope", "side", "line", "model", "fair", "mix",
           "best_odds", "best_house", "n", "price_label", "odds_fetched_at", "model_version", "column", "excluded", "w"]


def _target(cfg):
    eng = remote_engine()
    return (eng, remote_table(cfg, TABLE)) if eng is not None else (_local_engine(cfg), TABLE)


def log_predictions(cfg, game_id: int, start_utc, rows: Iterable[dict], price_label: str, odds_fetched_at,
                    now: Optional[datetime] = None, version: Optional[str] = None, excluded: Optional[str] = None) -> int:
    """Guarda las filas con probabilidad del modelo (las «sin modelo» no). Devuelve cuántas guardó. `excluded` (motivo)
    = se guarda pero no cuenta para la prueba de 200 partidos (p. ej. «datos desactualizados»)."""
    keep = [r for r in rows if r.get("model") is not None]
    if not keep:
        return 0
    df = pd.DataFrame(keep)
    df["created_at"] = _iso(now or datetime.now(timezone.utc))
    df["game_id"] = int(game_id)
    df["start_utc"] = _iso(start_utc)
    df["price_label"] = price_label
    df["odds_fetched_at"] = _iso(odds_fetched_at)
    df["model_version"] = version or str(cfg.raw["dossier"]["model_version"])
    df["excluded"] = excluded
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = None
    eng, table = _target(cfg)
    _ensure_columns(eng, table)
    df[COLUMNS].to_sql(table, eng, if_exists="append", index=False)
    return len(df)


def _ensure_columns(eng, table: str) -> None:
    """Tablas creadas antes de la versión del modelo: añade las columnas que falten (filas viejas = «sin versión»)."""
    if not inspect(eng).has_table(table):
        return
    have = {c["name"] for c in inspect(eng).get_columns(table)}
    with eng.begin() as conn:
        for c in ("model_version", "column", "excluded"):
            if c not in have:
                conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{c}" TEXT'))
        if "w" not in have:
            conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "w" DOUBLE PRECISION'))


def exclude_game(cfg, game_id: int, reason: str) -> int:
    """Marca todas las predicciones guardadas de un partido como excluidas de la prueba (no se borran)."""
    eng, table = _target(cfg)
    if not inspect(eng).has_table(table):
        return 0
    _ensure_columns(eng, table)
    from db import read_cache

    read_cache.clear()                        # cambia filas sin cambiar su número
    with eng.begin() as conn:
        return conn.execute(text(f'UPDATE "{table}" SET excluded = :r WHERE game_id = :g'),
                            {"r": str(reason), "g": int(game_id)}).rowcount


def scored_log(log: pd.DataFrame) -> pd.DataFrame:
    """Por partido y versión, solo la última exportación anterior al inicio (las posteriores no cuentan). Si alguna tuvo
    cuotas, la última con cuotas: una consulta fallida no reemplaza a un análisis que se puede comparar con el mercado."""
    if log.empty:
        return log
    t = log.copy()
    if "excluded" in t:                        # exportaciones de prueba o con datos desactualizados: no cuentan
        t = t[t["excluded"].isna()]
        if t.empty:
            return t
    t["model_version"] = t["model_version"].fillna("sin versión") if "model_version" in t else "sin versión"
    created, start = pd.to_datetime(t["created_at"], utc=True), pd.to_datetime(t["start_utc"], utc=True)
    t = t[created < start]
    if t.empty:
        return t
    if "best_odds" in t:
        priced = t["best_odds"].notna().groupby([t["game_id"], t["model_version"], t["created_at"]]).transform("any")
        ever = priced.groupby([t["game_id"], t["model_version"]]).transform("any")
        t = t[priced | ~ever]
    last = t.groupby(["game_id", "model_version"])["created_at"].transform("max")
    return t[t["created_at"] == last].reset_index(drop=True)


def _results(cfg) -> pd.DataFrame:
    c = cfg.raw["compare"]
    tg = read_all_team_games(cfg)
    if tg.empty:
        return pd.DataFrame(columns=["game_id", "hf", "af", "hr", "ar"])
    home = tg[tg["is_home"].astype(float) == 1]
    out = pd.DataFrame({"game_id": home["game_id"].astype(int), "hf": home[c["score_final"][0]],
                        "af": home[c["score_final"][1]], "hr": home[c["score_reg"][0]], "ar": home[c["score_reg"][1]]})
    return out.dropna()


def _won(r) -> Optional[float]:
    if r.scope not in ("game", "regulation") or pd.isna(r.hf):
        return np.nan
    h, a = (r.hf, r.af) if r.scope == "game" else (r.hr, r.ar)
    line = None if pd.isna(r.line) else float(r.line)
    if r.family in ("moneyline", "match_3way"):
        return float({"home": h > a, "away": a > h, "draw": h == a}[r.side])
    if r.family == "spread" and line is not None:
        diff = (h - a if r.side == "home" else a - h) + line
        return np.nan if diff == 0 else float(diff > 0)
    if r.family in ("total", "team_total_home", "team_total_away") and line is not None:
        v = h + a if r.family == "total" else h if r.family == "team_total_home" else a
        return np.nan if v == line else float(v > line if r.side == "over" else v < line)
    return np.nan


def read_log(cfg, settle: bool = False) -> pd.DataFrame:
    eng, table = _target(cfg)
    if not inspect(eng).has_table(table):
        return pd.DataFrame(columns=COLUMNS)
    from db import read_cache

    log = read_cache.read(eng, f'SELECT * FROM "{table}"', f'SELECT COUNT(*), MAX(created_at) FROM "{table}"')
    if settle and not log.empty:
        log = log.merge(_results(cfg), on="game_id", how="left")
        log["won"] = [_won(r) for r in log.itertuples(index=False)]
    return log


def _utc(value) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def evidence_rows(cfg) -> pd.DataFrame:
    """Predicciones liquidadas con cuota, para calcular w (`core.mixing`). Una familia cuyo cálculo cambió sin cambiar
    la versión del modelo (`[dossier] evidence_from`: familia -> fecha y hora UTC) solo cuenta lo exportado desde
    entonces: lo registrado con el cálculo anterior no decide su peso ni su filtro. Las demás cuentan todo."""
    from core import mixing

    log = scored_log(read_log(cfg, settle=True))
    if log.empty or "won" not in log:
        return pd.DataFrame(columns=mixing.ROW_COLUMNS)
    d = log[log["won"].notna() & log["fair"].notna() & log["best_odds"].notna()]
    d = d.sort_values("created_at").drop_duplicates(["game_id", "family", "scope", "side", "line"], keep="last")
    d = d[~(d["side"].isin(["away", "under"]) & d["family"].ne("match_3way"))]       # un lado por mercado
    out = pd.DataFrame({"family": d["family"].map(lambda f: mixing.group(cfg.key, f)), "match_id": d["game_id"],
                        "known_at": d["start_utc"], "model": d["model"], "fair": d["fair"], "y": d["won"]},
                       columns=mixing.ROW_COLUMNS)
    since = {f: _utc(at) for f, at in (cfg.raw["dossier"].get("evidence_from") or {}).items()}
    if not since:
        return out
    made = pd.to_datetime(d["created_at"], utc=True)
    return out[[f not in since or at >= since[f] for f, at in zip(out["family"], made)]]


def progress(cfg) -> dict:
    """Versión actual del modelo: partidos con predicción (`games_logged`) y con resultado (`games_settled`); `ready` a
    los 200. `by_version` da lo mismo para cada versión registrada (nunca se suman entre versiones)."""
    version = str(cfg.raw["dossier"]["model_version"])
    log = scored_log(read_log(cfg, settle=True))
    by = {}
    if not log.empty:
        for v, g in log.groupby("model_version"):
            settled = int(g.loc[g["hf"].notna(), "game_id"].nunique()) if "hf" in g else 0
            by[str(v)] = {"games_logged": int(g["game_id"].nunique()), "games_settled": settled}
    cur = by.get(version, {"games_logged": 0, "games_settled": 0})
    return {**cur, "version": version, "target": TARGET_GAMES, "ready": cur["games_settled"] >= TARGET_GAMES,
            "by_version": by}
