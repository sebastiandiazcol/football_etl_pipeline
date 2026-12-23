"""Simulación conjunta de un partido de fútbol (`analysis/match_sim.py`): una sola tanda de vueltas de la que salen todos los mercados."""
import numpy as np
import pytest

from analysis import match_sim as S
from analysis import models as m

N = S.RUNS
FT_KEYS_2WAY = ["ft.btts.yes", "ft.btts.no", "ft.clean_sheet.home", "ft.clean_sheet.away", "ft.win_to_nil.home", "ft.win_to_nil.away"]


def table(lam_home=1.56, lam_away=1.40, rho=-0.10):
    return m.dixon_coles_matrix(lam_home, lam_away, rho)


def goals_only(lam_home=1.56, lam_away=1.40, share=(0.44, 0.44), seed=7, **kw):
    return S.simulate(S.MatchInputs(goal_table=table(lam_home, lam_away), goal_first_half=share, seed=seed), **kw)


def published(mat, period="ft"):
    """Las probabilidades que hoy salen de la tabla, por clave de mercado (misma cuenta que `confidence._goal_rows`)."""
    mk = m.goal_markets_from_matrix(mat, period=period)
    out = {f"{period}.1x2.{k}": v for k, v in mk["1x2"].items()}
    out.update({f"{period}.dc.{k}": v for k, v in mk["double_chance"].items()})
    out.update({f"{period}.dnb.{k}": v for k, v in mk["dnb"].items()})
    out.update({f"{period}.btts.{k}": v for k, v in mk["btts"].items()})
    for name, key in (("ou", "ou"), ("home_totals", "home_totals"), ("away_totals", "away_totals")):
        for line, d in mk[key].items():
            out.update({f"{period}.{name}.{line:g}.{side}": p for side, p in d.items()})
    for line, d in mk["ah"].items():
        out.update({f"{period}.ah.{line:g}.home": d["home"], f"{period}.ah.{line:g}.away": d["away"]})
    for line, d in mk.get("h3w", {}).items():
        out.update({f"{period}.h3w.{line:g}.{k}": v for k, v in d.items()})
    out.update({f"{period}.clean_sheet.{k}": v for k, v in mk["clean_sheet"].items()})
    out.update({f"{period}.win_to_nil.{k}": v for k, v in mk["win_to_nil"].items()})
    return out


# ----------------------------------------------------------------------------- azar reproducible

def test_uniforms_come_from_raw_integers_and_are_pinned():
    """Los sorteos salen de los enteros crudos de PCG64, no de las distribuciones de numpy (que pueden cambiar entre versiones).
    Los primeros valores quedan escritos aquí: si otra máquina u otra versión diera otros, esta prueba lo dice."""
    u = S.Stream(4732585, "goles").uniform(5)
    pinned = ["0x1.4092538f0416ep-2", "0x1.1f37385550848p-4", "0x1.59c89ddc683c4p-3", "0x1.6b11843a54dfap-2", "0x1.7f6f5c7f0270cp-3"]
    assert u.tolist() == [float.fromhex(x) for x in pinned]                      # 0,3130581909…, 0,0701210213…: bit a bit
    assert np.array_equal(S.Stream(4732585, "goles").uniform(5), u)
    assert not np.array_equal(S.Stream(4732585, "conteos").uniform(5), u)          # cada uso tiene su propia serie
    assert not np.array_equal(S.Stream(4732586, "goles").uniform(5), u)
    big = S.Stream(1, "x").uniform(200_000)
    assert 0.0 <= big.min() and big.max() < 1.0 and abs(big.mean() - 0.5) < 0.002


def test_stratified_draw_gives_every_value_its_share_and_follows_the_key():
    """Sorteo por turnos: cada valor recibe su parte exacta de vueltas (a menos de una) y a mayor clave, mayor valor."""
    p = np.array([0.5004, 0.2503, 0.1251, 0.1242])
    key = S.Stream(3, "clave").normal(20_000)
    got = S.stratified_draw(np.zeros(20_000, dtype=int), np.cumsum(p), key, np.array([0.37]))
    assert np.abs(np.bincount(got, minlength=4) - 20_000 * p).max() < 1.0
    assert key[got == 0].max() < key[got == 1].min() and key[got == 2].max() < key[got == 3].min()
    groups = (S.Stream(3, "grupo").uniform(20_000) < 0.3).astype(int)              # dos grupos, cada uno con su reparto
    cdf = np.cumsum([[0.2, 0.8, 0.0], [0.0, 0.5, 0.5]], axis=1)
    got = S.stratified_draw(groups, cdf, key, np.array([0.1, 0.9]))
    for g, row in enumerate(([0.2, 0.8, 0.0], [0.0, 0.5, 0.5])):
        inside = got[groups == g]
        assert np.abs(np.bincount(inside, minlength=3) - len(inside) * np.array(row)).max() < 1.0


def test_small_groups_are_not_biased_towards_the_likely_values():
    """Con grupos de una sola vuelta, redondear al valor más probable daría siempre el mismo; el desplazamiento al azar da a
    cada valor su probabilidad."""
    n = 30_000
    got = S.stratified_draw(np.arange(n), np.tile(np.cumsum([0.6, 0.3, 0.1]), (n, 1)), np.zeros(n), S.Stream(1, "turno").uniform(n))
    assert np.bincount(got, minlength=3) / n == pytest.approx([0.6, 0.3, 0.1], abs=0.01)


# ----------------------------------------------------------------------------- goles del partido: no se mueven

@pytest.mark.parametrize("lams", [(1.56, 1.40), (2.45, 0.62), (0.85, 0.95), (3.2, 2.1)])
def test_full_time_goal_markets_reproduce_the_published_table(lams):
    """Regla 1: ningún mercado de goles del partido se mueve. Las vueltas se reparten entre los marcadores en proporción exacta a la
    tabla publicada (no al azar), así que cada mercado sale a centésimas de punto: aquí, menos de 0,03 puntos el peor y 0,01 la media."""
    mat = table(*lams)
    runs = S.simulate(S.MatchInputs(goal_table=mat, goal_first_half=(0.44, 0.44), seed=11))
    diffs = np.array([abs(runs.prob(key) - p) for key, p in published(mat).items()])
    assert len(diffs) > 80
    assert diffs.max() < 3e-4 and diffs.mean() < 1e-4                            # medido en 80 tandas: peor 0,023 puntos, media 0,004
    cells = np.zeros_like(mat)
    ft = runs.goals.sum(axis=2)
    np.add.at(cells, (ft[:, 0], ft[:, 1]), 1.0 / runs.n)
    assert np.abs(cells - mat).max() < 2.0 / runs.n                              # cada marcador, a menos de dos vueltas


def test_runs_are_twenty_thousand_by_default_and_the_seed_fixes_them():
    a, b, c = goals_only(seed=5), goals_only(seed=5), goals_only(seed=6)
    assert a.n == N == 20_000 and a.goals.shape == (N, 2, 2)
    assert np.array_equal(a.goals, b.goals)
    assert not np.array_equal(a.goals, c.goals)
    assert goals_only(seed=5, runs=4_000).n == 4_000


# ----------------------------------------------------------------------------- mitades de goles

def test_halves_add_up_to_the_match_in_every_run_and_keep_the_share():
    runs = goals_only(share=(0.44, 0.40))
    assert (runs.goals >= 0).all()
    first, second = runs.goals[:, :, 0], runs.goals[:, :, 1]
    assert (first + second == runs.goals.sum(axis=2)).all()
    mean = runs.goals.mean(axis=0)                                               # [equipo, mitad]
    assert mean[0, 0] / mean[0].sum() == pytest.approx(0.44, abs=0.003)
    assert mean[1, 0] / mean[1].sum() == pytest.approx(0.40, abs=0.003)


def test_half_time_full_time_adds_up_to_the_full_time_result():
    """Hoy la tabla descanso/final no suma el 1X2 del partido (Milan–Como: empate 26,7 % en la tabla y 24,5 % sumando). Aquí sí, en cada vuelta."""
    mat = table()
    runs = S.simulate(S.MatchInputs(goal_table=mat, goal_first_half=(0.44, 0.44), seed=3))
    for final in ("1", "X", "2"):
        total = sum(runs.prob(f"htft.ht_ft.{half}/{final}") for half in ("1", "X", "2"))
        assert total == pytest.approx(runs.prob(f"ft.1x2.{final}"), abs=1e-12)
        assert total == pytest.approx(published(mat)[f"ft.1x2.{final}"], abs=3e-4)
    for half in ("1", "X", "2"):
        total = sum(runs.prob(f"htft.ht_ft.{half}/{final}") for final in ("1", "X", "2"))
        assert total == pytest.approx(runs.prob(f"ht.1x2.{half}"), abs=1e-12)


def test_half_markets_match_the_exact_split_of_the_table():
    """Sin dependencia extra entre mitades, repartir cada gol al 1T con probabilidad `share` tiene cuenta exacta: la simulación la reproduce."""
    mat, share = table(1.9, 1.1), (0.44, 0.44)
    runs = S.simulate(S.MatchInputs(goal_table=mat, goal_first_half=share, seed=3))
    exact = S.exact_goal_split(mat, share)                                       # [h1, a1, h2, a2]
    assert exact.sum() == pytest.approx(1.0)
    idx = np.arange(exact.shape[0])
    h1, a1, h2, a2 = np.meshgrid(idx, idx, idx, idx, indexing="ij")
    checks = {
        "ht.1x2.1": h1 > a1, "ht.1x2.X": h1 == a1, "2h.1x2.2": h2 < a2, "ht.ou.0.5.over": h1 + a1 > 0, "2h.ou.1.5.over": h2 + a2 > 1,
        "ht.btts.yes": (h1 > 0) & (a1 > 0), "2h.home_totals.0.5.over": h2 > 0, "htft.ht_ft.X/1": (h1 == a1) & (h1 + h2 > a1 + a2),
        "htft.ht_ft.2/1": (h1 < a1) & (h1 + h2 > a1 + a2), "htft.both_halves.home": (h1 > a1) & (h2 > a2),
        "htft.goal_both_halves.yes": (h1 + a1 > 0) & (h2 + a2 > 0), "htft.goal_both_halves.no": ~((h1 + a1 > 0) & (h2 + a2 > 0)),
    }
    for key, mask in checks.items():
        assert runs.prob(key) == pytest.approx(float(exact[mask].sum()), abs=1.5e-3), key


# ----------------------------------------------------------------------------- lectores

def tiny(goals):
    """Vueltas escritas a mano: [local 1T, local 2T, visitante 1T, visitante 2T]."""
    g = np.asarray(goals).reshape(-1, 2, 2)
    return S.Runs(goals=g, counts={}, seed=0)


def test_readers_follow_the_rules_of_each_market():
    runs = tiny([[1, 0, 0, 0], [0, 1, 1, 0], [0, 0, 0, 2], [2, 1, 0, 1]])        # finales: 1-0, 1-1, 0-2, 3-1
    assert runs.prob("ft.1x2.1") == 0.5 and runs.prob("ft.1x2.X") == 0.25 and runs.prob("ft.1x2.2") == 0.25
    assert runs.prob("ft.dc.1X") == 0.75 and runs.prob("ft.dc.12") == 0.75 and runs.prob("ft.dc.X2") == 0.5
    assert runs.prob("ft.dnb.1") == pytest.approx(2 / 3) and runs.prob("ft.dnb.2") == pytest.approx(1 / 3)   # el empate anula
    assert runs.prob("ft.btts.yes") == 0.5 and runs.prob("ft.ou.2.5.over") == 0.25 and runs.prob("ft.ou.2.5.under") == 0.75
    assert runs.prob("ft.home_totals.0.5.over") == 0.75 and runs.prob("ft.away_totals.1.5.under") == 0.75
    assert runs.prob("ft.ah.-0.5.home") == 0.5 and runs.prob("ft.ah.-0.5.away") == 0.5
    assert runs.prob("ft.ah.-1.home") == pytest.approx(1 / 3)                    # 1-0 es nula (push): queda 3-1 entre tres
    assert runs.prob("ft.ah.1.away") == 0.25                                     # con +1 al local solo el 0-2 lo gana el visitante
    assert runs.prob("ft.h3w.-1.1") == 0.25 and runs.prob("ft.h3w.-1.X") == 0.25 and runs.prob("ft.h3w.-1.2") == 0.5
    assert runs.prob("ft.clean_sheet.home") == 0.25 and runs.prob("ft.win_to_nil.home") == 0.25 and runs.prob("ft.win_to_nil.away") == 0.25
    assert runs.prob("ht.1x2.1") == 0.5 and runs.prob("ht.1x2.2") == 0.25 and runs.prob("2h.1x2.2") == 0.25 and runs.prob("2h.ou.0.5.over") == 0.75
    assert runs.prob("htft.ht_ft.1/1") == 0.5 and runs.prob("htft.ht_ft.2/X") == 0.25 and runs.prob("htft.ht_ft.X/2") == 0.25
    assert runs.prob("htft.both_halves.home") == 0.0 and runs.prob("htft.both_halves.away") == 0.0
    assert runs.prob("htft.goal_both_halves.yes") == 0.5 and runs.prob("htft.goal_both_halves.no") == 0.5


def test_unknown_keys_have_no_probability_instead_of_a_guess():
    runs = tiny([[1, 0, 0, 0]])
    assert runs.prob("ft.exact.1-0") is None and runs.prob("ft.1x2.Z") is None and runs.prob("ft.ou.x.over") is None
    assert runs.prob("count.corners_total.9.5.over") is None                     # sin esa familia en las vueltas
    assert runs.prob("count.red_card.yes") is None and runs.prob("player.shots.nadie.2") is None


def test_several_legs_are_read_together_from_the_same_runs():
    """Una combinada se lee de las mismas vueltas: no se multiplican probabilidades como si fueran independientes."""
    runs = tiny([[1, 0, 0, 0], [0, 1, 1, 0], [0, 0, 0, 2], [2, 1, 0, 1]])
    assert runs.joint(["ft.1x2.1", "ft.ou.2.5.over"]) == 0.25                    # solo el 3-1
    assert runs.joint(["ft.1x2.1", "ht.1x2.1", "ft.btts.no"]) == 0.25            # solo el 1-0
    assert runs.joint(["ft.1x2.1", "ft.nada.x"]) is None


# ----------------------------------------------------------------------------- entradas desde el análisis de hoy

def test_inputs_come_from_what_the_live_analysis_already_computes():
    """Para cablear: la simulación toma la tabla de goles publicada y la parte del 1T que usó el análisis; no recalcula nada."""
    from analysis import confidence as c
    from tests.test_confidence import _synthetic_team, _weights
    home, away = _synthetic_team(1), _synthetic_team(2)
    _table, aux = c.compute_all_markets(home, away, _weights(len(home)), _weights(len(away)), c.MarketSettings(), home_name="L", away_name="V")
    inputs = S.inputs_from_analysis(aux, seed=4732585)
    assert inputs.seed == 4732585 and np.array_equal(inputs.goal_table, aux["mats"]["ft"])
    assert inputs.goal_first_half == pytest.approx((m.first_half_goal_share(),) * 2)
    uneven, aux = c.compute_all_markets(home, away, _weights(len(home)), _weights(len(away)), c.MarketSettings(first_half_share=(0.40, 0.48)),
                                        home_name="L", away_name="V")
    assert S.inputs_from_analysis(aux, seed=1).goal_first_half == pytest.approx((0.40, 0.48))
