import numpy as np
import pytest
import pandas as pd

from analysis import players as pl


@pytest.fixture
def few_apps(monkeypatch):
    """Estas pruebas miran la fórmula (tasa → probabilidad) con muestras cortas; el mínimo de 15 partidos para publicar
    se prueba en test_fase1_props."""
    monkeypatch.setattr(pl, "MIN_APPS_FOR_PROPS", 2)


def _df():
    dates = pd.to_datetime(["2026-11-01", "2026-11-08", "2026-11-15"])
    rows = []
    for i, d in enumerate(dates):
        rows.append(
            dict(
                player_id=1, player_name="Vini", team_id=131, team_name="RM", match_id=i, match_date=d,
                minutes_played=90, is_starter=1, goals=1, assists=0, total_shots=4, shots_on_target=2, xg=0.5,
                key_passes=1, fouls_committed=1, yellow_cards=0, red_cards=0, position_name="Delantero", rating=8.0,
            )
        )
        rows.append(
            dict(
                player_id=2, player_name="Sub", team_id=131, team_name="RM", match_id=i, match_date=d,
                minutes_played=0 if i > 0 else 10, is_starter=0, goals=0, assists=0, total_shots=0, shots_on_target=0,
                xg=0.0, key_passes=0, fouls_committed=0, yellow_cards=0, red_cards=0, position_name=None, rating=None,
            )
        )
    return pd.DataFrame(rows)


def test_per90_and_props(few_apps):
    out = pl.player_rates(_df()).set_index("player_name")
    v = out.loc["Vini"]
    assert abs(v.shots_on_target_p90 - 2.0) < 1e-9 and v.position == "DEL" and v.apps == 3
    assert abs(v.p_sot_1 - (1 - np.exp(-2.0))) < 1e-9 and abs(v.expected_minutes - 90) < 1e-9


def test_zero_minutes_and_recent_absent():
    out = pl.player_rates(_df()).set_index("player_name")
    s = out.loc["Sub"]
    assert s.recent_absent and s.position == "—"
    assert np.isnan(s.shots_on_target_p90) or s.shots_on_target_p90 == 0.0
    assert not np.isinf(out.filter(like="_p90").fillna(0).to_numpy()).any()


def test_unavailable_sorted_last():
    out = pl.player_rates(_df(), unavailable_ids={1})
    assert out.iloc[-1].player_name == "Vini" and out.iloc[-1].available is np.False_


def test_player_market_rows_thresholds_and_tiers():
    import numpy as np
    import pandas as pd

    from analysis.players import player_market_rows

    players = pd.DataFrame({
        "player_name": ["Iñaki Pérez", "Bajo Lesionado", "Sin Datos"],
        "team_name": ["A", "A", "B"],
        "apps": [9, 9, 1],
        "available": [True, False, True],
        "p_sot_1": [0.6, 0.6, np.nan], "p_sot_2": [0.2, 0.2, np.nan], "p_goal": [0.3, 0.3, np.nan],
        "p_foul_1": [0.7, 0.7, np.nan], "p_foul_2": [0.3, 0.3, np.nan], "p_card": [0.15, 0.15, np.nan],
    })
    rows = player_market_rows(players)
    assert set(rows["market_key"]) == {
        "player.sot.inaki perez.1", "player.sot.inaki perez.2", "player.goal.inaki perez.1",
        "player.fouls.inaki perez.1", "player.fouls.inaki perez.2", "player.card.inaki perez.1",
    }
    r = rows.set_index("market_key")
    assert r.loc["player.sot.inaki perez.2", "prob"] == 0.2
    assert (rows["family"] == "jugadores").all() and (rows["period"] == "FT").all()
    assert (rows["tier"] == "Media").all() and (~rows["ranked"]).all() and (rows["variant"] == "mezcla").all()
    assert rows["label"].str.contains("Iñaki Pérez").all()
    few = players.assign(apps=[3, 3, 1])
    assert (player_market_rows(few)["tier"] == "Baja").all()
    assert player_market_rows(pd.DataFrame()).empty


def test_player_market_rows_nan_apps_and_fair_odd_cap():
    import numpy as np
    import pandas as pd

    from analysis.confidence import fair_odd
    from analysis.players import player_market_rows

    players = pd.DataFrame({"player_name": ["Ana"], "apps": [np.nan], "available": [True],
                            "p_sot_1": [0.004], "p_sot_2": [np.nan], "p_goal": [np.nan],
                            "p_foul_1": [np.nan], "p_foul_2": [np.nan], "p_card": [np.nan]})
    rows = player_market_rows(players)
    assert list(rows["tier"]) == ["Baja"]
    assert rows["fair_odd"].iloc[0] == fair_odd(0.004) == 100.0


# ----------------------------------------------------------------------------- bloque C: gol, minutos, rival, tarjetas
def _rows(pid, name, team, n, minutes, starter, position="Delantero", **stats):
    base = dict(total_shots=0, shots_on_target=0, goals=0, xg=0.0, key_passes=0, fouls_committed=0, yellow_cards=0,
                red_cards=0, rating=7.0)
    base.update(stats)
    return [dict(match_id=100 + i, match_date=pd.Timestamp("2026-01-01") + pd.Timedelta(days=7 * i), player_id=pid,
                 player_name=name, team_id=team, team_name=f"T{team}", minutes_played=minutes, is_starter=starter,
                 position_name=position, **base) for i in range(n)]


def test_goal_probability_blends_xg_and_never_zero(few_apps):
    df = pd.DataFrame(_rows(1, "Sin Gol", 1, 10, 90, 1, position="Mediocampista", xg=0.5)      # 0 goles, 0.50 xG/90
                      + _rows(2, "Defensa", 1, 10, 90, 1, position="Defensa"))                 # 0 goles, 0 xG
    out = pl.player_rates(df).set_index("player_name")
    r = out.loc["Sin Gol"]
    assert r["goals_p90"] == 0 and abs(r["xg_p90"] - 0.5) < 1e-9
    # mezcla 0.25 con 900 min, encogida hacia 0.10 con 270 min de peso
    rate = (0.25 * 900 + 0.10 * 270) / 1170
    assert abs(r["goal_rate_p90"] - rate) < 1e-9 and abs(r["p_goal"] - (1 - np.exp(-rate))) < 1e-9
    assert r["p_goal_lo"] < r["p_goal"] < r["p_goal_hi"]
    assert 0 < out.loc["Defensa", "p_goal"] < 0.03        # suelo por posición, no 0.0%


def test_goal_rate_without_xg_uses_goals_only():
    df = pd.DataFrame(_rows(1, "Nueve", 1, 10, 90, 1, goals=1))
    r = pl.player_rates(df).iloc[0]
    assert abs(r["goal_rate_p90"] - (1.0 * 900 + 0.30 * 270) / 1170) < 1e-9


def test_expected_minutes_follow_probable_lineup():
    sub_rows = _rows(1, "Suplente Habitual", 1, 10, 12, 0)                       # entra 12 minutos
    starter_rows = _rows(2, "Titular Fijo", 1, 10, 88, 1)
    other = _rows(3, "Otro Equipo", 2, 10, 50, 1)
    df = pd.DataFrame(sub_rows + starter_rows + other)
    plain = pl.player_rates(df).set_index("player_name")
    assert abs(plain.loc["Suplente Habitual", "expected_minutes"] - 12) < 1e-9 and plain.loc["Otro Equipo", "minutes_basis"] == "estimado: historial"
    # el suplente habitual sale de titular: ya no 12 minutos sino minutos de titular
    out = pl.player_rates(df, probable_ids={1}).set_index("player_name")
    assert out.loc["Suplente Habitual", "expected_minutes"] == pl.STARTER_DEFAULT_MINUTES
    assert out.loc["Suplente Habitual", "minutes_basis"] == "estimado: titular probable"
    # el titular fijo que no figura en la alineación probable pasa a minutos de suplente
    assert out.loc["Titular Fijo", "minutes_basis"] == "estimado: suplente probable"
    assert out.loc["Titular Fijo", "expected_minutes"] == pl.SUB_DEFAULT_MINUTES
    # el otro equipo no tiene alineación: sigue con su historial
    assert out.loc["Otro Equipo", "minutes_basis"] == "estimado: historial" and abs(out.loc["Otro Equipo", "expected_minutes"] - 50) < 1e-9


def test_rival_factor_scales_rates_and_is_clipped(few_apps):
    df = pd.DataFrame(_rows(1, "Nueve", 1, 10, 90, 1, goals=1, shots_on_target=2, fouls_committed=1))
    base = pl.player_rates(df).iloc[0]
    adj = pl.player_rates(df, team_factors={1: {"goals": 1.2, "sot": 0.8, "fouls": 5.0}}).iloc[0]
    lam = base["goal_rate_p90"]
    assert abs(adj["p_goal"] - (1 - np.exp(-lam * 1.2))) < 1e-9 and adj["p_goal"] > base["p_goal"]
    assert adj["p_sot_1"] < base["p_sot_1"] and adj["rival_factor_fouls"] == pl.FACTOR_CLIP[1]
    sample = pd.DataFrame({"goals_for": [1, 1, 2], "shots_on_target_for": [4, 4, 4], "fouls_for": [10, 10, 10]})
    f = pl.team_factors_from_model(1, sample, lam_goals=1.6, count_means={"sot": 3.0, "fouls": None})
    assert abs(f["goals"] - 1.2) < 1e-9 and abs(f["sot"] - 0.75) < 1e-9 and f["fouls"] == 1.0 and f["cards"] == 1.0


def test_card_probability_counts_red_and_market_rows_have_interval(few_apps):
    df = pd.DataFrame(_rows(1, "Roja Directa", 1, 10, 90, 1, red_cards=1) + _rows(2, "Limpio", 1, 10, 90, 1))
    out = pl.player_rates(df).set_index("player_name")
    assert out.loc["Roja Directa", "yellow_cards_p90"] == 0 and abs(out.loc["Roja Directa", "carded_p90"] - 1.0) < 1e-9
    # B1.3: encogido hacia la posición; el que nunca vio tarjeta ya no queda en 0 %, pero sigue muy por debajo
    assert out.loc["Roja Directa", "p_card"] > 0.5 and 0 < out.loc["Limpio", "p_card"] < out.loc["Roja Directa", "p_card"]
    rows = pl.player_market_rows(out.reset_index()).set_index("market_key")
    r = rows.loc["player.card.roja directa.1"]
    assert r["p05"] < r["prob"] < r["p95"]


def test_card_points_red_counts_double():
    from analysis import models as M
    from analysis import tracking as T

    df = pd.DataFrame({"yellow_cards_for": [2, 1, np.nan], "red_cards_for": [1, 0, 0], "yellow_cards_against": [3, 0, 1],
                       "red_cards_against": [0, 0, 0], "yellow_cards_ht_for": [1, 0, 0]})
    out = M.add_card_points(df)
    assert list(out["card_points_for"][:2]) == [4, 1] and np.isnan(out["card_points_for"][2])
    assert list(out["card_points_against"]) == [3, 0, 1] and list(out["card_points_ht_for"]) == [1, 0, 0]
    assert "card_points_for" not in df.columns and M.add_card_points(out) is out
    assert M.COUNT_FAMILIES["cards"] == ("card_points_for", "card_points_against")
    # liquidación: 2 amarillas + 1 roja del local y 3 amarillas del visitante = 7 puntos, aunque la fila no traiga la columna
    row = pd.Series({"yellow_cards_for": 2, "red_cards_for": 1, "yellow_cards_against": 3, "red_cards_against": 0, "stats_missing": 0})
    assert T.outcome("count.cards_total.6.5.over", row) == 1 and T.outcome("count.cards_total.7.5.over", row) == 0
    assert T.outcome("count.cards_home.3.5.over", row) == 1


def test_player_factor_matches_team_model_weights():
    """B1.2: el factor del jugador es el mismo que aplica el modelo del equipo: esperado hoy / su media PONDERADA
    (mismos pesos del modelo de conteos), no / la media simple con amistosos y atípicos."""
    from analysis.models import count_markets

    rows = 10
    home = pd.DataFrame({"shots_on_target_for": [6] * 5 + [2] * 5, "shots_on_target_against": [4] * rows,
                         "fouls_for": [10] * rows, "fouls_against": [10] * rows})
    away = pd.DataFrame({"shots_on_target_for": [3] * rows, "shots_on_target_against": [6] * rows,
                         "fouls_for": [12] * rows, "fouls_against": [12] * rows})
    wh = np.array([1.0] * 5 + [0.1] * 5)                  # los 5 primeros pesan (recientes / liga)
    out = count_markets(home, away, wh, np.ones(rows))
    sot = out["sot"]["home"]
    assert abs(sot["for_mean"] - (6 * 5 + 2 * 0.5) / 5.5) < 1e-9
    f = pl.team_factors_from_model(1, home, 1.5, {"sot": sot["mean"]}, own_means={"sot": sot["for_mean"]})
    assert abs(f["sot"] - sot["mean"] / sot["for_mean"]) < 1e-9
    simple = pl.team_factors_from_model(1, home, 1.5, {"sot": sot["mean"]})
    assert abs(f["sot"] - simple["sot"]) > 0.1                     # antes salía distinto


def test_zero_count_props_shrunk_toward_position(few_apps):
    """B1.3: 0 tiros a puerta / faltas / tarjetas en pocos minutos no da 0 %: se encoge hacia su posición."""
    df = pd.DataFrame(_rows(1, "Cero", 1, 3, 90, 1, position="Delantero")
                      + _rows(2, "Nueve", 1, 10, 90, 1, position="Delantero", shots_on_target=2, fouls_committed=1,
                              yellow_cards=0)
                      + _rows(3, "Diez", 2, 10, 90, 1, position="Delantero", shots_on_target=1, fouls_committed=2,
                              yellow_cards=1))
    out = pl.player_rates(df).set_index("player_name")
    r = out.loc["Cero"]
    assert r["shots_on_target_p90"] == 0                         # la tasa observada sigue a la vista
    pos_foul = (0 + 1 * 10 + 2 * 10) / 23                        # todos los delanteros de la muestra
    rate = (0 * 270 + pos_foul * pl.COUNT_PRIOR_MINUTES) / (270 + pl.COUNT_PRIOR_MINUTES)
    assert r["foul_rate_p90"] == pytest.approx(rate)
    assert r["p_sot_1"] > 0.2 and r["p_foul_1"] > 0.2 and r["p_card"] > 0.02
    # con mucha muestra casi no cambia
    assert out.loc["Nueve", "foul_rate_p90"] == pytest.approx((1 * 900 + pos_foul * pl.COUNT_PRIOR_MINUTES) /
                                                              (900 + pl.COUNT_PRIOR_MINUTES))


def test_unavailable_get_zero_minutes_and_no_props_official_lineup_marked():
    """B1.4/B1.5: baja o no convocado = 0 minutos y sin props; con alineación oficial los minutos dicen «oficial»."""
    df = pd.DataFrame(_rows(1, "Sancionado", 1, 10, 90, 1, shots_on_target=2)
                      + _rows(2, "Titular", 1, 10, 90, 1, shots_on_target=1)
                      + _rows(3, "Duda", 1, 10, 80, 1))
    out = pl.player_rates(df, unavailable_ids={1}, probable_ids={2, 3}, doubtful_ids={3},
                          lineup_by_team={1: "oficial"}).set_index("player_name")
    r = out.loc["Sancionado"]
    assert r["expected_minutes"] == 0 and r["minutes_basis"] == "no disponible" and np.isnan(r["p_sot_1"])
    assert out.loc["Titular", "minutes_basis"] == "titular (alineación oficial)"
    assert bool(out.loc["Duda", "doubtful"]) and not bool(out.loc["Titular", "doubtful"])
    assert pl.player_market_rows(pl.player_rates(df, unavailable_ids={1})).market_key.str.contains("sancionado").sum() == 0


def test_unknown_stat_is_left_out_of_the_rate_instead_of_counting_as_zero(few_apps):
    df = _df()
    df.loc[(df.player_id == 1) & (df.match_id == 2), ["shots_on_target", "goals"]] = np.nan      # excluido por control
    v = pl.player_rates(df).set_index("player_name").loc["Vini"]
    assert abs(v.shots_on_target_p90 - 2.0) < 1e-9 and abs(v.goals_p90 - 1.0) < 1e-9
    assert abs(v.total_shots_p90 - 4.0) < 1e-9 and v.minutes == 270      # lo demás del partido sí cuenta


def test_unknown_minutes_do_not_change_expected_minutes_or_rates(few_apps):
    df = _df()
    df.loc[(df.player_id == 1) & (df.match_id > 0), "minutes_played"] = np.nan                   # los dos recientes
    v = pl.player_rates(df).set_index("player_name").loc["Vini"]
    assert abs(v.expected_minutes - 90) < 1e-9 and abs(v.shots_on_target_p90 - 2.0) < 1e-9
    assert not v.recent_absent                                           # fue titular: no está ausente
