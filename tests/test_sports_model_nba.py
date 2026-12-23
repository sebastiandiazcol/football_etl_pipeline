"""Modelo NBA de equipo: posesiones × eficiencia, ridge con recencia, simulación con prórroga."""
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

TEAMS = list(range(1, 11))
TRUE_OFF = {t: (t - 5.5) * 1.2 for t in TEAMS}      # puntos por 100 posesiones sobre la media
TRUE_DEF = {t: (5.5 - t) * 0.6 for t in TEAMS}      # positivo = permite más
HCA = 3.0                                           # ventaja local por 100 posesiones (local +1.5, visitante -1.5)


def synthetic(days=80, seed=1, noise=8.0, b2b_effect=0.0, tired_from=None):
    """Liga sintética con fuerzas conocidas: dos filas por partido, como Gold. `tired_from`: desde ese día todos juegan
    en back-to-back y el dato de descanso llega vacío (como en las filas que publicaba la actualización automática)."""
    rng = np.random.default_rng(seed)
    rows, gid = [], 1000
    start = datetime(2026, 10, 20, 0, 0)
    for d in range(days):
        order = rng.permutation(TEAMS)
        for k in range(0, len(order), 2):
            h, a = int(order[k]), int(order[k + 1])
            poss = 98 + rng.normal(0, 3)
            hb2b, ab2b = bool(rng.random() < 0.15), bool(rng.random() < 0.15)
            hidden = tired_from is not None and d >= tired_from
            if hidden:
                hb2b = ab2b = True
            eff_h = 112 + TRUE_OFF[h] + TRUE_DEF[a] + HCA / 2 + b2b_effect * hb2b + rng.normal(0, noise)
            eff_a = 112 + TRUE_OFF[a] + TRUE_DEF[h] - HCA / 2 + b2b_effect * ab2b + rng.normal(0, noise)
            ph, pa = round(poss * eff_h / 100), round(poss * eff_a / 100)
            when = start + timedelta(days=d, hours=k)
            for team, opp, home, me, them, b2b in ((h, a, 1, ph, pa, hb2b), (a, h, 0, pa, ph, ab2b)):
                rows.append(dict(game_id=gid, team_id=team, opp_id=opp, is_home=home, start_utc=when, in_model=1,
                                 pts_reg=me, opp_pts_reg=them, pts=me + (1 if me == them and home else 0),
                                 opp_pts=them + (1 if me == them and not home else 0), went_ot=int(me == them),
                                 poss=poss, opp_poss=poss, minutes=240.0, b2b=None if hidden else b2b))
            gid += 1
    return pd.DataFrame(rows)


def test_recovers_home_advantage_and_strengths():
    from sports.basketball.model import fit_ratings

    tg = synthetic(days=120)
    r = fit_ratings(tg, as_of=datetime(2027, 6, 1), half_life=1000.0, ridge=1.0)
    assert r.hca == pytest.approx(HCA, abs=1.0)
    off = [r.off[t] for t in TEAMS]
    assert np.corrcoef(off, [TRUE_OFF[t] for t in TEAMS])[0, 1] > 0.95
    assert r.mu == pytest.approx(112, abs=1.5) and r.pace_mu == pytest.approx(98, abs=1.0)


def test_estimates_back_to_back_effect():
    from sports.basketball.model import fit_ratings

    r = fit_ratings(synthetic(days=160, b2b_effect=-4.0), as_of=datetime(2027, 6, 1), half_life=1000.0, ridge=1.0)
    assert r.b2b == pytest.approx(-4.0, abs=1.5)


def test_as_of_excludes_same_time_and_later():
    from sports.basketball.model import fit_ratings

    tg = synthetic(days=30)
    cut = tg["start_utc"].sort_values().iloc[200]
    r = fit_ratings(tg, as_of=cut, half_life=30.0, ridge=5.0)
    assert r.n_games == int((tg["start_utc"] < cut).sum() // 2)
    later = tg.copy()
    later.loc[later["start_utc"] >= cut, ["pts_reg", "opp_pts_reg"]] = 0       # resultados futuros absurdos
    r2 = fit_ratings(later, as_of=cut, half_life=30.0, ridge=5.0)
    assert r2.mu == r.mu and r2.off == r.off


def test_huge_ridge_shrinks_to_league_mean():
    from sports.basketball.model import expected_points, fit_ratings

    r = fit_ratings(synthetic(days=40), as_of=datetime(2027, 6, 1), half_life=1000.0, ridge=1e7)
    assert max(abs(v) for v in r.off.values()) < 0.05
    mh, ma, poss = expected_points(r, 1, 10, None, None)
    assert mh - ma == pytest.approx(poss * r.hca / 100, abs=0.2)


def test_unknown_team_and_null_b2b_use_league_mean():
    from sports.basketball.model import expected_points, fit_ratings

    r = fit_ratings(synthetic(days=40), as_of=datetime(2027, 6, 1), half_life=1000.0, ridge=5.0)
    mh, ma, poss = expected_points(r, 999, 998, float("nan"), None)
    assert np.isfinite([mh, ma, poss]).all()
    assert mh > ma                                  # solo la ventaja local los separa


def test_rest_without_data_is_not_read_as_rested():
    """El último cuarto de la temporada llega sin el dato de descanso y todos esos partidos eran back-to-back (6 puntos
    menos por 100 posesiones). Leídos como «descansado» achican el efecto a unos 4; leídos como lo que son, sin dato,
    no lo tocan. El ajuste dice además cuántas filas no traían el dato y qué valor neutro usó."""
    from sports.basketball.model import fit_ratings

    tg = synthetic(days=300, b2b_effect=-6.0, tired_from=225)
    r = fit_ratings(tg, as_of=datetime(2028, 6, 1), half_life=1000.0, ridge=1.0)
    assert r.b2b == pytest.approx(-6.0, abs=1.0)
    assert r.b2b_unknown == int(tg["b2b"].isna().sum()) == 75 * 10
    known = tg["b2b"].dropna().astype(bool)
    assert r.b2b_rate == pytest.approx(known.mean(), abs=0.005) and 0.1 < r.b2b_rate < 0.2      # pesa más lo reciente


def test_unknown_rest_predicts_between_rested_and_tired():
    """Para el partido que se proyecta: sin dato de descanso no se supone «descansado»; se usa lo que pasa en promedio
    (la parte de partidos en back-to-back de la muestra)."""
    from sports.basketball.model import expected_points, fit_ratings

    r = fit_ratings(synthetic(days=160, b2b_effect=-4.0), as_of=datetime(2027, 6, 1), half_life=1000.0, ridge=1.0)
    rested, _, _ = expected_points(r, 1, 10, False, False)
    tired, _, _ = expected_points(r, 1, 10, True, False)
    for missing in (None, float("nan"), pd.NA):
        unknown, _, _ = expected_points(r, 1, 10, missing, False)
        assert tired < unknown < rested
        assert unknown == pytest.approx(rested + r.b2b_rate * (tired - rested))
    assert r.b2b_unknown == 0


def test_simulation_resolves_ties_in_overtime():
    from sports.basketball.model import simulate

    sim = simulate(110.0, 110.0, np.array([[100.0, 30.0], [30.0, 100.0]]), n=20000, seed=7, ot_share=5 / 48)
    assert (sim.home_pts != sim.away_pts).all()
    assert sim.p_home + sim.p_away == pytest.approx(1.0)
    assert sim.p_home == pytest.approx(0.5, abs=0.02)
    assert 0.0 < sim.p_overtime < 0.1


def test_simulation_keeps_correlation_and_lines():
    from sports.basketball.model import simulate

    cov = np.array([[144.0, 60.0], [60.0, 144.0]])
    sim = simulate(115.0, 108.0, cov, n=20000, seed=3, ot_share=5 / 48)
    corr = np.corrcoef(sim.home_reg, sim.away_reg)[0, 1]
    assert corr == pytest.approx(60 / 144, abs=0.04)
    assert sim.prob_cover(-6.5) == pytest.approx(float(np.mean(sim.home_pts - 6.5 > sim.away_pts)))
    assert sim.prob_over(223.5) == pytest.approx(float(np.mean(sim.total > 223.5)))
    assert sim.prob_team_over("home", 114.5) == pytest.approx(float(np.mean(sim.home_pts > 114.5)))
    assert sim.p_home > 0.6


def test_residual_covariance_is_positive_definite():
    from sports.basketball.model import fit_ratings

    r = fit_ratings(synthetic(days=60), as_of=datetime(2027, 6, 1), half_life=30.0, ridge=5.0)
    assert np.all(np.linalg.eigvalsh(r.cov) > 0)
    assert 30 < r.cov[0, 0] < 200


def test_possessions_use_team_minutes_like_gold():
    """Gold guarda minutos de equipo (5 × 48 = 240): el ritmo queda en posesiones reales (~98)."""
    from sports.basketball.model import fit_ratings

    tg = synthetic(days=40)
    r = fit_ratings(tg, as_of=datetime(2027, 6, 1), half_life=1000.0, ridge=5.0)
    assert 90 < r.pace_mu < 110 and 100 < r.mu < 125
    ot = tg.copy()
    ot.loc[ot.index[:2], "minutes"] = 265.0                    # un partido con una prórroga
    r2 = fit_ratings(ot, as_of=datetime(2027, 6, 1), half_life=1000.0, ridge=5.0)
    assert 90 < r2.pace_mu < 110


def test_dispersion_stays_sane_with_few_games():
    """Con pocos partidos de liga la corrección por grados de libertad no explota."""
    from sports.basketball.model import fit_ratings

    tg = synthetic(days=4)                                     # 20 partidos, 10 equipos
    r = fit_ratings(tg, as_of=datetime(2027, 6, 1), half_life=14.0, ridge=5.0)
    assert r.cov[0, 0] < 400 and r.cov[1, 1] < 400
