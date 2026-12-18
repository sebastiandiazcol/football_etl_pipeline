# tools/sport_parte_a.py
"""Parte A (verificación NBA/NHL): variantes de hockey, empates a 60 min, calibración por tramos y k de jugadores.

Todo se elige con la primera mitad de la temporada y se mide en la segunda.
Uso:  python tools/sport_parte_a.py --out docs/superpowers/reports/2026-12-18-parte-a-verificacion.md
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _pct(x):
    return "sin dato" if x is None else f"{x * 100:.1f} %"


def _tab(df, cols, fmt):
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    return head + "\n".join("| " + " | ".join(fmt(r)) + " |" for r in df.itertuples(index=False))


def main(argv=None) -> int:
    import numpy as np
    import pandas as pd

    from sports.compare import _boot_ci, _logloss, calibration_bins, season_games, walk_simple
    from sports.config import load_sport
    from sports.player_backtest import choose_k
    from sports.remote import read_all_team_games, read_player_games

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    L = ["# Parte A — verificación NBA/NHL (temporada actual)", "",
         "Parámetros elegidos con la primera mitad de la temporada; todas las cifras son de la segunda mitad.", ""]
    for sport in ("nba", "nhl"):
        cfg = load_sport(sport)
        tg = read_all_team_games(cfg)
        pg = read_player_games(cfg, tg["team_id"].dropna().astype(int).unique().tolist())
        d, c = cfg.raw["dossier"], cfg.raw["compare"]
        base = walk_simple(cfg, tg, float(d["half_life_games"]), float(d["k"]))
        cut = base["start_utc"].sort_values().iloc[int(len(base) * float(c["validation_share"]))]   # como el paso 2
        L += [f"## {cfg.label}", "", f"Corte validación/prueba: {cut:%d/%m/%Y} (mitad de los partidos evaluables, "
              "el mismo del informe de comparación).", ""]
        bl = _logloss(base["p_home"], base["y"])
        variants = [("base", (), float(d["k"]))]
        if sport == "nhl":
            goalies = pg[pd.to_numeric(pg.get("is_goalie"), errors="coerce") == 1] if "is_goalie" in pg else None
            variants = [("base k=10", (), 10.0), ("empates", ("tie",), 10.0), ("empates + descanso", ("tie", "b2b"), 10.0),
                        ("empates + portero", ("tie", "goalie"), 10.0),
                        ("empates + descanso + portero", ("tie", "b2b", "goalie"), 10.0),
                        ("más contracción k=20", (), 20.0), ("k=20 + empates + descanso", ("tie", "b2b"), 20.0),
                        ("k=40", (), 40.0)]
            base = walk_simple(cfg, tg, 20.0, 10.0)
            bl = _logloss(base["p_home"], base["y"])
            rows = []
            for name, feats, k in variants:
                wf = walk_simple(cfg, tg, 20.0, k, features=feats, pg=goalies)
                ll = _logloss(wf["p_home"], wf["y"])
                v, t = wf["start_utc"] < cut, wf["start_utc"] >= cut
                dd = ll[t].to_numpy() - bl[t].to_numpy()
                lo, hi = _boot_ci(dd, int(c["bootstrap"]))
                fav = np.maximum(wf["p_home"], 1 - wf["p_home"])[t]
                rows.append(dict(name=name, val=ll[v].mean(), test=ll[t].mean(), diff=dd.mean(), lo=lo, hi=hi,
                                 tie_p=wf["p_tie_reg"][t].mean(), tie_o=(wf["margin"][t] == 0).mean(),
                                 fav=int((fav >= 0.7).sum()), n=int(t.sum())))
            L += ["### Variantes (log loss del ganador; moneda = 0,693)", "",
                  _tab(pd.DataFrame(rows), ["Variante", "Validación", "Prueba", "Dif. vs base (IC 95 %)",
                                            "Empate 60' previsto", "Empate 60' real", "Fav. ≥70 %", "n prueba"],
                       lambda r: [r.name, f"{r.val:.4f}", f"{r.test:.4f}", f"{r.diff:+.4f} ({r.lo:+.4f}, {r.hi:+.4f})",
                                  _pct(r.tie_p), _pct(r.tie_o), str(r.fav), str(r.n)]), ""]
        feats = tuple(d.get("features", []))
        wf = walk_simple(cfg, tg, float(d["half_life_games"]), float(d["k"]), features=feats)
        t = wf[wf["start_utc"] >= cut]
        ll = _logloss(t["p_home"], t["y"]).mean()
        L += [f"### Configuración elegida: vida media {d['half_life_games']:g}, k {d['k']:g}, "
              f"variantes {list(feats) or 'ninguna'}", "",
              f"Log loss prueba {ll:.4f} (n = {len(t)}), Brier {((t['p_home'] - t['y']) ** 2).mean():.4f}.", "",
              "Calibración por tramos (probabilidad del local):", "",
              _tab(calibration_bins(t["p_home"], t["y"]), ["Tramo", "n", "Esperado", "Observado"],
                   lambda r: [r.tramo, str(r.n), _pct(r.esperado), _pct(r.observado)]), ""]
        if c["distribution"] == "poisson":
            L += [f"Empates a 60 min: previstos {_pct(t['p_tie_reg'].mean())}, reales {_pct((t['margin'] == 0).mean())}.",
                  ""]
        res = choose_k(cfg, pg, tg)
        tab = res["table"]
        L += ["### Jugadores: k (minutos «de previa») por estadística", "",
              "Desvío de Poisson medio (menor es mejor). k elegido con validación; prueba solo informa.", "",
              _tab(tab, ["Estadística", "k", "Validación", "Prueba", "n validación", "n prueba"],
                   lambda r: [r.stat, f"{r.k:g}", f"{r.val_dev:.4f}", f"{r.test_dev:.4f}", str(r.n_val),
                              str(r.n_test)]), "",
              "Elegidos: " + ", ".join(f"{k} = {v:g}" for k, v in res["best"].items()), ""]
        if "goal_calibration" in res:
            L += ["«Anotará» (al menos 1 gol), segunda mitad:", "",
                  _tab(res["goal_calibration"], ["Tramo", "n", "Esperado", "Observado"],
                       lambda r: [r.tramo, str(r.n), _pct(r.esperado), _pct(r.observado)]), ""]
        print(cfg.label, "listo", flush=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L).rstrip() + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
