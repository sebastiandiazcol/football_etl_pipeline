# analysis/selection_log.py
"""B5: registro de selecciones CON VALOR / DIVERSIÓN.

- Se guarda la última exportación antes del inicio, por partido y versión del modelo (otra exportación la reemplaza).
- Se liquida con el resultado de 365Scores (fila del partido en Gold), igual que el registro de predicciones.
- Tiros y faltas: enlace a Opta y corrección manual para los casos dudosos (`correct_result`, `manual` = 1).
- Informe por mercado, tramo de cuota y columna: apuestas, aciertos, % de acierto y retorno por unidad.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
from sqlalchemy import bindparam, text

from analysis import tracking

OPTA_URL = "https://optaplayerstats.statsperform.com/"
ODDS_BINS = (1.50, 1.80, 2.10, 2.36, 3.51)          # 1.50–1.79, 1.80–2.09, 2.10–2.35, 2.36–3.50
COLUMNS = ["match_id", "model_version", "market_key", "label", "family", "column", "house", "odds", "model", "fair",
           "mix", "value", "cost", "opta_settled", "fetched_at", "kickoff_utc", "home_name", "away_name", "created_at",
           "last_odds", "outcome", "settled_at", "manual", "note"]
_OPTA_KINDS = ("sot", "shots", "fouls")


def _engine():
    from db import database
    from db.models.gold_models import SelectionLog

    eng = database.engine_tracking
    database.BaseGold.metadata.create_all(bind=eng, tables=[SelectionLog.__table__])
    return eng


def _utc(ts) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def _iso(ts) -> Optional[str]:
    return None if ts is None else _utc(ts).strftime("%Y-%m-%dT%H:%M:%SZ")


def _num(x) -> Optional[float]:
    v = pd.to_numeric(x, errors="coerce")
    return None if v is None or not np.isfinite(v) else float(v)


def needs_opta_check(market_key: str) -> bool:
    """Tiros, tiros a puerta y faltas (de equipo o de jugador): se ofrecen el enlace a Opta y la corrección manual."""
    parts = str(market_key).split(".")
    if len(parts) < 2:
        return False
    if parts[0] == "player":
        return parts[1] in _OPTA_KINDS
    if parts[0] == "count":
        return parts[1].split("_")[0] in _OPTA_KINDS
    return False


def record_selections(match_id: int, kickoff_utc, home: str, away: str, selections: List[dict], fetched_at,
                      version: str, now=None) -> int:
    """Guarda las selecciones que pasan (CON VALOR o DIVERSIÓN). Antes del inicio reemplaza lo de esa versión;
    después del inicio no guarda nada. Devuelve filas guardadas."""
    now = _utc(now or datetime.now(timezone.utc))
    if now >= _utc(kickoff_utc):
        return 0
    rows = [dict(match_id=int(match_id), model_version=str(version), market_key=str(s["market_key"]),
                 label=s.get("label"), family=s.get("family"), column=s["column"], house=s.get("house"),
                 odds=_num(s.get("odds")), model=_num(s.get("model")), fair=_num(s.get("fair")), mix=_num(s.get("mix")),
                 value=_num(s.get("value")), cost=_num(s.get("cost")),
                 opta_settled=None if s.get("opta_settled") is None else int(bool(s["opta_settled"])),
                 fetched_at=_iso(fetched_at), kickoff_utc=_iso(kickoff_utc), home_name=home, away_name=away,
                 created_at=_iso(now), last_odds=None, outcome=None, settled_at=None, manual=None, note=None)
            for s in selections if s.get("column") in ("CON VALOR", "DIVERSIÓN")]
    with _engine().begin() as conn:
        conn.execute(text("DELETE FROM selection_log WHERE match_id = :m AND model_version = :v"),
                     {"m": int(match_id), "v": str(version)})
        if rows:
            cols = ", ".join(COLUMNS)
            conn.execute(text(f"INSERT INTO selection_log ({cols}) VALUES ({', '.join(':' + c for c in COLUMNS)})"), rows)
    return len(rows)


def load_log() -> pd.DataFrame:
    with _engine().connect() as conn:
        return pd.read_sql(text("SELECT * FROM selection_log ORDER BY kickoff_utc, match_id, market_key"), conn)


def settle_rows(log: pd.DataFrame, homes: pd.DataFrame, pstats: Dict) -> List[Optional[int]]:
    """Resultado (1 / 0 / None) de cada fila con la fila local del partido (`homes`, índice match_id) y la planilla
    de jugadores. Sin dato: None, nunca 0."""
    out = []
    for r in log.itertuples(index=False):
        key, mid = str(r.market_key), int(r.match_id)
        if key.startswith("player."):
            parts = key.split(".")
            out.append(tracking.player_outcome(key, pstats.get((mid, ".".join(parts[2:-1])))))
        elif mid in homes.index:
            out.append(tracking.outcome(key, homes.loc[mid]))
        else:
            out.append(None)
    return out


def _last_odds(conn, match_id: int, market_key: str, house: Optional[str], kickoff: str) -> Optional[float]:
    """Última cuota guardada antes del inicio (misma casa si se sabe). `odds_snapshot.fetched_at` es ISO UTC sin zona."""
    t = str(kickoff).rstrip("Z")
    sql = ("SELECT odd FROM odds_snapshot WHERE match_id = :m AND market_key = :k AND fetched_at <= :t"
           + (" AND house = :h" if house else "") + " ORDER BY fetched_at DESC LIMIT 1")
    params = {"m": int(match_id), "k": str(market_key), "t": t, **({"h": house} if house else {})}
    row = conn.execute(text(sql), params).fetchone()
    return None if row is None else float(row[0])


def settle_pending() -> int:
    """Liquida las filas sin resultado cuyo partido ya está jugado en Gold (365Scores). No toca las corregidas a mano."""
    from db.database import engine_gold

    eng = _engine()
    with eng.connect() as conn:
        pend = pd.read_sql(text("SELECT match_id, model_version, market_key, house, kickoff_utc FROM selection_log "
                                "WHERE settled_at IS NULL AND (manual IS NULL OR manual = 0)"), conn)
    if pend.empty:
        return 0
    ids = sorted({int(m) for m in pend["match_id"]})
    stmt = text("SELECT * FROM fact_team_match WHERE is_home = 1 AND match_id IN :ids").bindparams(
        bindparam("ids", expanding=True))
    homes = pd.read_sql(stmt, engine_gold, params={"ids": ids}).drop_duplicates("match_id")
    homes = homes[homes["goals_for"].notna() & homes["goals_against"].notna()].set_index("match_id")
    pend = pend[pend["match_id"].isin(homes.index)]
    if pend.empty:
        return 0
    try:
        pstats = tracking._player_stats(sorted(homes.index)) if pend["market_key"].str.startswith("player.").any() else {}
    except Exception:  # noqa: BLE001 - sin planilla de jugadores, sus filas quedan nulas
        pstats = {}
    outcomes = settle_rows(pend, homes, pstats)
    now = _iso(datetime.now(timezone.utc))
    with eng.begin() as conn:
        for r, o in zip(pend.itertuples(index=False), outcomes):
            try:
                last = _last_odds(conn, int(r.match_id), r.market_key, r.house, r.kickoff_utc)
            except Exception:  # noqa: BLE001 - sin tabla de cuotas guardadas
                last = None
            conn.execute(text("UPDATE selection_log SET outcome = :o, settled_at = :t, last_odds = :l "
                              "WHERE match_id = :m AND model_version = :v AND market_key = :k"),
                         {"o": o, "t": now, "l": last, "m": int(r.match_id), "v": r.model_version, "k": r.market_key})
    return len(pend)


def correct_result(match_id: int, version: str, market_key: str, outcome: Optional[int], note: str = "") -> None:
    """«Corregir resultado»: el usuario fija acierto (1), fallo (0) o nula (None); queda marcado como manual."""
    with _engine().begin() as conn:
        conn.execute(text("UPDATE selection_log SET outcome = :o, settled_at = :t, manual = 1, note = :n "
                          "WHERE match_id = :m AND model_version = :v AND market_key = :k"),
                     {"o": outcome, "t": _iso(datetime.now(timezone.utc)), "n": note or None, "m": int(match_id),
                      "v": str(version), "k": str(market_key)})


def _odds_range(odds: float) -> str:
    for lo, hi in zip(ODDS_BINS[:-1], ODDS_BINS[1:]):
        if lo <= odds < hi:
            return f"{lo:.2f}–{hi - 0.01:.2f}"
    return "fuera de 1.50–3.50"


def report(log: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """{"Mercado", "Tramo de cuota", "Columna"}: Apuestas (liquidadas), Aciertos, % acierto, Retorno por unidad y
    Pendientes o nulas."""
    df = log.copy()
    df["outcome"] = pd.to_numeric(df.get("outcome"), errors="coerce")
    df["odds"] = pd.to_numeric(df["odds"], errors="coerce")
    df["_range"] = df["odds"].map(_odds_range)
    done = df["outcome"].notna()
    df["_profit"] = np.where(df["outcome"] == 1, df["odds"] - 1.0, -1.0)
    out = {}
    for title, col in (("Mercado", "family"), ("Tramo de cuota", "_range"), ("Columna", "column")):
        rows = []
        for g, part in df.groupby(col, dropna=False):
            d = part[part["outcome"].notna()]
            n = len(d)
            rows.append({"Grupo": g, "Apuestas": n, "Aciertos": int(d["outcome"].sum()) if n else 0,
                         "% acierto": float(d["outcome"].mean()) if n else None,
                         "Retorno": float(d["_profit"].mean()) if n else None,
                         "Pendientes o nulas": int((~part["outcome"].notna()).sum())})
        out[title] = pd.DataFrame(rows)
    return out
