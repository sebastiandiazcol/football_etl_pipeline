import numpy as np
import pandas as pd
import pytest

from analysis import extras
from tests.test_silver_to_gold import _gold


def test_head_to_head_names_only(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs)
    row = pd.read_sql("SELECT * FROM fact_team_match WHERE match_id = 4750685 AND is_home = 1", eng).iloc[0]
    for a, b in ((154, 131), (131, 154)):  # el orden de los ids no cambia quién fue local
        h2h = extras.head_to_head(a, b)
        assert list(h2h.columns) == extras.H2H_COLUMNS
        assert len(h2h) == 1
        r = h2h.iloc[0]
        assert (r["Local"], r["Visitante"]) == ("Real Sociedad", "Real Madrid")
        assert r["Marcador"] == f"{int(row.goals_for)} - {int(row.goals_against)}"
        assert r["córners"] == row.corners_for + row.corners_against
        assert r["tarjetas"] == row.yellow_cards_for + row.yellow_cards_against
        assert not any("id" in c.lower() for c in h2h.columns)
    assert extras.head_to_head(154, 131, before_date=pd.Timestamp("2026-12-02")).empty
    assert extras.head_to_head(154, 999).empty


def _sample():
    return pd.DataFrame({
        "is_home": [1, 1, 0, 0],
        "goals_for": [2, 0, 1, 3], "goals_against": [1, 1, 1, 0],
        "xg_for": [1.5, 0.5, 1.0, np.nan], "xg_against": [0.8, 1.2, 1.1, np.nan],
        "corners_for": [6, 4, 3, 5], "corners_against": [2, 5, 6, 4],
        "yellow_cards_for": [1, 2, 3, 2], "yellow_cards_against": [2, 2, 1, 0],
        "goals_ht_for": [1, 0, 0, 1], "goals_2h_for": [1, 0, 1, 2],
        "goals_ht_against": [0, 1, 0, 0], "goals_2h_against": [1, 0, 1, 0],
    })


def test_splits_home_away():
    s = _sample()
    out = extras.splits(s, pd.Series(1.0, index=s.index))
    assert list(out["Condición"]) == ["Local", "Visitante", "Total"]
    out = out.set_index("Condición")
    assert out.loc["Local", "Partidos"] == 2 and out.loc["Total", "Partidos"] == 4
    assert out.loc["Local", "Goles a favor"] == pytest.approx(1.0)
    assert out.loc["Visitante", "Goles a favor"] == pytest.approx(2.0)
    assert out.loc["Total", "Goles en contra"] == pytest.approx(0.75)
    assert out.loc["Visitante", "xG a favor"] == pytest.approx(1.0)  # NaN no cuenta
    assert out.loc["Local", "Córners a favor"] == pytest.approx(5.0)
    assert out.loc["Visitante", "Tarjetas"] == pytest.approx(2.5)
    # 6 goles a favor: 2 en 1T, 4 en 2T
    assert out.loc["Total", "% goles 1T"] == pytest.approx(2 / 6)
    assert out.loc["Total", "% goles 2T"] == pytest.approx(4 / 6)
    # pesos: solo cuenta la primera fila de local
    w = pd.Series([1.0, 0.0, 1.0, 1.0], index=s.index)
    assert extras.splits(s, w).set_index("Condición").loc["Local", "Goles a favor"] == pytest.approx(2.0)


def test_splits_empty():
    out = extras.splits(pd.DataFrame(), pd.Series(dtype=float))
    assert list(out["Condición"]) == ["Local", "Visitante", "Total"] and (out["Partidos"] == 0).all()


def test_absence_impact_shares():
    raw = pd.DataFrame({
        "team_id": [1, 1, 1, 1, 2],
        "player_id": [10, 11, 10, 12, 20],
        "player_name": ["Ana", "Bea", "Ana", "Cora", "Otro"],
        "goals": [2, 1, 1, 0, 5], "xg": [1.0, 0.5, 0.5, 0.0, 3.0],
        "minutes_played": [90, 90, 90, 90, 90],
    })
    out = extras.absence_impact(raw, {10, 20}, team_id=1)
    assert out["players"] == ["Ana"]
    assert out["goals_share"] == pytest.approx(3 / 4)
    assert out["xg_share"] == pytest.approx(1.5 / 2.0)
    assert out["minutes_share"] == pytest.approx(180 / 360)
    none = extras.absence_impact(raw, set(), team_id=1)
    assert none["players"] == [] and none["goals_share"] == 0.0
    empty = extras.absence_impact(pd.DataFrame(), {10}, team_id=1)
    assert empty["players"] == [] and empty["goals_share"] is None


def test_xg_performance():
    s = pd.DataFrame({"goals_for": [3, 2, 2, 1], "xg_for": [1.0, 0.8, 0.9, np.nan]})
    out = extras.xg_performance(s)
    assert out["goals"] == 7 and out["xg"] == pytest.approx(2.7)  # solo filas con goles y xG (la 4.ª no cuenta)
    assert out["diff"] == pytest.approx(7 - 2.7) and out["matches"] == 3
    assert "regresión" in out["note"]
    under = extras.xg_performance(pd.DataFrame({"goals_for": [0, 0, 1], "xg_for": [1.5, 1.2, 1.4]}))
    assert under["diff"] < 0 and "por debajo" in under["note"]
    flat = extras.xg_performance(pd.DataFrame({"goals_for": [1, 1], "xg_for": [1.1, 0.9]}))
    assert "en línea" in flat["note"]
    no_xg = extras.xg_performance(pd.DataFrame({"goals_for": [1, 2], "xg_for": [np.nan, np.nan]}))
    assert no_xg["xg"] is None and no_xg["diff"] is None and "Sin xG" in no_xg["note"]


def test_absence_lambda_factor():
    from analysis import extras as ex

    assert ex.absence_lambda_factor({"players": [], "goals_share": 0.3, "xg_share": 0.3}) == 1.0     # sin bajas
    assert ex.absence_lambda_factor({}) == 1.0
    f = ex.absence_lambda_factor({"players": ["Nueve"], "goals_share": 0.30, "xg_share": 0.20})
    assert abs(f - (1 - 0.5 * 0.25)) < 1e-12
    assert ex.absence_lambda_factor({"players": ["A", "B"], "goals_share": 0.8, "xg_share": 0.7}) == 1 - ex.ABSENCE_MAX_CUT


def test_splits_exclude_friendlies():
    """B1.8: los promedios por sede no incluyen amistosos ni competiciones menores (tier 4) y no los cuentan."""
    s = pd.DataFrame({"is_home": [1, 1, 0], "goals_for": [2, 9, 1], "goals_against": [0, 0, 1],
                      "competition_tier": [1, 4, 1]})
    out = extras.splits(s, pd.Series(1.0, index=s.index)).set_index("Condición")
    assert out.loc["Local", "Partidos"] == 1 and out.loc["Local", "Goles a favor"] == pytest.approx(2.0)
    assert out.loc["Total", "Partidos"] == 2
