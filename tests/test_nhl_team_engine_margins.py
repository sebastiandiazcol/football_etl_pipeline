"""Por cuántos goles se gana en la NHL: el margen final que usan el hándicap y «gana por uno exacto»."""
import math

import numpy as np
import pandas as pd
import pytest

from sports.compare import poisson_grid
from sports.simple_model import Projection, market_prob

PARAMS = {"shift_prior_sd": 1.0, "shift_min_games": 60}


def logit(p):
    return math.log(p / (1.0 - p))


def sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x))


def projection(mu_h=3.3, mu_a=2.8, tie_ratio=1.3, q=0.55):
    return Projection("ok", "poisson", mu_h, mu_a, 0.2, 0.2, 30, 30, 400, q, 1.0, 2.3, 3.0, 20.0, 20.0, 15, tie_ratio)


def planted_walk(shift, games=6000, seed=4):
    """Recorrido inventado: cada partido con sus goles esperados y un margen a 60 min sacado de la tabla publicada
    con la parte «por 2 o más» movida `shift` (en logit)."""
    from sports.hockey.team_margins import apply_shift, regulation_margins

    rng = np.random.default_rng(seed)
    rows = []
    for i in range(games):
        mu_h, mu_a = rng.uniform(2.4, 3.8), rng.uniform(2.2, 3.6)
        table = apply_shift(regulation_margins(poisson_grid(mu_h, mu_a, 1.3)), shift)
        margins, probs = np.array(list(table)), np.array(list(table.values()))
        rows.append(dict(game_id=i, start_utc=pd.Timestamp("2026-10-10") + pd.Timedelta(hours=i), exp_total=mu_h + mu_a,
                         exp_margin=mu_h - mu_a, margin=float(rng.choice(margins, p=probs / probs.sum())), tie_ratio=1.3))
    return pd.DataFrame(rows)


def test_regulation_margins_add_the_score_table_by_goal_difference():
    from sports.hockey.team_margins import regulation_margins

    grid = np.array([[0.10, 0.05, 0.02],          # filas: goles del local; columnas: goles del visitante
                     [0.20, 0.15, 0.03],
                     [0.25, 0.12, 0.08]])
    margins = regulation_margins(grid)
    assert margins == pytest.approx({-2: 0.02, -1: 0.08, 0: 0.33, 1: 0.32, 2: 0.25})
    assert list(margins) == sorted(margins)


def test_two_plus_share_is_the_part_of_a_sides_wins_that_come_by_two_or_more():
    from sports.hockey.team_margins import two_plus_share

    margins = {-3: 0.05, -2: 0.05, -1: 0.20, 0: 0.20, 1: 0.20, 2: 0.20, 3: 0.10}
    assert two_plus_share(margins, "home") == pytest.approx(0.30 / 0.50)
    assert two_plus_share(margins, "away") == pytest.approx(0.10 / 0.30)


def test_shift_keeps_who_wins_and_moves_only_by_how_many():
    from sports.hockey.team_margins import apply_shift, regulation_margins, two_plus_share

    base = regulation_margins(poisson_grid(3.3, 2.8, 1.3))
    moved = apply_shift(base, 0.4)
    side = lambda t, sign: sum(p for m, p in t.items() if m * sign > 0)  # noqa: E731
    assert side(moved, 1) == pytest.approx(side(base, 1), abs=1e-12)                 # gana el local en 60 minutos
    assert side(moved, -1) == pytest.approx(side(base, -1), abs=1e-12)
    assert moved[0] == pytest.approx(base[0], abs=1e-12)                             # el empate no se toca
    assert sum(moved.values()) == pytest.approx(1.0, abs=1e-12)
    for who in ("home", "away"):
        assert two_plus_share(moved, who) == pytest.approx(sigmoid(logit(two_plus_share(base, who)) + 0.4), abs=1e-12)
    assert moved[1] < base[1] and moved[-1] < base[-1] and moved[2] > base[2] and moved[-2] > base[-2]
    assert moved[3] / moved[2] == pytest.approx(base[3] / base[2])                   # entre los de 2 o más, mismo reparto
    assert apply_shift(base, 0.0) == pytest.approx(base, abs=1e-15)


def test_published_shares_match_the_published_score_table_game_by_game():
    from sports.hockey.team_margins import published_shares, regulation_margins, two_plus_share

    mu_h, mu_a = np.array([3.3, 2.1, 4.0]), np.array([2.8, 3.4, 4.0])
    home, away = published_shares(mu_h, mu_a)
    for i in range(3):
        table = regulation_margins(poisson_grid(mu_h[i], mu_a[i], 1.37))             # la corrección de empates no cambia el reparto
        assert home[i] == pytest.approx(two_plus_share(table, "home"), abs=1e-12)
        assert away[i] == pytest.approx(two_plus_share(table, "away"), abs=1e-12)


def test_learn_shift_recovers_the_error_planted_in_earlier_games():
    from sports.hockey.team_margins import learn_shift

    shift, games = learn_shift(planted_walk(0.4), prior_sd=1.0)
    assert shift == pytest.approx(0.4, abs=0.08)
    assert games == int((planted_walk(0.4)["margin"] != 0).sum())                    # los empates a 60 min no cuentan
    assert learn_shift(planted_walk(0.0), prior_sd=1.0)[0] == pytest.approx(0.0, abs=0.08)


def test_learn_shift_is_the_penalised_maximum_likelihood_offset():
    from sports.hockey.team_margins import learn_shift, published_shares

    walk = planted_walk(0.4, games=300)
    shift, _ = learn_shift(walk, prior_sd=0.7)
    decided = walk[walk["margin"] != 0]
    mu_h, mu_a = (decided["exp_total"] + decided["exp_margin"]) / 2, (decided["exp_total"] - decided["exp_margin"]) / 2
    home, away = published_shares(mu_h.to_numpy(), mu_a.to_numpy())
    said = np.where(decided["margin"] > 0, home, away)
    big = (decided["margin"].abs() >= 2).to_numpy(float)

    def penalised(d):
        p = 1.0 / (1.0 + np.exp(-(np.log(said / (1 - said)) + d)))
        return float((big * np.log(p) + (1 - big) * np.log(1 - p)).sum() - d * d / (2 * 0.7 ** 2))

    assert penalised(shift) >= max(penalised(shift - 0.01), penalised(shift + 0.01))


def test_learn_shift_with_few_games_stays_near_zero_and_without_games_is_zero():
    from sports.hockey.team_margins import learn_shift

    assert learn_shift(pd.DataFrame(), prior_sd=1.0) == (0.0, 0)
    assert learn_shift(None, prior_sd=1.0) == (0.0, 0)
    three = pd.DataFrame(dict(exp_total=[6.0, 6.2, 5.8], exp_margin=[0.3, -0.2, 0.1], margin=[3.0, -2.0, 2.0]))
    loose, n = learn_shift(three, prior_sd=1.0)
    tight, _ = learn_shift(three, prior_sd=0.1)
    assert n == 3 and 0 < tight < loose < 1.5 and tight < 0.05


def test_without_correction_the_handicap_is_the_published_one():
    from sports.hockey.team_margins import margin_dist

    p = projection()
    dist = margin_dist(p, None, PARAMS, "modelo")
    for side, line in (("home", -1.5), ("home", 1.5), ("away", -1.5), ("away", 1.5), ("home", -2.5), ("away", 2.5)):
        assert dist.cover(side, line) == pytest.approx(market_prob(p, "spread", "game", side, line), abs=1e-12)
    assert dist.shift == 0.0 and dist.games == 0
    assert "modelo publicado" in dist.note and "60" in dist.note                     # dice que no hay corrección y por qué


def test_final_margins_send_ties_at_60_minutes_to_one_goal_wins():
    from sports.hockey.team_margins import margin_dist

    p = projection(q=0.55)
    dist = margin_dist(p, None, PARAMS, "modelo")
    reg, final = dist.regulation, dist.final()
    assert final[0] == 0.0 and sum(final.values()) == pytest.approx(1.0)
    assert final[1] == pytest.approx(reg[1] + reg[0] * 0.55) and final[-1] == pytest.approx(reg[-1] + reg[0] * 0.45)
    assert final[2] == reg[2] and final[-3] == reg[-3]
    assert dist.by_exactly("home") == pytest.approx(final[1]) and dist.by_exactly("away") == pytest.approx(final[-1])
    assert dist.by_exactly("home", scope="regulation") == pytest.approx(reg[1])
    assert dist.by_exactly("away", 2) == pytest.approx(reg[-2])
    assert dist.one_goal_game() == pytest.approx(reg[1] + reg[-1] + reg[0])
    # ganador con prórroga = el del modelo publicado; hándicap a 60 minutos = sin repartir el empate
    assert dist.cover("home", -0.5) == pytest.approx(market_prob(p, "moneyline", "game", "home", None), abs=1e-12)
    assert dist.cover("home", -0.5, scope="regulation") == pytest.approx(market_prob(p, "match_3way", "regulation", "home", None), abs=1e-12)
    assert dist.cover("home", 0.5, scope="regulation") == pytest.approx(1 - market_prob(p, "match_3way", "regulation", "away", None), abs=1e-12)


def test_a_whole_line_that_lands_exactly_is_not_a_cover_for_either_side():
    from sports.hockey.team_margins import margin_dist

    dist = margin_dist(projection(), None, PARAMS, "modelo")
    assert dist.cover("home", -1.0) == pytest.approx(dist.cover("home", -1.5))        # ganar por uno justo devuelve la apuesta
    assert dist.cover("home", -1.0) + dist.cover("away", 1.0) + dist.by_exactly("home") == pytest.approx(1.0)


def test_margin_dist_learns_from_the_walk_and_says_how_much():
    from sports.hockey.team_margins import learn_shift, margin_dist

    p, walk = projection(), planted_walk(0.4, games=800)
    plain, fixed = margin_dist(p, None, PARAMS, "modelo"), margin_dist(p, walk, PARAMS, "modelo")
    assert (fixed.shift, fixed.games) == learn_shift(walk, prior_sd=1.0) and fixed.shift > 0.2
    assert fixed.model == "modelo" and fixed.note == ""
    assert fixed.cover("home", -1.5) > plain.cover("home", -1.5) and fixed.cover("away", -1.5) > plain.cover("away", -1.5)
    assert fixed.one_goal_game() < plain.one_goal_game()
    assert fixed.cover("home", -0.5) == pytest.approx(plain.cover("home", -0.5), abs=1e-12)      # quién gana no cambia
    assert fixed.summary()["home_minus_1_5"] == pytest.approx(fixed.cover("home", -1.5))
    assert fixed.summary()["one_goal_game"] == pytest.approx(fixed.one_goal_game())


def test_too_few_decided_games_means_the_published_table_and_a_note():
    from sports.hockey.team_margins import margin_dist

    p, walk = projection(), planted_walk(0.4, games=50)
    dist = margin_dist(p, walk, PARAMS, "modelo")
    assert dist.shift == 0.0 and 0 < dist.games < 60
    assert dist.cover("home", -1.5) == pytest.approx(market_prob(p, "spread", "game", "home", -1.5), abs=1e-12)
    assert str(dist.games) in dist.note and "60" in dist.note


def test_margin_dist_needs_the_poisson_table_of_the_published_model():
    from sports.hockey.team_margins import margin_dist

    assert margin_dist(Projection("muestra_insuficiente"), None, PARAMS, "modelo") is None
    normal = projection()
    normal.dist = "normal"
    assert margin_dist(normal, None, PARAMS, "modelo") is None
