"""Paso 2: comparación de modelos con los partidos de la temporada actual (sin pretemporada, sin temporada anterior).

Candidatos:
- liga: media de la liga + ventaja local (referencia básica).
- simple: método simple. Por equipo, residuo de goles/puntos a favor y en contra frente a la media de la liga (según
  sea local o visitante), ponderado por recencia (vida media en PARTIDOS) y contraído hacia la liga:
      estimado = (n × promedio del equipo + k × promedio de la liga) / (n + k)      (n = n efectivo de Kish)
  Esperado local = liga_local + ataque_local + defensa_visitante; visitante igual. Distribución: normal en el margen
  reglamentario (baloncesto) o Poisson por equipo (hockey). Empate reglamentario: se reparte con la tasa de la liga
  de victorias locales en prórroga, contraída hacia 50 %.
- modelo (solo NBA): el modelo construido en la Fase 2A-1.

Cada partido se predice solo con partidos que empezaron antes del primero de su día. Vida media y k (y los
parámetros del modelo construido) se eligen en el primer tramo (validación); las cifras que cuentan son del segundo
tramo (prueba). Regla: se queda el simple salvo que otro sea mejor con el intervalo del 95 % de la diferencia por
debajo de 0.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
from scipy.stats import norm, poisson

MAX_GOALS = 15
BINS_FAV = 0.70


def shrink(mean: float, n: float, k: float) -> float:
    """(n × promedio del equipo + k × promedio de la liga) / (n + k), con residuos (liga = 0)."""
    return 0.0 if n + k <= 0 else n * mean / (n + k)


def recency_weights(n: int, half_life: float) -> np.ndarray:
    """Peso 1 al último partido y la mitad cada `half_life` partidos hacia atrás."""
    age = np.arange(n - 1, -1, -1, dtype=float)
    return 0.5 ** (age / float(half_life))


def season_games(cfg, tg: pd.DataFrame) -> pd.DataFrame:
    """Un partido por fila (local) de la temporada actual, aptos para el modelo (sin pretemporada), terminados."""
    c = cfg.raw["compare"]
    hf, af = c["score_final"]
    hr, ar = c["score_reg"]
    t = tg[tg["in_model"].astype(float) == 1].copy()
    if "season_num" in t.columns and t["season_num"].notna().any():
        t = t[t["season_num"] == t["season_num"].max()]
    away = t[t["is_home"].astype(float) == 0]
    t = t[t["is_home"].astype(float) == 1]
    t = t.dropna(subset=[hf, af, hr, ar])
    g = pd.DataFrame({"game_id": t["game_id"].astype(int), "start_utc": pd.to_datetime(t["start_utc"]),
                      "home_id": t["team_id"].astype(int), "away_id": t["opp_id"].astype(int),
                      "hf": t[hf].astype(float), "af": t[af].astype(float),
                      "hr": t[hr].astype(float), "ar": t[ar].astype(float)})
    for col, short in (("b2b", "b2b"), ("starting_goalie_id", "goalie")):     # opcionales (descanso, portero)
        if col in t.columns:
            g[f"{short}_h"] = t[col].to_numpy()
            g = g.merge(away[["game_id", col]].rename(columns={col: f"{short}_a"}), on="game_id", how="left")
    g["day"] = (g["start_utc"] - pd.Timedelta(hours=5)).dt.date
    return _fill_b2b(g.sort_values("start_utc").reset_index(drop=True))


def _fill_b2b(g: pd.DataFrame) -> pd.DataFrame:
    """Descanso que falta (los partidos de la actualización diaria no lo traen): sale de los partidos guardados del
    equipo. Lo que ya se conoce no se cambia. Vale porque no se exporta si la muestra no cuadra con el récord."""
    if "b2b_h" not in g.columns:
        return g
    last: Dict[int, object] = {}
    cols = {"b2b_h": [], "b2b_a": []}
    for r in g.itertuples(index=False):
        for col, team in (("b2b_h", r.home_id), ("b2b_a", r.away_id)):
            known, prev = getattr(r, col), last.get(team)
            cols[col].append(float(prev is not None and (r.day - prev).days == 1) if pd.isna(known) else float(known))
            last[team] = r.day
    return g.assign(**cols)


def _team_strength(train: pd.DataFrame, lh: float, la: float, half_life: float, k: float) -> Dict[int, tuple]:
    """Por equipo: (ataque, defensa, n partidos) contraídos hacia la liga."""
    rows = pd.concat([
        pd.DataFrame({"team": train["home_id"], "t": train["start_utc"], "f": train["hr"] - lh, "a": train["ar"] - la}),
        pd.DataFrame({"team": train["away_id"], "t": train["start_utc"], "f": train["ar"] - la, "a": train["hr"] - lh}),
    ]).sort_values("t")
    out = {}
    for team, d in rows.groupby("team", sort=False):
        w = recency_weights(len(d), half_life)
        n_eff = w.sum() ** 2 / (w ** 2).sum()
        out[int(team)] = (shrink(float(np.average(d["f"], weights=w)), n_eff, k),
                          shrink(float(np.average(d["a"], weights=w)), n_eff, k), len(d))
    return out


def poisson_grid(lh: float, la: float, tie_ratio: float = 1.0) -> np.ndarray:
    """Marcadores a 60 minutos: Poisson independiente; `tie_ratio` escala los empates (corrección aprendida de los
    partidos anteriores) y reparte el resto en proporción, sin cambiar la relación local/visitante."""
    x = np.arange(MAX_GOALS + 1)
    m = np.outer(poisson.pmf(x, max(lh, 0.05)), poisson.pmf(x, max(la, 0.05)))
    m = m / m.sum()
    if tie_ratio != 1.0:
        t = float(np.trace(m))
        new = min(t * tie_ratio, 0.6)
        diag = np.eye(len(x), dtype=bool)
        m = np.where(diag, m * new / t, m * (1 - new) / (1 - t))
    return m


def _poisson_probs(lh: float, la: float, tie_ratio: float = 1.0):
    m = poisson_grid(lh, la, tie_ratio)
    return float(np.tril(m, -1).sum()), float(np.trace(m))


def calibration_bins(p, y, bins=(0.0, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0001)) -> pd.DataFrame:
    """Calibración por tramos: probabilidad esperada media, frecuencia observada y n (tramos vacíos fuera)."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    labels = [f"{int(a * 100)}–{int(min(b, 1) * 100)} %" for a, b in zip(bins, bins[1:])]
    cats = pd.cut(p, list(bins), right=False, labels=labels)
    t = (pd.DataFrame({"tramo": cats, "p": p, "y": y}).groupby("tramo", observed=True)
         .agg(n=("p", "size"), esperado=("p", "mean"), observado=("y", "mean")).reset_index())
    t["tramo"] = t["tramo"].astype(str)
    return t[t["n"] > 0].reset_index(drop=True)


def _rest_effects(train: pd.DataFrame, lh: float, la: float, kb: float) -> tuple:
    """Efecto del back-to-back en goles a favor y en contra (residuo frente a la liga), contraído con `kb` partidos."""
    if "b2b_h" not in train.columns:
        return 0.0, 0.0
    rows = pd.concat([
        pd.DataFrame({"b": train["b2b_h"], "f": train["hr"] - lh, "a": train["ar"] - la}),
        pd.DataFrame({"b": train["b2b_a"], "f": train["ar"] - la, "a": train["hr"] - lh})]).dropna()
    on, off = rows[rows["b"] == 1], rows[rows["b"] == 0]
    if on.empty or off.empty:
        return 0.0, 0.0
    w = len(on) / (len(on) + kb)
    return w * float(on["f"].mean() - off["f"].mean()), w * float(on["a"].mean() - off["a"].mean())


def _goalie_factors(pg: Optional[pd.DataFrame], before, k_shots: float) -> Dict[int, float]:
    """Por portero: (1 − % de paradas contraído) / (1 − % de la liga), con lo jugado antes de `before`."""
    if pg is None or pg.empty:
        return {}
    g = pg[(pd.to_datetime(pg["start_utc"]) < before) & (pd.to_numeric(pg["is_goalie"], errors="coerce") == 1)]
    g = g.dropna(subset=["saves", "shots_against"])
    shots = float(g["shots_against"].sum())
    if shots <= 0:
        return {}
    lg = float(g["saves"].sum()) / shots
    by = g.groupby("player_id")[["saves", "shots_against"]].sum()
    sv = (by["saves"] + k_shots * lg) / (by["shots_against"] + k_shots)
    return ((1 - sv) / (1 - lg)).to_dict()


def walk_simple(cfg, tg: pd.DataFrame, half_life: float, k: float, features: tuple = (),
                pg: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Predicción del método simple y de la liga para cada partido con `min_prior_games` previos por equipo.
    `features` (hockey): "tie" corrige los empates a 60 min con lo observado antes; "b2b" descanso; "goalie" portero."""
    c = cfg.raw["compare"]
    games = season_games(cfg, tg)
    on_final = c["evaluate_totals_on"] == "final"
    min_prior, g0 = int(c["min_prior_games"]), float(c["ot_home_prior_games"])
    prior_sd, prior_n = float(c["prior_sd_margin"]), float(c["prior_sd_games"])
    resid: List[float] = []
    tie_obs, tie_pred = 0.0, 0.0
    tie_prior = float(c.get("tie_prior", 10.0))
    out: List[dict] = []
    for day, block in games.groupby("day", sort=True):
        train = games[games["start_utc"] < block["start_utc"].min()]
        if train.empty:
            continue
        lh, la = float(train["hr"].mean()), float(train["ar"].mean())
        strength = _team_strength(train, lh, la, half_life, k)
        ties = train[train["hr"] == train["ar"]]
        q = (float((ties["hf"] > ties["af"]).sum()) + g0 * 0.5) / (len(ties) + g0)
        ot_pts = float(((ties["hf"] + ties["af"]) - (ties["hr"] + ties["ar"])).mean()) if len(ties) else 0.0
        ev_t = (train["hf"] + train["af"]) if on_final else (train["hr"] + train["ar"])
        ev_m = (train["hf"] - train["af"]) if on_final else (train["hr"] - train["ar"])
        day_resid = []
        ratio = (tie_obs + tie_prior) / (tie_pred + tie_prior) if "tie" in features else 1.0
        eff_f, eff_a = _rest_effects(train, lh, la, float(c.get("rest_k", 30.0))) if "b2b" in features else (0.0, 0.0)
        gf = _goalie_factors(pg, block["start_utc"].min(), float(c.get("goalie_k_shots", 600.0))) \
            if "goalie" in features else {}
        day_ties = []
        for g in block.itertuples(index=False):
            sh, sa = strength.get(g.home_id), strength.get(g.away_id)
            if sh is None or sa is None or sh[2] < min_prior or sa[2] < min_prior:
                continue
            mu_h, mu_a = lh + sh[0] + sa[1], la + sa[0] + sh[1]
            if eff_f or eff_a:
                bh, ba = getattr(g, "b2b_h", 0.0), getattr(g, "b2b_a", 0.0)
                mu_h += eff_f * bh + eff_a * ba
                mu_a += eff_f * ba + eff_a * bh
            if gf:
                mu_a *= gf.get(getattr(g, "goalie_h", None), 1.0)
                mu_h *= gf.get(getattr(g, "goalie_a", None), 1.0)
            if c["distribution"] == "poisson":
                mu_h, mu_a = max(mu_h, 0.1), max(mu_a, 0.1)
                p_reg, p_tie = _poisson_probs(mu_h, mu_a, ratio)
                base_tie = p_tie if ratio == 1.0 else _poisson_probs(mu_h, mu_a)[1]
                day_ties.append((base_tie, float(g.hr == g.ar)))       # se acumula la predicción SIN corregir
            else:
                sd = math.sqrt((sum(r * r for r in resid) + prior_n * prior_sd ** 2) / (len(resid) + prior_n))
                d = mu_h - mu_a
                p_reg = float(1 - norm.cdf((0.5 - d) / sd))
                p_tie = float(norm.cdf((0.5 - d) / sd) - norm.cdf((-0.5 - d) / sd))
            exp_total = mu_h + mu_a + (p_tie * ot_pts if on_final else 0.0)
            total = (g.hf + g.af) if on_final else (g.hr + g.ar)
            margin = (g.hf - g.af) if on_final else (g.hr - g.ar)
            out.append(dict(game_id=int(g.game_id), start_utc=g.start_utc, home_id=g.home_id, away_id=g.away_id,
                            tie_ratio=ratio, p_tie_base=(base_tie if c["distribution"] == "poisson" else p_tie),
                            n_home=sh[2], n_away=sa[2], p_home=p_reg + p_tie * q, p_tie_reg=p_tie,
                            exp_total=exp_total, exp_margin=mu_h - mu_a, y=float(g.hf > g.af), total=total,
                            margin=margin, liga_p=float((train["hf"] > train["af"]).mean()),
                            liga_total=float(ev_t.mean()), liga_margin=float(ev_m.mean())))
            day_resid.append((g.hr - g.ar) - (mu_h - mu_a))
        resid.extend(day_resid)                       # residuos de este día solo cuentan desde el día siguiente
        tie_pred += sum(p for p, _ in day_ties)       # cociente observado / previsto sin corregir
        tie_obs += sum(o for _, o in day_ties)
    return pd.DataFrame(out)


# ----------------------------------------------------------------------------- métricas y decisión

def _logloss(p, y):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def _boot_ci(values: np.ndarray, n_boot: int, seed: int = 7) -> tuple:
    values = np.asarray(values, float)
    if len(values) == 0:
        return (float("nan"), float("nan"))
    idx = np.random.default_rng(seed).integers(0, len(values), size=(n_boot, len(values)))
    means = values[idx].mean(axis=1)
    return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def decide(losses: Dict[str, np.ndarray], order: List[str], n_boot: int = 2000) -> dict:
    """Se queda `order[0]` salvo que otro tenga menor pérdida con el IC 95 % de la diferencia por debajo de 0."""
    keep = order[0]
    diffs = {}
    for cand in order[1:]:
        d = np.asarray(losses[cand], float) - np.asarray(losses[order[0]], float)
        diffs[cand] = {"mean": float(d.mean()), "ci": _boot_ci(d, n_boot)}
    for cand in order[1:]:
        d = np.asarray(losses[cand], float) - np.asarray(losses[keep], float)
        if keep != cand and d.mean() < 0 and _boot_ci(d, n_boot)[1] < 0:
            keep = cand
    return {"keep": keep, "diffs": diffs, "means": {c: float(np.mean(v)) for c, v in losses.items()}}


def evaluate(df: pd.DataFrame, cands: List[str], n_boot: int) -> dict:
    y = df["y"].to_numpy(float)
    res = {"n": int(len(df)), "winner": {}, "total": {}, "margin": {}}
    losses = {"winner": {}, "total": {}, "margin": {}}
    for cnd in cands:
        p = df[f"{cnd}_p"].to_numpy(float)
        ll = _logloss(p, y)
        fav_p = np.maximum(p, 1 - p)
        fav_won = np.where(p >= 0.5, y, 1 - y)
        sel = fav_p >= BINS_FAV
        res["winner"][cnd] = {"brier": float(((p - y) ** 2).mean()), "logloss": float(ll.mean()),
                              "fav70_n": int(sel.sum()),
                              "fav70_prob": float(fav_p[sel].mean()) if sel.any() else float("nan"),
                              "fav70_hit": float(fav_won[sel].mean()) if sel.any() else float("nan"),
                              "fav70_ci": _boot_ci(fav_won[sel], n_boot) if sel.any() else (float("nan"),) * 2}
        losses["winner"][cnd] = ll
        for m in ("total", "margin"):
            err = np.abs(df[f"{cnd}_{m}"].to_numpy(float) - df[m].to_numpy(float))
            res[m][cnd] = {"mae": float(err.mean())}
            losses[m][cnd] = err
    order = [c for c in ("simple", "liga", "modelo") if c in cands]
    res_dec = {m: decide(losses[m], order, n_boot) for m in ("winner", "total", "margin")}
    return {**res, "decision": res_dec}


# ----------------------------------------------------------------------------- orquestación

def choose_simple(cfg, tg: pd.DataFrame):
    """Elige vida media (partidos) y k por log loss del ganador en validación. Devuelve (mejor, tabla, corte, walks)."""
    c = cfg.raw["compare"]
    rows, cut, walks = [], None, {}
    for hl in c["half_life_games"]:
        for k in c["k"]:
            wf = walk_simple(cfg, tg, float(hl), float(k), features=tuple(c.get("features", [])))
            if wf.empty:
                continue
            if cut is None:
                cut = wf["start_utc"].iloc[int(len(wf) * float(c["validation_share"]))]
            val = wf[wf["start_utc"] < cut]
            walks[(float(hl), float(k))] = wf
            rows.append(dict(half_life=float(hl), k=float(k), logloss=float(_logloss(val["p_home"], val["y"]).mean()),
                             n=len(val)))
    table = pd.DataFrame(rows).sort_values(["logloss", "k"], ascending=[True, False]).reset_index(drop=True)
    best = table.iloc[0][["half_life", "k"]].to_dict()
    return best, table, cut, walks


def _built_model(cfg, tg: pd.DataFrame, cut) -> tuple:
    """Modelo NBA construido: parámetros elegidos en validación (antes de `cut`), luego predicción con simulación."""
    from sports.basketball.backtest import walk_forward

    mc = cfg.raw["model"]
    season = tg[tg["season_num"] == tg.loc[tg["in_model"].astype(float) == 1, "season_num"].max()] \
        if "season_num" in tg.columns else tg
    rows = []
    for hl in mc["half_life_days"]:
        for rg in mc["ridge"]:
            wf = walk_forward(season, float(hl), float(rg), int(mc["min_prior_games"]), n_sims=0, seed=0)
            val = wf[wf["start_utc"] < cut]
            rows.append(dict(half_life=float(hl), ridge=float(rg), loglik=float(val["loglik"].mean())))
    table = pd.DataFrame(rows).sort_values("loglik", ascending=False).reset_index(drop=True)
    best = table.iloc[0].to_dict()
    wf = walk_forward(season, best["half_life"], best["ridge"], int(mc["min_prior_games"]),
                      int(mc["backtest_simulations"]), int(mc["seed"]))
    out = pd.DataFrame({"game_id": wf["game_id"].astype(int), "modelo_p": wf["p_home"],
                        "modelo_total": wf["exp_home"] + wf["exp_away"], "modelo_margin": wf["exp_home"] - wf["exp_away"]})
    return out, best, table


def run_compare(cfg, tg: pd.DataFrame, include_built: Optional[bool] = None) -> tuple:
    """(informe markdown, resultados). `include_built` por defecto: solo NBA."""
    c = cfg.raw["compare"]
    n_boot = int(c.get("bootstrap", 2000))
    best, table, cut, walks = choose_simple(cfg, tg)
    wf = walks[(best["half_life"], best["k"])].rename(columns={"p_home": "simple_p", "exp_total": "simple_total",
                                                                "exp_margin": "simple_margin"})
    cands = ["liga", "simple"]
    built_best, built_table = None, None
    if include_built if include_built is not None else cfg.key == "nba":
        built, built_best, built_table = _built_model(cfg, tg, cut)
        wf = wf.merge(built, on="game_id", how="inner")
        cands.append("modelo")
    test = wf[wf["start_utc"] >= cut].reset_index(drop=True)
    res = {"test": evaluate(test, cands, n_boot), "best": best, "table": table, "cut": cut,
           "built_best": built_best, "built_table": built_table, "n_games": int(len(season_games(cfg, tg))),
           "n_predicted": int(len(wf))}
    res["decision"] = res["test"]["decision"]
    return report_markdown(cfg, res), res


NAMES = {"liga": "Liga + ventaja local", "simple": "Método simple", "modelo": "Modelo construido (2A-1)"}


def _ci(ci, fmt="{:+.4f}") -> str:
    return "[" + fmt.format(ci[0]) + ", " + fmt.format(ci[1]) + "]"


def report_markdown(cfg, res: dict) -> str:
    c = cfg.raw["compare"]
    t = res["test"]
    on_final = c["evaluate_totals_on"] == "final"
    scope = "incluye prórroga" if on_final else "60 minutos, sin prórroga ni penaltis"
    unit = "puntos" if c["distribution"] == "normal" else "goles"
    cands = list(t["winner"])
    b = res["best"]
    L = [f"## {cfg.label}", "",
         f"Partidos de temporada regular de la temporada actual: {res['n_games']}. Con predicción de todos los "
         f"candidatos: {res['n_predicted']}. Prueba (desde {pd.Timestamp(res['cut']).strftime('%d/%m/%Y')}): n = {t['n']}.",
         "", f"Método simple elegido en validación: vida media {b['half_life']:g} partidos, k = {b['k']:g} "
         "(k sin validar fuera de esta muestra).", "",
         "| Vida media (partidos) | k | Log loss validación | n |", "|---|---|---|---|"]
    L += [f"| {r.half_life:g} | {r.k:g} | {r.logloss:.4f} | {r.n} |" for r in res["table"].itertuples()]
    if res.get("built_best"):
        bb = res["built_best"]
        L += ["", f"Modelo construido elegido en validación: vida media {bb['half_life']:g} días, ridge {bb['ridge']:g}."]
    L += ["", f"### Ganador (con prórroga{' y penaltis' if not on_final else ''}) · n = {t['n']}", "",
          "| | Brier | Log loss | Favoritos ≥70 %: n · prob. media · acierto (IC 95 %) |", "|---|---|---|---|"]
    for cnd in cands:
        w = t["winner"][cnd]
        fav = (f"{w['fav70_n']} · {w['fav70_prob']:.1%} · {w['fav70_hit']:.1%} ({w['fav70_ci'][0]:.0%}–{w['fav70_ci'][1]:.0%})"
               if w["fav70_n"] else "0")
        L.append(f"| {NAMES[cnd]} | {w['brier']:.4f} | {w['logloss']:.4f} | {fav} |")
    L += ["", f"### Total y margen ({scope}) · error absoluto medio en {unit} · n = {t['n']}", "",
          "| | Total | Margen (local − visitante) |", "|---|---|---|"]
    L += [f"| {NAMES[cnd]} | {t['total'][cnd]['mae']:.2f} | {t['margin'][cnd]['mae']:.2f} |" for cnd in cands]
    L += ["", "### Decisión (se queda el simple salvo mejora con IC 95 % por debajo de 0)", ""]
    labels = {"winner": "Ganador (log loss)", "total": "Total (error absoluto)", "margin": "Margen (error absoluto)"}
    for m, d in res["decision"].items():
        parts = [f"{NAMES[cnd]} − simple: {v['mean']:+.4f} (IC 95 % {_ci(v['ci'])})" for cnd, v in d["diffs"].items()]
        L.append(f"- **{labels[m]}:** se queda **{NAMES[d['keep']]}**. " + "; ".join(parts) + ".")
    return "\n".join(L) + "\n"
