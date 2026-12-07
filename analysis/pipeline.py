# analysis/pipeline.py
"""Orquestador: de la capa Gold a un `AnalysisResult` listo para la UI y el dossier.

Orden: muestras → eventos → flags de atípicos → pesos → fuerza de rivales → mercados +
bootstrap + niveles → señales → combinadas → jugadores → tiros → advertencias.
Sin Streamlit.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, List, Optional

import numpy as np
import pandas as pd

from analysis import confidence as conf
from analysis import context as ctx
from analysis import loaders
from analysis import match_info as mi
from analysis import parlays as pl
from analysis import players as plr
from analysis import robust
from analysis import strength as st

ProgressCb = Optional[Callable[[int, int, str], None]]
STRENGTH_MIN_COVERAGE = 0.70
SMALL_SAMPLE_N_EFF = 5.0


class InsufficientDataError(Exception):
    def __init__(self, team_name: str):
        self.team_name = team_name
        super().__init__(f"Sin partidos disponibles para {team_name}")


@dataclass
class AnalysisSettings:
    n_matches: int = 10
    half_life: float = 6.0
    outlier_mode: str = "atenuar"
    adjust_strength: bool = True
    rho: float = -0.10
    bootstrap_b: int = 400
    exclude_match_id: Optional[int] = None
    before_date: Optional[datetime] = None  # análisis retrospectivo: solo partidos anteriores a esta fecha


@dataclass
class TeamBlock:
    team_id: int
    name: str
    sample: pd.DataFrame
    n_eff: float            # suma de pesos (shrinkage)
    n_available: int
    empirical: dict = field(default_factory=dict)
    n_kish: float = 0.0     # n efectivo de Kish (niveles de confianza)


@dataclass
class AnalysisResult:
    home: TeamBlock
    away: TeamBlock
    settings: AnalysisSettings
    markets: pd.DataFrame
    signals: pd.DataFrame
    aux: dict
    strengths: pd.DataFrame
    strength_used: bool
    strength_coverage: float
    players: pd.DataFrame
    shots: pd.DataFrame
    events: pd.DataFrame
    match_info: Optional[dict]
    referee_history: Optional[dict]
    parlays: dict
    outliers_home: pd.DataFrame
    outliers_away: pd.DataFrame
    warnings: List[str]
    generated_at: datetime
    fixture_date: Optional[datetime] = None
    days_to_fixture: dict = field(default_factory=dict)


# ----------------------------------------------------------------------------
# Pesos
# ----------------------------------------------------------------------------
def build_weights(sample: pd.DataFrame, analyzing_home: bool, settings: AnalysisSettings) -> pd.DataFrame:
    mode = settings.outlier_mode
    w_ctx = ctx.context_weights(sample, analyzing_home, settings.half_life)
    w_out = robust.outlier_weights(sample, mode)
    w = pd.Series(w_ctx.to_numpy(dtype=float) * w_out.to_numpy(dtype=float), index=sample.index)
    missing = pd.to_numeric(sample.get("stats_missing", pd.Series(0, index=sample.index)), errors="coerce").fillna(0).astype(int) == 1
    w_counts = w * np.where(missing, 0.0, 1.0)

    def pair_min(base: pd.Series, a: str, b: str) -> pd.Series:
        return pd.concat([robust.metric_weight(sample, base, a, mode), robust.metric_weight(sample, base, b, mode)], axis=1).min(axis=1)

    return pd.DataFrame(
        {
            "w": w,
            "w_counts": w_counts,
            "w_goals": pair_min(w, "goals_for", "goals_against"),
            "w_xg": pair_min(w, "xg_for", "xg_against"),
            "w_sot": robust.metric_weight(sample, w_counts, "shots_on_target_for", mode),
            "w_shots": robust.metric_weight(sample, w_counts, "total_shots_for", mode),
            "w_corners": robust.metric_weight(sample, w_counts, "corners_for", mode),
            "w_fouls": robust.metric_weight(sample, w_counts, "fouls_for", mode),
            "w_cards": robust.metric_weight(sample, w_counts, "yellow_cards_for", mode),
        },
        index=sample.index,
    )


def _prepare_team(sample: pd.DataFrame, events: pd.DataFrame, analyzing_home: bool, settings: AnalysisSettings):
    sample = robust.flag_matches(sample, events)
    sample = robust.flag_metric_outliers(sample)
    weights = build_weights(sample, analyzing_home, settings)
    sample["w_ctx"] = ctx.context_weights(sample, analyzing_home, settings.half_life).to_numpy()
    sample["w_out"] = robust.outlier_weights(sample, settings.outlier_mode).to_numpy()
    sample["w"] = weights["w"].to_numpy()
    sample["w_counts"] = weights["w_counts"].to_numpy()
    sample["rest_days"] = ctx.rest_days(sample).to_numpy()
    return sample, weights


# ----------------------------------------------------------------------------
# Orquestador
# ----------------------------------------------------------------------------
def run_analysis(
    home_id: int,
    away_id: int,
    home_name: str,
    away_name: str,
    settings: AnalysisSettings,
    game_json: Optional[dict] = None,
    fixture_date: Optional[datetime] = None,
    strength_fetcher: Optional[Callable[[int], list]] = None,
    progress_cb: ProgressCb = None,
) -> AnalysisResult:
    total_steps = 7

    def step(i: int, text: str) -> None:
        if progress_cb:
            progress_cb(i, total_steps, text)

    step(1, "Cargando muestras")
    before = pd.Timestamp(settings.before_date) if settings.before_date is not None else None
    home_raw = loaders.load_team_sample(home_id, settings.n_matches, settings.exclude_match_id, before_date=before)
    if home_raw.empty:
        raise InsufficientDataError(home_name)
    away_raw = loaders.load_team_sample(away_id, settings.n_matches, settings.exclude_match_id, before_date=before)
    if away_raw.empty:
        raise InsufficientDataError(away_name)
    home_name = home_raw["team_name"].dropna().iloc[0] if home_raw["team_name"].notna().any() else home_name
    away_name = away_raw["team_name"].dropna().iloc[0] if away_raw["team_name"].notna().any() else away_name

    match_ids = sorted(set(home_raw["match_id"].astype(int)) | set(away_raw["match_id"].astype(int)))
    events = loaders.load_events(match_ids)

    step(2, "Detectando atípicos y calculando pesos")
    home_sample, w_home = _prepare_team(home_raw, events, True, settings)
    away_sample, w_away = _prepare_team(away_raw, events, False, settings)

    step(3, "Consultando fuerza de rivales")
    strengths = pd.DataFrame(columns=st.STRENGTH_COLUMNS)
    coverage, strength_used = 0.0, False
    if settings.adjust_strength:
        opp_ids = pd.concat([home_sample["opponent_id"], away_sample["opponent_id"]]).dropna().astype(int).unique().tolist()
        names = {}
        for s in (home_sample, away_sample):
            names.update({int(k): v for k, v in zip(s["opponent_id"].fillna(-1).astype(int), s["opponent_name"]) if k != -1})
        strengths = st.get_opponent_strengths(opp_ids, names, fetcher=strength_fetcher or st.fetch_team_results)
    home_sample = st.adjust_for_opponent(home_sample, strengths)
    away_sample = st.adjust_for_opponent(away_sample, strengths)
    if settings.adjust_strength and not strengths.empty:
        coverage = min(st.strength_coverage(home_sample, w_home["w"]), st.strength_coverage(away_sample, w_away["w"]))
        strength_used = coverage >= STRENGTH_MIN_COVERAGE

    step(4, "Calculando mercados e intervalos")
    msettings = conf.MarketSettings(rho=settings.rho, adjusted=strength_used, half_life=settings.half_life, outlier_mode=settings.outlier_mode)
    markets, aux = conf.compute_all_markets(home_sample, away_sample, w_home, w_away, msettings, home_name=home_name, away_name=away_name)
    boot = conf.bootstrap_markets(home_sample, away_sample, w_home, w_away, msettings, B=settings.bootstrap_b, home_name=home_name, away_name=away_name)
    n_eff_home, n_eff_away = float(w_home["w"].sum()), float(w_away["w"].sum())
    kish_home, kish_away = conf.kish_n(w_home["w"]), conf.kish_n(w_away["w"])
    markets_all = markets
    markets = conf.attach_confidence(markets_all, boot, kish_home, kish_away)
    # Conservar las otras variantes (goles, xG, observado) para el "acuerdo entre modelos" en app y dossier.
    others = markets_all[markets_all["variant"] != "mezcla"].copy()
    if not others.empty:
        others["ranked"] = False
        markets = pd.concat([markets, others], ignore_index=True, sort=False)
    signals = conf.rank_signals(markets)

    step(5, "Armando combinadas")
    non_goal = markets[~markets["market_key"].str.split(".").str[0].isin(pl.GOAL_PERIODS)]
    count_probs = dict(zip(non_goal["market_key"], non_goal["prob"]))
    parlays = pl.build_presets(signals, aux["mats"], count_probs)

    step(6, "Jugadores, tiros y bajas")
    match_info = mi.parse_match_info(game_json) if game_json else None
    unavailable = mi.unavailable_player_ids(match_info) if match_info else set()
    probable = mi.probable_starter_ids(match_info) if match_info else set()
    referee_history = loaders.load_referee_history(match_info["referee"]) if match_info and match_info.get("referee") else None

    players_raw = loaders.load_players([home_id, away_id])
    if not players_raw.empty:
        players_raw = players_raw[players_raw["match_id"].isin(match_ids)]
    players = plr.player_rates(players_raw, settings.half_life, unavailable, probable)
    shots = loaders.load_shots([home_id, away_id])
    if not shots.empty:
        shots = plr.shots_for_map(shots[shots["match_id"].isin(match_ids)])

    step(7, "Advertencias")
    warnings: List[str] = []
    for name, sample in ((home_name, home_sample), (away_name, away_sample)):
        if len(sample) < settings.n_matches:
            warnings.append(f"Muestra de {name}: {len(sample)} de {settings.n_matches} partidos")
    if "xg" not in aux["lambdas"]["ft"]:
        warnings.append("Sin xG suficiente en la muestra: el modelo usa solo goles")
    if settings.adjust_strength:
        known = set(strengths["team_id"].astype(int)) if not strengths.empty else set()
        all_opps = set(pd.concat([home_sample["opponent_id"], away_sample["opponent_id"]]).dropna().astype(int))
        missing_opps = len(all_opps - known)
        if missing_opps:
            warnings.append(f"Sin datos de fuerza para {missing_opps} rivales")
        if not strength_used:
            warnings.append(f"Ajuste por fuerza del rival no aplicado (cobertura {coverage:.0%}, mínimo 70%)")
    if match_info is None or not match_info.get("has_lineups"):
        warnings.append("Sin información de bajas ni alineación probable")
    stats_missing_n = int((pd.to_numeric(home_sample.get("stats_missing", 0), errors="coerce").fillna(0) == 1).sum()
                          + (pd.to_numeric(away_sample.get("stats_missing", 0), errors="coerce").fillna(0) == 1).sum())
    if stats_missing_n:
        warnings.append(f"Estadísticas faltantes en {stats_missing_n} partidos (no se usan para tiros, córners, faltas ni tarjetas)")
    if min(kish_home, kish_away) < SMALL_SAMPLE_N_EFF:
        warnings.append("Muestra pequeña: todos los niveles de confianza son Baja")
    if settings.before_date is not None:
        warnings.append(f"Análisis retrospectivo: solo partidos anteriores al {pd.Timestamp(settings.before_date).strftime('%Y-%m-%d')}")

    days = {}
    if fixture_date is not None:
        days = {home_name: ctx.days_to_fixture(home_sample, fixture_date), away_name: ctx.days_to_fixture(away_sample, fixture_date)}

    return AnalysisResult(
        home=TeamBlock(home_id, home_name, home_sample, n_eff_home, len(home_sample), aux["empirical"]["home"], kish_home),
        away=TeamBlock(away_id, away_name, away_sample, n_eff_away, len(away_sample), aux["empirical"]["away"], kish_away),
        settings=settings,
        markets=markets,
        signals=signals,
        aux=aux,
        strengths=strengths,
        strength_used=strength_used,
        strength_coverage=coverage,
        players=players,
        shots=shots,
        events=events,
        match_info=match_info,
        referee_history=referee_history,
        parlays=parlays,
        outliers_home=robust.outlier_table(home_sample),
        outliers_away=robust.outlier_table(away_sample),
        warnings=warnings,
        generated_at=datetime.now(),
        fixture_date=fixture_date,
        days_to_fixture=days,
    )
