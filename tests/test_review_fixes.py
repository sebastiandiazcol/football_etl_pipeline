"""Pruebas de los hallazgos de la revisión final (C1, I1-I6). Cada una falló antes de su corrección."""
import time

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from tests.test_confidence import _full, _weights
from tests.test_models_goals import _teams
from tests.test_silver_to_gold import _gold


# C1: el bootstrap de conteos debe evaluar las MISMAS líneas en cada remuestreo
def test_bootstrap_count_keys_receive_every_sample():
    from analysis import confidence as c

    h, a = _teams()
    hf, af = _full(h), _full(a)
    # medias variables para que las líneas remuestreadas cambien si no se fijan
    hf = hf.assign(corners_for=[2, 9, 4, 12], corners_against=[3, 8, 2, 11])
    af = af.assign(corners_for=[1, 10, 3, 9], corners_against=[2, 7, 5, 12])
    boot = c.bootstrap_markets(hf, af, _weights(4), _weights(4), c.MarketSettings(), B=40, home_name="H", away_name="A")
    count_rows = boot[boot["market_key"].str.startswith("count.")]
    assert not count_rows.empty and (count_rows["n_samples"] == 40).all()
    goal_rows = boot[boot["market_key"] == "ft.1x2.1"]
    assert (goal_rows["n_samples"] == 40).all()


# I1: n efectivo de Kish para los niveles
def test_kish_effective_n():
    from analysis.confidence import kish_n

    assert kish_n(np.ones(10)) == 10.0
    recency = 0.5 ** (np.arange(10) / 6.0)
    assert kish_n(recency) > 8.0
    assert kish_n(np.array([1.0, 0.0, 0.0])) == 1.0
    assert kish_n(np.zeros(3)) == 0.0


# I2: "Finalizado" se decide por statusGroup, no por texto
def test_parse_fixtures_uses_status_group():
    from analysis.match_info import parse_fixtures

    data = {
        "competitions": [{"id": 11, "name": "LaLiga"}],
        "games": [
            {"id": 1, "sportId": 1, "competitionId": 11, "statusGroup": 4, "statusText": "Final (pen.)", "startTime": "2026-12-05T13:00:00-05:00",
             "homeCompetitor": {"id": 10, "name": "A", "score": 2}, "awayCompetitor": {"id": 20, "name": "B", "score": 2}},
            {"id": 2, "sportId": 1, "competitionId": 11, "statusGroup": 2, "statusText": "Prog.", "startTime": "2026-12-05T15:00:00-05:00",
             "homeCompetitor": {"id": 30, "name": "C"}, "awayCompetitor": {"id": 40, "name": "D"}},
            {"id": 3, "sportId": 1, "competitionId": 11, "statusGroup": 3, "statusText": "45'", "startTime": "2026-12-05T15:00:00-05:00",
             "homeCompetitor": {"id": 50, "name": "E", "score": 1}, "awayCompetitor": {"id": 60, "name": "F", "score": 0}},
            {"id": 4, "sportId": 2, "statusGroup": 2, "homeCompetitor": {"id": 1, "name": "x"}, "awayCompetitor": {"id": 2, "name": "y"}},
        ],
    }
    games = parse_fixtures(data)
    assert [g["Categoría"] for g in games] == ["Finalizado", "Programado", "En Vivo"]
    assert games[0]["Marcador"] == "2 - 2" and games[1]["Marcador"] == "vs" and games[0]["status_group"] == 4


# I3: gráfico de minuto de goles cuenta por tramo y respeta match_ids
def test_fig_goal_minutes_bins():
    from ui import charts

    ev = pd.DataFrame({
        "match_id": [1, 1, 1, 2], "team_id": [131, 154, 131, 131], "minute": [10.0, 44.0, 90.0, 70.0],
        "is_goal": [1, 1, 1, 1],
    })
    fig = charts.fig_goal_minutes(ev, 131, "RM", match_ids=[1])
    assert isinstance(fig, go.Figure)
    scored, conceded = fig.data[0], fig.data[1]
    assert list(scored.y) == [1, 0, 0, 0, 0, 1] and list(conceded.y) == [0, 0, 1, 0, 0, 0]


# I4: con Bronze vacío se fija la versión y no hay reprocesos fantasma
def test_needs_reprocess_sets_version_when_bronze_empty(fresh_dbs):
    from db import migrations
    from transform.reprocess import needs_reprocess

    assert needs_reprocess() is False
    assert migrations.get_meta("schema_version") == str(migrations.SCHEMA_VERSION)


# I5: análisis retrospectivo sin mirar al futuro
def test_sample_before_date_excludes_later_matches(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from sqlalchemy import text

    from analysis.loaders import load_team_sample
    from db.database import engine_gold

    with engine_gold.begin() as c:
        c.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against, date_key) VALUES (2, 131, 154, 0, 1, 1, 20261120)"))
    before = pd.Timestamp("2026-12-01")
    df = load_team_sample(131, 10, before_date=before)
    assert list(df.match_id) == [2]


# I6: el presupuesto de tiempo de la fuerza de rivales es un tope real
def test_strength_budget_is_a_hard_cap(fresh_dbs, fixture_json):
    from analysis import strength as s

    games = fixture_json("results_team_131.json")["games"]

    def fetcher(tid):
        if tid == 999:
            time.sleep(4.0)
        return games

    t0 = time.perf_counter()
    out = s.get_opponent_strengths([131, 999], {131: "RM", 999: "Lento"}, budget_s=0.8, fetcher=fetcher)
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.5, elapsed
    assert 131 in set(out["team_id"].astype(int)) and 999 not in set(out["team_id"].astype(int))


# I3 (página): Rendimiento muestra los gráficos de minuto de goles (2 timelines + distribución + radar + 2 minutos = 6)
def test_page_form_shows_goal_minute_charts(fixture_json, fresh_dbs):
    from streamlit.testing.v1 import AppTest

    from tests import _apptest_state
    from tests.test_pages_apptest import _result, _script

    _apptest_state.STATE["result"] = _result(fixture_json, fresh_dbs)
    _apptest_state.STATE["page"] = ("ui.page_form", "render_form")
    at = AppTest.from_function(_script, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.get("plotly_chart")) >= 6
