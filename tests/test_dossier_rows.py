"""Sección 10, fase 1: cada fila que el usuario puede elegir (CON VALOR, candidatas y «fallan un solo filtro») trae las
doce cosas de la especificación: cálculo usado y por qué, probabilidad, intervalo, mercado, mezcla, cuota, casa, hora,
cuota mínima, valor, costo y muestra. Solo presentación: nada de esto cambia un filtro ni un número ya publicado."""
from types import SimpleNamespace

import pytest

from core.selection import classify

DV = {"ranges": [[1.30, 1.60], [1.65, 2.35]], "max_cost": 0.08, "max_diff": 0.2, "max_per_range": 3, "max_per_type": 2}
CV = {"min_value": 0.03, "max_cost": 0.08, "max_diff": 0.15, "min_odds": 1.5, "max_odds": 2.35, "max_odds_main": 3.5,
      "min_value_main": 0.05, "min_simple_value": 0.0}
RAW = {"selection": {"diversion": DV, "con_valor": CV, "main_families": ["ganador"], "player_min_minutes": 75,
                     "max_failing_shown": 20, "same_bias": 0.08}}
CFG = SimpleNamespace(key="nba", label="Baloncesto · NBA", timezone="America/Bogota", raw=RAW)
FOOT = SimpleNamespace(key="football", label="Fútbol", raw=RAW)
AT = "2026-12-06T14:30:00+00:00"                       # 09:30 en Colombia
GOALS = dict(calc="goles+xG", calc_name="goles esperados con la media de goles y xG de los últimos partidos",
             calc_why="hay xG suficiente en la muestra")
HALF = dict(calc="goles 1T", calc_name="los goles esperados del partido repartidos por mitad",
            calc_why="no hay xG por mitad")


def _row(label="Total más de 2.5", **kw):
    """Fila ya clasificada con las reglas reales, como las que entregan los tres deportes."""
    s = {**dict(kind="team", family="total", side="over", label=label, model=0.55, fair=0.54, odds=1.75, w=0.15, house="Rushbet",
                ci90=(0.48, 0.61), sample=20, w_n=546, w_matches=155, w_estimated=True, family_ok=False, w_family="total",
                obs_total=0.6, n_total=40, obs_venue=0.6, n_venue=19, p_simple=0.56, same_bias=False, odds_at=AT, **GOALS), **kw}
    return {**s, **classify(CFG, s), "shown": True, "hidden_reason": None}


def _value_row(**kw):
    return _row("Gana A", family="ganador", model=0.62, fair=0.52, odds=1.9, w=0.5, ci90=(0.55, 0.70), family_ok=True,
                w_family="ganador", p_simple=0.6, **kw)


# ----------------------------------------------------------------------------- cuota mínima

def _lowest_that_holds(row: dict, main: bool) -> float:
    """Con las reglas reales, cuota a cuota: la más baja desde la que el valor llega a su umbral sin interrupción
    hasta la cuota de hoy (si hoy lo cumple) o la primera que lo cumple (si hoy no)."""
    top = CV["max_odds_main"] if main else CV["max_odds"]
    prices = [round(1.50 + i / 100, 2) for i in range(int(round((top - 1.50) * 100)) + 1)]

    def ok(p):
        fails = classify(CFG, {**row, "odds": p})["failed_value"]
        return "valor < 3 %" not in fails and "cuota fuera de rango" not in fails
    good = [p for p in prices if ok(p)]
    if not good:
        return None
    if not ok(row["odds"]):
        return good[0]
    p = row["odds"]
    while round(p - 0.01, 2) in good:
        p = round(p - 0.01, 2)
    return p


@pytest.mark.parametrize("model, fair, w, odds, family", [
    (0.62, 0.52, 0.5, 2.00, "ganador"),      # principal dentro del rango normal
    (0.42, 0.34, 0.5, 2.80, "ganador"),      # principal por encima de 2.35: su umbral es 5 %
    (0.47, 0.41, 0.5, 2.40, "ganador"),      # el umbral del 3 % cae justo bajo 2.35 y el del 5 % justo encima
    (0.47, 0.41, 0.5, 2.30, "ganador"),      # la misma mezcla, pagando hoy dentro del rango normal
    (0.62, 0.52, 0.5, 2.00, "total"),        # no principal
    (0.55, 0.54, 0.15, 1.75, "total"),       # sin valor hoy: la cuota que haría falta
    (0.75, 0.63, 0.15, 1.48, "total"),       # candidata típica de tramo bajo
])
def test_minimum_price_is_the_lowest_one_that_keeps_the_value_threshold(model, fair, w, odds, family):
    from core.selection import min_prices

    row = _row(model=model, fair=fair, w=w, odds=odds, family=family, obs_total=0.99, obs_venue=0.99, p_simple=0.99,
               ci90=(fair + 0.001, 0.99), family_ok=True)
    got = min_prices(CFG, row)["min_odds_value"]
    expected = _lowest_that_holds(row, family == "ganador")
    if expected is None or expected <= 1.50:                 # fuera de lo que se puede comprobar con el rango de cuotas
        assert got is not None
    else:
        assert got == pytest.approx(expected, abs=1e-9), (got, expected)


def test_minimum_price_of_a_candidate_is_still_the_break_even_one():
    from core.selection import min_prices

    r = _row()
    p = min_prices(CFG, r)
    assert r["column"] == "CANDIDATA" and p["min_odds_even"] == round(1 / r["mix"], 2) == 1.85
    assert p["min_odds_value"] == 1.91 and 0.03 <= r["mix"] * 1.91 - 1 < 0.035 and r["mix"] * 1.90 - 1 < 0.03
    assert min_prices(CFG, {**r, "mix": None}) == {"min_odds_value": None, "min_odds_even": None}


# ----------------------------------------------------------------------------- filas con referencia

def test_references_are_written_short():
    from core.selection import refs_text

    assert refs_text(["C1", "C2", "C3", "F1", "F2", "F5"]) == "C1–C3, F1, F2 y F5"
    assert refs_text(["V1"]) == "V1" and refs_text(["V1", "C1"]) == "V1 y C1" and refs_text([]) == ""


def _sels():
    hidden = {**_row("Oculta"), "shown": False, "hidden_reason": "ya hay 3 mejores en ese tramo de cuota"}
    return [_value_row(), _row("Total más de 2.5"), _row("1T: B menos de 0.5", odds=1.48, model=0.75, fair=0.63, w_n=0, w_matches=0,
                                                        w_estimated=False, w_family="total por equipo", ci90=(0.66, 0.83), **HALF),
            hidden, _row("Falla costo", fair=0.50, model=0.52), _row("Falla dos", fair=0.50, model=0.80)]


def test_every_printed_row_gets_a_reference_and_its_minimum_prices():
    from sports.dossier import annotate

    sels = _sels()
    before = [dict(r) for r in sels]
    out = annotate(CFG, sels)
    assert sels == before                                                    # no toca las filas que recibe
    assert [r["label"] for r in out] == [r["label"] for r in sels]
    assert [r["ref"] for r in out] == ["V1", "C2", "C1", None, "F1", None]   # candidatas: por tramo, como en la tabla
    for old, new in zip(sels, out):
        assert all(new[k] == v for k, v in old.items())                      # solo se añaden campos
        assert set(new) - set(old) == {"ref", "min_odds_value", "min_odds_even"}
    assert out[0]["column"] == "CON VALOR" and out[0]["min_odds_value"] == 1.81 and out[1]["min_odds_even"] == 1.85
    assert annotate(CFG, out) == out                                         # repetirlo no cambia nada


def test_candidates_table_has_time_interval_calculation_sample_and_family_record():
    from sports.dossier import selection_block

    text = "\n".join(selection_block(CFG, _sels()))
    head = next(x for x in text.splitlines() if x.startswith("| N.º | Tramo |"))
    for col in ("Hora", "Intervalo 90 %", "Cálculo", "Muestra (partidos)", "Familia: w (muestra)", "Cuota mínima (1 ÷ mezcla)",
                "Resultado medio por 100", "Probabilidad (mezcla)", "Modelo", "Mercado", "Costo", "Cuota", "Casa"):
        assert f"| {col} |" in head, col
    line = next(x for x in text.splitlines() if x.startswith("| C1 |"))
    assert "1T: B menos de 0.5" in line and "| 06/12 09:30 |" in line and "| 66–83 % |" in line and "| goles 1T |" in line
    assert "| 20 |" in line and "| total por equipo: 0.15 (n=0, 0 partidos, por defecto; sin prueba) |" in line
    other = next(x for x in text.splitlines() if x.startswith("| C2 |"))
    assert "| total: 0.15 (n=546, 155 partidos; sin prueba) |" in other and "| 1.85 |" in other and "| 48–61 % |" in other


def test_value_and_failing_tables_have_time_calculation_sample_and_minimum_price():
    from sports.dossier import selection_block

    text = "\n".join(selection_block(CFG, _sels()))
    heads = [x for x in text.splitlines() if x.startswith("| N.º | Selección |")]
    assert len(heads) == 2                                                   # CON VALOR y sección 6
    for head in heads:
        for col in ("Hora", "Cálculo", "Muestra (partidos)", "Cuota mínima (valor ≥ umbral)", "Familia: w (muestra)",
                    "Intervalo 90 %", "Modelo", "Mercado", "Mezcla", "Valor", "Costo", "Cuota", "Casa"):
            assert f"| {col} |" in head, col
    value = next(x for x in text.splitlines() if x.startswith("| V1 |"))
    assert "Gana A" in value and "| 1.81 |" in value and "| 06/12 09:30 |" in value and "| goles+xG |" in value
    assert "| ganador: 0.50 (n=546, 155 partidos; prueba superada) |" in value
    failing = next(x for x in text.splitlines() if x.startswith("| F1 |"))
    assert "Falla costo" in failing and "costo > 8 %" in failing and "| 20 |" in failing
    # la familia de F1 no ha pasado la prueba frente al mercado: ninguna cuota le da etiqueta de valor
    assert "| total: 0.15 (n=546, 155 partidos; sin prueba) |" in failing
    cell = lambda head, line: dict(zip((h.strip() for h in head.split("|")), (c.strip() for c in line.split("|"))))  # noqa: E731
    assert cell(heads[1], failing)["Cuota mínima (valor ≥ umbral)"] == "sin prueba"
    assert cell(heads[0], value)["Cuota mínima (valor ≥ umbral)"] == "1.81"


def test_legend_says_that_a_family_without_proof_gets_no_value_label():
    from sports.dossier import selection_block

    text = "\n".join(selection_block(CFG, _sels()))
    legend = " ".join(text[:text.index("Mercados revisados")].split())
    assert "«sin prueba» = la familia no ha pasado la prueba frente al mercado" in legend
    assert "ninguna de sus filas puede llevar etiqueta de valor" in legend
    assert "en una familia sin prueba ninguna cuota da etiqueta de valor" in legend
    assert "mercado mejor" not in text and "modelo igual o mejor" not in text
    assert "Falla dos" not in text and "Oculta" not in text


def test_legend_explains_the_new_columns_and_each_calculation_of_the_printed_rows():
    from sports.dossier import selection_block

    text = "\n".join(selection_block(CFG, _sels()))
    legend = text[:text.index("Mercados revisados")]
    for word in ("Hora", "Muestra", "Cálculo", "Cuota mínima", "1 ÷ mezcla", "umbral", "Resultado medio por 100", "Familia"):
        assert word in legend, word
    calc = next(x for x in legend.splitlines() if x.startswith("Cálculos de las filas de hoy"))
    assert "**goles+xG** = goles esperados con la media de goles y xG de los últimos partidos (hay xG suficiente en la muestra)" in calc
    assert "**goles 1T** = los goles esperados del partido repartidos por mitad (no hay xG por mitad)" in calc
    same = "\n".join(selection_block(CFG, [*_sels(), _row("2T", odds=1.48, model=0.75, fair=0.63, **{**HALF, "calc": "goles 2T"})]))
    assert "**goles 1T**, **goles 2T** = los goles esperados del partido repartidos por mitad (no hay xG por mitad)" in same
    only_value = "\n".join(selection_block(CFG, [_value_row()]))
    assert "**goles 1T**" not in only_value and "**goles+xG**" in only_value            # solo los de las filas impresas


def test_legend_names_the_printed_rows_whose_family_has_not_been_measured():
    from sports.dossier import selection_block

    text = "\n".join(selection_block(CFG, _sels()))
    line = next(x for x in text.splitlines() if x.startswith("Familias sin medir en las filas de hoy"))
    assert "total por equipo (n=0): C1" in line and "ganador" not in line and "total (" not in line
    assert "Familias sin medir" not in "\n".join(selection_block(CFG, [_value_row()]))


def test_block_still_prints_rows_that_lack_the_new_fields():
    """Filas mínimas (sin cálculo, hora, muestra ni intervalo): «sin dato», nunca un error ni un 0."""
    from sports.dossier import selection_block

    bare = SimpleNamespace(raw=RAW, label="Fútbol")
    row = dict(label="VISIBLE", odds=2.0, house="Rushbet", column="CANDIDATA", model=0.5, fair=0.47, w=0.15, mix=0.4745,
               value=-0.051, cost=0.06, failed_value=["x"], failed_fun=[], shown=True, hidden_reason=None)
    text = "\n".join(selection_block(bare, [row, {**row, "label": "CERCA", "column": None, "failed_fun": ["costo > 8 %"]}]))
    line = next(x for x in text.splitlines() if "VISIBLE" in x)
    assert line.startswith("| C1 |") and line.count("sin dato") >= 4 and "| 2.11 |" in line
    assert next(x for x in text.splitlines() if "CERCA" in x).startswith("| F1 |")
    assert "Cálculos de las filas de hoy" not in text


def test_football_price_history_is_printed_only_in_football():
    from sports.dossier import selection_block

    assert "Antecedentes por tramo de cuota (fútbol)" in "\n".join(selection_block(FOOT, _sels()))
    assert "Antecedentes" not in "\n".join(selection_block(CFG, _sels()))


# ----------------------------------------------------------------------------- «Qué confirmar» dentro del bloque

def test_what_to_confirm_is_printed_inside_section_5_and_cites_the_rows():
    from core import confirm
    from sports.dossier import confirm_items, selection_block

    facts = confirm.Facts(lineup="probable", providers=1)
    lines = selection_block(CFG, _sels(), "## 5. Selecciones que PASAN", "## 6. Fallan un solo filtro", facts=facts)
    text = "\n".join(lines)
    start, fails = text.index("### Qué confirmar antes de apostar"), text.index("## 6. Fallan un solo filtro")
    assert text.index("### Candidatas") < start < fails                     # dentro de la sección 5: no se añade ninguna sección
    block = text[start:fails]
    assert "| Qué confirmar | Dónde | Selecciones que afecta | Si no se cumple |" in block
    assert "| V1 (Gana A), C1 (1T: B menos de 0.5) y C2 (Total más de 2.5) |" in block        # las tres que se pueden elegir
    assert "| V1 (Gana A) y C1 (1T: B menos de 0.5) |" in block               # las dos que están a más de 8 puntos del mercado
    assert "F1" not in block                                                  # la sección 6 no se puede elegir
    items = confirm_items(CFG, _sels(), facts)
    assert [i["affects"] for i in items][0] == ["V1", "C1", "C2"] and all(set(i) == {"what", "where", "affects", "otherwise"} for i in items)
    assert "Qué confirmar" not in "\n".join(selection_block(CFG, _sels()))    # quien no pasa los hechos del partido no la pide


def test_what_to_confirm_says_so_when_there_is_nothing_to_choose():
    from core import confirm
    from sports.dossier import selection_block

    text = "\n".join(selection_block(CFG, [_row("Falla costo", fair=0.50, model=0.52)], facts=confirm.Facts(lineup=None)))
    assert "### Qué confirmar antes de apostar" in text and "Nada que confirmar" in text
