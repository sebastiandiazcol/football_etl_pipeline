# sports/basketball/backtest.py
"""Backtest NBA hacia adelante en el tiempo (Fase 4, sin mercado).

Por cada día con partidos se ajusta el modelo SOLO con los partidos que empezaron antes del primer partido de ese día
y se predice cada partido del día cuyos dos equipos ya tengan `min_prior` partidos. La vida media y el ridge se eligen
en el primer tramo (validación) por la verosimilitud del marcador; las métricas que cuentan son las del segundo tramo
(prueba). Referencias: media de liga y un modelo simple (% de victorias con log5 y ventaja local; puntos a favor y en
contra). Sin cuotas históricas no hay comparación con el mercado ni retorno."""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

from sports.basketball.model import expected_points, fit_ratings, simulate, training_frame

OT_SHARE = 5 / 48
BINS = [0.0, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0001]
BOOT = 2000


def _logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def _games(tg: pd.DataFrame) -> pd.DataFrame:
    """Un partido por fila (local), apto y terminado, con el back-to-back del visitante."""
    tg = tg.copy()
    tg["start_utc"] = pd.to_datetime(tg["start_utc"])
    home = tg[(tg["is_home"].astype(float) == 1) & (tg["in_model"].astype(float) == 1) & tg["pts"].notna()
              & tg["opp_pts"].notna() & tg["pts_reg"].notna() & tg["opp_pts_reg"].notna()]
    away = tg[tg["is_home"].astype(float) == 0][["game_id", "b2b"]].rename(columns={"b2b": "away_b2b"})
    g = home.merge(away, on="game_id", how="left").rename(columns={"team_id": "home_id", "opp_id": "away_id",
                                                                   "b2b": "home_b2b"})
    g["day"] = (g["start_utc"] - pd.Timedelta(hours=5)).dt.date      # día de Colombia
    return g.sort_values("start_utc").reset_index(drop=True)


def _references(train: pd.DataFrame) -> dict:
    home = train[train["is_home"].astype(float) == 1]
    if home.empty:
        return {}
    ref = {"home_rate": float((home["pts"] > home["opp_pts"]).mean()),
           "total": float((home["pts"] + home["opp_pts"]).mean()), "margin": float((home["pts"] - home["opp_pts"]).mean())}
    by = train.groupby("team_id")
    ref["win"] = ((by.apply(lambda d: (d["pts"] > d["opp_pts"]).sum(), include_groups=False) + 1)
                  / (by.size() + 2)).to_dict()
    ref["for"] = by["pts"].mean().to_dict()
    ref["against"] = by["opp_pts"].mean().to_dict()
    ref["league_pts"] = float(train["pts"].mean())
    return ref


def _simple(ref: dict, h: int, a: int) -> Tuple[float, float, float]:
    ph, pa = ref["win"].get(h, 0.5), ref["win"].get(a, 0.5)
    log5 = ph * (1 - pa) / (ph * (1 - pa) + pa * (1 - ph))
    p = _sigmoid(_logit(log5) + _logit(ref["home_rate"]))
    lp = ref["league_pts"]
    eh = (ref["for"].get(h, lp) + ref["against"].get(a, lp)) / 2
    ea = (ref["for"].get(a, lp) + ref["against"].get(h, lp)) / 2
    return p, eh + ea, eh - ea


def _bvn_logpdf(x: np.ndarray, mean: np.ndarray, cov: np.ndarray) -> float:
    d = x - mean
    inv = np.linalg.inv(cov)
    return float(-0.5 * (d @ inv @ d) - math.log(2 * math.pi) - 0.5 * math.log(np.linalg.det(cov)))


def walk_forward(team_game: pd.DataFrame, half_life: float, ridge: float, min_prior: int, n_sims: int,
                 seed: int) -> pd.DataFrame:
    """Una fila por partido predicho, solo con información anterior a su día."""
    games = _games(team_game)
    out: List[dict] = []
    for day, block in games.groupby("day", sort=True):
        as_of = block["start_utc"].min()
        r = fit_ratings(team_game, as_of, half_life, ridge)
        ref = _references(training_frame(team_game, as_of))
        if not ref:
            continue
        for g in block.itertuples(index=False):
            h, a = int(g.home_id), int(g.away_id)
            if r.games_by_team.get(h, 0) < min_prior or r.games_by_team.get(a, 0) < min_prior:
                continue
            mh, ma, poss = expected_points(r, h, a, g.home_b2b, g.away_b2b)
            row = dict(game_id=int(g.game_id), start_utc=g.start_utc, home_id=h, away_id=a, exp_poss=poss,
                       exp_home_reg=mh, exp_away_reg=ma, home_pts=float(g.pts), away_pts=float(g.opp_pts),
                       home_reg=float(g.pts_reg), away_reg=float(g.opp_pts_reg),
                       loglik=_bvn_logpdf(np.array([g.pts_reg, g.opp_pts_reg], float), np.array([mh, ma]), r.cov))
            if n_sims > 0:
                sim = simulate(mh, ma, r.cov, n_sims, seed + int(g.game_id), OT_SHARE)
                row.update(p_home=sim.p_home, exp_home=float(sim.home_pts.mean()), exp_away=float(sim.away_pts.mean()),
                           total_q10=float(np.quantile(sim.total, 0.1)), total_q90=float(np.quantile(sim.total, 0.9)),
                           margin_q10=float(np.quantile(sim.margin, 0.1)), margin_q90=float(np.quantile(sim.margin, 0.9)))
            else:
                sd = math.sqrt(max(r.cov[0, 0] + r.cov[1, 1] - 2 * r.cov[0, 1], 1e-6))
                row.update(p_home=0.5 * (1 + math.erf((mh - ma) / (sd * math.sqrt(2)))), exp_home=mh, exp_away=ma)
            sp, st, sm = _simple(ref, h, a)
            row.update(ref_league_p=ref["home_rate"], ref_league_total=ref["total"], ref_league_margin=ref["margin"],
                       ref_simple_p=sp, ref_simple_total=st, ref_simple_margin=sm)
            out.append(row)
    return pd.DataFrame(out)


def choose_params(team_game: pd.DataFrame, half_lives: Iterable[float], ridges: Iterable[float], min_prior: int,
                  validation_share: float):
    """Elige vida media y ridge por la verosimilitud media del marcador en el primer tramo (validación).
    Devuelve (mejor, tabla, fecha de corte): todo partido desde el corte es prueba y no influyó en la elección."""
    rows, cut = [], None
    for hl in half_lives:
        for rg in ridges:
            wf = walk_forward(team_game, hl, rg, min_prior, n_sims=0, seed=0)
            if wf.empty:
                continue
            if cut is None:
                cut = wf["start_utc"].iloc[int(len(wf) * validation_share)]
            val = wf[wf["start_utc"] < cut]
            rows.append(dict(half_life=float(hl), ridge=float(rg), loglik=float(val["loglik"].mean()), n=len(val)))
    table = pd.DataFrame(rows).sort_values("loglik", ascending=False).reset_index(drop=True)
    best = table.iloc[0][["half_life", "ridge"]].to_dict() if len(table) else {}
    return best, table, cut


# ----------------------------------------------------------------------------- métricas

def _brier(p, y):
    return (np.asarray(p) - y) ** 2


def _logloss(p, y):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def _boot_ci(values: np.ndarray, seed: int = 7) -> Tuple[float, float]:
    rng = np.random.default_rng(seed)
    if len(values) == 0:
        return (float("nan"), float("nan"))
    idx = rng.integers(0, len(values), size=(BOOT, len(values)))
    means = values[idx].mean(axis=1)
    return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def metrics(df: pd.DataFrame) -> dict:
    y = (df["home_pts"] > df["away_pts"]).astype(float).to_numpy()
    probs = {"model": df["p_home"], "league": df["ref_league_p"], "simple": df["ref_simple_p"]}
    winner = {k: {"brier": float(_brier(p, y).mean()), "logloss": float(_logloss(p, y).mean())} for k, p in probs.items()}
    for ref in ("league", "simple"):
        db = _brier(probs["model"], y) - _brier(probs[ref], y)
        dl = _logloss(probs["model"], y) - _logloss(probs[ref], y)
        winner[f"diff_vs_{ref}"] = {"brier": float(db.mean()), "brier_ci": _boot_ci(db),
                                   "logloss": float(dl.mean()), "logloss_ci": _boot_ci(dl)}
    p = df["p_home"].to_numpy(float)
    cats = pd.cut(p, BINS, right=False, labels=[f"{int(a * 100)}–{int(min(b, 1) * 100)} %" for a, b in zip(BINS, BINS[1:])])
    cal = (pd.DataFrame({"tramo": cats, "p": p, "y": y}).groupby("tramo", observed=False)
           .agg(n=("p", "size"), prob_media=("p", "mean"), acierto=("y", "mean")).reset_index())
    cal["tramo"] = cal["tramo"].astype(str)
    winner["calibration"] = cal
    fav_p = np.maximum(p, 1 - p)
    fav_won = np.where(p >= 0.5, y, 1 - y)
    sel = fav_p >= 0.70
    winner["fav70"] = {"n": int(sel.sum()), "prob_media": float(fav_p[sel].mean()) if sel.any() else float("nan"),
                       "acierto": float(fav_won[sel].mean()) if sel.any() else float("nan"),
                       "acierto_ci": _boot_ci(fav_won[sel]) if sel.any() else (float("nan"), float("nan"))}

    total = (df["home_pts"] + df["away_pts"]).to_numpy(float)
    margin = (df["home_pts"] - df["away_pts"]).to_numpy(float)
    exp_total = (df["exp_home"] + df["exp_away"]).to_numpy(float)
    exp_margin = (df["exp_home"] - df["exp_away"]).to_numpy(float)
    out_total = {"model": {"mae": float(np.abs(exp_total - total).mean())},
                 "league": {"mae": float(np.abs(df["ref_league_total"] - total).mean())},
                 "simple": {"mae": float(np.abs(df["ref_simple_total"] - total).mean())}}
    out_margin = {"model": {"mae": float(np.abs(exp_margin - margin).mean())},
                  "league": {"mae": float(np.abs(df["ref_league_margin"] - margin).mean())},
                  "simple": {"mae": float(np.abs(df["ref_simple_margin"] - margin).mean())}}
    for ref in ("league", "simple"):
        dt = np.abs(exp_total - total) - np.abs(df[f"ref_{ref}_total"].to_numpy(float) - total)
        dm = np.abs(exp_margin - margin) - np.abs(df[f"ref_{ref}_margin"].to_numpy(float) - margin)
        out_total[f"diff_vs_{ref}"] = {"mae": float(dt.mean()), "mae_ci": _boot_ci(dt)}
        out_margin[f"diff_vs_{ref}"] = {"mae": float(dm.mean()), "mae_ci": _boot_ci(dm)}
    if "total_q10" in df:
        out_total["model"]["cover80"] = float(((total >= df["total_q10"]) & (total <= df["total_q90"])).mean())
        out_margin["model"]["cover80"] = float(((margin >= df["margin_q10"]) & (margin <= df["margin_q90"])).mean())
    team_err = np.r_[np.abs(df["exp_home"] - df["home_pts"]), np.abs(df["exp_away"] - df["away_pts"])]
    return {"n": int(len(df)), "winner": winner, "total": out_total, "margin": out_margin,
            "team_points": {"model": {"mae": float(team_err.mean())}}}


# ----------------------------------------------------------------------------- informe

def _ci(ci) -> str:
    return f"[{ci[0]:+.4f}, {ci[1]:+.4f}]"


def report_markdown(label: str, m_test: dict, m_all: dict, best: dict, table: pd.DataFrame, n_train_games: int,
                    cut=None) -> str:
    w, t, mg = m_test["winner"], m_test["total"], m_test["margin"]
    lines = [f"# Backtest {label} — modelo de equipo (Fase 2A-1)", "",
             f"Partidos de temporada regular usados: {n_train_games}. Predichos en prueba: {m_test['n']} "
             f"(desde {pd.Timestamp(cut).strftime('%d/%m/%Y') if cut is not None else '—'}); en todo el periodo: {m_all['n']}.",
             "", "Cada partido se predijo solo con partidos anteriores a su día. Vida media y ridge elegidos en el "
             "primer tramo (validación); las cifras de abajo son del segundo tramo (prueba), que no influyó en la "
             "elección.", "",
             f"**Parámetros elegidos:** vida media {best.get('half_life'):g} días, ridge {best.get('ridge'):g}.", "",
             "| Vida media | Ridge | Verosimilitud media (validación) | Partidos |", "|---|---|---|---|"]
    lines += [f"| {r.half_life:g} | {r.ridge:g} | {r.loglik:.3f} | {r.n} |" for r in table.itertuples()]
    lines += ["", "## Ganador (incluye prórroga)", "",
              "| | Brier | Log loss |", "|---|---|---|"]
    names = {"model": "Modelo", "simple": "Modelo simple (% victorias)", "league": "Media de liga (gana el local)"}
    lines += [f"| {names[k]} | {w[k]['brier']:.4f} | {w[k]['logloss']:.4f} |" for k in ("model", "simple", "league")]
    for ref in ("simple", "league"):
        d = w[f"diff_vs_{ref}"]
        lines.append(f"\nModelo − {names[ref].lower()}: Brier {d['brier']:+.4f} (IC 95 % {_ci(d['brier_ci'])}), "
                     f"log loss {d['logloss']:+.4f} (IC 95 % {_ci(d['logloss_ci'])}). Negativo = mejor el modelo.")
    lines += ["", "### Calibración (probabilidad del local)", "", "| Tramo | Partidos | Prob. media | Ganó el local |",
              "|---|---|---|---|"]
    for r in w["calibration"].itertuples():
        pm = "—" if pd.isna(r.prob_media) else f"{r.prob_media:.1%}"
        ac = "—" if pd.isna(r.acierto) else f"{r.acierto:.1%}"
        lines.append(f"| {r.tramo} | {r.n} | {pm} | {ac} |")
    f = w["fav70"]
    lines += ["", f"**Favoritos del modelo con 70 % o más:** {f['n']} partidos, probabilidad media "
              f"{f['prob_media']:.1%}, ganaron {f['acierto']:.1%} (IC 95 % {f['acierto_ci'][0]:.1%}–{f['acierto_ci'][1]:.1%})."
              if f["n"] else "", "",
              "## Total y hándicap (error absoluto medio, puntos)", "",
              "| | Total | Margen (local − visitante) |", "|---|---|---|"]
    lines += [f"| {names[k]} | {t[k]['mae']:.2f} | {mg[k]['mae']:.2f} |" for k in ("model", "simple", "league")]
    for ref in ("simple", "league"):
        lines.append(f"\nModelo − {names[ref].lower()}: total {t[f'diff_vs_{ref}']['mae']:+.2f} "
                     f"(IC 95 % [{t[f'diff_vs_{ref}']['mae_ci'][0]:+.2f}, {t[f'diff_vs_{ref}']['mae_ci'][1]:+.2f}]), "
                     f"margen {mg[f'diff_vs_{ref}']['mae']:+.2f} (IC 95 % [{mg[f'diff_vs_{ref}']['mae_ci'][0]:+.2f}, "
                     f"{mg[f'diff_vs_{ref}']['mae_ci'][1]:+.2f}]).")
    if "cover80" in t["model"]:
        lines += ["", f"Intervalo del 80 % del modelo: contiene el total real en {t['model']['cover80']:.0%} de los "
                  f"partidos y el margen en {mg['model']['cover80']:.0%} (lo ideal es 80 %)."]
    lines += ["", f"Puntos por equipo: error medio {m_test['team_points']['model']['mae']:.2f}.", "",
              "## Límites", "",
              "- No hay cuotas históricas: no se compara con el mercado sin margen ni se calcula retorno ni diferencia "
              "frente a la cuota de cierre. No se simulan retornos con cuotas inventadas; las cuotas se empiezan a "
              "guardar en la Fase 3.",
              "- Toda probabilidad de este modelo va marcada «EN PRUEBA» (menos de 200 partidos liquidados con cuota).",
              "- Solo temporada actual: sin contracción hacia la temporada previa (no descargada).",
              "- Sin ajuste por bajas ni por minutos sin competencia; sin mitades, cuartos ni props (Fase 2A-2).",
              "- Muestra pequeña: los intervalos son anchos; una diferencia cuyo intervalo cruza el 0 no está demostrada."]
    return "\n".join(lines) + "\n"


def run_backtest(cfg, team_game: pd.DataFrame) -> Tuple[str, dict, dict, dict, pd.DataFrame]:
    """Elige parámetros en validación, predice todo con ellos y arma el informe con el tramo de prueba."""
    mc = cfg.raw.get("model", {})
    best, table, cut = choose_params(team_game, mc["half_life_days"], mc["ridge"], int(mc["min_prior_games"]),
                                     float(mc["validation_share"]))
    wf = walk_forward(team_game, best["half_life"], best["ridge"], int(mc["min_prior_games"]),
                      int(mc["backtest_simulations"]), int(mc["seed"]))
    test = wf[wf["start_utc"] >= cut]
    m_test, m_all = metrics(test), metrics(wf)
    n_games = int(((team_game["is_home"].astype(float) == 1) & (team_game["in_model"].astype(float) == 1)).sum())
    md = report_markdown(cfg.label, m_test, m_all, best, table, n_games, cut)
    return md, m_test, m_all, best, wf
