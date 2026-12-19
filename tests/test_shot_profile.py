"""B2 paso 1 (informativo, no entra al modelo): xG sin penaltis, xG por remate y xG por mitad desde el mapa de tiros."""
import json
from pathlib import Path

import pandas as pd
import pytest

from analysis import shot_profile as SP

FIX = Path(__file__).parent / "fixtures"


def _raw(events):
    return {"general": {"game": {"chartEvents": {"events": events}}}}


def _ev(team, xg, sub=4, status=6):
    return {"competitorNum": team, "xg": xg, "subType": sub, "status": status}


def test_match_stats_excludes_penalties_and_own_goals_and_splits_halves():
    raw = _raw([_ev(1, "0.10"), _ev(1, "0.79", sub=9), _ev(1, "0.30", status=8), _ev(1, "-", sub=10),
                _ev(2, "0.20"), _ev(2, "0.05", status=8)])
    home = SP.match_stats(raw, is_home=True)
    assert home["npxg_for"] == pytest.approx(0.40) and home["np_shots_for"] == 2
    assert home["npxg_against"] == pytest.approx(0.25) and home["np_shots_against"] == 2
    assert home["xg_ht_for"] == pytest.approx(0.89) and home["xg_2h_for"] == pytest.approx(0.30)
    assert home["penalties_for"] == 1
    away = SP.match_stats(raw, is_home=False)
    assert away["npxg_for"] == pytest.approx(0.25) and away["npxg_against"] == pytest.approx(0.40)


def test_no_shot_map_is_null_not_zero():
    assert SP.match_stats(_raw([]), is_home=True) is None
    assert SP.match_stats({"general": {"game": {}}}, is_home=True) is None


def test_real_fixture_format():
    raw = json.loads((FIX / "game_4750685_general.json").read_text(encoding="utf-8"))
    st = SP.match_stats(raw, is_home=False)
    assert st is not None and st["np_shots_for"] > 0 and st["npxg_for"] > 0


def test_profile_table_last5_last10_venue_with_n():
    rows = []
    for i in range(10):
        rows.append(dict(match_id=i, match_date=f"2026-10-{i + 1:02d}", is_home=int(i % 2 == 0), npxg_for=1.0 + i / 10,
                         npxg_against=0.5, np_shots_for=10, np_shots_against=8, xg_ht_for=0.5, xg_ht_against=0.2,
                         xg_2h_for=0.6, xg_2h_against=0.3, total_shots_for=12, shots_inside_box_for=6,
                         total_shots_against=8, shots_inside_box_against=2, big_chances_for=2, big_chances_against=None))
    df = pd.DataFrame(rows)
    df.loc[3, "npxg_for"] = None                       # partido sin mapa de tiros: fuera de la media, no cero
    cells = SP.profile_cells(df, venue_is_home=True)
    assert cells["xG sin penaltis a favor"]["últimos 5"] == "1.70 (n=5)"
    assert cells["xG sin penaltis a favor"]["últimos 10"].endswith("(n=9)")
    assert cells["xG sin penaltis a favor"]["en su sede"].endswith("(n=5)")
    assert cells["% remates en el área a favor"]["últimos 10"] == "50 % (n=10)"
    assert cells["Ocasiones claras en contra"]["últimos 10"] == "sin dato"
    assert cells["xG por remate (sin penaltis) a favor"]["últimos 5"] == "0.17 (n=5)"


def _goal(team_id, minute, added=0, sub=1):
    return {"eventType": {"id": 1, "subTypeId": sub}, "competitorId": team_id, "gameTime": float(minute),
            "addedTime": added}


def _game_raw(events, shots, hs, as_):
    return {"general": {"game": {"homeCompetitor": {"id": 1, "score": hs}, "awayCompetitor": {"id": 2, "score": as_},
                                 "events": events, "chartEvents": {"events": shots}}}}


def _shot(team, minute, xg, outcome=1, status=6):
    return {"competitorNum": team, "time": f"{minute}'", "xg": xg, "subType": 4, "status": status,
            "outcome": {"id": outcome}}


def test_state_stats_minutes_goals_and_shots_by_score():
    # Local marca al 30' (remate a puerta que es gol), visitante empata al 60'. Remates antes y después.
    raw = _game_raw([_goal(1, 30), _goal(2, 60)],
                    [_shot(1, 10, "0.1"), _shot(1, 30, "0.4", outcome=0), _shot(2, 40, "0.2", outcome=2, status=6),
                     _shot(2, 60, "0.3", outcome=0, status=8), _shot(1, 80, "0.5", outcome=2, status=8)], 1, 1)
    st = SP.state_stats(raw, is_home=True)
    assert st["empatando"]["minutes"] == 30 + 30 and st["ganando"]["minutes"] == 30 and st["perdiendo"]["minutes"] == 0
    assert st["empatando"]["goals_for"] == 1 and st["ganando"]["goals_against"] == 1   # estado antes de cada gol
    assert st["empatando"]["shots_for"] == 3 and st["empatando"]["sot_for"] == 2
    assert st["empatando"]["xg_for"] == pytest.approx(1.0)
    assert st["ganando"]["shots_against"] == 2 and st["ganando"]["sot_against"] == 2
    away = SP.state_stats(raw, is_home=False)
    assert away["perdiendo"]["minutes"] == 30 and away["perdiendo"]["goals_for"] == 1


def test_state_stats_null_when_goals_do_not_match_score():
    raw = _game_raw([_goal(1, 30)], [_shot(1, 30, "0.4", outcome=0)], 2, 0)
    assert SP.state_stats(raw, is_home=True) is None
    assert SP.state_stats(_game_raw([], [], 0, 0), is_home=True) is None   # sin mapa de tiros


def test_state_table_rates_per_90_with_minutes_and_n():
    one = SP.state_stats(_game_raw([_goal(1, 30), _goal(2, 60)],
                                   [_shot(1, 10, "0.1"), _shot(1, 30, "0.4", outcome=0)], 1, 1), is_home=True)
    rows = SP.state_rows([one, one, None])
    emp = next(r for r in rows if r["Estado"] == "Empatando")
    assert emp["Minutos (n)"] == "120 (n=2)"
    assert emp["Goles a favor /90"] == "1.50" and emp["Remates a favor /90"] == "3.00"
    per = next(r for r in rows if r["Estado"] == "Perdiendo")
    assert per["Minutos (n)"] == "0 (n=2)" and per["Goles a favor /90"] == "sin dato"


def test_state_minutes_with_added_time_goal():
    raw = _game_raw([_goal(1, 45, added=2)], [_shot(1, "45+2", "0.4", outcome=0)], 1, 0)
    st = SP.state_stats(raw, is_home=True)
    assert st["empatando"]["minutes"] == 45 and st["ganando"]["minutes"] == 45


def test_half_and_discipline_cells():
    rows = []
    for i in range(10):
        rows.append(dict(match_date=f"2026-10-{i + 1:02d}", is_home=int(i < 5), goals_ht_for=i % 2, goals_2h_for=1,
                         goals_ht_against=0, goals_2h_against=0, corners_ht_for=2, corners_2h_for=3,
                         corners_ht_against=None, corners_2h_against=1, fouls_for=10, fouls_against=12,
                         yellow_cards_for=2, yellow_cards_against=1, red_cards_for=0, red_cards_against=0))
    cells = SP.profile_cells(pd.DataFrame(rows), venue_is_home=False, metrics=SP.HALF_METRICS)
    assert cells["Goles 1T a favor"]["últimos 10"] == "0.50 (n=10)"
    assert cells["Córners 2T a favor"]["en su sede"] == "3.0 (n=5)"
    assert cells["Córners 1T en contra"]["últimos 5"] == "sin dato"
    assert cells["Faltas cometidas"]["últimos 10"] == "10.0 (n=10)" and cells["Faltas recibidas"]["últimos 10"] == "12.0 (n=10)"
    assert cells["Amarillas del equipo"]["últimos 5"] == "2.00 (n=5)"
    assert "Remates 1T a favor" in cells and "Tiros a puerta 2T en contra" in cells
