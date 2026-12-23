# analysis/confidence.py
"""Tabla larga de mercados, bootstrap para intervalos, niveles de confianza y ranking de señales.

Toda probabilidad en [0, 1]. El valor mostrado es siempre el estimador puntual (variante
`mezcla`); el bootstrap aporta la banda P05–P95 alrededor de él.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from analysis import match_sim as sim
from analysis import models as m
from analysis.parlays import parse_key

WEIGHT_COLUMNS = ["w", "w_counts", "w_goals", "w_xg", "w_sot", "w_shots", "w_corners", "w_fouls", "w_cards"]
PERIOD_LABEL = {"ft": "FT", "ht": "1T", "2h": "2T"}
PERIOD_PREFIX = {"ft": "", "ht": "1T: ", "2h": "2T: "}
RANKED_FAMILIES = {"resultado", "goles", "equipo", "mitades", "tiros", "corners", "faltas", "tarjetas", "handicap"}
HALF_AH_MAX = 1.5  # en 1T/2T solo se publican hándicaps hasta ±1.5 (más allá la probabilidad es degenerada)
COUNT_NOUN = {"sot": "tiros a puerta", "shots": "remates", "corners": "córners", "fouls": "faltas", "cards": "tarjetas"}
COUNT_FAMILY_TO_UI = {"sot": "tiros", "shots": "tiros", "corners": "corners", "fouls": "faltas", "cards": "tarjetas"}
TIER_ALTA = {"n_eff": 8.0, "width": 0.12, "gap": 0.10}
TIER_MEDIA = {"n_eff": 5.0, "width": 0.20}
CAPPED_FAMILIES = ("resultado", "goles", "equipo", "mitades", "handicap")
COMPLEMENT_SIDES = {"over", "under", "yes", "no"}
# Goles de 1T, 2T y descanso/final: el marcador del partido completo repartido entre las dos mitades, gol a gol
# (`match_sim.goal_law`), para que las mitades sumen siempre lo que dice el partido. False = cada mitad en su propia tabla
# (hasta futbol-v9); el remuestreo de la banda usa siempre esas tablas y la banda se traslada al número que se publica.
HALVES_FROM_MATCH = True
# Remates, tiros a puerta y córners de la regresión: el total del partido, «quién tiene más» y todo lo de las mitades se leen de
# las 20.000 vueltas de `match_sim.joint_counts`, donde los dos equipos van ligados como se midió. False = total como Poisson y
# equipos independientes (hasta futbol-v9). Las líneas de un equipo en el partido completo no cambian en ningún caso.
COUNTS_FROM_RUNS = True


@dataclass
class MarketSettings:
    rho: float = -0.10
    adjusted: bool = False
    half_life: float = 6.0
    outlier_mode: str = "atenuar"
    priors: Optional[dict] = None  # {"ft": (h, a), "ht": ..., "2h": ...} (ver league.period_priors)
    lam_factors: tuple = (1.0, 1.0)  # corrección entre ligas sobre λ local/visitante
    mean_factors: Optional[dict] = None  # factor por familia de conteo (p. ej. árbitro: cards, fouls)
    tier_cap: Optional[str] = None  # "Media" limita Alta -> Media en las familias de goles
    count_engine: Optional[object] = None  # count_engine.CountEngine: tiros, tiros a puerta y córners por regresión
    first_half_share: Optional[tuple] = None  # (local, visitante) parte de sus goles en el 1T; None = la típica de la configuración


# ----------------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------------
def _weights_dict(weights: pd.DataFrame, n: int) -> Dict[str, np.ndarray]:
    base = np.asarray(weights["w"], dtype=float) if "w" in weights.columns else np.ones(n)
    counts = np.asarray(weights["w_counts"], dtype=float) if "w_counts" in weights.columns else base
    out = {"w": base, "w_counts": counts}
    for col in WEIGHT_COLUMNS[2:]:
        fallback = counts if col in ("w_sot", "w_shots", "w_corners", "w_fouls", "w_cards") else base
        out[col] = np.asarray(weights[col], dtype=float) if col in weights.columns else fallback
    return out


def kish_n(w) -> float:
    """n efectivo de Kish: (Σw)² / Σw². Mide cuántos partidos 'plenos' aporta una muestra ponderada."""
    wv = np.asarray(w, dtype=float)
    wv = wv[np.isfinite(wv) & (wv > 0)]
    if wv.size == 0:
        return 0.0
    return float(wv.sum() ** 2 / np.sum(wv ** 2))


def count_lines_from_aux(aux: dict) -> Dict[str, Dict[str, Dict[str, list]]]:
    """Líneas del estimador puntual por período y familia, para fijarlas en el bootstrap."""
    out = {}
    for period, fams in (aux.get("counts") or {}).items():
        out[period] = {fam: {"total": d["lines_total"], "home": d["lines_home"], "away": d["lines_away"]} for fam, d in fams.items()}
    return out


def fair_odd(prob: float) -> Optional[float]:
    if prob is None or not math.isfinite(prob) or prob <= 0:
        return None
    return float(min(1.0 / prob, 100.0))


def _row(key: str, family: str, period: str, label: str, prob: float, variant: str) -> dict:
    prob = float(prob)
    return {"market_key": key, "family": family, "period": PERIOD_LABEL.get(period, period), "label": label,
            "prob": prob, "fair_odd": fair_odd(prob), "variant": variant}


def _fmt_line(line: float) -> str:
    return f"{line:g}"


# ----------------------------------------------------------------------------
# Lambdas por variante con pesos por métrica
# ----------------------------------------------------------------------------
def _variants(home_df, away_df, wh: Dict[str, np.ndarray], wa: Dict[str, np.ndarray], period: str, adjusted: bool,
              priors: Optional[Tuple[float, float]] = None) -> Dict[str, dict]:
    goles = m.estimate_lambdas(home_df, away_df, wh["w_goals"], wa["w_goals"], period, "goals", adjusted, priors=priors)
    out = {"goles": goles}
    if period == "ft":
        xg = m.estimate_lambdas(home_df, away_df, wh["w_xg"], wa["w_xg"], period, "xg", adjusted, priors=priors)
        if xg["available"]:
            out["xg"] = xg
    mezcla = dict(goles)
    if "xg" in out:
        mezcla.update({"kind": "mezcla",
                       "lam_home": (goles["lam_home"] + out["xg"]["lam_home"]) / 2.0,
                       "lam_away": (goles["lam_away"] + out["xg"]["lam_away"]) / 2.0})
    out["mezcla"] = mezcla
    return out


def _matrices(lams: Dict[str, dict], rho: float) -> Dict[str, np.ndarray]:
    return {
        "ft": m.dixon_coles_matrix(lams["ft"]["lam_home"], lams["ft"]["lam_away"], rho),
        "ht": m.dixon_coles_matrix(lams["ht"]["lam_home"], lams["ht"]["lam_away"], rho),
        "2h": m.poisson_matrix(lams["2h"]["lam_home"], lams["2h"]["lam_away"]),
    }


# ----------------------------------------------------------------------------
# Filas de mercados
# ----------------------------------------------------------------------------
def _goal_rows(period: str, mk: dict, home: str, away: str, variant: str, ranked_only: bool = False) -> List[dict]:
    p = PERIOD_PREFIX[period]
    fam_res = "resultado" if period == "ft" else "mitades"
    fam_goals = "goles" if period == "ft" else "mitades"
    fam_team = "equipo" if period == "ft" else "mitades"
    rows = [
        _row(f"{period}.1x2.1", fam_res, period, f"{p}Gana {home}", mk["1x2"]["1"], variant),
        _row(f"{period}.1x2.X", fam_res, period, f"{p}Empate", mk["1x2"]["X"], variant),
        _row(f"{period}.1x2.2", fam_res, period, f"{p}Gana {away}", mk["1x2"]["2"], variant),
        _row(f"{period}.dc.1X", fam_res, period, f"{p}{home} o empate", mk["double_chance"]["1X"], variant),
        _row(f"{period}.dc.12", fam_res, period, f"{p}No hay empate", mk["double_chance"]["12"], variant),
        _row(f"{period}.dc.X2", fam_res, period, f"{p}Empate o {away}", mk["double_chance"]["X2"], variant),
        _row(f"{period}.dnb.1", fam_res, period, f"{p}{home} (empate anula)", mk["dnb"]["1"], variant),
        _row(f"{period}.dnb.2", fam_res, period, f"{p}{away} (empate anula)", mk["dnb"]["2"], variant),
        _row(f"{period}.btts.yes", fam_goals, period, f"{p}Ambos marcan: sí", mk["btts"]["yes"], variant),
        _row(f"{period}.btts.no", fam_goals, period, f"{p}Ambos marcan: no", mk["btts"]["no"], variant),
    ]
    for line, d in mk["ou"].items():
        t = _fmt_line(line)
        rows.append(_row(f"{period}.ou.{t}.over", fam_goals, period, f"{p}Más de {t} goles", d["over"], variant))
        rows.append(_row(f"{period}.ou.{t}.under", fam_goals, period, f"{p}Menos de {t} goles", d["under"], variant))
    for side, name, table in (("home_totals", home, mk["home_totals"]), ("away_totals", away, mk["away_totals"])):
        for line, d in table.items():
            t = _fmt_line(line)
            rows.append(_row(f"{period}.{side}.{t}.over", fam_team, period, f"{p}{name} más de {t} goles", d["over"], variant))
            rows.append(_row(f"{period}.{side}.{t}.under", fam_team, period, f"{p}{name} menos de {t} goles", d["under"], variant))
    for line, d in mk["ah"].items():
        whole = line % 1 == 0
        if (ranked_only and whole) or (period != "ft" and abs(line) > HALF_AH_MAX):
            continue
        t = _fmt_line(line)
        for side, name, shown in (("home", home, line), ("away", away, 0.0 - line)):
            r = _row(f"{period}.ah.{t}.{side}", "handicap", period, f"{p}{name} hándicap {shown:+g}", d[side], variant)
            r["push"] = d["push"]
            rows.append(r)
    if ranked_only:
        return rows
    for line, d in mk.get("h3w", {}).items():
        t = _fmt_line(line)
        rows += [
            _row(f"{period}.h3w.{t}.1", "handicap", period, f"{p}{home} gana con hándicap {line:+g} (3 vías)", d["1"], variant),
            _row(f"{period}.h3w.{t}.X", "handicap", period, f"{p}Empate con hándicap {line:+g} (3 vías)", d["X"], variant),
            _row(f"{period}.h3w.{t}.2", "handicap", period, f"{p}{away} gana con hándicap {0.0 - line:+g} (3 vías)", d["2"], variant),
        ]
    rows += [
        _row(f"{period}.clean_sheet.home", fam_team, period, f"{p}{home} sin recibir gol", mk["clean_sheet"]["home"], variant),
        _row(f"{period}.clean_sheet.away", fam_team, period, f"{p}{away} sin recibir gol", mk["clean_sheet"]["away"], variant),
        _row(f"{period}.win_to_nil.home", fam_team, period, f"{p}{home} gana sin recibir gol", mk["win_to_nil"]["home"], variant),
        _row(f"{period}.win_to_nil.away", fam_team, period, f"{p}{away} gana sin recibir gol", mk["win_to_nil"]["away"], variant),
    ]
    return rows


def _count_rows(counts: dict, home: str, away: str, period: str) -> List[dict]:
    rows = []
    p = PERIOD_PREFIX[period]
    suffix = m.PERIOD_SUFFIX[period]
    for family, d in counts.items():
        ui_fam = COUNT_FAMILY_TO_UI[family]
        label = d["label"]
        for scope, name, ou in (("total", None, d["ou_total"]), ("home", home, d["ou_home"]), ("away", away, d["ou_away"])):
            who = f"{label} totales" if name is None else f"{label} de {name}"
            for line, pr in ou.items():
                t = _fmt_line(line)
                base = f"count.{family}_{scope}{suffix}.{t}"
                rows.append(_row(f"{base}.over", ui_fam, period, f"{p}{who} más de {t}", pr["over"], "mezcla"))
                rows.append(_row(f"{base}.under", ui_fam, period, f"{p}{who} menos de {t}", pr["under"], "mezcla"))
        noun = COUNT_NOUN[family]
        most = d["most"]
        base = f"count.{family}_1x2{suffix}"
        rows += [
            _row(f"{base}.1", ui_fam, period, f"{p}Más {noun}: {home}", most["1"], "mezcla"),
            _row(f"{base}.X", ui_fam, period, f"{p}Más {noun}: empate", most["X"], "mezcla"),
            _row(f"{base}.2", ui_fam, period, f"{p}Más {noun}: {away}", most["2"], "mezcla"),
        ]
    return rows


def _empirical_rows(emp_home: dict, emp_away: dict, home: str, away: str) -> List[dict]:
    def avg(key):
        vals = [e.get(key) for e in (emp_home, emp_away) if e.get(key) is not None and np.isfinite(e.get(key))]
        return float(np.mean(vals)) if vals else None

    rows = []
    pairs = [
        ("ft.btts.yes", "goles", "Ambos marcan: sí", avg("btts")),
        ("ft.btts.no", "goles", "Ambos marcan: no", None if avg("btts") is None else 1 - avg("btts")),
        ("ft.ou.1.5.over", "goles", "Más de 1.5 goles", avg("over_1_5")),
        ("ft.ou.1.5.under", "goles", "Menos de 1.5 goles", None if avg("over_1_5") is None else 1 - avg("over_1_5")),
        ("ft.ou.2.5.over", "goles", "Más de 2.5 goles", avg("over_2_5")),
        ("ft.ou.2.5.under", "goles", "Menos de 2.5 goles", None if avg("over_2_5") is None else 1 - avg("over_2_5")),
        ("ft.ou.3.5.over", "goles", "Más de 3.5 goles", avg("over_3_5")),
        ("ft.ou.3.5.under", "goles", "Menos de 3.5 goles", None if avg("over_3_5") is None else 1 - avg("over_3_5")),
        ("ft.home_totals.0.5.over", "equipo", f"{home} más de 0.5 goles", emp_home.get("scored")),
        ("ft.away_totals.0.5.over", "equipo", f"{away} más de 0.5 goles", emp_away.get("scored")),
        ("ft.clean_sheet.home", "equipo", f"{home} sin recibir gol", emp_home.get("clean_sheet")),
        ("ft.clean_sheet.away", "equipo", f"{away} sin recibir gol", emp_away.get("clean_sheet")),
        ("ht.ou.0.5.over", "mitades", "1T: Más de 0.5 goles", avg("over_0_5_ht")),
    ]
    for key, fam, label, prob in pairs:
        if prob is not None and np.isfinite(prob):
            rows.append(_row(key, fam, key.split(".")[0], label, prob, "empirico"))
    return rows


def _htft_rows(j: dict, home: str, away: str) -> List[dict]:
    names = {"1": home, "X": "Empate", "2": away}
    rows = []
    for code, prob in j["ht_ft"].items():
        h, f = code.split("/")
        rows.append(_row(f"htft.ht_ft.{code}", "mitades", "ft", f"Descanso {names[h]} / Final {names[f]}", prob, "mezcla"))
    rows.append(_row("htft.both_halves.home", "mitades", "ft", f"{home} gana ambas mitades", j["home_wins_both_halves"], "mezcla"))
    rows.append(_row("htft.both_halves.away", "mitades", "ft", f"{away} gana ambas mitades", j["away_wins_both_halves"], "mezcla"))
    rows.append(_row("htft.goal_both_halves.yes", "mitades", "ft", "Gol en ambas mitades", j["goal_in_both_halves"], "mezcla"))
    rows.append(_row("htft.goal_both_halves.no", "mitades", "ft", "Sin gol en alguna de las mitades",
                     1.0 - j["goal_in_both_halves"], "mezcla"))
    return rows


# ----------------------------------------------------------------------------
# Cálculo completo
# ----------------------------------------------------------------------------
def compute_all_markets(
    home_df: pd.DataFrame,
    away_df: pd.DataFrame,
    weights_home: pd.DataFrame,
    weights_away: pd.DataFrame,
    settings: MarketSettings,
    *,
    home_name: str,
    away_name: str,
    include_counts: bool = True,
    include_variants: bool = True,
    count_lines: Optional[Dict[str, Dict[str, Dict[str, list]]]] = None,
    only_ranked: bool = False,
    mean_factors: Optional[Dict[str, float]] = None,
    priors: Optional[Dict[str, Tuple[float, float]]] = None,
    lam_factors: Optional[Tuple[float, float]] = None,
) -> Tuple[pd.DataFrame, dict]:
    """Tabla larga de mercados + `aux`.

    `only_ranked` (lo usa el bootstrap): solo variante mezcla y solo filas que `is_ranked` aceptaría; no calcula
    empíricas, HT/FT ni expulsión. `priors[período] = (local, visitante)` sustituye a `models.PRIORS`;
    `lam_factors` multiplica los λ de todas las variantes antes de repartirlos entre las mitades (1T + 2T = FT);
    `mean_factors[familia]` escala las medias de los conteos. Si estos tres argumentos son None se toman de
    `settings` (`priors`, `lam_factors`, `mean_factors`).
    """
    priors = settings.priors if priors is None else priors
    lam_factors = settings.lam_factors if lam_factors is None else lam_factors
    mean_factors = settings.mean_factors if mean_factors is None else mean_factors
    wh = _weights_dict(weights_home, len(home_df))
    wa = _weights_dict(weights_away, len(away_df))
    include_variants = include_variants and not only_ranked

    from_match = m.HALF_SPLIT == "match"
    lambdas: Dict[str, Dict[str, dict]] = {}
    for period in ("ft",) if from_match else ("ft", "ht", "2h"):
        lambdas[period] = _variants(home_df, away_df, wh, wa, period, settings.adjusted, (priors or {}).get(period))
        if tuple(lam_factors) != (1.0, 1.0):
            for lam in lambdas[period].values():
                lam["lam_home"] *= float(lam_factors[0])
                lam["lam_away"] *= float(lam_factors[1])

    if from_match:
        # cada mitad = lo esperado del partido × su parte típica (la misma para los dos equipos, salvo que `settings` traiga otra)
        share_h, share_a = settings.first_half_share or (m.first_half_goal_share(),) * 2
        for period, part_h, part_a in (("ht", share_h, share_a), ("2h", 1.0 - share_h, 1.0 - share_a)):
            lambdas[period] = {variant: {**lambdas["ft"][variant], "period": period,
                                         "lam_home": lambdas["ft"][variant]["lam_home"] * part_h,
                                         "lam_away": lambdas["ft"][variant]["lam_away"] * part_a} for variant in ("goles", "mezcla")}
    else:
        # reparto anterior: cada mitad estimada con sus propios goles y reescalada para que 1T + 2T = FT
        for variant in ("goles", "mezcla"):
            ft, ht, h2 = lambdas["ft"][variant], lambdas["ht"][variant], lambdas["2h"][variant]
            (ht_h, ht_a), (h2_h, h2_a) = m.rescale_halves(
                (ft["lam_home"], ft["lam_away"]), (ht["lam_home"], ht["lam_away"]), (h2["lam_home"], h2["lam_away"])
            )
            if m.HALF_SPLIT == "team":
                share_h = m.first_half_share(home_df, wh["w_goals"], away_df, wa["w_goals"])
                share_a = m.first_half_share(away_df, wa["w_goals"], home_df, wh["w_goals"])
                ht_h, h2_h = ft["lam_home"] * share_h, ft["lam_home"] * (1.0 - share_h)
                ht_a, h2_a = ft["lam_away"] * share_a, ft["lam_away"] * (1.0 - share_a)
            ht["lam_home"], ht["lam_away"], h2["lam_home"], h2["lam_away"] = ht_h, ht_a, h2_h, h2_a

    rows: List[dict] = []
    mats_by_variant: Dict[str, Dict[str, np.ndarray]] = {}
    laws: Dict[str, sim.Runs] = {}
    variants = ["mezcla"] + (["goles"] + (["xg"] if "xg" in lambdas["ft"] else []) if include_variants else [])
    for variant in variants:
        lams = {p: lambdas[p].get(variant, lambdas[p]["goles"]) for p in ("ft", "ht", "2h")}
        mats = _matrices(lams, settings.rho)
        if HALVES_FROM_MATCH and not only_ranked and variant != "xg":
            # las dos mitades salen de la tabla del partido: cada gol cae en el 1T con la parte de su equipo (lo esperado no cambia)
            part = tuple(lams["ht"][k] / lams["ft"][k] if lams["ft"][k] > 0 else m.first_half_goal_share() for k in ("lam_home", "lam_away"))
            laws[variant] = sim.goal_law(mats["ft"], part)
            mats["ht"], mats["2h"] = laws[variant].goal_table("ht"), laws[variant].goal_table("2h")
        mats_by_variant[variant] = mats
        for period in ("ft", "ht", "2h"):
            if variant == "xg" and period != "ft":
                continue
            mk = m.goal_markets_from_matrix(mats[period], period=period)
            rows += _goal_rows(period, mk, home_name, away_name, variant, ranked_only=only_ranked)

    emp_home = m.empirical_rates(home_df, wh["w_goals"]) if include_variants else {}
    emp_away = m.empirical_rates(away_df, wa["w_goals"]) if include_variants else {}
    if include_variants:
        rows += _empirical_rows(emp_home, emp_away, home_name, away_name)

    counts: Dict[str, dict] = {"ft": {}, "ht": {}, "2h": {}}
    runs = None
    if include_counts:
        keys = ("sot", "shots", "corners", "fouls", "cards")
        wh_counts = {**{k: wh[f"w_{k}"] for k in keys}, "w_counts": wh["w_counts"]}
        wa_counts = {**{k: wa[f"w_{k}"] for k in keys}, "w_counts": wa["w_counts"]}
        fixed = count_lines or {}
        for period in ("ft", "ht", "2h"):
            counts[period] = m.count_markets(home_df, away_df, wh_counts, wa_counts, period,
                                             lines_override=fixed.get(period), mean_factors=mean_factors,
                                             engine=settings.count_engine)
        if COUNTS_FROM_RUNS and not only_ranked:
            full, first = lambdas["ft"]["mezcla"], lambdas["ht"]["mezcla"]
            part = tuple(first[k] / full[k] if full[k] > 0 else m.first_half_goal_share() for k in ("lam_home", "lam_away"))
            runs = sim.joint_counts(counts, mats_by_variant["mezcla"]["ft"], part)
        for period in ("ft", "ht", "2h"):
            rows += _count_rows(counts[period], home_name, away_name, period)

    ht_ft, red = None, None
    if not only_ranked:
        ht_ft = (laws["mezcla"].ht_ft() if "mezcla" in laws
                 else m.ht_ft_joint(mats_by_variant["mezcla"]["ht"], mats_by_variant["mezcla"]["2h"]))
        rows += _htft_rows(ht_ft, home_name, away_name)
        red = m.red_card_probability(home_df, away_df, wh["w_cards"], wa["w_cards"])
        rows.append(_row("count.red_card.yes", "tarjetas", "ft", "Habrá expulsión", red, "mezcla"))
        rows.append(_row("count.red_card.no", "tarjetas", "ft", "No habrá expulsión", 1.0 - red, "mezcla"))

    df = pd.DataFrame(rows, columns=["market_key", "family", "period", "label", "prob", "fair_odd", "variant", "push"])
    aux = {
        "lambdas": lambdas,
        "mats": mats_by_variant["mezcla"],
        "mats_by_variant": mats_by_variant,
        "counts": counts,
        "ht_ft": ht_ft,
        "halves": "partido" if laws else "tablas",     # de dónde salieron las filas de 1T, 2T y descanso/final
        "runs": runs,                                  # las vueltas de la simulación conjunta (None si no se leyó nada de ellas)
        "red_card": red,
        "empirical": {"home": emp_home, "away": emp_away},
    }
    return df, aux


# ----------------------------------------------------------------------------
# Qué entra al ranking
# ----------------------------------------------------------------------------
def is_ranked(market_key: str, aux: Optional[dict] = None) -> bool:
    k = parse_key(market_key)
    period, fam, line = k["period"], k["family"], k["line"]
    if period in ("ft", "ht", "2h"):
        if fam in ("1x2", "dc", "dnb", "btts", "ou", "home_totals", "away_totals"):
            return True
        if fam == "ah":
            if line is None or line % 1 == 0:
                return False
            # decisión deliberada: en 1T/2T no se ofrecen hándicaps más allá de ±HALF_AH_MAX (ver _goal_rows)
            return period == "ft" or abs(line) <= HALF_AH_MAX
        return False  # h3w, clean_sheet, win_to_nil
    if period == "count":
        return fam != "red_card"
    return False


# ----------------------------------------------------------------------------
# Bootstrap
# ----------------------------------------------------------------------------
def bootstrap_markets(
    home_df: pd.DataFrame, away_df: pd.DataFrame, weights_home: pd.DataFrame, weights_away: pd.DataFrame,
    settings: MarketSettings, B: int = 400, seed: int = 42, **names,
) -> pd.DataFrame:
    """Remuestreo uniforme con reemplazo (los pesos viajan con la fila). Devuelve market_key, p05, p95, n_samples y
    `point`: el número que dan las fórmulas del remuestreo con la muestra completa (el centro de esa banda).

    Las líneas de los mercados de conteo se fijan con el estimador puntual sobre la muestra completa, así cada
    remuestreo evalúa exactamente las mismas líneas y cada clave recibe B muestras. El motor de conteos no se vuelve a
    ajustar en cada vuelta: `CountEngine.draw` da lo que saldría con otro sorteo de partidos, con su propio generador
    para que los intervalos de las demás familias no cambien. Los goles de 1T y 2T salen del partido completo por una parte
    fija: cada vuelta mueve la parte de cada equipo (`models.draw_first_half_shares`, también con su generador), para que
    su banda lleve lo que no se sabe de ese reparto.
    """
    home_name, away_name = names.get("home_name", "Local"), names.get("away_name", "Visitante")
    home_df, away_df = m.add_card_points(home_df), m.add_card_points(away_df)  # una vez, no en cada remuestreo
    n_h, n_a = len(home_df), len(away_df)
    if n_h == 0 or n_a == 0 or B <= 0:
        return pd.DataFrame(columns=["market_key", "p05", "p95", "n_samples", "point"])
    rng, engine, engine_rng = np.random.default_rng(seed), settings.count_engine, np.random.default_rng([seed, 1])
    share_rng = np.random.default_rng([seed, 2])
    home_df, away_df = home_df.reset_index(drop=True), away_df.reset_index(drop=True)
    weights_home, weights_away = weights_home.reset_index(drop=True), weights_away.reset_index(drop=True)
    point, point_aux = compute_all_markets(home_df, away_df, weights_home, weights_away, settings,
                                           home_name=home_name, away_name=away_name, only_ranked=True)
    point = dict(zip(point["market_key"], point["prob"]))
    fixed_lines = count_lines_from_aux(point_aux)
    samples: Dict[str, List[float]] = {}
    for _ in range(int(B)):
        ih = rng.integers(0, n_h, n_h)
        ia = rng.integers(0, n_a, n_a)
        drawn = replace(settings, count_engine=engine.draw(engine_rng)) if engine is not None else settings
        drawn = replace(drawn, first_half_share=m.draw_first_half_shares(share_rng, settings.first_half_share))
        df, _aux = compute_all_markets(
            home_df.iloc[ih], away_df.iloc[ia], weights_home.iloc[ih], weights_away.iloc[ia], drawn,
            home_name=home_name, away_name=away_name, only_ranked=True, count_lines=fixed_lines,
        )
        for key, prob in zip(df["market_key"], df["prob"]):  # only_ranked ya devuelve solo mezcla rankeada
            samples.setdefault(key, []).append(prob)
    rows = [{"market_key": k, "p05": float(np.percentile(v, 5)), "p95": float(np.percentile(v, 95)), "n_samples": len(v),
             "point": point.get(k, float("nan"))} for k, v in samples.items()]
    return pd.DataFrame(rows, columns=["market_key", "p05", "p95", "n_samples", "point"])


# ----------------------------------------------------------------------------
# Niveles y ranking
# ----------------------------------------------------------------------------
def confidence_tier(n_eff_min: float, width: float, agreement_gap: float) -> str:
    if n_eff_min >= TIER_ALTA["n_eff"] and width <= TIER_ALTA["width"] and agreement_gap <= TIER_ALTA["gap"]:
        return "Alta"
    if n_eff_min >= TIER_MEDIA["n_eff"] and width <= TIER_MEDIA["width"]:
        return "Media"
    return "Baja"


def attach_confidence(markets: pd.DataFrame, boot: pd.DataFrame, n_eff_home: float, n_eff_away: float,
                      tier_cap: Optional[str] = None, capped_families=CAPPED_FAMILIES) -> pd.DataFrame:
    """Filas mezcla con p05/p95 (banda que incluye al puntual), ancho, acuerdo entre variantes, n_eff y nivel.

    `n_eff_*` es el n efectivo de Kish de cada equipo (ver `kish_n`): con pesos de recencia la suma simple de pesos
    nunca alcanza 8 y el nivel Alta sería inalcanzable. Con `tier_cap="Media"` las familias en `capped_families`
    bajan de Alta a Media (p. ej. equipos de ligas distintas con corrección aplicada).
    """
    mez = markets[markets["variant"] == "mezcla"].copy()
    others = markets[markets["variant"] != "mezcla"]
    gap = {}
    if not others.empty:
        merged = others.merge(mez[["market_key", "prob"]].rename(columns={"prob": "prob_mezcla"}), on="market_key", how="inner")
        merged["gap"] = (merged["prob"] - merged["prob_mezcla"]).abs()
        gap = merged.groupby("market_key")["gap"].max().to_dict()
    mez["agreement_gap"] = mez["market_key"].map(gap).fillna(0.0)

    if boot is not None and not boot.empty:
        mez = mez.merge(boot[["market_key", "p05", "p95"] + (["point"] if "point" in boot.columns else [])], on="market_key", how="left")
        if "point" in mez.columns:
            # la banda se midió alrededor de `point`; se publica con el mismo ancho alrededor del número de la fila (goles por mitad)
            moved = (mez["prob"] - mez.pop("point")).fillna(0.0)
            mez["p05"], mez["p95"] = (mez["p05"] + moved).clip(0.0, 1.0), (mez["p95"] + moved).clip(0.0, 1.0)
    else:
        mez["p05"] = np.nan
        mez["p95"] = np.nan
    mez["ranked"] = mez["market_key"].map(is_ranked)
    has_band = mez["p05"].notna()
    mez.loc[has_band, "p05"] = np.minimum(mez.loc[has_band, "p05"], mez.loc[has_band, "prob"])
    mez.loc[has_band, "p95"] = np.maximum(mez.loc[has_band, "p95"], mez.loc[has_band, "prob"])
    mez["width"] = mez["p95"] - mez["p05"]
    mez["n_eff_min"] = float(min(n_eff_home, n_eff_away))
    mez["tier"] = [
        confidence_tier(n, w, g) if np.isfinite(w) else "Baja"
        for n, w, g in zip(mez["n_eff_min"], mez["width"].fillna(np.inf), mez["agreement_gap"])
    ]
    if tier_cap == "Media":
        capped = (mez["tier"] == "Alta") & mez["family"].isin(capped_families)
        mez.loc[capped, "tier"] = "Media"
    return mez.reset_index(drop=True)


def _base_key(market_key: str) -> str:
    k = parse_key(market_key)
    if k["family"] in ("1x2", "dc", "dnb") or k["family"].endswith("_1x2") or "_1x2_" in k["family"]:
        return f"{k['period']}.{k['family']}"
    if k["family"] == "ah":  # local y visitante de la misma línea son lados opuestos del mismo mercado
        return f"{k['period']}.ah.{_fmt_line(k['line'])}"
    if k["side"] in COMPLEMENT_SIDES:
        line = f".{_fmt_line(k['line'])}" if k["line"] is not None else ""
        return f"{k['period']}.{k['family']}{line}"
    return market_key


def _group_key(market_key: str) -> str:
    """Grupo de diversidad: clave sin línea ni lado (p. ej. `ft.ou`, `count.corners_total_ht`)."""
    k = parse_key(market_key)
    return f"{k['period']}.{k['family']}"


SIGNAL_WINDOW = (0.55, 0.85)
SIGNAL_MAX_PER_FAMILY = 3


def rank_signals(markets: pd.DataFrame, lower: float = SIGNAL_WINDOW[0], upper: float = SIGNAL_WINDOW[1], top: int = 15,
                 max_per_group: int = 1, max_per_family: Optional[int] = SIGNAL_MAX_PER_FAMILY) -> pd.DataFrame:
    """Un lado por mercado, ventana de utilidad (55-85%), orden por P05 descendente, a lo sumo `max_per_group` filas por
    grupo (mercado sin línea) y `max_per_family` por familia. Por encima de 85% la cuota no paga (1.05-1.15) y el
    ranking por P05 solo premiaría los extremos de cada escalera."""
    cols = list(markets.columns)
    if markets.empty or "ranked" not in markets.columns:
        return pd.DataFrame(columns=cols)
    df = markets[(markets["ranked"]) & (markets["variant"] == "mezcla")].copy()
    df["_base"] = df["market_key"].map(_base_key)
    df = df.sort_values("prob", ascending=False).drop_duplicates("_base", keep="first")
    df = df[(df["prob"] >= lower) & (df["prob"] <= upper)]
    sort_col = "p05" if "p05" in df.columns and df["p05"].notna().any() else "prob"
    df = df.sort_values(sort_col, ascending=False, na_position="last", kind="stable")
    if max_per_group and max_per_group > 0:
        df = df[df["market_key"].map(_group_key).groupby(df["market_key"].map(_group_key)).cumcount() < int(max_per_group)]
    if max_per_family and max_per_family > 0 and "family" in df.columns:
        df = df[df.groupby("family").cumcount() < int(max_per_family)]
    df = df.head(int(top))
    return df.drop(columns=["_base"]).reset_index(drop=True)
