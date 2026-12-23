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
    raw, prior = 9.0 / PD.config()["fouls"]["substitute"], PD.config()["fouls"]["rate"]["MED"]
    assert abs(r["foul_rate_p90"] - prior) < abs(r["foul_rate_p90"] - raw)


def test_history_minutes_as_substitute_count_more():
    """El que entra comete más por minuto: sus minutos de suplente pesan más al calcular su tasa «de titular»."""
    c = PD.config()
    r = row(PD.build(games(7, n=20, minutes=30, fouls=1.0, starter=0), today(7, starter=False)), 7)
    w, f = 0.5 ** (np.arange(20) / c["half_life"]), c["fouls"]
    expected = (w.sum() + f["prior_strength"] * f["rate"]["MED"]) / (w.sum() * 30 / 90 * f["substitute"] + f["prior_strength"])
    assert r["foul_rate_p90"] == pytest.approx(expected)


def test_fewer_than_fifteen_matches_gives_no_probability():
    result = PD.build(games(7, n=14), today(7))
    r = row(result, 7)
    assert np.isnan(r["p_foul_1"]) and np.isnan(r["p_foul_2"]) and np.isnan(r["p_card"]) and np.isnan(r["p_fouled_1"])
    assert np.isfinite(r["foul_rate_p90"]) and "mínimo 15" in r["model"]
    assert result.pmf(7, "fouls") is None and result.prob_at_least(7, "fouls", 1) is None
    assert np.isfinite(row(PD.build(games(7, n=14), today(7), settings={"min_matches": 5}), 7)["p_foul_1"])


def test_substitute_plays_less_and_fouls_more_per_minute():
    history = pd.concat([games(7, n=10), games(7, n=10, minutes=25, starter=0, match_id=np.arange(10) + 500, rank_recent=np.arange(10) + 10)])
    start, bench = (row(PD.build(history, today(7, starter=s)), 7) for s in (True, False))
    assert bench["expected_minutes"] < 35.0 < 80.0 < start["expected_minutes"]
    assert bench["p_foul_1"] < start["p_foul_1"] and bench["role"] == "suplente"
    per_minute = lambda r: r["fouls_mean"] / r["expected_minutes"]  # noqa: E731
    assert per_minute(bench) == pytest.approx(per_minute(start) * PD.config()["fouls"]["substitute"])


def test_without_lineup_mixes_starter_and_substitute():
    history = pd.concat([games(7, n=10), games(7, n=10, minutes=25, starter=0, match_id=np.arange(10) + 500, rank_recent=np.arange(10) + 10)])
    start, bench, unknown = (row(PD.build(history, today(7, starter=s)), 7) for s in (True, False, None))
    assert bench["p_foul_1"] < unknown["p_foul_1"] < start["p_foul_1"]
    assert unknown["role"] == "sin alineación" and "sin alineación" in unknown["model"]
    assert row(PD.build(history, None), 7)["p_foul_1"] == pytest.approx(unknown["p_foul_1"])     # sin tabla de hoy: todos los de la muestra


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
    assert result.pmf(7, "card") == pytest.approx([1.0 - r["p_card"], r["p_card"]])
    assert result.pmf(99, "fouls") is None


def test_each_team_uses_its_own_context_and_rows():
    history = pd.concat([games(7, fouls=1.0), games(70, fouls=1.0, team=RIVAL)])
    who = pd.concat([today(7), today(70, team=RIVAL)])
    ctx = {TEAM: {"fouls_today": 14.0, "fouls_usual": 12.0}, RIVAL: {"fouls_today": 10.0, "fouls_usual": 12.0}}
    t = PD.build(history, who, ctx).table.set_index("player_id")
    assert t.loc[7, "foul_rate_p90"] > t.loc[70, "foul_rate_p90"] and t.loc[70, "team_id"] == RIVAL


def test_rank_comes_from_dates_when_missing():
    """Sin `rank_recent`, el partido más reciente del equipo (por fecha) es el 0, como en producción."""
    h = games(7, n=16, fouls=[4.0] * 4 + [0.0] * 12).drop(columns="rank_recent")
    h["match_date"] = pd.Timestamp("2026-10-01") - pd.to_timedelta(np.arange(16) * 7, unit="D")       # los 4 con faltas son los últimos
    recent = row(PD.build(h, today(7)), 7)["foul_rate_p90"]
    h["match_date"] = pd.Timestamp("2026-10-01") + pd.to_timedelta(np.arange(16) * 7, unit="D")       # ahora son los más viejos
    assert recent > row(PD.build(h, today(7)), 7)["foul_rate_p90"]


def test_config_has_every_parameter():
    c = PD.config()
    assert c["min_matches"] == 15 and c["minutes_prior"] > 0
    for stat in PD.STATS:
        assert set(c[stat]["rate"]) == {"POR", "DEF", "MED", "DEL", "other"} and c[stat]["substitute"] > 1 and c[stat]["prior_strength"] > 0
    for role in ("starter", "substitute"):
        assert all(len(v) == 10 and min(v) > 0 and max(v) <= 90 for v in c["minutes"][role].values())
    assert set(c["card"]["base"]) == set(c["card"]["rate"])
