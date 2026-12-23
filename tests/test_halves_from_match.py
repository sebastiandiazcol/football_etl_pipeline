"""Goles por mitad y descanso/final (futbol-v10): salen del marcador del partido completo repartido entre las dos mitades
(`match_sim.goal_law`). El partido completo no se mueve y las mitades suman siempre lo que dice el partido."""
import numpy as np
import pandas as pd
import pytest

from analysis import confidence as c
from analysis import match_sim as sim
from analysis import models as m
from tests.test_confidence import _synthetic_team, _weights

HALF_KEYS = ("ht.", "2h.", "htft.")


def _markets(settings=None, **kw):
    home, away = _synthetic_team(1), _synthetic_team(2)
    return c.compute_all_markets(home, away, _weights(len(home)), _weights(len(away)), settings or c.MarketSettings(),
                                 home_name="Local", away_name="Visita", **kw)


def _formula(monkeypatch, **kw):
    """Las mismas filas con cada mitad en su propia tabla, como hasta futbol-v9."""
    with monkeypatch.context() as patch:
        patch.setattr(c, "HALVES_FROM_MATCH", False)
        return _markets(**kw)


def _probs(table, variant="mezcla"):
    return table[table.variant == variant].set_index("market_key").prob


def test_full_time_rows_do_not_move(monkeypatch):
    new, _aux = _markets()
    old, _aux = _formula(monkeypatch)
    assert list(new.market_key) == list(old.market_key) and list(new.variant) == list(old.variant)
    halves = new.market_key.str.startswith(HALF_KEYS)
    assert (~halves).sum() > 300 and halves.sum() > 150
    pd.testing.assert_frame_equal(new[~halves], old[~halves])                    # partido completo y todos los conteos: idénticos
    moved = np.abs(new[halves].prob.to_numpy() - old[halves].prob.to_numpy())
    assert 0.0005 < moved.max() < 0.05                                           # las mitades cambian poco: es la forma, no la media


@pytest.mark.parametrize("share", [None, (0.50, 0.30)])
def test_half_rows_are_what_the_readers_say_about_the_match_table(share):
    table, aux = _markets(c.MarketSettings(first_half_share=share))
    for variant in ("mezcla", "goles"):
        full, first = aux["lambdas"]["ft"][variant], aux["lambdas"]["ht"][variant]
        parts = tuple(first[k] / full[k] for k in ("lam_home", "lam_away"))
        assert parts == pytest.approx(share or (m.first_half_goal_share(),) * 2)
        law = sim.goal_law(aux["mats_by_variant"][variant]["ft"], parts)
        rows = _probs(table, variant)
        rows = rows[rows.index.str.startswith(HALF_KEYS)]
        assert len(rows) > (80 if variant == "goles" else 90)
        for key, p in rows.items():
            assert p == pytest.approx(law.prob(key), abs=1e-12), (variant, key)


def test_half_time_full_time_adds_up_to_the_published_result():
    """Lo que antes se contradecía en el mismo dossier: sumando descanso/final sale el resultado del partido y el del descanso."""
    table, aux = _markets()
    rows = _probs(table)
    for code in ("1", "X", "2"):
        assert sum(rows[f"htft.ht_ft.{half}/{code}"] for half in ("1", "X", "2")) == pytest.approx(rows[f"ft.1x2.{code}"], abs=1e-9)
        assert sum(rows[f"htft.ht_ft.{code}/{final}"] for final in ("1", "X", "2")) == pytest.approx(rows[f"ht.1x2.{code}"], abs=1e-9)
    no_goal = (1 - rows["ht.ou.0.5.over"]) + (1 - rows["2h.ou.0.5.over"]) - (1 - rows["ft.ou.0.5.over"])     # alguna mitad sin gol
    assert rows["htft.goal_both_halves.no"] == pytest.approx(no_goal, abs=1e-9)
    assert rows["htft.goal_both_halves.yes"] < rows["ft.ou.1.5.over"]
    assert aux["halves"] == "partido"
    assert aux["ht_ft"]["ht_ft"]["1/1"] == rows["htft.ht_ft.1/1"] and aux["ht_ft"]["goal_in_both_halves"] == rows["htft.goal_both_halves.yes"]
    assert np.allclose(aux["ht_ft"]["ft_matrix"], aux["mats"]["ft"], atol=1e-12)
    assert m.goal_markets_from_matrix(aux["mats"]["ht"], period="ht")["1x2"]["1"] == rows["ht.1x2.1"]      # las tablas de `aux` son las de las filas


def test_what_each_half_expects_stays_where_it_was():
    """Cambia la forma (ya no hay una tabla aparte por mitad); lo esperado de cada mitad sigue siendo su parte del partido."""
    _table, aux = _markets()
    goals = np.arange(aux["mats"]["ft"].shape[0])
    for period in ("ht", "2h"):
        mat, lam = aux["mats"][period], aux["lambdas"][period]["mezcla"]
        assert mat.sum() == pytest.approx(1.0)
        assert mat.sum(axis=1) @ goals == pytest.approx(lam["lam_home"], rel=2e-3)
        assert mat.sum(axis=0) @ goals == pytest.approx(lam["lam_away"], rel=2e-3)


def test_the_resampling_keeps_its_formula_and_says_what_it_gave(monkeypatch):
    new, _aux = _markets(only_ranked=True)
    old, aux = _formula(monkeypatch, only_ranked=True)
    pd.testing.assert_frame_equal(new, old)                                      # el remuestreo no reparte nada en cada vuelta
    assert aux["halves"] == "tablas"
    home, away, w = _synthetic_team(1), _synthetic_team(2), _weights(10)
    boot = c.bootstrap_markets(home, away, w, w, c.MarketSettings(), B=30, home_name="Local", away_name="Visita").set_index("market_key")
    formula = _probs(old)
    assert len(boot) == len(formula) and np.allclose(boot.point[formula.index], formula, atol=1e-12)
    empty = c.bootstrap_markets(home, away, w, w, c.MarketSettings(), B=0, home_name="Local", away_name="Visita")
    assert list(empty.columns) == ["market_key", "p05", "p95", "n_samples", "point"]


def test_the_band_keeps_its_width_around_the_published_number(monkeypatch):
    home, away, w = _synthetic_team(1), _synthetic_team(2), _weights(10)
    boot = c.bootstrap_markets(home, away, w, w, c.MarketSettings(), B=60, home_name="Local", away_name="Visita")
    new = c.attach_confidence(_markets()[0], boot, 8.0, 8.0).set_index("market_key")
    old = c.attach_confidence(_formula(monkeypatch)[0], boot, 8.0, 8.0).set_index("market_key")
    banded = new[new.p05.notna()]
    assert len(banded) > 250 and (banded.p05 >= 0).all() and (banded.p95 <= 1).all()
    assert (banded.p05 <= banded.prob + 1e-12).all() and (banded.prob <= banded.p95 + 1e-12).all()
    halves = banded.index.str.startswith(("ht.", "2h."))
    assert halves.sum() > 60 and (banded.prob[halves] != old.prob[banded.index][halves]).mean() > 0.9
    inside = halves & (banded.p05 > 0.001) & (banded.p95 < 0.999)                # donde el 0 o el 100 % no recortan la banda
    assert inside.sum() > 40
    assert np.allclose(banded.width[inside], old.width[banded.index][inside], atol=1e-12)               # mismo ancho que hoy…
    assert np.allclose((banded.prob - banded.p05)[inside], (old.prob - old.p05)[banded.index][inside], atol=1e-12)   # …y misma forma
    pd.testing.assert_frame_equal(banded[~halves], old.loc[banded.index][~halves])                      # el resto, como estaba
    plain = boot[["market_key", "p05", "p95"]]                                   # una banda que no dice de qué número salió no se mueve
    assert c.attach_confidence(_markets()[0], plain, 8.0, 8.0).p05.notna().sum() == len(banded)


def test_same_inputs_give_the_same_numbers():
    one, _aux = _markets()
    two, _aux = _markets()
    pd.testing.assert_frame_equal(one, two)
