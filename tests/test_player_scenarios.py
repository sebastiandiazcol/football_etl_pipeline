"""Sección 10, segunda parte: «titular, suplente» en fútbol.

Cada jugador lleva sus tres bases de minutos (titular, suplente e historial, que es la que se usa sin alineación
publicada) y sus probabilidades se recalculan con cualquiera de ellas con la fórmula de siempre. La prueba fuerte: el
escenario «titular» de un archivo sin alineación dice lo mismo que el archivo exportado con ese jugador de titular.
"""
import numpy as np
import pandas as pd
import pytest

from analysis import player_scenarios as ps
from analysis import players as pl
from tests.test_players import _rows

KEYS = ["player.shots.mixto.2", "player.sot.mixto.1", "player.goal.fijo.1", "ft.ou.2.5.over"]


def _games() -> pd.DataFrame:
    mixed = _rows(1, "Mixto", 1, 16, 88, 1, total_shots=3, shots_on_target=1, fouls_committed=1)
    for r in mixed[1::2]:                                   # uno de cada dos partidos entra desde el banquillo
        r.update(minutes_played=20, is_starter=0, total_shots=1, shots_on_target=0, fouls_committed=0)
    fixed = _rows(2, "Fijo", 1, 16, 90, 1, total_shots=2, shots_on_target=1)
    bench = _rows(3, "Banco", 1, 16, 15, 0, total_shots=1)
    return pd.DataFrame(mixed + fixed + bench)


def test_every_player_carries_his_three_minute_bases():
    out = pl.player_rates(_games()).set_index("player_name")
    m = out.loc["Mixto"]
    assert m["minutes_starter"] == pytest.approx(88) and m["minutes_sub"] == pytest.approx(20)
    assert 20 < m["minutes_history"] < 88 and m["expected_minutes"] == m["minutes_history"]      # sin alineación: su historial
    assert out.loc["Fijo", "minutes_sub"] == pl.SUB_DEFAULT_MINUTES              # nunca entró de suplente
    assert out.loc["Banco", "minutes_starter"] == pl.STARTER_DEFAULT_MINUTES     # nunca fue titular
    assert out.loc["Banco", "minutes_sub"] == pytest.approx(15)


def test_the_bases_do_not_depend_on_the_lineup_and_the_one_in_use_is_expected_minutes():
    plain = pl.player_rates(_games()).set_index("player_name")
    lined = pl.player_rates(_games(), probable_ids={1}).set_index("player_name")
    for c in ("minutes_starter", "minutes_sub", "minutes_history"):
        assert (lined[c] == plain[c]).all()
    assert lined.loc["Mixto", "expected_minutes"] == lined.loc["Mixto", "minutes_starter"]
    assert lined.loc["Fijo", "expected_minutes"] == lined.loc["Fijo", "minutes_sub"]            # no figura en la alineación


def test_a_scenario_says_what_the_file_would_say_with_that_lineup():
    plain = pl.player_rates(_games()).set_index("player_name").loc["Mixto"]
    as_starter = pl.player_rates(_games(), probable_ids={1}).set_index("player_name").loc["Mixto"]
    as_sub = pl.player_rates(_games(), probable_ids={2}).set_index("player_name").loc["Mixto"]
    for basis, row in (("minutes_history", plain), ("minutes_starter", as_starter), ("minutes_sub", as_sub)):
        got = pl.scenario_probs(plain, plain[basis])
        assert set(got) == set(pl.PROB_COLUMNS)
        for c in pl.PROB_COLUMNS:
            assert got[c] == pytest.approx(row[c], abs=1e-12), (basis, c)
    sub, start = pl.scenario_probs(plain, plain["minutes_sub"]), pl.scenario_probs(plain, plain["minutes_starter"])
    assert sub["p_shot_1"] < plain["p_shot_1"] < start["p_shot_1"]


def test_no_scenario_without_enough_matches_or_without_minutes():
    few = pl.player_rates(pd.DataFrame(_rows(1, "Nuevo", 1, 5, 90, 1, total_shots=2))).iloc[0]
    assert all(np.isnan(v) for v in pl.scenario_probs(few, 75.0).values())
    ok = pl.player_rates(_games()).set_index("player_name").loc["Mixto"]
    assert all(np.isnan(v) for v in pl.scenario_probs(ok, 0.0).values())


def test_rows_for_the_players_with_a_price_today():
    players = pl.player_rates(_games())
    rows = ps.rows(players, KEYS)
    assert [r["player"] for r in rows] == ["Fijo", "Mixto"]                 # con cuota hoy; de más a menos minutos esperados
    mixto, base = rows[1], players.set_index("player_name").loc["Mixto"]
    assert mixto["team"] == "T1" and mixto["today"] == "history" and mixto["official"] is False
    assert mixto["minutes"] == {"starter": pytest.approx(88), "sub": pytest.approx(20), "history": pytest.approx(base["minutes_history"])}
    assert [(m["market_key"], m["label"]) for m in mixto["markets"]] == [("player.shots.mixto.2", "2+ remates"),
                                                                        ("player.sot.mixto.1", "1+ tiros a puerta")]
    shots = mixto["markets"][0]
    assert shots["history"] == pytest.approx(base["p_shot_2"]) and shots["sub"] < shots["history"] < shots["starter"]
    assert [r["player"] for r in ps.rows(players, KEYS, first=["Mixto"])] == ["Mixto", "Fijo"]   # los de una fila impresa, antes


def test_rows_say_which_basis_the_file_uses_today():
    official = pl.player_rates(_games(), probable_ids={1}, lineup_by_team={1: "oficial"})
    by = {r["player"]: r for r in ps.rows(official, KEYS)}
    assert (by["Mixto"]["today"], by["Mixto"]["official"]) == ("starter", True)
    assert (by["Fijo"]["today"], by["Fijo"]["official"]) == ("sub", True)
    probable = {r["player"]: r for r in ps.rows(pl.player_rates(_games(), probable_ids={1}), KEYS)}
    assert (probable["Mixto"]["today"], probable["Mixto"]["official"]) == ("starter", False)
    out = {r["player"]: r for r in ps.rows(pl.player_rates(_games(), unavailable_ids={1}), KEYS)}
    assert "Mixto" not in out                                               # baja: no hay escenario que mirar


def test_a_basis_without_minutes_has_no_probability_and_the_other_two_stay():
    """Quien nunca entró cuando fue suplente espera 0 minutos en esa base: sin probabilidad, como en el archivo."""
    games = _games()
    games.loc[(games.player_id == 1) & (games.is_starter == 0), "minutes_played"] = 0
    players = pl.player_rates(games)
    row = next(r for r in ps.rows(players, KEYS) if r["player"] == "Mixto")
    assert row["minutes"]["sub"] == 0 and row["markets"][0]["sub"] is None and row["markets"][0]["starter"] > 0
    cell = f"{row['markets'][0]['starter'] * 100:.0f}/sin dato/{row['markets'][0]['history'] * 100:.0f}"
    assert f"| {cell} |" in ps.markdown([row])


def test_old_results_without_the_bases_give_no_rows():
    old = pl.player_rates(_games()).drop(columns=["minutes_starter", "minutes_sub", "minutes_history"])
    assert ps.rows(old, KEYS) == [] and ps.rows(None, KEYS) == [] and ps.markdown([]) == ""


def test_table_is_printed_only_while_the_lineup_is_not_official(monkeypatch):
    players = pl.player_rates(_games())
    text = ps.markdown(ps.rows(players, KEYS))
    assert text.startswith("### Escenarios por jugador: titular / suplente / sin alineación publicada")
    assert "| Jugador | Hoy | Minutos | Marca | 2+ remates | 1+ tiros a puerta |" in text          # solo mercados con cuota hoy
    history = players.set_index("player_name").loc["Mixto", "minutes_history"]
    assert f"| Mixto (T1) | sin alineación | 88/20/{history:.0f} | — |" in text
    assert "| Fijo (T1) | sin alineación | 90/15/90 |" in text
    assert "solo cambian los minutos" in text and "se descarta" in text and "en %" in text
    shots = next(r for r in ps.rows(players, KEYS) if r["player"] == "Mixto")["markets"][0]
    assert f"| {shots['starter'] * 100:.0f}/{shots['sub'] * 100:.0f}/{shots['history'] * 100:.0f} |" in text
    official = pl.player_rates(_games(), probable_ids={1, 2}, lineup_by_team={1: "oficial"})
    assert ps.markdown(ps.rows(official, KEYS)) == ""                        # con alineación oficial ya es un hecho
    monkeypatch.setattr(ps, "LIMIT", 1)
    assert "Fijo (T1)" in ps.markdown(ps.rows(players, KEYS)) and "Mixto (T1)" not in ps.markdown(ps.rows(players, KEYS))
