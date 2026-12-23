"""Herramienta que compara dos `datos_completos.json` (`tools/dossier_compare.py`): lo que ya estaba no cambia."""
import json

import pytest

from tools import dossier_compare as dc

BEFORE = {"meta": {"template_version": "plantilla-6", "model_version": "futbol-v8"},
          "selections": [{"label": "Más de 2.5", "model": 0.568, "mix": 0.544, "column": "CANDIDATA", "failed_fun": [],
                          "failed_value": ["valor < 3 %"], "ci90": [0.47, 0.66], "shown": True},
                         {"label": "Gana A", "model": 0.402, "mix": None, "column": None, "failed_fun": ["cuota fuera de rango"],
                          "failed_value": ["valor < 3 %"], "ci90": None, "shown": True}],
          "markets": [{"key": "ft.ou.2.5.over", "prob": 0.568}]}


def _after(**change):
    after = json.loads(json.dumps(BEFORE))
    after["meta"]["template_version"] = "plantilla-7"
    for s in after["selections"]:
        s.update(calc="goles+xG", odds_at="2026-12-19T16:13:00+00:00")
    after["selections"][0].update(change)
    return after


def test_new_fields_are_allowed_and_counted():
    r = dc.compare(BEFORE, _after(), ignore=("meta.template_version",))
    assert r.ok and not r.changed and not r.missing
    assert r.new == {"selections[].calc": 2, "selections[].odds_at": 2}
    assert r.ignored == ["meta.template_version"]
    assert r.leaves == r.same == 20                    # todas las hojas de «antes» menos la ignorada


def test_a_changed_number_or_a_changed_classification_is_reported_with_its_place():
    r = dc.compare(BEFORE, _after(model=0.5681), ignore=("meta.template_version",))
    assert not r.ok and r.changed == [("selections[0].model", 0.568, 0.5681)]
    r = dc.compare(BEFORE, _after(column=None), ignore=("meta.template_version",))
    assert r.changed == [("selections[0].column", "CANDIDATA", None)]
    r = dc.compare(BEFORE, _after(failed_value=["valor < 3 %", "otro"]), ignore=("meta.template_version",))
    assert not r.ok and r.changed[0][0] == "selections[0].failed_value"       # una lista más larga también es un cambio


def test_a_field_that_disappears_or_a_version_left_out_of_the_ignore_list_fails():
    after = _after()
    del after["selections"][1]["label"]
    r = dc.compare(BEFORE, after, ignore=("meta.template_version",))
    assert not r.ok and r.missing == ["selections[1].label"]
    assert dc.compare(BEFORE, _after()).changed == [("meta.template_version", "plantilla-6", "plantilla-7")]


def test_numbers_are_compared_exactly_unless_a_tolerance_is_given():
    close = _after(model=0.568 + 1e-13)
    assert not dc.compare(BEFORE, close, ignore=("meta.template_version",)).ok
    assert dc.compare(BEFORE, close, ignore=("meta.template_version",), tolerance=1e-9).ok
    assert not dc.compare(BEFORE, _after(model=0.57), ignore=("meta.template_version",), tolerance=1e-9).ok
    assert not dc.compare({"a": 1}, {"a": True}).ok and not dc.compare({"a": None}, {"a": 0}).ok     # tipos distintos


def test_ignore_accepts_a_pattern_for_every_item_of_a_list():
    before = {"rivals": [{"ppg": 1.2, "fetched_at": "x"}, {"ppg": 1.0, "fetched_at": "x"}]}
    after = {"rivals": [{"ppg": 1.2, "fetched_at": "y"}, {"ppg": 1.0, "fetched_at": "z"}]}
    r = dc.compare(before, after, ignore=("rivals[].fetched_at",))
    assert r.ok and r.ignored == ["rivals[0].fetched_at", "rivals[1].fetched_at"] and r.leaves == 2


def test_selection_summary_counts_columns_and_filters():
    s = dc.selection_summary(BEFORE["selections"])
    assert s == {"filas": 2, "CON VALOR": 0, "CANDIDATA": 1, "ninguna": 1, "mostradas": 1,
                 "filtros": {"cuota fuera de rango": 1}}


def test_command_line_compares_two_files_and_fails_on_a_change(tmp_path, capsys):
    a, b, c = (tmp_path / n for n in ("a.json", "b.json", "c.json"))
    a.write_text(json.dumps(BEFORE), encoding="utf-8")
    b.write_text(json.dumps(_after()), encoding="utf-8")
    c.write_text(json.dumps(_after(model=0.9)), encoding="utf-8")
    assert dc.main([str(a), str(b)]) == 0
    out = capsys.readouterr().out
    assert "0 cambiadas" in out and "selections[].calc" in out and "CANDIDATA 1 → 1" in out
    assert dc.main([str(a), str(c)]) == 1
    assert "selections[0].model" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        dc.main([str(a)])
