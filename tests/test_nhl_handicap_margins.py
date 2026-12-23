"""Hándicap de NHL con «por cuántos» corregido por un valor de liga, dentro del cálculo publicado (`market_prob`).

La corrección no sustituye nada: de las victorias en 60 minutos de cada equipo, mueve la parte que llega por dos o más
goles y deja igual quién gana, el empate, la prórroga y la devolución de la apuesta en línea entera. El valor viene de
la configuración de NHL con su fecha y sus partidos; sin él queda el cálculo publicado.
"""
import dataclasses
import math

import numpy as np
import pandas as pd
import pytest

from sports.compare import poisson_grid
from sports.simple_model import Projection, market_interval, market_prob
from tests.test_sports_compare import nhl_synthetic

SHIFT = 0.4
BASE = Projection("ok", "poisson", mu_h=3.2, mu_a=2.7, se_h=0.2, se_a=0.2, q_ot_home=0.54, tie_ratio=1.25)
SIGN = {"home": 1, "away": -1}
OTHER = {"home": "away", "away": "home"}


def fixed(shift=SHIFT, base=BASE):
    return dataclasses.replace(base, margin_shift=shift)


def table(p=BASE):
    """Margen local − visitante a 60 minutos de la tabla publicada: {margen: probabilidad}."""
    m = poisson_grid(p.mu_h, p.mu_a, p.tie_ratio)
    h, a = np.indices(m.shape)
    return {int(d): float(m[(h - a) == d].sum()) for d in range(-(m.shape[1] - 1), m.shape[0])}


def pieces(side, shift=SHIFT, p=BASE):
    """(victorias en 60 minutos de ese lado, parte «por dos o más» publicada, la misma parte ya corregida), a mano."""
    t, s = table(p), SIGN[side]
    wins = sum(v for d, v in t.items() if d * s >= 1)
    share = sum(v for d, v in t.items() if d * s >= 2) / wins
    return wins, share, 1.0 / (1.0 + math.exp(-(math.log(share / (1.0 - share)) + shift)))


# ----------------------------------------------------------------------------- la tabla de marcadores corregida

def test_shift_grid_moves_the_score_table_exactly_as_the_margins():
    from sports.hockey.team_margins import apply_shift, regulation_margins, shift_grid

    grid = poisson_grid(BASE.mu_h, BASE.mu_a, BASE.tie_ratio)
    moved = shift_grid(grid, SHIFT)
    h, a = np.indices(grid.shape)
    assert moved.shape == grid.shape and moved.sum() == pytest.approx(grid.sum(), abs=1e-12)
    assert regulation_margins(moved) == pytest.approx(apply_shift(regulation_margins(grid), SHIFT), abs=1e-12)
    assert moved[h == a] == pytest.approx(grid[h == a], abs=1e-15)                       # los empates no se tocan
    assert moved[h > a].sum() == pytest.approx(grid[h > a].sum(), abs=1e-12)             # ni quién gana
    assert moved[3, 1] / moved[4, 2] == pytest.approx(grid[3, 1] / grid[4, 2])           # mismo margen, mismo reparto de marcadores
    assert moved[2, 1] < grid[2, 1] and moved[3, 1] > grid[3, 1] and moved[1, 3] > grid[1, 3]
    assert shift_grid(grid, 0.0) == pytest.approx(grid, abs=1e-15)


# ----------------------------------------------------------------------------- hándicap desde los márgenes corregidos

@pytest.mark.parametrize("scope", ["game", "regulation"])
@pytest.mark.parametrize("side", ["home", "away"])
def test_minus_one_and_a_half_is_the_regulation_win_times_the_corrected_share(scope, side):
    """Ganar por dos o más solo pasa en 60 minutos (la prórroga se gana por uno): victorias × parte corregida."""
    wins, share, new = pieces(side)
    assert market_prob(fixed(), "spread", scope, side, -1.5) == pytest.approx(wins * new, abs=1e-12)
    assert market_prob(BASE, "spread", scope, side, -1.5) == pytest.approx(wins * share, abs=1e-12)
    assert wins * new - wins * share > 0.02                                             # la corrección mueve el hándicap


@pytest.mark.parametrize("scope", ["game", "regulation"])
@pytest.mark.parametrize("side", ["home", "away"])
def test_minus_two_and_a_half_keeps_the_split_among_wins_by_two_or_more(scope, side):
    _, share, new = pieces(side)
    published = market_prob(BASE, "spread", scope, side, -2.5)
    assert market_prob(fixed(), "spread", scope, side, -2.5) == pytest.approx(published * new / share, abs=1e-12)


@pytest.mark.parametrize("scope", ["game", "regulation"])
@pytest.mark.parametrize("line", [1.5, 2.5])
def test_the_plus_line_of_one_team_and_the_minus_line_of_the_other_add_up_to_one(scope, line):
    p = fixed()
    for side in ("home", "away"):
        plus, minus = market_prob(p, "spread", scope, side, line), market_prob(p, "spread", scope, OTHER[side], -line)
        assert plus + minus == pytest.approx(1.0, abs=1e-12)
        assert plus != pytest.approx(market_prob(BASE, "spread", scope, side, line), abs=1e-3)      # y viene de la corregida


def test_half_a_goal_with_overtime_is_still_the_winner():
    p = fixed()
    for side in ("home", "away"):
        winner = market_prob(p, "moneyline", "game", side, None)
        assert market_prob(p, "spread", "game", side, -0.5) == pytest.approx(winner, abs=1e-12)
        assert market_prob(p, "spread", "game", OTHER[side], 0.5) == pytest.approx(1.0 - winner, abs=1e-12)
        assert market_prob(p, "spread", "regulation", side, -0.5) == pytest.approx(market_prob(p, "match_3way", "regulation", side, None), abs=1e-12)


def test_winner_draw_and_totals_do_not_move():
    p = fixed()
    for family, scope, side, line in (("moneyline", "game", "home", None), ("moneyline", "game", "away", None),
                                      ("match_3way", "regulation", "home", None), ("match_3way", "regulation", "draw", None),
                                      ("match_3way", "regulation", "away", None), ("total", "game", "over", 5.5),
                                      ("total", "regulation", "under", 6.0), ("team_total_home", "game", "over", 2.5),
                                      ("team_total_away", "regulation", "over", 3.0)):
        assert market_prob(p, family, scope, side, line) == market_prob(BASE, family, scope, side, line)


def test_whole_lines_keep_the_refund_with_the_corrected_margins():
    """Línea −1 del local: ganar por uno justo devuelve la apuesta. Con prórroga, también el empate que gana él."""
    p = fixed()
    wins, _, new = pieces("home")
    lost = 1.0 - wins                                           # a 60 minutos: empate o derrota
    win, push = wins * new, wins * (1.0 - new)
    assert market_prob(p, "spread", "regulation", "home", -1.0) == pytest.approx(win / (1.0 - push), abs=1e-12)
    assert market_prob(p, "spread", "regulation", "away", 1.0) == pytest.approx(lost / (1.0 - push), abs=1e-12)
    tie = table()[0]
    push_game = push + tie * BASE.q_ot_home
    assert market_prob(p, "spread", "game", "home", -1.0) == pytest.approx(win / (1.0 - push_game), abs=1e-12)
    assert market_prob(p, "spread", "game", "home", -1.0) + market_prob(p, "spread", "game", "away", 1.0) == pytest.approx(1.0, abs=1e-12)
    # línea −2: se devuelve con dos justos; el reparto entre 2, 3, 4… no cambia con la corrección
    t, (_, share, _) = table(), pieces("home")
    two, more = t[2] * new / share, sum(v for d, v in t.items() if d >= 3) * new / share
    assert market_prob(p, "spread", "game", "home", -2.0) == pytest.approx(more / (1.0 - two), abs=1e-12)


def test_without_a_league_value_the_handicap_is_the_published_one():
    for missing in (None, 0.0):
        p = fixed(missing)
        for scope in ("game", "regulation"):
            for side in ("home", "away"):
                for line in (-2.5, -1.5, -1.0, -0.5, 0.5, 1.0, 1.5, 2.5):
                    assert market_prob(p, "spread", scope, side, line) == market_prob(BASE, "spread", scope, side, line)
    assert BASE.margin_shift is None and BASE.margin_games == 0 and BASE.margin_until is None


def test_the_interval_is_made_with_the_corrected_margins_too():
    p = fixed()
    low, high = market_interval(p, "spread", "game", "home", -1.5)
    old_low, old_high = market_interval(BASE, "spread", "game", "home", -1.5)
    assert low < market_prob(p, "spread", "game", "home", -1.5) < high
    assert low > old_low + 0.01 and high > old_high + 0.01


def test_basketball_does_not_read_the_value():
    nba = Projection("ok", "normal", mu_h=112.0, mu_a=108.0, q_ot_home=0.5, ot_pts=22.0, sd_margin=13.0, sd_total=17.0)
    assert market_prob(dataclasses.replace(nba, margin_shift=SHIFT), "spread", "game", "home", -4.5) == market_prob(nba, "spread", "game", "home", -4.5)


# ----------------------------------------------------------------------------- el valor de liga, de la configuración

VALUE = {"shift": 0.31, "learned_until": "2026-12-01", "games": 250}


def _cfg(value="keep", sport="nhl"):
    """La configuración del deporte con ese valor de liga (`None` = sin la línea; "keep" = la del archivo)."""
    from sports.config import load_sport

    cfg = load_sport(sport)
    if value == "keep":
        return cfg
    dossier = {k: v for k, v in cfg.raw["dossier"].items() if k != "handicap_margins"}
    if value is not None:
        dossier["handicap_margins"] = value
    return dataclasses.replace(cfg, raw={**cfg.raw, "dossier": dossier})


def _project(cfg, tg=None):
    from sports.simple_model import project

    tg = nhl_synthetic(days=60) if tg is None else tg
    d = cfg.raw["dossier"]
    start = pd.Timestamp(tg["start_utc"].max()) + pd.Timedelta(days=1)
    return project(cfg, tg, 10, 1, start, float(d["half_life_games"]), float(d["k"]), features=tuple(d["features"]), min_games=15)


def test_the_league_value_is_read_from_the_config_with_its_date_and_games():
    with_value, without = _project(_cfg(VALUE)), _project(_cfg(None))
    assert with_value.status == "ok" and without.status == "ok"
    assert (with_value.margin_shift, with_value.margin_games, with_value.margin_until) == (0.31, 250, "2026-12-01")
    assert (without.margin_shift, without.margin_games, without.margin_until) == (None, 0, None)
    assert with_value.mu_h == without.mu_h and with_value.tie_ratio == without.tie_ratio          # lo demás no cambia
    published = market_prob(without, "spread", "game", "home", -1.5)
    assert market_prob(with_value, "spread", "game", "home", -1.5) > published + 0.01
    assert market_prob(dataclasses.replace(with_value, margin_shift=None), "spread", "game", "home", -1.5) == published


@pytest.mark.parametrize("broken", [{}, {"shift": 0.31}, {"shift": 0.31, "learned_until": "2026-12-01"},
                                    {"shift": "mucho", "learned_until": "2026-12-01", "games": 250},
                                    {"shift": float("nan"), "learned_until": "2026-12-01", "games": 250},
                                    {"shift": 0.31, "learned_until": "ayer", "games": 250},
                                    {"shift": 0.31, "learned_until": "", "games": 250},          # fecha vacía
                                    {"shift": 0.31, "learned_until": "NaT", "games": 250},       # «sin fecha» escrito
                                    {"shift": True, "learned_until": "2026-12-01", "games": 250},
                                    {"shift": 40.8, "learned_until": "2026-12-01", "games": 250},    # la coma corrida
                                    {"shift": -3.5, "learned_until": "2026-12-01", "games": 250},
                                    {"shift": 0.31, "learned_until": "2026-12-01", "games": -4},
                                    {"shift": 0.31, "learned_until": "2026-12-01", "games": 0}])
def test_a_missing_or_broken_league_value_means_the_published_calculation(broken):
    p, plain = _project(_cfg(broken)), _project(_cfg(None))
    assert (p.margin_shift, p.margin_games, p.margin_until) == (None, 0, None)
    assert market_prob(p, "spread", "game", "away", 1.5) == market_prob(plain, "spread", "game", "away", 1.5)


@pytest.mark.parametrize("shift", [0.0, -0.4, 3.0, -3.0])
def test_a_league_value_of_zero_or_below_is_still_a_value(shift):
    """Cero es «no hay nada que corregir», no «falta el valor»: viaja con su fecha y sus partidos, y el dossier lo dice."""
    p, plain = _project(_cfg({**VALUE, "shift": shift})), _project(_cfg(None))
    assert (p.margin_shift, p.margin_games, p.margin_until) == (shift, 250, "2026-12-01")
    moved = market_prob(p, "spread", "game", "home", -1.5) - market_prob(plain, "spread", "game", "home", -1.5)
    assert moved == 0 if shift == 0 else moved * shift > 0                  # el signo del valor es el del cambio


def test_the_nhl_config_carries_the_value_its_date_and_its_games():
    from sports.hockey.team_engine import load_params
    from sports.simple_model import league_margins

    value = _cfg().raw["dossier"]["handicap_margins"]
    assert set(value) == {"shift", "learned_until", "games"}
    assert 0.0 < value["shift"] < 1.5 and value["games"] >= load_params()["margins"]["shift_min_games"]
    assert pd.Timestamp(value["learned_until"]) >= pd.Timestamp("2026-12-20")
    assert league_margins(_cfg()) == dict(margin_shift=value["shift"], margin_games=value["games"], margin_until=value["learned_until"])
    assert league_margins(_cfg(sport="nba")) == {}                                        # baloncesto no tiene este valor
