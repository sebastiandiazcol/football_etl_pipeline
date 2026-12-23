"""Datos por equipo y partido que salen de la jugada a jugada de NHL (lo que Gold no trae)."""
import numpy as np
import pandas as pd
import pytest


def _ev(game, seq, period, kind, side, comment=""):
    type_id = 0 if kind is None else 1
    return dict(game_id=game, seq=seq, period=str(period), clock="10:00", type_name=kind, type_id=type_id, competitor_num=side,
                comment=comment)


def _pbp():
    rows = [
        _ev(1, 1, 1, "Shot", 1), _ev(1, 2, 1, "Shot", 1), _ev(1, 3, 1, "Goal", 1), _ev(1, 4, 1, "Miss", 1, "Tiro desviado"),
        _ev(1, 5, 1, "Miss", 1, "Tiro bloqueado por el rival"), _ev(1, 6, 2, "Shot", 2), _ev(1, 7, 2, "Hit", 2),
        _ev(1, 8, 3, None, 1, "Gol de X (Portería Vacía)"), _ev(1, 9, 3, None, 2, "Tiro atajado por el portero"),
        _ev(1, 10, 4, "Shot", 2), _ev(1, 11, 5, "Goal", 2, "tanda de penaltis"), _ev(1, 12, 3, "Faceoff", 0),
    ]
    return pd.DataFrame(rows)


def test_counts_by_period_and_kind():
    from sports.hockey.team_features import pbp_team_features

    f = pbp_team_features(_pbp()).set_index(["game_id", "competitor_num"])
    home, away = f.loc[(1, 1)], f.loc[(1, 2)]
    assert (home.sog_p1, home.sog_p2, home.sog_p3, home.sog_ot) == (3, 0, 1, 0)      # paradas y goles; el bloqueado no es a puerta
    assert (home.miss, home.blk_own, home.en_for) == (1, 1, 1)
    assert (away.sog_p1, away.sog_p2, away.sog_p3, away.sog_ot) == (0, 1, 1, 1)      # la tanda de penaltis (periodo 5) no cuenta
    assert (away.miss, away.blk_own, away.en_for) == (0, 0, 0)


def _team_game():
    rows = []
    for game in (1, 2):
        for team, opp, home, sog in ((10, 20, 1, 30), (20, 10, 0, 25)):
            rows.append(dict(game_id=game, team_id=team, opp_id=opp, is_home=home, sog=sog, in_model=1))
    return pd.DataFrame(rows)


def test_add_team_features_builds_attempts_and_rival_columns():
    from sports.hockey.team_features import add_team_features, pbp_team_features

    t = add_team_features(_team_game(), pbp_team_features(_pbp())).set_index(["game_id", "team_id"])
    home, away = t.loc[(1, 10)], t.loc[(1, 20)]
    assert home.att == 30 + 1 + 1                                 # tiros a puerta de la planilla + desviados + los que le bloquearon
    assert away.att == 25 and away.opp_att == home.att
    assert home.opp_sog == 25 and away.opp_sog == 30
    assert away.opp_en_for == 1 and home.opp_en_for == 0
    assert home.opp_sog_p2 == 1 and away.opp_sog_p1 == 3


def test_game_without_play_by_play_stays_empty_never_zero():
    from sports.hockey.team_features import add_team_features, pbp_team_features

    t = add_team_features(_team_game(), pbp_team_features(_pbp())).set_index(["game_id", "team_id"])
    lost = t.loc[(2, 10)]
    assert np.isnan(lost.att) and np.isnan(lost.sog_p1) and np.isnan(lost.en_for) and np.isnan(lost.opp_att)
    assert lost.opp_sog == 25                                      # lo que sí trae la planilla se conserva


def test_empty_play_by_play_gives_empty_table_with_columns():
    from sports.hockey.team_features import FEATURES, pbp_team_features

    f = pbp_team_features(pd.DataFrame(columns=["game_id", "seq", "period", "clock", "type_name", "type_id", "competitor_num", "comment"]))
    assert f.empty and set(FEATURES) <= set(f.columns)


def test_attempts_do_not_count_blocked_twice():
    """Gold suma los bloqueados dos veces (están en «Miss» y otra vez en los bloqueos del rival): aquí una sola."""
    from sports.hockey.team_features import pbp_team_features

    f = pbp_team_features(_pbp()).set_index(["game_id", "competitor_num"]).loc[(1, 1)]
    assert f.miss + f.blk_own == 2 == pytest.approx(2)
