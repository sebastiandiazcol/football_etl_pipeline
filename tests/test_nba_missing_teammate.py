"""«Falta un compañero» (NBA): una figura que jugó el último partido de su equipo hoy no sale. El motor reparte parte de
sus minutos, el dossier imprime cómo quedan las filas de sus compañeros y ninguna selección cambia por eso."""
import numpy as np
import pytest

from sports.basketball import missing_teammate as mt
from sports.basketball import player_bridge as nb
from sports.basketball.player_engine import load_params
from tests import test_nba_player_bridge as B
from tests.test_nba_player_bridge import fresh_engine  # noqa: F401
from tests.test_nba_player_engine import context, league, params, project


def shared(out_today, positions=None, **over):
    pg, tg = league()
    par = params(new_absence_share=0.7, new_absence_same_position=2.0, **over)
    return project(pg, tg, par=par, positions=positions), project(pg, tg, ctx=context(out_today=frozenset(out_today)), par=par, positions=positions)


def test_seventy_percent_of_the_stars_minutes_go_to_his_teammates_only():
    before, after = shared({101})
    assert 101 not in after
    mates = [p for p in after if p < 200]
    assert sum(after[p].minutes - before[p].minutes for p in mates) == pytest.approx(0.7 * before[101].minutes)
    assert all(after[p].minutes > before[p].minutes for p in mates)
    assert all(after[p].minutes == before[p].minutes for p in after if p > 200)          # el rival no se mueve
    assert after[107].stats["reb"].prob_over(3.5) > before[107].stats["reb"].prob_over(3.5)
    assert "falta" in after[107].stats["reb"].why


def test_who_shares_his_position_gets_double_weight():
    _, plain = shared({101})
    _, placed = shared({101}, positions={101: "PG", 107: "PG", 108: "SG"})
    before, _ = shared(set())
    gain = lambda run, p: run[p].minutes - before[p].minutes  # noqa: E731
    assert gain(placed, 107) / gain(placed, 108) == pytest.approx(2 * gain(plain, 107) / gain(plain, 108))


def test_nobody_out_changes_nothing():
    before, after = shared(set())
    assert {p: q.minutes for p, q in before.items()} == {p: q.minutes for p, q in after.items()}


def test_the_published_configuration_is_the_measured_one():
    par = load_params()
    assert (par.new_absence_share, par.new_absence_same_position, par.new_absence_minutes, par.new_absence_games) == (0.7, 2.0, 24.0, 10)


def test_only_regulars_who_played_the_last_team_game_are_scenarios():
    pg, tg = league()
    par = params(new_absence_minutes=24.0, new_absence_games=10)
    names = lambda pg: {p.player_id for p in mt.stars(pg, tg, context(), par)[1] if p.player_id < 200}  # noqa: E731
    assert names(pg) == {101, 102, 103, 104, 105, 106}
    gone = pg[~((pg.player_id == 101) & (pg.game_id == 119))]                             # ya faltó el último: sus compañeros ya lo reflejan
    assert names(gone) == {102, 103, 104, 105, 106}


def row(ref, player, family, side, line, model, team="Norte"):
    return dict(ref=ref, kind="player", player=player, team=team, family=family, side=side, line=line, model=model, label=f"{player} {family}",
                odds=1.5, house="Rushbet")


def test_the_dossier_prints_the_scenario_and_no_selection_moves(sport_json):
    d = B.dossier(sport_json)
    scen = d["json"]["scenarios"]["missing_teammate"]
    assert scen["stars"] and scen["share"] == 0.7
    for star in scen["stars"]:
        assert star["player"] not in {r["player"] for r in star["rows"]}
        for r in star["rows"]:
            assert r["team"] == star["team"] and 0.0 <= r["model_out"] <= 1.0 and r["minutes_out"] > r["minutes"]
            if r["side"] == "over":
                assert r["model_out"] >= r["model"] - 1e-9
            else:
                assert r["model_out"] <= r["model"] + 1e-9
    printed = {r["ref"] for s in scen["stars"] for r in s["rows"] if r["ref"]}
    assert ("### Escenarios: falta un compañero" in d["md"]) == bool(printed)


def test_the_switch_off_leaves_the_dossier_without_the_scenario(sport_json, monkeypatch):
    on = B.dossier(sport_json)
    monkeypatch.setattr(mt, "ENABLED_KEY", "no_existe")
    off = B.dossier(sport_json)
    assert off["json"]["scenarios"] == {}
    assert off["json"]["selections"] == on["json"]["selections"] and "falta un compañero»" not in off["md"].split("## 5.")[0]


def test_a_failure_drops_the_scenario_but_never_the_dossier(sport_json, monkeypatch):
    def broken(*a, **k):
        raise ValueError("roto")

    monkeypatch.setattr(mt, "stars", broken)
    d = B.dossier(sport_json)
    assert d["json"]["scenarios"] == {} and d["json"]["selections"]


def test_a_doubtful_star_goes_first_and_a_missing_one_that_already_missed_is_not_repeated():
    found = [dict(player="A", team="Norte", minutes=30.0, status=None), dict(player="B", team="Norte", minutes=25.0, status="Duda"),
             dict(player="C", team="Sur", minutes=33.0, status=None)]
    assert [s["player"] for s in mt.order(found)] == ["B", "C", "A"]


def test_probabilities_are_moved_by_the_engines_own_change():
    assert mt.moved(0.60, 0.55, 0.65) == pytest.approx(0.70)
    assert mt.moved(0.98, 0.50, 0.70) == 1.0 and mt.moved(None, 0.5, 0.6) is None
    assert np.isfinite(mt.moved(0.02, 0.9, 0.1))


def test_without_rows_from_the_engine_nothing_is_computed(sport_json, monkeypatch):
    calls = []
    monkeypatch.setattr(nb, "projection", lambda *a, **k: calls.append(1))
    d = B.dossier(sport_json, wired=False)
    assert calls == [] and d["json"]["scenarios"] == {}
