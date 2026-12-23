# tools/backtest.py
"""Prueba retrospectiva del modelo de goles sobre partidos ya descargados (sin mirar al futuro, sin llamar a la API).

Uso:  python tools/backtest.py [--n 15] [--min-prior 8] [--limit 0] [--variant nombre]

Para cada partido con historial suficiente de ambos equipos se corre el análisis "como se veía antes" (solo partidos
anteriores) y se compara con el resultado real. La fuerza del rival se calcula con la propia base, también solo con
partidos anteriores y solo para los rivales con al menos `MIN_STORED_MATCHES` partidos guardados. Métricas: Brier y log
loss de 1X2, goles y ambos marcan; goles esperados contra goles reales (total, favorito, por mitad); y cuánto acierta el
favorito frente a lo que el modelo le da.
"""
from __future__ import annotations

import argparse
import os
import sys
import warnings

import numpy as np
import pandas as pd
from sqlalchemy import text

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
warnings.filterwarnings("ignore")

BINARY_KEYS = ["ft.ou.1.5.over", "ft.ou.2.5.over", "ft.ou.3.5.over", "ft.btts.yes", "ht.ou.0.5.over", "ht.ou.1.5.over",
               "2h.ou.0.5.over", "2h.ou.1.5.over", "ft.home_totals.1.5.over", "ft.away_totals.0.5.over"]
BLOWOUT = 4
# Partidos guardados que necesita un rival para tener fuerza en la prueba. En vivo la API da los últimos 15 resultados de
# cualquier rival. La base, en cambio, solo guarda a un rival de copa, de Europa o de otra división cuando jugó contra un
# equipo seguido: 2 o 3 partidos, casi todos derrotas (reciben 2.0 goles por partido; los rivales de liga, 1.5). Con esos
# dentro, el promedio con el que se compara a cada rival subía de 1.49 a 1.68 y la prueba inflaba los goles del modelo (el
# factor medio era 1.17; en vivo, 1.06). Medido en 223 partidos de liga contra los dos lotes de rivales traídos de la API
# que guarda la base: con 5 el factor queda en 1.06 y el promedio en 1.49; con más de 8 se pierden partidos sin acercarse más.
MIN_STORED_MATCHES = 5


def eligible_matches(min_prior: int) -> pd.DataFrame:
    """Partidos con fila local y visitante, marcador y al menos `min_prior` partidos anteriores de cada equipo."""
    from db.database import engine_gold

    f = pd.read_sql(text(
        "SELECT f.match_id, f.team_id, f.opponent_id, f.is_home, f.date_key, f.goals_for, f.goals_against, "
        "c.competition_name FROM fact_team_match f LEFT JOIN dim_competition c ON c.competition_id = f.competition_id "
        "WHERE f.goals_for IS NOT NULL AND f.goals_against IS NOT NULL AND f.date_key IS NOT NULL"), engine_gold)
    f["prior"] = f.sort_values("date_key").groupby("team_id").cumcount()
    home = f[f["is_home"] == 1].drop_duplicates("match_id").set_index("match_id")
    away = f[f["is_home"] == 0].drop_duplicates("match_id").set_index("match_id")
    both = home.join(away[["prior"]], rsuffix="_away", how="inner")
    both = both[(both["prior"] >= min_prior) & (both["prior_away"] >= min_prior)]
    return both.reset_index().sort_values(["date_key", "match_id"])


def db_strength_fetcher(before: pd.Timestamp, min_matches: int = MIN_STORED_MATCHES):
    """Sustituto de la API de resultados: partidos del equipo anteriores a `before`, en el formato que espera
    `strength.summarize_strength`. Un equipo con menos de `min_matches` partidos guardados con marcador antes de ese día
    queda sin fuerza (lista vacía, como cuando la API no responde): lo poco que se sabe de él no dice cómo es."""
    from db.database import engine_gold

    cutoff = int(before.strftime("%Y%m%d"))

    def fetch(team_id: int) -> list:
        df = pd.read_sql(text("SELECT match_id, opponent_id, is_home, date_key, goals_for, goals_against FROM fact_team_match "
                              "WHERE team_id = :t AND date_key < :d AND goals_for IS NOT NULL"), engine_gold,
                         params={"t": int(team_id), "d": cutoff})
        if len(df) < int(min_matches):
            return []
        games = []
        for r in df.itertuples(index=False):
            me = {"id": int(team_id), "score": float(r.goals_for)}
            opp = {"id": int(r.opponent_id) if pd.notna(r.opponent_id) else -1, "score": float(r.goals_against)}
            games.append({"id": int(r.match_id), "statusGroup": 4, "startTime": str(int(r.date_key)),
                          "homeCompetitor": me if r.is_home == 1 else opp, "awayCompetitor": opp if r.is_home == 1 else me})
        return games

    return fetch


def stored_game_json(match_id: int):
    """Detalle del partido guardado en Bronze (trae alineaciones y bajas registradas); None si no está."""
    import json

    from db.database import engine_bronze

    with engine_bronze.connect() as conn:
        row = conn.execute(text("SELECT raw_json FROM raw_match_data WHERE match_id = :m"), {"m": str(int(match_id))}).fetchone()
    if not row:
        return None
    try:
        return json.loads(row[0]).get("general")
    except (ValueError, AttributeError):
        return None


def run(n: int = 15, min_prior: int = 8, limit: int = 0, settings_kwargs: dict | None = None,
        shard: tuple = (0, 1)) -> pd.DataFrame:
    """Una fila por partido con probabilidades del modelo, goles esperados y resultados."""
    from analysis import tracking
    from analysis.pipeline import AnalysisSettings, run_analysis
    from db.database import engine_gold

    matches = eligible_matches(min_prior)
    if limit:
        matches = matches.tail(limit)
    matches = matches.iloc[shard[0]::shard[1]]                # partes independientes, para repartir entre procesos
    rows = []
    for m in matches.itertuples(index=False):
        date = pd.to_datetime(str(int(m.date_key)), format="%Y%m%d")
        settings = AnalysisSettings(n_matches=n, bootstrap_b=0, exclude_match_id=int(m.match_id), before_date=date,
                                    fetch_odds=False, log_prediction=False, **(settings_kwargs or {}))
        try:
            res = run_analysis(int(m.team_id), int(m.opponent_id), "Local", "Visitante", settings,
                               game_json=stored_game_json(int(m.match_id)), strength_fetcher=db_strength_fetcher(date), competition_name=m.competition_name,
                               is_scheduled=False)
        except Exception as e:  # noqa: BLE001 - un partido que no se puede analizar no detiene la prueba
            rows.append({"match_id": int(m.match_id), "error": f"{type(e).__name__}: {e}"})
            continue
        mk = res.markets[res.markets["variant"] == "mezcla"].drop_duplicates("market_key").set_index("market_key")["prob"]
        actual = pd.read_sql(text("SELECT * FROM fact_team_match WHERE match_id = :m AND is_home = 1"), engine_gold,
                             params={"m": int(m.match_id)}).iloc[0]
        lam = res.aux["lambdas"]
        row = {"match_id": int(m.match_id), "date": date, "competition": m.competition_name, "error": None,
               "gh": float(m.goals_for), "ga": float(m.goals_against),
               "lam_h": float(lam["ft"]["mezcla"]["lam_home"]), "lam_a": float(lam["ft"]["mezcla"]["lam_away"]),
               "p1": float(mk.get("ft.1x2.1", np.nan)), "px": float(mk.get("ft.1x2.X", np.nan)), "p2": float(mk.get("ft.1x2.2", np.nan))}
        for period in ("ht", "2h"):
            block = (lam.get(period) or {}).get("mezcla") or {}
            row[f"lam_{period}"] = float(block.get("lam_home", np.nan)) + float(block.get("lam_away", np.nan))
            gf, ga = actual.get(f"goals_{period}_for"), actual.get(f"goals_{period}_against")
            row[f"g_{period}"] = float(gf) + float(ga) if pd.notna(gf) and pd.notna(ga) else np.nan
        for key in BINARY_KEYS:
            row[f"p|{key}"] = float(mk.get(key, np.nan))
            out = tracking.outcome(key, actual)
            row[f"y|{key}"] = np.nan if out is None else float(out)
        rows.append(row)
    return pd.DataFrame(rows)


def metrics(df: pd.DataFrame) -> dict:
    ok = df[df["error"].isna()] if "error" in df.columns else df
    ok = ok.dropna(subset=["p1", "px", "p2"])
    out = {"partidos": int(len(ok)), "errores": int(len(df) - len(ok))}
    if ok.empty:
        return out
    y = np.column_stack([ok["gh"] > ok["ga"], ok["gh"] == ok["ga"], ok["gh"] < ok["ga"]]).astype(float)
    p = ok[["p1", "px", "p2"]].to_numpy()
    out["1X2 Brier (3 salidas)"] = float(((p - y) ** 2).sum(axis=1).mean())
    out["1X2 log loss"] = float(-np.log(np.clip((p * y).sum(axis=1), 1e-12, 1)).mean())
    fav_home = ok["p1"] >= ok["p2"]
    p_fav = np.where(fav_home, ok["p1"], ok["p2"])
    won = np.where(fav_home, ok["gh"] > ok["ga"], ok["ga"] > ok["gh"]).astype(float)
    out["favorito: prob. media"] = float(p_fav.mean())
    out["favorito: gana"] = float(won.mean())
    strong = p_fav >= 0.55
    out["favorito claro (>=55%): n"] = int(strong.sum())
    out["favorito claro: prob. media"] = float(p_fav[strong].mean()) if strong.any() else float("nan")
    out["favorito claro: gana"] = float(won[strong].mean()) if strong.any() else float("nan")
    lam_fav = np.where(fav_home, ok["lam_h"], ok["lam_a"])
    g_fav = np.where(fav_home, ok["gh"], ok["ga"])
    out["goles favorito: esperados"] = float(lam_fav.mean())
    out["goles favorito: reales"] = float(g_fav.mean())
    out["goles totales: esperados"] = float((ok["lam_h"] + ok["lam_a"]).mean())
    out["goles totales: reales"] = float((ok["gh"] + ok["ga"]).mean())
    out["goles: error absoluto medio por equipo"] = float((np.abs(ok["lam_h"] - ok["gh"]).mean() + np.abs(ok["lam_a"] - ok["ga"]).mean()) / 2)
    for period, name in (("ht", "1T"), ("2h", "2T")):
        part = ok.dropna(subset=[f"lam_{period}", f"g_{period}"])
        if not part.empty:
            out[f"goles {name}: esperados"] = float(part[f"lam_{period}"].mean())
            out[f"goles {name}: reales"] = float(part[f"g_{period}"].mean())
    briers = []
    for key in BINARY_KEYS:
        part = ok.dropna(subset=[f"p|{key}", f"y|{key}"])
        if part.empty:
            continue
        b = float(((part[f"p|{key}"] - part[f"y|{key}"]) ** 2).mean())
        briers.append(b)
        out[f"{key}: Brier"] = b
        out[f"{key}: prob. media / real"] = f"{part[f'p|{key}'].mean() * 100:.1f}% / {part[f'y|{key}'].mean() * 100:.1f}%"
    out["Brier medio mercados de goles"] = float(np.mean(briers)) if briers else float("nan")
    return out


def compare(base: dict, new: dict, name_base: str = "antes", name_new: str = "después") -> str:
    lines = [f"{'métrica':48} {name_base:>16} {name_new:>16}"]
    fmt = lambda v: v if isinstance(v, str) else ("—" if v is None or (isinstance(v, float) and not np.isfinite(v)) else (f"{v:d}" if isinstance(v, int) else f"{v:.4f}"))  # noqa: E731
    for k in base:
        lines.append(f"{k:48} {fmt(base[k]):>16} {fmt(new.get(k)):>16}")
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=15)
    ap.add_argument("--min-prior", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    table = run(a.n, a.min_prior, a.limit)
    if a.out:
        table.to_csv(a.out, index=False)
    for k, v in metrics(table).items():
        print(f"{k:48} {v if isinstance(v, (str, int)) else round(v, 4)}")
