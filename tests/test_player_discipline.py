"""Faltas cometidas, faltas recibidas y tarjeta por jugador (`analysis/player_discipline.py`)."""
import numpy as np
import pandas as pd
import pytest

from analysis import player_discipline as PD

TEAM, RIVAL = 1, 2
MID, DEF, GK = "Mediocampista", "Defensor", "Portero"


def games(player, n=20, minutes=90, fouls=1.0, fouled=1.0, yellow=0.0, starter=1, position=MID, team=TEAM, **extra):
    """Partidos de un jugador como los de `loaders.load_players`: `rank_recent` 0 es el más reciente del equipo."""
    full = lambda v: np.broadcast_to(np.asarray(v, float), n).copy()  # noqa: E731
    d = pd.DataFrame({"player_id": player, "team_id": team, "match_id": np.arange(n) + 1000 * team, "rank_recent": np.arange(n),
                      "minutes_played": full(minutes), "is_starter": full(starter), "position_name": position,
                      "fouls_committed": full(fouls), "fouls_received": full(fouled), "yellow_cards": full(yellow),
                      "red_cards": 0.0, "extra_time": 0})
    return d.assign(**extra)


def today(*players, starter=True, team=TEAM):
    return pd.DataFrame({"player_id": list(players), "team_id": team, "starter": starter})


def row(result, player):
    return result.table.set_index("player_id").loc[player]


def test_regular_starter_keeps_his_rate_pulled_to_his_position():
    r = row(PD.build(games(7, fouls=2.0), today(7)), 7)
    prior = PD.config()["fouls"]["rate"]["MED"]
    assert prior < r["foul_rate_p90"] < 2.0 and r["position"] == "MED" and r["role"] == "titular" and r["played"] == 20
    assert 80.0 < r["expected_minutes"] <= 90.0
    assert 0.3 < r["p_foul_2"] < r["p_foul_1"] < 0.9
    assert r["fouls_mean"] == pytest.approx(r["foul_rate_p90"] * r["expected_minutes"] / 90.0)
    assert "20 partidos" in r["model"]


def test_few_minutes_stay_near_the_position_average():
    """Diez minutos por partido con una falta en cada uno: la tasa bruta es enorme y casi no se le cree."""
    r = row(PD.build(games(7, n=16, minutes=10, fouls=1.0, starter=0), today(7, starter=False)), 7)
    raw, prior = 90.0 / (10.0 + PD.config()["fouls"]["substitute_minutes"]), PD.config()["fouls"]["rate"]["MED"]
    assert abs(r["foul_rate_p90"] - prior) < abs(r["foul_rate_p90"] - raw)


def test_history_minutes_as_substitute_count_more():
    """Cada entrada de suplente cuenta sus minutos más unos fijos al calcular su tasa «de titular»."""
    c = PD.config()
    r = row(PD.build(games(7, n=20, minutes=30, fouls=1.0, starter=0), today(7, starter=False)), 7)
    w, f = 0.5 ** (np.arange(20) / c["half_life"]), c["fouls"]
    expected = (w.sum() + f["prior_strength"] * f["rate"]["MED"]) / (w.sum() * (30 + f["substitute_minutes"]) / 90 + f["prior_strength"])
    assert r["foul_rate_p90"] == pytest.approx(expected)


def test_few_matches_still_give_a_number_closer_to_the_position():
    """Aquí no hay mínimo de partidos: a quién se le da número lo decide un solo sitio (`players.gets_probability`). Con pocos
    partidos el número se acerca al de su posición, y sin ninguno es el de su posición."""
    prior = PD.config()["fouls"]["rate"]["MED"]
    few, many, none = (row(PD.build(games(7, n=n, fouls=3.0), today(7)), 7) for n in (3, 20, 0))
    assert prior < few["foul_rate_p90"] < many["foul_rate_p90"] < 3.0
    assert np.isfinite(few["p_foul_1"]) and np.isfinite(few["p_card"]) and np.isfinite(few["p_fouled_2"]) and few["played"] == 3
    assert none["played"] == 0 and np.isfinite(none["p_card"]) and "Sin partidos jugados" in none["model"]
    assert none["position"] == "—" and none["foul_rate_p90"] == pytest.approx(PD.config()["fouls"]["rate"]["other"])   # ni posición
    assert none["foul_ratio"] == pytest.approx(1.0) and none["card_ratio"] == pytest.approx(1.0)
    known = row(PD.build(games(7, n=0), today(7).assign(position_name=MID)), 7)                   # la posición viene con el de hoy
    assert known["position"] == "MED" and known["foul_rate_p90"] == pytest.approx(prior)


def test_each_row_says_which_model_it_used():
    """Por estadística: «jugador + partido» si llegó lo que se espera de su equipo hoy; si falta, «jugador» (el siguiente más
    simple). Sin posición conocida se acerca al promedio de todos los jugadores y también se dice."""
    full = {TEAM: {"fouls_today": 13.0, "fouls_usual": 11.0, "fouls_drawn_today": 12.0, "fouls_drawn_usual": 11.0, "yellow_today": 2.4}}
    r = row(PD.build(games(7), today(7), full), 7)
    assert r["card_model"] == "jugador + partido" and r["fouled_model"] == "jugador + partido"
    cards_only = row(PD.build(games(7), today(7), {TEAM: {"yellow_today": 2.4}}), 7)
    assert cards_only["card_model"] == "jugador + partido" and cards_only["fouled_model"] == "jugador"
    alone = row(PD.build(games(7), today(7)), 7)
    assert alone["card_model"] == "jugador" and alone["fouled_model"] == "jugador" and "sin ajuste" in alone["model"]
    nameless = row(PD.build(games(7, position=None), today(7), full), 7)
    assert nameless["card_model"] == "jugador + partido (sin posición)" and nameless["position"] == "—"
    assert "promedio de todos" in nameless["model"]


def test_only_matches_with_minutes_count_as_played():
    """Estar en la lista sin pisar la cancha no es un partido jugado: la muestra que se informa son los 14 con minutos."""
    bench = games(7, n=6, minutes=0, starter=0, fouls=np.nan, match_id=np.arange(6) + 700, rank_recent=np.arange(6) + 14)
    unknown = games(7, n=3, minutes=np.nan, starter=0, match_id=np.arange(3) + 800, rank_recent=np.arange(3) + 20)
    r = row(PD.build(pd.concat([games(7, n=14), bench, unknown]), today(7)), 7)
    assert r["played"] == 14 and np.isfinite(r["p_foul_1"]) and np.isfinite(r["p_card"])
    assert r["foul_rate_p90"] == pytest.approx(row(PD.build(games(7, n=14), today(7)), 7)["foul_rate_p90"])


def test_minutes_beyond_ninety_count_as_ninety():
    long, full = (row(PD.build(games(7, minutes=m, fouls=2.0), today(7)), 7) for m in (97, 90))
    assert long["foul_rate_p90"] == pytest.approx(full["foul_rate_p90"]) and long["expected_minutes"] <= 90.0


def test_substitute_plays_less_and_fouls_more_per_minute():
    history = pd.concat([games(7, n=10), games(7, n=10, minutes=25, starter=0, match_id=np.arange(10) + 500, rank_recent=np.arange(10) + 10)])
    start, bench = (row(PD.build(history, today(7, starter=s)), 7) for s in (True, False))
    assert bench["expected_minutes"] < 35.0 < 80.0 < start["expected_minutes"]
    assert bench["p_foul_1"] < start["p_foul_1"] and bench["role"] == "suplente"
    extra = PD.config()["fouls"]["substitute_minutes"]
    assert start["fouls_mean"] == pytest.approx(start["foul_rate_p90"] * start["expected_minutes"] / 90.0)
    assert bench["fouls_mean"] == pytest.approx(bench["foul_rate_p90"] * (bench["expected_minutes"] + extra) / 90.0)


def test_without_lineup_mixes_starter_and_substitute():
    history = pd.concat([games(7, n=10), games(7, n=10, minutes=25, starter=0, match_id=np.arange(10) + 500, rank_recent=np.arange(10) + 10)])
    start, bench, unknown = (row(PD.build(history, today(7, starter=s)), 7) for s in (True, False, None))
    assert bench["p_foul_1"] < unknown["p_foul_1"] < start["p_foul_1"]
    assert unknown["role"] == "sin alineación" and "sin alineación" in unknown["model"]
    assert row(PD.build(history, None), 7)["p_foul_1"] == pytest.approx(unknown["p_foul_1"])     # sin tabla de hoy: todos los de la muestra
    w = 0.5 ** (np.arange(20) / PD.config()["half_life"])                 # los 10 más recientes fueron de titular
    share = (w[:10].sum() + 1.0) / (w.sum() + 2.0)
    assert share > 0.5 and f"titular ({share:.0%})" in unknown["model"]
    assert unknown["expected_minutes"] == pytest.approx(share * start["expected_minutes"] + (1 - share) * bench["expected_minutes"])


def test_team_expectation_today_moves_the_rate():
    usual = {TEAM: {"fouls_today": 12.0, "fouls_usual": 12.0}}
    rough = {TEAM: {"fouls_today": 15.0, "fouls_usual": 12.0}}
    wild = {TEAM: {"fouls_today": 60.0, "fouls_usual": 12.0}}
    base, more, capped = (row(PD.build(games(7), today(7), ctx), 7)["foul_rate_p90"] for ctx in (usual, rough, wild))
    assert more == pytest.approx(base * 15.0 / 12.0)
    assert capped == pytest.approx(base * PD.config()["context_clip"][1])
    r = row(PD.build(games(7), today(7)), 7)
    assert "sin ajuste" in r["model"] and r["foul_rate_p90"] != base       # sin datos del equipo: el promedio típico, y se dice


def test_fouls_received_follow_the_rival():
    calm = {TEAM: {"fouls_drawn_today": 11.0, "fouls_drawn_usual": 11.0}}
    rough = {TEAM: {"fouls_drawn_today": 14.0, "fouls_drawn_usual": 11.0}}
    a, b = (row(PD.build(games(7, fouled=2.0), today(7), ctx), 7) for ctx in (calm, rough))
    assert b["fouled_rate_p90"] > a["fouled_rate_p90"] and b["p_fouled_1"] > a["p_fouled_1"] > a["p_fouled_2"]
    assert a["foul_rate_p90"] == b["foul_rate_p90"]


def test_missing_statistic_is_not_zero_and_extra_time_is_left_out():
    clean = row(PD.build(games(7, n=16, fouls=2.0), today(7)), 7)
    history = pd.concat([games(7, n=16, fouls=2.0),
                         games(7, n=2, fouls=np.nan, match_id=[900, 901], rank_recent=[16, 17]),
                         games(7, n=2, fouls=9.0, minutes=120, extra_time=1, match_id=[902, 903], rank_recent=[18, 19])])
    r = row(PD.build(history, today(7)), 7)
    assert r["foul_rate_p90"] == pytest.approx(clean["foul_rate_p90"])
    assert r["played"] == 18                                               # los dos sin el dato de faltas sí cuentan como jugados


def test_card_risk_grows_with_fouls_own_cards_and_the_match():
    ctx = lambda y: {TEAM: {"yellow_today": y}}  # noqa: E731
    calm = pd.concat([games(7, fouls=0.5), games(8, fouls=3.0), games(9, fouls=0.5, yellow=[1.0, 0.0] * 10)])
    t = PD.build(calm, today(7, 8, 9), ctx(2.0)).table.set_index("player_id")
    assert t.loc[8, "p_card"] > t.loc[7, "p_card"] and t.loc[9, "p_card"] > t.loc[7, "p_card"]
    hot = PD.build(calm, today(7, 8, 9), ctx(3.0)).table.set_index("player_id")
    assert (hot["p_card"] > t["p_card"]).all() and (hot["p_card"] < 0.9).all()
    assert t.loc[7, "card_risk_p90"] > 0


def test_card_history_counts_reds_and_skips_unknown_matches():
    clean = row(PD.build(games(7), today(7)), 7)
    sent_off = row(PD.build(games(7, red_cards=[1.0] * 4 + [0.0] * 16), today(7)), 7)            # roja directa: también es tarjeta
    assert sent_off["card_ratio"] > clean["card_ratio"]
    booked = games(7, n=10, yellow=1.0)
    unknown = games(7, n=10, yellow=np.nan, red_cards=np.nan, match_id=np.arange(10) + 500, rank_recent=np.arange(10) + 10)
    with_gaps, alone = (row(PD.build(h, today(7)), 7) for h in (pd.concat([booked, unknown]), booked))
    assert with_gaps["played"] == 20 and with_gaps["card_ratio"] == pytest.approx(alone["card_ratio"])   # sin dato no es «sin tarjeta»


def test_card_uses_his_usual_fouls_not_todays_move():
    """El partido de hoy entra en la tarjeta por las amarillas esperadas del equipo; sus faltas entran como él suele ser."""
    quiet = {TEAM: {"yellow_today": 2.0}}
    rough = {TEAM: {"yellow_today": 2.0, "fouls_today": 15.0, "fouls_usual": 12.0}}
    a, b = (row(PD.build(games(7, fouls=2.0), today(7), ctx), 7) for ctx in (quiet, rough))
    assert b["foul_rate_p90"] > a["foul_rate_p90"]
    assert b["foul_ratio"] == pytest.approx(a["foul_ratio"]) and b["p_card"] == pytest.approx(a["p_card"])


def test_goalkeeper_starts_from_his_own_position():
    r = row(PD.build(games(1, fouls=0.0, fouled=0.0, position=GK), today(1)), 1)
    assert r["position"] == "POR" and r["p_foul_1"] < 0.05 and r["p_card"] < 0.08


def test_distribution_and_probabilities_agree():
    result = PD.build(games(7, fouls=2.0, fouled=1.5), today(7))
    r = row(result, 7)
    for stat, col in (("fouls", "p_foul"), ("fouled", "p_fouled")):
        pmf = result.pmf(7, stat)
        assert pmf.sum() == pytest.approx(1.0, abs=1e-6)
        assert 1.0 - pmf[0] == pytest.approx(r[f"{col}_1"]) and 1.0 - pmf[:2].sum() == pytest.approx(r[f"{col}_2"])
        assert result.prob_at_least(7, stat, 3) == pytest.approx(1.0 - pmf[:3].sum())
        short = result.pmf(7, stat, support=2)                              # la última casilla junta «2 o más»
        assert short.sum() == pytest.approx(1.0) and short[-1] == pytest.approx(r[f"{col}_2"])
    assert result.pmf(7, "card") == pytest.approx([1.0 - r["p_card"], r["p_card"]])
    assert result.pmf(99, "fouls") is None


def test_each_team_uses_its_own_context_and_rows():
    history = pd.concat([games(7, fouls=1.0), games(70, fouls=1.0, team=RIVAL)])
    who = pd.concat([today(7), today(70, team=RIVAL)])
    ctx = {TEAM: {"fouls_today": 14.0, "fouls_usual": 12.0}, RIVAL: {"fouls_today": 10.0, "fouls_usual": 12.0}}
    t = PD.build(history, who, ctx).table.set_index("player_id")
    assert t.loc[7, "foul_rate_p90"] > t.loc[70, "foul_rate_p90"] and t.loc[70, "team_id"] == RIVAL


def test_position_is_todays_or_else_the_most_recent():
    history = games(7, position=[MID] * 10 + [DEF] * 10)                     # los 10 más recientes, de mediocampista
    assert row(PD.build(history, today(7)), 7)["position"] == "MED"
    assert row(PD.build(history, today(7).assign(position_name=DEF)), 7)["position"] == "DEF"


def test_matches_with_another_team_do_not_count():
    """Un traspasado aparece en las muestras de los dos equipos: para su equipo de hoy solo valen los partidos con él."""
    here, there = games(7, fouls=1.0), games(7, fouls=4.0, team=RIVAL)
    both, alone = (PD.build(h, today(7)) for h in (pd.concat([here, there]), here))
    assert row(both, 7)["played"] == 20 and row(both, 7)["foul_rate_p90"] == pytest.approx(row(alone, 7)["foul_rate_p90"])
    two = PD.build(pd.concat([here, there]), pd.concat([today(7), today(7, team=RIVAL)]))
    assert two.prob_at_least(7, "fouls", 1, team_id=RIVAL) > two.prob_at_least(7, "fouls", 1, team_id=TEAM)


def test_rank_comes_from_dates_when_missing():
    """Sin `rank_recent`, el partido más reciente del equipo (por fecha) es el 0, como en producción."""
    h = games(7, n=16, fouls=[4.0] * 4 + [0.0] * 12).drop(columns="rank_recent")
    h["match_date"] = pd.Timestamp("2026-10-01") - pd.to_timedelta(np.arange(16) * 7, unit="D")       # los 4 con faltas son los últimos
    recent = row(PD.build(h, today(7)), 7)["foul_rate_p90"]
    h["match_date"] = pd.Timestamp("2026-10-01") + pd.to_timedelta(np.arange(16) * 7, unit="D")       # ahora son los más viejos
    assert recent > row(PD.build(h, today(7)), 7)["foul_rate_p90"]


def test_config_has_every_parameter():
    c = PD.config()
    assert "min_matches" not in c and c["minutes_prior"] > 0       # el mínimo de partidos vive en `players.gets_probability`
    for stat in PD.STATS:
        assert set(c[stat]["rate"]) == {"POR", "DEF", "MED", "DEL", "other"} and c[stat]["prior_strength"] > 0
        assert c[stat]["substitute_minutes"] > 0 and "substitute" not in c[stat]
    for role in ("starter", "substitute"):
        assert all(len(v) == 10 and min(v) > 0 and max(v) <= 90 for v in c["minutes"][role].values())
    assert set(c["card"]["base"]) == set(c["card"]["rate"])


# ----------------------------------------------------------------- niveles: entradas conocidas dan probabilidades conocidas
def gold(**changes):
    """Parámetros fijos y redondos, para hacer la cuenta a mano: lo que se comprueba con ellos no depende del archivo de
    configuración. La cuenta de cada número esperado está en el comentario de su prueba."""
    same = lambda v: {"POR": v, "DEF": v, "MED": v, "DEL": v, "other": v}  # noqa: E731
    c = {"half_life": 1e9, "minutes_prior": 5.0, "typical_team_fouls": 12.0, "typical_team_yellow": 2.0,
         "context_clip": [0.6, 1.6],
         "fouls": {"prior_strength": 8.0, "substitute_minutes": 9.0, "rate": same(1.2), "shape": 0.0},
         "fouled": {"prior_strength": 4.0, "substitute_minutes": 6.0, "rate": same(1.0), "shape": 6.0},
         "card": {"prior_strength": 20.0, "substitute_minutes": 15.0, "rate": same(0.2), "base": same(float(np.log(0.25))),
                  "foul_power": 0.5, "card_power": 0.5, "team_power": 1.0},
         "minutes": {"starter": same([45.0] * 5 + [90.0] * 5), "substitute": same([30.0] * 10)}}
    return {**c, **changes}


# Hoy su equipo espera 13,2 faltas (viene de 11), a su equipo le esperan 13,2 (le vienen haciendo 11) y espera 3 amarillas.
GOLD_MATCH = {TEAM: {"fouls_today": 13.2, "fouls_usual": 11.0, "fouls_drawn_today": 13.2, "fouls_drawn_usual": 11.0, "yellow_today": 3.0}}


def gold_history():
    """20 partidos completos de titular: 2 faltas en cada uno (40), 30 recibidas y tarjeta en 5."""
    return games(7, fouls=2.0, fouled=[1.0, 2.0] * 10, yellow=[1.0] * 5 + [0.0] * 15)


def test_known_history_gives_known_card_probability_as_starter():
    """Faltas propias (40 + 8 x 1,2) / (20 + 8) = 1,7714, que es 1,4762 veces su posición; tarjetas (5 + 20 x 0,2) / (20 + 20)
    = 0,225, que es 1,125 veces; su equipo espera 3 amarillas contra 2 típicas: 1,5 veces.
    Riesgo por 90 = 0,25 x raíz(1,4762) x raíz(1,125) x 1,5 = 0,4833.
    Minutos: sus 20 partidos de 90 pesan 20 y los típicos pesan 5 (la mitad a 45): 90 % a 90 minutos y 10 % a 45.
    P(tarjeta) = 0,9 x (1 - e^-0,4833) + 0,1 x (1 - e^-0,2416) = 0,3664."""
    r = row(PD.build(gold_history(), today(7), GOLD_MATCH, settings=gold()), 7)
    assert r["foul_ratio"] == pytest.approx(1.4762, abs=5e-5) and r["card_ratio"] == pytest.approx(1.125)
    assert r["team_cards_ratio"] == pytest.approx(1.5) and r["card_risk_p90"] == pytest.approx(0.4833, abs=5e-5)
    assert r["expected_minutes"] == pytest.approx(85.5)
    assert r["p_card"] == pytest.approx(0.3664, abs=5e-4)


def test_known_history_gives_known_card_probability_as_substitute():
    """Mismo riesgo (0,4833 por 90 de titular). Nunca entró de suplente, así que sus minutos son los típicos: 30. Para la
    tarjeta la entrada de un suplente cuenta 15 minutos más: 0,4833 x (30 + 15) / 90 = 0,2416 y P = 1 - e^-0,2416 = 0,2147.
    (Sin los minutos añadidos saldría 0,1488.)"""
    r = row(PD.build(gold_history(), today(7, starter=False), GOLD_MATCH, settings=gold()), 7)
    assert r["expected_minutes"] == pytest.approx(30.0) and r["card_risk_p90"] == pytest.approx(0.4833, abs=5e-5)
    assert r["p_card"] == pytest.approx(0.2147, abs=5e-4)


def test_known_history_gives_known_fouls_received_probabilities():
    """El nivel de su equipo es 11 / 12 de lo típico y hoy se espera 13,2 / 11 = 1,2 veces lo suyo:
    tasa = (30 + 4 x 1,0 x 11/12) / (20 + 4) x 1,2 = 1,6833 por 90. Binomial negativa de forma 6 con 90 % a 90 minutos y
    10 % a 45: P(1 o más) = 0,7504 y P(2 o más) = 0,4485. (Con Poisson, 1 o más daría 0,7897.)"""
    r = row(PD.build(gold_history(), today(7), GOLD_MATCH, settings=gold()), 7)
    assert r["fouled_rate_p90"] == pytest.approx(1.6833, abs=5e-5)
    assert r["p_fouled_1"] == pytest.approx(0.7504, abs=5e-4) and r["p_fouled_2"] == pytest.approx(0.4485, abs=5e-4)


def test_known_history_gives_known_bands():
    """La banda es el intervalo del 90 % de la tasa propia (Gamma con eventos + 0,5 y los partidos que la sostienen), pasada por
    los mismos minutos y la misma distribución que el número central.
    Recibidas: tasa 1,6833 con 24 partidos detrás: de 1,2908 a 2,1649 por 90; con la binomial negativa de forma 6,
    1 o más va de 0,6663 a 0,8213 y 2 o más de 0,3377 a 0,5619. (Con Poisson el extremo bajo daría 0,7000.)
    Tarjeta: su tasa de tarjetas 0,225 con 40 partidos detrás: de 0,1265 a 0,3768; el riesgo se mueve con la raíz de ese
    cambio (0,3623 a 0,6254 por 90) y P(tarjeta) va de 0,2901 a 0,4453."""
    r = row(PD.build(gold_history(), today(7), GOLD_MATCH, settings=gold()), 7)
    assert (r["p_fouled_1_lo"], r["p_fouled_1_hi"]) == pytest.approx((0.6663, 0.8213), abs=5e-4)
    assert (r["p_fouled_2_lo"], r["p_fouled_2_hi"]) == pytest.approx((0.3377, 0.5619), abs=5e-4)
    assert (r["p_card_lo"], r["p_card_hi"]) == pytest.approx((0.2901, 0.4453), abs=5e-4)


def test_known_history_gives_known_fouls_committed_probabilities():
    """tasa = (40 + 8 x 1,2 x 11/12) / (20 + 8) x 1,2 = 2,0914 por 90; Poisson con 90 % a 90 minutos y 10 % a 45:
    P(1 o más) = 0,8537 y P(2 o más) = 0,5845."""
    r = row(PD.build(gold_history(), today(7), GOLD_MATCH, settings=gold()), 7)
    assert r["foul_rate_p90"] == pytest.approx(2.0914, abs=5e-5)
    assert r["p_foul_1"] == pytest.approx(0.8537, abs=5e-4) and r["p_foul_2"] == pytest.approx(0.5845, abs=5e-4)


def test_fouls_received_move_with_the_match_only_up_to_the_cap():
    """Si al rival se le esperan el doble de las faltas que le vienen haciendo a su equipo, el movimiento se queda en el tope
    (1,6): (30 + 4 x 11/12) / 24 x 1,6 = 2,2444, no 2,8056."""
    wild = {TEAM: {**GOLD_MATCH[TEAM], "fouls_drawn_today": 22.0}}
    r = row(PD.build(gold_history(), today(7), wild, settings=gold()), 7)
    assert r["fouled_rate_p90"] == pytest.approx(2.2444, abs=5e-5)


def test_recent_matches_weigh_more_in_todays_minutes():
    """Vida media de 4 partidos: los 8 más recientes los jugó enteros y los 8 más viejos, 45 minutos. Los minutos de hoy son el
    promedio con esos pesos (más los típicos, que pesan 5 partidos): 74,80. Sin la recencia saldría 67,50."""
    history = games(7, n=16, minutes=[90.0] * 8 + [45.0] * 8)
    r = row(PD.build(history, today(7), settings=gold(half_life=4.0)), 7)
    w = 0.5 ** (np.arange(16) / 4.0)
    by_hand = (w[:8].sum() * 90 + w[8:].sum() * 45 + 2.5 * 45 + 2.5 * 90) / (w.sum() + 5.0)
    assert by_hand == pytest.approx(74.80, abs=5e-3)
    assert r["expected_minutes"] == pytest.approx(by_hand)


def test_the_team_engine_context_reaches_the_players():
    """Lo que entrega el motor de equipos llega al jugador tal como sale de él, por equipo. Si lo que llega no es de los
    equipos de hoy, falla: perder el ajuste del partido sin avisar no es una opción."""
    from analysis import discipline_engine as DE
    from tests.test_discipline_engine import sample

    engine = DE.build(sample(TEAM, range(10, 22), 14, 10, yellow=3.0, yellow_against=1.5),
                      sample(RIVAL, range(30, 42), 9, 13, first_match=100), 1)
    history, who = pd.concat([games(7), games(70, team=RIVAL)]), pd.concat([today(7), today(70, team=RIVAL)])
    t = PD.build(history, who, engine.player_context()).table.set_index("player_id")
    typical, yellow, fouls = PD.config()["typical_team_yellow"], engine.mean("yellow"), engine.mean("fouls")
    assert t.loc[7, "team_cards_ratio"] == pytest.approx(yellow["home"] / typical)
    assert t.loc[70, "team_cards_ratio"] == pytest.approx(yellow["away"] / typical)
    assert "ajustada" in t.loc[7, "model"] and "ajustada" in t.loc[70, "model"]
    plain = PD.build(history, who).table.set_index("player_id")
    assert t.loc[7, "foul_rate_p90"] != pytest.approx(plain.loc[7, "foul_rate_p90"]) and fouls["home"] > fouls["away"]
    with pytest.raises(ValueError, match="equipos de hoy"):
        PD.build(history, who, {"home": {"yellow_today": 3.0}, "away": {"yellow_today": 2.0}})


def test_a_substitute_stint_counts_its_minutes_plus_the_added_ones():
    """20 entradas de suplente de 30 minutos, con 1 falta cometida y 1 recibida en cada una y tarjeta en 4. Hoy entra de suplente
    (30 minutos, como siempre).
    Recibidas (6 minutos añadidos): cada entrada cuenta 36 minutos, 20 x 36/90 = 8 partidos; tasa (20 + 4 x 1,0) / (8 + 4) = 2,0
    por 90; hoy 2,0 x 36/90 = 0,8 y P(1 o más) = 0,5281, P(2 o más) = 0,1950.
    Cometidas (9 añadidos): (20 + 8 x 1,2) / (20 x 39/90 + 8) = 1,776; hoy 1,776 x 39/90 = 0,7696 y P(1 o más) = 0,5368.
    Tarjeta (15 añadidos): (4 + 20 x 0,2) / (20 x 45/90 + 20) = 0,2667, 1,3333 veces su posición; sus faltas, 1,48 veces;
    riesgo 0,25 x raíz(1,48) x raíz(1,3333) = 0,3512 por 90; hoy 0,3512 x 45/90 y P = 0,1610."""
    history = games(7, minutes=30, starter=0, yellow=[1.0] * 4 + [0.0] * 16)
    r = row(PD.build(history, today(7, starter=False), settings=gold()), 7)
    assert r["fouled_rate_p90"] == pytest.approx(2.0) and r["foul_rate_p90"] == pytest.approx(1.776)
    assert r["p_fouled_1"] == pytest.approx(0.5281, abs=5e-4) and r["p_fouled_2"] == pytest.approx(0.1950, abs=5e-4)
    assert r["p_foul_1"] == pytest.approx(0.5368, abs=5e-4)
    assert r["card_risk_p90"] == pytest.approx(0.3512, abs=5e-5) and r["p_card"] == pytest.approx(0.1610, abs=5e-4)
    assert r["expected_minutes"] == pytest.approx(30.0)                    # los minutos que se muestran son los del reloj


# ----------------------------------------------------------------- dentro del análisis: las mismas filas que ya tienen número
def raw(player, n=16, **kw):
    """Filas como las de `loaders.load_players`, con lo que pide `players.player_rates`."""
    d = games(player, n=n, **kw)
    d["match_date"] = pd.Timestamp("2026-11-01") - pd.to_timedelta(d["rank_recent"] * 7, unit="D")
    return d.drop(columns="rank_recent").assign(player_name=f"Jugador {player}", team_name="Equipo", goals=0.0, assists=0.0, total_shots=1.0,
                                               shots_on_target=0.0, xg=0.1, key_passes=0.0, rating=7.0)


def test_who_gets_a_probability_is_decided_in_one_place(monkeypatch):
    from analysis import players as plr

    assert plr.gets_probability(15, 30.0) and not plr.gets_probability(14, 30.0) and not plr.gets_probability(15, 0.0)
    assert not plr.gets_probability(float("nan"), 30.0) and not plr.gets_probability(20, float("nan"))
    monkeypatch.setattr(plr, "MIN_APPS_FOR_PROPS", 2)
    assert plr.gets_probability(2, 1.0)


def test_inside_the_analysis_the_same_players_keep_a_number():
    """El de 16 partidos en la lista (4 de ellos sin pisar la cancha) sigue con número; el de 10 sigue sin él; la baja, también.
    La tarjeta pasa a ser la de este modelo y la fórmula anterior queda al lado; las faltas cometidas no se tocan."""
    from analysis import players as plr

    bench = raw(7, n=4, minutes=0, starter=0, fouls=np.nan, fouled=np.nan, match_id=np.arange(4) + 700)
    bench["match_date"] = pd.Timestamp("2026-07-01") - pd.to_timedelta(np.arange(4) * 7, unit="D")
    history = pd.concat([raw(7, n=12, fouls=2.0, fouled=2.0, yellow=[1.0, 0.0] * 6), bench, raw(8, n=10), raw(9), raw(70, team=RIVAL)])
    before = plr.player_rates(history, 6.0, unavailable_ids={9})
    after = PD.for_match(before, history, {TEAM: {"yellow_today": 2.4}, RIVAL: {"yellow_today": 1.8}})
    assert list(after["player_id"]) == list(before["player_id"]) and len(after) == 4
    a, b = after.set_index("player_id"), before.set_index("player_id")
    assert b.loc[7, "apps"] == 16 and np.isfinite(b.loc[7, "p_card"])
    solo = PD.build(history, today(7, starter=None), {TEAM: {"yellow_today": 2.4}}).table.iloc[0]
    assert a.loc[7, "p_card"] == pytest.approx(solo["p_card"]) and a.loc[7, "p_card"] != pytest.approx(b.loc[7, "p_card"])
    assert a.loc[7, "p_card_simple"] == pytest.approx(b.loc[7, "p_card"])
    assert a.loc[7, "p_fouled_1"] == pytest.approx(solo["p_fouled_1"]) and a.loc[7, "p_fouled_2"] == pytest.approx(solo["p_fouled_2"])
    assert a.loc[7, "discipline_played"] == 12 and a.loc[7, "card_model"] == "jugador + partido" and a.loc[7, "fouled_model"] == "jugador"
    assert a.loc[7, "p_foul_1"] == b.loc[7, "p_foul_1"] and a.loc[7, "p_foul_2"] == b.loc[7, "p_foul_2"]
    assert a.loc[7, "p_card_lo"] < a.loc[7, "p_card"] < a.loc[7, "p_card_hi"]
    assert a.loc[7, "p_fouled_1_lo"] < a.loc[7, "p_fouled_1"] < a.loc[7, "p_fouled_1_hi"]
    assert a.loc[7, "p_fouled_2_lo"] < a.loc[7, "p_fouled_2"] < a.loc[7, "p_fouled_2_hi"]
    for player in (8, 9):                                             # 10 partidos, y una baja: ni antes ni ahora
        assert np.isnan(b.loc[player, "p_card"]) and np.isnan(a.loc[player, "p_card"]) and np.isnan(a.loc[player, "p_fouled_1"])
        assert a.loc[player, "card_model"] is None and np.isnan(a.loc[player, "p_card_lo"])
    assert a.loc[70, "card_model"] == "jugador + partido" and np.isfinite(a.loc[70, "p_fouled_1"])


def test_inside_the_analysis_the_role_comes_from_the_lineup():
    """Con alineación de su equipo: titular o suplente («si entra»). Sin ella: mezcla de los dos papeles."""
    from analysis import players as plr

    history = pd.concat([raw(7), raw(8), raw(70, team=RIVAL)])
    after = PD.for_match(plr.player_rates(history, 6.0, probable_ids={7}), history).set_index("player_id")
    role = lambda player, starter, team=TEAM: PD.build(history, today(player, starter=starter, team=team)).table.iloc[0]  # noqa: E731
    assert after.loc[7, "p_card"] == pytest.approx(role(7, True)["p_card"])
    assert after.loc[8, "p_card"] == pytest.approx(role(8, False)["p_card"])                       # su equipo tiene once y él no está
    assert after.loc[70, "p_card"] == pytest.approx(role(70, None, RIVAL)["p_card"])               # el rival no tiene alineación
    assert after.loc[8, "p_fouled_1"] < after.loc[7, "p_fouled_1"]


def test_inside_the_analysis_an_empty_table_stays_empty():
    from analysis import players as plr

    empty = plr.player_rates(pd.DataFrame(), 6.0)
    assert PD.for_match(empty, pd.DataFrame()).empty


def test_player_tables_show_fouls_received_and_the_model_of_each_row():
    """La pantalla: faltas recibidas y el modelo usado en cada fila con sus partidos con minutos. El resumen para la IA tiene un
    tope de tamaño y cada byte de esta tabla le quita jugadores: ahí las dos recibidas van en una celda («45/12») y el modelo
    en corto («J+P 16»), con su leyenda. Con la tabla de antes (modelo apagado o caído) no se rompe nada y se dice."""
    from types import SimpleNamespace

    from analysis import players as plr
    from analysis.dossier import _players_section
    from ui.page_players import HELP, PROP_COLUMNS, _format_players

    history = pd.concat([raw(7, fouled=2.0), raw(8, n=10), raw(70, team=RIVAL)])
    before = plr.player_rates(history, 6.0, team_factors={TEAM: {"goals": 1.1, "shots": 1.2, "sot": 1.3, "fouls": 0.9, "cards": 0.8}})
    after = PD.for_match(before, history, {TEAM: {"yellow_today": 2.4, "fouls_drawn_today": 12.0, "fouls_drawn_usual": 11.0}})
    new = ("P(≥1 falta recibida)", "P(≥2 faltas recibidas)", "Modelo de tarjeta y recibidas (partidos con minutos)")
    short = ("Recibe ≥1/≥2 faltas (%)", "Modelo tarjeta/recibidas")
    for table in (after, before):
        assert all(col in PROP_COLUMNS and col in _format_players(table).columns for col in new)
        md = _players_section(SimpleNamespace(players=table, match_info=None))
        header = next(line for line in md.splitlines() if line.startswith("| Jugador"))
        assert all(f"| {col} |" in header for col in short) and not any(col in header for col in new)
        n = len(header.split("|"))
        assert all(len(line.split("|")) == n for line in md.splitlines() if line.startswith("| "))
    line = lambda md, player: next(x for x in md.splitlines() if x.startswith(f"| Jugador {player} "))  # noqa: E731
    md = _players_section(SimpleNamespace(players=after, match_info=None))
    factor = (2.4 / PD.config()["typical_team_yellow"]) ** PD.config()["card"]["team_power"]
    a = after.set_index("player_id")
    fouled = f"| {a.loc[7, 'p_fouled_1'] * 100:.0f}/{a.loc[7, 'p_fouled_2'] * 100:.0f} |"
    assert f"{fouled} J+P 16 |" in line(md, 7) and f"1.10 / 1.20 / 1.30 / 0.90 / {factor:.2f} |" in line(md, 7)
    assert "| J 16 |" in line(md, 70) and "| — | — |" in line(md, 8)                    # al rival no le llegó el partido; el 8 no tiene número
    legend = md.split("| Jugador")[0]
    assert legend.endswith(PD.MD_LEGEND + "\n\n") and len(PD.MD_LEGEND.encode("utf-8")) < 520   # cada byte cuenta en el resumen
    for text in ("«si entra»", "J+P =", "J =", "s/p =", "ant. =", "sin mercado en la casa", "unos 5 puntos alta", "419 casos"):
        assert text in PD.MD_LEGEND, text
    old = _players_section(SimpleNamespace(players=before, match_info=None))
    assert "| — | ant. |" in line(old, 7) and "1.10 / 1.20 / 1.30 / 0.90 / 0.80 |" in line(old, 7)
    assert PD.model_code({"card_model": "jugador + partido (sin posición)", "fouled_model": "jugador (sin posición)",
                          "discipline_played": 9}) == "tarjeta J+P s/p; recibidas J s/p 9"
    assert PD.model_code({"p_card": float("nan")}) == "—"
    screen = _format_players(after).set_index("player_id")
    assert screen.loc[7, new[2]] == "jugador + partido (16)" and screen.loc[8, new[2]] == "—"
    assert "«si entra»" in HELP and "jugador + partido" in HELP                          # la pantalla lleva la leyenda larga
    assert "las demás probabilidades de la fila usan los minutos esperados" in HELP      # dos formas de contar al suplente
    assert "P(≥1 falta) de 70 % o más ha salido unos 5 puntos alta" in HELP              # medido: la fórmula de faltas cometidas no cambia


# ----------------------------------------------------------------- los tres papeles (titular / suplente / sin alineación) y «Cálculo»
def _three_roles():
    """El 7 alterna titular (90) y suplente (25) y ve amarilla en la mitad de sus partidos; el 8 es titular fijo."""
    from analysis import players as plr

    mixed = raw(7, yellow=[1.0, 0.0] * 8)
    mixed.loc[mixed.index[1::2], ["minutes_played", "is_starter"]] = [25.0, 0.0]
    history = pd.concat([mixed, raw(8), raw(9, n=10), raw(70, team=RIVAL)])
    context = {TEAM: {"yellow_today": 2.4}, RIVAL: {"yellow_today": 1.8}}
    return history, context, lambda **kw: plr.player_rates(history, 6.0, **kw)


def test_inside_the_analysis_each_player_carries_his_card_in_the_three_roles():
    """La tabla «Escenarios por jugador» repite cada probabilidad con otros minutos; la tarjeta de este modelo no sale de unos
    minutos sino de un papel, así que la fila trae su número de titular, de suplente («si entra») y sin alineación. El de hoy
    es uno de los tres, y el «titular» de un archivo sin alineación es el del archivo con ese jugador de titular."""
    from analysis import player_scenarios as ps

    history, context, rates = _three_roles()
    table = lambda **kw: PD.for_match(rates(**kw), history, context).set_index("player_id")  # noqa: E731
    plain, lined, benched = table(), table(probable_ids={7}), table(probable_ids={8})
    assert [key for key, _ in PD.SCENARIO_ROLES] == [key for key, _, _ in ps.BASES]          # las mismas tres bases, con el mismo nombre
    cols = [f"p_card_{key}" for key, _ in PD.SCENARIO_ROLES]
    for t in (lined, benched):                                                               # no dependen de la alineación de hoy
        assert t.loc[7, cols].astype(float).to_numpy() == pytest.approx(plain.loc[7, cols].astype(float).to_numpy(), abs=1e-12)
    assert plain.loc[7, "p_card"] == plain.loc[7, "p_card_history"] and plain.loc[70, "p_card"] == plain.loc[70, "p_card_history"]
    assert lined.loc[7, "p_card"] == lined.loc[7, "p_card_starter"] and lined.loc[8, "p_card"] == lined.loc[8, "p_card_sub"]
    assert benched.loc[7, "p_card"] == benched.loc[7, "p_card_sub"] and benched.loc[70, "p_card"] == benched.loc[70, "p_card_history"]
    assert plain.loc[7, "p_card_sub"] < plain.loc[7, "p_card_history"] < plain.loc[7, "p_card_starter"]
    solo = lambda starter: PD.build(history, today(7, starter=starter), context).table.iloc[0]["p_card"]  # noqa: E731
    assert plain.loc[7, cols].astype(float).to_numpy() == pytest.approx([solo(True), solo(False), solo(None)], abs=1e-12)
    assert plain.loc[9, cols].isna().all() and np.isnan(plain.loc[9, "p_card"])              # 10 partidos: sin número en ninguna base
    assert lined.loc[7, "card_model"] == "jugador + partido" and lined.loc[7, "discipline_played"] == 16


def test_the_scenario_table_takes_the_card_of_each_role_from_this_model():
    """En «Escenarios por jugador» la base de hoy dice lo mismo que la tabla de jugadores: la tarjeta de cada papel es la de este
    modelo y los demás mercados siguen con su cuenta. Con la tabla de antes (modelo apagado o caído), todo como estaba."""
    from analysis import player_scenarios as ps
    from analysis.odds import normalize_player

    history, context, rates = _three_roles()
    before = rates(probable_ids={8})                                                         # hoy el 7 es suplente
    after = PD.for_match(before, history, context)
    name = normalize_player("Jugador 7")
    keys = [f"player.card.{name}.1", f"player.shots.{name}.1"]
    new, old = ps.rows(after, keys)[0], ps.rows(before, keys)[0]
    assert new["player"] == "Jugador 7" and new["today"] == "sub"
    a = after.set_index("player_id").loc[7]
    by = lambda rows: {m["column"]: m for m in rows["markets"]}  # noqa: E731
    card_new, card_old = by(new)["p_card"], by(old)["p_card"]
    assert [card_new[k] for k in ("starter", "sub", "history")] == [a["p_card_starter"], a["p_card_sub"], a["p_card_history"]]
    assert card_new[new["today"]] == a["p_card"] and card_new["by_role"] is True
    assert card_old["sub"] == pytest.approx(a["p_card_simple"]) and card_old["by_role"] is False     # la fórmula anterior, por minutos
    assert by(new)["p_shot_1"] == by(old)["p_shot_1"] and by(new)["p_shot_1"]["by_role"] is False
    text, text_old = ps.markdown([new]), ps.markdown([old])
    note = "Recibe tarjeta: del modelo de jugadores, por papel (de suplente, «si entra»)."
    assert note in text and note not in text_old
    assert f"{a['p_card_starter'] * 100:.0f}/{a['p_card_sub'] * 100:.0f}/{a['p_card_history'] * 100:.0f}" in text


def test_a_base_without_minutes_has_no_card_either():
    """Si en una base la cuenta de siempre no da número (0 minutos esperados en ese papel), la tarjeta tampoco lo da ahí."""
    from analysis import player_scenarios as ps
    from analysis.odds import normalize_player

    history, context, rates = _three_roles()
    after = PD.for_match(rates(), history, context)
    after.loc[after["player_id"] == 8, "minutes_sub"] = 0.0
    row = ps.rows(after, [f"player.card.{normalize_player('Jugador 8')}.1"])[0]
    assert row["markets"][0]["sub"] is None and row["markets"][0]["starter"] is not None


def test_the_selection_row_says_which_card_model_it_used_and_why():
    """Columna «Cálculo» de las selecciones: la fila de tarjeta de un jugador lleva el nombre de su modelo y por qué fue ese; las
    demás filas de jugador, y la tarjeta que quedó con la fórmula anterior, el texto de siempre."""
    from analysis.selection_football import calculation

    row = dict(card_model="jugador + partido", minutes_basis="titular (alineación oficial)", discipline_played=16)
    full = calculation("player.card.nueve.1", {}, row)
    assert full["calc"] == "tarjeta: jugador + partido"
    assert "acercadas a las de su posición" in full["calc_name"] and "se esperan de su equipo hoy" in full["calc_name"]
    assert full["calc_why"] == "hay cálculo de su equipo para hoy; minutos: titular (alineación oficial)"
    simpler = calculation("player.card.nueve.1", {}, {**row, "card_model": "jugador", "minutes_basis": "estimado: suplente probable"})
    assert simpler["calc"] == "tarjeta: jugador" and "su equipo hoy" not in simpler["calc_name"]
    assert simpler["calc_why"] == ("falta el cálculo de su equipo para hoy: es el siguiente más simple; "
                                   "minutos: estimado: suplente probable, «si entra»")
    unknown = calculation("player.card.nueve.1", {}, {**row, "card_model": "jugador + partido (sin posición)"})
    assert unknown["calc"] == "tarjeta: jugador + partido (sin posición)" and "promedio de todos los jugadores" in unknown["calc_name"]
    assert len({full["calc"], simpler["calc"], unknown["calc"], calculation("player.shots.nueve.2", {}, row)["calc"]}) == 4
    usual = calculation("player.shots.nueve.2", {}, row)
    assert usual == dict(calc="jugador", calc_name="tasa del jugador por 90 minutos × sus minutos esperados hoy",
                         calc_why="minutos: titular (alineación oficial)")
    old = {"minutes_basis": "estimado: historial", "card_model": None}                       # modelo apagado o caído
    assert calculation("player.card.nueve.1", {}, old) == calculation("player.shots.nueve.2", {}, old)
    assert PD.calculation("fouls", row) is None and PD.calculation("card", {}) is None


def test_the_card_selection_row_carries_its_own_calculation():
    from analysis.selection_football import selection_rows
    from tests.test_dossier_scope import football_result

    result = football_result()
    sot = result.value[result.value["market_key"] == "player.sot.nueve.1"].iloc[0].to_dict()
    card = {**sot, "market_key": "player.card.nueve.1", "label": "Nueve recibe tarjeta", "prob": 0.21, "p05": 0.17, "p95": 0.25,
            "fair_market": 0.18, "odd": 4.5, "opinion": "Nueve: tarjeta"}
    result.value = pd.concat([result.value, pd.DataFrame([card])], ignore_index=True)
    result.players = result.players.assign(card_model=["jugador + partido", "jugador"], discipline_played=[16.0, 9.0])
    rows = {r["market_key"]: r for r in selection_rows(result)}
    assert rows["player.card.nueve.1"]["calc"] == "tarjeta: jugador + partido"
    assert rows["player.card.nueve.1"]["calc_why"].endswith("minutos: titular (alineación oficial)")
    assert rows["player.sot.nueve.1"]["calc"] == "jugador" and rows["count.cards_total.3.5.over"]["calc"] == "promedio"
