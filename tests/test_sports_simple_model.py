"""Método simple en un partido por jugar: probabilidades por mercado, prórroga separada, n e intervalo."""
import pandas as pd
import pytest

from tests.test_sports_compare import nhl_synthetic
from tests.test_sports_model_nba import synthetic as nba_synthetic


def _proj(sport, tg, h, a):
    from sports.config import load_sport
    from sports.simple_model import project

    return project(load_sport(sport), tg, h, a, pd.Timestamp(tg.start_utc.max()) + pd.Timedelta(days=1), 10.0, 5.0)


def test_nhl_overtime_scopes_are_consistent():
    from sports.simple_model import market_prob

    p = _proj("nhl", nhl_synthetic(), 10, 1)
    assert p.status == "ok" and p.n_h >= 5 and p.n_a >= 5
    three = [market_prob(p, "match_3way", "regulation", s, None) for s in ("home", "draw", "away")]
    assert sum(three) == pytest.approx(1.0)
    ml = market_prob(p, "moneyline", "game", "home", None)
    assert three[0] < ml < three[0] + three[1] and ml + market_prob(p, "moneyline", "game", "away", None) == pytest.approx(1)
    # 6,5: un desempate 3-3 pasa a 7 → «más de» con prórroga mayor; 5,5: no cambia (ningún empate suma 5)
    assert market_prob(p, "total", "game", "over", 6.5) > market_prob(p, "total", "regulation", "over", 6.5)
    assert market_prob(p, "total", "game", "over", 5.5) == pytest.approx(market_prob(p, "total", "regulation", "over", 5.5))
    assert market_prob(p, "total", "p1", "over", 1.5) is None                 # períodos: sin modelo


def test_nba_markets_and_interval():
    from sports.simple_model import market_interval, market_prob

    p = _proj("nba", nba_synthetic(days=50).assign(season_num=87), 10, 1)
    ml = market_prob(p, "moneyline", "game", "home", None)
    assert ml > 0.6 and market_prob(p, "spread", "game", "home", -0.5) == pytest.approx(ml, abs=0.05)
    lo, hi = market_interval(p, "moneyline", "game", "home", None)
    assert lo < ml < hi
    t = p.mu_h + p.mu_a
    assert market_prob(p, "total", "game", "over", t - 20) > 0.8 > market_prob(p, "total", "game", "over", t + 20)


def test_insufficient_sample():
    tg = nhl_synthetic(days=70)
    first = tg.start_utc.min()
    p = _proj("nhl", tg[pd.to_datetime(tg.start_utc) < first + pd.Timedelta(days=3)], 10, 1)
    assert p.status == "muestra_insuficiente"


def test_interval_width_matches_standard_error_of_margin():
    """IC 90 % del ganador: el margen esperado se mueve ±1,645 × error estándar del margen (no la suma de ambos)."""
    import math

    from scipy.stats import norm

    from sports.simple_model import market_interval, market_prob

    p = _proj("nba", nba_synthetic(days=50).assign(season_num=87), 10, 1)
    se_d = math.hypot(p.se_h, p.se_a)
    lo, hi = market_interval(p, "moneyline", "game", "home", None)
    d = p.mu_h - p.mu_a
    widest = market_prob(p, "moneyline", "game", "home", None, p.mu_h + 1.645 * se_d / 2, p.mu_a - 1.645 * se_d / 2)
    assert hi == pytest.approx(widest, abs=1e-9) and lo < market_prob(p, "moneyline", "game", "home", None) < hi
