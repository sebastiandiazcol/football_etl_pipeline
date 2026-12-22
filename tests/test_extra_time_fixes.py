"""19/12 dossier Osasuna–Villarreal: prórroga, minutos esperados, bajas, alias y hora de Bogotá."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd
import pytest


def _game(stages, home=1.0, away=1.0):
    return {"game": {"id": 9, "startTime": "2026-12-15T15:00:00-05:00", "homeCompetitor": {"id": 1, "score": home},
                     "awayCompetitor": {"id": 2, "score": away}, "stages": stages}}


def test_metadata_marks_extra_time_and_90_minute_score():
    from transform.bronze_to_silver import BronzeToSilverETL

    etl = BronzeToSilverETL.__new__(BronzeToSilverETL)
    st = [{"id": 7, "homeCompetitorScore": 0, "awayCompetitorScore": 1},
          {"id": 9, "homeCompetitorScore": 2, "awayCompetitorScore": 2},
          {"id": 10, "homeCompetitorScore": 4, "awayCompetitorScore": 3}]
    meta = etl._parse_match_metadata(_game(st, 4.0, 3.0))
    assert meta["extra_time"] == 1 and (meta["home_score_90"], meta["away_score_90"]) == (2.0, 2.0)
    pens = etl._parse_match_metadata(_game([{"id": 9, "homeCompetitorScore": 1, "awayCompetitorScore": 1},
                                            {"id": 11, "homeCompetitorScore": 4, "awayCompetitorScore": 2}]))
    assert pens["extra_time"] == 1 and pens["home_score_90"] == 1.0
    normal = etl._parse_match_metadata(_game([{"id": 7, "homeCompetitorScore": 0, "awayCompetitorScore": 0}]))
    assert normal["extra_time"] == 0 and normal["home_score_90"] is None


@pytest.mark.parametrize("stages, expected", [
    ([{"id": 7, "homeCompetitorScore": 1, "awayCompetitorScore": 0}], (1.0, 0.0)),
    ([{"id": 7, "homeCompetitorScore": -1, "awayCompetitorScore": -1}], (None, None)),       # −1 = sin marcador
    ([{"id": 7}], (None, None)), ([], (None, None)), (None, (None, None))])
def test_half_time_score_comes_from_its_stage(stages, expected):
    from transform.bronze_to_silver import BronzeToSilverETL

    meta = BronzeToSilverETL.__new__(BronzeToSilverETL)._parse_match_metadata(_game(stages))
    assert (meta["home_score_ht"], meta["away_score_ht"]) == expected


def test_ninety_minute_counts_are_the_two_halves():
    from transform.silver_to_gold import ninety_minute_stats

    stats = {"corners_for": 5, "corners_ht_for": 0, "corners_2h_for": 3, "corners_against": 6, "corners_ht_against": 1,
             "corners_2h_against": 4, "total_shots_for": 22, "total_shots_ht_for": 9, "total_shots_2h_for": 8,
             "fouls_for": 24, "fouls_ht_for": 8, "fouls_2h_for": 10, "possession_for": 55.0}
    missing = {"stats_missing": 0, "stats_missing_ht": 0, "stats_missing_2h": 0}
    out, miss = ninety_minute_stats(stats, missing)
    assert (out["corners_for"], out["corners_against"], out["total_shots_for"], out["fouls_for"]) == (3, 5, 17, 18)
    assert out["possession_for"] == 55.0 and miss["stats_missing"] == 0
    _, miss2 = ninety_minute_stats(stats, dict(missing, stats_missing_2h=1))
    assert miss2["stats_missing"] == 1          # sin las dos mitades no hay 90 minutos: fuera de esas estadísticas


def _players(extra_flags, minutes, shots):
    n = len(minutes)
    return pd.DataFrame({"player_id": [7] * n, "player_name": ["Pape Gueye"] * n, "team_id": [133] * n,
                         "team_name": ["Villarreal"] * n, "match_id": list(range(100, 100 + n)),
                         "match_date": pd.date_range("2026-11-01", periods=n, freq="7D"), "minutes_played": minutes,
                         "is_starter": [1] * n, "shots_on_target": shots, "total_shots": shots, "goals": [0] * n,
                         "xg": [0.1] * n, "fouls_committed": [1] * n, "yellow_cards": [0] * n, "red_cards": [0] * n,
                         "rating": [7.0] * n, "position_name": ["Mediocampista"] * n, "extra_time": extra_flags})


def test_expected_minutes_never_above_90_and_extra_time_out_of_rates():
    from analysis.players import player_rates

    df = _players([0, 0, 0, 1], [90, 90, 90, 120], [1, 1, 1, 6])
    row = player_rates(df, unavailable_ids=set()).iloc[0]
    assert row["expected_minutes"] <= 90.0
    assert row["shots_on_target_p90"] == pytest.approx(1.0)      # el partido con prórroga no entra a la tasa


def test_absence_weight_skips_coaches():
    from analysis.extras import absence_impact

    raw = pd.DataFrame({"team_id": [143, 143, 143], "player_id": [1, 2, 3],
                        "player_name": ["Jagoba Arrasate", "Ante Budimir", "Moi Gómez"],
                        "position_name": ["Dirección", "Delantero", "Mediocampista"],
                        "goals": [0, 2, 1], "xg": [0, 1.5, 0.5], "minutes_played": [0, 90, 90]})
    out = absence_impact(raw, {1, 2}, 143)
    assert out["players"] == ["Ante Budimir"]


def test_absence_display_uses_only_players_the_api_marks():
    from analysis import pipeline

    info = {"home": {"team_id": 143, "_ids": {"missing": [2], "starting": [5]}}, "away": {}}
    assert pipeline.absence_ids(info) == {2}
    assert pipeline.absence_ids(None) == set()



def test_times_in_bogota():
    from analysis import dossier as D
    from analysis.export_md import _times_section

    odds = SimpleNamespace(status="ok", fetched_at=datetime(2026, 12, 19, 17, 20, tzinfo=timezone.utc))
    assert "2026-12-19 12:20 (hora de Bogotá)" in D._fetched_text(odds)
    res = SimpleNamespace(match_info={}, odds=odds, generated_at=datetime(2026, 12, 19, 17, 27, tzinfo=timezone.utc),
                          home=SimpleNamespace(name="Osasuna"), away=SimpleNamespace(name="Villarreal CF"))
    D_match = D._match_section
    try:
        D._match_section = lambda r: ""
        text = _times_section(res)
    finally:
        D._match_section = D_match
    assert "**Generado:** 2026-12-19 12:27 (hora de Bogotá)" in text
