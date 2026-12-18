"""Configuración por deporte (config/sports/<sport>.toml)."""
import pytest


def test_nba_config_values():
    from sports.config import load_sport

    c = load_sport("nba")
    assert (c.sport_id, c.competition_ids, c.regulation_periods, c.period_minutes, c.ot_minutes) == (2, (103,), 4, 12.0, 5.0)
    assert c.stats_filters == {"full": None, "q1": 16, "q2": 17, "q3": 18, "q4": 19}
    assert c.stage_types == {1: "pretemporada", 2: "regular"} and c.model_types == ("regular", "play_in", "playoffs")
    assert c.timezone == "America/Bogota" and c.seasons_back == 2 and c.kambi_path == "basketball/nba"


def test_nhl_config_values():
    from sports.config import load_sport

    c = load_sport("nhl")
    assert (c.sport_id, c.competition_ids, c.regulation_periods, c.period_minutes, c.ot_minutes) == (4, (366,), 3, 20.0, 5.0)
    assert c.stats_filters == {"full": None} and c.kambi_path == "ice_hockey/nhl"


def test_unknown_sport_raises():
    from sports.config import load_sport

    with pytest.raises(ValueError):
        load_sport("cricket")
