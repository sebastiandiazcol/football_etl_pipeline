"""La prueba histórica contra el mercado (`tools/market_backtest.py`) puntúa el hándicap de NHL con el valor de liga
que se habría aprendido ANTES de cada partido. El valor guardado en la configuración ya vio esos partidos: puntuar con
él sería medir el modelo con lo que aprendió de los mismos resultados."""
import dataclasses
import gzip
import json
import sqlite3

import pandas as pd
import pytest

from tests.test_fase2_fuentes import _line
from tests.test_nhl_team_engine_margins import planted_walk
from tests.test_sports_compare import nhl_synthetic

PARAMS = {"shift_prior_sd": 1.0, "shift_min_games": 60}


@pytest.fixture(scope="module")
def cfg():
    from sports.config import load_sport

    return load_sport("nhl")


def _proj(**margins):
    from sports.simple_model import Projection

    return Projection("ok", "poisson", mu_h=3.1, mu_a=2.8, n_h=30, n_a=30, **margins)


def test_a_projection_takes_the_value_learned_only_with_the_earlier_games(cfg):
    from tools.nhl_margin_refresh import as_learned_before, value_at

    walk = planted_walk(0.4, games=300)
    stored = _proj(margin_shift=0.9, margin_games=999, margin_until="2030-01-01")      # lo que diga la configuración
    before = walk[walk["start_utc"] < pd.Timestamp("2026-10-20 03:00")]
    value = value_at(cfg, before, PARAMS)
    out = as_learned_before(cfg, stored, before, PARAMS)
    assert (out.margin_shift, out.margin_games, out.margin_until) == (value["shift"], value["games"], value["learned_until"])
    assert value["games"] < value_at(cfg, walk, PARAMS)["games"] and out.margin_shift != 0.9
    assert dataclasses.replace(out, margin_shift=0.9, margin_games=999, margin_until="2030-01-01") == stored   # nada más cambia


def test_with_too_few_earlier_games_the_handicap_is_the_published_one(cfg):
    from tools.nhl_margin_refresh import as_learned_before

    out = as_learned_before(cfg, _proj(margin_shift=0.9, margin_games=999, margin_until="2030-01-01"), planted_walk(0.4, games=40), PARAMS)
    assert (out.margin_shift, out.margin_games, out.margin_until) == (None, 0, None)


def test_a_projection_without_league_value_is_left_alone(cfg):
    """Otro deporte, o NHL sin `handicap_margins`: no hay nada que volver a aprender."""
    from tools.nhl_margin_refresh import as_learned_before

    plain = _proj()
    assert as_learned_before(cfg, plain, planted_walk(0.4, games=300), PARAMS) is plain


def test_the_default_parameters_are_the_ones_of_the_team_engine(cfg):
    from sports.hockey.team_engine import load_params
    from tools.nhl_margin_refresh import as_learned_before

    walk, stored = planted_walk(0.4, games=300), _proj(margin_shift=0.9, margin_games=999, margin_until="2030-01-01")
    assert as_learned_before(cfg, stored, walk) == as_learned_before(cfg, stored, walk, load_params()["margins"])


def _store(tmp_path, tg, lines_by_game):
    (tmp_path / "data" / "nhl").mkdir(parents=True)
    with sqlite3.connect(tmp_path / "data" / "nhl" / "gold.db") as con:
        tg.to_sql("team_game", con, index=False)
    with sqlite3.connect(tmp_path / "data" / "bwin_history.db") as con:
        con.execute("CREATE TABLE bwin_lines (sport TEXT, game_id INTEGER, fetched_at TEXT, n_lines INTEGER, payload BLOB, "
                    "PRIMARY KEY (sport, game_id))")
        for game_id, lines in lines_by_game.items():
            con.execute("INSERT INTO bwin_lines VALUES (?,?,?,?,?)",
                        ("nhl", int(game_id), "2026-12-01T00:00:00Z", len(lines), gzip.compress(json.dumps({"lines": lines}).encode("utf-8"))))


def test_the_backtest_scores_the_handicap_with_the_value_learned_before_each_game(tmp_path, monkeypatch, cfg):
    from sports.compare import season_games
    from sports.dossier import _b2b
    from sports.simple_model import market_prob, project
    from tools import market_backtest as mb
    from tools.nhl_margin_refresh import league_walk, value_at

    tg = nhl_synthetic(days=70)
    games = season_games(cfg, tg).sort_values("start_utc")
    late = games[(games["hf"] - games["af"]).abs() >= 3].iloc[-1]       # un partido tardío: ya hay con qué aprender el valor
    lines = [_line(16, [("1", 2.25, 2.18), ("2", 1.67, 1.70)], line_id=1),
             _line(48, [("Local", 2.70, 2.80), ("Visitante", 1.48, 1.45)], "-1.5", 2),
             _line(45, [("Más de", 1.80, 1.83), ("Menos de", 2.05, 2.00)], "5.5", 3),
             _line(45, [("Más de", 2.30, 2.30), ("Menos de", 1.62, 1.62)], "6.5", 4)]
    _store(tmp_path, tg, {int(late.game_id): lines})
    monkeypatch.setattr(mb, "ROOT", tmp_path)
    rows = mb.us_rows("nhl", (0, 1)).set_index("market_key")

    d = cfg.raw["dossier"]
    walk = league_walk(cfg, tg)
    before = walk[pd.to_datetime(walk["start_utc"]) < late.start_utc]
    stored = project(cfg, tg, int(late.home_id), int(late.away_id), late.start_utc, float(d["half_life_games"]), float(d["k"]),
                     features=tuple(d["features"]), min_games=15, walk=before,
                     b2b_h=_b2b(cfg, tg, int(late.home_id), late.start_utc), b2b_a=_b2b(cfg, tg, int(late.away_id), late.start_utc))
    learned = value_at(cfg, before, PARAMS)
    assert stored.margin_shift == d["handicap_margins"]["shift"]                      # `project` trae el valor guardado…
    assert learned is not None and abs(learned["shift"] - stored.margin_shift) > 0.05  # …que no es el aprendido antes
    expected = market_prob(dataclasses.replace(stored, margin_shift=learned["shift"]), "spread", "game", "home", -1.5)
    with_stored = market_prob(stored, "spread", "game", "home", -1.5)
    assert rows.loc["spread.-1.5", "model"] == pytest.approx(expected, abs=1e-12)
    assert abs(expected - with_stored) > 1e-3                                         # la prueba distingue los dos valores
    assert rows.loc["moneyline.None", "model"] == pytest.approx(market_prob(stored, "moneyline", "game", "home", None), abs=1e-12)
    assert rows.loc["total.6.5", "model"] == pytest.approx(market_prob(stored, "total", "game", "over", 6.5), abs=1e-12)
    assert set(rows.index) == {"moneyline.None", "spread.-1.5", "total.6.5"}          # el total 5.5 admite las dos lecturas: fuera


def test_the_backtest_of_basketball_does_not_change():
    """NBA no tiene valor de liga: sus filas salen de la proyección tal cual."""
    from sports.config import load_sport
    from sports.simple_model import league_margins
    from tools.nhl_margin_refresh import as_learned_before

    nba = load_sport("nba")
    assert league_margins(nba) == {}
    plain = dataclasses.replace(_proj(), dist="normal")
    assert as_learned_before(nba, plain, planted_walk(0.4, games=300)) is plain
