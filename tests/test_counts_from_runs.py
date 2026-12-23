"""Remates, tiros a puerta y córners de la regresión (futbol-v10): el total del partido, «quién tiene más» y todo lo de las mitades
se leen de las 20.000 vueltas de la simulación conjunta (`match_sim.joint_counts`), donde los dos equipos van ligados como se
midió. Las líneas de un equipo en el partido completo no se mueven, ni las faltas, ni las tarjetas."""
import numpy as np
import pandas as pd
import pytest

from analysis import confidence as c
from analysis import count_engine as CE
from analysis import match_sim as sim
from tests.test_confidence import _synthetic_team, _weights

N = 12
NAMES = dict(home_name="Local FC", away_name="Visita FC")
FAMILIES = ("shots", "sot", "corners")


@pytest.fixture(scope="module")
def match():
    teams = [_synthetic_team(team, N).assign(team_id=team, opponent_id=np.arange(N) + rivals, match_id=np.arange(N) + 100 * team,
                                             rank_recent=np.arange(N), competition_tier=1) for team, rivals in ((1, 10), (2, 40))]
    engine = CE.build(*teams, tier=1)
    assert not engine.skipped
    return teams, engine


def _markets(match, engine=True, **kw):
    teams, built = match
    return c.compute_all_markets(*teams, _weights(N), _weights(N), c.MarketSettings(count_engine=built if engine else None), **NAMES, **kw)


def _formula(monkeypatch, match, **kw):
    """Las mismas filas con el total como Poisson y los dos equipos como independientes, como hasta futbol-v9."""
    with monkeypatch.context() as patch:
        patch.setattr(c, "COUNTS_FROM_RUNS", False)
        return _markets(match, **kw)


def _moved(key: str) -> bool:
    """Las filas que pasan a leerse de las vueltas."""
    parts = key.split(".")
    if parts[0] != "count" or not parts[1].startswith(FAMILIES):
        return False
    scope = parts[1]
    if scope.endswith(("_ht", "_2h")):
        return True                                                              # mitades: equipo, total y quién más
    return scope.endswith("_total") or scope in ("sot_1x2", "corners_1x2")      # partido: total y quién más (remates no)


def test_only_totals_who_has_more_and_halves_of_the_engine_families_move(match, monkeypatch):
    new, aux = _markets(match)
    old, old_aux = _formula(monkeypatch, match)
    assert list(new.market_key) == list(old.market_key)
    moved = new.market_key.map(_moved)
    assert moved.sum() > 150 and (~moved).sum() > 400
    pd.testing.assert_frame_equal(new[~moved], old[~moved])                      # goles, faltas, tarjetas y un equipo en el partido: idénticos
    change = np.abs(new[moved].prob.to_numpy() - old[moved].prob.to_numpy())
    assert 0.005 < change.max() < 0.15 and (change > 0).mean() > 0.9
    assert isinstance(aux["runs"], sim.Runs) and old_aux["runs"] is None
    for family in FAMILIES:
        assert "total" in aux["counts"]["ft"][family]["joint"] and "joint" not in old_aux["counts"]["ft"][family]
        assert set(aux["counts"]["ht"][family]["joint"]) == {"total", "home", "away", "most"}
    assert "most" not in aux["counts"]["ft"]["shots"]["joint"] and "most" in aux["counts"]["ft"]["corners"]["joint"]
    assert "joint" not in aux["counts"]["ft"]["fouls"] and set(aux["runs"].counts) == set(FAMILIES)


def test_moved_rows_are_what_the_runs_say(match):
    table, aux = _markets(match)
    runs = aux["runs"]
    rows = table[table.market_key.map(_moved)].set_index("market_key").prob
    for key, p in rows.items():
        assert p == pytest.approx(runs.prob(key), abs=1e-12), key
    for family in FAMILIES:
        for period, suffix in (("ft", ""), ("ht", "_ht"), ("2h", "_2h")):
            block = aux["counts"][period][family]
            home, away = runs._pair(family, period)
            assert block["quantiles_total"][0.5] == int(np.sort(home + away)[runs.n // 2 - 1])
            most = [table.set_index("market_key").prob[f"count.{family}_1x2{suffix}.{side}"] for side in ("1", "X", "2")]
            assert sum(most) == pytest.approx(1.0)


def test_one_team_lines_of_the_match_agree_with_the_runs(match):
    """No se tocan, pero las vueltas dicen lo mismo: por eso el total y los equipos ya no se contradicen."""
    table, aux = _markets(match)
    rows = table.set_index("market_key").prob
    one_team = [k for k in rows.index if k.startswith("count.") and k.split(".")[1] in [f"{f}_{s}" for f in FAMILIES for s in ("home", "away")]]
    assert len(one_team) > 60
    assert max(abs(rows[k] - aux["runs"].prob(k)) for k in one_team) < 1e-3


def test_the_two_teams_are_tied_as_measured(match):
    """Con los dos equipos ligados (quien remata más deja rematar menos) el total varía menos que si fueran independientes y más
    que la cuenta de hoy, que lo trata como si no tuviera más azar que el de un Poisson."""
    _table, aux = _markets(match)
    home, away = aux["runs"]._pair("shots", "ft")
    block = aux["counts"]["ft"]["shots"]
    assert np.corrcoef(home, away)[0, 1] < -0.1
    assert block["total"]["mean"] < float((home + away).var()) < block["home"]["var"] + block["away"]["var"]
    assert float((home + away).mean()) == pytest.approx(block["total"]["mean"], abs=0.02)


def test_without_the_regression_nothing_is_read_from_the_runs(match, monkeypatch):
    plain, aux = _markets(match, engine=False)
    old, _aux = _formula(monkeypatch, match, engine=False)
    pd.testing.assert_frame_equal(plain, old)                                    # copas y partidos sin regresión: la cuenta de hoy
    assert aux["runs"] is None


def test_the_resampling_keeps_its_formula_and_the_band_follows_the_number(match, monkeypatch):
    teams, engine = match
    ranked, _aux = _markets(match, only_ranked=True)
    pd.testing.assert_frame_equal(ranked, _formula(monkeypatch, match, only_ranked=True)[0])
    boot = c.bootstrap_markets(*teams, _weights(N), _weights(N), c.MarketSettings(count_engine=engine), B=40, **NAMES)
    new = c.attach_confidence(_markets(match)[0], boot, 8.0, 8.0).set_index("market_key")
    old = c.attach_confidence(_formula(monkeypatch, match)[0], boot, 8.0, 8.0).set_index("market_key")
    moved = new.index.map(_moved) & new.p05.notna() & (new.p05 > 0.001) & (new.p95 < 0.999)
    assert moved.sum() > 100
    assert np.allclose(new.width[moved], old.width[moved], atol=1e-12)
    assert (new.p05[moved] <= new.prob[moved] + 1e-12).all() and (new.prob[moved] <= new.p95[moved] + 1e-12).all()


def test_same_inputs_give_the_same_runs(match):
    one, aux = _markets(match)
    two, again = _markets(match)
    pd.testing.assert_frame_equal(one, two)
    assert np.array_equal(aux["runs"].counts["corners"], again["runs"].counts["corners"]) and aux["runs"].seed == again["runs"].seed
