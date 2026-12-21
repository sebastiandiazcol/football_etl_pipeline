"""Fase 1, error 2: lo que la API no da es nulo («sin dato»), nunca 0."""
import json

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text


def _load(fixture_json, general="game_4750685_general.json", drop=(), halves=True):
    """Procesa el partido quitando de la respuesta las estadísticas de `drop` y, si se pide, las mitades enteras."""
    from db.database import SessionGold, SessionSilver, engine_gold
    from transform.bronze_to_silver import BronzeToSilverETL
    from transform.silver_to_gold import SilverToGoldETL

    def keep(d):
        return {**d, "statistics": [s for s in d["statistics"] if s["name"] not in drop]}

    empty = {"statistics": []}
    stats = {"Partido_Completo": keep(fixture_json("game_4750685_stats_ft.json")),
             "Primer_Tiempo": keep(fixture_json("game_4750685_stats_ht.json")) if halves else empty,
             "Segundo_Tiempo": keep(fixture_json("game_4750685_stats_2h.json")) if halves else empty}
    g = fixture_json(general)
    s, go = SessionSilver(), SessionGold()
    BronzeToSilverETL(s).process_match(json.dumps(g), json.dumps(stats))
    SilverToGoldETL(s, go).process_match_to_gold(g["game"]["id"])
    return pd.read_sql("SELECT * FROM fact_team_match", engine_gold)


def test_fouls_missing_in_full_match_are_null(fixture_json, fresh_dbs):
    """Copa BetPlay (4918936): hay remates y córners, pero no «Faltas»."""
    df = _load(fixture_json, drop=("Faltas",))
    assert df["fouls_for"].isna().all() and df["fouls_against"].isna().all()
    assert (df["corners_for"].notna()).all() and (df["stats_missing"] == 0).all()


def test_empty_halves_are_null_not_zero(fixture_json, fresh_dbs):
    df = _load(fixture_json, halves=False)
    for col in ("corners_ht_for", "corners_2h_for", "fouls_ht_for", "fouls_2h_against", "total_shots_ht_for",
                "possession_ht_for"):
        assert df[col].isna().all(), col
    assert (df["stats_missing_ht"] == 1).all() and (df["stats_missing_2h"] == 1).all()


def test_explicit_zero_is_kept(fixture_json, fresh_dbs):
    df = _load(fixture_json)
    assert (df["red_cards_for"] == 0).all()             # la API dijo 0


def test_text_value_is_null(fixture_json, fresh_dbs):
    from transform.bronze_to_silver import BronzeToSilverETL

    rows = BronzeToSilverETL(None)._parse_statistics(1, {"statistics": [
        {"competitorId": 1, "id": 1, "name": "Faltas", "value": "-"}, {"competitorId": 1, "id": 2, "name": "X"},
        {"competitorId": 1, "id": 3, "name": "Y", "value": "0"}]}, "Partido_Completo", 1)
    assert [r["value_numeric"] for r in rows] == [None, None, 0.0]


def test_extra_time_without_half_is_null():
    """Con prórroga, si una mitad no trae la estadística no se deja el total de 120 minutos."""
    from transform.silver_to_gold import ninety_minute_stats

    stats = {"fouls_for": 30, "fouls_ht_for": None, "fouls_2h_for": 10, "corners_for": 9, "corners_ht_for": 4,
             "corners_2h_for": 3, "red_cards_for": 0, "red_cards_ht_for": None, "red_cards_2h_for": None}
    out, _ = ninety_minute_stats(stats, {"stats_missing": 0, "stats_missing_ht": 0, "stats_missing_2h": 0})
    assert out["fouls_for"] is None and out["corners_for"] == 7
    assert out["red_cards_for"] == 0                     # 0 en 120 minutos también es 0 en 90


def test_average_ignores_missing_matches():
    """Once Caldas: con los tres partidos sin faltas en 0 salía 6,6; sin ellos, 9,4."""
    from analysis.models import count_pmf_from_sample

    real = [9, 10, 9, 10, 9, 10, 9]
    v = pd.Series(real + [None] * 3, dtype=float)
    assert count_pmf_from_sample(v, np.ones(10))["mean"] == pytest.approx(9.43, abs=0.01)
    assert np.mean(real + [0, 0, 0]) == pytest.approx(6.6)


def test_referee_profile_ignores_missing_fouls(fresh_dbs):
    from analysis import referee as rf
    from db.database import engine_gold

    with engine_gold.begin() as cn:
        cn.execute(text("INSERT INTO dim_referee (referee_id, referee_name) VALUES (7, 'Uno')"))
        for m, (f, a) in enumerate([(12, 14), (None, None), (10, 12)]):
            cn.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, referee_id, is_home, "
                            "yellow_cards_for, yellow_cards_against, red_cards_for, red_cards_against, fouls_for, "
                            "fouls_against, stats_missing) VALUES (:m, 1, 2, 7, 1, 2, 2, 0, 0, :f, :a, 0)"),
                       {"m": m, "f": f, "a": a})
    p = rf.referee_profile("Uno")
    assert p["matches"] == 3 and p["cards_pg"] == 4.0
    assert p["fouls_pg"] == 24.0 and p["n_fouls"] == 2
    ref = {"cards_pg": 4.0, "fouls_pg": 20.0, "reds_pg": 0.17}
    assert rf.referee_factors(p, ref)["fouls"] == 1.0                    # 2 partidos con faltas: menos de 10
    many = {**p, "matches": 13, "n_fouls": 12}
    assert rf.referee_factors(many, ref)["fouls"] == pytest.approx((12 * 24 + 8 * 20) / 20 / 20)


def test_referee_without_any_fouls_has_factor_one(fresh_dbs):
    from analysis import referee as rf

    p = {"name": "X", "matches": 3, "cards_pg": 4.0, "fouls_pg": None, "reds_pg": 0.0, "n_fouls": 0}
    assert rf.referee_factors(p, {"cards_pg": 4.0, "fouls_pg": 20.0, "reds_pg": 0.17})["fouls"] == 1.0


def test_dim_referee_keeps_names_when_silver_is_empty(fixture_json, fresh_dbs):
    """Tras un reinicio de la nube Silver está vacío: recalcular árbitros no puede borrar los que ya había."""
    from db.database import engine_gold, engine_silver
    from transform.silver_to_gold import compute_dim_referee

    _load(fixture_json)
    compute_dim_referee()
    before = pd.read_sql("SELECT referee_id, referee_name FROM dim_referee", engine_gold)
    assert len(before) == 1
    with engine_silver.begin() as c:
        c.execute(text("DELETE FROM silver_matches"))
    compute_dim_referee()
    pd.testing.assert_frame_equal(pd.read_sql("SELECT referee_id, referee_name FROM dim_referee", engine_gold), before)


def test_half_is_zero_only_when_the_match_total_is_zero(fixture_json, fresh_dbs):
    """La API omite «Tarjetas Rojas» en las mitades sin rojas (409 de 501 partidos oficiales): total 0 = mitades 0. Con
    total mayor que 0 y la mitad ausente no se sabe en cuál fue: nulo."""
    from transform.silver_to_gold import fill_zero_halves

    out = fill_zero_halves({"red_cards_for": 0, "red_cards_ht_for": None, "red_cards_2h_for": None,
                            "corners_for": 5, "corners_ht_for": None, "corners_2h_for": 2,
                            "fouls_for": None, "fouls_ht_for": None, "fouls_2h_for": None})
    assert out["red_cards_ht_for"] == 0 and out["red_cards_2h_for"] == 0
    assert out["corners_ht_for"] is None and out["fouls_ht_for"] is None


def test_card_points_without_red_data_are_null():
    from analysis.models import add_card_points

    df = pd.DataFrame({"yellow_cards_for": [2, 3], "red_cards_for": [1, None],
                       "yellow_cards_against": [1, 1], "red_cards_against": [0, 0]})
    out = add_card_points(df)
    assert out["card_points_for"].tolist()[0] == 4 and pd.isna(out["card_points_for"].iloc[1])


def test_card_outcome_without_red_data_is_not_settled():
    from analysis.tracking import _outcome_count

    row = pd.Series({"stats_missing": 0, "yellow_cards_for": 2, "yellow_cards_against": 1, "red_cards_for": None,
                     "red_cards_against": 0})
    assert _outcome_count("count.cards_total.2.5.over", row) is None
