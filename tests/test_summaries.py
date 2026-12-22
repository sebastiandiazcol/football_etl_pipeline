"""Resúmenes puros que alimentan el paquete IA (sin Streamlit)."""
import numpy as np
import pandas as pd

from analysis import summaries as sm


def test_goal_minutes_bins_and_match_filter():
    ev = pd.DataFrame({"match_id": [1, 1, 1, 2], "team_id": [131, 154, 131, 131], "minute": [10.0, 44.0, 90.0, 70.0], "is_goal": [1, 1, 1, 1]})
    t = sm.goal_minutes(ev, 131, match_ids=[1])
    assert list(t["Tramo"]) == ["0-15", "16-30", "31-45", "46-60", "61-75", "76-90+"]
    assert list(t["Marcados"]) == [1, 0, 0, 0, 0, 1] and list(t["Recibidos"]) == [0, 0, 1, 0, 0, 0]


def test_shots_by_player_summary():
    shots = pd.DataFrame({
        "player_name": ["A", "A", "A", "B"], "team_name": ["T", "T", "T", "T"],
        "xg": [0.5, 0.1, 0.2, 0.05], "is_goal": [1, 0, 0, 0], "is_on_target": [1, 1, 0, 0],
        "position_y": [95.0, 70.0, 88.0, 60.0],
    })
    t = sm.shots_by_player(shots, min_shots=3)
    assert list(t["Jugador"]) == ["A"]
    row = t.iloc[0]
    assert row["Tiros"] == 3 and row["A puerta"] == 2 and row["Goles"] == 1
    assert abs(row["xG"] - 0.8) < 1e-9 and abs(row["xG por tiro"] - 0.267) < 1e-3
    assert abs(row["Dentro del área (%)"] - 66.7) < 0.1  # profundidad >= 83


def test_score_matrix_table_and_top_scores():
    mat = np.array([[0.1, 0.2, 0.05], [0.25, 0.15, 0.05], [0.1, 0.05, 0.05]])
    top = sm.top_scores(mat, "H", "A", n=3)
    assert list(top["Marcador"])[0] == "H 1 - 0 A" and abs(top["Probabilidad"].iloc[0] - 0.25) < 1e-9
    grid = sm.score_matrix_table(mat, "H", "A", max_goals=2)
    assert grid.shape == (3, 4) and grid.columns[0] == "H \ A"


def test_count_summary_rows():
    pmf = np.zeros(61); pmf[8] = 0.5; pmf[10] = 0.5
    counts = {"ft": {"sot": {"label": "Tiros a puerta", "home": {"mean": 4.2, "kind": "nb"}, "away": {"mean": 3.9, "kind": "poisson"},
                             "total": {"mean": 8.1, "pmf": pmf}, "quantiles_total": {0.05: 7, 0.5: 8, 0.95: 10}}}}
    t = sm.count_summary({"counts": counts}, "H", "A")
    assert list(t.columns)[:3] == ["Período", "Métrica", "Media total"]
    assert t.iloc[0]["Distribución H"] == "Binomial Negativa" and t.iloc[0]["P50 total"] == 8


def test_goal_without_minute_is_left_out_of_the_bins():
    ev = pd.DataFrame({"match_id": [1, 1], "team_id": [131, 131], "is_goal": [1, 1], "minute": [None, 80.0]})
    t = sm.goal_minutes(ev, 131)
    assert int(t["Marcados"].sum()) == 1 and int(t["Marcados"].iloc[0]) == 0
