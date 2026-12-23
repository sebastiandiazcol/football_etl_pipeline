# analysis/players.py
"""Tasas por 90 minutos, minutos esperados, disponibilidad y props de jugador."""
from __future__ import annotations

from typing import Dict, Iterable, Optional, Set

import numpy as np
import pandas as pd
from scipy.special import gammainc
from scipy.stats import gamma

from analysis.confidence import fair_odd
from analysis.odds import normalize_player

PER90 = ["total_shots", "shots_on_target", "goals", "xg", "key_passes", "fouls_committed", "yellow_cards"]
MIN_APPS_FOR_PROPS = 15       # con menos partidos en la muestra no se publica probabilidad
RECENT_MATCHES_FOR_ABSENCE = 2
RECENT_APPS_FOR_MINUTES = 5
POSITION_LABELS = (("portero", "POR"), ("goalkeeper", "POR"), ("defens", "DEF"), ("mediocamp", "MED"),
                   ("medio", "MED"), ("midfield", "MED"), ("delanter", "DEL"), ("forward", "DEL"), ("ataca", "DEL"))
SHOT_CATEGORIES = (("gol", "Gol"), ("goal", "Gol"), ("atajad", "Atajado"), ("parad", "Atajado"), ("saved", "Atajado"),
                   ("bloquead", "Bloqueado"), ("blocked", "Bloqueado"), ("poste", "Poste"), ("post", "Poste"),
                   ("fallad", "Fallado"), ("fuera", "Fallado"), ("missed", "Fallado"), ("off target", "Fallado"))

PROB_COLUMNS = ("p_shot_1", "p_shot_2", "p_shot_3", "p_sot_1", "p_sot_2", "p_goal", "p_foul_1", "p_foul_2", "p_card")
OUTPUT_COLUMNS = [
    "player_id", "player_name", "team_id", "team_name", "position", "apps", "starts", "minutes",
    *[f"{m}_p90" for m in PER90], "expected_minutes", "recent_absent", "available", "probable_starter",
    "rating_mean", *PROB_COLUMNS,
    "goal_rate_p90", "carded_p90", "minutes_basis", "rival_factor_goals", "rival_factor_shots", "rival_factor_sot", "rival_factor_fouls",
    "rival_factor_cards", *[f"{c}_{b}" for c in PROB_COLUMNS for b in ("lo", "hi")],
    "shots_rate_p90", "sot_rate_p90", "foul_rate_p90", "card_rate_p90", "doubtful",
    "minutes_starter", "minutes_sub", "minutes_history",
]

# Tasa de gol: mezcla de goles y xG, encogida hacia un gol/90 típico de la posición (suelo: nadie queda en 0%).
GOAL_PRIOR_P90 = {"DEL": 0.30, "MED": 0.10, "DEF": 0.04, "POR": 0.002, "—": 0.10}
GOAL_PRIOR_MINUTES = 270.0   # el prior pesa como tres partidos completos
# Remates, tiros a puerta, faltas y tarjetas: tasa encogida hacia la de su posición en la muestra (ambos equipos), con el
# mismo peso; un jugador con 0 en pocos minutos ya no queda en 0 %. La tasa observada (`*_p90`) sigue a la vista.
COUNT_PRIOR_MINUTES = 270.0
COUNT_PRIOR_METRICS = {"shots": "total_shots", "sot": "shots_on_target", "foul": "fouls_committed", "card": "carded"}
# Remates y tiros a puerta: vida media medida en partidos no vistos, la misma del motor de equipos (el control de la app
# mueve las demás tasas). Los partidos viejos pesan menos también en los minutos, así que pocos recientes = más posición.
SHOT_HALF_LIFE = 12.0
# Minutos esperados coherentes con la alineación probable
STARTER_DEFAULT_MINUTES = 75.0
STARTER_MIN_MINUTES = 60.0
SUB_DEFAULT_MINUTES = 15.0
SUB_MAX_MINUTES = 35.0
FACTOR_CLIP = (0.70, 1.40)
INTERVAL = (0.05, 0.95)


def gets_probability(apps, expected_minutes) -> bool:
    """El único sitio que decide a qué jugador se le publica probabilidad: `MIN_APPS_FOR_PROPS` partidos de la muestra en los
    que está en la lista de su equipo (haya jugado o no) y minutos esperados hoy (una baja tiene 0)."""
    apps, minutes = pd.to_numeric(apps, errors="coerce"), pd.to_numeric(expected_minutes, errors="coerce")
    return bool(pd.notna(apps) and pd.notna(minutes) and apps >= MIN_APPS_FOR_PROPS and minutes > 0)


def _rate_interval(rate: float, exposure_90s: float) -> tuple:
    """Intervalo 90% de una tasa por 90: Gamma(eventos + 0.5, exposición). Con pocos minutos queda ancho."""
    if not np.isfinite(rate) or exposure_90s <= 0:
        return float("nan"), float("nan")
    shape = max(rate, 0.0) * exposure_90s + 0.5
    return float(gamma.ppf(INTERVAL[0], shape) / exposure_90s), float(gamma.ppf(INTERVAL[1], shape) / exposure_90s)


def _factor(team_factors, team_id, kind: str) -> float:
    try:
        f = float((team_factors or {}).get(int(team_id), {}).get(kind, 1.0))
    except (TypeError, ValueError):
        return 1.0
    return float(np.clip(f, *FACTOR_CLIP)) if np.isfinite(f) and f > 0 else 1.0


def team_factors_from_model(team_id: int, sample: pd.DataFrame, lam_goals: float, count_means: Dict[str, float],
                            own_means: Optional[Dict[str, float]] = None) -> Dict[str, float]:
    """Factor por rival y sede de un equipo = lo que el modelo espera hoy / la media propia del equipo.

    `lam_goals` es el lambda del equipo (ya ajustado por rival, sede y liga); `count_means` = media esperada del
    equipo en remates (`shots`), tiros a puerta (`sot`), faltas (`fouls`) y tarjetas (`cards`, puntos: amarilla 1, roja 2).
    `own_means` = media propia PONDERADA con los mismos pesos del modelo de conteos (recencia, sede, competición,
    atípicos): así el factor del jugador es el mismo que el modelo aplica al equipo. Sin ella (goles, o datos viejos),
    se usa la media simple de la muestra. Se recorta a [0.70, 1.40].
    """
    out = {}
    cols = {"goals": "goals_for", "shots": "total_shots_for", "sot": "shots_on_target_for", "fouls": "fouls_for",
            "cards": "yellow_cards_for"}
    expected = {"goals": lam_goals, **(count_means or {})}
    for kind, col in cols.items():
        own = (own_means or {}).get(kind)
        if own is not None and np.isfinite(own):
            base = float(own)
        else:
            base = pd.to_numeric(sample[col], errors="coerce").mean() if sample is not None and col in sample.columns \
                else float("nan")
        exp = expected.get(kind)
        ok = exp is not None and np.isfinite(exp) and np.isfinite(base) and base > 0 and exp > 0
        out[kind] = float(np.clip(exp / base, *FACTOR_CLIP)) if ok else 1.0
    return out


def position_label(position_name: Optional[str]) -> str:
    if not isinstance(position_name, str) or not position_name.strip():
        return "—"
    low = position_name.lower()
    for key, label in POSITION_LABELS:
        if key in low:
            return label
    return "—"


def _poisson_at_least(lam: float, k: int) -> float:
    if lam is None or not np.isfinite(lam):
        return float("nan")
    if lam <= 0:
        return 0.0
    if k == 1:
        return 1.0 - np.exp(-lam)
    if k == 2:
        return 1.0 - np.exp(-lam) * (1.0 + lam)
    return float(gammainc(k, lam))


def _prob_specs(row) -> tuple:
    """(tipo, tasa por 90, ajuste por rival, ((columna, k), …)) de cada probabilidad de jugador."""
    return (("shots", row["shots_rate_p90"], row["rival_factor_shots"], (("p_shot_1", 1), ("p_shot_2", 2), ("p_shot_3", 3))),
            ("sot", row["sot_rate_p90"], row["rival_factor_sot"], (("p_sot_1", 1), ("p_sot_2", 2))),
            ("goal", row["goal_rate_p90"], row["rival_factor_goals"], (("p_goal", 1),)),
            ("foul", row["foul_rate_p90"], row["rival_factor_fouls"], (("p_foul_1", 1), ("p_foul_2", 2))),
            ("card", row["card_rate_p90"], row["rival_factor_cards"], (("p_card", 1),)))


def scenario_probs(row, minutes: float) -> Dict[str, float]:
    """Las probabilidades de `PROB_COLUMNS` de un jugador si jugara `minutes` minutos: las tasas y el ajuste por rival de
    su fila de `player_rates`, con la misma cuenta. NaN con menos de `MIN_APPS_FOR_PROPS` partidos o sin minutos."""
    if not (row["apps"] >= MIN_APPS_FOR_PROPS and minutes > 0):
        return {c: float("nan") for c in PROB_COLUMNS}
    scale = minutes / 90.0
    return {col: _poisson_at_least(rate * factor * scale, k) for _, rate, factor, outs in _prob_specs(row) for col, k in outs}


def player_rates(
    df: pd.DataFrame,
    half_life: float = 6.0,
    unavailable_ids: Optional[Set[int]] = None,
    probable_ids: Optional[Set[int]] = None,
    team_factors: Optional[Dict[int, Dict[str, float]]] = None,
    doubtful_ids: Optional[Set[int]] = None,
    lineup_by_team: Optional[Dict[int, Optional[str]]] = None,
) -> pd.DataFrame:
    """Una fila por jugador con tasas por 90, minutos esperados, disponibilidad y props.

    - Gol: mezcla de goles/90 y xG/90 (si hay xG), encogida hacia la tasa típica de la posición.
    - Minutos esperados: si el equipo tiene alineación probable, el titular usa sus minutos como titular y el que
      no figura usa sus minutos como suplente (`minutes_basis` dice cuál).
    - `team_factors[team_id]` = {"goals", "shots", "sot", "fouls", "cards"}: ajuste por rival y sede sobre las tasas.
    - Cada probabilidad trae intervalo 90% (`_lo`, `_hi`) según los minutos jugados.
    - Un dato nulo no es 0: ese partido sale de la tasa de esa estadística, con sus minutos.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)
    unavailable_ids = set(unavailable_ids or ())
    probable_ids = set(probable_ids or ())
    doubtful_ids = set(doubtful_ids or ())
    lineup_by_team = {int(k): v for k, v in (lineup_by_team or {}).items()}

    d = df.copy()
    d["match_date"] = pd.to_datetime(d["match_date"], errors="coerce")
    for col in PER90 + ["minutes_played", "is_starter", "rating", "red_cards"]:
        if col not in d.columns:
            d[col] = np.nan
        d[col] = pd.to_numeric(d[col], errors="coerce")
    # Prórroga: la API no separa a 90 minutos las estadísticas del jugador, así que ese partido no entra a las tasas
    # (ni conteos ni minutos); para los minutos esperados cuenta como 90. Nadie juega más de 90 en un partido a 90.
    extra = (pd.to_numeric(d["extra_time"], errors="coerce").fillna(0).astype(int) == 1) if "extra_time" in d.columns \
        else pd.Series(False, index=d.index)
    # Sin minutos conocidos tampoco hay tasa: el partido sale igual que la prórroga.
    d.loc[extra | d["minutes_played"].isna(), list(dict.fromkeys(PER90 + ["yellow_cards", "red_cards"]))] = np.nan
    d["minutes_played"] = d["minutes_played"].clip(upper=90.0)
    d["minutes_rate"] = d["minutes_played"].where(~extra, 0.0).fillna(0.0)
    d["carded"] = ((d["yellow_cards"].fillna(0) + d["red_cards"].fillna(0)) > 0).astype(float)  # cualquier tarjeta
    has_xg = bool(d["xg"].fillna(0).sum() > 0)
    teams_with_lineup = set(d.loc[d["player_id"].isin(probable_ids), "team_id"].dropna().astype(int)) if probable_ids else set()

    # Orden de recencia por equipo (0 = partido más reciente del equipo)
    team_matches = (
        d.groupby(["team_id", "match_id"], as_index=False)["match_date"].max()
        .sort_values(["team_id", "match_date", "match_id"], ascending=[True, False, False])
    )
    team_matches["rank_recent"] = team_matches.groupby("team_id").cumcount()
    d = d.merge(team_matches[["team_id", "match_id", "rank_recent"]], on=["team_id", "match_id"], how="left")
    d["w"] = np.power(0.5, d["rank_recent"].fillna(0) / float(half_life))
    d["w_shots"] = np.power(0.5, d["rank_recent"].fillna(0) / SHOT_HALF_LIFE)
    recent_ids = team_matches[team_matches["rank_recent"] < RECENT_MATCHES_FOR_ABSENCE].groupby("team_id")["match_id"].apply(set).to_dict()

    d["pos_label"] = d.get("position_name", pd.Series(index=d.index, dtype=object)).map(position_label)
    pos_rates = {}
    for kind, col in COUNT_PRIOR_METRICS.items():
        part = d[d[col].notna()]
        tot_min = float(part["minutes_rate"].sum())
        overall = float(part[col].sum()) / tot_min * 90.0 if tot_min > 0 else float("nan")
        by = part.groupby("pos_label").agg(c=(col, "sum"), m=("minutes_rate", "sum"))
        pos_rates[kind] = {k: (float(v.c) / float(v.m) * 90.0 if v.m > 0 else overall) for k, v in by.iterrows()}
        pos_rates[kind]["_all"] = overall

    rows = []
    for (pid, pname, tid), g in d.groupby(["player_id", "player_name", "team_id"], sort=False):
        g = g.sort_values("rank_recent")
        w = g["w"].to_numpy(dtype=float)
        minutes = g["minutes_rate"].to_numpy(dtype=float)
        weighted_minutes = float(np.sum(w * minutes))
        row = {
            "player_id": int(pid), "player_name": pname, "team_id": int(tid),
            "team_name": g["team_name"].iloc[0] if "team_name" in g.columns else "",
            "position": position_label(next((p for p in g.get("position_name", pd.Series(dtype=object)) if isinstance(p, str)), None)),
            "apps": int(len(g)), "starts": int(g["is_starter"].fillna(0).sum()), "minutes": int(minutes.sum()),
        }
        known = {m: np.where(g[m].notna(), minutes, 0.0) for m in PER90}      # minutos de los partidos con ese dato
        for metric in PER90:
            vals = g[metric].fillna(0).to_numpy(dtype=float)
            metric_minutes = float(np.sum(w * known[metric]))
            row[f"{metric}_p90"] = float(np.sum(w * vals) / metric_minutes * 90.0) if metric_minutes > 0 else float("nan")
        exposure = {"goal": float(known["goals"].sum()), "shots": float(known["total_shots"].sum()),
                    "sot": float(known["shots_on_target"].sum()), "foul": float(known["fouls_committed"].sum()),
                    "card": float(minutes.sum())}
        carded = g["carded"].to_numpy(dtype=float)
        row["carded_p90"] = float(np.sum(w * carded) / weighted_minutes * 90.0) if weighted_minutes > 0 else float("nan")
        raw_goal = row["goals_p90"]
        if has_xg and np.isfinite(row["xg_p90"]) and np.isfinite(raw_goal):
            raw_goal = 0.5 * raw_goal + 0.5 * row["xg_p90"]
        prior = GOAL_PRIOR_P90.get(row["position"], GOAL_PRIOR_P90["—"])
        row["goal_rate_p90"] = ((raw_goal * exposure["goal"] + prior * GOAL_PRIOR_MINUTES) / (exposure["goal"] + GOAL_PRIOR_MINUTES)
                                if np.isfinite(raw_goal) else prior)

        w_shots = g["w_shots"].to_numpy(dtype=float)
        for kind in ("shots", "sot"):
            col = COUNT_PRIOR_METRICS[kind]
            prior_c = pos_rates[kind].get(row["position"], pos_rates[kind]["_all"])
            row[f"{kind}_rate_p90"] = float((np.sum(w_shots * g[col].fillna(0).to_numpy(dtype=float)) * 90.0 + prior_c * COUNT_PRIOR_MINUTES)
                                            / (np.sum(w_shots * known[col]) + COUNT_PRIOR_MINUTES))
        for kind, raw in (("foul", row["fouls_committed_p90"]), ("card", row["carded_p90"])):
            prior_c = pos_rates[kind].get(row["position"], pos_rates[kind]["_all"])
            if not np.isfinite(prior_c):
                row[f"{kind}_rate_p90"] = raw
            elif np.isfinite(raw):
                row[f"{kind}_rate_p90"] = (raw * exposure[kind] + prior_c * COUNT_PRIOR_MINUTES) / (exposure[kind] + COUNT_PRIOR_MINUTES)
            else:
                row[f"{kind}_rate_p90"] = prior_c

        def _mean_minutes(part: pd.DataFrame) -> float:
            part = part[part["minutes_played"].notna()].head(RECENT_APPS_FOR_MINUTES)
            pw = part["w"].to_numpy(dtype=float)
            return min(90.0, float(np.sum(pw * part["minutes_played"].to_numpy(dtype=float)) / pw.sum())) if pw.sum() > 0 else float("nan")

        # Las tres bases de minutos van siempre en la fila (escenarios titular / suplente / sin alineación); hoy se usa una.
        history = _mean_minutes(g)
        started = g["is_starter"].fillna(0) > 0
        as_starter, as_sub = _mean_minutes(g[started & (g["minutes_played"] > 0)]), _mean_minutes(g[~started])
        row["minutes_history"] = history if np.isfinite(history) else 0.0
        row["minutes_starter"] = max(as_starter, STARTER_MIN_MINUTES) if np.isfinite(as_starter) else STARTER_DEFAULT_MINUTES
        row["minutes_sub"] = min(as_sub, SUB_MAX_MINUTES) if np.isfinite(as_sub) else SUB_DEFAULT_MINUTES
        row["expected_minutes"], row["minutes_basis"] = row["minutes_history"], "estimado: historial"
        official = lineup_by_team.get(int(tid)) == "oficial"
        if int(tid) in teams_with_lineup:
            if int(pid) in probable_ids:
                row["expected_minutes"] = row["minutes_starter"]
                row["minutes_basis"] = "titular (alineación oficial)" if official else "estimado: titular probable"
            else:
                row["expected_minutes"] = row["minutes_sub"]
                row["minutes_basis"] = "suplente (alineación oficial)" if official else "estimado: suplente probable"
        team_recent = recent_ids.get(tid, set())
        played = (g["minutes_played"] > 0) | (g["minutes_played"].isna() & (g["is_starter"] > 0))     # titular sin minutos: jugó
        played_recent = g[g["match_id"].isin(team_recent) & played]
        row["recent_absent"] = bool(len(team_recent) > 0 and played_recent.empty)
        row["available"] = int(pid) not in unavailable_ids
        row["doubtful"] = int(pid) in doubtful_ids
        if not row["available"]:                       # baja, sanción o no convocado: no juega hoy
            row["expected_minutes"], row["minutes_basis"] = 0.0, "no disponible"
        row["probable_starter"] = int(pid) in probable_ids
        rating = g["rating"][g["rating"] >= 0]          # -1 en la fuente = sin valoración
        row["rating_mean"] = float(rating.mean()) if not rating.empty else float("nan")

        for kind in ("goals", "shots", "sot", "fouls", "cards"):
            row[f"rival_factor_{kind}"] = _factor(team_factors, tid, kind)
        row.update({f"{c}_{b}": float("nan") for c in PROB_COLUMNS for b in ("lo", "hi")})
        if gets_probability(row["apps"], row["expected_minutes"]):
            scale = row["expected_minutes"] / 90.0
            for kind, rate, factor, outs in _prob_specs(row):
                lo, hi = _rate_interval(rate, exposure[kind] / 90.0)
                for col, k in outs:
                    row[col] = _poisson_at_least(rate * factor * scale, k)
                    row[f"{col}_lo"] = _poisson_at_least(lo * factor * scale, k)
                    row[f"{col}_hi"] = _poisson_at_least(hi * factor * scale, k)
        else:
            row.update({k: float("nan") for k in PROB_COLUMNS})
        rows.append(row)

    out = pd.DataFrame(rows, columns=OUTPUT_COLUMNS)
    out["available"] = out["available"].astype(bool)
    out["probable_starter"] = out["probable_starter"].astype(bool)
    out["recent_absent"] = out["recent_absent"].astype(bool)
    out["doubtful"] = out["doubtful"].astype(bool)
    out = out.sort_values(["available", "shots_on_target_p90"], ascending=[False, False], na_position="last")
    return out.reset_index(drop=True)


# (columna de player_rates, tipo de la clave, umbral n, etiqueta) — umbrales = los que calcula player_rates
PROP_MARKETS = (
    ("p_goal", "goal", 1, "{name} marca"),
    ("p_shot_1", "shots", 1, "{name}: 1+ remates"),
    ("p_shot_2", "shots", 2, "{name}: 2+ remates"),
    ("p_shot_3", "shots", 3, "{name}: 3+ remates"),
    ("p_sot_1", "sot", 1, "{name}: 1+ tiros a puerta"),
    ("p_sot_2", "sot", 2, "{name}: 2+ tiros a puerta"),
    ("p_foul_1", "fouls", 1, "{name}: 1+ faltas"),
    ("p_foul_2", "fouls", 2, "{name}: 2+ faltas"),
    ("p_card", "card", 1, "{name} recibe tarjeta"),
)
PROP_MEDIA_MIN_APPS = 8
PROP_COLUMNS = ["market_key", "family", "period", "label", "prob", "fair_odd", "variant", "p05", "p95", "ranked",
                "tier"]


def _finite(x) -> float:
    x = pd.to_numeric(x, errors="coerce")
    return float(x) if x is not None and np.isfinite(x) else float("nan")


def player_market_rows(players: pd.DataFrame) -> pd.DataFrame:
    """Props de `player_rates` como filas de mercado `player.<tipo>.<nombre normalizado>.<n>` (familia jugadores).

    Solo jugadores disponibles y probabilidades finitas; nivel Media con ≥ 8 apariciones, si no Baja. No entran al
    ranking de señales (`ranked = False`). La banda (p05, p95) sale de los minutos jugados, no del bootstrap.
    """

    if players is None or players.empty:
        return pd.DataFrame(columns=PROP_COLUMNS)
    rows = []
    for r in players.to_dict("records"):
        name = r.get("player_name")
        norm = normalize_player(name) if isinstance(name, str) else ""
        if not norm or not bool(r.get("available", True)):
            continue
        apps = pd.to_numeric(r.get("apps"), errors="coerce")
        tier = "Media" if pd.notna(apps) and float(apps) >= PROP_MEDIA_MIN_APPS else "Baja"
        for col, kind, n, label in PROP_MARKETS:
            prob = pd.to_numeric(r.get(col), errors="coerce")
            if prob is None or not np.isfinite(prob):
                continue
            prob = float(prob)
            rows.append({"market_key": f"player.{kind}.{norm}.{n}", "family": "jugadores", "period": "FT",
                         "label": label.format(name=name), "prob": prob,
                         "fair_odd": fair_odd(prob), "variant": "mezcla",
                         "p05": _finite(r.get(f"{col}_lo")), "p95": _finite(r.get(f"{col}_hi")), "ranked": False, "tier": tier})
    out = pd.DataFrame(rows, columns=PROP_COLUMNS)
    return out.drop_duplicates("market_key", keep="first").reset_index(drop=True)


def shot_category(outcome_name: Optional[str]) -> str:
    if not isinstance(outcome_name, str):
        return "Otro"
    low = outcome_name.lower()
    for key, label in SHOT_CATEGORIES:
        if key in low:
            return label
    return "Otro"


def shots_for_map(shots: pd.DataFrame, team_id: Optional[int] = None, player_id: Optional[int] = None) -> pd.DataFrame:
    if shots is None or shots.empty:
        return pd.DataFrame(columns=list(shots.columns) + ["size", "category"] if shots is not None else ["size", "category"])
    out = shots.copy()
    if team_id is not None:
        out = out[out["team_id"] == team_id]
    if player_id is not None:
        out = out[out["player_id"] == player_id]
    out = out.copy()
    xg = pd.to_numeric(out["xg"], errors="coerce").fillna(0.05)
    out["size"] = 6.0 + 40.0 * xg
    out["category"] = out["outcome_name"].map(shot_category)
    return out.reset_index(drop=True)
