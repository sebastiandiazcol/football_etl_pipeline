"""Herramienta que compara la simulación con las fórmulas de hoy en partidos ya jugados (`tools/sim_check.py`)."""
import numpy as np
import pandas as pd
import pytest

from analysis import confidence as c
from tests.test_confidence import _synthetic_team, _weights
from tools import sim_check as check

ACTUAL = dict(goals_for=2, goals_against=1, goals_ht_for=1, goals_ht_against=1, goals_2h_for=1, goals_2h_against=0,
              stats_missing=0, stats_missing_ht=0, stats_missing_2h=0,
              corners_for=6, corners_against=3, corners_ht_for=2, corners_ht_against=1, corners_2h_for=4, corners_2h_against=2)


def _record(match_id=7, date_key=20261201, tier=1, official=(20, 20), **actual):
    home, away = _synthetic_team(1), _synthetic_team(2)
    with check.formulas_before_simulation():
        table, aux = c.compute_all_markets(home, away, _weights(len(home)), _weights(len(away)), c.MarketSettings(),
                                           home_name="Local", away_name="Visita")
    return check.record_of(match_id, date_key, tier, list(official), table, aux, {**ACTUAL, **actual})


def test_table_of_a_match_reads_today_and_the_simulation_for_the_same_keys():
    table = check.match_table(_record())
    assert {"match_id", "date_key", "league", "publishes", "market_key", "group", "today", "sim", "outcome"} <= set(table.columns)
    assert table.market_key.is_unique and len(table) > 150
    goals = table[table.group == "goles partido"]
    assert len(goals) > 80 and (goals.sim - goals.today).abs().max() < 5e-4        # los goles del partido no se mueven
    by_key = table.set_index("market_key")
    assert by_key.loc["ft.1x2.1", "outcome"] == 1 and by_key.loc["ht.1x2.X", "outcome"] == 1 and by_key.loc["2h.1x2.2", "outcome"] == 0
    assert by_key.loc["htft.ht_ft.X/1", "outcome"] == 1 and by_key.loc["htft.ht_ft.X/1", "group"] == "descanso/final y ambas mitades"
    assert pd.isna(by_key.loc["ft.ah.-1.home", "outcome"])                         # 2-1 con −1: nula
    assert set(table.group.dropna()) >= {"goles partido", "goles 1T", "goles 2T", "descanso/final y ambas mitades"}
    assert table.publishes.all() and table.league.all()
    assert not check.match_table(_record(official=(20, 14))).publishes.any()       # un equipo con menos de 15 oficiales
    assert not check.match_table(_record(tier=2)).league.any()


def test_the_baseline_is_the_formula_of_each_half_not_what_the_app_publishes_now():
    """La herramienta compara con las cuentas de antes de la simulación (cada mitad en su tabla, total de conteos aparte),
    aunque la app ya publique las nuevas: dentro de `formulas_before_simulation` el análisis las calcula como antes."""
    home, away, w = _synthetic_team(1), _synthetic_team(2), _weights(10)
    live, _aux = c.compute_all_markets(home, away, w, w, c.MarketSettings(), home_name="Local", away_name="Visita")
    with check.formulas_before_simulation():
        assert c.HALVES_FROM_MATCH is False
        old, aux = c.compute_all_markets(home, away, w, w, c.MarketSettings(), home_name="Local", away_name="Visita")
    assert c.HALVES_FROM_MATCH is True and aux["halves"] == "tablas"
    half = live.market_key.str.startswith(("ht.", "2h.", "htft."))
    assert (live[half].prob.to_numpy() != old[half].prob.to_numpy()).mean() > 0.9
    record = _record()
    today = record["markets"].set_index("market_key").prob
    assert today["ht.1x2.1"] == old.set_index(["variant", "market_key"]).prob[("mezcla", "ht.1x2.1")]


def test_goal_rows_come_from_the_exact_count_not_from_the_draws():
    """Los goles se leen de la cuenta exacta (lo que la app publica): no cambian con el número de vueltas. Los conteos sí."""
    few, many = check.match_table(_record(), runs=400), check.match_table(_record(), runs=4000)
    assert list(few.market_key) == list(many.market_key)
    goals = few.market_key.str.startswith(("ft.", "ht.", "2h.", "htft.")).to_numpy()
    assert goals.sum() > 150 and (few.sim[goals].to_numpy() == many.sim[goals].to_numpy()).all()
    full = few[few.market_key.str.startswith("ft.")]
    assert (full.sim - full.today).abs().max() < 1e-9                              # el partido completo: la tabla publicada, exacta
    assert (few.sim[~goals].to_numpy() != many.sim[~goals].to_numpy()).any()


def test_table_of_a_match_carries_the_team_counts_by_family():
    table = check.match_table(_record())
    by_key = table.set_index("market_key")
    groups = set(table.group)
    for family in ("shots", "sot", "corners", "fouls", "cards"):
        assert {f"{family}: equipo, partido", f"{family}: total, partido", f"{family}: quién más, partido", f"{family}: equipo, mitades",
                f"{family}: total, mitades", f"{family}: quién más, mitades"} <= groups
    one_team = table[table.group.str.endswith("equipo, partido")]
    assert len(one_team) > 60 and (one_team.sim - one_team.today).abs().max() < 1e-3       # las líneas de un equipo no se mueven
    assert by_key.loc["count.corners_total.8.5.over", "outcome"] == 1 and by_key.loc["count.corners_1x2_ht.1", "outcome"] == 1
    assert by_key.loc["count.corners_away_2h.2.5.over", "outcome"] == 0
    assert pd.isna(by_key.loc["count.shots_1x2.1", "outcome"])                             # sin el dato de remates: no se liquida


def test_a_key_the_simulation_cannot_read_stays_out_of_the_table():
    table = check.match_table(_record())
    assert not table.market_key.str.startswith("count.red_card").any()             # la expulsión no se simula
    assert table.sim.notna().all()


def test_verdict_rows_count_each_market_once():
    """«Más de» y «menos de» son la misma apuesta vista de dos lados: cuenta una. El 1X2 y el descanso/final cuentan una vez,
    con la probabilidad que se dio a lo que pasó. Una apuesta nula no cuenta."""
    table = pd.DataFrame([
        dict(match_id=1, group="g", market_key="ft.ou.2.5.over", today=0.6, sim=0.7, outcome=1.0),
        dict(match_id=1, group="g", market_key="ft.ou.2.5.under", today=0.4, sim=0.3, outcome=0.0),
        dict(match_id=1, group="g", market_key="ft.1x2.1", today=0.5, sim=0.4, outcome=0.0),
        dict(match_id=1, group="g", market_key="ft.1x2.X", today=0.3, sim=0.35, outcome=1.0),
        dict(match_id=1, group="g", market_key="ft.1x2.2", today=0.2, sim=0.25, outcome=0.0),
        dict(match_id=1, group="g", market_key="ft.ah.-1.home", today=0.5, sim=0.5, outcome=None),
        dict(match_id=1, group="g", market_key="ft.ah.-1.away", today=0.5, sim=0.5, outcome=None),
        dict(match_id=1, group="g", market_key="ft.dc.1X", today=0.8, sim=0.75, outcome=1.0),
        dict(match_id=1, group="g", market_key="htft.both_halves.home", today=0.2, sim=0.25, outcome=0.0),     # no son dos lados de
        dict(match_id=1, group="g", market_key="htft.both_halves.away", today=0.1, sim=0.15, outcome=0.0),     # una misma apuesta
        dict(match_id=1, group="g", market_key="count.corners_home_2h.2.5.over", today=0.5, sim=0.6, outcome=0.0),
        dict(match_id=1, group="g", market_key="count.corners_home_2h.2.5.under", today=0.5, sim=0.4, outcome=1.0),
        dict(match_id=1, group="g", market_key="ft.dnb.2", today=0.3, sim=0.4, outcome=0.0),
        dict(match_id=1, group="g", market_key="ft.dnb.1", today=0.7, sim=0.6, outcome=1.0),
        dict(match_id=1, group="h", market_key="count.shots_1x2_ht.1", today=0.5, sim=0.6, outcome=1.0),
        dict(match_id=1, group="h", market_key="count.shots_1x2_ht.X", today=0.1, sim=0.1, outcome=0.0),
        dict(match_id=1, group="h", market_key="count.shots_1x2_ht.2", today=0.4, sim=0.3, outcome=0.0),
    ])
    rows = check.verdict_rows(table).set_index("market")
    assert sorted(rows.index) == ["count.corners_home_2h.2.5", "count.shots_1x2_ht", "ft.1x2", "ft.dc.1X", "ft.dnb", "ft.ou.2.5",
                                  "htft.both_halves.away", "htft.both_halves.home"]
    assert rows.loc["ft.dnb", "loss_sim"] == pytest.approx(-np.log(0.6)) and rows.loc["count.corners_home_2h.2.5", "loss_sim"] == pytest.approx(-np.log(0.4))
    assert rows.loc["ft.ou.2.5", "loss_today"] == pytest.approx(-np.log(0.6)) and rows.loc["ft.ou.2.5", "loss_sim"] == pytest.approx(-np.log(0.7))
    assert rows.loc["ft.1x2", "loss_today"] == pytest.approx(-np.log(0.3)) and rows.loc["ft.1x2", "loss_sim"] == pytest.approx(-np.log(0.35))
    assert rows.loc["count.shots_1x2_ht", "group"] == "h" and rows.loc["count.shots_1x2_ht", "loss_sim"] == pytest.approx(-np.log(0.6))


def test_comparison_resamples_whole_matches_and_gives_an_interval():
    """Una simulación que acierta siempre contra un 50 % fijo: la diferencia es −log 2 sin duda; dos cálculos iguales: cero."""
    rows = pd.DataFrame([dict(match_id=i // 4, loss_today=np.log(2), loss_sim=0.0) for i in range(80)])
    r = check.compare(rows)
    assert (r["matches"], r["rows"]) == (20, 80) and r["today"] == pytest.approx(np.log(2))
    assert r["diff"] == pytest.approx(-np.log(2)) and r["low"] == pytest.approx(-np.log(2)) and r["high"] == pytest.approx(-np.log(2))
    same = check.compare(rows.assign(loss_sim=rows.loss_today))
    assert same["diff"] == same["low"] == same["high"] == 0.0
    ids = np.repeat(np.arange(60), 5)                                              # mejor en la mitad de los partidos, peor en la otra
    r = check.compare(pd.DataFrame(dict(match_id=ids, loss_today=0.6, loss_sim=0.6 + np.where(ids % 2 == 0, 0.1, -0.1))))
    assert r["diff"] == pytest.approx(0.0)
    assert r["low"] < 0 < r["high"] and check.verdict(r) == "empate"
    assert check.verdict(dict(low=0.001, high=0.02)) == "peor" and check.verdict(dict(low=-0.02, high=-0.001)) == "mejor"


def test_zone_says_what_was_promised_and_what_happened_between_60_and_85():
    table = pd.DataFrame(dict(match_id=np.arange(10) // 2, today=[0.65] * 10, sim=[0.75] * 5 + [0.9] * 5, outcome=[1, 1, 1, 0, 1, 1, 1, 1, 1, 0]))
    today, sim = check.zone(table, "today"), check.zone(table, "sim")
    assert (today["rows"], today["said"], today["happened"]) == (10, pytest.approx(0.65), pytest.approx(0.8))
    assert (sim["rows"], sim["said"], sim["happened"]) == (5, pytest.approx(0.75), pytest.approx(0.8))


def test_crossings_list_what_enters_and_leaves_the_seventy_zone():
    table = pd.DataFrame(dict(match_id=[1, 1, 2, 2, 3], today=[0.69, 0.72, 0.71, 0.5, 0.8], sim=[0.71, 0.68, 0.69, 0.75, 0.9],
                              outcome=[1, 0, 1, 1, None]))
    got = check.crossings(table)
    assert got["enter"] == dict(rows=2, said=pytest.approx(0.73), happened=1.0)
    assert got["leave"] == dict(rows=2, said=pytest.approx(0.715), happened=0.5)
