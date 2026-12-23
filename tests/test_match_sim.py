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


# ----------------------------------------------------------------------------- tabla de una cosa dada otra

def test_conditional_table_keeps_both_published_margins_and_the_support():
    """Tiros a puerta dados los remates: cada remate va a puerta con la misma probabilidad (binomial) y la tabla se ajusta hasta
    que las dos columnas publicadas (remates y tiros a puerta) salgan tal cual. Nunca hay más tiros a puerta que remates."""
    shots, _ = m.count_pmf(12.4, 20.3)                                           # binomial negativa, como el motor
    sot, _ = m.count_pmf(4.6, None)                                              # Poisson, como el motor
    kernel = S.thinning_table(len(shots) - 1, 4.6 / 12.4)
    table, error = S.fit_conditional(kernel, shots, sot)
    assert error < 1e-9
    assert table.sum(axis=1) == pytest.approx(np.ones(len(shots)))
    assert shots @ table == pytest.approx(sot, abs=1e-9)                         # la columna publicada de tiros a puerta
    assert np.triu(table, k=1).sum() == 0.0                                      # nada por encima de los remates
    mean_given = table @ np.arange(len(sot))
    assert (np.diff(mean_given[2:30]) > 0).all()                                 # a más remates, más tiros a puerta


def test_conditional_table_says_when_the_margins_cannot_both_hold():
    """Si se publican más tiros a puerta que remates no existe tabla que respete las dos cosas: se avisa con el error."""
    shots, _ = m.count_pmf(3.0, None)
    sot, _ = m.count_pmf(5.0, None)
    table, error = S.fit_conditional(S.thinning_table(len(shots) - 1, 0.9), shots, sot)
    assert error > 0.01 and np.triu(table, k=1).sum() == 0.0
    assert table.sum(axis=1) == pytest.approx(np.ones(len(shots)))


def test_thinning_table_spreads_more_when_the_share_changes_from_match_to_match():
    """Reparto de n sucesos con parte p: binomial si la parte es fija; con `spread` > 0 la parte cambia de un partido a otro
    (beta-binomial) y la varianza crece en 1 + (n − 1) × spread, con la misma media."""
    flat, wide = S.thinning_table(20, 0.44), S.thinning_table(20, 0.44, spread=0.05)
    k = np.arange(21)
    assert flat.sum(axis=1) == pytest.approx(np.ones(21)) and wide.sum(axis=1) == pytest.approx(np.ones(21))
    assert flat[10] @ k == pytest.approx(4.4) and wide[10] @ k == pytest.approx(4.4)
    var = lambda row: row @ k ** 2 - (row @ k) ** 2                              # noqa: E731
    assert var(flat[10]) == pytest.approx(10 * 0.44 * 0.56)
    assert var(wide[10]) == pytest.approx(10 * 0.44 * 0.56 * (1 + 9 * 0.05))
    assert np.triu(wide, k=1).sum() == 0.0 and wide[0, 0] == 1.0
    assert S.thinning_table(20, 0.44, spread=0.0) == pytest.approx(S.binomial_table(20, 0.44))


# ----------------------------------------------------------------------------- conteos de equipo

MEANS = {"shots": (14.2, 10.8), "sot": (5.0, 3.9), "corners": (5.4, 4.3), "fouls": (11.5, 12.6), "cards": (1.9, 2.3)}
SPREAD = {"shots": 0.05, "sot": 0.0, "corners": 0.10, "fouls": 0.0, "cards": 0.0}       # dispersión del motor: var = media + d × media²


def pmf_of(family, side):
    mean = MEANS[family][side]
    return m.count_pmf(mean, mean + SPREAD[family] * mean ** 2)[0]


def with_counts(seed=7, families=tuple(MEANS), first_half=(0.455, 0.455), **kw):
    counts = {f: S.CountInputs(home=pmf_of(f, 0), away=pmf_of(f, 1), first_half=first_half) for f in families}
    return S.simulate(S.MatchInputs(goal_table=table(), goal_first_half=(0.44, 0.44), counts=counts, seed=seed), **kw)


def over(pmf, line):
    return float(pmf[int(np.floor(line)) + 1:].sum())


def corr(x, y):
    return float(np.corrcoef(x, y)[0, 1])


def test_the_measured_dependences_live_in_one_config_file():
    """Cada dependencia que entra a la simulación se midió; el archivo guarda el número y la prueba avisa si alguien lo saca de lo medido."""
    d = S.default_dependence()
    assert -0.39 <= d.between_teams["shots"] <= -0.17 and -0.38 <= d.between_teams["corners"] <= -0.11
    assert 0.03 <= d.between_teams["cards"] <= 0.30 and d.between_teams["fouls"] == 0.0
    assert 0.47 <= d.same_team["shots~corners"] <= 0.62 and 0.22 <= d.same_team["fouls~cards"] <= 0.40
    assert -0.37 <= d.rival_teams["shots~corners"] <= -0.22 and 0.38 <= d.with_own_goals["sot"] <= 0.55
    assert 0.008 <= d.on_target_spread <= 0.033 and 0.015 <= d.first_half_spread["shots"] <= 0.041
    assert -0.34 <= d.first_half_between_teams["shots"] <= -0.07 and 0.03 <= d.first_half_between_teams["cards"] <= 0.43
    assert S.Dependence().between_teams == {} and S.Dependence().on_target_spread == 0.0      # sin archivo: todo independiente


def test_every_count_adds_up_in_every_run():
    runs = with_counts()
    assert set(runs.counts) == set(MEANS)
    for family, c in runs.counts.items():
        assert c.shape == (N, 2, 2) and (c >= 0).all(), family                   # [vuelta, equipo, mitad]: el partido es 1T + 2T
    assert (runs.counts["sot"] <= runs.counts["shots"]).all()                    # en cada equipo y en cada mitad
    key = "count.corners_total.9.5.over"
    total = runs.counts["corners"].sum(axis=(1, 2))
    assert runs.prob(key) == float((total > 9.5).mean())                         # el total del partido es local + visitante


def test_one_team_full_match_lines_reproduce_what_is_published_today():
    """Regla 1: las líneas de UN equipo en el partido completo no se mueven (aquí a menos de 0,05 puntos) y la media es la del motor."""
    runs = with_counts()
    worst = 0.0
    for family in MEANS:
        for side, name in ((0, "home"), (1, "away")):
            pmf = pmf_of(family, side)
            for line in m.ladder_lines(pmf, MEANS[family][side]):
                worst = max(worst, abs(runs.prob(f"count.{family}_{name}.{line:g}.over") - over(pmf, line)))
            assert runs.counts[family][:, side].sum(axis=1).mean() == pytest.approx(pmf @ np.arange(len(pmf)), abs=0.01)
    assert worst < 5e-4


def test_pair_table_joins_two_published_columns_with_a_correlation():
    home, away = pmf_of("shots", 0), pmf_of("shots", 1)
    apart, together = S.pair_table(home, away, 0.0), S.pair_table(home, away, -0.26)
    assert apart == pytest.approx(np.outer(home, away), abs=1e-12)
    assert together.sum(axis=1) == pytest.approx(home, abs=1e-9) and together.sum(axis=0) == pytest.approx(away, abs=1e-9)
    k = np.arange(len(home))
    cov = k @ together @ k - (home @ k) * (away @ k)
    assert -0.26 < cov / np.sqrt((home @ k ** 2 - (home @ k) ** 2) * (away @ k ** 2 - (away @ k) ** 2)) < -0.22


def test_the_two_teams_move_together_as_measured():
    """Remates y córners: si un equipo hace más, el rival hace menos; tarjetas: suben juntas; faltas: independientes."""
    runs, loose = with_counts(), with_counts(dependence=S.Dependence())
    full = lambda r, f, side: r.counts[f][:, side].sum(axis=1)                   # noqa: E731
    assert -0.27 < corr(full(runs, "shots", 0), full(runs, "shots", 1)) < -0.22
    assert -0.22 < corr(full(runs, "corners", 0), full(runs, "corners", 1)) < -0.16
    assert 0.07 < corr(full(runs, "cards", 0), full(runs, "cards", 1)) < 0.13
    assert abs(corr(full(runs, "fouls", 0), full(runs, "fouls", 1))) < 0.02
    assert 0.45 < corr(full(runs, "shots", 0), full(runs, "corners", 0)) < 0.55   # mismo equipo: más remates, más córners
    assert -0.31 < corr(full(runs, "shots", 0), full(runs, "corners", 1)) < -0.23
    assert 0.22 < corr(full(runs, "fouls", 1), full(runs, "cards", 1)) < 0.32
    for family in ("shots", "corners", "cards"):
        assert abs(corr(full(loose, family, 0), full(loose, family, 1))) < 0.02


def test_match_totals_and_who_has_more_follow_the_joint_table():
    """El total y «quién más» salen de la tabla conjunta de los dos equipos; el sorteo por turnos los deja a centésimas de punto."""
    runs = with_counts()
    joint = S.pair_table(pmf_of("shots", 0), pmf_of("shots", 1), S.default_dependence().between_teams["shots"])
    i, j = np.indices(joint.shape)
    for line in (20.5, 24.5, 28.5):
        assert runs.prob(f"count.shots_total.{line:g}.over") == pytest.approx(float(joint[i + j > line].sum()), abs=6e-4)
        assert runs.prob(f"count.shots_total.{line:g}.under") == pytest.approx(float(joint[i + j < line].sum()), abs=6e-4)
    assert runs.prob("count.shots_1x2.1") == pytest.approx(float(joint[i > j].sum()), abs=6e-4)
    assert runs.prob("count.shots_1x2.X") == pytest.approx(float(joint[i == j].sum()), abs=6e-4)
    assert sum(runs.prob(f"count.shots_1x2.{s}") for s in "1X2") == pytest.approx(1.0)
    independent = np.outer(pmf_of("shots", 0), pmf_of("shots", 1))
    assert runs.prob("count.shots_total.28.5.over") < float(independent[i + j > 28.5].sum()) - 0.01     # menos totales extremos que sumando sueltos
    assert runs.prob("count.shots_ah.-3.5.home") == pytest.approx(float(joint[i - 3.5 > j].sum()), abs=6e-4)   # hándicap de conteos


def test_halves_of_counts_keep_the_share_and_its_spread():
    runs = with_counts()
    for family in ("shots", "corners", "fouls", "cards", "sot"):
        c = runs.counts[family]
        assert c[:, 0, 0].mean() / c[:, 0].sum(axis=1).mean() == pytest.approx(0.455, abs=0.004), family
    shots = runs.counts["shots"][:, 0]
    at = shots.sum(axis=1) == 14
    flat = 14 * 0.455 * 0.545
    assert shots[at, 0].var() == pytest.approx(flat * (1 + 13 * S.default_dependence().first_half_spread["shots"]), rel=0.05)
    fouls = runs.counts["fouls"][:, 0]
    at = fouls.sum(axis=1) == 11
    assert fouls[at, 0].var() == pytest.approx(11 * 0.455 * 0.545, rel=0.05)     # faltas: cada una por su cuenta
    assert runs.prob("count.shots_home_ht.6.5.over") == float((shots[:, 0] > 6.5).mean())
    assert runs.prob("count.shots_total_2h.12.5.under") == float((runs.counts["shots"][:, :, 1].sum(axis=1) < 12.5).mean())
    assert runs.prob("count.cards_1x2_ht.X") == float((runs.counts["cards"][:, 0, 0] == runs.counts["cards"][:, 1, 0]).mean())


def test_each_half_tends_to_have_an_owner():
    """Medido: cuando un equipo hace en el 1T más de sus remates de lo normal, el rival hace menos de los suyos (−0,2);
    con las tarjetas pasa lo contrario: se juntan en la misma mitad."""
    def residual(c, side, share=0.455):
        n, k = c[:, side].sum(axis=1), c[:, side, 0]
        return np.where(n > 0, (k - n * share) / np.sqrt(np.maximum(n, 1) * share * (1 - share)), 0.0)
    runs, loose = with_counts(), with_counts(dependence=S.Dependence())
    assert -0.20 < corr(residual(runs.counts["shots"], 0), residual(runs.counts["shots"], 1)) < -0.10
    assert 0.04 < corr(residual(runs.counts["cards"], 0), residual(runs.counts["cards"], 1)) < 0.16
    assert abs(corr(residual(loose.counts["shots"], 0), residual(loose.counts["shots"], 1))) < 0.02


def test_goals_come_with_shots_on_target():
    runs, loose = with_counts(), with_counts(dependence=S.Dependence())
    goals = lambda r, side: r.goals[:, side].sum(axis=1)                         # noqa: E731
    sot = lambda r, side: r.counts["sot"][:, side].sum(axis=1)                   # noqa: E731
    assert 0.25 < corr(goals(runs, 0), sot(runs, 0)) < 0.45 and 0.25 < corr(goals(runs, 1), sot(runs, 1)) < 0.45
    assert abs(corr(goals(loose, 0), sot(loose, 0))) < 0.02
    assert runs.joint(["ft.1x2.1", "count.sot_home.4.5.over"]) > runs.prob("ft.1x2.1") * runs.prob("count.sot_home.4.5.over") + 0.01


def test_counts_do_not_change_the_goals_and_each_family_has_its_own_draws():
    """Añadir una familia no cambia las vueltas de las demás: cada uso del azar tiene su propia serie."""
    alone, everything, some = goals_only(seed=7), with_counts(seed=7), with_counts(seed=7, families=("shots", "sot"))
    assert np.array_equal(alone.goals, everything.goals)
    assert np.array_equal(some.counts["shots"], everything.counts["shots"]) and np.array_equal(some.counts["sot"], everything.counts["sot"])
    assert np.array_equal(with_counts(seed=7).counts["cards"], everything.counts["cards"])
    assert not np.array_equal(with_counts(seed=8).counts["cards"], everything.counts["cards"])


def test_published_columns_that_cannot_both_hold_are_reported_not_hidden():
    counts = {"shots": S.CountInputs(home=m.count_pmf(3.0, None)[0], away=pmf_of("shots", 1)),
              "sot": S.CountInputs(home=m.count_pmf(5.0, None)[0], away=pmf_of("sot", 1))}
    runs = S.simulate(S.MatchInputs(goal_table=table(), counts=counts, seed=1))
    assert (runs.counts["sot"] <= runs.counts["shots"]).all()
    assert len(runs.notes) == 1 and "tiros a puerta" in runs.notes[0] and "local" in runs.notes[0]
    assert with_counts().notes == []


def test_count_keys_the_runs_do_not_hold_have_no_probability():
    runs = with_counts(families=("shots",))
    assert runs.prob("count.corners_total.9.5.over") is None and runs.prob("count.shots_total.x.over") is None
    assert runs.prob("count.red_card.yes") is None and runs.prob("count.shots_medio.3.5.over") is None


def test_balanced_shifts_keep_the_whole_column_exact_when_groups_are_small():
    """Muchos grupos pequeños con su propio redondeo: sueltos, los redondeos se acumulan (error de decenas de vueltas en la
    columna total); eligiendo el desplazamiento de cada grupo para compensar lo acumulado, la columna queda a 1 o 2 vueltas."""
    n, groups_n = 20_000, 600
    groups = (S.Stream(5, "grupo").uniform(n) * groups_n).astype(int)
    rows = np.array([m.count_pmf(3.0 + 4.0 * g / groups_n, None)[0][:25] for g in range(groups_n)])
    cdf = np.cumsum(rows / rows.sum(axis=1, keepdims=True), axis=1)
    key, start = S.Stream(5, "clave").normal(n), S.Stream(5, "turno").uniform(groups_n)
    exact = np.cumsum(np.bincount(groups, minlength=groups_n) @ (rows / rows.sum(axis=1, keepdims=True)))
    loose = np.cumsum(np.bincount(S.stratified_draw(groups, cdf, key, start), minlength=25))
    tight = np.cumsum(np.bincount(S.stratified_draw(groups, cdf, key, S.balanced_shifts(groups, cdf, start)), minlength=25))
    assert np.abs(loose - exact).max() > 5.0 and np.abs(tight - exact).max() < 2.5


# ----------------------------------------------------------------------------- la cuenta exacta de los goles

def test_goal_law_is_the_exact_count_the_runs_reproduce():
    """`goal_law` aplica las mismas reglas de lectura a la cuenta exacta (cada casilla pesa su probabilidad): es a lo que tienden
    las vueltas, sin el ruido del sorteo. De ahí salen las filas de 1T, 2T y descanso/final que la app publica."""
    mat = table(1.56, 1.40)
    law = S.goal_law(mat, (0.44, 0.44))
    assert law.weights.sum() == pytest.approx(1.0, abs=1e-12) and (law.weights > 0).all() and law.goals.shape[1:] == (2, 2)
    assert max(abs(law.prob(key) - p) for key, p in published(mat).items()) < 1e-12        # el partido completo es la tabla publicada
    runs = goals_only()
    for key in ("ht.1x2.1", "ht.ou.0.5.over", "ht.dnb.1", "2h.btts.yes", "2h.ah.-0.5.home", "2h.ah.1.away", "htft.ht_ft.X/1",
                "htft.both_halves.home", "htft.goal_both_halves.yes"):
        assert law.prob(key) == pytest.approx(runs.prob(key), abs=1.5e-3), key
    assert law.joint(["ht.1x2.X", "ft.1x2.1"]) == pytest.approx(law.prob("htft.ht_ft.X/1"), abs=1e-12)
    assert law.prob("count.shots_total.20.5.over") is None and law.prob("ht.nada.1") is None


def test_goal_law_gives_the_tables_the_app_uses():
    mat = table(2.1, 0.9)
    law = S.goal_law(mat, (0.44, 0.40))
    first, second, full = law.goal_table("ht"), law.goal_table("2h"), law.goal_table("ft")
    assert first.shape == second.shape == mat.shape and np.allclose(full, mat, atol=1e-12)
    assert first.sum() == pytest.approx(1.0) and second.sum() == pytest.approx(1.0)
    goals = np.arange(mat.shape[0])
    assert first.sum(axis=1) @ goals == pytest.approx(0.44 * (mat.sum(axis=1) @ goals))    # lo esperado del 1T = su parte del partido
    assert first.sum(axis=0) @ goals == pytest.approx(0.40 * (mat.sum(axis=0) @ goals))
    for period, tab in (("ht", first), ("2h", second)):                                   # las filas que arma la app con esa tabla
        for key, p in published(tab, period).items():                                     # dicen lo mismo que los lectores
            assert law.prob(key) == pytest.approx(p, abs=1e-12), key
    j = law.ht_ft()
    assert tuple(j["ht_ft"]) == m.HT_FT_KEYS and sum(j["ht_ft"].values()) == pytest.approx(1.0)
    final = m.goal_markets_from_matrix(mat)["1x2"]
    for code in ("1", "X", "2"):                                                           # descanso/final suma el resultado del partido
        assert sum(p for k, p in j["ht_ft"].items() if k.endswith("/" + code)) == pytest.approx(final[code], abs=1e-12)
    assert j["home_wins_both_halves"] == law.prob("htft.both_halves.home") and j["away_wins_both_halves"] == law.prob("htft.both_halves.away")
    assert j["goal_in_both_halves"] == law.prob("htft.goal_both_halves.yes") and np.allclose(j["ft_matrix"], mat, atol=1e-12)
    drawn = goals_only(2.1, 0.9, share=(0.44, 0.40))
    assert drawn.goal_table("ht").sum() == pytest.approx(1.0) and np.abs(drawn.goal_table("ht") - first).max() < 2e-3
    assert drawn.ht_ft()["ht_ft"]["1/1"] == drawn.prob("htft.ht_ft.1/1")
