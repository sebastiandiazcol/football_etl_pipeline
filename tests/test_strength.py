import numpy as np
import pandas as pd

from analysis import strength as s


def test_summarize_real_madrid_last_15(fixture_json):
    games = fixture_json("results_team_131.json")["games"]
    out = s.summarize_strength(games, 131, last_n=15)
    assert out == {"matches_n": 15, "ppg": 2.6, "gf_pg": 2.933, "ga_pg": 1.133, "gd_pg": 1.8}


def test_summarize_uses_team_perspective_when_away(fixture_json):
    games = [g for g in fixture_json("results_team_131.json")["games"] if g["id"] == 4750685]
    assert s.summarize_strength(games, 131) == {"matches_n": 1, "ppg": 3.0, "gf_pg": 4.0, "ga_pg": 0.0, "gd_pg": 4.0}
    assert s.summarize_strength(games, 154) == {"matches_n": 1, "ppg": 0.0, "gf_pg": 0.0, "ga_pg": 4.0, "gd_pg": -4.0}


def test_cache_avoids_refetch(fresh_dbs, fixture_json):
    calls = []

    def fetcher(tid):
        calls.append(tid)
        return fixture_json("results_team_131.json")["games"]

    df1 = s.get_opponent_strengths([131], {131: "Real Madrid"}, fetcher=fetcher)
    df2 = s.get_opponent_strengths([131], {131: "Real Madrid"}, fetcher=fetcher)
    assert calls == [131] and df1.ppg.iloc[0] == 2.6 and len(df2) == 1


def test_adjust_clips_and_coverage():
    df = pd.DataFrame(
        {
            "opponent_id": [1, 2],
            "goals_for": [2.0, 2.0],
            "goals_against": [1.0, 1.0],
            "xg_for": [1.5, np.nan],
            "xg_against": [1.0, 1.0],
        }
    )
    st = pd.DataFrame({"team_id": [1], "gf_pg": [1.0], "ga_pg": [4.0]})  # rival 1 muy débil en defensa
    out = s.adjust_for_opponent(df, st)
    assert out.has_strength.tolist() == [True, False]
    assert np.isclose(out.gf_adj.iloc[0], 2.0 * 0.6) and np.isclose(out.gf_adj.iloc[1], 2.0)
    assert np.isclose(s.strength_coverage(out, pd.Series([1.0, 3.0])), 0.25)


def test_cup_and_lower_division_rows_are_not_adjusted():
    """I-4: un rival de copa de cuarta división con defensa 'de élite' en su liga no infla los goles del equipo."""
    df = pd.DataFrame({
        "opponent_id": [1, 2, 3],
        "goals_for": [3.0, 2.0, 1.0], "goals_against": [1.0, 1.0, 1.0],
        "xg_for": [2.0, 1.5, 1.0], "xg_against": [1.0, 1.0, 1.0],
        "competition_name": ["España, Copa del Rey", "España, LaLiga", "UEFA Champions League"],
        "competition_tier": [2, 1, np.nan],
    })
    st = pd.DataFrame({"team_id": [1, 2, 3], "gf_pg": [3.0, 1.3, 1.5], "ga_pg": [0.5, 1.3, 1.2]})
    out = s.adjust_for_opponent(df, st)
    assert out.strength_skipped.tolist() == [True, False, True]
    assert out.has_strength.tolist() == [False, True, False]
    assert np.isclose(out.gf_adj.iloc[0], 3.0) and np.isclose(out.ga_adj.iloc[0], 1.0)
    assert np.isclose(out.xg_adj.iloc[2], 1.0)
    # la cobertura solo cuenta las filas de liga: 1 de 1 ajustable
    assert np.isclose(s.strength_coverage(out, pd.Series([1.0, 1.0, 1.0])), 1.0)


def test_league_rows_from_name_when_tier_missing():
    df = pd.DataFrame({"competition_name": ["Inglaterra, FA Cup", "Italia, Serie A", None]})
    assert s.league_rows(df).tolist() == [False, True, True]
