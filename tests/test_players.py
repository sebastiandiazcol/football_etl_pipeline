import numpy as np
import pandas as pd

from analysis import players as pl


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


def test_per90_and_props():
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
