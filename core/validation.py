# core/validation.py
"""Validación por familia de mercado: cuándo una familia ha demostrado que supera a la casa (sección 9).

No toca ningún modelo. Cuatro piezas; la primera es la que manda en la app:

0. `gate`: la regla que decide si una familia puede llevar etiqueta de valor (CON VALOR en los tres deportes, «Valor
   firme» y «Valor posible» en fútbol). Se juzga lo que la app usa para calcular el valor: la MEZCLA de modelo y
   mercado, con el peso que la app tenía cada día (solo con evidencia de días anteriores), contra el mercado solo.
   Hace falta: 200+ selecciones y 30+ partidos; error de la mezcla menor que el del mercado (un empate no vale); y que
   la diferencia no la explique el azar, con una prueba de un lado que remuestrea partidos enteros y que se corrige
   por el número de familias examinadas (Holm). El veredicto solo cambia el día 1 de cada mes (`checkpoint`): mirar
   los datos cada día multiplica las ocasiones de acertar por suerte. El riesgo del 5 % es de TODO un año y de los
   tres deportes juntos: cada revisión gasta 1/12 y, dentro de ella, cada deporte un tercio (5 %/36), que Holm reparte
   entre las familias de ESE deporte que llegan a los suelos. Así la cuenta de cada deporte solo necesita lo que su
   propia app ve (el registro de los otros dos no le llega) y la suma nunca pasa del 5 %. Cuenta toda familia que
   llega a los suelos, tenga o no encendida su etiqueta en la configuración: si las apagadas no contaran, encender
   una cuando su prueba ya se ve bien sería elegir después de mirar. `core.mixing.weights` consulta la regla y deja
   el resultado en `Weight.proven`.
1. `family_table`: por deporte y familia, partidos, selecciones, error (Brier y log loss) del modelo y del mercado sobre
   las mismas filas, calibración, retorno y diferencia contra el cierre. Cada intervalo sale de remuestrear PARTIDOS
   enteros: las filas de un partido se mueven juntas, así que la muestra real se parece al número de partidos.
2. `family_tests`: la prueba que una familia debe pasar. Pregunta unilateral: ¿el error del modelo es menor que el del
   mercado, más allá de lo que explica el azar? Se compara la diferencia de Brier con su error típico, que sale del
   mismo remuestreo de partidos. Como se examinan muchas familias, alguna saldría bien por suerte: la exigencia sube
   con el número de familias examinadas (Holm). Nunca es más fácil que la regla de hoy
   (`core.mixing.Weight.beats_market`): hay que cumplir las dos.
3. `adjusted_value`: dentro de un dossier se miran N mercados y se enseñan los de más valor; al mejor de N le sobra, de
   media, el máximo del ruido de N estimaciones. Se resta, usando el intervalo que el modelo ya calcula.

Filas de entrada (`rows`): sport, family, match_id, model (probabilidad del modelo), fair (mercado sin margen) e y (1/0),
un lado por mercado, como las de `core.mixing`. Apuestas (`bets`): sport, family, match_id, odds (cuota tomada), y,
close_fair (probabilidad de cierre sin margen del mismo lado; opcional). Si solo hay sumas por partido: `evidence_table`.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.stats import norm
from scipy.stats import t as student_t

from core import mixing
from core.mixing import MIN_MATCHES, MIN_SELECTIONS

EPS = 1e-6                      # recorte de la probabilidad en el log loss: un fallo «seguro» cuesta mucho, no infinito
ALPHA = 0.05                    # riesgo total, en un año, de dar por buena alguna familia sin ventaja
LOOKS = 12                      # revisiones al año (el día 1 de cada mes); cada una gasta ALPHA / LOOKS
SPORTS = ("football", "nba", "nhl")   # cada deporte gasta un tercio de cada revisión; otro deporte no tiene parte: no pasa
LEVEL = 0.90                    # intervalos del 90 % (percentiles 5 y 95)
N_BOOT, SEED = 10_000, 20261223
MIN_INTERVAL_MATCHES = 10       # con menos partidos el remuestreo no dice nada: números sin intervalo
BINS = (0.5, 0.6, 0.7, 0.85, 1.0)
KEYS = ["sport", "family"]
TABLE_COLUMNS = KEYS + ["matches", "n", "brier_model", "brier_market", "brier_diff", "brier_low", "brier_high", "brier_se", "p_brier",
                        "logloss_model", "logloss_market", "logloss_diff", "logloss_low", "logloss_high", "logloss_se", "p_logloss",
                        "cal_says", "cal_happens", "cal_gap", "cal_low", "cal_high",
                        "bets", "ret", "ret_low", "ret_high", "clv_n", "clv", "clv_low", "clv_high"]
GATE_COLUMNS = KEYS + ["checkpoint", "matches", "n", "groups", "brier_mix", "brier_market", "diff", "low", "high", "se", "p",
                       "examined", "p_holm", "level", "proven"]
MIXTURE_COLUMNS = KEYS + ["match_id", "day", "n", "matches", "w", "diff", "se_market"]
_CELLS = 4_000_000              # pesos por tanda del remuestreo (acota la memoria)
_Z90 = float(norm.ppf(0.95))    # medio ancho de un intervalo del 90 % en desviaciones típicas


# ----------------------------------------------------------------------------- errores

def brier(p, y) -> np.ndarray:
    return (np.asarray(p, float) - np.asarray(y, float)) ** 2


def log_loss(p, y) -> np.ndarray:
    p, y = np.clip(np.asarray(p, float), EPS, 1 - EPS), np.asarray(y, float)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


# ----------------------------------------------------------------------------- remuestreo de partidos completos

def resample(sums, counts, n_boot: int = N_BOOT, seed: int = SEED) -> np.ndarray:
    """Remuestreo de partidos enteros, con reemplazo. `sums` y `counts`: una fila por partido y una columna por
    estadístico (suma de las filas del partido y cuántas son). Devuelve (n_boot, estadísticos): suma / cuenta en cada
    remuestreo, todas las filas al mismo peso. Un remuestreo sin filas para un estadístico queda en NaN, no en 0."""
    s, c = np.asarray(sums, float), np.asarray(counts, float)
    s, c = s.reshape(len(s), -1), c.reshape(len(c), -1)
    groups = len(s)
    out = np.full((n_boot, s.shape[1]), np.nan)
    if not groups:
        return out
    rng, step = np.random.default_rng(seed), max(1, _CELLS // groups)
    for start in range(0, n_boot, step):
        w = rng.multinomial(groups, np.full(groups, 1.0 / groups), size=min(step, n_boot - start)).astype(float)
        num, den = w @ s, w @ c
        np.divide(num, den, out=out[start:start + len(w)], where=den > 0)
    return out


def interval(draws, level: float = LEVEL) -> Tuple[float, float]:
    d = np.asarray(draws, float)
    d = d[~np.isnan(d)]
    if not len(d):
        return float("nan"), float("nan")
    tail = (1.0 - level) / 2.0
    return float(np.quantile(d, tail)), float(np.quantile(d, 1.0 - tail))


def p_not_better(diff, se, matches):
    """p unilateral de «el modelo NO es mejor que el mercado»: la diferencia de error (modelo − mercado) contra su error
    típico, con la t de Student de `matches` − 1 grados de libertad (con pocos partidos pide más). Empate exacto: 1.
    Acepta números o vectores."""
    d, s = np.asarray(diff, float), np.asarray(se, float)
    dof = np.asarray(matches, float) - 1.0
    with np.errstate(divide="ignore", invalid="ignore"):
        p = student_t.cdf(d / s, np.where(dof >= 1, dof, np.nan))
    p = np.where(s == 0, np.where(d < 0, 0.0, 1.0), p)
    p = np.where(np.isnan(d) | np.isnan(s) | (dof < 1), np.nan, p)
    return float(p) if p.ndim == 0 else p


def _standard_error(draws: np.ndarray, matches: int) -> float:
    """Error típico de una media por partidos: desviación de los remuestreos, con el ajuste de muestra pequeña."""
    d = draws[~np.isnan(draws)]
    return float(d.std() * np.sqrt(matches / (matches - 1.0))) if len(d) and matches > 1 else float("nan")


def _difference(name: str, value: float, draws: np.ndarray, matches: int, level: float) -> dict:
    """Intervalo, error típico y p de una diferencia de error (modelo − mercado) a partir de sus remuestreos."""
    low, high = interval(draws, level)
    se = _standard_error(draws, matches)
    return {f"{name}_low": low, f"{name}_high": high, f"{name}_se": se, f"p_{name}": p_not_better(value, se, matches)}


# ----------------------------------------------------------------------------- tabla por familia

def _clean(df: Optional[pd.DataFrame], numeric: Sequence[str], required: Sequence[str]) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=[*KEYS, "match_id", *numeric])
    d = df.assign(**{c: pd.to_numeric(df[c], errors="coerce") if c in df else np.nan for c in numeric})
    return d.dropna(subset=[*KEYS, "match_id", *required])


def _favourite(model: pd.Series, y: pd.Series) -> Tuple[np.ndarray, np.ndarray]:
    """El lado que el modelo ve más probable: lo que dice de él y si pasó."""
    keep = model.to_numpy() >= 0.5
    return np.where(keep, model, 1.0 - model), np.where(keep, y, 1.0 - y)


def _by_match(d: pd.DataFrame, cols: Sequence[str]) -> Tuple[np.ndarray, np.ndarray]:
    """Por partido: suma de cada columna y cuántas filas la traen."""
    g = d.groupby("match_id", sort=True)[list(cols)]
    return g.sum().to_numpy(float), g.count().to_numpy(float)


def family_table(rows: pd.DataFrame, bets: Optional[pd.DataFrame] = None, n_boot: int = N_BOOT, seed: int = SEED,
                 level: float = LEVEL) -> pd.DataFrame:
    """Una fila por deporte y familia (`TABLE_COLUMNS`). Diferencias = modelo − mercado (negativo: el modelo se equivoca
    menos). `cal_*`: lo que el modelo dice de su favorito y lo que pasa. `ret`: retorno medio por unidad de las apuestas;
    `clv`: cuota tomada × probabilidad de cierre − 1. `brier_se`: error típico de la diferencia de Brier. `p_*`: p
    unilateral de que el modelo NO sea mejor que el mercado (`p_not_better`). Con menos de `MIN_INTERVAL_MATCHES`
    partidos: números sin intervalo ni p."""
    d = _clean(rows, ["model", "fair", "y"], ["model", "fair", "y"])
    b = _clean(bets, ["odds", "y", "close_fair"], ["odds"])
    if d.empty:
        return pd.DataFrame(columns=TABLE_COLUMNS)
    says, happens = _favourite(d["model"], d["y"])
    d = d.assign(bm=brier(d["model"], d["y"]), bk=brier(d["fair"], d["y"]), lm=log_loss(d["model"], d["y"]),
                 lk=log_loss(d["fair"], d["y"]), says=says, happens=happens)
    d = d.assign(db=d["bm"] - d["bk"], dl=d["lm"] - d["lk"], gap=d["happens"] - d["says"])
    b = b.assign(ret=b["y"] * b["odds"] - 1.0, clv=b["odds"] * b["close_fair"] - 1.0)
    out = []
    for key, g in d.groupby(KEYS, sort=True):
        n, matches = len(g), int(g["match_id"].nunique())
        mean = g[["bm", "bk", "lm", "lk", "says", "happens", "db", "dl", "gap"]].mean()
        r = dict(zip(KEYS, key), matches=matches, n=n, brier_model=mean["bm"], brier_market=mean["bk"], brier_diff=mean["db"],
                 logloss_model=mean["lm"], logloss_market=mean["lk"], logloss_diff=mean["dl"],
                 cal_says=mean["says"], cal_happens=mean["happens"], cal_gap=mean["gap"])
        if matches >= MIN_INTERVAL_MATCHES:
            draws = resample(*_by_match(g, ["db", "dl", "gap"]), n_boot=n_boot, seed=seed)
            r.update(_difference("brier", mean["db"], draws[:, 0], matches, level))
            r.update(_difference("logloss", mean["dl"], draws[:, 1], matches, level))
            r["cal_low"], r["cal_high"] = interval(draws[:, 2], level)
        own = b[(b["sport"] == key[0]) & (b["family"] == key[1])]
        r.update(bets=int(own["ret"].notna().sum()), clv_n=int(own["clv"].notna().sum()))
        if len(own):
            draws = resample(*_by_match(own, ["ret", "clv"]), n_boot=n_boot, seed=seed)
            for i, name in enumerate(("ret", "clv")):
                if own[name].notna().any():
                    r[name] = float(own[name].mean())
                if own.loc[own[name].notna(), "match_id"].nunique() >= MIN_INTERVAL_MATCHES:
                    r[f"{name}_low"], r[f"{name}_high"] = interval(draws[:, i], level)
        out.append(r)
    return pd.DataFrame(out, columns=TABLE_COLUMNS)


def evidence_table(sums: pd.DataFrame, n_boot: int = N_BOOT, seed: int = SEED, level: float = LEVEL) -> pd.DataFrame:
    """Lo que necesita `family_tests` cuando no hay filas sino sumas por partido, que es como la app puede guardar su
    evidencia: una fila por deporte, familia y partido con `n` (selecciones), `se_model` y `se_market` (errores
    cuadráticos sumados). Da las mismas columnas de Brier que `family_table`; las demás quedan vacías."""
    d = _clean(sums, ["n", "se_model", "se_market"], ["n", "se_model", "se_market"])
    out = []
    for key, g in d.groupby(KEYS, sort=True):
        m = g.groupby("match_id", sort=True)[["n", "se_model", "se_market"]].sum()
        n, matches = float(m["n"].sum()), len(m)
        r = dict(zip(KEYS, key), matches=matches, n=int(n), brier_model=float(m["se_model"].sum() / n), brier_market=float(m["se_market"].sum() / n))
        r["brier_diff"] = r["brier_model"] - r["brier_market"]
        if matches >= MIN_INTERVAL_MATCHES:
            draws = resample((m["se_model"] - m["se_market"]).to_numpy(float), m["n"].to_numpy(float), n_boot=n_boot, seed=seed)[:, 0]
            r.update(_difference("brier", r["brier_diff"], draws, matches, level))
        out.append(r)
    return pd.DataFrame(out, columns=TABLE_COLUMNS)


def calibration_bins(rows: pd.DataFrame, edges: Sequence[float] = BINS, n_boot: int = N_BOOT, seed: int = SEED,
                     level: float = LEVEL) -> pd.DataFrame:
    """Lo que el modelo dice de su favorito contra lo que pasa, por tramos de probabilidad (todas las filas que se le
    den, juntas). `gap` = pasa − dice (negativo: promete de más), con intervalo por partidos."""
    cols = ["bin", "matches", "n", "says", "happens", "gap", "gap_low", "gap_high"]
    d = _clean(rows.assign(sport="", family="") if rows is not None and not rows.empty else rows, ["model", "y"], ["model", "y"])
    if d.empty:
        return pd.DataFrame(columns=cols)
    says, happens = _favourite(d["model"], d["y"])
    d = d.assign(says=says, happens=happens, gap=happens - says, _bin=np.digitize(says, list(edges[1:-1])))
    out = []
    for i, g in d.groupby("_bin", sort=True):
        r = dict(bin=f"{edges[i] * 100:g}–{edges[i + 1] * 100:g} %", matches=int(g["match_id"].nunique()), n=len(g),
                 says=float(g["says"].mean()), happens=float(g["happens"].mean()), gap=float(g["gap"].mean()))
        if r["matches"] >= MIN_INTERVAL_MATCHES:
            r["gap_low"], r["gap_high"] = interval(resample(*_by_match(g, ["gap"]), n_boot=n_boot, seed=seed)[:, 0], level)
        out.append(r)
    return pd.DataFrame(out, columns=cols)


# ----------------------------------------------------------------------------- corrección por familias examinadas

def _adjust(p, step) -> np.ndarray:
    """p ajustados en el orden de entrada; los NaN (familias sin prueba) ni se ajustan ni cuentan como examinadas."""
    p = np.asarray(p, float)
    out, ok = np.full(len(p), np.nan), ~np.isnan(p)
    if ok.any():
        order = np.argsort(p[ok], kind="stable")
        adjusted = np.empty(len(order))
        adjusted[order] = step(p[ok][order])
        out[ok] = np.minimum(adjusted, 1.0)
    return out


def holm(p) -> np.ndarray:
    """Holm: la familia con el p más pequeño paga por todas las examinadas (p × m), la siguiente por las que quedan
    (p × (m − 1))… Vale con cualquier dependencia entre familias. Mantiene el riesgo de ALGUNA etiqueta falsa."""
    return _adjust(p, lambda s: np.maximum.accumulate(s * np.arange(len(s), 0, -1)))


def benjamini_hochberg(p) -> np.ndarray:
    """Benjamini-Hochberg: controla la proporción de etiquetas falsas entre las dadas, no que haya alguna. Solo para
    comparar; exige que las familias no dependan entre sí de forma adversa, cosa que aquí no se puede garantizar."""
    return _adjust(p, lambda s: np.minimum.accumulate((s * len(s) / np.arange(1, len(s) + 1))[::-1])[::-1])


def shrink(edges, errors) -> Tuple[np.ndarray, np.ndarray, float]:
    """Contracción hacia 0 (solo para comparar): si las ventajas medidas no se dispersan más que su propio ruido, todas
    se quedan en 0. Devuelve (ventaja contraída, probabilidad de que sea mayor que 0, varianza entre familias)."""
    e, s = np.asarray(edges, float), np.asarray(errors, float)
    ok = ~(np.isnan(e) | np.isnan(s))
    post, prob = np.full(len(e), np.nan), np.full(len(e), np.nan)
    if not ok.any():
        return post, prob, 0.0
    tau2 = max(0.0, float(np.mean(e[ok] ** 2 - s[ok] ** 2)))
    total = tau2 + s[ok] ** 2
    keep = np.divide(tau2, total, out=np.zeros(int(ok.sum())), where=total > 0)          # parte de la ventaja que se conserva
    post[ok] = keep * e[ok]
    sd = np.sqrt(keep) * s[ok]
    z = np.divide(post[ok], sd, out=np.zeros(int(ok.sum())), where=sd > 0)
    prob[ok] = np.where(sd > 0, norm.cdf(z), np.where(post[ok] > 0, 1.0, np.where(post[ok] < 0, 0.0, 0.5)))
    return post, prob, tau2


def family_tests(table: pd.DataFrame, alpha: float = ALPHA) -> pd.DataFrame:
    """Veredicto por familia sobre la tabla de `family_table` (con TODAS las familias de los tres deportes: las que se
    examinan a la vez cuentan). Añade: `eligible` (200+ selecciones y 30+ partidos), `missing_n`, `missing_matches`,
    `today` (regla actual: elegible y Brier del modelo ≤ el del mercado), `examined` (familias con prueba), `p_holm`,
    `passes` (regla propuesta: `today` y p de Holm ≤ alpha) y, para comparar, `p_bh`, `passes_bh`, `edge` (Brier
    mercado − modelo), `edge_shrunk`, `edge_prob` y `passes_shrink`."""
    n, matches = table["n"].to_numpy(float), table["matches"].to_numpy(float)
    diff, se = table["brier_diff"].to_numpy(float), table["brier_se"].to_numpy(float)
    eligible = (n >= MIN_SELECTIONS) & (matches >= MIN_MATCHES)
    today = eligible & (table["brier_model"].to_numpy(float) <= table["brier_market"].to_numpy(float))
    p = np.where(eligible, table["p_brier"].to_numpy(float), np.nan)
    p_holm, p_bh = holm(p), benjamini_hochberg(p)
    shrunk, prob, _ = shrink(np.where(eligible, -diff, np.nan), np.where(eligible, se, np.nan))
    extra = pd.DataFrame(dict(missing_n=np.maximum(0, MIN_SELECTIONS - n).astype(int), missing_matches=np.maximum(0, MIN_MATCHES - matches).astype(int),
                              eligible=eligible, today=today, examined=int((~np.isnan(p)).sum()), p_holm=p_holm, p_bh=p_bh, edge=-diff,
                              edge_shrunk=shrunk, edge_prob=prob, passes=today & (p_holm <= alpha), passes_bh=today & (p_bh <= alpha),
                              passes_shrink=today & (prob >= 1.0 - alpha)), index=table.index)
    return pd.concat([table.drop(columns=[c for c in extra.columns if c in table.columns]), extra], axis=1)


# ----------------------------------------------------------------------------- la regla que manda en la app

def checkpoint(before) -> str:
    """Día de la revisión que vale para un partido: el día 1 de su mes (UTC), como «2026-12-01». El veredicto de una
    familia solo cambia ese día y se calcula con lo jugado antes."""
    t = pd.Timestamp(before)
    return (t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")).strftime("%Y-%m-01")


def mixture_sums(sums: pd.DataFrame) -> pd.DataFrame:
    """De la evidencia de `core.mixing.evidence` (sumas por familia, día y partido) a una fila por deporte, familia y
    partido (`MIXTURE_COLUMNS`) con `diff` = error cuadrático de la mezcla − el del mercado, sumado en sus selecciones.
    La mezcla de cada día usa el peso que la app tenía ESE día (`core.mixing.fitted_w` con la evidencia de días
    anteriores): por fila, w²·(modelo − mercado)² − 2·w·(modelo − mercado)·(resultado − mercado). La evidencia antigua
    no guarda el partido: cada día cuenta entonces como un solo grupo."""
    if sums is None or sums.empty:
        return pd.DataFrame(columns=MIXTURE_COLUMNS)
    d = sums.assign(**{c: pd.to_numeric(sums[c], errors="coerce") for c in ("n", "matches", "sxy", "sxx", "se_market")}, day=sums["day"].astype(str))
    d = d.dropna(subset=KEYS + ["n", "sxy", "sxx", "se_market"])
    ident = d["match_id"].astype(object) if "match_id" in d else pd.Series(np.nan, index=d.index, dtype=object)
    d = d.assign(matches=d["matches"].fillna(0), match_id=ident.where(ident.notna(), "día " + d["day"]))
    out = []
    for key, g in d.groupby(KEYS, sort=True):
        days = g.groupby("day", sort=True)[["n", "matches", "sxy", "sxx"]].sum()
        known = days.cumsum().shift(1, fill_value=0.0)                    # lo sabido ANTES de cada día
        w = pd.Series(mixing.fitted_w(known["n"], known["matches"], known["sxy"], known["sxx"]), index=days.index)
        g = g.assign(w=g["day"].map(w))
        g = g.assign(diff=g["w"] ** 2 * g["sxx"] - 2.0 * g["w"] * g["sxy"])
        m = g.groupby("match_id", sort=False).agg(day=("day", "min"), n=("n", "sum"), matches=("matches", "sum"), w=("w", "first"),
                                                  diff=("diff", "sum"), se_market=("se_market", "sum"))
        out.append(m.reset_index().assign(sport=key[0], family=key[1]))
    return pd.concat(out, ignore_index=True)[MIXTURE_COLUMNS] if out else pd.DataFrame(columns=MIXTURE_COLUMNS)


def look_verdict(p, alpha: float = ALPHA, looks: int = LOOKS, sports: int = len(SPORTS)) -> np.ndarray:
    """Qué familias de UN deporte pasan en UNA revisión, dados sus p (NaN = sin prueba: ni pasa ni cuenta): Holm entre
    las examinadas, al nivel `alpha` / (`looks` × `sports`). Sumando deportes y revisiones de un año se gasta `alpha`."""
    return np.nan_to_num(holm(p), nan=np.inf) <= alpha / (looks * sports)


def gate(sums: pd.DataFrame, before, n_boot: int = N_BOOT, seed: int = SEED) -> pd.DataFrame:
    """El veredicto que vale para un partido que empieza en `before`: una fila por deporte y familia (`GATE_COLUMNS`)
    con la evidencia anterior a la revisión de su mes (`checkpoint`). `diff` = Brier de la mezcla − Brier del mercado
    (negativo: la mezcla se equivoca menos), con intervalo del 90 %, error típico y p de un lado por remuestreo de
    partidos enteros. `examined`: llega a 200 selecciones y 30 partidos (y 30 grupos independientes). `p_holm`: Holm
    entre las familias examinadas del MISMO deporte. `proven`: examinada, mezcla estrictamente mejor que el mercado y
    p de Holm ≤ `level` (= ALPHA / LOOKS / deportes)."""
    cut = checkpoint(before)
    known = sums if sums is None or sums.empty else sums[sums["day"].astype(str) < cut]
    out = []
    for key, g in mixture_sums(known).groupby(KEYS, sort=True):
        n, matches, groups = float(g["n"].sum()), int(g["matches"].sum()), len(g)
        if n <= 0:
            continue
        market, diff = float(g["se_market"].sum() / n), float(g["diff"].sum() / n)
        r = dict(zip(KEYS, key), checkpoint=cut, matches=matches, n=int(n), groups=groups, brier_mix=market + diff, brier_market=market,
                 diff=diff, examined=n >= MIN_SELECTIONS and min(matches, groups) >= MIN_MATCHES)
        if r["examined"]:
            draws = resample(g["diff"].to_numpy(float), g["n"].to_numpy(float), n_boot=n_boot, seed=seed)[:, 0]
            (r["low"], r["high"]), r["se"] = interval(draws), _standard_error(draws, groups)
            r["p"] = p_not_better(diff, r["se"], groups)
        out.append(r)
    t = pd.DataFrame(out, columns=GATE_COLUMNS)
    p, sport = t["p"].to_numpy(float), t["sport"].to_numpy()
    adjusted, passes = np.full(len(t), np.nan), np.zeros(len(t), bool)
    for s in SPORTS:
        own = sport == s
        adjusted[own], passes[own] = holm(p[own]), look_verdict(p[own])
    return t.assign(examined=t["examined"].astype(bool), p_holm=adjusted, level=ALPHA / LOOKS / len(SPORTS),
                    proven=passes & (t["diff"].to_numpy(float) < 0))


def proven(sums: pd.DataFrame, before) -> frozenset:
    """{(deporte, familia)} que han pasado la prueba en la revisión que vale para `before`."""
    t = gate(sums, before)
    return frozenset(zip(t.loc[t["proven"], "sport"], t.loc[t["proven"], "family"]))


def rule_text(weights: Optional[dict] = None) -> str:
    """La regla en palabras llanas, para el dossier. Con `weights` (`core.mixing.weights`) dice además qué familias la
    cumplen hoy."""
    text = (f"Qué debe demostrar una familia de mercados para que sus selecciones puedan llevar etiqueta de valor: tener "
            f"{MIN_SELECTIONS} o más selecciones ya liquidadas con cuota, de {MIN_MATCHES} o más partidos distintos, y que en ellas la "
            "mezcla de modelo y mercado se haya equivocado menos que el mercado solo, por más de lo que explica la suerte. Varias "
            "líneas de un mismo partido cuentan como un solo resultado cuando se juzga esa ventaja: lo que la demuestra son partidos, "
            "no líneas. Se comprueba el día 1 de cada mes con lo jugado hasta entonces y el veredicto vale todo el mes. La prueba es más exigente "
            "cuantas más familias se examinan en el deporte, para que en un año entero el riesgo de dar por buena alguna familia que "
            f"no lo es, entre fútbol, NBA y NHL, no pase del {ALPHA * 100:g} %. Sin esa prueba no hay etiqueta de valor ni monto sugerido.")
    if weights is None:
        return text
    ok = sorted(mixing.LABELS.get(f, f) for f, w in weights.items() if w.proven)
    return text + (f" Hoy la cumple: {', '.join(ok)}." if ok else " Hoy no la cumple ninguna familia: ninguna selección puede "
                   "llevar etiqueta de valor.")


# ----------------------------------------------------------------------------- dentro de un dossier

@lru_cache(maxsize=4096)
def expected_max(n: float) -> float:
    """Media del mayor de `n` ruidos independientes de desviación 1: lo que gana el mejor de n mercados por puro azar.
    1 → 0; 10 → 1,54; 100 → 2,51; 1000 → 3,24. Crece muy despacio: errar n por un factor 3 cambia poco."""
    n = max(1.0, float(n))
    x = np.linspace(-10.0, 10.0, 40_001)
    density = n * norm.pdf(x) * np.exp((n - 1.0) * norm.logcdf(x))
    return float(np.sum((x * density)[1:] + (x * density)[:-1]) * (x[1] - x[0]) / 2.0)


def value_noise(odds, w, ci90) -> Optional[float]:
    """Desviación típica del valor (mezcla × cuota − 1) por el ruido del modelo: cuota × w × desviación de la
    probabilidad, que sale de su intervalo del 90 %. None sin cuota, w o intervalo."""
    lo, hi = ci90 if ci90 is not None else (None, None)
    if any(v is None or not np.isfinite(float(v)) for v in (odds, w, lo, hi)):
        return None
    return float(odds) * float(w) * abs(float(hi) - float(lo)) / (2.0 * _Z90)


def adjusted_value(value, odds, w, ci90, n_markets) -> Optional[float]:
    """Valor de una selección elegida entre `n_markets` mercados, menos lo que el mejor de ellos gana por azar
    (`value_noise` × `expected_max`). Nunca es mayor que el valor declarado. None si falta algún dato."""
    noise = value_noise(odds, w, ci90)
    if noise is None or value is None or not np.isfinite(float(value)):
        return None
    return float(value) - noise * expected_max(n_markets)
