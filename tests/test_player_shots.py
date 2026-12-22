"""Remates y tiros a puerta por jugador: tasa por recencia acercada a su posición, mercados 1+, 2+ y 3+, y liquidación."""
import numpy as np
import pandas as pd
import pytest
from scipy.stats import poisson

from analysis import players as pl
from analysis import tracking as T
from tests.test_players import _rows

N = 16


def _squad(**changes):
    """Tres delanteros con 16 partidos; el primero remata más en los últimos."""
    rows = _rows(1, "Nueve", 1, N, 90, 1, total_shots=3, shots_on_target=1, fouls_committed=1)
    for i, r in enumerate(rows):
        r.update(total_shots=1 + i // 4, shots_on_target=i // 8, minutes_played=90 if i % 2 else 60)
    rows += _rows(2, "Diez", 1, N, 90, 1, total_shots=2, shots_on_target=1, fouls_committed=2)
    rows += _rows(3, "Rival", 2, N, 90, 1, total_shots=1, shots_on_target=0)
    return pd.DataFrame(rows).assign(**changes)


@pytest.mark.parametrize("col, kind", [("total_shots", "shots"), ("shots_on_target", "sot")])
def test_rate_uses_the_measured_half_life_and_three_matches_of_the_position(col, kind):
    df = _squad()
    me = df[df["player_id"] == 1].sort_values("match_date", ascending=False)
    w = 0.5 ** (np.arange(N) / 12.0)
    position = df[col].sum() / df["minutes_played"].sum() * 90.0
    expected = (np.sum(w * me[col]) + 3.0 * position) / (np.sum(w * me["minutes_played"]) / 90.0 + 3.0)
    for half_life in (3.0, 6.0):                             # el control de la app no mueve remates ni tiros a puerta
        r = pl.player_rates(df, half_life).set_index("player_id").loc[1]
        assert r[f"{kind}_rate_p90"] == pytest.approx(expected)
    fouls = [pl.player_rates(df.assign(fouls_committed=range(len(df))), h).set_index("player_id").loc[1, "foul_rate_p90"] for h in (3.0, 6.0)]
    assert abs(fouls[0] - fouls[1]) > 0.1                    # las faltas sí


def test_shot_probabilities_and_their_interval():
    df = _squad()
    r = pl.player_rates(df, team_factors={1: {"shots": 1.25}}).set_index("player_id").loc[1]
    lam = r["shots_rate_p90"] * 1.25 * r["expected_minutes"] / 90.0
    assert r["rival_factor_shots"] == 1.25 and r["rival_factor_sot"] == 1.0
    for k in (1, 2, 3):
        assert r[f"p_shot_{k}"] == pytest.approx(poisson.sf(k - 1, lam))
        assert r[f"p_shot_{k}_lo"] < r[f"p_shot_{k}"] < r[f"p_shot_{k}_hi"]


def test_unknown_shots_are_left_out_and_nobody_stays_at_zero():
    df = _squad()
    df.loc[(df["player_id"] == 1) & (df["match_id"] == 100 + N - 1), "total_shots"] = np.nan
    r = pl.player_rates(df).set_index("player_id")
    me = _squad()[lambda x: x["player_id"] == 1].sort_values("match_date", ascending=False)
    w = 0.5 ** (np.arange(N) / 12.0) * (np.arange(N) > 0)     # el último partido no se conoce: ni remates ni minutos
    position = df["total_shots"].sum() / df.loc[df["total_shots"].notna(), "minutes_played"].sum() * 90.0
    assert r.loc[1, "shots_rate_p90"] == pytest.approx((np.sum(w * me["total_shots"]) + 3 * position) / (np.sum(w * me["minutes_played"]) / 90 + 3))
    assert r.loc[3, "shots_on_target_p90"] == 0 and r.loc[3, "p_sot_1"] > 0.05
    all_unknown = pl.player_rates(_squad(total_shots=np.nan)).set_index("player_id").loc[1]
    assert np.isnan(all_unknown["p_shot_1"]) and np.isfinite(all_unknown["p_sot_1"])


def test_market_rows_use_the_key_of_the_betting_houses():
    from analysis.selection_football import PLAYER_STAT
    from analysis.value import PLAYER_NOUN

    rows = pl.player_market_rows(pl.player_rates(_squad())).set_index("market_key")
    for k in (1, 2, 3):
        r = rows.loc[f"player.shots.nueve.{k}"]
        assert r["label"] == f"Nueve: {k}+ remates" and r["family"] == "jugadores" and r["p05"] < r["prob"] < r["p95"]
    assert "shots" in PLAYER_STAT and "shots" in PLAYER_NOUN


def test_team_factor_for_shots_is_expected_today_over_own_mean():
    sample = pd.DataFrame({"total_shots_for": [10, 14]})
    f = pl.team_factors_from_model(1, sample, 1.5, {"shots": 15.0}, own_means={"shots": 12.5})
    assert f["shots"] == pytest.approx(1.2)
    assert pl.team_factors_from_model(1, sample, 1.5, {"shots": 15.0})["shots"] == pytest.approx(1.25)
    assert pl.team_factors_from_model(1, sample, 1.5, {})["shots"] == 1.0


def test_analysis_passes_the_shots_factor_to_players():
    from analysis.pipeline import _player_team_factors

    block = {"home": {"mean": 15.0, "for_mean": 12.0}, "away": {"mean": 9.0, "for_mean": 12.0}}
    aux = {"lambdas": {"ft": {"mezcla": {"lam_home": 1.5, "lam_away": 1.0}}}, "counts": {"ft": {"shots": block}}}
    out = _player_team_factors(aux, ((1, pd.DataFrame(), "home"), (2, pd.DataFrame(), "away")))
    assert out[1]["shots"] == pytest.approx(1.25) and out[2]["shots"] == pytest.approx(0.75)


def test_shots_are_settled_with_the_match_sheet(fresh_dbs):
    from sqlalchemy import text

    from db.database import engine_gold

    played = {"minutes_played": 90, "total_shots": 2}
    assert T.player_outcome("player.shots.nueve.2", played) == 1 and T.player_outcome("player.shots.nueve.3", played) == 0
    assert T.player_outcome("player.shots.nueve.1", {"minutes_played": 90, "total_shots": None}) is None
    with engine_gold.begin() as conn:
        conn.execute(text("INSERT INTO dim_player (player_id, player_name) VALUES (55, 'Nueve')"))
        conn.execute(text("INSERT INTO fact_player_match (match_id, player_id, team_id, minutes_played, total_shots) VALUES (7, 55, 1, 90, 4)"))
    assert T._player_stats([7])[(7, "nueve")]["total_shots"] == 4
