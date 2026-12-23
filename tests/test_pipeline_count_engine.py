"""El motor de conteos dentro del análisis completo: cuándo se usa, qué dice cuando no, y que nunca rompe nada."""
import pytest

from tests.test_pipeline import _gold, _run

LEAGUE_NAME = "España, LaLiga"


@pytest.fixture
def match(fixture_json, fresh_dbs, monkeypatch):
    """Partido con 12 partidos por equipo: la base de prueba trae uno, los demás son copias con otros datos."""
    _gold(fixture_json, fresh_dbs)
    import numpy as np
    import pandas as pd

    from analysis import loaders

    real = loaders.load_team_sample

    def many(team_id, n, exclude_match_id=None, before_date=None):
        one, rng = real(team_id, n, exclude_match_id, before_date=before_date).iloc[:1], np.random.default_rng(int(team_id))
        df = pd.concat([one] * 12, ignore_index=True)
        df["rank_recent"], df["opponent_id"] = np.arange(12)[::-1], np.arange(12) + 9000 + 100 * (team_id % 7)
        df["match_id"], df["is_home"] = np.arange(12) + 1000 * team_id, np.arange(12) % 2
        for col, mean in (("total_shots", 13), ("shots_on_target", 5), ("corners", 5)):
            for side in ("for", "against"):
                df[f"{col}_{side}"] = rng.poisson(mean, 12)
        df["stats_missing"] = 0
        return df

    monkeypatch.setattr(loaders, "load_team_sample", many)
    return fixture_json


def _settings(**kw):
    from analysis.pipeline import AnalysisSettings

    return AnalysisSettings(bootstrap_b=10, log_prediction=False, fetch_odds=False, **kw)


def _sources(res):
    return {family: block["source"] for family, block in res.aux["counts"]["ft"].items()}


def test_league_match_uses_the_engine_for_three_families(match):
    res = _run(match, _settings(), competition_name=LEAGUE_NAME)
    assert _sources(res) == {"sot": "regresión", "shots": "regresión", "corners": "regresión", "fouls": "promedio", "cards": "promedio"}
    assert res.aux["count_engine"].skipped == {} and not any("promedio de siempre" in w for w in res.warnings)


@pytest.mark.parametrize("name", ["Europa, UEFA Champions League", "España, Copa del Rey", "Amistoso de clubes"])
def test_other_tournaments_keep_the_average_and_say_it(match, name):
    res = _run(match, _settings(), competition_name=name)
    assert set(_sources(res).values()) == {"promedio"}
    assert [w for w in res.warnings if w.startswith("Remates, tiros a puerta y córners con el promedio de siempre")]


def test_engine_can_be_turned_off_and_then_counts_are_those_of_before(match):
    on, off = (_run(match, _settings(count_engine=e), competition_name=LEAGUE_NAME) for e in (True, False))
    assert set(_sources(off).values()) == {"promedio"} and not any("promedio de siempre" in w for w in off.warnings)
    a, b = (r.markets[r.markets["variant"] == "mezcla"].set_index("market_key")["prob"] for r in (on, off))
    same = [k for k in b.index if not k.startswith(("count.shots", "count.sot", "count.corners", "player."))]
    assert len(same) > 200 and (a[same] == b[same]).all()
    assert (a.reindex(b.index) - b).abs().max() > 0.01


def test_simple_average_stays_an_independent_opinion(match):
    on, off = (_run(match, _settings(count_engine=e), competition_name=LEAGUE_NAME) for e in (True, False))
    assert on.aux["simple_prob"] and on.aux["simple_prob"] == off.aux["simple_prob"]


def test_a_broken_engine_does_not_break_the_analysis(match, monkeypatch):
    from analysis import count_engine

    def boom(*a, **k):
        raise RuntimeError("inesperado")

    monkeypatch.setattr(count_engine, "build", boom)
    res = _run(match, _settings(), competition_name=LEAGUE_NAME)
    assert set(_sources(res).values()) == {"promedio"}
    assert [w for w in res.warnings if w.startswith("Remates, tiros a puerta y córners con el promedio de siempre")]


def test_teams_from_different_leagues_are_not_a_league_match(match, monkeypatch):
    from analysis import loaders

    many = loaders.load_team_sample

    def other_league(team_id, *a, **k):
        df = many(team_id, *a, **k)
        return df.assign(competition_name="Inglaterra, Premier League") if team_id == 131 else df

    monkeypatch.setattr(loaders, "load_team_sample", other_league)
    assert set(_sources(_run(match, _settings())).values()) == {"promedio"}          # sin torneo conocido
    res = _run(match, _settings(), competition_name="Internacional, Mundial de Clubes")  # con un nombre que no se reconoce
    assert set(_sources(res).values()) == {"promedio"}
    assert [w for w in res.warnings if "solo está probado en partidos de liga" in w]
