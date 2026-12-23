"""Sentido de los totales de bwin (365Scores): se lee de los precios, línea por línea; lo que no se puede leer queda fuera.

Las filas son reales (historial de bwin guardado el 21/12/2026). 365Scores llama «Menos de» a la primera opción en todas
las líneas, sea cual sea su precio, así que el texto no dice cuál es cuál.
"""
import pandas as pd
import pytest

from sports.config import load_sport
from sports.reference_odds import _first_is_over, parse_lines


def _total(line_id, value, first, second, kind=45):
    """Una línea de total como llega: (cuota, cuota de apertura) de la opción 1 («Menos de») y de la 2 («Más de»)."""
    return {"lineId": line_id, "bookmakerId": 4, "lineTypeId": kind, "internalOptionValue": value,
            "options": [{"num": n, "name": name, "rate": {"decimal": o}, "originalRate": {"decimal": o0}}
                        for n, name, (o, o0) in ((1, "Menos de", first), (2, "Más de", second))]}


NHL_4774810 = {"lines": [      # 5,5 fue la primera línea y es la más pareja; 6 y 5 llegaron después
    _total(2511919326, "5.5", (1.95, 2.08), (1.87, 1.72)),
    _total(2512199638, "6", (2.18, 1.91), (1.65, 1.91)),
    _total(2512958107, "5", (1.5, 1.36), (2.54, 3.0))]}
NHL_4774809 = {"lines": [      # la primera línea (5,5) es de un extremo; la más pareja (6) llegó después
    _total(2511919204, "5.5", (2.1, 2.07), (1.71, 1.71)),
    _total(2512204627, "6", (2.0, 1.87), (1.83, 1.95)),
    _total(2512291636, "6.5", (1.62, 1.62), (2.16, 2.16))]}
NHL_4774811 = {"lines": [      # las líneas no van todas en el mismo sentido: antes este partido se quedaba sin total
    _total(2511919205, "6.5", (1.74, 1.74), (2.07, 2.07)),
    _total(2512206028, "6", (1.87, 1.85), (1.95, 1.98)),
    _total(2512433967, "5.5", (1.67, 2.19), (2.1, 1.59))]}
NHL_4774928 = {"lines": [      # la línea 6 solo se aparta 0,7 puntos de la 6,5: menos que el redondeo de las cuotas
    _total(2545625992, "6", (1.78, 1.83), (2.0, 2.0)),
    _total(2545668952, "7", (2.6, 2.65), (1.48, 1.45)),
    _total(2545668955, "6.5", (2.0, 1.98), (1.83, 1.78))]}
NBA_4812528 = {"lines": [      # escalera habitual de la NBA: la línea principal a precios iguales
    _total(2527428401, "215", (1.82, 2.07), (1.97, 1.72), 34),
    _total(2527688716, "214.5", (1.87, 2.0), (1.87, 1.74), 34),
    _total(2527688775, "214", (1.95, 2.05), (1.8, 1.71), 34)]}
NBA_4812529 = {"lines": [      # dos líneas: la primera quedó con su precio viejo y la nueva está a precios iguales
    _total(2529237075, "212", (2.04, 2.07), (1.76, 1.72), 34),
    _total(2530446326, "211.5", (1.86, 1.92), (1.86, 1.89), 34)]}


def _totals(sport, payload):
    d = parse_lines(load_sport(sport), payload)
    return d[d["family"] == "total"], d.attrs["totals_left_out"]


def _over(d, line):
    return d[(d["side"] == "over") & (d["line"] == line)].iloc[0]


def test_later_lines_are_read_and_the_even_first_line_is_left_out():
    """La línea principal (5,5 a 1,95 / 1,87) admite las dos lecturas: no se fuerza con el sentido de las otras."""
    d, left_out = _totals("nhl", NHL_4774810)
    assert sorted(set(d["line"])) == [5.0, 6.0] and left_out == 1
    assert _over(d, 5.0)["odds"] == 1.5 and _over(d, 6.0)["odds"] == 2.18      # en las dos, «más de» es la primera opción
    assert _over(d, 5.0)["fair"] > 0.6 > 0.45 > _over(d, 6.0)["fair"]


def test_outer_first_line_is_read_and_the_even_later_line_is_left_out():
    d, left_out = _totals("nhl", NHL_4774809)
    assert sorted(set(d["line"])) == [5.5, 6.5] and left_out == 1
    assert _over(d, 5.5)["odds"] == 1.71 and _over(d, 6.5)["odds"] == 2.16     # aquí «más de» es la segunda opción
    assert _over(d, 5.5)["opening"] == 1.71 and _over(d, 6.5)["opening"] == 2.16


def test_each_line_is_read_on_its_own_not_one_sense_per_game():
    """En 5,5 «más de» es la primera opción y en 6,5 la segunda: con un solo sentido por partido no salía ningún total."""
    d, left_out = _totals("nhl", NHL_4774811)
    assert sorted(set(d["line"])) == [5.5, 6.5] and left_out == 1
    assert _over(d, 5.5)["odds"] == 1.67 and _over(d, 6.5)["odds"] == 2.07
    assert _over(d, 5.5)["fair"] > _over(d, 6.5)["fair"]


def test_a_difference_smaller_than_the_tolerance_does_not_decide():
    lines = [dict(line=6.0, a=1.78, b=2.0), dict(line=6.5, a=2.0, b=1.83), dict(line=7.0, a=2.6, b=1.48)]
    assert _first_is_over(lines) == [None, None, True]
    assert _first_is_over(lines, tolerance=0.0) == [True, None, True]
    d, left_out = _totals("nhl", NHL_4774928)
    assert sorted(set(d["line"])) == [7.0] and left_out == 2 and _over(d, 7.0)["odds"] == 2.6


def test_equal_prices_need_no_reading_and_carry_no_opening():
    d, left_out = _totals("nba", NBA_4812528)
    assert sorted(set(d["line"])) == [214.0, 214.5, 215.0] and left_out == 0
    assert _over(d, 214.0)["odds"] == 1.8 and _over(d, 215.0)["odds"] == 1.97
    main = d[d["line"] == 214.5]
    assert set(main["side"]) == {"over", "under"} and set(main["odds"]) == {1.87}
    assert main["fair"].tolist() == pytest.approx([0.5, 0.5]) and main["opening"].isna().all()


def test_stale_first_line_is_read_against_the_new_main_line():
    d, left_out = _totals("nba", NBA_4812529)
    assert sorted(set(d["line"])) == [211.5, 212.0] and left_out == 0
    assert _over(d, 212.0)["odds"] == 2.04 and _over(d, 212.0)["fair"] < 0.5


def test_a_single_line_is_kept_only_at_equal_prices():
    uneven, left_out = _totals("nhl", {"lines": NHL_4774811["lines"][:1]})
    assert uneven.empty and left_out == 1
    even, left_out = _totals("nba", {"lines": NBA_4812529["lines"][1:]})
    assert len(even) == 2 and left_out == 0


def test_every_kept_line_has_both_sides_and_no_margin_left():
    for sport, payload in (("nhl", NHL_4774810), ("nhl", NHL_4774809), ("nhl", NHL_4774811), ("nba", NBA_4812528)):
        d, _ = _totals(sport, payload)
        by_line = d.groupby("line")
        assert (by_line["side"].nunique() == 2).all() and by_line["fair"].sum().tolist() == pytest.approx([1.0] * len(by_line))
        assert (d["overround"] > 0).all() and pd.api.types.is_float_dtype(d["line"])


def test_no_totals_means_nothing_left_out():
    assert parse_lines(load_sport("nhl"), {}).attrs["totals_left_out"] == 0
