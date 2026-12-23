"""Validación por familia de mercado (`core/validation.py`): tabla, prueba contra el mercado, corrección por familias
examinadas y corrección del valor dentro de un dossier."""
import numpy as np
import pandas as pd
import pytest

from core import validation as V

BOOT = 2000


def _rows(matches=40, per_match=6, model=0.6, fair=0.5, hit=None, sport="nba", family="total", start=0):
    """`matches` partidos con `per_match` filas cada uno. `hit(i, j)` dice si la fila j del partido i acertó."""
    hit = hit or (lambda i, j: (i + j) % 2 == 0)
    return pd.DataFrame([dict(sport=sport, family=family, match_id=start + i, model=model, fair=fair, y=float(hit(i, j)))
                         for i in range(matches) for j in range(per_match)])


# ----------------------------------------------------------------------------- errores

def test_brier_and_log_loss_of_one_prediction():
    assert V.brier([0.8, 0.8], [1, 0]) == pytest.approx([0.04, 0.64])
    assert V.log_loss([0.8, 0.8], [1, 0]) == pytest.approx([-np.log(0.8), -np.log(0.2)])


def test_log_loss_of_a_sure_miss_is_large_but_finite():
    assert V.log_loss([0.0, 1.0], [1, 0]) == pytest.approx([-np.log(V.EPS)] * 2)


# ----------------------------------------------------------------------------- remuestreo de partidos completos

def test_resampling_keeps_the_rows_of_a_match_together():
    """20 partidos de 50 filas idénticas (+1 o −1 según el partido): la media es 0 y lo que la mueve son los partidos,
    no las filas. Remuestreando filas la desviación sería 1/√1000 = 0,03; por partidos es 1/√20 = 0,22."""
    sums = np.array([50.0 if i % 2 else -50.0 for i in range(20)])
    draws = V.resample(sums, np.full(20, 50.0), n_boot=4000, seed=1)[:, 0]
    assert draws.std() == pytest.approx(1 / np.sqrt(20), rel=0.05)
    low, high = V.interval(draws)
    assert high - low == pytest.approx(2 * 1.645 / np.sqrt(20), rel=0.1)


def test_resampling_weighs_every_row_the_same():
    """Si todas las filas valen lo mismo, da igual qué partidos salgan y cuántas filas tenga cada uno."""
    counts = np.array([1.0, 5.0, 30.0, 2.0])
    assert np.allclose(V.resample(0.3 * counts, counts, n_boot=200, seed=3), 0.3)


def test_resampling_is_reproducible_and_handles_several_statistics_at_once():
    sums = np.arange(24, dtype=float).reshape(12, 2)
    counts = np.ones((12, 2))
    a, b = V.resample(sums, counts, n_boot=300, seed=5), V.resample(sums, counts, n_boot=300, seed=5)
    assert a.shape == (300, 2) and np.array_equal(a, b)
    assert not np.array_equal(a, V.resample(sums, counts, n_boot=300, seed=6))
    assert np.allclose(a[:, 1] - a[:, 0], 1.0)                 # mismos partidos en las dos columnas: diferencias emparejadas


def test_a_resample_without_rows_for_a_statistic_is_left_out():
    """Retorno con apuestas en un solo partido: en los remuestreos donde ese partido no sale no hay dato, no un cero."""
    sums, counts = np.array([[2.0], [0.0], [0.0]]), np.array([[4.0], [0.0], [0.0]])
    draws = V.resample(sums, counts, n_boot=500, seed=2)[:, 0]
    assert np.isnan(draws).any() and np.allclose(draws[~np.isnan(draws)], 0.5)
    assert V.interval(draws) == pytest.approx((0.5, 0.5))


def test_p_value_compares_the_difference_with_its_error_and_asks_more_of_few_matches():
    """Diferencia a 2 errores típicos de 0: p = 2,7 % con 30 partidos (t de Student con 29 grados de libertad)."""
    assert V.p_not_better(-0.02, 0.01, 30) == pytest.approx(0.0274718, abs=1e-6)
    assert V.p_not_better(-0.02, 0.01, 300) == pytest.approx(0.0232023, abs=1e-6)
    assert V.p_not_better(0.02, 0.01, 30) == pytest.approx(1 - 0.0274718, abs=1e-6)
    assert V.p_not_better(np.array([-0.02, 0.0]), np.array([0.01, 0.01]), 30) == pytest.approx([0.0274718, 0.5], abs=1e-6)


def test_p_value_of_a_tie_is_one_and_without_data_there_is_none():
    assert V.p_not_better(0.0, 0.0, 40) == 1.0                         # empate exacto: empatar no es superar
    assert V.p_not_better(-0.01, 0.0, 40) == 0.0                       # todos los partidos iguales y a favor
    assert np.isnan(V.p_not_better(np.nan, 0.01, 40)) and np.isnan(V.p_not_better(-0.01, np.nan, 40))
    assert np.isnan(V.p_not_better(-0.01, 0.01, 1))


# ----------------------------------------------------------------------------- tabla por familia

def test_table_has_one_row_per_family_with_errors_of_model_and_market_on_the_same_rows():
    rows = pd.concat([_rows(40, 6, model=0.6, fair=0.5), _rows(12, 2, model=0.5, fair=0.7, family="ganador")])
    t = V.family_table(rows, n_boot=BOOT).set_index("family")
    r = t.loc["total"]
    assert (r["sport"], r["matches"], r["n"]) == ("nba", 40, 240)
    assert r["brier_model"] == pytest.approx(0.26) and r["brier_market"] == pytest.approx(0.25)       # (0,16 + 0,36) / 2
    assert r["brier_diff"] == pytest.approx(0.01)
    assert (r["brier_low"], r["brier_high"]) == pytest.approx((0.01, 0.01))                           # todos los partidos iguales
    assert r["logloss_model"] == pytest.approx(-(np.log(0.6) + np.log(0.4)) / 2) and r["logloss_market"] == pytest.approx(np.log(2))
    assert r["logloss_diff"] == pytest.approx(r["logloss_model"] - r["logloss_market"])
    assert (t.loc["ganador", "matches"], t.loc["ganador", "n"]) == (12, 24)


def test_table_gives_the_error_of_the_difference_and_its_p_value_by_whole_matches():
    """200 partidos de una fila; la diferencia de Brier vale −0,09 en el 62 % y +0,11 en el resto: media −0,014, error
    típico 0,2·√(0,62·0,38/199) = 0,00688 y p = 2,2 %."""
    r = V.family_table(_rows(200, 1, model=0.6, fair=0.5, hit=lambda i, j: i % 50 < 31), n_boot=20_000).iloc[0]
    assert r["brier_diff"] == pytest.approx(-0.014) and r["brier_se"] == pytest.approx(0.006882, rel=0.02)
    assert r["p_brier"] == pytest.approx(0.0216, abs=0.003) and r["brier_low"] < -0.014 < r["brier_high"] < 0


def test_table_counts_each_match_once_even_if_its_rows_come_from_two_sources():
    rows = pd.concat([_rows(5, 2).assign(source="prueba"), _rows(5, 3).assign(source="registro")])
    assert V.family_table(rows, n_boot=BOOT).iloc[0][["matches", "n"]].tolist() == [5, 25]


def test_fewer_than_ten_matches_give_numbers_without_interval_or_test():
    r = V.family_table(_rows(9, 30), n_boot=BOOT).iloc[0]
    assert r["n"] == 270 and r["brier_diff"] == pytest.approx(0.01)
    assert np.isnan(r["brier_low"]) and np.isnan(r["brier_high"]) and np.isnan(r["p_brier"]) and np.isnan(r["brier_se"])


def test_rows_without_model_market_or_result_do_not_count():
    rows = _rows(10, 2)
    rows.loc[0, "model"], rows.loc[1, "fair"], rows.loc[2, "y"] = None, None, None
    assert V.family_table(rows, n_boot=BOOT).iloc[0]["n"] == 17


def test_calibration_looks_at_the_side_the_model_favours():
    """El modelo dice 30 % a algo que pasa 1 de cada 4 veces: su favorito (70 %) acierta 3 de cada 4."""
    r = V.family_table(_rows(40, 4, model=0.3, hit=lambda i, j: j == 0), n_boot=BOOT).iloc[0]
    assert (r["cal_says"], r["cal_happens"], r["cal_gap"]) == pytest.approx((0.7, 0.75, 0.05))
    assert r["cal_low"] == pytest.approx(0.05) and r["cal_high"] == pytest.approx(0.05)     # todos los partidos iguales


def test_return_and_closing_difference_come_from_the_bets():
    """Apuestas a cuota 2,00 que aciertan la mitad: retorno 0. Contra un cierre que les da 55 %: +10 %."""
    rows = _rows(20, 2)
    bets = rows.assign(odds=2.0, close_fair=0.55)[["sport", "family", "match_id", "odds", "y", "close_fair"]]
    bets.loc[0, "close_fair"] = None
    r = V.family_table(rows, bets, n_boot=BOOT).iloc[0]
    assert r["bets"] == 40 and r["ret"] == pytest.approx(0.0) and r["ret_low"] <= 0 <= r["ret_high"]
    assert r["clv_n"] == 39 and r["clv"] == pytest.approx(0.10) and r["clv_low"] == pytest.approx(0.10)


def test_family_without_bets_has_no_return():
    r = V.family_table(_rows(20, 2), n_boot=BOOT).iloc[0]
    assert r["bets"] == 0 and np.isnan(r["ret"]) and r["clv_n"] == 0 and np.isnan(r["clv"])


def test_calibration_bins_fold_to_the_favourite_and_give_an_interval_by_matches():
    rows = pd.concat([_rows(30, 2, model=0.35, hit=lambda i, j: False), _rows(30, 2, model=0.9, hit=lambda i, j: j == 0, start=100)])
    b = V.calibration_bins(rows, n_boot=BOOT)
    assert list(b["bin"]) == ["60–70 %", "85–100 %"] and list(b["n"]) == [60, 60] and list(b["matches"]) == [30, 30]
    assert b["says"].tolist() == pytest.approx([0.65, 0.9]) and b["happens"].tolist() == pytest.approx([1.0, 0.5])
    assert b["gap"].tolist() == pytest.approx([0.35, -0.4]) and b["gap_low"].tolist() == pytest.approx([0.35, -0.4])


# ----------------------------------------------------------------------------- corrección por familias examinadas

def test_holm_makes_the_smallest_p_pay_for_every_family_examined():
    assert V.holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])
    assert V.holm([0.5]) == pytest.approx([0.5]) and V.holm([0.4, 0.9]) == pytest.approx([0.8, 0.9])


def test_benjamini_hochberg_is_softer_than_holm_after_the_first():
    assert V.benjamini_hochberg([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.02, 0.04, 0.04, 0.02])


def test_families_without_a_test_do_not_count_as_examined():
    out = V.holm([0.01, np.nan, 0.04])
    assert out[0] == pytest.approx(0.02) and np.isnan(out[1]) and out[2] == pytest.approx(0.04)
    assert np.isnan(V.benjamini_hochberg([np.nan])[0])


def test_shrinkage_pulls_edges_toward_zero_by_how_noisy_they_are():
    post, prob, tau2 = V.shrink([0.02, -0.01], [0.01, 0.01])
    assert tau2 == pytest.approx(1.5e-4)                        # media de (ventaja² − error²)
    assert post == pytest.approx([0.012, -0.006])               # 0,6 × ventaja
    assert prob[0] == pytest.approx(0.9393, abs=1e-4) and prob[1] < 0.5


def test_shrinkage_leaves_nothing_when_the_edges_are_no_larger_than_their_noise():
    post, prob, tau2 = V.shrink([0.005, -0.004, 0.002], [0.01, 0.01, 0.01])
    assert tau2 == 0.0 and post == pytest.approx([0, 0, 0]) and prob == pytest.approx([0.5, 0.5, 0.5])


# ----------------------------------------------------------------------------- veredicto por familia

def _noisy(sport="nba", family="total", share=0.5, seed=0, matches=60, per_match=4):
    """Familia donde el modelo se separa del mercado al azar y la verdad queda en mercado + `share` × (modelo − mercado):
    0,5 = los dos se equivocan lo mismo (ninguna ventaja); 1 = el modelo es la verdad; 0 = lo es el mercado."""
    rng = np.random.default_rng(seed)
    n = matches * per_match
    fair = rng.uniform(0.3, 0.7, n)
    model = np.clip(fair + rng.normal(0, 0.08, n), 0.05, 0.95)
    y = (rng.uniform(size=n) < fair + share * (model - fair)).astype(float)
    return pd.DataFrame(dict(sport=sport, family=family, match_id=np.repeat(np.arange(matches), per_match), model=model, fair=fair, y=y))


def _slightly_better(family="buena"):
    """200 partidos de una fila: el modelo dice 60 %, el mercado 50 % y pasa el 62 %. Mejor que el mercado, por poco:
    sola, su p ronda el 2–3 %."""
    return _rows(200, 1, model=0.6, fair=0.5, hit=lambda i, j: i % 50 < 31, family=family)


def test_a_tie_passes_todays_rule_but_not_the_test():
    """Modelo idéntico al mercado: hoy pasa (error igual); con la prueba no, porque empatar no es superar."""
    t = V.family_tests(V.family_table(_rows(40, 6, model=0.5, fair=0.5), n_boot=BOOT)).iloc[0]
    assert t["eligible"] and t["today"] and t["p_brier"] == 1.0 and not t["passes"]


def test_a_model_that_really_beats_the_market_passes():
    rows = _rows(60, 4, model=0.8, fair=0.5, hit=lambda i, j: (i + j) % 5 != 0)            # acierta el 80 %
    t = V.family_tests(V.family_table(rows, n_boot=BOOT)).iloc[0]
    assert t["today"] and t["p_brier"] < 1e-6 and t["p_holm"] == t["p_brier"] and t["passes"]


def test_family_below_the_sample_bar_gets_no_verdict_and_says_how_far_it_is():
    few_rows = V.family_tests(V.family_table(_rows(40, 4, model=0.8, hit=lambda i, j: True), n_boot=BOOT)).iloc[0]
    assert not few_rows["eligible"] and not few_rows["passes"] and (few_rows["missing_n"], few_rows["missing_matches"]) == (40, 0)
    few_matches = V.family_tests(V.family_table(_rows(20, 12, model=0.8, hit=lambda i, j: True), n_boot=BOOT)).iloc[0]
    assert not few_matches["eligible"] and (few_matches["missing_n"], few_matches["missing_matches"]) == (0, 10)
    assert np.isnan(few_matches["p_holm"]) and few_matches["examined"] == 0


def test_more_families_examined_make_the_label_harder():
    """La misma familia pasa si es la única examinada y deja de pasar cuando se examinan otras nueve con ella."""
    good = _slightly_better()
    alone = V.family_tests(V.family_table(good, n_boot=BOOT)).set_index("family").loc["buena"]
    others = [_rows(60, 4, model=0.5, fair=0.5, sport=s, family=f"f{i}") for i, s in enumerate(["nba", "nhl", "football"] * 3)]
    many = V.family_tests(V.family_table(pd.concat([good, *others]), n_boot=BOOT)).set_index("family").loc["buena"]
    assert alone["p_brier"] == pytest.approx(many["p_brier"]) and 0.005 < alone["p_brier"] < 0.05
    assert (alone["examined"], many["examined"]) == (1, 10)
    assert alone["passes"] and not many["passes"] and many["p_holm"] == pytest.approx(10 * many["p_brier"])


def test_families_below_the_sample_bar_do_not_make_it_harder_for_the_rest():
    """Solo cuentan como examinadas las familias que tienen muestra para ser juzgadas."""
    small = [_rows(20, 2, model=0.5, fair=0.5, family=f"chica{i}") for i in range(9)]
    t = V.family_tests(V.family_table(pd.concat([_slightly_better(), *small]), n_boot=BOOT)).set_index("family")
    assert t.loc["buena", "examined"] == 1 and t.loc["buena", "passes"] and not t.drop(index="buena")["passes"].any()


def test_the_new_rule_is_never_easier_than_todays():
    """Empate, mejor por poco, claramente mejor, peor, y veinte familias al azar: quien pasa la regla nueva pasa la de hoy."""
    fixed = [_rows(60, 4, model=0.5, fair=0.5, family="empate"), _slightly_better("por poco"),
             _rows(60, 4, model=0.8, fair=0.5, hit=lambda i, j: (i + j) % 5 != 0, family="clara"),
             _rows(60, 4, model=0.8, fair=0.5, hit=lambda i, j: (i + j) % 2 == 0, family="peor")]
    random = [_noisy(family=f"f{i}", share=share, seed=i) for i, share in enumerate([0.0, 0.25, 0.5, 0.75, 1.0] * 4)]
    t = V.family_tests(V.family_table(pd.concat([*fixed, *random]), n_boot=BOOT)).set_index("family")
    for rule in ("passes", "passes_bh", "passes_shrink"):
        assert not (t[rule] & ~t["today"]).any()
    assert t.loc[["empate", "por poco", "clara", "peor"], "today"].tolist() == [True, True, True, False]
    assert t.loc[["empate", "por poco", "clara", "peor"], "passes"].tolist() == [False, False, True, False]


def test_todays_rule_lets_luck_through_and_the_test_stops_it():
    """Veinte familias sin ninguna ventaja (semillas fijas): con la regla de hoy pasa cerca de la mitad; con la prueba
    corregida, ninguna."""
    rows = pd.concat([_noisy(family=f"f{i}", seed=100 + i) for i in range(20)])
    t = V.family_tests(V.family_table(rows, n_boot=BOOT))
    assert 6 <= t["today"].sum() <= 14 and t["passes"].sum() == 0


def test_evidence_kept_as_sums_per_match_gives_the_same_numbers_as_the_rows():
    """La app no guarda filas sino sumas: con una fila por partido (selecciones y los dos errores sumados) sale lo mismo."""
    rows = pd.concat([_noisy(family="a", seed=1), _noisy(sport="nhl", family="b", share=1.0, seed=2, matches=90), _rows(5, 2, family="c")])
    sums = (rows.assign(se_model=V.brier(rows["model"], rows["y"]), se_market=V.brier(rows["fair"], rows["y"]))
            .groupby(["sport", "family", "match_id"], as_index=False).agg(n=("y", "size"), se_model=("se_model", "sum"), se_market=("se_market", "sum")))
    full, short = V.family_table(rows, n_boot=BOOT), V.evidence_table(sums, n_boot=BOOT)
    cols = ["sport", "family", "matches", "n", "brier_model", "brier_market", "brier_diff", "brier_low", "brier_high", "brier_se", "p_brier"]
    pd.testing.assert_frame_equal(full[cols], short[cols])
    assert list(short.columns) == V.TABLE_COLUMNS and short["logloss_model"].isna().all()
    verdict = ["eligible", "today", "p_holm", "passes"]
    pd.testing.assert_frame_equal(V.family_tests(full)[verdict], V.family_tests(short)[verdict])


def test_evidence_table_counts_a_match_once_even_if_it_comes_in_two_rows():
    sums = pd.DataFrame([dict(sport="nba", family="total", match_id=i % 5, n=2, se_model=0.5, se_market=0.4) for i in range(10)])
    r = V.evidence_table(sums, n_boot=BOOT).iloc[0]
    assert (r["matches"], r["n"]) == (5, 20) and (r["brier_model"], r["brier_market"]) == pytest.approx((0.25, 0.2))


# ----------------------------------------------------------------------------- dentro de un dossier

@pytest.mark.parametrize("n,expected", [(1, 0.0), (2, 0.56419), (3, 0.84628), (5, 1.16296), (10, 1.53875), (100, 2.50759), (1000, 3.24144)])
def test_expected_maximum_of_n_noises(n, expected):
    assert V.expected_max(n) == pytest.approx(expected, abs=2e-5)


def test_value_is_lowered_by_what_the_best_of_n_markets_gains_by_luck():
    """Cuota 2,00, w = 0,5 e intervalo del modelo 50–60 %: el ruido del valor es 2 × 0,5 × 0,0304 = 3,04 puntos."""
    assert V.value_noise(2.0, 0.5, (0.50, 0.60)) == pytest.approx(0.030397, abs=1e-6)
    assert V.adjusted_value(0.05, 2.0, 0.5, (0.50, 0.60), 1) == pytest.approx(0.05)               # un solo mercado: nada que corregir
    assert V.adjusted_value(0.05, 2.0, 0.5, (0.50, 0.60), 100) == pytest.approx(0.05 - 0.030397 * 2.50759, abs=1e-5)
    steps = [V.adjusted_value(0.05, 2.0, 0.5, (0.50, 0.60), n) for n in (1, 10, 100, 1000)]
    assert steps == sorted(steps, reverse=True)


def test_without_interval_there_is_no_corrected_value():
    assert V.adjusted_value(0.05, 2.0, 0.5, None, 50) is None and V.adjusted_value(0.05, 2.0, 0.5, (None, 0.6), 50) is None
    assert V.adjusted_value(None, 2.0, 0.5, (0.5, 0.6), 50) is None


def test_the_corrected_value_never_exceeds_the_stated_one():
    assert V.adjusted_value(0.05, 2.0, 0.0, (0.50, 0.60), 500) == pytest.approx(0.05)            # w = 0: el modelo no mueve el valor
    assert V.adjusted_value(0.05, 2.0, 0.5, (0.60, 0.50), 50) <= 0.05                            # intervalo al revés: mismo ancho


def test_the_correction_removes_the_luck_of_the_best_of_many_markets_without_value():
    """100 mercados que valen −4 %, cada uno con su ruido: el mejor aparenta valor; corregido, vuelve a −4 %. Si los
    mercados se mueven juntos hay menos suerte que repartir y la corrección se pasa: peca de prudente, nunca de optimista."""
    rng = np.random.default_rng(3)
    odds, w, sigma, n = 2.0, 0.5, 0.03, 100
    interval = (0.5 - 1.6449 * sigma, 0.5 + 1.6449 * sigma)
    own, shared = rng.normal(0, sigma, (20_000, n)), rng.normal(0, sigma, (20_000, 1))
    stated = -0.04 + odds * w * own.max(axis=1).mean()                     # valor declarado medio del elegido
    assert stated > 0.03 and V.adjusted_value(stated, odds, w, interval, n) == pytest.approx(-0.04, abs=0.002)
    together = -0.04 + odds * w * (np.sqrt(0.9) * shared + np.sqrt(0.1) * own).max(axis=1).mean()
    assert together < stated and V.adjusted_value(together, odds, w, interval, n) < -0.04
