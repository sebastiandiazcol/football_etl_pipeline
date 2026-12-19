import numpy as np
import pandas as pd

from analysis import robust as r


def test_robust_z_flags_extreme_and_skips_small_n():
    z = r.robust_z(np.array([1, 1, 2, 1, 1, 1, 9.0]))
    assert abs(z[-1]) > 3.5 and all(abs(z[:-1]) < 3.5)
    assert np.all(r.robust_z(np.array([1, 2, 30.0])) == 0)
    assert np.all(r.robust_z(np.array([2, 2, 2, 2, 2, 2.0])) == 0)


def _df():
    return pd.DataFrame(
        {
            "match_id": [1, 2, 3, 4],
            "goals_for": [1, 5, 0, 2],
            "goals_against": [1, 0, 0, 1],
            "first_red_for_minute": [np.nan, np.nan, 30.0, np.nan],
            "first_red_against_minute": [np.nan] * 4,
            "stats_missing": [0, 0, 0, 1],
            "competition_tier": [1, 1, 1, 4],
            "match_date": pd.to_datetime(["2026-11-01", "2026-11-08", "2026-11-15", "2026-11-22"]),
            "opponent_name": ["A", "B", "C", "D"],
            "competition_short": ["L"] * 4,
            "is_home": [1, 0, 1, 0],
        }
    )


def test_flag_matches():
    ev = pd.DataFrame({"match_id": [1, 1], "minute": [44.0, 97.0]})
    out = r.flag_matches(_df(), ev)
    assert out.match_flags.tolist() == [["tiempo_extra"], ["goleada"], ["roja_temprana"], ["sin_stats", "competicion_menor"]]
    assert out.is_outlier_match.tolist() == [True, False, True, True]          # goleada: marcada, sin bajar peso
    assert "Roja antes del minuto 60" in out.flag_reasons.iloc[2]


def test_sin_stats_alone_is_not_outlier_match():
    df = _df().iloc[[3]].assign(competition_tier=1)
    out = r.flag_matches(df)
    assert out.match_flags.iloc[0] == ["sin_stats"] and out.is_outlier_match.iloc[0] is np.False_


def test_weights_by_mode_and_count_metrics():
    ev = pd.DataFrame({"match_id": [1, 1], "minute": [44.0, 97.0]})
    out = r.flag_matches(_df(), ev)
    w = pd.Series([1.0, 1.0, 1.0, 1.0])
    assert r.outlier_weights(out, "atenuar").tolist() == [0.3, 1.0, 0.3, 0.3]
    assert r.outlier_weights(out, "marcar").tolist() == [1.0] * 4
    out["out_goals_for"] = [False, True, False, False]
    assert r.metric_weight(out, w, "goals_for", "excluir").tolist() == [1.0, 0.0, 1.0, 1.0]
    out["shots_on_target_for"] = [3, 4, 5, 0]
    assert r.metric_weight(out, w, "shots_on_target_for", "marcar").tolist() == [1.0, 1.0, 1.0, 0.0]


def test_blowout_is_flagged_but_keeps_full_weight():
    """B1.9: una goleada se marca, pero no baja el peso del partido (sus tiros y córners no son atípicos)."""
    import pandas as pd
    from analysis import robust

    df = pd.DataFrame({"match_id": [1, 2], "goals_for": [5, 1], "goals_against": [0, 1]})
    out = robust.flag_matches(df)
    assert "goleada" in out.loc[0, "match_flags"] and not bool(out.loc[0, "is_outlier_match"])
    assert list(robust.outlier_weights(out, "atenuar")) == [1.0, 1.0]
    assert "Diferencia de 4" in robust.outlier_table(out).loc[0, "Motivo"]
