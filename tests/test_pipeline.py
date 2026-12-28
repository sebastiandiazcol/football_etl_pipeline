import pandas as pd
import pytest

from tests.test_silver_to_gold import _gold


def test_run_analysis_degrades_with_one_match(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.pipeline import AnalysisSettings, run_analysis

    res = run_analysis(
        154, 131, "Real Sociedad", "Real Madrid",
        AnalysisSettings(n_matches=10, bootstrap_b=20),
        game_json=fixture_json("game_4732607_scheduled.json"),
        strength_fetcher=lambda tid: [],
    )
    assert any("1 de 10" in w for w in res.warnings)
    assert (res.markets[res.markets.variant == "mezcla"].tier == "Baja").all()
    assert isinstance(res.signals, pd.DataFrame) and {"market_key", "prob", "p05", "p95", "tier"} <= set(res.signals.columns)
    assert res.strength_used is False and res.match_info["referee"] == "Mario Di Loreto"
    assert "Real Sociedad" in res.home.sample.team_name.tolist()


def test_run_analysis_raises_when_no_data(fresh_dbs):
    from analysis.pipeline import AnalysisSettings, InsufficientDataError, run_analysis

    with pytest.raises(InsufficientDataError) as e:
        run_analysis(1, 2, "Nadie", "Ninguno", AnalysisSettings(), strength_fetcher=lambda tid: [])
    assert e.value.team_name == "Nadie"


def test_markets_keep_model_variants_for_agreement(fixture_json, fresh_dbs):
    """La tabla de mercados conserva las variantes (goles, xG, observado) además de la mezcla con intervalo."""
    _gold(fixture_json, fresh_dbs)
    from analysis.pipeline import AnalysisSettings, run_analysis

    res = run_analysis(154, 131, "Real Sociedad", "Real Madrid", AnalysisSettings(bootstrap_b=10), strength_fetcher=lambda tid: [])
    variants = set(res.markets["variant"])
    assert {"mezcla", "goles", "empirico"} <= variants
    mez = res.markets[res.markets["variant"] == "mezcla"]
    assert "tier" in mez.columns and mez["tier"].notna().all()
    assert res.markets[res.markets["variant"] == "goles"]["market_key"].str.startswith("ft.1x2").any()


# ----------------------------------------------------------------------------- cuotas, valor, liga, árbitro

from datetime import datetime, timezone

from sqlalchemy import text

SCHEDULED_GAME = "game_4732607_scheduled.json"
KICKOFF = datetime(2026, 12, 6, 11, 30, tzinfo=timezone.utc)
TWO_HOURS_BEFORE = datetime(2026, 12, 6, 9, 30, tzinfo=timezone.utc)     # con el partido empezado no se registra nada


def _odds_result(status="ok"):
    from analysis.odds import ODDS_COLUMNS, OddsResult

    rows = [
        {"house": "Rushbet", "market_key": "ft.1x2.1", "line": float("nan"), "odd": 2.10, "implied": 1 / 2.10,
         "fair_market": 0.45, "overround": 0.05, "offer_id": 1, "criterion": "Resultado | 1", "mapped": True,
         "approx": False, "status": "OPEN"},
        {"house": "BetPlay", "market_key": "ft.btts.yes", "line": float("nan"), "odd": 1.80, "implied": 1 / 1.80,
         "fair_market": 0.53, "overround": 0.05, "offer_id": 2, "criterion": "Ambos marcan | Sí", "mapped": True,
         "approx": False, "status": "OPEN"},
    ]
    return OddsResult(status, event_id=77, event_name="Real Sociedad - Real Madrid", match_score=0.9,
                      odds=pd.DataFrame(rows, columns=ODDS_COLUMNS), fetched_at=datetime.now(timezone.utc))


def _run(fixture_json, settings=None, **kw):
    from analysis.pipeline import AnalysisSettings, run_analysis

    return run_analysis(
        154, 131, "Real Sociedad", "Real Madrid", settings or AnalysisSettings(bootstrap_b=10),
        game_json=fixture_json(SCHEDULED_GAME), strength_fetcher=lambda tid: [], **kw,
    )


def test_run_analysis_with_injected_odds(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.value import VALUE_COLUMNS

    calls = []

    def fetcher(home, away, start_utc, event_id=None, player_names=None):
        calls.append({"home": home, "away": away, "start": start_utc, "event_id": event_id, "players": player_names})
        return _odds_result()

    res = _run(fixture_json, odds_fetcher=fetcher, is_scheduled=True, match_id=4732607, competition_name="España, LaLiga",
               now=TWO_HOURS_BEFORE)
    assert res.odds is not None and res.odds.status == "ok"
    assert list(res.value.columns) == VALUE_COLUMNS and set(res.value["market_key"]) == {"ft.1x2.1", "ft.btts.yes"}
    assert list(res.blue_oceans.columns) == VALUE_COLUMNS
    assert len(calls) == 1
    # el inicio del partido llega en UTC (06:30 -05:00 -> 11:30 UTC) y con los nombres de los jugadores de la base
    assert calls[0]["start"] == datetime(2026, 12, 6, 11, 30, tzinfo=timezone.utc)
    assert calls[0]["players"] and all({"id", "name", "team_id"} <= set(p) for p in calls[0]["players"])
    assert res.is_scheduled is True and res.competition_name == "España, LaLiga"
    # programado + match_id: registro de predicciones y foto de cuotas
    from db.database import engine_gold

    with engine_gold.connect() as cn:
        logged = cn.execute(text("SELECT COUNT(*) FROM prediction_log WHERE match_id = 4732607")).scalar()
        snaps = cn.execute(text("SELECT COUNT(*) FROM odds_snapshot WHERE match_id = 4732607")).scalar()
    assert logged > 0 and snaps == 2
    assert set(res.odds_movement["market_key"]) == {"ft.1x2.1", "ft.btts.yes"}


def test_run_analysis_odds_failure_is_silent(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.value import VALUE_COLUMNS

    def boom(*a, **k):
        raise RuntimeError("sin red")

    res = _run(fixture_json, odds_fetcher=boom, is_scheduled=True)
    assert res.odds is None
    assert res.value.empty and list(res.value.columns) == VALUE_COLUMNS
    assert any("cuotas" in w.lower() for w in res.warnings)


def test_odds_status_warning_when_no_match(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    res = _run(fixture_json, odds_fetcher=lambda *a, **k: _odds_result("sin_partido"), is_scheduled=True)
    assert res.odds.status == "sin_partido" and res.value.empty
    assert any("cuotas" in w.lower() and "partido" in w.lower() for w in res.warnings)


def test_no_odds_or_log_for_finished_match(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)

    def never(*a, **k):
        raise AssertionError("no se piden cuotas para un partido no programado")

    res = _run(fixture_json, odds_fetcher=never, is_scheduled=False, match_id=4732607)
    assert res.odds is None and res.value.empty and res.is_scheduled is False
    assert not any("cuotas" in w.lower() for w in res.warnings)
    from db.database import engine_gold

    with engine_gold.connect() as cn:
        assert cn.execute(text("SELECT COUNT(*) FROM prediction_log")).scalar() == 0


def test_fetch_odds_off_skips_fetcher(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.pipeline import AnalysisSettings

    def never(*a, **k):
        raise AssertionError("fetch_odds=False")

    res = _run(fixture_json, AnalysisSettings(bootstrap_b=10, fetch_odds=False, log_prediction=False),
               odds_fetcher=never, is_scheduled=True, match_id=4732607)
    assert res.odds is None


def test_cross_league_warning_and_cap(fixture_json, fresh_dbs, monkeypatch):
    _gold(fixture_json, fresh_dbs)
    from analysis import confidence as conf
    from analysis import loaders
    from analysis.pipeline import AnalysisSettings

    real = loaders.load_team_sample

    def fake(team_id, n, exclude_match_id=None, before_date=None):
        df = real(team_id, n, exclude_match_id, before_date=before_date)
        if team_id == 131:
            df["competition_name"] = "Inglaterra, Premier League"
        return df

    monkeypatch.setattr(loaders, "load_team_sample", fake)
    caps = []
    real_attach = conf.attach_confidence

    def spy(*a, **k):
        caps.append(k.get("tier_cap"))
        return real_attach(*a, **k)

    monkeypatch.setattr(conf, "attach_confidence", spy)
    res = _run(fixture_json)
    assert any("ligas distintas" in w for w in res.warnings)
    assert caps == ["Media"]
    assert res.league["home_league"] == "España, LaLiga" and res.league["away_league"] == "Inglaterra, Premier League"
    assert res.league["cross"]["applied"] is True
    goal_fams = res.markets["family"].isin(conf.CAPPED_FAMILIES) & (res.markets["variant"] == "mezcla")
    assert not (res.markets.loc[goal_fams, "tier"] == "Alta").any()
    lam_on = res.aux["lambdas"]["ft"]["mezcla"]["lam_home"]
    off = _run(fixture_json, AnalysisSettings(bootstrap_b=10, adjust_cross_league=False))
    assert off.aux["lambdas"]["ft"]["mezcla"]["lam_home"] == pytest.approx(lam_on / res.league["cross"]["factor_home"])
    assert any("ligas distintas" in w for w in off.warnings)  # se avisa aunque no se corrija


def test_league_prior_uses_fixture_competition(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.pipeline import AnalysisSettings

    res = _run(fixture_json, competition_name="Italia, Serie A")
    assert res.league["prior"]["source"] == "tabla" and res.league["prior"]["home"] == pytest.approx(1.45)
    unknown = _run(fixture_json, competition_name="Liga Inventada")
    assert unknown.league["prior"]["source"] == "por defecto"
    assert any("por defecto" in w for w in unknown.warnings)
    off = _run(fixture_json, AnalysisSettings(bootstrap_b=10, use_league_prior=False), competition_name="Italia, Serie A")
    assert off.aux["lambdas"]["ft"]["mezcla"]["lam_home"] != pytest.approx(res.aux["lambdas"]["ft"]["mezcla"]["lam_home"])
    # sin competición del partido: liga dominante del local
    dom = _run(fixture_json)
    assert dom.league["prior_competition"] == "España, LaLiga"


def test_league_prior_uses_only_results_before_kickoff(fixture_json, fresh_dbs):
    """Con la liga completa guardada manda su promedio; lo jugado después del inicio no entra."""
    from tests.test_league_table import _g, _sync

    _gold(fixture_json, fresh_dbs)
    comp = fixture_json(SCHEDULED_GAME)["game"]["competitionId"]        # empieza el 6 de diciembre: día 113 desde el 15 de agosto
    _sync([_g(i, 1, 2, 9, 9, comp=comp) for i in range(114, 160)] + [_g(i, 1, 2, 2, 1, comp=comp) for i in range(50)], comp=comp)
    res = _run(fixture_json, competition_name="Italia, Serie A")
    assert res.league["prior"] == {"home": 2.0, "away": 1.0, "n": 50, "source": "liga completa"}


def _seed_strict_referee(name="Árbitro Estricto", matches=10, cards=(5, 4)):
    from db.database import engine_gold

    with engine_gold.begin() as cn:
        cn.execute(text("INSERT INTO dim_referee (referee_id, referee_name) VALUES (9001, :n)"), {"n": name})
        for i in range(matches):
            for team, opp, home, yf, ya in ((1, 2, 1, cards[0], cards[1]), (2, 1, 0, cards[1], cards[0])):
                cn.execute(text(
                    "INSERT INTO fact_team_match (match_id, team_id, opponent_id, referee_id, is_home, yellow_cards_for, "
                    "yellow_cards_against, red_cards_for, red_cards_against, fouls_for, fouls_against, stats_missing) "
                    "VALUES (:m, :t, :o, 9001, :h, :yf, :ya, 0, 0, 15, 15, 0)"),
                    {"m": 800000 + i, "t": team, "o": opp, "h": home, "yf": yf, "ya": ya})


def test_referee_factor_changes_card_means(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    _seed_strict_referee()
    from analysis.pipeline import AnalysisSettings

    on = _run(fixture_json, AnalysisSettings(bootstrap_b=10, manual_referee="Árbitro Estricto"))
    off = _run(fixture_json, AnalysisSettings(bootstrap_b=10, manual_referee="Árbitro Estricto", adjust_referee=False))
    mean_on = on.aux["counts"]["ft"]["cards"]["total"]["mean"]
    mean_off = off.aux["counts"]["ft"]["cards"]["total"]["mean"]
    assert mean_on > mean_off
    f = on.referee["factors"]
    assert f["cards"] > 1.0 and f["source"] == "historial" and on.referee["name"] == "Árbitro Estricto"
    assert mean_on == pytest.approx(mean_off * f["cards"])
    assert any("Árbitro Estricto" in w and "tarjetas" in w for w in on.warnings)
    assert on.aux["red_card"] == pytest.approx(min(0.6, max(0.02, off.aux["red_card"] * f["reds"])))
    red = on.markets[(on.markets["market_key"] == "count.red_card.yes") & (on.markets["variant"] == "mezcla")]
    assert red["prob"].iloc[0] == pytest.approx(on.aux["red_card"])
    # nombre del partido por defecto y referencia guardada; el historial antiguo sigue disponible
    plain = _run(fixture_json)
    assert plain.referee["name"] == "Mario Di Loreto" and plain.referee["factors"]["cards"] == 1.0
    assert "reference" in plain.referee and "profile" in plain.referee


def test_manual_referee_cards(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.pipeline import AnalysisSettings

    res = _run(fixture_json, AnalysisSettings(bootstrap_b=10, manual_referee="Nuevo", manual_referee_cards=6.5))
    assert res.referee["factors"]["source"] == "manual" and res.referee["factors"]["cards"] > 1.0


def test_player_rows_in_markets(fixture_json, fresh_dbs, monkeypatch):
    _gold(fixture_json, fresh_dbs)

    from analysis import loaders
    from analysis import match_info as mi

    real = loaders.load_players
    # con un solo partido en Gold nadie llega a 15 apariciones: se repite cada fila para que haya props
    monkeypatch.setattr(loaders, "load_players", lambda ids: pd.concat([real(ids)] * 15, ignore_index=True))
    res = _run(fixture_json)
    rows = res.markets[res.markets["market_key"].str.startswith("player.")]
    assert not rows.empty
    assert (rows["family"] == "jugadores").all() and (rows["period"] == "FT").all()
    assert (rows["ranked"] == False).all() and (rows["variant"] == "mezcla").all()  # noqa: E712
    assert rows["tier"].isin(["Media", "Baja"]).all()
    assert rows["market_key"].str.fullmatch(r"player\.(goal|sot|fouls|card)\.[a-z0-9 ]+\.[12]|player\.shots\.[a-z0-9 ]+\.[123]").all()
    assert rows["market_key"].str.fullmatch(r"player\.shots\.[a-z0-9 ]+\.3").any()
    assert not res.signals["market_key"].str.startswith("player.").any()
    # una baja no genera filas
    victim = res.players.dropna(subset=["p_sot_1"]).iloc[0]
    from analysis.odds import normalize_player

    key_part = f".{normalize_player(victim['player_name'])}."
    assert rows["market_key"].str.contains(key_part, regex=False).any()
    monkeypatch.setattr(mi, "unavailable_player_ids", lambda info: {int(victim["player_id"])})
    res2 = _run(fixture_json)
    assert not res2.markets["market_key"].str.contains(key_part, regex=False).any()


def test_new_result_fields_have_safe_defaults():
    from analysis.pipeline import AnalysisResult, AnalysisSettings, TeamBlock
    from analysis.value import VALUE_COLUMNS

    team = TeamBlock(1, "A", pd.DataFrame(), 0.0, 0)
    res = AnalysisResult(team, team, AnalysisSettings(), pd.DataFrame(), pd.DataFrame(), {}, pd.DataFrame(), False, 0.0,
                         pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), None, None, {}, pd.DataFrame(), pd.DataFrame(),
                         [], datetime.now())
    assert res.odds is None and list(res.value.columns) == VALUE_COLUMNS and res.blue_oceans.empty
    assert res.league == {} and res.referee == {} and res.splits == {} and res.absence_impact == {}
    assert res.xg_performance == {} and res.h2h.empty and res.odds_movement.empty
    assert res.competition_name is None and res.is_scheduled is False


def test_extras_attached_to_result(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    res = _run(fixture_json)
    assert len(res.h2h) == 1 and res.h2h.iloc[0]["Local"] == "Real Sociedad"
    assert set(res.splits) == {"home", "away"} and list(res.splits["home"]["Condición"]) == ["Local", "Visitante", "Total"]
    assert set(res.absence_impact) == {"home", "away"} and "goals_share" in res.absence_impact["home"]
    assert set(res.xg_performance) == {"home", "away"} and "note" in res.xg_performance["home"]
    assert res.referee_history is None or isinstance(res.referee_history, dict)


def test_kickoff_to_utc():
    from analysis.pipeline import kickoff_to_utc

    assert kickoff_to_utc("2026-12-06T06:30:00-05:00") == datetime(2026, 12, 6, 11, 30, tzinfo=timezone.utc)
    assert kickoff_to_utc("2026-12-06T11:30:00Z") == datetime(2026, 12, 6, 11, 30, tzinfo=timezone.utc)
    assert kickoff_to_utc(None) is None and kickoff_to_utc("") is None and kickoff_to_utc("mañana") is None


# ----------------------------------------------------------------------------- ronda de correcciones 1

def test_optional_blocks_degrade_to_defaults_with_traceback(fixture_json, fresh_dbs, monkeypatch, caplog):
    _gold(fixture_json, fresh_dbs)
    import logging

    from analysis import extras as ex
    from analysis import league as lg

    def boom(*a, **k):
        raise RuntimeError("fallo inesperado")

    monkeypatch.setattr(ex, "head_to_head", boom)
    monkeypatch.setattr(ex, "xg_performance", boom)
    monkeypatch.setattr(lg, "cross_league", boom)
    with caplog.at_level(logging.ERROR, logger="analysis.pipeline"):
        res = _run(fixture_json)
    assert res.h2h.empty and list(res.h2h.columns) == ex.H2H_COLUMNS
    assert res.xg_performance["home"]["diff"] is None
    assert res.league["cross"]["applied"] is False and res.league["prior"]["source"] == "por defecto"
    assert not res.markets.empty
    failed = [r for r in caplog.records if r.exc_info]
    assert {"H2H", "xG", "liga"} <= {r.args[0] for r in failed}


def test_odds_failure_logs_traceback(fixture_json, fresh_dbs, caplog):
    _gold(fixture_json, fresh_dbs)
    import logging

    def boom(*a, **k):
        raise RuntimeError("sin red")

    with caplog.at_level(logging.ERROR, logger="analysis.pipeline"):
        res = _run(fixture_json, odds_fetcher=boom, is_scheduled=True)
    assert res.odds is None
    assert any(r.exc_info and "sin red" in str(r.exc_info[1]) for r in caplog.records)


def test_unknown_dominant_league_wording(fixture_json, fresh_dbs, monkeypatch):
    _gold(fixture_json, fresh_dbs)
    from analysis import confidence as conf
    from analysis import loaders

    real = loaders.load_team_sample

    def fake(team_id, n, exclude_match_id=None, before_date=None):
        df = real(team_id, n, exclude_match_id, before_date=before_date)
        if team_id == 131:
            df["competition_name"] = "España, Copa del Rey"  # solo copa: sin liga principal
        return df

    monkeypatch.setattr(loaders, "load_team_sample", fake)
    caps = []
    real_attach = conf.attach_confidence
    monkeypatch.setattr(conf, "attach_confidence", lambda *a, **k: caps.append(k.get("tier_cap")) or real_attach(*a, **k))
    res = _run(fixture_json)
    assert res.league["away_league"] is None and caps == ["Media"]
    assert any("Liga principal no determinada para Real Madrid" in w and "Media" in w for w in res.warnings)
    assert not any("ligas distintas" in w for w in res.warnings)


def test_player_offer_key_contract(fixture_json, fresh_dbs, monkeypatch):
    """Una oferta de jugador de la casa, parseada con los nombres que pasa el pipeline, cae en una clave del modelo."""
    _gold(fixture_json, fresh_dbs)
    from analysis import loaders
    from analysis import odds

    real = loaders.load_players
    monkeypatch.setattr(loaders, "load_players", lambda ids: pd.concat([real(ids)] * 15, ignore_index=True))
    captured = {}

    def fetcher(home, away, start_utc, event_id=None, player_names=None):
        captured["names"] = player_names
        return odds.OddsResult(odds.STATUS_NO_RESPONSE)

    res = _run(fixture_json, odds_fetcher=fetcher, is_scheduled=True)
    player = res.players.dropna(subset=["p_sot_1"]).iloc[0]["player_name"]
    offer = {
        "id": 1, "criterion": {"englishLabel": "Player's shots on target", "label": "Tiros a puerta del jugador",
                               "lifetime": "FULL_TIME"},
        "betOfferType": {"englishName": "Player Occurrence Line"},
        "outcomes": [{"id": 11, "type": "OT_OVER", "line": 500, "odds": 1800, "participant": player, "status": "OPEN"}],
    }
    parsed = odds.parse_offers([offer], "Real Sociedad", "Real Madrid", "Rushbet", player_names=captured["names"])
    key = parsed["market_key"].iloc[0]
    assert key is not None and key.startswith("player.sot.")
    assert key in set(res.markets["market_key"])


# ----------------------------------------------------------------------------- fix wave: combinadas y fuerza

def _ten_match_samples(monkeypatch, tiers=None):
    """Sustituye la muestra de Gold por 10 partidos sintéticos (mismas columnas que la base, estadísticas de
    `test_confidence._synthetic_team`). `tiers` = competición por fila (1 liga por defecto)."""
    import numpy as np

    from analysis import loaders
    from tests.test_confidence import _synthetic_team

    real = loaders.load_team_sample

    def fake(team_id, n, exclude_match_id=None, before_date=None):
        base = real(team_id, n, exclude_match_id, before_date=before_date)
        seed = 1 if team_id == 154 else 2
        syn = _synthetic_team(seed, 10)
        df = pd.concat([base.iloc[[0]]] * 10, ignore_index=True)
        for col in syn.columns:
            df[col] = syn[col].to_numpy()
        df["match_id"] = 900000 + seed * 100 + np.arange(10)
        df["match_date"] = pd.date_range("2026-08-01", periods=10, freq="7D")
        df["date_key"] = df["match_date"].dt.strftime("%Y%m%d").astype(int)
        df["rank_recent"] = np.arange(9, -1, -1)
        df["opponent_id"] = 800000 + seed * 100 + np.arange(10)
        df["opponent_name"] = [f"Rival {seed}-{i}" for i in range(10)]
        names = ["España, LaLiga"] * 10
        tier = [1] * 10
        for i, (name, t) in enumerate((tiers or {}).items()):
            names[i], tier[i] = name, t
        df["competition_name"], df["competition_tier"] = names, tier
        df["competition_short"] = [n.split(",")[-1].strip() for n in names]
        return df

    monkeypatch.setattr(loaders, "load_team_sample", fake)


def test_presets_built_on_ten_match_sample(fixture_json, fresh_dbs, monkeypatch):
    """I-1: las combinadas sugeridas salen de su propio grupo (55-85%), no del top 15 de señales."""
    _gold(fixture_json, fresh_dbs)
    _ten_match_samples(monkeypatch)
    from analysis.parlays import PRESET_MAX_LEG_PROB
    from analysis.pipeline import AnalysisSettings

    res = _run(fixture_json, AnalysisSettings(bootstrap_b=30, fetch_odds=False, log_prediction=False))
    for name, n_legs in (("conservadora", 2), ("equilibrada", 3)):
        ticket = res.parlays[name]
        assert ticket is not None, name
        assert len(ticket["legs"]) == n_legs
        assert all(leg["prob"] <= PRESET_MAX_LEG_PROB for leg in ticket["legs"])
        assert len({leg["family"] for leg in ticket["legs"]}) == n_legs
        assert ticket["how"] == ("exacta" if ticket["exact"] else "vueltas")
    legs = [f"count.shots_home.{next(iter(res.aux['counts']['ft']['shots']['ou_home'])):g}.over", "ft.1x2.1"]
    mez = res.markets[res.markets["variant"] == "mezcla"]
    assert res.aux["same_match"].joint(legs, dict(zip(mez["market_key"], mez["prob"]))).how == "vueltas"
    assert res.signals["prob"].between(0.55, 0.85).all()
    assert res.signals["family"].value_counts().max() <= 3


def test_non_league_rivals_warning(fixture_json, fresh_dbs, monkeypatch):
    """I-4: con filas de copa y ajuste por fuerza encendido se avisa; sin ajuste, no."""
    _gold(fixture_json, fresh_dbs)
    _ten_match_samples(monkeypatch, tiers={"España, Copa del Rey": 2})
    from analysis.pipeline import NON_LEAGUE_STRENGTH_WARNING, AnalysisSettings

    res = _run(fixture_json, AnalysisSettings(bootstrap_b=5, fetch_odds=False, log_prediction=False))
    assert NON_LEAGUE_STRENGTH_WARNING in res.warnings
    assert res.home.sample["strength_skipped"].sum() == 1
    off = _run(fixture_json, AnalysisSettings(bootstrap_b=5, fetch_odds=False, log_prediction=False, adjust_strength=False))
    assert NON_LEAGUE_STRENGTH_WARNING not in off.warnings


def test_market_gap_guard_warning_in_result(fixture_json, fresh_dbs):
    """I-2c: si el 1X2 del modelo se aleja más de 8 puntos del mercado, el aviso llega a `result.warnings`."""
    _gold(fixture_json, fresh_dbs)
    odds = _odds_result()
    odds.odds.loc[odds.odds["market_key"] == "ft.1x2.1", "fair_market"] = 0.02
    res = _run(fixture_json, odds_fetcher=lambda *a, **k: odds, is_scheduled=True)
    assert any(w.startswith("El modelo ve a Real Sociedad") and "por encima del mercado" in w for w in res.warnings)
    assert {"opinion", "opinion_lead", "stake_quarter_kelly"} <= set(res.value.columns)


# ----------------------------------------------------------------------------- revisión final de la sección 1


def test_analysis_that_ends_after_kickoff_is_not_logged(fixture_json, fresh_dbs, monkeypatch):
    """Una exportación programada empieza antes del inicio y acaba después: lo registrado antes no se reemplaza ni se guarda
    como previa una cuota del partido en juego."""
    import time
    from datetime import timedelta

    from analysis import odds_raw
    from db.database import engine_gold

    raw = []
    monkeypatch.setattr(odds_raw, "save_raw", lambda *a, **k: raw.append(1) or 2)
    _gold(fixture_json, fresh_dbs)

    def tables():
        return [pd.read_sql(f"SELECT * FROM {t}", engine_gold) for t in ("prediction_log", "odds_snapshot")]

    def slow(*a, **k):
        time.sleep(0.1)
        return _odds_result()

    _run(fixture_json, odds_fetcher=lambda *a, **k: _odds_result(), is_scheduled=True, match_id=4732607,
         now=TWO_HOURS_BEFORE)
    before = tables()
    assert len(before[0]) and len(before[1]) and raw == [1]
    res = _run(fixture_json, odds_fetcher=slow, is_scheduled=True, match_id=4732607, now=KICKOFF - timedelta(milliseconds=50))
    after = tables()
    assert after[0].equals(before[0]) and after[1].equals(before[1]) and raw == [1]
    assert any("no se guarda en el registro" in w for w in res.warnings)


def test_retrospective_strength_only_counts_games_before_the_match(fixture_json, fresh_dbs):
    """Partido ya jugado: los resultados posteriores de los rivales no entran en su fuerza (fallo B, también sin caché)."""
    _gold(fixture_json, fresh_dbs)
    from analysis.pipeline import AnalysisSettings, run_analysis

    def games(team_id):
        return [{"id": n, "statusGroup": 4, "startTime": day, "homeCompetitor": {"id": team_id, "score": goals},
                 "awayCompetitor": {"id": 1, "score": 0}}
                for n, (day, goals) in enumerate([("2026-12-01T15:00:00-05:00", 1), ("2026-12-05T15:00:00-05:00", 9)])]

    res = run_analysis(154, 131, "Real Sociedad", "Real Madrid",
                       AnalysisSettings(bootstrap_b=5, fetch_odds=False, before_date=datetime(2026, 12, 5, 15, 0)),
                       game_json=fixture_json(SCHEDULED_GAME), strength_fetcher=games)
    assert set(res.strengths["matches_n"]) == {1} and set(res.strengths["gf_pg"]) == {1.0}
