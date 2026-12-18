"""Paso 2: método simple (contracción + recencia) frente a la liga y al modelo construido, sin fugas de información."""
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from tests.test_sports_model_nba import synthetic as nba_synthetic

NHL_TEAMS = list(range(1, 11))
NHL_STR = {t: (t - 5.5) * 0.03 for t in NHL_TEAMS}   # rango realista: ±0,14 en log


def nhl_synthetic(days=70, seed=3):
    rng = np.random.default_rng(seed)
    rows, gid, start = [], 5000, datetime(2026, 10, 8)
    for d in range(days):
        order = rng.permutation(NHL_TEAMS)
        for k in range(0, len(order), 2):
            h, a = int(order[k]), int(order[k + 1])
            gh = rng.poisson(np.exp(np.log(3.1) + NHL_STR[h] - NHL_STR[a] + 0.04))
            ga = rng.poisson(np.exp(np.log(3.1) + NHL_STR[a] - NHL_STR[h] - 0.04))
            tie = gh == ga
            hw = bool(rng.random() < 0.5) if tie else gh > ga
            fh, fa = (gh + (1 if tie and hw else 0), ga + (1 if tie and not hw else 0))
            when = start + timedelta(days=d, hours=k)
            for team, opp, home, me, them, rme, rthem in ((h, a, 1, fh, fa, gh, ga), (a, h, 0, fa, fh, ga, gh)):
                rows.append(dict(game_id=gid, team_id=team, opp_id=opp, is_home=home, start_utc=when, in_model=1,
                                 season_num=118, goals_final=me, opp_goals_final=them, goals_reg=rme,
                                 opp_goals_reg=rthem, went_ot=int(tie), went_so=0))
            gid += 1
    return pd.DataFrame(rows)


def _cfg(sport):
    from sports.config import load_sport
    return load_sport(sport)


def test_shrinkage_formula():
    from sports.compare import shrink

    assert shrink(4.0, n=10, k=0) == pytest.approx(4.0)
    assert shrink(4.0, n=10, k=10) == pytest.approx(2.0)          # (10·4 + 10·0) / 20, liga = 0 en residuos
    assert shrink(4.0, n=0, k=5) == pytest.approx(0.0)


def test_recency_weights_by_games():
    from sports.compare import recency_weights

    w = recency_weights(11, half_life=5.0)
    assert w[-1] == pytest.approx(1.0) and w[-6] == pytest.approx(0.5) and w[0] == pytest.approx(0.25)


def test_simple_method_ranks_teams_nba():
    from sports.compare import walk_simple

    tg = nba_synthetic(days=60).assign(season_num=87)
    wf = walk_simple(_cfg("nba"), tg, half_life=20.0, k=5.0)
    strong = wf[(wf.home_id == 10) & (wf.away_id == 1)]
    weak = wf[(wf.home_id == 1) & (wf.away_id == 10)]
    assert len(strong) and len(weak) and strong.p_home.mean() > 0.7 and weak.p_home.mean() < 0.4
    assert wf["p_home"].between(0, 1).all() and wf["n_home"].ge(5).all() and wf["n_away"].ge(5).all()


def test_simple_method_poisson_nhl_and_regulation_totals():
    from sports.compare import walk_simple

    tg = nhl_synthetic()
    wf = walk_simple(_cfg("nhl"), tg, half_life=20.0, k=5.0)
    assert wf["p_home"].between(0, 1).all() and wf["p_tie_reg"].between(0.05, 0.35).all()
    reg = tg[tg.is_home == 1].set_index("game_id")
    row = wf.iloc[-1]
    assert row.total == reg.loc[row.game_id, "goals_reg"] + reg.loc[row.game_id, "opp_goals_reg"]   # 60 minutos


def test_no_leakage_future_results_do_not_change_past_predictions():
    from sports.compare import walk_simple

    tg = nhl_synthetic()
    base = walk_simple(_cfg("nhl"), tg, half_life=10.0, k=5.0)
    cut = pd.Timestamp(tg.start_utc.min()) + pd.Timedelta(days=40)
    tg2 = tg.copy()
    later = pd.to_datetime(tg2.start_utc) >= cut
    tg2.loc[later, ["goals_final", "opp_goals_final", "goals_reg", "opp_goals_reg"]] = 9
    alt = walk_simple(_cfg("nhl"), tg2, half_life=10.0, k=5.0)
    b, a = base[base.start_utc < cut], alt[alt.start_utc < cut]
    assert len(b) > 50 and np.allclose(b.p_home.to_numpy(), a.p_home.to_numpy())


def test_previous_season_and_preseason_are_ignored():
    from sports.compare import season_games

    tg = nhl_synthetic()
    old = tg.copy().assign(season_num=117, game_id=tg.game_id + 100000,
                           start_utc=pd.to_datetime(tg.start_utc) - pd.Timedelta(days=365))
    pre = tg.head(10).copy().assign(in_model=0, game_id=tg.head(10).game_id + 200000)
    g = season_games(_cfg("nhl"), pd.concat([tg, old, pre], ignore_index=True))
    assert g.game_id.isin(tg.game_id).all() and len(g) == tg.game_id.nunique()


def test_decision_rule_tie_keeps_simple():
    from sports.compare import decide

    rng = np.random.default_rng(0)
    base = rng.normal(0.65, 0.1, 300)
    tie = decide({"simple": base, "modelo": base + rng.normal(0, 0.05, 300)}, order=["simple", "modelo"])
    assert tie["keep"] == "simple"
    better = decide({"simple": base, "modelo": base - 0.05}, order=["simple", "modelo"])
    assert better["keep"] == "modelo" and better["diffs"]["modelo"]["ci"][1] < 0


def test_compare_report_nhl_has_all_candidates_and_n():
    from sports.compare import run_compare

    md, res = run_compare(_cfg("nhl"), nhl_synthetic())
    assert set(res["test"]["winner"]) >= {"liga", "simple"} and res["test"]["n"] > 50
    assert "60 minutos" in md and "n =" in md and res["decision"]["winner"]["keep"] in ("simple", "liga")
