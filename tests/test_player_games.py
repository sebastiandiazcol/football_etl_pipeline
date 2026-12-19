"""B2 paso 3 (informativo, no entra al modelo): últimos 10 partidos de titulares o jugadores con cuota."""
import pandas as pd

from analysis import player_games as PG


def _raw(n=12):
    rows = []
    for i in range(n):
        rows.append(dict(player_id=7, player_name="Lucas Da Cunha", team_id=1, match_id=100 + i,
                         match_date=pd.Timestamp(f"2026-10-{i + 1:02d}"), opponent_name=f"Rival {i}", is_home=i % 2,
                         is_starter=1, minutes_played=90 if i != 5 else 0, total_shots=2, shots_on_target=i % 3,
                         xg=0.1, fouls_committed=1, fouls_received=None, yellow_cards=0, red_cards=0))
    return pd.DataFrame(rows)


def test_last_10_games_with_minutes_and_null_kept():
    games = PG.player_games(_raw(), {7}, flanks={(110, 7): "Delantero Izquierdo"})
    g = games[7]
    assert len(g) == 10 and g[0]["Fecha"] == "2026-10-12"            # más reciente primero, solo con minutos
    assert all(r["Min"] > 0 for r in g)
    assert g[0]["Sede"] == "local" and g[1]["Sede"] == "visitante"
    assert next(r for r in g if r["Fecha"] == "2026-10-11")["Banda"] == "Delantero Izquierdo"
    assert g[0]["Banda"] == "sin dato" and g[0]["Faltas rec."] == "sin dato"      # nulo, nunca 0
    assert g[0]["Titular"] == "sí"


def test_hits_text_from_observed():
    obs = {"player.sot.lucas da cunha.1": dict(obs_total=0.6, n_total=10, obs_venue=0.5, n_venue=4),
           "player.fouls.lucas da cunha.2": dict(obs_total=0.3, n_total=10, obs_venue=None, n_venue=0)}
    txt = PG.hits_text("Lucas Da Cunha", obs)
    assert "1+ tiros a puerta: 6/10 (en su sede 2/4)" in txt and "2+ faltas: 3/10" in txt


def test_selected_players_starters_or_with_odds():
    players = pd.DataFrame([dict(player_id=1, player_name="A", probable_starter=True),
                            dict(player_id=2, player_name="B b", probable_starter=False),
                            dict(player_id=3, player_name="C", probable_starter=False)])
    keys = ["player.sot.b b.1", "ft.1x2.1"]
    assert PG.selected_ids(players, keys) == {1, 2}
