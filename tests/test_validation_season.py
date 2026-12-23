# tests/test_validation_season.py
"""El año de revisiones simulado: que use la cuenta de la app y que el riesgo de toda la temporada quede acotado."""
import numpy as np
import pandas as pd
import pytest

from core import mixing
from core import validation as V
from tools import validation_season as S

LEVEL = V.ALPHA / (V.LOOKS * len(V.SPORTS))
SMALL = (("football", "a", 60, 3, 0.006), ("football", "b", 60, 2, 0.004), ("nba", "a", 90, 1, 0.011), ("nba", "b", 90, 3, 0.012),
         ("nhl", "a", 90, 1, 0.004), ("nhl", "b", 90, 2, 0.005))


def _evidence(sport, family, matches, w_true, rows=2, start="2026-09-01", seed=0, first_id=1):
    """Sumas por partido de una familia inventada, cuatro partidos al día: el desvío del modelo acierta en `w_true`."""
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 0.08, (matches, rows))
    y = rng.uniform(size=(matches, 1)) < np.clip(0.5 + w_true * x, 0.02, 0.98)
    e = y - 0.5
    days = (pd.Timestamp(start) + pd.to_timedelta(np.arange(matches) // 4, unit="D")).strftime("%Y-%m-%d")
    return pd.DataFrame(dict(sport=sport, family=family, day=days, source="x", match_id=first_id + np.arange(matches), n=rows, matches=1,
                             sxy=(x * e).sum(axis=1), sxx=(x * x).sum(axis=1), se_model=((0.5 + x - y) ** 2).sum(axis=1),
                             se_market=(e ** 2).sum(axis=1)))


def test_the_calendar_spreads_matches_and_counts_what_each_review_sees():
    day, upto = S.calendar(60)
    assert list(day[:5]) == [0, 0, 1, 1, 2] and len(day) == 720 and list(upto) == [60 * k for k in range(1, 13)]
    assert list(S.calendar(45, months=2)[1]) == [45, 90]


def test_the_fast_path_is_the_statistic_of_the_app():
    ev = _evidence("nba", "total", 120, 0.6, seed=3)
    gate = V.gate(ev, "2027-06-01").iloc[0]
    mix = V.mixture_sums(ev)
    fast = S.look_p(mix["diff"].to_numpy(float)[None, :], mix["n"].to_numpy(float), V.N_BOOT, V.SEED)[0]
    assert gate["examined"] and fast == pytest.approx(gate["p"], rel=1e-12)
    d, n = np.vstack([mix["diff"].to_numpy(float)] * 2), mix["n"].to_numpy(float)
    assert S.look_p(d, np.vstack([n, n]), 500, 7) == pytest.approx(S.look_p(d, n, 500, 7), rel=1e-12)   # cuentas por réplica o comunes
    assert np.isnan(S.look_p(np.zeros((2, 29)), np.full(29, 9.0), 200, 1)).all()                  # 29 partidos: sin prueba
    assert np.isnan(S.look_p(np.zeros((2, 60)), np.full(60, 3.0), 200, 1)).all()                  # 180 selecciones: sin prueba


def test_fast_holm_is_look_verdict():
    rng = np.random.default_rng(1)
    p = rng.uniform(0, 4 * LEVEL, (400, 5))
    p[rng.uniform(size=p.shape) < 0.2] = np.nan
    fast = S.holm_labels(p, LEVEL)
    assert all((fast[i] == V.look_verdict(p[i])).all() for i in range(len(p))) and fast.any() and not fast.all()
    one_sport = S.season_labels(p[:, None, :], np.ones((400, 1, 5), bool), ["nba"] * 5)[:, 0]
    assert (one_sport == fast).all()
    two = S.season_labels(p[:, None, :], np.ones((400, 1, 5), bool), ["nba", "nba", "nhl", "nhl", "nhl"])[:, 0]
    assert (two[:, :2] == S.holm_labels(p[:, :2], LEVEL)).all() and (two[:, 2:] == S.holm_labels(p[:, 2:], LEVEL)).all()
    assert not S.season_labels(p[:, None, :], np.zeros((400, 1, 5), bool), ["nba"] * 5).any()      # mezcla no mejor: nunca


def test_a_quarterly_scheme_holds_its_verdict_between_reviews():
    p = np.full((1, 6, 1), np.nan)
    p[0, :, 0] = [0.0, 0.5, 0.0, 0.0, 0.5, 0.5]
    held = S.season_labels(p, np.ones(p.shape, bool), ["nba"], looks=4, every=3)[0, :, 0]
    assert list(held) == [False, False, True, True, True, False]


def test_the_invented_boundary_is_a_tie_and_an_edge_is_an_edge():
    tie = S.simulate_family(120, 2, 0.008, S.BOUNDARY, np.random.default_rng(5), 3000, months=6)
    assert tie["d"].shape == (3000, 720) and list(tie["upto"]) == [120 * k for k in range(1, 7)]
    assert abs(tie["d"].sum() / (2 * 720 * 3000)) < 1.5e-5                                        # mezcla = mercado
    nothing = S.simulate_family(120, 2, 0.008, S.NONE, np.random.default_rng(5), 3000, months=6)
    assert nothing["d"].sum() > 0 and abs(nothing["alone"] - 0.008) < 4e-4                         # el modelo solo, peor por x²
    edge = S.simulate_family(120, 2, 0.008, S.EDGE, np.random.default_rng(5), 3000, months=6, edge=0.010)
    assert edge["alone"] == pytest.approx(-0.010, abs=1e-3) and edge["d"].sum() < 0 and edge["w"] > 0.3


def test_the_season_long_risk_stays_under_five_percent_and_an_unsplit_scheme_cannot_meet_it():
    t = S.risk_study(replications=600, n_boot=400, families=SMALL, scenarios=(S.BOUNDARY,)).set_index("scheme")
    rule, unsplit = t.iloc[0], t.iloc[-1]
    assert "día 1 de cada mes" in t.index[0] and "sin repartir" in t.index[-1]
    assert abs(rule["mean_diff"]) < 5e-5                 # la situación más difícil: ninguna familia mejor ni peor que el mercado
    assert rule["ever"] <= 0.05                          # en todo el año, alguna familia etiquetada: menos del 5 %
    assert unsplit["ever"] >= 0.20                       # gastar el 5 % en cada revisión y deporte no lo cumple ni de lejos
    assert rule["worst_family"] <= rule["ever"] and rule["months"] < unsplit["months"]


def test_real_rows_with_random_signs_and_planted_edges():
    ev = pd.concat([_evidence("nba", "ganador", 360, 0.3, rows=1, seed=1), _evidence("nba", "total", 360, 0.0, seed=2, first_id=1000),
                    _evidence("nhl", "ganador", 360, 0.0, rows=1, seed=3, first_id=2000)], ignore_index=True)
    fams = S.real_matches(ev)
    assert list(fams) == [("nba", "ganador"), ("nba", "total"), ("nhl", "ganador")] and len(fams[("nba", "total")]) == 360
    assert fams[("nba", "total")]["d"].sum() == pytest.approx(V.mixture_sums(ev).query("family == 'total'")["diff"].sum())
    real = S.real_study(ev, replications=300, n_boot=300).set_index(["mode", "scheme"])
    assert set(real.index.get_level_values(0)) == {"calendario real", "un año al ritmo de hoy"}
    assert (real["ever"].xs(next(iter(S.SCHEMES)), level=1) <= 0.05).all() and real["looks"].max() == 12 and real["looks"].min() == 3
    big = S.power_study(ev, edge=0.020, replications=300, n_boot=300).set_index("family")
    small = S.power_study(ev, edge=0.002, replications=300, n_boot=300).set_index("family")
    crowded = S.power_study(ev, edge=0.020, replications=300, n_boot=300, extra=6).set_index("family")
    assert big.loc["ganador", "at_12"].min() > 0.9 and (small["at_12"] <= big["at_12"]).all() and (big["at_3"] <= big["ever"]).all()
    assert (crowded["at_6"] <= big["at_6"]).all() and (crowded["counted_end"] == big["counted_end"] + 6).all()
    assert big["edge_alone"].round(6).eq(0.020).all()
    seen = S.power_study(ev, replications=200, n_boot=200, measured=True)
    assert set(seen["family"]) <= {"ganador", "total"} and (seen["w_star"] > 0).all()


def test_power_with_todays_sample_needs_the_floors_and_grows_with_the_edge():
    ev = pd.concat([_evidence("nba", "ganador", 360, 0.0, rows=1, seed=1), _evidence("nba", "total", 40, 0.0, seed=2, first_id=1000),
                    _evidence("nhl", "ganador", 360, 0.0, rows=1, seed=3, first_id=2000)], ignore_index=True)
    big = S.power_now(ev, edge=0.020, replications=300, n_boot=300).set_index(["sport", "family"])
    small = S.power_now(ev, edge=0.001, replications=300, n_boot=300).set_index(["sport", "family"])
    assert list(big["examined"]) == [True, False, True] and list(big["counted"]) == [1, 1, 1]
    assert big.loc[("nba", "total"), "power"] == 0.0 and big.loc[("nba", "total"), "n"] == 80            # sin los suelos no hay prueba
    assert big.loc[("nba", "ganador"), "matches"] == 360 and big["edge_alone"].round(6).eq(0.020).all()
    assert big.loc[("nba", "ganador"), "power"] > 0.8 > 0.2 > small.loc[("nba", "ganador"), "power"]
    assert S.power_now(ev, measured=True, replications=50, n_boot=100)["w_star"].gt(0).all()


def test_near_duplicate_lines_do_not_make_a_family_without_edge_pass():
    cases = (("una línea", 200, 1, S.WIDE), ("siete líneas vecinas", 30, 7, S.NEAR))
    t = S.lines_study(replications=3000, year_replications=600, n_boot=300, cases=cases, chunk=1500).set_index("case")
    assert list(t["games_first"]) == [200, 30] and list(t["selections_first"]) == [200, 210]
    assert t["level"].iloc[0] == pytest.approx(LEVEL) and t["budget"].iloc[0] == pytest.approx(0.05 / 3)
    assert (t["first"] <= 0.006).all() and (t["year"] <= 0.03).all()             # ni de lejos el 5 % de una prueba que contara líneas
    near = S.simulate_family(30, 7, 0.008, S.BOUNDARY, np.random.default_rng(2), 50, months=2, width=S.NEAR)
    wide = S.simulate_family(30, 7, 0.008, S.BOUNDARY, np.random.default_rng(2), 50, months=2)
    assert near["d"].shape == wide["d"].shape == (50, 60) and S._shape(7, S.NEAR)[0].max() == pytest.approx(0.12)
