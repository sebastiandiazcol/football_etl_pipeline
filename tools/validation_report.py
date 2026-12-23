# tools/validation_report.py
"""Validación por familia de mercado con lo guardado (sección 9): reproduce las tablas de
`docs/superpowers/reports/2026-12-23-validacion-medicion.md` a partir de una carpeta de datos. No descarga nada y no
escribe en la carpeta de datos.

La carpeta trae `bwin_history.db` (cuotas de bwin de partidos ya jugados), las filas modelo-mercado de la prueba
histórica (`market_backtest/*.csv`, o las que se regeneren con `--rebuild`) y, si existe, el registro de la app
(`historial.db`: `prediction_log`, `nba_prediction_log`, `nhl_prediction_log`, `closing_price`) con los `gold.db` de NBA y
NHL para liquidarlo.

Uso:
  python -m tools.validation_report DATOS [--rows CARPETA] [--record ARCHIVO] [--evidence config/w_evidence.csv]
                                          [--today AAAA-MM-DD] [--out informe.md] [--tables CARPETA]
  python -m tools.validation_report DATOS --rebuild CARPETA    regenera antes las filas con el modelo de hoy (fútbol: ~5 min)
`--evidence`: añade el veredicto con el archivo que lee la app. Los estudios con datos inventados están en
`tools/validation_study.py` (una sola mirada) y `tools/validation_season.py` (un año de revisiones: riesgo y potencia).
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.stats import norm
from scipy.stats import t as student

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import mixing  # noqa: E402
from core import validation as V  # noqa: E402

SPORTS = ("football", "nba", "nhl")
SPORT_LABELS = {"football": "Fútbol", "nba": "NBA", "nhl": "NHL"}
SOURCE_H, SOURCE_R = "prueba histórica", "registro"
ROW_COLUMNS = ["sport", "source", "family", "match_id", "known_at", "side_key", "model", "fair", "fair_open", "y", "sigma"]
SIDE_COLUMNS = ["sport", "source", "family", "match_id", "known_at", "market", "side_key", "primary", "model", "fair",
                "fair_open", "odds", "opening", "y", "sigma"]
BET_COLUMNS = ["sport", "family", "match_id", "side_key", "odds", "y", "close_fair"]
MONEY = ["bets", "ret", "ret_low", "ret_high", "clv_n", "clv", "clv_low", "clv_high"]
Z90 = float(norm.ppf(0.95))
LAST_SHARE = 0.4                    # parte final de los partidos, en el tiempo, que se mira aparte
CURSE_KS = (1, 2, 5, 10, None)      # lados mirados por partido; None = todos


# ----------------------------------------------------------------------------- lectura

def _read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)


def load_rows_frame(sport: str, raw: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Filas de la prueba histórica (un lado por mercado, formato de `tools/market_backtest.py`) con la familia que usa
    la app (`core.mixing.group`), la clave del lado y la desviación del modelo que sale de su intervalo del 90 %."""
    if raw is None or raw.empty:
        return pd.DataFrame(columns=ROW_COLUMNS)
    d = raw.drop_duplicates(["match_id", "market_key"]).dropna(subset=["model", "fair", "y"]).copy()
    kind = d["market_key"].astype(str).str.split(".").str[0]
    d["side_key"] = d["market_key"] if sport == "football" else d["market_key"] + np.where(kind == "total", ".over", ".home")
    d["family"] = [mixing.group(sport, f, k if sport == "football" else None) for f, k in zip(d["family"], d["market_key"])]
    d["known_at"] = pd.to_datetime(d["known_at"], utc=True)
    d["sigma"] = (d["hi"] - d["lo"]) / (2 * Z90) if {"lo", "hi"} <= set(d.columns) else np.nan
    return d.assign(sport=sport, source=SOURCE_H)[ROW_COLUMNS].reset_index(drop=True)


def load_rows(folder: Path, sport: str) -> pd.DataFrame:
    parts = [pd.read_csv(p) for p in sorted(Path(folder).glob(f"{sport}_*.csv")) if p.stat().st_size > 5]
    return load_rows_frame(sport, pd.concat(parts, ignore_index=True) if parts else None)


def read_lines(data: Path, sport: str) -> Dict[int, dict]:
    """{partido: respuesta guardada de 365Scores con las cuotas de bwin}."""
    path = Path(data) / "bwin_history.db"
    if not path.exists():
        return {}
    conn = _read_only(path)
    try:
        return {int(g): json.loads(gzip.decompress(p)) for g, p in
                conn.execute("SELECT game_id, payload FROM bwin_lines WHERE sport = ? AND n_lines > 0", (sport,))}
    finally:
        conn.close()


# ----------------------------------------------------------------------------- los dos lados de cada mercado

def coherent_openings(sides: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
    """Fuera las aperturas de las que no hay cómo fiarse (los lados de UN partido), en los mercados con línea (total
    5.5, 6.5…; hándicap −1.5, +1.5…), que es donde 365Scores guarda a veces la apertura pegada al lado contrario:
    1. Entre las líneas de un mismo mercado la probabilidad de un lado solo puede moverse en un sentido al subir la
       línea, y ese sentido lo da la última cuota. Si la apertura va al revés entre dos líneas vecinas, alguna está
       mal y no se sabe cuál: el mercado entero (todas sus líneas) se queda sin apertura.
    2. Si la apertura de una línea da por favorito al lado contrario que su última cuota, no se puede distinguir un
       movimiento real de una apertura cambiada de lado: esa línea se queda sin apertura.
    Sin apertura = `opening` y `fair_open` vacíos; la última cuota no se toca, y el ganador (sin línea) tampoco.
    Devuelve la tabla limpia y los mercados a los que se les quitó alguna apertura (su nombre sin la línea)."""
    market = sides["market"].astype(str)
    parts = market.str.extract(r"^(?P<stem>.*?)\.(?P<line>-?\d+(?:\.\d+)?)$")
    d = pd.DataFrame({"stem": parts["stem"], "line": pd.to_numeric(parts["line"], errors="coerce"),
                      "side": [k[len(m) + 1:] for k, m in zip(sides["side_key"].astype(str), market)],
                      "fair": pd.to_numeric(sides["fair"], errors="coerce"), "fair_open": pd.to_numeric(sides["fair_open"], errors="coerce")},
                     index=sides.index)
    known = d.dropna()
    bad = set()
    for (stem, _), g in known.groupby(["stem", "side"], sort=False):
        g = g.sort_values("line")
        if (np.diff(g["fair"].to_numpy()) * np.diff(g["fair_open"].to_numpy()) < 0).any():
            bad.add(stem)
    other = known.index[(known["fair_open"] - 0.5) * (known["fair"] - 0.5) < 0]
    drop = d["stem"].isin(bad) | market.isin(set(market[other]))
    clean = sides.copy()
    clean.loc[drop, ["opening", "fair_open"]] = np.nan
    return clean, sorted(set(d.loc[drop, "stem"]))


def without_bad_openings(rows: pd.DataFrame, sides: pd.DataFrame) -> pd.DataFrame:
    """Las filas guardadas sin la apertura de los lados que `coherent_openings` descartó en `sides`."""
    if rows.empty or sides.empty:
        return rows
    gone = sides[sides["fair_open"].isna()]
    drop = pd.MultiIndex.from_frame(rows[["match_id", "side_key"]]).isin(pd.MultiIndex.from_frame(gone[["match_id", "side_key"]]))
    return rows.assign(fair_open=rows["fair_open"].where(~drop))


def market_sides(sport: str, payload: Optional[dict], defects: Optional[list] = None) -> pd.DataFrame:
    """Todos los lados que cotizó bwin en un partido: mercado, lado, última cuota, apertura y probabilidad sin margen con
    cada una. Usa los mismos lectores que la app y nombra los mercados como las filas guardadas. Las aperturas que no
    pueden ser ciertas se quitan (`coherent_openings`); `defects` recibe los mercados a los que les pasó."""
    if sport == "football":
        from analysis.reference_football import parse

        o = parse(payload)
        o = o[~o["market_key"].str.contains(".dc.", regex=False)]            # doble oportunidad no entra en la prueba
        d = pd.DataFrame({"market": o["market_key"].str.rsplit(".", n=1).str[0], "side_key": o["market_key"],
                          "odds": o["odd"], "opening": o["opening"], "fair": o["fair"]})
    else:
        from sports.config import load_sport
        from sports.reference_odds import parse_lines

        o = parse_lines(load_sport(sport), payload)
        line = o.groupby("offer_id")["line"].transform("first")              # la línea del local o del «más de»
        market = [f"{f}.{None if pd.isna(x) else float(x)}" for f, x in zip(o["family"], line)]
        d = pd.DataFrame({"market": market, "side_key": [f"{m}.{s}" for m, s in zip(market, o["side"])],
                          "odds": o["odds"].to_numpy(), "opening": o["opening"].to_numpy(), "fair": o["fair"].to_numpy()})
    d = d.drop_duplicates("side_key").reset_index(drop=True)
    inv = 1.0 / d["opening"].astype(float)
    d["fair_open"] = inv / inv.groupby(d["market"]).transform(lambda s: s.sum(skipna=False))
    d, bad = coherent_openings(d)
    if defects is not None:
        defects.extend(bad)
    return d


def complete(rows: pd.DataFrame, sides: pd.DataFrame) -> pd.DataFrame:
    """Une las filas guardadas (un lado por mercado) con todos los lados cotizados. Al lado sin fila le toca lo que queda:
    1 − la suma de los demás, en probabilidad del modelo y en resultado (hándicap y «empate anula» ya excluyen la
    devolución). Un mercado sin ninguna fila, o al que le faltan dos lados, queda fuera."""
    if rows.empty or sides.empty:
        return pd.DataFrame(columns=SIDE_COLUMNS)
    d = sides.merge(rows[["sport", "source", "match_id", "side_key", "family", "known_at", "model", "y", "sigma"]],
                    on=["match_id", "side_key"], how="left")
    d["primary"] = d["model"].notna()
    seen = d.groupby(["match_id", "market"], sort=False)["primary"]
    d = d[(seen.transform("sum") >= 1) & (seen.transform("size") - seen.transform("sum") <= 1)].copy()
    g = d.groupby(["match_id", "market"], sort=False)
    for c in ("model", "y"):
        d[c] = d[c].fillna(1.0 - g[c].transform("sum"))
    for c in ("sport", "source", "family", "known_at", "sigma"):
        d[c] = g[c].transform("first")
    return d[SIDE_COLUMNS].reset_index(drop=True)


def history_sides(sport: str, rows: pd.DataFrame, lines: Dict[int, dict], defects: Optional[list] = None) -> pd.DataFrame:
    """Los lados de todos los partidos con filas. `defects` recibe (partido, mercado) de cada apertura descartada."""
    parts = []
    for m in rows["match_id"].unique():
        if int(m) in lines:
            bad: list = []
            parts.append(market_sides(sport, lines[int(m)], bad).assign(match_id=int(m)))
            if defects is not None:
                defects.extend((int(m), stem) for stem in bad)
    return complete(rows, pd.concat(parts, ignore_index=True)) if parts else pd.DataFrame(columns=SIDE_COLUMNS)


def value_bets(sides: pd.DataFrame, price: str = "odds") -> pd.DataFrame:
    """Apuestas que haría el modelo solo a ese precio (`odds` = última cuota, `opening` = apertura): los lados donde su
    probabilidad × cuota pasa de 1. `close_fair` (probabilidad de cierre) solo existe para las tomadas en la apertura."""
    d = sides.dropna(subset=["model", "y", price])
    d = d[d["model"] * d[price] - 1.0 > 0]
    return pd.DataFrame({"sport": d["sport"], "family": d["family"], "match_id": d["match_id"], "side_key": d["side_key"],
                         "odds": d[price].astype(float), "y": d["y"].astype(float),
                         "close_fair": d["fair"].astype(float) if price == "opening" else np.nan}, columns=BET_COLUMNS)


# ----------------------------------------------------------------------------- registro de la app

def _empty_record() -> Tuple[pd.DataFrame, pd.DataFrame]:
    return pd.DataFrame(columns=ROW_COLUMNS), pd.DataFrame(columns=BET_COLUMNS)


def _record_bets(sport: str, d: pd.DataFrame, closing: Optional[pd.DataFrame]) -> pd.DataFrame:
    """`d`: family, match_id, side_key (clave del cierre), model, odds, y. Apuesta = valor propio del modelo > 0."""
    d = d.dropna(subset=["model", "odds", "y"])
    d = d[d["model"] * d["odds"] - 1.0 > 0].assign(sport=sport, close_fair=np.nan)
    if closing is not None and not closing.empty and not d.empty:
        c = closing[(closing["sport"] == sport) & (closing["house"] == "bwin") & closing["fair"].notna()]
        fair = {(int(m), str(k)): float(f) for m, k, f in zip(c["match_id"], c["market_key"], c["fair"])}
        d["close_fair"] = [fair.get((int(m), str(k)), np.nan) for m, k in zip(d["match_id"], d["side_key"])]
    return d[BET_COLUMNS].reset_index(drop=True)


def football_record(log: pd.DataFrame, closing: Optional[pd.DataFrame] = None) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Registro de fútbol: las filas que la app cuenta como evidencia (`analysis.tracking.evidence_rows`) y, de ellas, las
    apuestas con valor propio del modelo, con el cierre de bwin cuando está guardado."""
    from analysis import tracking

    ev = tracking.evidence_rows(log)
    if ev.empty:
        return _empty_record()
    src = log.loc[ev.index]
    rows = pd.DataFrame({"sport": "football", "source": SOURCE_R, "family": ev["family"], "match_id": ev["match_id"].astype(int),
                         "known_at": pd.to_datetime(ev["known_at"], utc=True), "side_key": src["market_key"],
                         "model": ev["model"].astype(float), "fair": ev["fair"].astype(float), "fair_open": np.nan,
                         "y": ev["y"].astype(float),
                         "sigma": (pd.to_numeric(src["p95"], errors="coerce") - pd.to_numeric(src["p05"], errors="coerce")) / (2 * Z90)},
                        columns=ROW_COLUMNS)
    bets = _record_bets("football", rows.assign(odds=pd.to_numeric(src["odd"], errors="coerce")), closing)
    return rows.reset_index(drop=True), bets


def us_record(sport: str, log: pd.DataFrame, results: pd.DataFrame, closing: Optional[pd.DataFrame] = None) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Registro de NBA/NHL como lo cuenta la app (`sports.prediction_log.evidence_rows`): última exportación anterior al
    inicio, liquidada con `results` (game_id, hf, af, hr, ar), un lado por mercado. Apuestas: cualquier lado con valor."""
    from core.settle import us_key
    from sports import prediction_log

    t = prediction_log.scored_log(log)
    if t.empty or results is None or results.empty:
        return _empty_record()
    t = t.merge(results, on="game_id", how="left")
    t["won"] = [prediction_log._won(r) for r in t.itertuples(index=False)]
    d = t[t["won"].notna() & t["fair"].notna() & t["best_odds"].notna()]
    if d.empty:
        return _empty_record()
    d = d.sort_values("created_at", kind="stable").drop_duplicates(["game_id", "family", "scope", "side", "line"], keep="last")
    d = pd.DataFrame({"family": [mixing.group(sport, f) for f in d["family"]], "match_id": d["game_id"].astype(int),
                      "known_at": pd.to_datetime(d["start_utc"], utc=True),
                      "side_key": [us_key(r.family, r.scope, r.side, r.line) for r in d.itertuples(index=False)],
                      "model": d["model"].astype(float), "fair": d["fair"].astype(float), "odds": d["best_odds"].astype(float),
                      "y": d["won"].astype(float), "other": d["side"].isin(["away", "under"]) & d["family"].ne("match_3way")})
    rows = d[~d["other"]].assign(sport=sport, source=SOURCE_R, fair_open=np.nan, sigma=np.nan)[ROW_COLUMNS]
    return rows.reset_index(drop=True), _record_bets(sport, d, closing)


def us_results(data: Path, sport: str) -> pd.DataFrame:
    """Marcadores de NBA/NHL de `DATOS/<deporte>/gold.db`, con las columnas que usa `sports.prediction_log._results`."""
    path = Path(data) / sport / "gold.db"
    if not path.exists():
        return pd.DataFrame(columns=["game_id", "hf", "af", "hr", "ar"])
    from sports.config import load_sport

    c = load_sport(sport).raw["compare"]
    conn = _read_only(path)
    try:
        tg = pd.read_sql("SELECT * FROM team_game", conn)
    finally:
        conn.close()
    home = tg[tg["is_home"].astype(float) == 1]
    return pd.DataFrame({"game_id": home["game_id"].astype(int), "hf": home[c["score_final"][0]], "af": home[c["score_final"][1]],
                         "hr": home[c["score_reg"][0]], "ar": home[c["score_reg"][1]]}).dropna()


def read_record(data: Path, record: Optional[Path]) -> Dict[str, dict]:
    """{deporte: {rows, bets, logged, priced, settled}} con lo que haya en el archivo del registro."""
    out: Dict[str, dict] = {}
    if record is None or not Path(record).exists():
        return out
    conn = _read_only(record)
    try:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        closing = pd.read_sql("SELECT * FROM closing_price", conn) if "closing_price" in names else None
        if "prediction_log" in names:
            log = pd.read_sql("SELECT * FROM prediction_log", conn)
            rows, bets = football_record(log, closing)
            out["football"] = dict(rows=rows, bets=bets, logged=int(log["match_id"].nunique()),
                                   priced=int(log.loc[log["odd"].notna(), "match_id"].nunique()),
                                   sides=float(log[log["odd"].notna()].groupby("match_id").size().mean()) if log["odd"].notna().any() else 0.0)
        for sport in ("nba", "nhl"):
            if f"{sport}_prediction_log" in names:
                log = pd.read_sql(f'SELECT * FROM "{sport}_prediction_log"', conn)
                rows, bets = us_record(sport, log, us_results(data, sport), closing)
                out[sport] = dict(rows=rows, bets=bets, logged=int(log["game_id"].nunique()),
                                  priced=int(log.loc[log["best_odds"].notna(), "game_id"].nunique()),
                                  sides=float(log[log["best_odds"].notna()].groupby("game_id").size().mean()) if log["best_odds"].notna().any() else 0.0)
    finally:
        conn.close()
    return out


# ----------------------------------------------------------------------------- piezas del informe

def money_table(rows: pd.DataFrame, last: Optional[pd.DataFrame], first: Optional[pd.DataFrame], n_boot: int) -> pd.DataFrame:
    """Tabla por familia (`core.validation.family_table`) con dos tandas de apuestas: al último precio (`bets`, `ret`) y a
    la apertura (`open_bets`, `open_ret`, y su diferencia contra el cierre `clv`)."""
    t = V.family_table(rows, last, n_boot=n_boot)
    o = V.family_table(rows, first, n_boot=n_boot)
    for c in ("bets", "ret", "ret_low", "ret_high"):
        t["open_" + c] = o[c].to_numpy() if len(o) else np.nan
    for c in ("clv_n", "clv", "clv_low", "clv_high"):
        t[c] = o[c].to_numpy() if len(o) else np.nan
    return t


def last_matches(rows: pd.DataFrame, share: float = LAST_SHARE) -> pd.DataFrame:
    """Filas de la última parte de los partidos, ordenados por fecha."""
    first = rows.groupby("match_id")["known_at"].min().sort_values(kind="stable")
    cut = int(np.floor(round(len(first) * (1.0 - share), 9)))
    return rows[rows["match_id"].isin(set(first.index[cut:]))]


def best_weight(rows: pd.DataFrame, n_boot: int = V.N_BOOT, seed: int = V.SEED) -> pd.DataFrame:
    """Por familia, la parte del modelo (w) que habría dado el menor Brier a la mezcla w × modelo + (1 − w) × mercado, con
    intervalo del 90 % por partidos. 0: el modelo no añade nada a la cuota; 0.5 o más: el modelo solo ya iguala o gana al
    mercado, que es lo que exige la regla. Sin tope en [0, 1] ni freno, al contrario que el w que usa la app."""
    d = rows.assign(sxy=(rows["model"] - rows["fair"]) * (rows["y"] - rows["fair"]), sxx=(rows["model"] - rows["fair"]) ** 2)
    out = []
    for family, g in d.groupby("family", sort=True):
        m = g.groupby("match_id", sort=True)[["sxy", "sxx"]].sum()
        total = float(m["sxx"].sum())
        r = dict(family=family, matches=len(m), w=float(m["sxy"].sum() / total) if total > 0 else np.nan)
        if total > 0 and len(m) >= V.MIN_INTERVAL_MATCHES:
            r["w_low"], r["w_high"] = V.interval(V.resample(m["sxy"].to_numpy(float), m["sxx"].to_numpy(float), n_boot=n_boot, seed=seed)[:, 0])
        out.append(r)
    return pd.DataFrame(out, columns=["family", "matches", "w", "w_low", "w_high"])


GATE_ROWS = ["sport", "family", "in_force", "next", "matches_in_force", "n_in_force", "examined_in_force", "proven_in_force",
             "matches", "n", "groups", "brier_mix", "brier_market", "diff", "low", "high", "se", "p", "examined", "counted", "p_holm", "level",
             "needed", "proven"]


def gate_rows(history: Dict[str, pd.DataFrame], rec: Dict[str, dict], today, n_boot: int = V.N_BOOT,
              file: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """La regla conectada (`core.validation.gate`), deporte a deporte, como la calcula la app de cada uno: evidencia =
    prueba histórica (`history`: filas por deporte; o `file`: el archivo de sumas que lee la app) + el registro del
    deporte (`rec`), cada partido una vez. Dos revisiones: la vigente para un partido de `today` (columnas
    `*_in_force`) y la siguiente (`next`), con todo lo guardado. `counted` = familias examinadas en su deporte;
    `needed` = la diferencia que la familia necesitaría para pasar siendo la mejor de su deporte."""
    in_force = V.checkpoint(today)
    following = (pd.Period(in_force[:7], "M") + 1).start_time.strftime("%Y-%m-%d")
    if file is None:
        sums = [mixing.daily_sums(s, d, f"{SOURCE_H} bwin") for s, d in history.items() if d is not None and not d.empty]
        file = pd.concat(sums, ignore_index=True) if sums else pd.DataFrame(columns=mixing.SUM_COLUMNS)
    out = []
    for s in SPORTS:
        live = rec.get(s, {}).get("rows")
        known = mixing.evidence(s, None if live is None or live.empty else live[mixing.ROW_COLUMNS], history=file)
        now, nxt = (g[g["sport"] == s] for g in (V.gate(known, today, n_boot=n_boot), V.gate(known, following, n_boot=n_boot)))
        if nxt.empty:
            continue
        old = now.set_index("family").reindex(nxt["family"])
        counted = int(nxt["examined"].sum())
        bar = student.ppf(nxt["level"] / max(counted, 1), (nxt["groups"] - 1).clip(lower=1)) * nxt["se"]
        out.append(nxt.assign(in_force=in_force, next=following, matches_in_force=old["matches"].fillna(0).astype(int).to_numpy(),
                              n_in_force=old["n"].fillna(0).astype(int).to_numpy(), examined_in_force=old["examined"].fillna(False).astype(bool).to_numpy(),
                              proven_in_force=old["proven"].fillna(False).astype(bool).to_numpy(), counted=counted,
                              needed=np.where(nxt["examined"], bar, np.nan)))
    return pd.concat(out, ignore_index=True)[GATE_ROWS] if out else pd.DataFrame(columns=GATE_ROWS)


def curse_table(sides: pd.DataFrame, ks: Sequence[Optional[int]] = CURSE_KS, w: float = 1.0, draws: int = 20,
                seed: int = V.SEED, n_boot: int = V.N_BOOT) -> pd.DataFrame:
    """El mejor de k lados. En cada partido se miran k lados al azar (`draws` veces; None = todos) y se elige el de más
    valor declarado, con valor = (w × modelo + (1 − w) × mercado) × cuota − 1. Devuelve por k: lo que prometía el elegido
    (`stated`), lo que devolvió (`realized`), la diferencia con su intervalo por partidos y lo que prometía tras la
    corrección de `core.validation.adjusted_value` (`corrected`; vacío sin intervalo del modelo)."""
    cols = ["k", "label", "matches", "sides", "stated", "realized", "realized_low", "realized_high", "gap", "gap_low", "gap_high", "corrected"]
    d = sides.dropna(subset=["model", "fair", "odds", "y"])
    rng, found = np.random.default_rng(seed), {k: [] for k in ks}
    for _, g in d.groupby("match_id", sort=True):
        odds = g["odds"].to_numpy(float)
        stated = (w * g["model"].to_numpy(float) + (1.0 - w) * g["fair"].to_numpy(float)) * odds - 1.0
        realized = g["y"].to_numpy(float) * odds - 1.0
        noise = odds * w * g["sigma"].to_numpy(float)
        for k in ks:
            if k is not None and k > len(g):
                continue
            picks = [np.arange(len(g))] if k is None else [rng.permutation(len(g))[:k] for _ in range(draws)]
            best = np.array([p[np.argmax(stated[p])] for p in picks])
            corrected = stated[best] - noise[best] * V.expected_max(len(picks[0]))
            found[k].append((len(picks[0]), stated[best].mean(), realized[best].mean(), corrected.mean()))
    out = []
    for k in ks:
        a = np.array(found[k], float).reshape(-1, 4)
        if not len(a):
            continue
        ones, gap = np.ones(len(a)), a[:, 1] - a[:, 2]
        r = dict(k=int(np.median(a[:, 0])) if k is None else int(k), label="todos" if k is None else str(k), matches=len(a),
                 sides=float(a[:, 0].mean()), stated=float(a[:, 1].mean()), realized=float(a[:, 2].mean()), gap=float(gap.mean()),
                 corrected=float(np.nanmean(a[:, 3])) if not np.isnan(a[:, 3]).all() else np.nan)
        if len(a) >= V.MIN_INTERVAL_MATCHES:
            r["realized_low"], r["realized_high"] = V.interval(V.resample(a[:, 2], ones, n_boot=n_boot, seed=seed)[:, 0])
            r["gap_low"], r["gap_high"] = V.interval(V.resample(gap, ones, n_boot=n_boot, seed=seed)[:, 0])
        out.append(r)
    return pd.DataFrame(out, columns=cols)


# ----------------------------------------------------------------------------- texto

def _num(x, digits: int = 4, sign: bool = False) -> str:
    if x is None or pd.isna(x):
        return "—"
    return f"{x:{'+' if sign else ''}.{digits}f}".replace("-", "−")


def _pct(x, digits: int = 1, sign: bool = True) -> str:
    return "—" if x is None or pd.isna(x) else _num(100.0 * x, digits, sign) + " %"


def _ci(low, high, fmt=_num, **kw) -> str:
    return "sin intervalo" if pd.isna(low) or pd.isna(high) else f"[{fmt(low, **kw)}, {fmt(high, **kw)}]"


def _p(x) -> str:
    return "—" if pd.isna(x) else "< 0.001" if x < 0.001 else f"{x:.3f}"


def _md(head: List[str], rows: List[list]) -> List[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows] + [""]


def _family(name: str) -> str:
    return mixing.LABELS.get(name, name)


def _missing(r) -> str:
    parts = ([f"{int(r['missing_n'])} selecciones"] if r["missing_n"] else []) + ([f"{int(r['missing_matches'])} partidos"] if r["missing_matches"] else [])
    return "llega" if not parts else "faltan " + " y ".join(parts)


def _short(r) -> str:
    """Qué le falta a una familia para que la regla la examine (suelos de `core.mixing` y 30 grupos independientes)."""
    parts = [f"{mixing.MIN_SELECTIONS - int(r['n'])} selecciones"] if r["n"] < mixing.MIN_SELECTIONS else []
    if r["matches"] < mixing.MIN_MATCHES:
        parts.append(f"{mixing.MIN_MATCHES - int(r['matches'])} partidos")
    elif r["groups"] < mixing.MIN_MATCHES:
        parts.append(f"{mixing.MIN_MATCHES - int(r['groups'])} días con partidos (evidencia guardada por día)")
    return "llega" if not parts else "faltan " + " y ".join(parts)


def _verdict(examined, proven) -> str:
    return "PASA" if proven else "no pasa" if examined else "no se examina"


def _day(text: str) -> str:
    return pd.Timestamp(text).strftime("%d/%m/%Y")


def _gate_table(t: pd.DataFrame) -> List[str]:
    if t.empty:
        return ["Sin evidencia.", ""]
    first = t.iloc[0]
    return _md(["Deporte", "Familia", f"Vigente ({_day(first['in_force'])}): selecciones, veredicto", "Partidos", "Selecciones", "Muestra", "Brier mezcla",
                "Brier mercado", "Diferencia [90 %]", "p", "p corregido (Holm en su deporte)", f"Siguiente ({_day(first['next'])}), con lo guardado"],
               [[SPORT_LABELS[r["sport"]], _family(r["family"]), f"{int(r['n_in_force'])}, {_verdict(r['examined_in_force'], r['proven_in_force'])}",
                 int(r["matches"]), int(r["n"]), _short(r), _num(r["brier_mix"]), _num(r["brier_market"]),
                 f"{_num(r['diff'], 5, True)} {_ci(r['low'], r['high'], digits=5, sign=True)}", _p(r["p"]), _p(r["p_holm"]),
                 _verdict(r["examined"], r["proven"])] for _, r in t.iterrows()])


def _error_rows(t: pd.DataFrame) -> List[list]:
    return [[_family(r["family"]), int(r["matches"]), int(r["n"]), _num(r["brier_model"]), _num(r["brier_market"]),
             f"{_num(r['brier_diff'], sign=True)} {_ci(r['brier_low'], r['brier_high'], sign=True)}",
             _num(r["logloss_model"]), _num(r["logloss_market"]),
             f"{_num(r['logloss_diff'], sign=True)} {_ci(r['logloss_low'], r['logloss_high'], sign=True)}",
             f"{_pct(r['cal_says'], sign=False)} → {_pct(r['cal_happens'], sign=False)} ({_pct(r['cal_gap'])} {_ci(r['cal_low'], r['cal_high'], _pct)})"]
            for _, r in t.iterrows()]


ERROR_HEAD = ["Familia", "Partidos", "Selecciones", "Brier modelo", "Brier mercado", "Diferencia [90 %]", "Log loss modelo",
              "Log loss mercado", "Diferencia [90 %]", "Favorito del modelo: dice → pasa (diferencia [90 %])"]


def _money(n, value, low, high) -> str:
    return "ninguna" if not n else f"{int(n)}: {_pct(value)} {_ci(low, high, _pct)}"


def report(data: Path, rows_dir: Optional[Path] = None, record: Optional[Path] = None, n_boot: int = V.N_BOOT,
           tables: Optional[Path] = None, evidence_file: Optional[Path] = None, today=None) -> str:
    """El informe completo en markdown. `tables`: carpeta donde dejar las tablas en CSV (con todos los decimales).
    `evidence_file`: el archivo de sumas que lee la app (`config/w_evidence.csv`), para dar también su veredicto.
    `today`: día para el que se pregunta qué revisión está vigente (por defecto, el siguiente al último dato)."""
    data = Path(data)
    rows_dir = Path(rows_dir) if rows_dir is not None else data / "market_backtest"
    record = Path(record) if record is not None else data / "historial.db"
    hist = {s: load_rows(rows_dir, s) for s in SPORTS}
    defects: Dict[str, list] = {s: [] for s in SPORTS}
    sides = {s: history_sides(s, hist[s], read_lines(data, s), defects[s]) for s in SPORTS if not hist[s].empty}
    hist = {s: without_bad_openings(d, sides[s]) if s in sides else d for s, d in hist.items()}
    rec = read_record(data, record)
    saved: Dict[str, pd.DataFrame] = {}
    L = ["# Validación por familia de mercado", "",
         f"Datos: `{data.name}`; filas de la prueba histórica: `{rows_dir.name}`; registro: "
         f"{'`' + record.name + '`' if rec else 'no hay'}. Intervalos del 90 % remuestreando partidos enteros ({n_boot} remuestreos, "
         f"semilla {V.SEED}). Diferencia = modelo − mercado: negativa quiere decir que el modelo se equivoca menos.", ""]

    # 1. prueba histórica
    L += ["## 1. Prueba histórica contra bwin", "",
          "Cada partido ya jugado se calculó solo con lo anterior a su inicio y se comparó con la última cuota de bwin sin margen. "
          "Una selección por mercado (un solo lado).", ""]
    dropped = []
    for s in sides:
        by_market = pd.Series([m for _, m in defects[s]], dtype=object).value_counts()
        dropped.append(f"{SPORT_LABELS[s]}: " + (", ".join(f"{m} en {int(k)}" for m, k in by_market.items()) if len(by_market) else "ninguna")
                       + f" (de {hist[s]['match_id'].nunique()} partidos)")
    L += ["Aperturas descartadas. Defecto conocido de las aperturas que guarda 365Scores: en mercados con línea (sobre todo el total de NHL) a "
          "veces la apertura queda pegada al lado contrario, y el modelo «apuesta» justo a esos precios imposibles. Por eso, en los mercados con "
          "línea, no se usa la apertura (1) de un mercado cuyas aperturas van al revés que las últimas cuotas entre dos líneas del mismo partido, "
          "ni (2) de una línea cuya apertura da por favorito al lado contrario que su última cuota. Partidos a los que se les quitó alguna, por "
          "mercado (nombre interno): "
          + ("; ".join(dropped) if dropped else "no hay filas") + ". Coste: (2) también quita movimientos reales que cruzan el 50 %; en las "
          "familias sin el defecto «apertura contra el cierre» se mueve unas décimas, y más donde hay pocas apuestas. Aun así, la "
          "apertura de un total de NHL sigue siendo el dato menos fiable de este informe.", ""]
    history = []
    for s, d in sides.items():
        t = money_table(hist[s], value_bets(d, "odds"), value_bets(d, "opening"), n_boot)
        history.append(t)
        days = hist[s]["known_at"].dt.strftime("%d/%m/%Y")
        L += [f"### {SPORT_LABELS[s]}: {hist[s]['match_id'].nunique()} partidos del {days.iloc[hist[s]['known_at'].argmin()]} al "
              f"{days.iloc[hist[s]['known_at'].argmax()]}, {len(hist[s])} selecciones", ""]
        L += _md(ERROR_HEAD, _error_rows(t))
        L += ["Dinero: apuestas que haría el modelo solo (su probabilidad × cuota > 1), una unidad cada una.", ""]
        L += _md(["Familia", "Al último precio: apuestas y retorno [90 %]", "A la apertura: apuestas y retorno [90 %]",
                  "Apertura contra el cierre [90 %]"],
                 [[_family(r["family"]), _money(r["bets"], r["ret"], r["ret_low"], r["ret_high"]),
                   _money(r["open_bets"], r["open_ret"], r["open_ret_low"], r["open_ret_high"]),
                   _money(r["clv_n"], r["clv"], r["clv_low"], r["clv_high"])] for _, r in t.iterrows()])
    if not sides:
        L += ["No hay filas de la prueba histórica en esta carpeta.", ""]
    saved["historica"] = pd.concat(history, ignore_index=True) if history else pd.DataFrame()

    # 2. veredicto con toda la evidencia (lo que cuenta la app: prueba histórica + registro, cada partido una vez)
    pooled = []
    for s in SPORTS:
        own = rec.get(s, {}).get("rows", pd.DataFrame(columns=ROW_COLUMNS))
        past = hist[s][~hist[s]["match_id"].isin(set(own["match_id"]))] if not own.empty else hist[s]
        pooled += [p for p in (past, own) if not p.empty]
    evidence = pd.concat(pooled, ignore_index=True) if pooled else pd.DataFrame(columns=ROW_COLUMNS)
    verdict = V.family_tests(V.family_table(evidence, n_boot=n_boot))
    saved["familias"] = verdict
    examined = int(verdict["examined"].max()) if len(verdict) else 0
    if today is None:
        last = pd.to_datetime(evidence["known_at"], utc=True).max() if len(evidence) else pd.Timestamp.now(tz="UTC")
        today = (last + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    gate = gate_rows(hist, rec, today, n_boot)
    saved["puerta"] = gate
    level = V.ALPHA / (V.LOOKS * len(V.SPORTS))
    L += ["## 2. Qué familias pasan", "",
          f"Regla conectada (`core.validation.gate`). Una familia puede llevar etiqueta de valor si tiene {mixing.MIN_SELECTIONS}+ selecciones "
          f"liquidadas con cuota, de {mixing.MIN_MATCHES}+ partidos, y en ellas la mezcla de modelo y mercado, con el peso que la app tenía cada "
          "día, se equivocó menos que el mercado solo por más de lo que explica la suerte: prueba de un lado que remuestrea partidos enteros "
          "(varias líneas de un partido cuentan como un solo resultado). El veredicto se fija el día 1 de cada mes con lo jugado hasta entonces. "
          f"Cada revisión gasta {V.ALPHA * 100:g} %/{V.LOOKS} del riesgo y cada deporte un tercio ({level * 100:.3f} %), repartido entre sus familias "
          f"examinadas (Holm). Revisión vigente: {_day(V.checkpoint(today))}; siguiente: {_day(gate['next'].iloc[0]) if len(gate) else '—'} "
          "(sus columnas usan todo lo guardado hasta hoy: son información, el veredicto no cambia antes de ese día). Diferencia = mezcla − mercado.", "",
          "### Con las filas de esta carpeta y el registro", ""]
    L += _gate_table(gate)
    if evidence_file is not None:
        app = gate_rows({}, rec, today, n_boot, file=pd.read_csv(evidence_file).reindex(columns=mixing.SUM_COLUMNS))
        saved["puerta_app"] = app
        L += [f"### Con el archivo de evidencia de la app (`{Path(evidence_file).name}`) y el registro", "",
              "Esto es lo que la app calcula de verdad: sus sumas guardadas más su registro.", ""]
        L += _gate_table(app)
    shown = saved.get("puerta_app", gate)
    L += [f"Pasan la regla en la revisión vigente: {int(shown['proven_in_force'].sum()) if len(shown) else 0} familias. Con lo guardado hasta hoy "
          f"pasarían la siguiente: {int(shown['proven'].sum()) if len(shown) else 0}.", "",
          "### El modelo solo contra el mercado (información: no decide)", "",
          f"Evidencia = prueba histórica + registro de la app, cada partido una sola vez. «Regla anterior» = la que había antes de conectar esta: "
          f"{mixing.MIN_SELECTIONS}+ selecciones, {mixing.MIN_MATCHES}+ partidos y Brier del modelo igual o menor que el del mercado, por poco que sea. "
          f"«Modelo solo con Holm» = pedir que el modelo, sin mezclar, gane al mercado más allá del azar al {V.ALPHA * 100:g} % repartido entre las "
          f"{examined} familias examinadas (una sola mirada).", ""]
    L += _md(["Deporte", "Familia", "Partidos", "Selecciones", "Muestra", "Diferencia de Brier [90 %]", "Regla anterior", "p", "p corregido (Holm)",
              "Benjamini-Hochberg", "Contracción: P(ventaja > 0)", "Modelo solo con Holm"],
             [[SPORT_LABELS[r["sport"]], _family(r["family"]), int(r["matches"]), int(r["n"]), _missing(r),
               f"{_num(r['brier_diff'], sign=True)} {_ci(r['brier_low'], r['brier_high'], sign=True)}",
               "pasa" if r["today"] else "no pasa", _p(r["p_brier"]), _p(r["p_holm"]), _p(r["p_bh"]),
               _pct(r["edge_prob"], 0, sign=False), "PASA" if r["passes"] else "no pasa"] for _, r in verdict.iterrows()])
    L += ["p = probabilidad de ver una diferencia así o mejor si el modelo no fuera mejor que el mercado. Se muestra también en las familias "
          "que no llegan a la muestra, solo como información: esas no se examinan ni cuentan para la corrección.", "",
          f"Con la regla anterior pasarían {int(verdict['today'].sum()) if len(verdict) else 0} familias; con el modelo solo y Holm, "
          f"{int(verdict['passes'].sum()) if len(verdict) else 0}; con Benjamini-Hochberg, {int(verdict['passes_bh'].sum()) if len(verdict) else 0}; "
          f"con la contracción, {int(verdict['passes_shrink'].sum()) if len(verdict) else 0}.", ""]

    # 3. registro de la app
    L += ["## 3. Registro de la app", ""]
    if not rec:
        L += [f"Esta carpeta está sin registro de la app (no hay `{record.name}`).", ""]
    records = []
    for s, r in rec.items():
        n_matches = int(r["rows"]["match_id"].nunique()) if not r["rows"].empty else 0
        L += [f"### {SPORT_LABELS[s]}: {r['logged']} partidos guardados, {r['priced']} con cuota ({r['sides']:.0f} selecciones con cuota por partido), "
              f"{n_matches} liquidados que cuentan como evidencia ({len(r['rows'])} selecciones)", ""]
        if r["rows"].empty:
            L += ["Ningún partido del registro tiene resultado y cuota en esta carpeta: no hay nada que medir.", ""]
            continue
        t = V.family_table(r["rows"], r["bets"], n_boot=n_boot)
        records.append(t)
        L += _md(ERROR_HEAD + ["Apuestas del modelo solo: retorno", "Contra el cierre de bwin"],
                 [row + [_money(q["bets"], q["ret"], q["ret_low"], q["ret_high"]), _money(q["clv_n"], q["clv"], q["clv_low"], q["clv_high"])]
                  for row, (_, q) in zip(_error_rows(t), t.iterrows())])
        if n_matches < V.MIN_INTERVAL_MATCHES:
            L += [f"Con {n_matches} partidos no se calcula intervalo: estos números no permiten concluir nada.", ""]
    saved["registro"] = pd.concat(records, ignore_index=True) if records else pd.DataFrame()

    # 4. calibración por tramos
    L += ["## 4. Calibración por tramos", "",
          "Lo que el modelo dice del lado que ve más probable contra lo que pasó, con toda la evidencia del deporte. Diferencia = pasa − dice: "
          "negativa quiere decir que promete de más.", ""]
    bins = []
    for s in SPORTS:
        own = evidence[evidence["sport"] == s]
        if own.empty:
            continue
        b = V.calibration_bins(own, n_boot=n_boot)
        bins.append(b.assign(sport=s))
        L += _md([SPORT_LABELS[s], "Partidos", "Selecciones", "Dice", "Pasa", "Diferencia [90 %]"],
                 [[r["bin"], int(r["matches"]), int(r["n"]), _pct(r["says"], sign=False), _pct(r["happens"], sign=False),
                   f"{_pct(r['gap'])} {_ci(r['gap_low'], r['gap_high'], _pct)}"] for _, r in b.iterrows()])
    saved["calibracion"] = pd.concat(bins, ignore_index=True) if bins else pd.DataFrame()

    # 5. otras miradas a la prueba histórica
    L += ["## 5. Otras miradas", "",
          f"Diferencia de Brier (modelo − mercado) si el mercado es la apertura de bwin en vez de la última cuota, y solo en el último "
          f"{LAST_SHARE * 100:g} % de los partidos de cada familia en el tiempo. «Peso» = la parte del modelo que, mezclada con la cuota, "
          "habría acertado más: 0 quiere decir que el modelo no añade nada a la cuota; 0.5 o más, que el modelo solo ya iguala o gana al "
          "mercado; la mezcla que usa la app gana al mercado cuando este peso pasa de la mitad del que la app usa (0.075 con el 0.15 por "
          "defecto). Informativo: no decide, y son muchas miradas sin corregir.", ""]
    other, saved_weights = [], []
    for s in sides:
        base = V.family_table(hist[s], n_boot=n_boot).set_index("family")
        weight = best_weight(hist[s], n_boot=n_boot).set_index("family")
        opened = V.family_table(hist[s].dropna(subset=["fair_open"]).assign(fair=lambda d: d["fair_open"]), n_boot=n_boot).set_index("family")
        late = V.family_table(pd.concat([last_matches(g) for _, g in hist[s].groupby("family")]), n_boot=n_boot).set_index("family")
        for fam, r in base.iterrows():
            o, q = (t.loc[fam] if fam in t.index else None for t in (opened, late))
            other.append([SPORT_LABELS[s], _family(fam), f"{_num(r['brier_diff'], sign=True)} {_ci(r['brier_low'], r['brier_high'], sign=True)}",
                          "—" if o is None else f"{int(o['matches'])}: {_num(o['brier_diff'], sign=True)} {_ci(o['brier_low'], o['brier_high'], sign=True)}",
                          "—" if q is None else f"{int(q['matches'])}: {_num(q['brier_diff'], sign=True)} {_ci(q['brier_low'], q['brier_high'], sign=True)}",
                          f"{_num(weight.loc[fam, 'w'], 2)} {_ci(weight.loc[fam, 'w_low'], weight.loc[fam, 'w_high'], digits=2)}"])
        saved_weights.append(weight.reset_index().assign(sport=s))
    saved["peso"] = pd.concat(saved_weights, ignore_index=True) if saved_weights else pd.DataFrame()
    L += _md(["Deporte", "Familia", "Contra la última cuota", "Contra la apertura (partidos: diferencia)", "Últimos partidos (partidos: diferencia)",
              "Peso del modelo que habría acertado más [90 %]"], other)

    # 6. cuánto falta
    L += ["## 6. Cuánto falta", "",
          "Con lo guardado hasta hoy, por familia: lo que le falta para que la regla la examine y, si ya se examina, la diferencia entre mezcla y "
          "mercado que mide y la que necesitaría para pasar siendo la mejor de su deporte («haría falta»; las dos negativas = a favor de la mezcla). "
          "Cuántas veces y cuándo pasaría una familia con ventaja de verdad, a lo largo de un año: `python -m tools.validation_season now power`.", ""]
    L += _md(["Deporte", "Familia", "Partidos", "Selecciones", "Muestra", "Familias examinadas en su deporte", "Diferencia medida", "Error típico", "Haría falta"],
             [[SPORT_LABELS[r["sport"]], _family(r["family"]), int(r["matches"]), int(r["n"]), _short(r), int(r["counted"]), _num(r["diff"], 5, True),
               _num(r["se"], 5), _num(r["needed"], 5, True)] for _, r in shown.iterrows()])

    # 7. el mejor de N mercados
    L += ["## 7. El mejor de N mercados", "",
          "En cada partido de la prueba histórica se miran k lados al azar (20 sorteos por partido) y se elige el de más valor declarado. "
          "«Promete» = valor declarado medio del elegido; «devolvió» = su retorno real a la última cuota de bwin; «corregido» = lo que promete "
          "tras restar la suerte esperada del mejor de k (solo donde el modelo trae intervalo).", ""]
    curse = []
    for s, d in sides.items():
        for w, name in ((1.0, "modelo solo"), (mixing.DEFAULT_W, f"mezcla con w = {mixing.DEFAULT_W:.2f}")):
            c = curse_table(d, w=w, n_boot=n_boot)
            curse.append(c.assign(sport=s, w=w))
            L += _md([f"{SPORT_LABELS[s]}, {name}: lados mirados", "Partidos", "Promete", "Devolvió [90 %]", "Promete − devolvió [90 %]", "Corregido"],
                     [[r["label"] + (f" ({r['sides']:.1f} de media)" if r["label"] == "todos" else ""), int(r["matches"]), _pct(r["stated"]),
                       f"{_pct(r['realized'])} {_ci(r['realized_low'], r['realized_high'], _pct)}",
                       f"{_pct(r['gap'])} {_ci(r['gap_low'], r['gap_high'], _pct)}", _pct(r["corrected"])] for _, r in c.iterrows()])
    saved["mejor_de_n"] = pd.concat(curse, ignore_index=True) if curse else pd.DataFrame()
    L += ["Lo que gana por puro azar el mejor de N mercados sin ningún valor, en puntos de valor (cuota 1.80, intervalo del modelo de ±5 puntos):", ""]
    L += _md(["Mercados revisados (N)", "Suerte esperada, en desviaciones", f"w = {mixing.DEFAULT_W:.2f}", "w = 0.50", "w = 1.00"],
             [[n, _num(V.expected_max(n), 2)] + [_pct(V.value_noise(1.8, w, (0.45, 0.55)) * V.expected_max(n), sign=False)
                                                 for w in (mixing.DEFAULT_W, 0.5, 1.0)] for n in (1, 10, 30, 100, 300, 1000)])

    if tables is not None:
        Path(tables).mkdir(parents=True, exist_ok=True)
        for name, t in {**saved, **{f"lados_{s}": d for s, d in sides.items()}}.items():
            t.to_csv(Path(tables) / f"{name}.csv", index=False, lineterminator="\n")
    return "\n".join(L).rstrip() + "\n"


# ----------------------------------------------------------------------------- regenerar filas

def rebuild(data: Path, out: Path, sports: Sequence[str] = SPORTS, parts: int = 4) -> None:
    """Regenera las filas modelo-mercado con el código de hoy (`tools/market_backtest.py`), sin red, y las deja en `out`.
    La carpeta de datos debe llamarse `data` y ser la que indica FOOTBALL_DATA_DIR: así el modelo solo lee de ella."""
    import requests

    import tools.market_backtest as mb

    data = Path(data).resolve()
    if data.name != "data" or Path(os.environ.get("FOOTBALL_DATA_DIR", "")).resolve() != data:
        raise SystemExit("Para regenerar, DATOS debe llamarse «data» y ser la carpeta de FOOTBALL_DATA_DIR.")

    def offline(self, method, url, *args, **kwargs):
        raise requests.ConnectionError(f"sin red: la validación no descarga nada ({url})")

    requests.sessions.Session.request = offline
    mb.ROOT = data.parent
    Path(out).mkdir(parents=True, exist_ok=True)
    for sport in sports:
        for i in range(parts if sport == "football" else 1):
            d = mb.football_rows((i, parts)) if sport == "football" else mb.us_rows(sport, (0, 1))
            d.to_csv(Path(out) / f"{sport}_{i}.csv", index=False, lineterminator="\n")
            print(f"{sport} {i}: {len(d)} filas, {d['match_id'].nunique() if len(d) else 0} partidos", file=sys.stderr, flush=True)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validación por familia de mercado con lo guardado (sección 9).")
    parser.add_argument("data", type=Path, help="carpeta de datos")
    parser.add_argument("--rows", type=Path, help="carpeta con las filas de la prueba histórica (por defecto DATOS/market_backtest)")
    parser.add_argument("--record", type=Path, help="archivo SQLite con el registro de la app (por defecto DATOS/historial.db)")
    parser.add_argument("--rebuild", type=Path, help="regenera antes las filas con el modelo de hoy en esta carpeta, y las usa")
    parser.add_argument("--evidence", type=Path, help="archivo de sumas que lee la app (config/w_evidence.csv): añade su veredicto")
    parser.add_argument("--today", help="día (AAAA-MM-DD) para el que se pregunta la revisión vigente; por defecto, el siguiente al último dato")
    parser.add_argument("--boot", type=int, default=V.N_BOOT, help="remuestreos")
    parser.add_argument("--out", type=Path, help="archivo markdown de salida (por defecto, la pantalla)")
    parser.add_argument("--tables", type=Path, help="carpeta donde dejar las tablas en CSV")
    args = parser.parse_args(argv)
    if args.rebuild is not None:
        rebuild(args.data, args.rebuild)
    text = report(args.data, args.rebuild or args.rows, args.record, args.boot, args.tables, args.evidence, args.today)
    if args.out is not None:
        with open(args.out, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
