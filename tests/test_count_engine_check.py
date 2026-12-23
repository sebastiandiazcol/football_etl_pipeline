"""Herramienta que mide el motor de conteos en partidos ya jugados (`tools/count_engine_check.py`)."""
import numpy as np
import pandas as pd
import pytest

from tests.test_pipeline import _run
from tests.test_pipeline_count_engine import LEAGUE_NAME, _settings, match  # noqa: F401
from tools import count_engine_check as check


def test_dispersion_stays_at_zero_unless_it_wins_by_more_than_one_standard_error():
    rng = np.random.default_rng(1)
    mu = rng.uniform(3, 15, 600)
    assert check.choose_dispersion(rng.poisson(mu), mu)[0] == 0.0
    chosen, best, gain, error = check.choose_dispersion(rng.negative_binomial(10, 10 / (10 + mu)), mu)
    assert chosen == best and 0.06 < best < 0.15 and gain > error


def test_typical_values_come_from_league_matches_with_stats():
    d = pd.DataFrame({"is_home": [1, 0, 1, 0, 1], "tier": [1, 1, 1, 1, 2], "stats_missing": [0, 0, 0, 0, 0],
                      "total_shots_for": [16, 10, 12, 10, 90], "total_shots_ht_for": [7, 4, 6, 5, 80]})
    for col in ("shots_on_target", "corners"):
        d[f"{col}_for"], d[f"{col}_ht_for"] = [4, 4, 4, 4, 4], [2, 2, 1, 1, 0]
    t = check.typical_values(d)
    assert t["shots"]["home_edge"] == pytest.approx(np.log(28 / 20)) and t["shots"]["first_half"] == pytest.approx(22 / 48)
    assert t["corners"] == {"home_edge": 0.0, "first_half": 6 / 16}


def test_comparison_uses_the_same_matches_and_gives_an_interval():
    """Un modelo que siempre acierta contra uno que da 50 %: la diferencia es −0.25 y el intervalo no cruza 0."""
    rows = pd.DataFrame([dict(match_id=i // 2, y=float(i % 2), average=0.5, engine=float(i % 2)) for i in range(40)])
    r = check.compare(rows)
    assert (r["matches"], r["average"], r["engine"]) == (20, 0.25, 0.0)
    assert r["diff"] == r["low"] == r["high"] == -0.25


def test_rows_of_a_match_read_both_models_from_the_full_analysis(match):  # noqa: F811
    on, off = (_run(match, _settings(count_engine=e), competition_name=LEAGUE_NAME) for e in (True, False))
    actual = {f"{col}{half}_{side}": v for col, v in (("total_shots", 14), ("shots_on_target", 5), ("corners", 6))
              for half, v in (("", v), ("_ht", v // 2), ("_2h", v - v // 2)) for side in ("for", "against")}
    rows = check.match_rows(1, "liga", on, off, actual)
    assert {r["family"] for r in rows} == {"shots", "sot", "corners"} and {r["scope"] for r in rows} == {"home", "away", "total"}
    r = next(r for r in rows if (r["family"], r["period"], r["scope"]) == ("shots", "ft", "total"))
    assert r["y"] == 28 and r["mean"] == pytest.approx(on.aux["counts"]["ft"]["shots"]["total"]["mean"])
    assert r["engine"][0] > r["engine"][-1] and r["average"] != r["engine"]
    actual["total_shots_for"] = None                                    # dato desconocido: ese equipo y el total salen
    left = {r["scope"] for r in check.match_rows(1, "liga", on, off, actual) if (r["family"], r["period"]) == ("shots", "ft")}
    assert left == {"away"}


def test_who_has_more_leaves_out_a_match_with_one_side_unknown(match):  # noqa: F811
    on, off = (_run(match, _settings(count_engine=e), competition_name=LEAGUE_NAME) for e in (True, False))
    actual = {f"{col}{half}_{side}": v for col, v in (("total_shots", 14), ("shots_on_target", 5), ("corners", 6))
              for half, v in (("", v), ("_ht", v // 2), ("_2h", v - v // 2)) for side in ("for", "against")}
    actual["corners_for"] = None                                        # el control de datos excluyó los córners del local
    rows = pd.DataFrame(check.match_rows(1, "liga", on, off, actual))
    corners = rows[(rows["family"] == "corners") & (rows["period"] == "ft")]
    assert list(corners["scope"]) == ["away"] and corners["more"].isna().all() and check.more_hits(corners).empty
    shots = rows[(rows["family"] == "shots") & (rows["period"] == "ft")]
    assert set(shots["more"]) == {"X"} and len(check.more_hits(shots)) == 3          # 14 a 14 sí es un empate
