import pytest
from sqlalchemy import text

from analysis import referee as rf


def _seed(cards_by_match):
    """Un árbitro, partidos con (amarillas local, amarillas visita, faltas local, faltas visita)."""
    from db.database import engine_gold

    with engine_gold.begin() as cn:
        cn.execute(text("INSERT INTO dim_referee (referee_id, referee_name) VALUES (7, 'Árbitro Uno')"))
        cn.execute(text("INSERT INTO dim_competition (competition_id, competition_name, tier) VALUES (5, 'España, LaLiga', 1)"))
        for i, (yh, ya, fh, fa) in enumerate(cards_by_match):
            for team, opp, home, yf, yag, ff, fag in ((1, 2, 1, yh, ya, fh, fa), (2, 1, 0, ya, yh, fa, fh)):
                cn.execute(text(
                    "INSERT INTO fact_team_match (match_id, team_id, opponent_id, competition_id, referee_id, is_home, "
                    "yellow_cards_for, yellow_cards_against, red_cards_for, red_cards_against, fouls_for, fouls_against, stats_missing) "
                    "VALUES (:m, :t, :o, 5, 7, :h, :yf, :ya, 0, 0, :ff, :fa, 0)"),
                    {"m": 100 + i, "t": team, "o": opp, "h": home, "yf": yf, "ya": yag, "ff": ff, "fa": fag})


def test_referee_factor_no_history_is_one():
    ref = dict(rf.REF_DEFAULTS)
    out = rf.referee_factors(None, ref)
    assert out["cards"] == out["fouls"] == out["reds"] == 1.0 and out["source"] == "sin datos" and out["n"] == 0


def test_referee_factor_shrinks_and_clips():
    ref = {"cards_pg": 4.2, "fouls_pg": 24.0, "reds_pg": 0.17}
    prof = {"name": "X", "matches": 12, "cards_pg": 5.0, "fouls_pg": 24.0, "reds_pg": 0.17}
    out = rf.referee_factors(prof, ref)
    assert out["cards"] == pytest.approx((12 * 5 + 8 * 4.2) / 20 / 4.2)
    assert out["source"] == "historial" and out["n"] == 12
    big = rf.referee_factors({**prof, "matches": 200, "cards_pg": 8.0}, ref)
    assert big["cards"] == 1.35


def test_manual_referee_takes_priority():
    ref = {"cards_pg": 4.2, "fouls_pg": 24.0, "reds_pg": 0.17}
    out = rf.referee_factors(None, ref, manual_cards_pg=6.0)
    assert out["source"] == "manual" and out["n"] == 20
    assert out["cards"] == pytest.approx((20 * 6.0 + 8 * 4.2) / 28 / 4.2)
    assert out["fouls"] == 1.0 and out["reds"] == 1.0
    prof = {"name": "X", "matches": 100, "cards_pg": 3.0, "fouls_pg": 24.0, "reds_pg": 0.17}
    both = rf.referee_factors(prof, ref, manual_cards_pg=6.0)
    assert both["source"] == "manual" and both["cards"] > 1.0


def test_referee_profile_sums_both_teams(fresh_dbs):
    _seed([(2, 3, 10, 12), (1, 1, 11, 9)])
    p = rf.referee_profile("Árbitro Uno")
    assert p["matches"] == 2
    assert p["cards_pg"] == pytest.approx((5 + 2) / 2)
    assert p["fouls_pg"] == pytest.approx((22 + 20) / 2)
    assert rf.referee_profile("Nadie") is None and rf.referee_profile(None) is None


def test_reference_means_global_step(fresh_dbs):
    from db.database import engine_gold

    _seed([(2, 3, 10, 12), (1, 1, 11, 9), (3, 3, 10, 10)])
    with engine_gold.begin() as cn:
        cn.execute(text("INSERT INTO dim_competition (competition_id, competition_name, tier) VALUES (6, 'Chile, Primera División', 1)"))
        cn.execute(text("UPDATE fact_team_match SET competition_id = 6 WHERE match_id = 100"))
    r = rf.reference_means("Chile, Primera División", min_matches=3)  # 1 partido propio < 3, global = 3
    assert r["source"] == "base global" and r["cards_pg"] == pytest.approx((5 + 2 + 6) / 3)


def test_reference_means(fresh_dbs):
    _seed([(2, 3, 10, 12)])
    r = rf.reference_means("España, LaLiga", min_matches=1)
    assert r["cards_pg"] == pytest.approx(5.0) and r["source"] == "base propia"
    d = rf.reference_means("España, LaLiga", min_matches=40)
    assert d["cards_pg"] == rf.REF_DEFAULTS["cards_pg"] and d["source"] == "por defecto"
