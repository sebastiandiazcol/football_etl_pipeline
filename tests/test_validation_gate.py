# tests/test_validation_gate.py
"""La regla conectada: qué tiene que demostrar una familia para que sus selecciones puedan llevar una etiqueta de valor."""
import numpy as np
import pandas as pd
import pytest

from core import mixing
from core import validation as V

LEVEL = V.ALPHA / V.LOOKS / len(V.SPORTS)              # lo que gasta un deporte en una revisión
SIGNS = np.where(np.arange(60) % 2 == 0, 1.0, -1.0)
NO_EDGE, SHORT, CLEAR = 0.0 * SIGNS + 0.02 * SIGNS, 0.00846 + 0.02 * SIGNS, 0.02 + 0.02 * SIGNS     # sxy por partido


def _sums(sport, family, sxy, n=4, sxx=0.0, start="2026-09-01", first_id=1, source="prueba histórica bwin"):
    """Una fila por partido (formato nuevo), dos partidos por día. Con sxx = 0 el peso se queda en 0.15 y la mezcla se
    separa del mercado en −0.3 × sxy por partido."""
    sxy = np.asarray(sxy, float)
    days = pd.Timestamp(start) + pd.to_timedelta(np.arange(len(sxy)) // 2, unit="D")
    return pd.DataFrame(dict(sport=sport, family=family, day=days.strftime("%Y-%m-%d"), source=source,
                             match_id=first_id + np.arange(len(sxy)), n=n, matches=1, sxy=sxy, sxx=sxx, se_model=1.0, se_market=1.0))


def _rows(match_ids, model, day="2026-11-01", family="total", y=1.0):
    return pd.DataFrame(dict(family=family, match_id=match_ids, known_at=pd.Timestamp(day, tz="UTC"), model=model, fair=0.5, y=y))


# ----------------------------------------------------------------------------- la prueba de una revisión

def test_a_family_whose_mixture_is_clearly_better_than_the_market_passes():
    t = V.gate(_sums("nba", "ganador", CLEAR), "2026-10-15").iloc[0]
    assert list(V.gate(_sums("nba", "ganador", CLEAR), "2026-10-15").columns) == V.GATE_COLUMNS
    assert (t["matches"], t["n"], bool(t["examined"])) == (60, 240, True)
    assert t["diff"] == pytest.approx(-0.3 * 0.02 / 4) and t["brier_mix"] == pytest.approx(t["brier_market"] + t["diff"])
    assert t["p"] < 1e-6 and t["p_holm"] <= LEVEL and t["level"] == pytest.approx(LEVEL) and bool(t["proven"])
    assert t["level"] == pytest.approx(0.05 / 12 / 3)


def test_a_tie_with_the_market_does_not_pass():
    exact = V.gate(_sums("nba", "total", np.zeros(60)), "2026-10-15").iloc[0]         # la mezcla es el mercado
    assert exact["diff"] == 0 and exact["p"] == 1.0 and not exact["proven"]
    noisy = V.gate(_sums("nba", "total", NO_EDGE), "2026-10-15").iloc[0]              # igual de media, con ruido
    assert noisy["diff"] == pytest.approx(0) and noisy["p"] == pytest.approx(0.5) and not noisy["proven"]


def test_a_family_with_p_above_its_holm_bar_does_not_pass():
    assert V.SPORTS == ("football", "nba", "nhl") and LEVEL == pytest.approx(0.05 / 36)
    alone = V.gate(_sums("nba", "ganador", SHORT), "2026-10-15").iloc[0]
    assert LEVEL / 2 < alone["p"] <= LEVEL and bool(alone["proven"])                 # sola en su deporte, llega
    crowd = pd.concat([_sums("nba", "ganador", SHORT), _sums("nba", "total", NO_EDGE, first_id=100),
                       _sums("nba", "hándicap", NO_EDGE, first_id=200)])
    t = V.gate(crowd, "2026-10-15").set_index(["sport", "family"])
    assert t["examined"].all() and not t["proven"].any()                             # examinadas tres, su listón sube
    assert t.loc[("nba", "ganador"), "p"] == pytest.approx(alone["p"])
    assert t.loc[("nba", "ganador"), "p_holm"] == pytest.approx(3 * alone["p"]) and t["level"].eq(LEVEL).all()
    assert list(V.look_verdict([0.001])) == [True] and list(V.look_verdict([0.001, 0.5, 0.5])) == [False] * 3
    assert list(V.look_verdict([0.0005, 0.5, np.nan])) == [True, False, False]       # sin p: ni pasa ni cuenta
    assert list(V.look_verdict([0.002])) == [False]                                  # pasaría con 5 %/12; el deporte solo gasta un tercio


def test_each_sport_spends_its_own_third_and_other_sports_do_not_move_its_bar():
    mixed = pd.concat([_sums("nba", "ganador", SHORT), _sums("nhl", "total", NO_EDGE, first_id=100),
                       _sums("football", "total", NO_EDGE, first_id=200), _sums("football", "ganador", NO_EDGE, first_id=300)])
    t = V.gate(mixed, "2026-10-15").set_index(["sport", "family"])
    assert t["examined"].all() and bool(t.loc[("nba", "ganador"), "proven"]) and int(t["proven"].sum()) == 1
    assert t.loc[("nba", "ganador"), "p_holm"] == pytest.approx(t.loc[("nba", "ganador"), "p"])      # una sola familia de NBA
    assert t.loc[("football", "total"), "p_holm"] == pytest.approx(1.0)                                # 2 × 0.5
    other = V.gate(_sums("curling", "ganador", CLEAR), "2026-10-15").iloc[0]                           # deporte sin parte del riesgo
    assert not other["proven"] and np.isnan(other["p_holm"])


def test_a_family_whose_label_is_switched_off_still_counts_among_the_examined():
    """Las familias de jugadores de NBA y NHL tienen la etiqueta apagada por configuración. Cuentan igual: si no,
    encender el interruptor cuando la prueba ya se ve bien sería elegir después de mirar."""
    from sports.config import load_sport

    assert load_sport("nba").raw["selection"]["player_value_enabled"] is False
    hist = pd.concat([_sums("nba", "ganador", SHORT), _sums("nba", "jugadores", NO_EDGE, n=20, first_id=100)])
    with_players = mixing.weights("nba", "2026-10-15", history=hist)
    assert not with_players["ganador"].proven and with_players["jugadores"].n == 1200
    assert mixing.weights("nba", "2026-10-15", history=_sums("nba", "ganador", SHORT))["ganador"].proven
    t = V.gate(hist, "2026-10-15").set_index("family")
    assert t["examined"].all() and t.loc["ganador", "p_holm"] == pytest.approx(2 * t.loc["ganador", "p"])


def test_a_family_below_the_floors_is_not_examined_and_does_not_raise_the_bar_of_the_others():
    few = _sums("nhl", "total", CLEAR[:40], first_id=100)                            # 160 selecciones
    t = V.gate(pd.concat([_sums("nba", "ganador", SHORT), few]), "2026-10-15").set_index(["sport", "family"])
    assert not t.loc[("nhl", "total"), "examined"] and not t.loc[("nhl", "total"), "proven"]
    assert np.isnan(t.loc[("nhl", "total"), "p_holm"]) and bool(t.loc[("nba", "ganador"), "proven"])
    one_match = _sums("nhl", "total", CLEAR[:20], n=12, first_id=100)                # 240 selecciones en 20 partidos
    assert not V.gate(one_match, "2026-10-15")["examined"].any()


def test_the_verdict_only_changes_on_the_first_day_of_each_month():
    assert [V.checkpoint(d) for d in ("2026-10-01", "2026-10-25 23:30", pd.Timestamp("2026-11-01 02:00", tz="America/Bogota"))] == \
        ["2026-10-01", "2026-10-01", "2026-11-01"]
    s = _sums("nba", "ganador", np.tile(CLEAR, 2)[:100], n=2)                         # 200 selecciones el 20 de octubre
    early, late = V.gate(s, "2026-10-02"), V.gate(s, "2026-10-31")
    pd.testing.assert_frame_equal(early, late)                                       # en octubre vale lo sabido el día 1
    assert early["n"].iloc[0] == 120 and not early["examined"].iloc[0]
    november = V.gate(s, "2026-11-01").iloc[0]
    assert november["n"] == 200 and bool(november["proven"])


def test_the_mixture_is_judged_with_the_weight_the_app_had_before_each_day():
    s = _sums("nba", "total", np.full(120, 0.004), sxx=0.01)                          # el modelo acierta con peso 0.4
    t = V.mixture_sums(s).sort_values("match_id")
    w_first = mixing.DEFAULT_W                                                        # antes de 200 selecciones: 0.15
    assert t["diff"].iloc[0] == pytest.approx(w_first ** 2 * 0.01 - 2 * w_first * 0.004)
    before = s[s["day"] < s["day"].iloc[-1]]
    w_last = float(mixing.fitted_w(before["n"].sum(), len(before), before["sxy"].sum(), before["sxx"].sum()))
    assert w_last != w_first and t["diff"].iloc[-1] == pytest.approx(w_last ** 2 * 0.01 - 2 * w_last * 0.004)


def test_old_evidence_without_match_ids_is_judged_by_days():
    old = _sums("nba", "ganador", CLEAR).drop(columns="match_id").groupby(["sport", "family", "day", "source"], as_index=False).sum()
    t = V.gate(old, "2026-10-15").iloc[0]
    assert (t["matches"], t["n"], bool(t["proven"])) == (60, 240, True)                # 30 días que valen por 60 partidos


# ----------------------------------------------------------------------------- por el camino de la app

def test_weights_tell_the_app_which_families_have_proven_themselves():
    hist = pd.concat([_sums("nba", "ganador", CLEAR), _sums("nba", "total", NO_EDGE, first_id=100)])
    w = mixing.weights("nba", "2026-10-15", history=hist)
    assert w["ganador"].proven and w["ganador"].beats_market and not w["total"].beats_market
    assert not mixing.weights("nba", "2026-09-20", history=hist)["ganador"].beats_market     # el 1 de septiembre no había nada
    assert not mixing.Weight(0.5, 400, 60, True, 0.20, 0.25).beats_market                    # ganar en Brier ya no basta


def test_a_match_in_the_file_and_in_the_record_counts_once_and_the_record_wins():
    file = mixing.daily_sums("nba", _rows([7, 7, 8, 8], 0.6), "prueba histórica bwin")
    assert list(file.columns) == mixing.SUM_COLUMNS and list(file["match_id"]) == [7, 8] and list(file["n"]) == [2, 2]
    w = mixing.weights("nba", "2026-12-01", live=_rows([7, 7], 0.7), history=file)["total"]
    assert (w.n, w.matches) == (4, 2)
    assert w.brier_model == pytest.approx((2 * 0.3 ** 2 + 2 * 0.4 ** 2) / 4)          # el 7 como lo vio el registro; el 8, el archivo
    other = mixing.weights("nba", "2026-12-01", live=_rows([7, 7], 0.7, family="ganador"), history=file)
    assert (other["total"].n, other["ganador"].n) == (4, 2)                           # otra familia del mismo partido no borra nada


def test_a_match_logged_on_two_days_counts_once():
    live = pd.concat([_rows([9, 9], 0.6, day="2026-11-01"), _rows([9, 9], 0.6, day="2026-11-02")])
    w = mixing.weights("nba", "2026-12-01", live=live, history=pd.DataFrame(columns=mixing.SUM_COLUMNS))["total"]
    assert (w.n, w.matches) == (4, 1)


def test_several_lines_of_one_game_count_as_one_result():
    """Tres líneas vecinas del mismo partido (más de 219.5, 220.5 y 221.5) son casi la misma apuesta. Al juzgar la
    ventaja cuentan como UN resultado: repetir tres veces cada partido no mueve el veredicto; tres partidos distintos sí."""
    from scipy.stats import t as student

    wave = 0.002 + 0.02 * np.where(np.arange(240) % 2 == 0, 1.0, -1.0)                # sxy de 240 partidos
    one = V.gate(_sums("nba", "total", wave, n=1), "2028-01-15").iloc[0]               # una línea por partido
    three = V.gate(_sums("nba", "total", 3 * wave, n=3), "2028-01-15").iloc[0]         # la misma, tres veces en cada partido
    apart = V.gate(_sums("nba", "total", np.repeat(wave, 3), n=1), "2028-01-15").iloc[0]   # las mismas filas como 720 partidos
    assert (one["matches"], one["n"]) == (240, 240) and (three["matches"], three["groups"], three["n"]) == (240, 240, 720)
    assert three["diff"] == pytest.approx(one["diff"]) and three["se"] == pytest.approx(one["se"], rel=1e-9)
    assert three["p"] == pytest.approx(one["p"], rel=1e-9) and 0.03 < one["p"] < 0.12
    assert apart["matches"] == 720 and apart["se"] == pytest.approx(one["se"] / np.sqrt(3), rel=0.05) and apart["p"] < one["p"] / 8
    # el suelo de 200 selecciones se alcanza con 80 partidos de tres líneas: la prueba es la de 80 resultados
    few = V.gate(_sums("nba", "total", 3 * wave[:80], n=3), "2028-01-15").iloc[0]
    wrong = V.gate(_sums("nba", "total", np.repeat(wave[:80], 3), n=1), "2028-01-15").iloc[0]
    assert bool(few["examined"]) and (few["matches"], few["groups"], few["n"]) == (80, 80, 240)
    assert few["p"] == pytest.approx(student.cdf(few["diff"] / few["se"], 79)) and few["se"] > 1.6 * wrong["se"] and few["p"] > 2 * wrong["p"]


def test_rows_of_one_game_become_one_unit_before_anything_is_judged():
    rng = np.random.default_rng(3)
    games, lean = np.arange(1, 81), rng.normal(0, 0.06, 80)
    y = (rng.uniform(size=80) < 0.5 + lean).astype(float)
    line = lambda shift: pd.DataFrame(dict(family="total", match_id=games, model=0.5 + shift + lean, fair=0.5 + shift, y=y,  # noqa: E731
                                           known_at=pd.Timestamp("2026-12-01", tz="UTC") + pd.to_timedelta(np.arange(80) // 4, unit="D")))
    rows = pd.concat([line(-0.03), line(0.0), line(0.03)], ignore_index=True)          # tres líneas vecinas por partido
    sums = mixing.daily_sums("nba", rows, "registro")
    assert len(sums) == 80 and sums["n"].eq(3).all() and sums["matches"].eq(1).all()
    t = V.gate(sums, "2027-06-01").iloc[0]
    assert (t["matches"], t["groups"], t["n"]) == (80, 80, 240) and bool(t["examined"])
    w = mixing.weights("nba", "2027-06-01", live=rows, history=pd.DataFrame(columns=mixing.SUM_COLUMNS))["total"]
    assert (w.n, w.matches) == (240, 80)
    m = V.mixture_sums(sums)                                                           # la cuenta a mano, por partido
    by_game = m["diff"].to_numpy() / 3.0
    assert t["se"] == pytest.approx(by_game.std(ddof=1) / np.sqrt(80), rel=0.03)       # error entre 80 partidos, no entre 240 filas


def test_the_rule_is_said_in_plain_words():
    text = V.rule_text()
    assert "200" in text and "30" in text and "día 1 de cada mes" in text and "5 %" in text and "fútbol, NBA y NHL" in text
    assert "Varias líneas de un mismo partido cuentan como un solo resultado" in text
    hist = pd.concat([_sums("nba", "ganador", CLEAR), _sums("nba", "total", NO_EDGE, first_id=100)])
    assert "Hoy la cumple: ganador." in V.rule_text(mixing.weights("nba", "2026-10-15", history=hist))
    assert "Hoy no la cumple ninguna familia" in V.rule_text(mixing.weights("nba", "2026-09-20", history=hist))


# ----------------------------------------------------------------------------- dos descuidos que las pruebas no veían

def test_the_standard_error_carries_the_small_sample_factor():
    y = np.array([1.0] * 8 + [0.0] * 4)
    rows = pd.DataFrame(dict(sport="nba", family="ganador", match_id=range(12), model=0.6, fair=0.5, y=y))
    diff = V.brier(rows["model"], y) - V.brier(rows["fair"], y)
    se = V.family_table(rows, n_boot=40_000)["brier_se"].iloc[0]
    assert se == pytest.approx(diff.std(ddof=1) / np.sqrt(12), rel=0.015)             # con 12 partidos, quitar el factor baja un 4 %


def test_a_family_whose_error_is_not_below_the_market_never_passes_whatever_its_p_says():
    table = pd.DataFrame([dict(sport="nba", family="total", matches=50, n=300, brier_model=0.25, brier_market=0.24, brier_diff=0.01,
                               brier_se=0.001, p_brier=0.0001)]).reindex(columns=V.TABLE_COLUMNS)
    assert not V.family_tests(table)["passes"].iloc[0]
