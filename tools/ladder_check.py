# tools/ladder_check.py
"""Cuánto cobra la casa en las escaleras de jugador («N o más»), medido con sus propios precios (`sports/ladder_margin.py`).

Uso:  python tools/ladder_check.py --sport nba --table salida/escalones.csv
          [--raw rsico=respuesta.json betplay=respuesta.json] [--at 2026-12-23T16:36:00Z]
          [--store data/nba/odds.db] [--gold data/nba/gold.db] [--resamples 2000]

Añade a la tabla (`--table`: una fila por escalón y consulta) los escalones de respuestas de Kambi ya guardadas
(`--raw casa=archivo`; todas las de una llamada son una sola consulta, hecha a la hora `--at`) o del historial local de
cuotas (`--store`), sin repetir lo que ya estaba. Después mide, con la última consulta de cada partido:
- el escalón que cae justo en la línea normal de dos lados (misma apuesta, dos precios): no supone nada;
- el nivel y el reparto del margen, ajustando cada escalera con una distribución que pasa por la línea normal, con
  intervalo 90 % por remuestreo de jugadores enteros;
- el costo de cada escalón como lo calcula la app (1 − probabilidad de mercado × cuota), por cuota y por estadística;
- con `--gold`, una segunda medida que no ajusta el margen: la anchura de la distribución sale de los partidos reales.
No llama a ninguna API ni escribe en ninguna base: lee archivos y escribe la tabla. No dice qué apostar: ningún escalón
se ha liquidado todavía.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sqlite3
import sys
import warnings
from typing import Optional

import numpy as np
import pandas as pd

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
warnings.filterwarnings("ignore")

from sports import ladder_margin as lm  # noqa: E402
from sports import ladders  # noqa: E402

KEY = ["event_id", "fetched_at", "house", "scope", "participant", "family", "rung"]      # un escalón de una consulta
BANDS = (("menos de 1.30", 1.0, 1.295), ("1.30 a 1.60", 1.295, 1.605), ("1.61 a 2.35", 1.605, 2.355),
         ("2.36 a 3.50", 2.355, 3.505), ("más de 3.50", 3.505, np.inf))
PRICES = (1.15, 1.30, 1.45, 1.60, 1.87, 2.35, 3.50, 6.00)
MIN_PLAYERS = 5                                # con menos jugadores no se mide el reparto
RESAMPLES = 2000
SEED = 20261223
FLOOR = 0.29                                   # error que deja solo el redondeo del precio, en pasos


# ----------------------------------------------------------------------------- leer y guardar

def _iso(value) -> str:
    ts = pd.Timestamp(value)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def read_raw(cfg, sources, at) -> pd.DataFrame:
    """Filas (mercados de hoy y escalones) de respuestas de Kambi guardadas: `sources` = [(casa, archivo)]. Todas
    cuentan como una sola consulta, hecha a la hora `at`."""
    from sports.odds import parse_event

    frames = []
    for house, path in sources:
        with (gzip.open(path, "rt", encoding="utf-8") if str(path).endswith(".gz") else open(path, encoding="utf-8")) as fh:
            payload = json.load(fh)
        frames += [f for f in (parse_event(cfg, payload, house), ladders.read(cfg, payload, house)[0]) if not f.empty]
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True).assign(fetched_at=_iso(at))


def read_store(path: str) -> pd.DataFrame:
    """Filas de jugador del historial local de cuotas (`odds.db`), solo de consultas hechas antes del inicio."""
    con = sqlite3.connect("file:" + str(path).replace("\\", "/") + "?mode=ro", uri=True)
    try:
        d = pd.read_sql("SELECT fetched_at, start_utc, event_id, house, family, scope, side, line, odds, participant "
                        "FROM odds_snapshot WHERE participant IS NOT NULL", con)
    finally:
        con.close()
    before = d["start_utc"].isna() | (d["fetched_at"] < d["start_utc"])
    return d[before].drop(columns="start_utc").reset_index(drop=True)


def _typed(table: pd.DataFrame) -> pd.DataFrame:
    d = table[lm.COLUMNS].copy()
    for col in ("event_id", "rung"):
        d[col] = pd.to_numeric(d[col]).astype("int64")
    for col in ("fetched_at", "house", "scope", "participant", "stat", "family", "kind", "anchor_house"):
        d[col] = d[col].astype("object").where(d[col].notna(), None)
    for col in ("line", "odds", "anchor_line", "anchor_over", "anchor_under", "overround", "anchor_fair"):
        d[col] = pd.to_numeric(d[col]).astype("float64")
    return d


def add_capture(table: Optional[pd.DataFrame], rows: Optional[pd.DataFrame], cfg) -> pd.DataFrame:
    """La tabla con los escalones de `rows` añadidos; lo que ya estaba (mismo partido, hora, casa y escalón) no se repite."""
    parts = [_typed(table)] if table is not None and len(table) else []
    if rows is not None and len(rows):
        parts.append(_typed(lm.rung_table(rows, cfg)))
    if not parts:
        return pd.DataFrame(columns=lm.COLUMNS)
    return pd.concat(parts, ignore_index=True).drop_duplicates(KEY, keep="last").sort_values(KEY).reset_index(drop=True)


def load_table(path: str) -> Optional[pd.DataFrame]:
    """La tabla guardada (solo lo leído de la casa: lo medido se vuelve a calcular); None si aún no existe."""
    return _typed(pd.read_csv(path)) if os.path.exists(path) else None


def save_table(table: pd.DataFrame, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        table.to_csv(fh, index=False, lineterminator="\n")


def last_capture(table: pd.DataFrame) -> pd.DataFrame:
    """La última consulta de cada partido: varias consultas del mismo partido no son observaciones nuevas."""
    return table[table["fetched_at"] == table.groupby("event_id")["fetched_at"].transform("max")].reset_index(drop=True)


# ----------------------------------------------------------------------------- medir

def _band(odds) -> pd.Categorical:
    o = np.asarray(odds, float)
    labels = [b[0] for b in BANDS]
    idx = np.select([(o >= low) & (o < high) for _, low, high in BANDS], np.arange(len(BANDS)), -1)
    return pd.Categorical.from_codes(idx, categories=labels, ordered=True)


def _houses(last: pd.DataFrame) -> dict:
    """Escalones que venden dos casas en la misma consulta y cuántos llevan el mismo precio."""
    g = last.groupby(lm.CAPTURE + ["family", "rung"])["odds"].agg(["size", "nunique"])
    both = g[g["size"] > 1]
    return dict(compared=int(len(both)), same=int((both["nunique"] == 1).sum()))


def _player_interval(d: pd.DataFrame, column: str, resamples: int, seed: int) -> pd.DataFrame:
    """Media de `column` por rango de cuota, con intervalo 90 % por remuestreo de jugadores enteros."""
    players = np.array(sorted(d["participant"].unique()), dtype=object)
    per = d.groupby(["participant", "band"], observed=False)[column].agg(["sum", "count"]).unstack("band").reindex(players)
    total, count = per["sum"].to_numpy(float), per["count"].to_numpy(float)
    picks = np.random.default_rng(seed).integers(0, len(players), size=(resamples, len(players)))
    with np.errstate(invalid="ignore", divide="ignore"):
        boot = np.nansum(total[picks], axis=1) / np.nansum(count[picks], axis=1)
        mean = np.nansum(total, axis=0) / np.nansum(count, axis=0)
        low, high = np.nanpercentile(boot, 5, axis=0), np.nanpercentile(boot, 95, axis=0)
    return pd.DataFrame({"band": [b[0] for b in BANDS], "mean": mean, "low": low, "high": high})


def measure(table: pd.DataFrame, resamples: int = RESAMPLES, seed: int = SEED, games: Optional[pd.DataFrame] = None,
            prop_stats: Optional[dict] = None, t_grid=lm.T_GRID, c_grid=lm.C_GRID, r_grid=lm.R_GRID) -> dict:
    """Todo lo que se informa, con la última consulta de cada partido. `games` (partidos reales de jugadores, con
    `player_id`, `seconds` y las columnas de `prop_stats`) añade la segunda medida, la de la anchura real."""
    last = last_capture(table)
    rows = lm.with_ladder(last)                                   # filas guardadas con ancla, con su escalera
    unique = rows.drop_duplicates(["ladder", "rung"]).sort_values(["ladder", "rung"]).reset_index(drop=True)
    same = lm.on_main_line(last)
    lines = last.dropna(subset=["anchor_line"]).drop_duplicates(lm.CAPTURE + ["family", "anchor_line", "anchor_over", "anchor_under"])
    unit = lm.one_by_one(unique)
    counted = unique[unique["family"].isin(unit)]
    out = dict(captures=int(len(table[["event_id", "fetched_at"]].drop_duplicates())), games=int(last["event_id"].nunique()),
               stored=int(len(last)), distinct=int(len(last.drop_duplicates(lm.CAPTURE + ["family", "rung", "odds"]))),
               anchored=int(len(rows)), unique=int(len(unique)), ladders=int(unique["ladder"].nunique()),
               players=int(unique["participant"].nunique()), houses=_houses(last), unit=unit, fit=None, real=None,
               main_line=dict(n=int(len(same)), same=int((same["steps"] == 0).sum()), lower=int((same["steps"] < 0).sum()),
                              higher=int((same["steps"] > 0).sum()), cost=float(same["cost"].mean()) if len(same) else np.nan,
                              cost_low=float(same["cost"].min()) if len(same) else np.nan,
                              cost_high=float(same["cost"].max()) if len(same) else np.nan),
               level=dict(lines=int(len(lines)), mean=float(lines["overround"].mean()) if len(lines) else np.nan,
                          sd=float(lines["overround"].std()) if len(lines) > 1 else np.nan))
    t = c = np.nan
    draws, scale, family_rows = None, {f: 1.0 for f in unit}, []
    if counted["participant"].nunique() >= MIN_PLAYERS:
        prof = lm.profile(counted, 1.0, t_grid, c_grid, r_grid)
        found = lm.best(prof)
        draws = lm.bootstrap(prof, resamples=resamples, seed=seed)
        t, c = found["t"], found["c"]
        out["fit"] = dict(found, players=int(counted["participant"].nunique()), resamples=int(resamples),
                          t_low=float(draws["t"].quantile(0.05)), t_high=float(draws["t"].quantile(0.95)), t_min=float(draws["t"].min()),
                          c_low=float(draws["c"].quantile(0.05)), c_high=float(draws["c"].quantile(0.95)),
                          flat=lm.best(prof, t=0.0), cut=lm.best(prof, t=1.0))
        chosen = lm.choose_scale(unique[~unique["family"].isin(unit)], c, t, r_grid=r_grid) if len(unique) > len(counted) else {}
        scale.update({f: v["scale"] for f, v in chosen.items()})
        fit_rows = lm.fitted(unique, c, t, scale, r_grid)
        flat_rows = lm.fitted(counted, out["fit"]["flat"]["c"], 0.0, 1.0, r_grid)
        for family, g in fit_rows.groupby("family"):
            row = dict(family=family, stat=g["stat"].iloc[0], rungs=len(g), ladders=g["ladder"].nunique(),
                       level=float(g.drop_duplicates("ladder")["overround"].mean()), one_by_one=family in unit,
                       scale=scale.get(family, 1.0), rms=float(np.sqrt((g["steps_off"] ** 2).mean())),
                       t=np.nan, t_low=np.nan, t_high=np.nan)
            if family in unit:
                mask = (prof.ladders["family"] == family).to_numpy()
                own = lm.bootstrap(prof, mask=mask, resamples=resamples, seed=seed)
                row.update(t=lm.best(prof, mask=mask)["t"], t_low=float(own["t"].quantile(0.05)), t_high=float(own["t"].quantile(0.95)))
            family_rows.append(row)
    else:
        fit_rows = unique.assign(p_fit=np.nan, r_fit=np.nan, mean_fit=np.nan, scale=np.nan, steps_off=np.nan)
        flat_rows = counted.assign(steps_off=np.nan)
    out["by_family"] = pd.DataFrame(family_rows, columns=["family", "stat", "rungs", "ladders", "level", "one_by_one", "scale",
                                                          "rms", "t", "t_low", "t_high"])
    level = out["level"]["mean"]
    unique = lm.readings(fit_rows, c, t, level).assign(band=lambda d: _band(d["odds"]))
    if games is not None and prop_stats:                          # segunda medida: anchura de los partidos reales
        real = lm.real_dispersion(games, {f: prop_stats[f] for f in unit if f in prop_stats})
        unique["p_real"] = np.nan
        for family, info in real.items():
            m = (unique["family"] == family).to_numpy()
            unique.loc[m, "p_real"] = lm.survival(unique.loc[m, "rung"], unique.loc[m, "anchor_line"], unique.loc[m, "anchor_fair"], info["r"])
        unique["cost_real"] = 1.0 - unique["p_real"] * unique["odds"]
        out["real"] = real
    by = unique.groupby("band", observed=False)
    price = pd.DataFrame({"band": [b[0] for b in BANDS], "rungs": by.size().to_numpy()})
    for name in ("flat", "cut", "measured"):
        price[f"cost_{name}"] = by[f"cost_{name}"].mean().to_numpy()
    price["low"] = price["high"] = np.nan
    if draws is not None:
        every = lm.cost(1.0 / unique["odds"].to_numpy(float)[None, :], draws["c"].to_numpy(float)[:, None], draws["t"].to_numpy(float)[:, None])
        for i in range(len(BANDS)):                               # media del rango en cada remuestreo
            inside = (unique["band"].cat.codes == i).to_numpy()
            if inside.any():
                price.loc[i, ["low", "high"]] = np.percentile(every[:, inside].mean(axis=1), [5, 95])
    for name, d in (("off_flat", flat_rows), ("off_measured", unique[unique["family"].isin(unit)])):
        off = d.assign(band=_band(d["odds"])).groupby("band", observed=False)["steps_off"].mean()
        price[name] = off.reindex([b[0] for b in BANDS]).to_numpy()
    if out["real"]:
        real_rows = unique[unique["cost_real"].notna()]
        ci = _player_interval(real_rows, "cost_real", resamples, seed)
        price["rungs_real"] = real_rows.groupby("band", observed=False).size().to_numpy()
        price["cost_real"], price["real_low"], price["real_high"] = ci["mean"].to_numpy(), ci["low"].to_numpy(), ci["high"].to_numpy()
    out["by_price"] = price
    out["cost_at"] = lm.cost_at(PRICES, t, c, draws, level) if out["fit"] else None
    keep = ["ladder", "rung", "p_fit", "r_fit", "mean_fit", "scale", "steps_off"] + (["p_real", "cost_real"] if out["real"] else [])
    full = last.merge(rows[KEY + ["ladder"]], on=KEY, how="left").merge(unique[keep], on=["ladder", "rung"], how="left")
    full = lm.readings(full, c, t, level).assign(band=lambda d: _band(d["odds"]))
    full["margin_fit"] = 1.0 / full["odds"] - full["p_fit"]
    out["rungs"] = full
    return out


# ----------------------------------------------------------------------------- informe

def _pct(x, digits: int = 1) -> str:
    return "—" if x is None or not np.isfinite(x) else f"{100 * x:.{digits}f} %"


def _num(x, digits: int = 2) -> str:
    return "—" if x is None or not np.isfinite(x) else f"{x:+.{digits}f}"


def report(m: dict) -> str:
    """El informe en texto: qué se leyó, qué cobra la casa y qué no se puede saber todavía."""
    from analysis.odds import HOUSES

    main, level, fit, price = m["main_line"], m["level"], m["fit"], m["by_price"]
    houses = sorted({HOUSES.get(h, h) for h in m["rungs"]["house"].unique()})
    out = ["ESCALERAS DE JUGADOR («N o más») · cuánto cobra la casa, medido con sus precios", "",
           "Qué se leyó",
           f"  {m['captures']} consultas de {m['games']} partidos; se mide la última de cada partido: {m['stored']} escalones "
           f"({m['distinct']} distintos) de {' y '.join(houses)}.",
           f"  {m['anchored']} tienen la línea normal de dos lados del mismo jugador (el ancla): {m['unique']} distintos, en "
           f"{m['ladders']} escaleras de {m['players']} jugadores.",
           f"  Casas: {m['houses']['same']} de {m['houses']['compared']} escalones que venden dos casas llevan el mismo precio"
           + (" (son una sola medida, no dos)." if m["houses"]["compared"] and m["houses"]["same"] == m["houses"]["compared"] else "."),
           "",
           "1. Sin suponer nada: el escalón que cae justo en la línea normal (la misma apuesta con dos precios)",
           f"  {main['n']} escalones: {main['same']} de {main['n']} con el mismo precio que el «más de», {main['lower']} más bajo, "
           f"{main['higher']} más alto.",
           f"  Costo de esos escalones (1 - probabilidad sin margen × cuota): {_pct(main['cost'])} (de {_pct(main['cost_low'])} a "
           f"{_pct(main['cost_high'])}).",
           f"  nivel del margen de las líneas normales de jugador: {_pct(level['mean'])} de media en {level['lines']} líneas "
           f"(desviación {_pct(level['sd'])}).", ""]
    out.append("2. Lejos de la línea normal: ¿cobra parejo o más en las cuotas largas?")
    if not fit:
        out += [f"  Con {m['players']} jugadores no alcanza para medir el reparto del margen (mínimo {MIN_PLAYERS} con escalera de "
                "una estadística que se cuente de a uno).", ""]
    else:
        out += [f"  Ajuste en {', '.join(m['unit'])} (se cuentan de a uno): {fit['rungs']} escalones, {fit['ladders']} escaleras, "
                f"{fit['players']} jugadores.",
                f"  reparto {fit['t']:+.1f} [{fit['t_low']:+.1f}, {fit['t_high']:+.1f}] (0 = parejo en todas las cuotas; 1 = el mismo corte "
                "en cada precio: más caro cuanto más larga la cuota)",
                f"  nivel {_pct(fit['c'], 2)} [{_pct(fit['c_low'], 2)}, {_pct(fit['c_high'], 2)}]",
                f"  Error del ajuste: {fit['rms']:.2f} pasos de precio (solo el redondeo deja {FLOOR}). Con margen parejo: "
                f"{fit['flat']['rms']:.2f}. Con el mismo corte en cada precio: {fit['cut']['rms']:.2f}.",
                f"  Intervalos 90 % con {fit['resamples']} remuestreos de jugadores enteros; el reparto más bajo que salió en un "
                f"remuestreo: {fit['t_min']:+.1f}.", "",
                "3. Costo según la cuota (como lo calcula la app: 1 - probabilidad de mercado × cuota)",
                "  cuota    parejo   corte fijo   medido [intervalo 90 %]"]
        for r in m["cost_at"].itertuples():
            out.append(f"  {r.odds:5.2f}   {_pct(r.flat):>7}   {_pct(r.cut):>8}    {_pct(r.measured):>7} [{_pct(r.low)}, {_pct(r.high)}]")
        out.append("")
    out += ["  Por rango de cuota, en los escalones leídos (parejo y corte fijo: con el nivel de la línea normal de cada jugador):",
            "  rango           escalones   parejo   corte fijo   medido [intervalo 90 %]     desajuste parejo / medido (pasos)"]
    for r in price.itertuples():
        out.append(f"  {r.band:<15} {r.rungs:>8}   {_pct(r.cost_flat):>7}   {_pct(r.cost_cut):>8}    {_pct(r.cost_measured):>7} "
                   f"[{_pct(r.low)}, {_pct(r.high)}]      {_num(r.off_flat)} / {_num(r.off_measured)}")
    out.append("")
    if len(m["by_family"]):
        out += ["4. Por estadística (con el margen medido)",
                "  familia            escalones  escaleras   nivel    reparto [90 %]        escala   error (pasos)"]
        for r in m["by_family"].itertuples():
            split = f"{r.t:+.1f} [{r.t_low:+.1f}, {r.t_high:+.1f}]" if r.one_by_one else "no se puede medir"
            out.append(f"  {r.family:<18} {r.rungs:>8} {r.ladders:>10}   {_pct(r.level, 2):>7}   {split:<20}  {r.scale:>4.1f}   {r.rms:>6.2f}")
        out += ["  La escala es de cuánto en cuánto «cuenta» la distribución: 1 en lo que llega de a uno; en puntos y sumas la",
                "  elige el error del ajuste y con ella cambia el reparto, por eso allí no se mide.", ""]
    if m["real"]:
        out += ["5. Segunda medida, con partidos reales (no ajusta el margen): la anchura de la distribución es la que",
                "   tienen los jugadores habituales alrededor de la media de sus partidos anteriores; la media de esta noche",
                "   la fija la línea normal de la casa."]
        for family, info in m["real"].items():
            out.append(f"  {family}: varianza / media {info['ratio']:.2f} en {info['players']} jugadores y {info['games']} partidos")
        out.append("  rango           escalones   costo [intervalo 90 % por jugadores]")
        for r in price.itertuples():
            out.append(f"  {r.band:<15} {r.rungs_real:>8}   {_pct(r.cost_real):>7} [{_pct(r.real_low)}, {_pct(r.real_high)}]")
        out.append("")
    out += ["Qué no muestra",
            "  No se ha liquidado ningún escalón: esto dice cuánto cobra la casa, no si un modelo acierta más que ella.",
            f"  Son {m['games']} partidos y {m['players']} jugadores: el intervalo mide lo que cambia al cambiar de jugadores, no de noche.",
            "  El reparto depende de la forma de la distribución (binomial negativa con la media fijada por la línea normal);",
            "  en el escalón que cae en la línea normal no depende de nada."]
    return "\n".join(out)


def main(argv=None) -> int:
    from sports.config import load_sport

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", default="nba")
    ap.add_argument("--table", required=True, help="tabla acumulada de escalones (CSV); se crea si no existe")
    ap.add_argument("--raw", nargs="*", default=[], metavar="CASA=ARCHIVO", help="respuestas de Kambi guardadas (JSON) de una misma consulta")
    ap.add_argument("--at", default=None, help="hora de esa consulta (UTC); si falta, la del archivo más reciente")
    ap.add_argument("--store", default=None, help="historial local de cuotas (odds.db)")
    ap.add_argument("--gold", default=None, help="Gold local (gold.db) para la segunda medida con partidos reales")
    ap.add_argument("--resamples", type=int, default=RESAMPLES)
    args = ap.parse_args(argv)
    cfg = load_sport(args.sport)
    table = load_table(args.table)
    if args.raw:
        sources = [tuple(item.split("=", 1)) for item in args.raw]
        at = args.at or pd.Timestamp(max(os.path.getmtime(path) for _, path in sources), unit="s", tz="UTC")
        table = add_capture(table, read_raw(cfg, sources, at), cfg)
    if args.store:
        table = add_capture(table, read_store(args.store), cfg)
    if table is None or table.empty:
        print("No hay escalones: pasa respuestas guardadas con --raw o un historial con --store.")
        return 1
    games, prop_stats = None, (cfg.raw.get("dossier") or {}).get("prop_stats") or {}
    if args.gold:
        con = sqlite3.connect("file:" + args.gold.replace("\\", "/") + "?mode=ro", uri=True)
        try:
            games = pd.read_sql("SELECT * FROM player_game WHERE in_model = 1", con)
        finally:
            con.close()
    m = measure(table, resamples=args.resamples, games=games, prop_stats=prop_stats)
    measured = m["rungs"].drop(columns=[c for c in lm.COLUMNS if c not in KEY])
    save_table(table.merge(measured, on=KEY, how="left"), args.table)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")                  # un signo que la consola no tenga no rompe el informe
    print(report(m))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
