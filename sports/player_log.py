# sports/player_log.py
"""Registro de las líneas de jugador de NBA y NHL: cada exportación guarda, por jugador y mercado, la probabilidad, la
cuota, la hora y EL MODELO que hizo esa fila (`model_name`, el mismo nombre que sale en el dossier). El resultado se
cruza después con los datos guardados del partido (Gold), con las mismas reglas con que el dossier cuenta los aciertos.

Es una tabla aparte del registro de mercados del partido (`sports/prediction_log.py`). Aquella no tiene jugador y
agrupa por partido y versión del modelo: meter ahí filas de jugadores cambiaría su prueba de 200 partidos, su evidencia
por familia y la copia del historial (dos jugadores con la misma línea tendrían la misma clave). Aquí nada de eso se
toca, y la versión del deporte tampoco: en un mismo partido conviven filas de varios modelos, cada una con su nombre.

Nada es de un deporte: qué estadística cuenta cada mercado sale de `[dossier] prop_stats` de su configuración.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Iterable, Optional

import numpy as np
import pandas as pd
from sqlalchemy import inspect, text

from sports.odds_store import _iso, _local_engine
from sports.remote import remote_engine, remote_table

log = logging.getLogger(__name__)

TABLE = "player_prediction_log"
_TYPES = {"created_at": "VARCHAR(32) NOT NULL", "game_id": "BIGINT NOT NULL", "start_utc": "VARCHAR(32)",
          "player_id": "BIGINT NOT NULL", "player_name": "VARCHAR(80)", "family": "VARCHAR(40) NOT NULL",
          "side": "VARCHAR(8) NOT NULL", "line": "DOUBLE PRECISION", "model": "DOUBLE PRECISION",
          "ci_low": "DOUBLE PRECISION", "ci_high": "DOUBLE PRECISION", "proj": "DOUBLE PRECISION", "n": "INTEGER",
          "fair": "DOUBLE PRECISION", "best_odds": "DOUBLE PRECISION", "best_house": "VARCHAR(24)",
          "model_name": "VARCHAR(64) NOT NULL", "model_version": "VARCHAR(32)", "price_label": "VARCHAR(32)",
          "odds_fetched_at": "VARCHAR(32)", "excluded": "VARCHAR(80)"}
COLUMNS = list(_TYPES)
MODEL_COLUMNS = ["model_name", "family", "rows", "games", "players", "hit", "model", "brier_model", "priced",
                 "brier_model_priced", "brier_market"]


def _target(cfg):
    eng = remote_engine()
    return (eng, remote_table(cfg, TABLE)) if eng is not None else (_local_engine(cfg), TABLE)


def _number(value) -> Optional[float]:
    return None if value is None or pd.isna(value) else float(value)


def log_rows(cfg, game_id: int, start_utc, rows: Iterable[dict], price_label: str, odds_fetched_at,
             now: Optional[datetime] = None, excluded: Optional[str] = None) -> int:
    """Guarda las líneas de jugador que tienen probabilidad (las «sin probabilidad» no, como en el otro registro).
    `rows` son las filas de «Líneas de jugador de hoy» del dossier. Devuelve cuántas guardó. `excluded` (motivo) = se
    guarda pero no cuenta (datos desactualizados, muestra incompleta)."""
    simple = str(cfg.raw["dossier"]["model_version"])
    keep = []
    for r in rows:
        if r.get("model") is None or r.get("player_id") is None:
            continue
        low, high = r.get("ci90") or (None, None)
        keep.append(dict(game_id=int(game_id), player_id=int(r["player_id"]), player_name=str(r.get("name") or "")[:80],
                         family=str(r["family"]), side=str(r.get("side") or "over"), line=_number(r.get("line")),
                         model=float(r["model"]), ci_low=_number(low), ci_high=_number(high), proj=_number(r.get("proj")),
                         n=None if r.get("n") is None else int(r["n"]), fair=_number(r.get("fair")),
                         best_odds=_number(r.get("best_odds")), best_house=r.get("best_house"),
                         model_name=str(r.get("model_name") or simple)[:64]))
    if not keep:
        return 0
    df = pd.DataFrame(keep).assign(created_at=_iso(now or datetime.now(timezone.utc)), start_utc=_iso(start_utc),
                                   model_version=simple, price_label=price_label, odds_fetched_at=_iso(odds_fetched_at),
                                   excluded=excluded)
    eng, table = _target(cfg)
    with eng.begin() as conn:                                   # tipos declarados: no los que adivine la primera escritura
        conn.execute(text(f'CREATE TABLE IF NOT EXISTS "{table}" (' + ", ".join(f'"{c}" {t}' for c, t in _TYPES.items()) + ")"))
    df[COLUMNS].to_sql(table, eng, if_exists="append", index=False)
    return len(df)


def log_safe(cfg, view: dict, rows: Iterable[dict], price_label: str, odds_fetched_at, now: Optional[datetime] = None,
             excluded: Optional[str] = None) -> int:
    """`log_rows` para la exportación: si la base no deja guardar, el dossier sale igual (se guardan 0). El aviso solo
    lleva el tipo de error: el texto original puede traer la dirección de la base."""
    try:
        return log_rows(cfg, int(view["game_id"]), view["start_utc"], rows, price_label, odds_fetched_at, now, excluded)
    except Exception as exc:  # noqa: BLE001 - un registro secundario nunca impide exportar
        log.warning("No se guardaron las líneas de jugador en el registro (%s)", type(exc).__name__)
        return 0


def read_log(cfg) -> pd.DataFrame:
    eng, table = _target(cfg)
    if not inspect(eng).has_table(table):
        return pd.DataFrame(columns=COLUMNS)
    from db import read_cache

    return read_cache.read(eng, f'SELECT * FROM "{table}"', f'SELECT COUNT(*), MAX(created_at) FROM "{table}"')


def scored(log: pd.DataFrame) -> pd.DataFrame:
    """Por partido, solo la última exportación anterior al inicio; si alguna tuvo cuotas, la última con cuotas (una
    consulta fallida no reemplaza a una que se puede comparar con la casa). Las excluidas no cuentan. Es por partido y no
    por modelo: una exportación escribe a todos los jugadores a la vez, cada fila con el nombre de su modelo."""
    if log.empty:
        return log
    t = log[log["excluded"].isna()]
    t = t[pd.to_datetime(t["created_at"], utc=True) < pd.to_datetime(t["start_utc"], utc=True)]
    if t.empty:
        return t.reset_index(drop=True)
    priced = t["best_odds"].notna().groupby([t["game_id"], t["created_at"]]).transform("any")
    t = t[priced | ~priced.groupby(t["game_id"]).transform("any")]
    return t[t["created_at"] == t.groupby("game_id")["created_at"].transform("max")].reset_index(drop=True)


def settle(cfg, log: pd.DataFrame, pg: Optional[pd.DataFrame], tg: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Añade `value` (lo que hizo el jugador en ese partido en la estadística del mercado) y `won` (1, 0 o nulo).
    Mismo cálculo que los aciertos del dossier: los ceros que la API calla se deducen solo si la suma del equipo
    cuadra, y un mercado de varias estadísticas es nulo si falta alguna. Sin resultado (nulo): el partido no está
    guardado, el jugador no jugó (la casa anula la apuesta), falta el dato o el valor es igual a la línea.
    `pg` debe traer a todos los jugadores de cada equipo en esos partidos."""
    from sports.dossier import fill_omitted_zeros
    from sports.player_variance import combined

    out = log.assign(value=np.nan, won=np.nan)
    if out.empty or pg is None or pg.empty:
        return out
    d = cfg.raw["dossier"]
    p = fill_omitted_zeros(cfg, pg[pg["game_id"].isin(set(out["game_id"]))], tg)
    p = p[pd.to_numeric(p[d["minutes_col"]], errors="coerce") > 0]
    where = pd.MultiIndex.from_arrays([p["game_id"].astype(int), p["player_id"].astype(int)])
    for family, cols in d["prop_stats"].items():
        rows = out["family"] == family
        if not rows.any() or p.empty or any(c not in p.columns for c in cols):
            continue
        values = pd.Series(combined(p, cols).to_numpy(), index=where)
        values = values[~values.index.duplicated(keep="last")]
        asked = pd.MultiIndex.from_arrays([out.loc[rows, "game_id"].astype(int), out.loc[rows, "player_id"].astype(int)])
        out.loc[rows, "value"] = values.reindex(asked).to_numpy()
    line = pd.to_numeric(out["line"], errors="coerce")
    over = np.where(out["value"] > line, 1.0, np.where(out["value"] < line, 0.0, np.nan))
    out["won"] = np.where(out["side"].astype(str) == "under", 1.0 - over, over)
    return out


def settled_log(cfg) -> pd.DataFrame:
    """Las filas que cuentan (`scored`) con su resultado, leyendo de la base los partidos guardados. Lectura para
    informes, no para cada exportación: baja las filas de jugadores de los equipos con líneas registradas."""
    from sports import remote

    rows = scored(read_log(cfg))
    if rows.empty:
        return settle(cfg, rows, None, None)
    tg = remote.read_all_team_games(cfg)
    if tg is None or tg.empty:
        return settle(cfg, rows, None, None)
    teams = tg.loc[tg["game_id"].isin(set(rows["game_id"])), "team_id"].unique()
    return settle(cfg, rows, remote.read_player_games(cfg, teams), tg)


def evidence_rows(cfg, settled: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Filas con resultado y cuota en el formato de `core.mixing` (familia «jugadores»). La exportación NO las usa
    todavía: el peso w de los jugadores sigue por defecto. Conectarlas es sumar estas filas a las del otro registro."""
    from core import mixing

    d = settled_log(cfg) if settled is None else settled
    d = d[d["won"].notna() & d["fair"].notna() & d["best_odds"].notna() & (d["side"].astype(str) == "over")]
    return pd.DataFrame({"family": [mixing.group(cfg.key, f) for f in d["family"]], "match_id": d["game_id"].to_numpy(),
                         "known_at": d["start_utc"].to_numpy(), "model": d["model"].to_numpy(), "fair": d["fair"].to_numpy(),
                         "y": d["won"].to_numpy()}, columns=mixing.ROW_COLUMNS)


def by_model(settled: pd.DataFrame) -> pd.DataFrame:
    """Por modelo y mercado, con las filas que ya tienen resultado: cuántas, partidos, jugadores, frecuencia real
    (`hit`), probabilidad media del modelo (`model`) y su error cuadrático (`brier_model`); en las filas con cuota
    (`priced`), el error del modelo y el de la casa. Los modelos nunca se mezclan. No dice si se gana dinero."""
    d = settled[settled["won"].notna()] if len(settled) else settled
    out = []
    for (name, family), g in d.groupby(["model_name", "family"], sort=True):
        p = g[g["fair"].notna()]
        out.append(dict(model_name=name, family=family, rows=len(g), games=g["game_id"].nunique(),
                        players=g["player_id"].nunique(), hit=float(g["won"].mean()), model=float(g["model"].mean()),
                        brier_model=float(((g["model"] - g["won"]) ** 2).mean()), priced=len(p),
                        brier_model_priced=float(((p["model"] - p["won"]) ** 2).mean()) if len(p) else None,
                        brier_market=float(((p["fair"] - p["won"]) ** 2).mean()) if len(p) else None))
    return pd.DataFrame(out, columns=MODEL_COLUMNS)
