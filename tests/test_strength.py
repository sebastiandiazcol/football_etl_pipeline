import numpy as np
import pandas as pd

from analysis import strength as s


def test_summarize_real_madrid_last_15(fixture_json):
    games = fixture_json("results_team_131.json")["games"]
    out = s.summarize_strength(games, 131, last_n=15)
    assert out == {"matches_n": 15, "ppg": 2.6, "gf_pg": 2.933, "ga_pg": 1.133, "gd_pg": 1.8}


def test_summarize_uses_team_perspective_when_away(fixture_json):
    games = [g for g in fixture_json("results_team_131.json")["games"] if g["id"] == 4750685]
    assert s.summarize_strength(games, 131) == {"matches_n": 1, "ppg": 3.0, "gf_pg": 4.0, "ga_pg": 0.0, "gd_pg": 4.0}
    assert s.summarize_strength(games, 154) == {"matches_n": 1, "ppg": 0.0, "gf_pg": 0.0, "ga_pg": 4.0, "gd_pg": -4.0}


def test_cache_avoids_refetch(fresh_dbs, fixture_json):
    calls = []

    def fetcher(tid):
        calls.append(tid)
        return fixture_json("results_team_131.json")["games"]

    df1 = s.get_opponent_strengths([131], {131: "Real Madrid"}, fetcher=fetcher)
    df2 = s.get_opponent_strengths([131], {131: "Real Madrid"}, fetcher=fetcher)
    assert calls == [131] and df1.ppg.iloc[0] == 2.6 and len(df2) == 1


def test_adjust_clips_and_coverage():
    df = pd.DataFrame(
        {
            "opponent_id": [1, 2],
            "goals_for": [2.0, 2.0],
            "goals_against": [1.0, 1.0],
            "xg_for": [1.5, np.nan],
            "xg_against": [1.0, 1.0],
        }
    )
    st = pd.DataFrame({"team_id": [1], "gf_pg": [1.0], "ga_pg": [4.0]})  # rival 1 muy débil en defensa
    out = s.adjust_for_opponent(df, st)
    assert out.has_strength.tolist() == [True, False]
    assert np.isclose(out.gf_adj.iloc[0], 2.0 * 0.6) and np.isclose(out.gf_adj.iloc[1], 2.0)
    assert np.isclose(s.strength_coverage(out, pd.Series([1.0, 3.0])), 0.25)


def test_cup_and_lower_division_rows_are_not_adjusted():
    """I-4: un rival de copa de cuarta división con defensa 'de élite' en su liga no infla los goles del equipo."""
    df = pd.DataFrame({
        "opponent_id": [1, 2, 3],
        "goals_for": [3.0, 2.0, 1.0], "goals_against": [1.0, 1.0, 1.0],
        "xg_for": [2.0, 1.5, 1.0], "xg_against": [1.0, 1.0, 1.0],
        "competition_name": ["España, Copa del Rey", "España, LaLiga", "UEFA Champions League"],
        "competition_tier": [2, 1, np.nan],
    })
    st = pd.DataFrame({"team_id": [1, 2, 3], "gf_pg": [3.0, 1.3, 1.5], "ga_pg": [0.5, 1.3, 1.2]})
    out = s.adjust_for_opponent(df, st)
    assert out.strength_skipped.tolist() == [True, False, True]
    assert out.has_strength.tolist() == [False, True, False]
    assert np.isclose(out.gf_adj.iloc[0], 3.0) and np.isclose(out.ga_adj.iloc[0], 1.0)
    assert np.isclose(out.xg_adj.iloc[2], 1.0)
    # la cobertura solo cuenta las filas de liga: 1 de 1 ajustable
    assert np.isclose(s.strength_coverage(out, pd.Series([1.0, 1.0, 1.0])), 1.0)


def test_league_rows_from_name_when_tier_missing():
    df = pd.DataFrame({"competition_name": ["Inglaterra, FA Cup", "Italia, Serie A", None]})
    assert s.league_rows(df).tolist() == [False, True, True]


# --- fallo B (sección 1): el análisis retrospectivo no usa ni ensucia el caché de hoy; una petición a la vez ---

def _past_games(team_id):
    """Diez derrotas 0-2 del equipo: su fuerza «del pasado» (ppg 0)."""
    return [{"id": i, "statusGroup": 4, "startTime": f"2026-01-{i + 1:02d}T12:00:00",
             "homeCompetitor": {"id": team_id, "score": 0}, "awayCompetitor": {"id": 7000 + i, "score": 2}}
            for i in range(10)]


def _cache_rows(team_id):
    from sqlalchemy import text
    from db.database import engine_gold

    with engine_gold.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM dim_team_strength WHERE team_id = :t"), {"t": team_id}).scalar()


def _seed_cache(team_id, ppg):
    from datetime import datetime, timezone

    s._write_cache([{"team_id": team_id, "team_name": "R", "matches_n": 10, "ppg": ppg, "gf_pg": 2.0, "ga_pg": 0.5,
                     "gd_pg": 1.5, "fetched_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(sep=" ", timespec="seconds")}])


def test_retrospective_strength_ignores_cache(fresh_dbs):
    _seed_cache(100, 2.5)
    out = s.get_opponent_strengths([100], {100: "R"}, fetcher=_past_games, use_cache=False)
    assert float(out.loc[out.team_id == 100, "ppg"].iloc[0]) == 0.0


def test_retrospective_strength_does_not_write_cache(fresh_dbs):
    s.get_opponent_strengths([200], {200: "S"}, fetcher=_past_games, use_cache=False)
    assert _cache_rows(200) == 0


def test_strengths_fetched_one_at_a_time(fresh_dbs):
    import threading
    import time

    lock, active, peak = threading.Lock(), [0], [0]

    def fetcher(tid):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.02)
        with lock:
            active[0] -= 1
        return _past_games(tid)

    out = s.get_opponent_strengths([1, 2, 3, 4, 5], {}, fetcher=fetcher)
    assert peak[0] == 1 and len(out) == 5


def test_pipeline_retrospective_does_not_use_strength_cache():
    from analysis import pipeline

    assert pipeline._strength_cache_allowed(pipeline.AnalysisSettings(before_date=s.datetime(2026, 11, 1))) is False
    assert pipeline._strength_cache_allowed(pipeline.AnalysisSettings()) is True


def test_every_rival_fits_in_the_time_limit(fresh_dbs):
    """39 rivales distintos (el máximo medido) al ritmo más lento del cliente: el primer análisis los usa todos, como el
    segundo. Con un tope fijo de 40 s entraban unos 16 y la probabilidad cambiaba hasta 9 puntos al repetir."""
    clock = [0.0]

    def fetcher(tid):
        clock[0] += 3.0
        return _past_games(tid)

    out = s.get_opponent_strengths(list(range(1, 40)), {}, fetcher=fetcher, clock=lambda: clock[0])
    assert len(out) == 39


def test_a_source_that_hangs_does_not_hold_the_analysis_forever(fresh_dbs):
    clock, asked = [0.0], []

    def fetcher(tid):
        asked.append(tid)
        clock[0] += 40.0                                        # dos intentos de 20 s sin respuesta
        return []

    assert s.get_opponent_strengths(list(range(1, 40)), {}, fetcher=fetcher, clock=lambda: clock[0]).empty
    assert clock[0] < 300 and len(asked) < 8


def test_rivals_are_fetched_in_the_order_received(fresh_dbs):
    asked = []
    s.get_opponent_strengths([5, 3, 9, 3], {}, fetcher=lambda tid: asked.append(tid) or _past_games(tid))
    assert asked == [5, 3, 9]


def test_league_rivals_go_first_and_the_most_recent_before():
    """Si el tiempo no alcanza, lo que falta es lo que menos pesa: solo los partidos de liga se ajustan por rival."""
    day = pd.to_datetime
    home = pd.DataFrame({"opponent_id": [1, 2, 3], "competition_tier": [1, 2, 1],
                         "match_date": [day("2026-12-01"), day("2026-12-10"), day("2026-12-05")]})
    away = pd.DataFrame({"opponent_id": [4, 1, None], "competition_tier": [1, 1, 1],
                         "match_date": [day("2026-12-07"), day("2026-11-01"), day("2026-12-09")]})
    assert s.rivals_by_priority(home, away) == [4, 3, 1, 2]
