"""La liga como estaba antes de un partido: ni un resultado posterior, ni una tabla con huecos."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from analysis import league as lg
from analysis import league_table as lt
from analysis.league_table import sync_if_due        # la de verdad: conftest la reemplaza en las demás pruebas
from extract.api_client import SITE
from tests._http_fakes import FakeResp
from tests.test_team_history import _client, _page

LIGA = 11
FIRST = datetime(2026, 8, 15, 18, 0, tzinfo=timezone.utc)
END = datetime(2027, 1, 1, tzinfo=timezone.utc)
BOGOTA = timezone(timedelta(hours=-5))


def _g(day, home, away, hs, as_, season=99, stage=1, group=None, minutes=90.0, comp=LIGA, round_num=None):
    """Partido del día `day` (0 = 15 de agosto de 2026; negativo = antes), con el formato del listado: una jornada cada dos días."""
    return {"id": 5000 + day, "competitionId": comp, "seasonNum": season, "stageNum": stage, "groupNum": group,
            "roundNum": round_num or 1 + max(day, 0) // 2, "statusGroup": 4, "gameTime": minutes, "startTime": (FIRST + timedelta(days=day)).astimezone(BOGOTA).isoformat(),
            "homeCompetitor": {"id": home, "score": float(hs)}, "awayCompetitor": {"id": away, "score": float(as_)}}


SIX = [_g(0, 12, 11, 1, 1), _g(1, 12, 13, 5, 3), _g(2, 11, 13, 2, 0), _g(3, 12, 14, 2, 1), _g(4, 11, 14, 2, 1), _g(5, 13, 14, 1, 1)]


def _url(page):
    return f"/web/games/?p={page}"


def _sync(*pages, comp=LIGA):
    """Sincroniza con esas páginas de partidos, de la más nueva a la más vieja; la última no tiene anterior."""
    client, session = _client(*[_page(games, _url(i + 1) if i < len(pages) else None) for i, games in enumerate(pages, 1)])
    return lt.sync_league_results(comp, client=client), session


def _points(**kw):
    t = lt.standings_before(LIGA, 99, END, **kw)
    return dict(zip(t.team_id, t.points))


def test_standings_before_excludes_matches_at_or_after_kickoff(fresh_dbs):
    _sync(SIX)
    assert int(lt.standings_before(LIGA, 99, FIRST + timedelta(days=4)).played.sum()) == 8      # 4 partidos × 2 equipos


def test_match_still_being_played_is_not_in_the_table(fresh_dbs):
    _sync(SIX)
    assert lt.standings_before(LIGA, 99, FIRST + timedelta(hours=1)).empty
    assert int(lt.standings_before(LIGA, 99, FIRST + timedelta(hours=2)).played.sum()) == 2


def test_standings_order_points_difference_goals(fresh_dbs):
    _sync(SIX)
    t = lt.standings_before(LIGA, 99, END)
    # 12 y 11 empatan en puntos y diferencia: más goles a favor; 14 y 13, en puntos: mejor diferencia, aunque 13 marcó más
    assert list(t.team_id) == [12, 11, 14, 13]
    assert t.iloc[0].to_dict() == {"position": 1, "team_id": 12, "played": 3, "won": 2, "drawn": 1, "lost": 0,
                                   "gf": 8, "ga": 5, "gd": 3, "points": 7}


def test_only_finished_matches_count(fresh_dbs):
    """Un aplazado llega con marcador −1; uno suspendido, con menos de 90 minutos."""
    assert _sync(SIX + [_g(20, 11, 12, -1, -1, minutes=-1.0), _g(21, 11, 12, 1, 0, minutes=60.0)])[0] == 6
    assert int(lt.standings_before(LIGA, 99, END).played.sum()) == 12


def test_each_stage_has_its_own_table(fresh_dbs):
    """Colombia: Apertura, Clausura y cuadrangulares (dos grupos) son etapas de la misma temporada."""
    _sync([_g(1, 11, 12, 1, 0, stage=3), _g(2, 11, 12, 0, 2, stage=7, round_num=1),
           _g(3, 11, 12, 3, 0, stage=8, group=1, round_num=1), _g(4, 13, 14, 1, 0, stage=8, group=2, round_num=1)])
    assert _points(stage_num=7) == {12: 3, 11: 0} and _points(stage_num=8, group_num=2) == {13: 3, 14: 0}


def test_season_stored_from_the_middle_has_no_table(fresh_dbs):
    """365Scores solo deja ver un año atrás: la temporada pasada empieza a la mitad y su tabla saldría mal."""
    _sync([_g(-200 + i, 11, 12, 1, 0, season=98, round_num=17 + i) for i in range(3)] + SIX)
    assert lt.standings_before(LIGA, 98, FIRST).empty and len(lt.standings_before(LIGA, 99, END)) == 4
    assert lt.league_goal_means_before(LIGA, FIRST, min_matches=3)["n"] == 3        # para un promedio sí sirve


def test_sync_stops_at_the_first_page_without_news(fresh_dbs):
    assert _sync(SIX[3:], SIX[:3])[0] == 6
    new, session = _sync(SIX[3:], SIX[:3])
    assert new == 0 and len(session.calls) == 1
    new, session = _sync([_g(30, 11, 12, 0, 0)] + SIX[4:], SIX[1:4], SIX[:1])
    assert new == 1 and len(session.calls) == 2


def test_league_left_halfway_is_not_used_and_is_completed_later(fresh_dbs):
    client, _ = _client(_page(SIX[3:], _url(2)), FakeResp(429))
    assert lt.sync_league_results(LIGA, client=client) == 3
    assert not lt.league_ready(LIGA) and lt.standings_before(LIGA, 99, END).empty
    assert lt.league_goal_means_before(LIGA, END, min_matches=1) is None
    new, session = _sync(SIX[3:], SIX[:3])               # no se detiene en la página que ya tenía
    assert new == 3 and len(session.calls) == 2 and lt.league_ready(LIGA)


def test_failed_refresh_keeps_a_complete_league(fresh_dbs):
    _sync(SIX)
    for answers in ([FakeResp(503), FakeResp(503)],
                    [_page([_g(30, 11, 12, 0, 0)] + SIX[3:], _url(2)), FakeResp(429)]):
        lt.sync_league_results(LIGA, client=_client(*answers)[0])
        assert lt.league_ready(LIGA)
    assert int(lt.standings_before(LIGA, 99, END).played.sum()) == 14


def test_hole_between_new_and_stored_matches_is_filled(fresh_dbs):
    """Muchos partidos nuevos y falla la segunda página: entre lo nuevo y lo guardado falta un tramo."""
    _sync(SIX)
    news = [_g(40 + i, 11, 12, 1, 0) for i in range(4)]
    lt.sync_league_results(LIGA, client=_client(_page(news[2:], _url(2)), FakeResp(429))[0])
    assert not lt.league_ready(LIGA)
    new, session = _sync(news[2:], news[:2], SIX)
    assert new == 2 and len(session.calls) == 3 and lt.league_ready(LIGA)


def test_long_walk_goes_on_where_it_was_cut(fresh_dbs):
    """La primera vez son unas 26 páginas: tras un corte no se piden otra vez las que ya se leyeron."""
    a, b, c, d, e = ([_g(-i, 11, 12, 1, 0)] for i in range(5))
    lt.sync_league_results(LIGA, client=_client(_page(a, _url(2)), _page(b, _url(3)), _page(c, _url(4)), FakeResp(429))[0])
    client, session = _client(_page(a, _url(2)), _page(c, _url(4)), _page(d, _url(5)), _page(e))
    assert lt.sync_league_results(LIGA, client=client) == 2 and lt.league_ready(LIGA)
    assert [url for url, _ in session.calls][1:] == [SITE + _url(3), SITE + _url(4), SITE + _url(5)]


def test_click_during_the_download_leaves_the_league_marked(fresh_dbs):
    """Un clic corta el programa de la app donde esté, sin pasar por el final de la descarga."""
    def click(page):
        if page == 2:
            raise KeyboardInterrupt

    _sync(SIX)
    client, _ = _client(_page([_g(40, 11, 12, 1, 0)], _url(2)))
    with pytest.raises(KeyboardInterrupt):
        lt.sync_league_results(LIGA, client=client, progress=click)
    assert not lt.league_ready(LIGA)


def test_only_this_season_and_the_previous_one(fresh_dbs):
    """La página donde cambia la temporada puede venir del partido más viejo al más nuevo."""
    new, session = _sync([_g(1, 11, 12, 1, 0)], [_g(-100, 11, 12, 1, 0, season=98), _g(0, 11, 12, 1, 0)],
                         [_g(-500, 11, 12, 1, 0, season=97), _g(-101, 11, 12, 1, 0, season=98)],
                         [_g(-501, 11, 12, 1, 0, season=97)])
    assert new == 4 and len(session.calls) == 3 and lt.standings_before(LIGA, 97, END).empty


def test_corrected_score_replaces_the_stored_one(fresh_dbs):
    _sync(SIX)
    assert _sync([_g(0, 12, 11, 3, 0)] + SIX[1:])[0] == 0
    assert _points() == {12: 9, 11: 6, 14: 1, 13: 1}


def test_goal_means_need_enough_matches(fresh_dbs):
    _sync(SIX)
    assert lt.league_goal_means_before(LIGA, END, min_matches=100) is None
    means = lt.league_goal_means_before(LIGA, END, min_matches=6)
    assert means == {"home": pytest.approx(13 / 6), "away": pytest.approx(7 / 6), "n": 6}
    assert lt.league_goal_means_before(LIGA, FIRST + timedelta(days=4), min_matches=4)["n"] == 4


def test_extra_time_scores_stay_out_of_the_goal_means(fresh_dbs):
    """Los minutos traen la adición (hasta 105 en la Premier): eso no es prórroga."""
    _sync(SIX + [_g(20, 11, 12, 4, 3, minutes=120.0), _g(21, 11, 12, 1, 1, minutes=105.0)])
    assert lt.league_goal_means_before(LIGA, END, min_matches=1)["n"] == 7


def test_goal_means_use_the_season_of_the_match_and_the_previous_one(fresh_dbs):
    _sync([_g(-400, 11, 12, 1, 0, season=98), _g(-800, 11, 12, 5, 0, season=97)])
    _sync([_g(1, 11, 12, 3, 0)])
    assert lt.league_goal_means_before(LIGA, END, min_matches=1) == {"home": 2.0, "away": 0.0, "n": 2}
    assert lt.league_goal_means_before(LIGA, FIRST - timedelta(days=100), min_matches=1)["home"] == 3.0


def test_league_prior_prefers_full_league_results(fresh_dbs):
    _sync([_g(i, 11, 12, 2, 1) for i in range(40)])
    prior = lg.league_prior("España, LaLiga", competition_id=LIGA, before_utc=END)
    assert prior == {"home": 2.0, "away": 1.0, "n": 40, "source": "liga completa"}
    assert lg.league_prior("España, LaLiga", competition_id=LIGA, before_utc=FIRST)["source"] == "tabla"
    assert lg.league_prior("España, LaLiga")["source"] == "tabla"


def test_cup_does_not_use_its_early_rounds(fresh_dbs):
    """En las primeras rondas un aficionado recibe a un profesional: ese promedio no sirve para dos equipos de primera."""
    _sync([_g(i, 11, 12, 0, 4) for i in range(40)])
    ask = dict(competition_id=LIGA, before_utc=END)
    assert lg.league_prior("España, Copa del Rey - Octavos de final", **ask)["source"] != "liga completa"
    assert lg.league_prior("Europa, UEFA Champions League", **ask)["source"] == "liga completa"


def test_same_league_is_asked_once_every_ten_minutes(fresh_dbs, monkeypatch):
    pages = []
    client, session = _client(_page(SIX), _page(SIX), FakeResp(429))
    assert sync_if_due(LIGA, client=client, progress=pages.append) == (6, None) and pages == [1]
    assert sync_if_due(LIGA, client=client) == (0, None) and len(session.calls) == 1
    assert sync_if_due(LIGA, force=True, client=client) == (0, None) and len(session.calls) == 2
    monkeypatch.setattr(lt, "FRESH_S", -1.0)
    assert "429" in sync_if_due(LIGA, client=client)[1]
    monkeypatch.setattr(lt, "FRESH_S", 600.0)
    assert "429" in sync_if_due(LIGA, client=client)[1] and len(session.calls) == 3      # no insiste en cada clic


def test_stat_means_of_stored_matches_before_that_day(fresh_dbs):
    rows = [(1, 1, 20260901, 4, 10), (1, 2, 20260901, 6, 12), (2, 3, 20260902, 5, None), (2, 4, 20260902, None, None),
            (3, 1, 20260903, 20, 30), (3, 2, 20260903, 20, 30)]
    with fresh_dbs.engine_gold.begin() as conn:
        for m, team, day, corners, fouls in rows:
            conn.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, competition_id, date_key, corners_for, "
                              "fouls_for) VALUES (:m, :t, 9, :c, :d, :k, :f)"), {"m": m, "t": team, "c": LIGA, "d": day, "k": corners, "f": fouls})
    means = lt.league_stat_means_before(LIGA, datetime(2026, 9, 4, 1, 0, tzinfo=timezone.utc), min_matches=2)   # 3 de septiembre, 8 p. m.
    assert means["corners"] == {"mean": 5.0, "n": 2} and means["fouls"] is None
    assert set(means) == {"corners", "yellow_cards", "fouls", "total_shots", "shots_on_target"}
