"""Remates y tiros a puerta por jugador con los minutos como rango (futbol-v11, `analysis/player_shots.py`)."""
import numpy as np
import pandas as pd
import pytest
from scipy.stats import poisson

from analysis import player_scenarios as SC
from analysis import player_shots as PS
from analysis import players as pl
from tests.test_players import _rows

N = 16
COLS = ["p_shot_1", "p_shot_2", "p_shot_3", "p_sot_1", "p_sot_2"]


def _history():
    """Un delantero titular, uno que entra desde el banquillo en la mitad de los partidos y un rival con pocos partidos."""
    rows = _rows(1, "Nueve", 1, N, 90, 1, total_shots=3, shots_on_target=1)
    bench = _rows(2, "Banca", 1, N, 20, 0, total_shots=1, shots_on_target=0)
    for i, r in enumerate(bench):
        if i % 2:
            r.update(minutes_played=0, total_shots=0)
    rows += bench + _rows(3, "Nuevo", 2, 4, 90, 1, total_shots=2, shots_on_target=1)
    return pd.DataFrame(rows).assign(position_name="Delantero")


def _players(history, probable=(1,), **kw):
    return pl.player_rates(history, probable_ids=set(probable), **kw)


def _new(history=None, **kw):
    history = _history() if history is None else history
    old = _players(history, **kw)
    return old.set_index("player_id"), PS.for_match(old, history).set_index("player_id")


def test_a_substitute_is_priced_if_he_comes_on():
    old, new = _new()
    assert 5 < old.loc[2, "expected_minutes"] < 15           # juega 20, pero la mitad de las veces no entra
    assert new.loc[2, "p_shot_1"] > old.loc[2, "p_shot_1"] + 0.10
    assert new.loc[2, "p_shot_1"] > new.loc[2, "p_shot_2"] > new.loc[2, "p_shot_3"] > 0


def test_same_rows_get_a_number_and_nothing_else_changes():
    old, new = _new()
    assert (new["p_shot_1"].notna() == old["p_shot_1"].notna()).all() and np.isnan(new.loc[3, "p_shot_1"])
    same = [c for c in old.columns if not c.startswith(("p_shot_", "p_sot_"))]
    pd.testing.assert_frame_equal(new[same], old[same])
    assert new.loc[1, "shot_model"] == PS.MODEL and new.loc[3, "shot_model"] is None


def test_the_starter_number_is_the_measured_formula():
    history = _history()
    _, new = _new(history, team_factors={1: {"shots": 1.2, "sot": 0.9}})
    c = PS.config()
    w = 0.5 ** (np.arange(N) / 12.0)
    shots, sot, full = 3 * w.sum(), w.sum(), w.sum()
    rate = (shots + c["prior_strength"] * c["shots"]["DEL"]) / (full + c["prior_strength"])
    typical = c["on_target"]["DEL"] / c["shots"]["DEL"]
    share = (sot + c["accuracy_shots"] * typical) / (shots + c["accuracy_shots"])
    deciles = np.asarray(PS.pdis.config()["minutes"]["starter"]["DEL"], float)
    prior = float(PS.pdis.config()["minutes_prior"])
    weights = np.r_[w, np.full(len(deciles), prior / len(deciles))]
    weights, part = weights / weights.sum(), np.r_[np.full(N, 90.0), deciles] / 90
    for k in (1, 2, 3):
        assert new.loc[1, f"p_shot_{k}"] == pytest.approx(weights @ poisson.sf(k - 1, rate * 1.2 * part))
    for k in (1, 2):
        assert new.loc[1, f"p_sot_{k}"] == pytest.approx(weights @ poisson.sf(k - 1, rate * share * 0.9 * part))


def test_bands_surround_the_number():
    _, new = _new()
    for col in COLS:
        assert new.loc[1, f"{col}_lo"] < new.loc[1, col] < new.loc[1, f"{col}_hi"]


def test_unknown_shots_are_not_zeros():
    """Un partido sin el dato sale con sus minutos; sin ningún dato queda la fórmula anterior, sin inventar."""
    history = _history()
    gone = (history["player_id"] == 1) & (history["match_id"].isin(sorted(history["match_id"].unique())[:5]))
    _, full = _new(history)
    _, holes = _new(history.assign(total_shots=history["total_shots"].where(~gone)))
    assert holes.loc[1, "p_shot_1"] == pytest.approx(full.loc[1, "p_shot_1"], abs=0.02)
    old, none = _new(history.assign(total_shots=history["total_shots"].where(history["player_id"] != 1)))
    assert none.loc[1, "shot_model"] is None and none.loc[1, "p_sot_1"] == old.loc[1, "p_sot_1"]


def test_scenarios_use_the_same_model_by_role():
    history = _history()
    _, new = _new(history)
    for role in ("starter", "sub", "history"):
        assert np.isfinite(new.loc[1, f"p_shot_1_{role}"])
    assert new.loc[1, "p_shot_1"] == new.loc[1, "p_shot_1_starter"] and new.loc[2, "p_shot_1"] == new.loc[2, "p_shot_1_sub"]
    rows = SC.rows(new.reset_index(), ["player.shots.nueve.1"])
    assert rows[0]["markets"][0]["by_role"] is True and rows[0]["markets"][0]["starter"] == pytest.approx(new.loc[1, "p_shot_1"])


def test_without_lineup_both_roles_are_mixed():
    history = _history()
    _, new = _new(history, probable=())
    lo, hi = sorted((new.loc[2, "p_shot_1_starter"], new.loc[2, "p_shot_1_sub"]))
    assert lo < new.loc[2, "p_shot_1"] < hi


def test_calculation_text_only_when_the_model_was_used():
    _, new = _new()
    short, name, why = PS.calculation("shots", new.loc[2].to_dict())
    assert "remates" in short and "minutos" in name and "si entra" in why
    assert "remates" in PS.calculation("sot", new.loc[1].to_dict())[1]
    assert PS.calculation("goal", new.loc[1].to_dict()) is None and PS.calculation("shots", new.loc[3].to_dict()) is None


def test_no_players_no_error():
    empty = pl.player_rates(pd.DataFrame())
    assert PS.for_match(empty, pd.DataFrame()).empty
