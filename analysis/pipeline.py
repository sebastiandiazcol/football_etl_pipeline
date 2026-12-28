# analysis/pipeline.py
"""Orquestador: de la capa Gold a un `AnalysisResult` listo para la UI y el dossier.

Orden: muestras → eventos → flags de atípicos → pesos → fuerza de rivales → liga y árbitro → mercados +
bootstrap + niveles → señales → combinadas → jugadores (+ filas de props) → cuotas → valor → registro →
variables extra (H2H, splits, bajas, xG) → advertencias. Sin Streamlit; la red (cuotas, fuerza) es inyectable.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from functools import partial
from typing import Callable, List, Optional

import numpy as np
import pandas as pd

from analysis import confidence as conf
from analysis import context as ctx
from analysis import count_engine as ce
from analysis import discipline_engine as dsc
from analysis import extras as ex
from analysis import league as lg
from analysis import loaders
from analysis import match_info as mi
from analysis import observed as obs
from analysis import odds as od
from analysis import parlays as pl
from analysis import player_discipline as pdis
from analysis import player_shots as pshots
from analysis import players as plr
from analysis import referee as rf
from analysis import robust
from analysis import same_match
from analysis import selection_football as sfb
from analysis import strength as st
from analysis import tracking as tr
from analysis import value as val
from analysis.text import plural
from core import mixing, quality

log = logging.getLogger(__name__)
ProgressCb = Optional[Callable[[int, int, str], None]]
STRENGTH_MIN_COVERAGE = 0.70
SMALL_SAMPLE_N_EFF = 5.0
RED_CARD_CLIP = (0.02, 0.6)
MOVEMENT_COLUMNS = ["market_key", "house", "first_odd", "last_odd", "change_pct"]
NON_LEAGUE_STRENGTH_WARNING = "Rivales de copa o de otra división no se ajustan por fuerza"
PLAYER_DISCIPLINE_FALLBACK = "Tarjeta por jugador con la fórmula anterior y sin faltas recibidas: falló el modelo nuevo (ver el registro)"
PLAYER_SHOTS_FALLBACK = "Remates y tiros a puerta por jugador con la fórmula anterior: falló el modelo nuevo (ver el registro)"
PLAYER_DISCIPLINE_NO_MATCH = ("{what} por jugador sin el ajuste del partido de hoy (modelo «jugador», el siguiente más simple): "
                              "no salió el cálculo de faltas y amarillas de los equipos")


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
    use_league_prior: bool = True        # prior de goles de la liga del partido (si no, constantes globales)
    adjust_cross_league: bool = True     # corrige λ cuando los equipos vienen de ligas de distinta fuerza
    adjust_referee: bool = True          # escala tarjetas, faltas y roja por el perfil del árbitro
    manual_referee: Optional[str] = None
    manual_referee_cards: Optional[float] = None
    fetch_odds: bool = True              # solo para partidos programados
    odds_event_id: Optional[int] = None  # elección manual del partido en la casa
    adjust_absences: bool = False        # descuenta de los goles esperados la producción de los jugadores de baja
    log_prediction: bool = True          # registro de predicciones (programado + match_id)
    count_engine: bool = True            # tiros, tiros a puerta y córners por regresión; False = promedio ponderado
    player_shots: bool = True            # remates y tiros a puerta por jugador con los minutos como rango; False = fórmula anterior
    player_discipline: bool = True       # tarjeta y faltas recibidas por jugador con su modelo; False = fórmula anterior
    # Perfil del apostador (prompt del paquete, tope de monto y, más adelante, la sección de candidatas)
    target_min_prob: float = val.TARGET_MIN_PROB
    target_odd_min: float = val.TARGET_ODD_MIN
    target_odd_max: float = val.TARGET_ODD_MAX
    target_odd_floor: float = val.TARGET_ODD_FLOOR
    max_stake_per_bet: float = val.MAX_STAKE_PER_BET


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
    odds: Optional[od.OddsResult] = None
    value: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=val.VALUE_COLUMNS))
    blue_oceans: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=val.VALUE_COLUMNS))
    league: dict = field(default_factory=dict)      # prior, prior_competition, home_league, away_league, cross, used
    referee: dict = field(default_factory=dict)     # name, profile, reference, factors, applied
    h2h: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=ex.H2H_COLUMNS))
    splits: dict = field(default_factory=dict)          # {"home": DataFrame, "away": DataFrame}
    absence_impact: dict = field(default_factory=dict)  # {"home": {...}, "away": {...}}
    xg_performance: dict = field(default_factory=dict)  # {"home": {...}, "away": {...}}
    reference: Optional[pd.DataFrame] = None      # cuotas de bwin (segunda opinión, solo informativa)
    odds_movement: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=MOVEMENT_COLUMNS))
    competition_name: Optional[str] = None
    is_scheduled: bool = False
    selections: list = field(default_factory=list)      # B3: CON VALOR / DIVERSIÓN y filtros que fallan
    quality: Optional[quality.Quality] = None           # control automático (`core.quality`)


def kickoff_to_utc(value) -> Optional[datetime]:
    """Inicio ISO de la API de estadísticas ("2026-12-06T06:30:00-05:00") -> datetime consciente en UTC.

    Un texto sin zona horaria se toma como UTC (igual que `odds.match_event`). Vacío o inválido -> None.
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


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
    sample = ctx.mark_lower_division(robust.flag_metric_outliers(sample))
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
def _strength_cache_allowed(settings: "AnalysisSettings") -> bool:
    """El caché de fuerza de rivales guarda la de hoy: un análisis retrospectivo no lo lee ni lo escribe."""
    return settings.before_date is None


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
    odds_fetcher: Optional[Callable[..., od.OddsResult]] = None,
    competition_name: Optional[str] = None,
    is_scheduled: bool = False,
    match_id: Optional[int] = None,
    kickoff_utc: Optional[datetime] = None,
    reference_fetcher: Optional[Callable[[int], pd.DataFrame]] = None,
    squad_fetcher: Optional[Callable[[List[int]], dict]] = None,
    now: Optional[datetime] = None,
) -> AnalysisResult:
    """`odds_fetcher(home, away, start_utc, event_id=..., player_names=...)` (por defecto `odds.get_odds`) solo se
    llama con `settings.fetch_odds` y partido programado. `kickoff_utc` es el inicio en UTC para emparejar con la
    casa; si falta se toma del detalle del partido (`game_json`). `now`: la hora al empezar (por defecto, la del reloj)."""
    total_steps = 8
    begun, clock = kickoff_to_utc(now) or datetime.now(timezone.utc), time.monotonic()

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
    match_info = mi.parse_match_info(game_json) if game_json else None

    step(2, "Detectando atípicos y calculando pesos")
    home_sample, w_home = _prepare_team(home_raw, events, True, settings)
    away_sample, w_away = _prepare_team(away_raw, events, False, settings)

    step(3, "Consultando fuerza de rivales")
    strengths = pd.DataFrame(columns=st.STRENGTH_COLUMNS)
    coverage, strength_used = 0.0, False
    if settings.adjust_strength:
        opp_ids, names = st.rivals_by_priority(home_sample, away_sample), {}
        for s in (home_sample, away_sample):
            names.update({int(k): v for k, v in zip(s["opponent_id"].fillna(-1).astype(int), s["opponent_name"]) if k != -1})
        fetcher = strength_fetcher or st.fetch_team_results
        strengths = st.get_opponent_strengths(
            opp_ids, names, use_cache=_strength_cache_allowed(settings),
            fetcher=fetcher if before is None else lambda team_id: st.results_before(fetcher(team_id), before))
    home_sample = st.adjust_for_opponent(home_sample, strengths)
    away_sample = st.adjust_for_opponent(away_sample, strengths)
    if settings.adjust_strength and not strengths.empty:
        coverage = min(st.strength_coverage(home_sample, w_home["w"]), st.strength_coverage(away_sample, w_away["w"]))
        strength_used = coverage >= STRENGTH_MIN_COVERAGE

    step(4, "Liga y árbitro")
    league = _guard("liga", lambda: _league_block(home_sample, away_sample, w_home, w_away, competition_name, settings,
                                                    (match_info or {}).get("competition_id"),
                                                    kickoff_utc or kickoff_to_utc((match_info or {}).get("start_time"))),
                    lambda: _default_league(competition_name, settings))
    cross = league["cross"]
    priors = lg.period_priors(league["prior"]) if settings.use_league_prior else None
    lam_factors = ((cross["factor_home"], cross["factor_away"])
                   if settings.adjust_cross_league and cross["applied"] else (1.0, 1.0))
    tier_cap = "Media" if cross["differs"] else None
    absence_factors = (1.0, 1.0)
    if settings.adjust_absences and match_info:
        def _absence_factors():
            raw = loaders.load_players([home_id, away_id])
            raw = raw[raw["match_id"].isin(match_ids)] if not raw.empty else raw
            out_ids = mi.unavailable_player_ids(match_info)
            return tuple(ex.absence_lambda_factor(ex.absence_impact(raw, out_ids, tid)) for tid in (home_id, away_id))
        absence_factors = _guard("bajas en goles esperados", _absence_factors, lambda: (1.0, 1.0))
        lam_factors = (lam_factors[0] * absence_factors[0], lam_factors[1] * absence_factors[1])
    referee = _guard("árbitro", lambda: _referee_block(settings, match_info, competition_name or league["home_league"]),
                     lambda: _default_referee(settings, match_info))
    factors = referee["factors"]
    mean_factors = {"cards": factors["cards"], "fouls": factors["fouls"]} if settings.adjust_referee else None

    step(5, "Calculando mercados e intervalos")
    # Liga, para el motor, es que los dos equipos vengan de la misma liga: si no, el partido es de copa o internacional
    # aunque el torneo tenga un nombre que `competition_tier` no reconoce («Mundial de Clubes»).
    tier = 3 if cross["differs"] else ctx.competition_tier(competition_name) if competition_name else 1
    engine = None
    if settings.count_engine:
        engine = _guard("motor de conteos", lambda: ce.build(home_sample, away_sample, tier),
                        lambda: ce.CountEngine(skipped=dict.fromkeys(ce.FAMILIES, "falló el cálculo nuevo")))
    msettings = conf.MarketSettings(rho=settings.rho, adjusted=strength_used, half_life=settings.half_life,
                                    outlier_mode=settings.outlier_mode, priors=priors, lam_factors=lam_factors,
                                    mean_factors=mean_factors, tier_cap=tier_cap, count_engine=engine)
    markets, aux = conf.compute_all_markets(home_sample, away_sample, w_home, w_away, msettings, home_name=home_name, away_name=away_name)

    def _simple_prob():                 # «promedio simple»: partidos oficiales al mismo peso y sin regresión (otra opinión)
        ms, _ = conf.compute_all_markets(home_sample, away_sample, sfb.simple_weights(home_sample, w_home),
                                         sfb.simple_weights(away_sample, w_away), replace(msettings, count_engine=None),
                                         home_name=home_name, away_name=away_name)
        mz = ms[ms["variant"] == "mezcla"]
        return dict(zip(mz["market_key"], pd.to_numeric(mz["prob"], errors="coerce")))
    aux["simple_prob"], aux["count_engine"] = _guard("promedio simple", _simple_prob, lambda: {}), engine
    if settings.adjust_referee and aux.get("red_card") is not None and factors["reds"] != 1.0:
        red = float(np.clip(aux["red_card"] * factors["reds"], *RED_CARD_CLIP))
        aux["red_card"] = red
        markets.loc[markets["market_key"] == "count.red_card.yes", "prob"] = red
        markets.loc[markets["market_key"] == "count.red_card.no", "prob"] = 1.0 - red
        for key in ("count.red_card.yes", "count.red_card.no"):
            sel = markets["market_key"] == key
            markets.loc[sel, "fair_odd"] = markets.loc[sel, "prob"].map(conf.fair_odd)
    boot = conf.bootstrap_markets(home_sample, away_sample, w_home, w_away, msettings, B=settings.bootstrap_b, home_name=home_name, away_name=away_name)
    n_eff_home, n_eff_away = float(w_home["w"].sum()), float(w_away["w"].sum())
    kish_home, kish_away = conf.kish_n(w_home["w"]), conf.kish_n(w_away["w"])
    markets_all = markets
    markets = conf.attach_confidence(markets_all, boot, kish_home, kish_away, tier_cap=tier_cap)
    # Conservar las otras variantes (goles, xG, observado) para el "acuerdo entre modelos" en app y dossier.
    others = markets_all[markets_all["variant"] != "mezcla"].copy()
    if not others.empty:
        others["ranked"] = False
        markets = pd.concat([markets, others], ignore_index=True, sort=False)
    signals = conf.rank_signals(markets)

    step(6, "Jugadores, tiros y bajas")
    unavailable = mi.unavailable_player_ids(match_info) if match_info else set()
    probable = mi.probable_starter_ids(match_info) if match_info else set()
    doubtful = mi.doubtful_player_ids(match_info) if match_info else set()
    lineup_by_team = {tid: mi.lineup_status(match_info, tid) for tid in (home_id, away_id)} if match_info else {}
    referee_history = loaders.load_referee_history(match_info["referee"]) if match_info and match_info.get("referee") else None

    players_raw = loaders.load_players([home_id, away_id])
    if not players_raw.empty:
        players_raw = players_raw[players_raw["match_id"].isin(match_ids)]
    team_factors = _guard("ajuste de jugadores por rival", lambda: _player_team_factors(
        aux, ((home_id, home_sample, "home"), (away_id, away_sample, "away"))), lambda: {})
    if match_info and not players_raw.empty:            # no convocados: solo con alineación oficial (se deducen)
        known = {int(t): set(g["player_id"].astype(int)) for t, g in players_raw.groupby("team_id")}
        unavailable = unavailable | mi.not_called_up_ids(match_info, known)
    players = plr.player_rates(players_raw, settings.half_life, unavailable, probable, team_factors=team_factors,
                               doubtful_ids=doubtful, lineup_by_team=lineup_by_team)
    discipline_notes: List[str] = []
    if settings.player_discipline and not players.empty:
        players, discipline_notes = _guard(
            "tarjeta y faltas recibidas por jugador",
            lambda: _player_discipline(settings, players, players_raw, home_sample, away_sample, tier, referee),
            lambda: (players, [PLAYER_DISCIPLINE_FALLBACK]))
    if settings.player_shots and not players.empty:
        players, shot_notes = _guard("remates y tiros a puerta por jugador", lambda: (pshots.for_match(players, players_raw), []),
                                     lambda: (players, [PLAYER_SHOTS_FALLBACK]))
        discipline_notes = discipline_notes + shot_notes
    prop_rows = plr.player_market_rows(players)
    if not prop_rows.empty:
        markets = pd.concat([markets, prop_rows], ignore_index=True, sort=False)
    shots = loaders.load_shots([home_id, away_id])
    if not shots.empty:
        shots = plr.shots_for_map(shots[shots["match_id"].isin(match_ids)])

    step(7, "Armando combinadas")
    aux["same_match"] = _guard("combinadas del mismo partido", lambda: same_match.from_analysis(aux, players, home_id, away_id), lambda: None)
    parlays = build_parlays(markets, aux)

    step(8, "Cuotas, valor y advertencias")
    warnings: List[str] = []
    odds_result: Optional[od.OddsResult] = None
    if settings.fetch_odds and is_scheduled:
        kickoff = kickoff_utc if kickoff_utc is not None else kickoff_to_utc((match_info or {}).get("start_time"))
        player_names = _guard("plantillas", lambda: _roster(players_raw, home_id, away_id, home_name, away_name, squad_fetcher),
                              lambda: [])
        fetcher = odds_fetcher or partial(od.get_odds, competition=competition_name)
        try:
            odds_result = fetcher(home_name, away_name, kickoff, event_id=settings.odds_event_id, player_names=player_names)
        except Exception:  # noqa: BLE001 - la red nunca rompe el análisis
            log.exception("Fallo al consultar cuotas de %s vs %s", home_name, away_name)
            odds_result = None
            warnings.append("Cuotas: error al consultar Rushbet / BetPlay; el análisis sigue sin cuotas")
        else:
            if match_id is not None and (odds_result is None or odds_result.status != od.STATUS_OK):
                failed = odds_result                    # última cuota guardada, solo si sigue siendo reciente
                odds_result = _guard("cuotas guardadas", lambda: od.use_saved(failed, tr.odds_history(int(match_id)), kickoff),
                                     lambda: failed)
            detail = od.missing_text(odds_result)
            detail = f" ({detail})" if detail else ""
            if odds_result is None:
                warnings.append("Cuotas: las casas no devolvieron información; el análisis sigue sin cuotas")
            elif odds_result.status == od.STATUS_NO_MATCH:
                warnings.append("Cuotas: no se encontró el partido en Rushbet / BetPlay (se puede elegir a mano en la pestaña de cuotas)" + detail)
            elif odds_result.status != od.STATUS_OK:
                warnings.append(f"Cuotas: Rushbet / BetPlay no respondieron{detail}; el análisis sigue sin cuotas")
            elif getattr(odds_result, "saved", False):
                warnings.append(f"Cuotas: la consulta de ahora falló{detail}; se usa la última cuota guardada. "
                                "Confirma la cuota en la casa antes de apostar")
            elif getattr(odds_result, "missing", None):
                warnings.append(f"Cuotas: falta una casa{detail}")
    has_odds = odds_result is not None and odds_result.status == od.STATUS_OK
    reference = None
    if reference_fetcher and settings.fetch_odds and is_scheduled and match_id is not None:
        reference = _guard("cuotas de bwin", lambda: reference_fetcher(int(match_id)), lambda: None)
    start = kickoff_utc if kickoff_utc is not None else kickoff_to_utc((match_info or {}).get("start_time"))
    weights = (_guard("peso del modelo", lambda: mixing.weights("football", start or datetime.now(timezone.utc), tr.evidence_rows()),
                      lambda: {}) if has_odds else {})
    aux["weights"], aux["match_id"] = weights, match_id
    value = (val.value_table(markets, odds_result.odds, home_name=home_name, away_name=away_name,
                             max_stake=settings.max_stake_per_bet, weights=weights) if has_odds
             else pd.DataFrame(columns=val.VALUE_COLUMNS))
    if not value.empty:
        value = _guard("frecuencia observada",
                       lambda: val.attach_observed(value, obs.observed_frequencies(value["market_key"], home_sample, away_sample)),
                       lambda: value)
    blue = val.blue_oceans(value)
    warnings += val.value_guard(value)["warnings"]
    if not value.empty:
        prop_keys = [k for k in value["market_key"].astype(str) if k.startswith("player.")]
        aux["player_obs"] = _guard("observado de jugadores",
                                   lambda: sfb.player_observed(players_raw, prop_keys, home_id), lambda: {})
    if not value.empty and value["approx"].any():
        warnings.append("Tarjetas: el modelo cuenta amarilla 1 y roja 2; confirma que la casa liquida igual. "
                        "La comparación se trata como aproximada y nunca se marca como valor firme")

    movement = pd.DataFrame(columns=MOVEMENT_COLUMNS)
    logging_on = settings.log_prediction and is_scheduled and match_id is not None
    if logging_on and start is not None and begun + timedelta(seconds=time.monotonic() - clock) >= start:
        logging_on = False                          # ni reemplaza lo registrado antes del inicio ni guarda cuotas en vivo
        warnings.append("El partido ya había empezado al terminar el cálculo: este análisis no se guarda en el registro")
    if logging_on:
        if has_odds and odds_result.names:
            from core import name_store

            name_store.save("football", (home_id, away_id), odds_result.names.values())
        try:
            tr.log_predictions(int(match_id), fixture_date, home_name, away_name, markets, value, True, model_version())
            if has_odds:
                tr.log_odds_snapshot(int(match_id), odds_result.odds)
            tr.log_reference(int(match_id), reference)
        except Exception:  # noqa: BLE001 - el registro nunca rompe el análisis
            log.exception("Fallo al guardar el registro de predicciones del partido %s", match_id)
            warnings.append("No se pudo guardar el registro de predicciones de este partido")
        if has_odds:                                # respuesta completa de las casas, para repetir la prueba
            from analysis import odds_raw

            _guard("respuesta completa de cuotas", lambda: odds_raw.save_raw("football", int(match_id), odds_result,
                                                       start), lambda: 0)
    if settings.log_prediction and is_scheduled and match_id is not None:
        movement = _guard("movimiento de cuotas", lambda: tr.odds_movement(int(match_id)),
                          lambda: pd.DataFrame(columns=MOVEMENT_COLUMNS))

    h2h = _guard("H2H", lambda: ex.head_to_head(home_id, away_id, before_date=before),
                 lambda: pd.DataFrame(columns=ex.H2H_COLUMNS))
    empty_splits = lambda: pd.DataFrame(columns=ex.SPLIT_COLUMNS)  # noqa: E731
    empty_absence = lambda: {"players": [], "goals_share": None, "xg_share": None, "minutes_share": None}  # noqa: E731
    empty_xg = lambda: {"goals": None, "xg": None, "diff": None, "matches": 0, "note": "Sin datos de xG."}  # noqa: E731
    splits = {"home": _guard("splits", lambda: ex.splits(home_sample, w_home["w"]), empty_splits),
              "away": _guard("splits", lambda: ex.splits(away_sample, w_away["w"]), empty_splits)}
    marked = absence_ids(match_info)
    absence = {"home": _guard("bajas", lambda: ex.absence_impact(players_raw, marked, home_id), empty_absence),
               "away": _guard("bajas", lambda: ex.absence_impact(players_raw, marked, away_id), empty_absence)}
    for side, factor in zip(("home", "away"), absence_factors):
        absence[side]["lam_factor"] = float(factor)
        absence[side]["applied"] = bool(settings.adjust_absences)
    xg_perf = {"home": _guard("xG", lambda: ex.xg_performance(home_sample), empty_xg),
               "away": _guard("xG", lambda: ex.xg_performance(away_sample), empty_xg)}

    for name, sample in ((home_name, home_sample), (away_name, away_sample)):
        if len(sample) < settings.n_matches:
            warnings.append(f"Muestra de {name}: {len(sample)} de {settings.n_matches} partidos")
    if "xg" not in aux["lambdas"]["ft"]:
        warnings.append("Sin xG suficiente en la muestra: el modelo usa solo goles")
    if engine is not None and engine.skipped:
        warnings.append(engine.note())
    if settings.adjust_strength:
        known = set(strengths["team_id"].astype(int)) if not strengths.empty else set()
        all_opps = set(pd.concat([home_sample["opponent_id"], away_sample["opponent_id"]]).dropna().astype(int))
        missing_opps = len(all_opps - known)
        if missing_opps:
            warnings.append(f"Sin datos de fuerza para {plural(missing_opps, 'rival', 'rivales')}")
        if any(s.get("strength_skipped", pd.Series(dtype=bool)).astype(bool).any() for s in (home_sample, away_sample)):
            warnings.append(NON_LEAGUE_STRENGTH_WARNING)
        if not strength_used:
            warnings.append(f"Ajuste por fuerza del rival no aplicado (cobertura {coverage:.0%}, mínimo 70%)")
    warnings += _league_warnings(league, settings, home_name, away_name)
    if settings.adjust_referee and factors["source"] != "sin datos":
        warnings.append(
            f"Árbitro {referee['name'] or 'manual'}: tarjetas ×{factors['cards']:.2f}, faltas ×{factors['fouls']:.2f}, "
            f"expulsión ×{factors['reds']:.2f} ({factors['source']}, n = {factors['n']})")
    warnings += discipline_notes
    if match_info is None or not match_info.get("has_lineups"):
        warnings.append("Sin información de bajas ni alineación probable")
    stats_missing_n = int((pd.to_numeric(home_sample.get("stats_missing", 0), errors="coerce").fillna(0) == 1).sum()
                          + (pd.to_numeric(away_sample.get("stats_missing", 0), errors="coerce").fillna(0) == 1).sum())
    if stats_missing_n:
        warnings.append(f"Estadísticas faltantes en {plural(stats_missing_n, 'partido', 'partidos')} (no se usan para tiros, córners, faltas ni tarjetas)")
    excluded = _guard("controles de datos", lambda: data_check_note(loaders.load_data_checks(match_ids)), lambda: None)
    if excluded:
        warnings.append(excluded)
    if min(kish_home, kish_away) < SMALL_SAMPLE_N_EFF:
        warnings.append("Muestra pequeña: todos los niveles de confianza son Baja")
    if settings.before_date is not None:
        warnings.append(f"Análisis retrospectivo: solo partidos anteriores al {pd.Timestamp(settings.before_date).strftime('%Y-%m-%d')}")

    days = {}
    if fixture_date is not None:
        days = {home_name: ctx.days_to_fixture(home_sample, fixture_date), away_name: ctx.days_to_fixture(away_sample, fixture_date)}

    result = AnalysisResult(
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
        odds=odds_result,
        value=value,
        blue_oceans=blue,
        league=league,
        referee=referee,
        h2h=h2h,
        splits=splits,
        absence_impact=absence,
        xg_performance=xg_perf,
        odds_movement=movement,
        reference=reference,
        competition_name=competition_name,
        is_scheduled=bool(is_scheduled),
    )
    result.selections = _guard("columnas CON VALOR / DIVERSIÓN", lambda: sfb.selection_rows(result), lambda: [])
    checks = sfb.quality_checks(result, start)
    if is_scheduled and settings.log_prediction and match_id is not None:
        from analysis.sample_guard import football_drops

        checks.sample_drops = football_drops(result, now)
    result.quality, result.selections = quality.review(checks, result.selections, now)
    if settings.log_prediction and is_scheduled and match_id is not None and has_odds:
        kick = kickoff_utc if kickoff_utc is not None else kickoff_to_utc((match_info or {}).get("start_time"))
        if kick is not None:
            from analysis import selection_log as slog

            _guard("registro de selecciones", lambda: slog.record_selections(
                int(match_id), kick, home_name, away_name, result.selections, odds_result.fetched_at,
                model_version()), lambda: 0)
    return result


def model_version() -> str:
    return str(sfb.football_cfg().raw.get("dossier", {}).get("model_version", "sin versión"))


RECENT_TEAM_GAMES = 5


def _roster(players_raw: pd.DataFrame, home_id: int, away_id: int, home_name: str, away_name: str, squad_fetcher) -> list:
    """Jugadores de los dos equipos (también las bajas) para emparejar los nombres de las casas."""
    from core import name_store
    from core.squads import roster

    saved = []
    if players_raw is not None and not players_raw.empty:
        for tid, g in players_raw.groupby("team_id"):
            dates = sorted(g["match_date"].dropna().unique())[-RECENT_TEAM_GAMES:]
            for (pid, name), p in g.groupby(["player_id", "player_name"]):
                position = next((x for x in p.get("position_name", pd.Series(dtype=object)) if isinstance(x, str)), None)
                saved.append(dict(id=int(pid), name=str(name), team_id=int(tid), position=position,
                                  last=str(p["match_date"].max()), recent=bool(dates) and p["match_date"].max() >= dates[0]))
    squads = squad_fetcher([home_id, away_id]) if squad_fetcher else {}
    people = roster(saved, squads, {int(home_id): home_name, int(away_id): away_name})
    if squad_fetcher:                                     # con red: también las equivalencias ya guardadas
        aliases: dict = {}
        for house_key, row in name_store.load("football", (home_id, away_id)).items():
            aliases.setdefault(row["player_id"], []).append(house_key)
        people = [{**p, "aliases": aliases.get(p["id"], [])} for p in people]
    return people


def absence_ids(match_info: Optional[dict]) -> set:
    """Bajas para «Peso de las bajas»: solo las que la API marca en la lista del partido (lesión o sanción), que son
    de la plantilla actual. Los no convocados deducidos del historial pueden ser jugadores que ya se fueron."""
    return mi.unavailable_player_ids(match_info) if match_info else set()


PRESET_POOL_TOP = 500


def _player_team_factors(aux: dict, teams) -> dict:
    """Factor por rival y sede de cada equipo para las tasas de jugador (ver `players.team_factors_from_model`)."""
    lam = aux["lambdas"]["ft"]["mezcla"]
    counts = (aux.get("counts") or {}).get("ft") or {}
    out = {}
    for team_id, sample, side in teams:
        kinds = ("shots", "sot", "fouls", "cards")
        means = {kind: (counts.get(kind) or {}).get(side, {}).get("mean") for kind in kinds}
        own = {kind: (counts.get(kind) or {}).get(side, {}).get("for_mean") for kind in kinds}
        out[int(team_id)] = plr.team_factors_from_model(team_id, sample, float(lam[f"lam_{side}"]), means, own)
    return out


def build_parlays(markets: pd.DataFrame, aux: dict) -> dict:
    """Combinadas sugeridas desde su propio grupo de candidatos, no desde el top de Señales: filas mezcla rankeadas, un
    lado por mercado, probabilidad entre 55% y el tope de pata (85%), un mercado por grupo y sin corte de top; luego
    `build_presets` elige familias distintas por P05."""
    pool = conf.rank_signals(markets, lower=conf.SIGNAL_WINDOW[0], upper=pl.PRESET_MAX_LEG_PROB, top=PRESET_POOL_TOP,
                             max_per_group=1, max_per_family=None)
    mez = markets[markets["variant"] == "mezcla"]
    return pl.build_presets(pool, aux["mats"], dict(zip(mez["market_key"], mez["prob"])), aux.get("same_match"))


# ----------------------------------------------------------------------------
# Liga, árbitro y bloques opcionales
# ----------------------------------------------------------------------------
def _guard(what: str, fn: Callable, default: Callable):
    """Ejecuta un bloque opcional; ante cualquier fallo registra la traza y devuelve `default()`."""
    try:
        return fn()
    except Exception:  # noqa: BLE001 - un bloque accesorio nunca rompe el análisis
        log.exception("Fallo en el bloque '%s' del análisis; se usa el valor vacío", what)
        return default()


def _player_discipline(settings: AnalysisSettings, players: pd.DataFrame, players_raw: pd.DataFrame, home_sample: pd.DataFrame,
                       away_sample: pd.DataFrame, tier: int, referee: dict) -> tuple:
    """(tabla de jugadores con la tarjeta y las faltas recibidas de `analysis.player_discipline`, avisos).

    Lo que se espera de cada equipo hoy sale del motor de faltas y tarjetas (`analysis.discipline_engine`) con las mismas
    muestras del análisis y el árbitro. Si ese motor falla o no le alcanza la muestra, los jugadores quedan con el modelo
    sin partido y se avisa."""
    def expected_today() -> dict:
        rows = rf._rows()                                      # un partido pasado solo ve árbitros de días anteriores
        if settings.before_date is not None:
            rows = rows[pd.to_numeric(rows["date_key"], errors="coerce") < int(pd.Timestamp(settings.before_date).strftime("%Y%m%d"))]
        if settings.exclude_match_id is not None:
            rows = rows[pd.to_numeric(rows["match_id"], errors="coerce") != int(settings.exclude_match_id)]
        name = referee.get("name") if settings.adjust_referee else None
        return dsc.build(home_sample, away_sample, tier, name, rows).player_context()

    out = pdis.for_match(players, players_raw, _guard("faltas y amarillas esperadas de cada equipo", expected_today, lambda: None))
    alone = [what for what, col in (("Tarjeta", "card_model"), ("faltas recibidas", "fouled_model"))
             if out[col].notna().any() and not out[col].dropna().str.startswith(pdis.MATCH_MODEL).all()]
    notes = [PLAYER_DISCIPLINE_NO_MATCH.format(what=" y ".join(alone).capitalize())] if alone else []
    return out, notes


def _default_league(competition_name: Optional[str], settings: AnalysisSettings) -> dict:
    prior = {"home": lg.DEFAULT_PRIOR[0], "away": lg.DEFAULT_PRIOR[1], "source": "por defecto", "n": 0}
    cross = {"differs": False, "factor_home": 1.0, "factor_away": 1.0, "applied": False,
             "strength_home": None, "strength_away": None, "note": ""}
    return {"prior": prior, "prior_competition": competition_name, "home_league": None, "away_league": None,
            "cross": cross, "used": bool(settings.use_league_prior)}


def _default_referee(settings: AnalysisSettings, match_info: Optional[dict]) -> dict:
    name = (settings.manual_referee or "").strip() or (match_info or {}).get("referee")
    return {"name": name, "profile": None, "reference": {**rf.REF_DEFAULTS, "source": "por defecto"},
            "factors": {"cards": 1.0, "fouls": 1.0, "reds": 1.0, "source": "sin datos", "n": 0},
            "applied": bool(settings.adjust_referee)}


def _league_block(home_sample, away_sample, w_home, w_away, competition_name, settings, competition_id=None,
                  before_utc=None) -> dict:
    """Prior de la competición del partido (o de la liga dominante del local) y comparación entre ligas."""
    home_league = lg.dominant_league(home_sample, w_home["w"])
    away_league = lg.dominant_league(away_sample, w_away["w"])
    prior_competition = competition_name or home_league
    return {
        "prior": lg.league_prior(prior_competition, before_date=settings.before_date,
                                 competition_id=competition_id if competition_name else None, before_utc=before_utc),
        "prior_competition": prior_competition,
        "home_league": home_league,
        "away_league": away_league,
        "cross": lg.cross_league(home_league, away_league),
        "used": bool(settings.use_league_prior),
    }


def _referee_block(settings: AnalysisSettings, match_info: Optional[dict], competition_name: Optional[str]) -> dict:
    name = (settings.manual_referee or "").strip() or (match_info or {}).get("referee")
    profile = rf.referee_profile(name)
    reference = rf.reference_means(competition_name)
    factors = rf.referee_factors(profile, reference, settings.manual_referee_cards)
    return {"name": name, "profile": profile, "reference": reference, "factors": factors,
            "applied": bool(settings.adjust_referee)}


CHECK_LABELS = {"mitades": "mitades", "jugadores": "jugadores", "minutos": "minutos",
                "tiro_repetido": "tiros repetidos", "evento_repetido": "eventos repetidos"}


def data_check_note(checks: pd.DataFrame) -> Optional[str]:
    """Aviso con lo que los controles de datos sacaron de la muestra; None si no sacaron nada."""
    out = checks[checks["check"].isin(list(CHECK_LABELS))]
    if out.empty:
        return None
    n = out["check"].value_counts()
    parts = ", ".join(f"{label} {n[name]}" for name, label in CHECK_LABELS.items() if name in n)
    return (f"Control de datos: {plural(len(out), 'estadística excluida', 'estadísticas excluidas')} en "
            f"{plural(out['match_id'].nunique(), 'partido', 'partidos')} de la muestra ({parts})")


def _league_warnings(league: dict, settings: AnalysisSettings, home_name: str = "local",
                     away_name: str = "visitante") -> List[str]:
    out: List[str] = []
    prior, cross = league["prior"], league["cross"]
    if settings.use_league_prior and prior.get("source") == "por defecto":
        comp = league.get("prior_competition") or "sin competición"
        out.append(f"Promedio de goles de la liga no reconocido ({comp}): se usa el prior por defecto "
                   f"({prior['home']:.2f} local / {prior['away']:.2f} visitante)")
    if cross["differs"] and (league["home_league"] is None or league["away_league"] is None):
        unknown = [n for n, lg_name in ((home_name, league["home_league"]), (away_name, league["away_league"]))
                   if lg_name is None]
        out.append(f"Liga principal no determinada para {' y '.join(unknown)}: sin corrección entre ligas. "
                   "Confianza de los mercados de goles limitada a Media")
    elif cross["differs"]:
        leagues = f"{league['home_league']} y {league['away_league']}"
        if cross["applied"] and settings.adjust_cross_league:
            detail = (f"goles corregidos (local ×{cross['factor_home']:.2f}, visitante ×{cross['factor_away']:.2f}); "
                      "córners, tarjetas y demás conteos sin corregir")
        elif cross["applied"]:
            detail = "corrección desactivada en los ajustes"
        else:
            detail = cross.get("note") or "sin corrección"
        out.append(f"Equipos de ligas distintas ({leagues}): {detail}. Confianza de los mercados de goles limitada a Media")
    return out
