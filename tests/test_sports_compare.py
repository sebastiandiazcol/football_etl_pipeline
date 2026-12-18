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


def _nhl_with_ties(days=70, extra_tie=0.08, seed=4):
    """Liga con más empates a 60 minutos que los que da Poisson independiente, b2b y porteros."""
    tg = nhl_synthetic(days=days, seed=seed)
    rng = np.random.default_rng(seed)
    home = tg[tg.is_home == 1].game_id.unique()
    force = set(rng.choice(home, int(len(home) * extra_tie), replace=False))
    for gid in force:
        sel = tg.game_id == gid
        g = int(tg.loc[sel, "goals_reg"].min())
        tg.loc[sel, ["goals_reg", "opp_goals_reg"]] = g
        hw = bool(rng.random() < 0.5)
        tg.loc[sel & (tg.is_home == 1), ["goals_final", "opp_goals_final"]] = [g + hw, g + (not hw)]
        tg.loc[sel & (tg.is_home == 0), ["goals_final", "opp_goals_final"]] = [g + (not hw), g + hw]
        tg.loc[sel, "went_ot"] = 1
    tg["b2b"] = (rng.random(len(tg)) < 0.15).astype(int)
    tg["starting_goalie_id"] = tg["team_id"] * 10
    return tg


def test_tie_correction_learns_from_past_underprediction():
    from sports.compare import walk_simple

    tg = _nhl_with_ties()
    base = walk_simple(_cfg("nhl"), tg, 20.0, 10.0)
    adj = walk_simple(_cfg("nhl"), tg, 20.0, 10.0, features=("tie",))
    late = base.start_utc >= base.start_utc.quantile(0.5)
    obs = ((base.margin == 0)[late]).mean()
    assert base.p_tie_reg[late].mean() < obs                       # Poisson independiente se queda corto
    assert abs(adj.p_tie_reg[late].mean() - obs) < abs(base.p_tie_reg[late].mean() - obs)
    assert np.allclose(adj.p_home + adj.p_away, 1.0) if "p_away" in adj else True


def test_features_accept_rest_and_goalie_without_leakage():
    from sports.compare import walk_simple

    tg = _nhl_with_ties()
    pg = tg[["game_id", "start_utc"]].drop_duplicates().merge(
        tg[["game_id", "team_id", "starting_goalie_id", "opp_goals_reg"]], on="game_id")
    pg = pg.assign(player_id=pg.starting_goalie_id, is_goalie=1, shots_against=30.0,
                   saves=30.0 - pg.opp_goals_reg, toi_s=3600.0)
    wf = walk_simple(_cfg("nhl"), tg, 20.0, 10.0, features=("b2b", "goalie"), pg=pg)
    assert wf.p_home.between(0, 1).all() and len(wf) > 100
    cut = pd.to_datetime(tg.start_utc).min() + pd.Timedelta(days=40)
    tg2, pg2 = tg.copy(), pg.copy()
    tg2.loc[pd.to_datetime(tg2.start_utc) >= cut, ["goals_reg", "opp_goals_reg", "goals_final", "opp_goals_final"]] = 8
    pg2.loc[pd.to_datetime(pg2.start_utc) >= cut, "saves"] = 0.0
    wf2 = walk_simple(_cfg("nhl"), tg2, 20.0, 10.0, features=("b2b", "goalie"), pg=pg2)
    assert np.allclose(wf[wf.start_utc < cut].p_home, wf2[wf2.start_utc < cut].p_home)


def test_calibration_bins_expected_observed_n():
    from sports.compare import calibration_bins

    p = np.array([0.2, 0.25, 0.55, 0.6, 0.8, 0.85])
    y = np.array([0, 1, 1, 0, 1, 1.0])
    t = calibration_bins(p, y)
    assert list(t.columns) == ["tramo", "n", "esperado", "observado"] and t.n.sum() == 6
    row = t[t.tramo == "80–100 %"].iloc[0]
    assert row.n == 2 and row.esperado == pytest.approx(0.825) and row.observado == 1.0


def test_tie_ratio_does_not_decay_back_to_one():
    from sports.compare import walk_simple

    adj = walk_simple(_cfg("nhl"), _nhl_with_ties(days=90), 20.0, 10.0, features=("tie",))
    late = adj[adj.start_utc >= adj.start_utc.quantile(0.7)]
    assert late.tie_ratio.mean() > 1.15                  # sigue corrigiendo (base sin corregir)
