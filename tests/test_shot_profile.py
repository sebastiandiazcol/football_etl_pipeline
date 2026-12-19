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
