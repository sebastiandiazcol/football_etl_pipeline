"""Estudios con datos inventados que sostienen el diseño de la validación (`tools/validation_study.py`)."""
import numpy as np
import pytest

from tools import validation_study as S


@pytest.mark.parametrize("null", S.NULLS)
def test_the_simulated_model_is_exactly_as_good_as_the_market(null):
    """En las dos situaciones inventadas el modelo NO es mejor: la diferencia media de Brier es 0."""
    sums, counts = S.simulate(matches=100, pattern="1 a 6 filas", null=null, rng=np.random.default_rng(1), replications=4000)
    assert sums.shape == counts.shape == (4000, 100) and set(np.unique(counts)) == {1, 2, 3, 4, 5, 6}
    per_family = sums.sum(axis=1) / counts.sum(axis=1)
    assert abs(per_family.mean()) < 3 * per_family.std() / np.sqrt(4000)


def test_the_biased_model_needs_a_real_bias_to_tie_with_a_noisier_market():
    """Segunda situación: un modelo con la mitad de ruido que el mercado empata con él solo si además está sesgado."""
    assert all(0.05 < S.model_bias(pattern) < 0.2 for pattern in S.PATTERNS)


def test_size_study_gives_the_share_of_false_passes_of_each_way_of_computing_p():
    t = S.size_study(replications=1000, n_boot=300, matches=(30,), patterns=("3 filas",), nulls=("modelo como el mercado",))
    assert list(t.columns) == ["null", "pattern", "matches", "variant", "at_5", "at_1", "at_05"]
    assert list(t["variant"]) == list(S.VARIANTS) and S.CHOSEN in S.VARIANTS
    assert ((t["at_5"] > 0.02) & (t["at_5"] < 0.10)).all() and (t["at_05"] <= t["at_1"]).all() and (t["at_1"] <= t["at_5"]).all()
    chosen, percentile = (t.set_index("variant").loc[v, "at_5"] for v in (S.CHOSEN, "percentil"))
    assert chosen <= percentile                                            # con 30 partidos el percentil da por bueno de más
    assert t.equals(S.size_study(replications=1000, n_boot=300, matches=(30,), patterns=("3 filas",), nulls=("modelo como el mercado",)))


def test_corrections_study_counts_false_labels_and_real_edges_found():
    t = S.corrections_study(replications=300).set_index(["scenario", "rule"])
    none = t.loc["ninguna familia con ventaja"]
    assert list(none.index) == list(S.RULES)
    assert none.loc["hoy", "any_false"] > 0.9 and none.loc["Holm", "any_false"] < 0.10 < none.loc["prueba sin corregir", "any_false"]
    assert none["power"].isna().all()
    one = t.loc["una con ventaja real de 0.010"]
    assert one.loc["Holm", "power"] <= one.loc["prueba sin corregir", "power"] <= one.loc["hoy", "power"]
    assert one.loc["Holm", "power"] > 0.3
    worse = t.loc["todas peores que el mercado por 0.005"]
    assert worse.loc["hoy", "any_false"] > 0.3 and worse.loc["Holm", "any_false"] < 0.02


def test_looks_study_shows_that_looking_after_every_match_raises_the_risk():
    t = S.looks_study(replications=3000, start=67, max_matches=400).set_index("rule")
    assert t.loc["hoy", "ever"] > 0.8 and 0.4 < t.loc["hoy", "share"] < 0.6
    five = t.loc["prueba al 5 %"]
    assert five["ever"] > 0.12 and five["share"] == pytest.approx(0.05, abs=0.015) and five["once"] == pytest.approx(0.05, abs=0.015)
    assert t.loc["prueba al 0.5 %", "ever"] < five["ever"] and t.loc["prueba al 0.5 %", "share"] < 0.01
