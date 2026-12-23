"""Línea entera: el precio de dos lados de la casa devuelve la apuesta si el resultado cae justo en la línea, así que la
probabilidad del modelo que se compara con él es «dado que no cae en la línea». Antes ese caso se contaba como «menos de»."""
import numpy as np
import pytest
from scipy.stats import norm

from sports.compare import poisson_grid
from sports.simple_model import Projection, market_prob

NHL = Projection("ok", "poisson", mu_h=3.0, mu_a=3.0, q_ot_home=0.55, tie_ratio=1.37)
NBA = Projection("ok", "normal", mu_h=112.0, mu_a=108.0, q_ot_home=0.5, ot_pts=22.0, sd_margin=13.0, sd_total=17.0)


def _grid(p=NHL):
    m = poisson_grid(p.mu_h, p.mu_a, p.tie_ratio)
    h, a = np.indices(m.shape)
    return m, h, a, h == a


def _both(p, family, scope, line, sides=("over", "under")):
    return [market_prob(p, family, scope, s, line if s != "away" else -line) for s in sides]


def test_nhl_whole_total_in_regulation_leaves_the_push_out():
    m, h, a, _ = _grid()
    win, push = m[h + a > 6].sum(), m[h + a == 6].sum()
    over, under = _both(NHL, "total", "regulation", 6.0)
    assert push > 0.15                                     # el caso que antes caía entero del lado de «menos de»
    assert over == pytest.approx(win / (1 - push)) and under == pytest.approx((1 - win - push) / (1 - push))
    assert over + under == pytest.approx(1.0) and over > win + 0.05


def test_nhl_whole_total_with_overtime_counts_the_extra_goal():
    """Con prórroga un 3-3 termina en 7: en la línea 7 ese empate cae en la línea; en la línea 6 ningún empate lo hace."""
    m, h, a, tie = _grid()
    t = h + a + tie
    for line in (6.0, 7.0):
        win, push = m[t > line].sum(), m[t == line].sum()
        over, under = _both(NHL, "total", "game", line)
        assert over == pytest.approx(win / (1 - push)) and over + under == pytest.approx(1.0)
    assert m[(t == 7.0) & tie].sum() > 0.03


def test_nhl_half_lines_do_not_change():
    m, h, a, tie = _grid()
    assert market_prob(NHL, "total", "regulation", "over", 5.5) == pytest.approx(m[h + a > 5.5].sum())
    assert market_prob(NHL, "total", "game", "over", 6.5) == pytest.approx(m[h + a + tie > 6.5].sum())
    assert market_prob(NHL, "spread", "regulation", "home", -1.5) == pytest.approx(m[h - a >= 2].sum())
    assert market_prob(NHL, "spread", "game", "home", -1.5) == pytest.approx(m[h - a >= 2].sum())      # la prórroga se gana por 1
    assert market_prob(NHL, "spread", "game", "home", 1.5) == pytest.approx(m[h - a >= -1].sum())
    assert market_prob(NHL, "spread", "game", "away", 1.5) == pytest.approx(m[h - a <= 1].sum())


def test_nhl_whole_team_total_leaves_the_push_out():
    m, h, a, tie = _grid()
    over, under = _both(NHL, "team_total_home", "regulation", 3.0)
    assert over == pytest.approx(m[h > 3].sum() / (1 - m[h == 3].sum())) and over + under == pytest.approx(1.0)
    extra = tie * NHL.q_ot_home                             # el gol del desempate es del local con esa probabilidad
    win = (m * ((h > 3) * (1 - extra) + (h + 1 > 3) * extra)).sum()
    push = (m * ((h == 3) * (1 - extra) + (h + 1 == 3) * extra)).sum()
    assert market_prob(NHL, "team_total_home", "game", "over", 3.0) == pytest.approx(win / (1 - push))


def test_nhl_whole_handicap_in_regulation_leaves_the_push_out():
    m, h, a, _ = _grid()
    win, push = m[h - a > 1].sum(), m[h - a == 1].sum()
    home, away = _both(NHL, "spread", "regulation", -1.0, ("home", "away"))
    assert push > 0.12 and home == pytest.approx(win / (1 - push)) and home + away == pytest.approx(1.0)


def test_nhl_whole_handicap_with_overtime():
    """Con prórroga el empate a 60 minutos acaba en ±1: con la línea −1 del local, si gana él la apuesta se devuelve."""
    m, h, a, tie = _grid()
    p_tie, q = m[tie].sum(), NHL.q_ot_home
    win, push = m[h - a > 1].sum(), m[h - a == 1].sum() + p_tie * q
    assert market_prob(NHL, "spread", "game", "home", -1.0) == pytest.approx(win / (1 - push))
    assert sum(_both(NHL, "spread", "game", -1.0, ("home", "away"))) == pytest.approx(1.0)


def test_nhl_half_goal_handicap_with_overtime_is_the_winner():
    for side in ("home", "away"):
        assert market_prob(NHL, "spread", "game", side, -0.5) == pytest.approx(market_prob(NHL, "moneyline", "game", side, None))
    m, h, a, _ = _grid()
    assert market_prob(NHL, "spread", "regulation", "home", -0.5) == pytest.approx(m[h > a].sum())


def test_nba_whole_lines_leave_the_push_out_with_whole_scores():
    """Los puntos son enteros: «más de 220» gana con 221 o más y pierde con 219 o menos; 220 justo no cuenta."""
    mu, sd = NBA.mu_h + NBA.mu_a, NBA.sd_total
    win, lose = 1 - norm.cdf((220.5 - mu) / sd), norm.cdf((219.5 - mu) / sd)
    over, under = _both(NBA, "total", "regulation", 220.0)
    assert over == pytest.approx(win / (win + lose)) and over + under == pytest.approx(1.0)
    d, sd_m = NBA.mu_h - NBA.mu_a, NBA.sd_margin
    win, lose = 1 - norm.cdf((5.5 - d) / sd_m), norm.cdf((4.5 - d) / sd_m)
    home, away = _both(NBA, "spread", "regulation", -5.0, ("home", "away"))
    assert home == pytest.approx(win / (win + lose)) and home + away == pytest.approx(1.0)
    assert abs(over - (1 - norm.cdf((220.0 - mu) / sd))) < 0.008      # frente a la lectura continua de antes: menos de un punto


def test_nba_half_lines_do_not_change():
    mu, sd = NBA.mu_h + NBA.mu_a, NBA.sd_total
    assert market_prob(NBA, "total", "regulation", "over", 220.5) == pytest.approx(1 - norm.cdf((220.5 - mu) / sd))
    d, sd_m = NBA.mu_h - NBA.mu_a, NBA.sd_margin
    assert market_prob(NBA, "spread", "game", "home", -4.5) == pytest.approx(1 - norm.cdf((4.5 - d) / sd_m))
    assert market_prob(NBA, "team_total_home", "regulation", "under", 111.5) == pytest.approx(norm.cdf((111.5 - NBA.mu_h) / (sd / 2 ** 0.5)))


def test_nba_whole_total_with_overtime_stays_between_its_half_lines():
    low, whole, high = (market_prob(NBA, "total", "game", "over", x) for x in (219.5, 220.0, 220.5))
    assert low > whole > high and sum(_both(NBA, "total", "game", 220.0)) == pytest.approx(1.0)
