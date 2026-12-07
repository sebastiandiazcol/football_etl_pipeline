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
