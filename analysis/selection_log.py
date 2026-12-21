# analysis/selection_log.py
"""B5: registro de selecciones CON VALOR / CANDIDATA (DIVERSIÓN hasta el 21/12/2026).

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
from core.selection import CANDIDATE, CON_VALOR, OLD_FUN

OPTA_URL = "https://optaplayerstats.statsperform.com/"
ODDS_BINS = (1.30, 1.50, 1.80, 2.10, 2.36, 3.51)    # 1.30–1.49, 1.50–1.79, 1.80–2.09, 2.10–2.35, 2.36–3.50
COLUMNS = ["match_id", "model_version", "market_key", "label", "family", "column", "house", "odds", "model", "fair",
           "mix", "value", "cost", "opta_settled", "fetched_at", "kickoff_utc", "home_name", "away_name", "created_at",
           "last_odds", "outcome", "settled_at", "manual", "note", "review", "retro", "hidden", "hidden_reason",
           "w", "w_n", "p05", "p95"]
_ADDED = {"review": "VARCHAR", "retro": "INTEGER", "hidden": "INTEGER", "hidden_reason": "VARCHAR",
          "w": "DOUBLE PRECISION", "w_n": "INTEGER", "p05": "DOUBLE PRECISION", "p95": "DOUBLE PRECISION"}  # columnas nuevas: se agregan a tablas ya creadas
_OPTA_KINDS = ("sot", "shots", "fouls")


def _engine():
    from db import database
    from db.models.gold_models import SelectionLog

    from sqlalchemy import inspect

    eng = database.engine_tracking
    database.BaseGold.metadata.create_all(bind=eng, tables=[SelectionLog.__table__])
    have = {c["name"] for c in inspect(eng).get_columns("selection_log")}
    missing = [c for c in _ADDED if c not in have]
    if missing:
        with eng.begin() as conn:
            for c in missing:
                conn.execute(text(f"ALTER TABLE selection_log ADD COLUMN {c} {_ADDED[c]}"))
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
                      version: str, now=None, retro: bool = False) -> int:
    """Guarda las selecciones que pasan (CON VALOR o CANDIDATA). Antes del inicio reemplaza lo de esa versión;
    después del inicio no guarda nada, salvo `retro=True` (recalculada con cuotas guardadas: «retrospectiva», no
    cuenta para el rendimiento). Devuelve filas guardadas."""
    now = _utc(now or datetime.now(timezone.utc))
    if now >= _utc(kickoff_utc) and not retro:
        return 0
    rows = [dict(match_id=int(match_id), model_version=str(version), market_key=str(s["market_key"]),
                 label=s.get("label"), family=s.get("family"), column=s["column"], house=s.get("house"),
                 odds=_num(s.get("odds")), model=_num(s.get("model")), fair=_num(s.get("fair")), mix=_num(s.get("mix")),
                 value=_num(s.get("value")), cost=_num(s.get("cost")),
                 opta_settled=None if s.get("opta_settled") is None else int(bool(s["opta_settled"])),
                 fetched_at=_iso(fetched_at), kickoff_utc=_iso(kickoff_utc), home_name=home, away_name=away,
                 created_at=_iso(now), last_odds=None, outcome=None, settled_at=None, manual=None, note=None,
                 review=None, retro=1 if retro else None,
                 hidden=None if s.get("shown", True) else 1,
                 hidden_reason=None if s.get("shown", True) else s.get("hidden_reason"), w=_num(s.get("w")),
                 w_n=None if s.get("w_n") is None else int(s["w_n"]), p05=_num((s.get("ci90") or (None, None))[0]),
                 p95=_num((s.get("ci90") or (None, None))[1]))
            for s in selections if s.get("column") in (CON_VALOR, CANDIDATE, OLD_FUN)]
    with _engine().begin() as conn:
        conn.execute(text("DELETE FROM selection_log WHERE match_id = :m AND model_version = :v"),
                     {"m": int(match_id), "v": str(version)})
        if rows:
            cols = ", ".join(f'"{c}"' for c in COLUMNS)    # `column` es palabra reservada en Postgres: entre comillas
            conn.execute(text(f"INSERT INTO selection_log ({cols}) VALUES ({', '.join(':' + c for c in COLUMNS)})"), rows)
    return len(rows)


def mark_retrospective(match_ids) -> int:
    """Marca como retrospectivas todas las selecciones de esos partidos. Devuelve filas marcadas."""
    ids = [int(m) for m in match_ids]
    if not ids:
        return 0
    stmt = text("UPDATE selection_log SET retro = 1 WHERE match_id IN :ids").bindparams(bindparam("ids", expanding=True))
    with _engine().begin() as conn:
        return conn.execute(stmt, {"ids": ids}).rowcount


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
           + (" AND house = :h" if house else f" AND {tracking.BETTABLE_SQL}") + " ORDER BY fetched_at DESC LIMIT 1")
    params = {"m": int(match_id), "k": str(market_key), "t": t, **({"h": house} if house else {})}
    row = conn.execute(text(sql), params).fetchone()
    return None if row is None else float(row[0])


def _homes(ids: List[int]) -> pd.DataFrame:
    """Fila del local de cada partido jugado en Gold (índice match_id); sin goles = no jugado."""
    from db.database import engine_gold

    stmt = text("SELECT * FROM fact_team_match WHERE is_home = 1 AND match_id IN :ids").bindparams(
        bindparam("ids", expanding=True))
    homes = pd.read_sql(stmt, engine_gold, params={"ids": ids}).drop_duplicates("match_id")
    return homes[homes["goals_for"].notna() & homes["goals_against"].notna()].set_index("match_id")


def settle_pending() -> int:
    """Liquida las filas sin resultado cuyo partido ya está jugado en Gold (365Scores). No toca las corregidas a mano."""
    from analysis import card_check

    eng = _engine()
    with eng.connect() as conn:
        pend = pd.read_sql(text("SELECT match_id, model_version, market_key, family, house, kickoff_utc FROM selection_log "
                                "WHERE settled_at IS NULL AND (manual IS NULL OR manual = 0)"), conn)
    if pend.empty:
        return 0
    homes = _homes(sorted({int(m) for m in pend["match_id"]}))
    pend = pend[pend["match_id"].isin(homes.index)]
    if pend.empty:
        return 0
    try:
        pstats = tracking._player_stats(sorted(homes.index)) if pend["market_key"].str.startswith("player.").any() else {}
    except Exception:  # noqa: BLE001 - sin planilla de jugadores, sus filas quedan nulas
        pstats = {}
    outcomes = settle_rows(pend, homes, pstats)
    cards = {int(m): card_check.card_check_from_bronze(int(m))
             for m in pend.loc[[card_check.is_card_market(k, f) for k, f in zip(pend["market_key"], pend["family"])],
                               "match_id"].unique()}
    now = _iso(datetime.now(timezone.utc))
    with eng.begin() as conn:
        for r, o in zip(pend.itertuples(index=False), outcomes):
            try:
                last = _last_odds(conn, int(r.match_id), r.market_key, r.house, r.kickoff_utc)
            except Exception:  # noqa: BLE001 - sin tabla de cuotas guardadas
                last = None
            review = None
            if card_check.is_card_market(r.market_key, r.family):
                c = cards.get(int(r.match_id)) or {}
                review = {"ok": "ok", "revisar": f"revisar: {c.get('detail')}"}.get(c.get("status"))
            conn.execute(text("UPDATE selection_log SET outcome = :o, settled_at = :t, last_odds = :l, review = :r "
                              "WHERE match_id = :m AND model_version = :v AND market_key = :k"),
                         {"o": o, "t": now, "l": last, "r": review, "m": int(r.match_id), "v": r.model_version,
                          "k": r.market_key})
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
    return "fuera de 1.30–3.50"


def _motive(reason) -> str:
    r = str(reason or "")
    return ("misma idea" if r.startswith("misma idea") else "misma opinión" if r.startswith("misma opinión")
            else "tope por tipo de mercado" if r.startswith("ya hay") else "tope por partido" if r.startswith("límite")
            else r or "sin motivo")


def report(log: pd.DataFrame, which: str = "counted") -> Dict[str, pd.DataFrame]:
    """{"Mercado", "Tramo de cuota", "Columna"} (y "Motivo" con `which="hidden"`): Apuestas (liquidadas), Aciertos,
    % acierto, Retorno por unidad y Pendientes o nulas. `counted`: las visibles que cuentan; `hidden`: las ocultas,
    aparte."""
    df = hidden(log) if which == "hidden" else counted(log)
    df["_motive"] = df["hidden_reason"].map(_motive) if "hidden_reason" in df else None
    df["outcome"] = pd.to_numeric(df.get("outcome"), errors="coerce")
    df["odds"] = pd.to_numeric(df["odds"], errors="coerce")
    df["_range"] = df["odds"].map(_odds_range)
    done = df["outcome"].notna()
    df["_profit"] = np.where(df["outcome"] == 1, df["odds"] - 1.0, -1.0)
    out = {}
    groups = [("Mercado", "family"), ("Tramo de cuota", "_range"), ("Columna", "column")]
    if which == "hidden":
        groups.append(("Motivo", "_motive"))
    for title, col in groups:
        rows = []
        for g, part in df.groupby(col, dropna=False):
            d = part[part["outcome"].notna()]
            n = len(d)
            rows.append({"Grupo": g, "Partidos": int(d["match_id"].nunique()) if n and "match_id" in d else 0,
                         "Apuestas": n, "Aciertos": int(d["outcome"].sum()) if n else 0,
                         "% acierto": float(d["outcome"].mean()) if n else None,
                         "Retorno": float(d["_profit"].mean()) if n else None,
                         "Pendientes o nulas": int((~part["outcome"].notna()).sum())})
        out[title] = pd.DataFrame(rows)
    return out


def _flag(log: pd.DataFrame, col: str) -> pd.Series:
    if col not in log:
        return pd.Series(False, index=log.index)
    return pd.to_numeric(log[col], errors="coerce").fillna(0) == 1


def counted(log: pd.DataFrame) -> pd.DataFrame:
    """Las que cuentan: guardadas antes del inicio (sin retrospectivas) y visibles (sin las ocultas)."""
    return log[~_flag(log, "retro") & ~_flag(log, "hidden")].copy()


def hidden(log: pd.DataFrame) -> pd.DataFrame:
    """Las ocultas (misma idea, misma opinión o topes por tramo) guardadas antes del inicio: se liquidan igual,
    con su acierto y retorno aparte."""
    return log[~_flag(log, "retro") & _flag(log, "hidden")].copy()


def target_matches() -> int:
    try:
        from analysis.selection_football import football_cfg

        return int(football_cfg().raw.get("registry", {}).get("target_matches", 200))
    except Exception:  # noqa: BLE001
        return 200


def summary(log: pd.DataFrame, version: Optional[str] = None) -> dict:
    """Totales del registro (de una versión del modelo si se da): selecciones y partidos que cuentan, liquidados,
    aciertos y cuántas retrospectivas hay (no cuentan)."""
    df = log if version is None else log[log["model_version"] == version]
    ok = counted(df)
    done = ok[ok["settled_at"].notna() & pd.to_numeric(ok["outcome"], errors="coerce").notna()]
    retro = df[_flag(df, "retro")]
    hid = hidden(df)
    hdone = hid[hid["settled_at"].notna() & pd.to_numeric(hid["outcome"], errors="coerce").notna()]
    hout, hodds = pd.to_numeric(hdone["outcome"], errors="coerce"), pd.to_numeric(hdone["odds"], errors="coerce")
    return dict(selections=len(ok), matches=int(ok["match_id"].nunique()), settled=len(done),
                settled_matches=int(done["match_id"].nunique()),
                hits=int(pd.to_numeric(done["outcome"]).sum()) if len(done) else 0,
                retro_selections=len(retro), retro_matches=int(retro["match_id"].nunique()),
                target_matches=target_matches(), hidden_selections=len(hid), hidden_settled=len(hdone),
                hidden_hits=int(hout.sum()) if len(hdone) else 0,
                hidden_return=float(np.where(hout == 1, hodds - 1.0, -1.0).mean()) if len(hdone) else None)
