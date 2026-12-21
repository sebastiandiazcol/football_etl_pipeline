"""Fase 1, errores 3 y 4: líneas mal asignadas y probabilidades extremas con poca muestra (NBA/NHL y fútbol)."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

NAME = "Dejounte Murray"


def _cfg():
    from sports.config import load_sport

    return load_sport("nba")


def _row(family, line, scope="game", fair=0.5, main=True, side="over"):
    return dict(family=family, participant=NAME, scope=scope, includes_ot=scope == "game", includes_so=False, side=side,
                line=line, fair=fair, best_odds=1.9, best_house="Rushbet", is_main=main)


def _odds(rows):
    return SimpleNamespace(status="ok", markets=pd.DataFrame(rows), fetched_at=None, by_house=pd.DataFrame())


def _world(n_games, pts=lambda rng, i: rng.normal(18, 6), n_mates=6, seed=3):
    """Un equipo con `n_games`; Murray y compañeros con `pts` aleatorios."""
    rng = np.random.default_rng(seed)
    tg, pg = [], []
    for i in range(40):
        t = pd.Timestamp("2026-10-20 23:00") + pd.Timedelta(days=2 * i)
        for team, opp, home in ((10, 1, 1), (1, 10, 0)):
            tg.append(dict(game_id=i, team_id=team, opp_id=opp, is_home=home, start_utc=t, in_model=1, season_num=87,
                           pts=110.0, opp_pts=108.0, pts_reg=110.0, opp_pts_reg=108.0))
        for j in range(n_mates + 1):
            if j == 0 and i < 40 - n_games:
                continue
            pg.append(dict(game_id=i, team_id=10, player_id=j, name=NAME if j == 0 else f"Otro {j}", start_utc=t,
                           in_model=1, started=1, position="G", seconds=30 * 60.0,
                           pts=max(0.0, float(round(pts(rng, i)))), reb=float(rng.poisson(4)), ast=float(rng.poisson(4)),
                           fg3m=float(rng.poisson(2))))
    return pd.DataFrame(tg), pd.DataFrame(pg)


def _props(rows, n_games=30, **kw):
    from sports.dossier import player_props, players

    cfg = _cfg()
    tg, pg = _world(n_games, **kw)
    plist = [{**p, "is_home": True} for p in players(cfg, pg, tg, 10, "Phoenix Suns")]
    return {r["family"]: r for r in player_props(cfg, _odds(rows), plist, pg, tg)}


# ------------------------------------------------------------------------- 3. líneas

def test_first_quarter_line_is_never_used_as_full_game():
    """Murray, puntos 2,5: era la línea del 1.er cuarto. La del partido completo es 14,5."""
    out = _props([_row("player_points", 2.5, scope="q1"), _row("player_points", 14.5)], n_games=20,
                 pts=lambda rng, i: rng.normal(4, 2))
    assert out["player_points"]["line"] == 14.5


def test_only_quarter_line_gives_no_prop():
    assert _props([_row("player_points", 2.5, scope="q1")]) == {}


def test_incoherent_line_is_discarded():
    """Puntos 2,5 con puntos + asistencias 19,5 y asistencias 4,5: la de puntos sobra; el resto queda."""
    from sports.line_check import incoherent

    lines = {"player_points": 2.5, "player_assists": 4.5, "player_rebounds": 4.5, "player_pa": 19.5, "player_pr": 19.5,
             "player_pra": 23.5, "player_ra": 8.5}
    assert incoherent(lines) == {"player_points"}


def test_coherent_lines_are_kept():
    from sports.line_check import incoherent

    assert incoherent({"player_points": 14.5, "player_assists": 4.5, "player_rebounds": 4.5, "player_pa": 19.5,
                       "player_pr": 19.5, "player_pra": 23.5, "player_ra": 8.5}) == set()


def test_ambiguous_pair_discards_everything_involved():
    from sports.line_check import incoherent

    assert incoherent({"player_points": 2.5, "player_assists": 4.5, "player_pa": 19.5}) == {
        "player_points", "player_assists", "player_pa"}


def test_combined_line_below_one_of_its_parts_is_incoherent():
    from sports.line_check import incoherent

    assert "player_pa" in incoherent({"player_points": 20.5, "player_pa": 12.5})


def test_suspicious_line_is_marked_without_probability():
    rows = [_row("player_points", 2.5), _row("player_assists", 4.5), _row("player_rebounds", 4.5), _row("player_pa", 19.5),
            _row("player_pr", 19.5), _row("player_pra", 23.5), _row("player_ra", 8.5)]
    out = _props(rows)
    assert out["player_points"]["model"] is None and "incoherente" in out["player_points"]["discarded"]
    assert out["player_pa"]["model"] is not None and out["player_pa"]["discarded"] is None


# ------------------------------------------------------------------------- 4. muestra y varianza

def test_no_probability_with_less_than_15_games():
    """Michael Porter Jr.: 4 partidos, proyección 18,4, línea 17,5 y 81,6 % (la desviación quedaba en 1)."""
    for n in (4, 14):
        r = _props([_row("player_points", 17.5)], n_games=n)["player_points"]
        assert r["model"] is None and r["ci90"] is None and r["p_simple"] is None, n
        assert "muestra" in r["discarded"]
    assert _props([_row("player_points", 17.5)], n_games=15)["player_points"]["model"] is not None


def test_variance_moves_towards_position():
    from sports.player_variance import shrunk_sd

    assert shrunk_sd(None, 1, 18.0, 2.0, 20.0) == pytest.approx(6.0)              # sin datos propios: la posición
    few, many = shrunk_sd(4.0, 5, 18.0, 2.0, 20.0), shrunk_sd(4.0, 500, 18.0, 2.0, 20.0)
    assert 2.0 < many < few < 6.0
    assert shrunk_sd(None, 1, 18.0, None, 20.0) is None


def test_steady_player_does_not_get_extreme_probability():
    """Quince partidos casi idénticos no justifican una desviación de 1 punto."""
    from sports.dossier import player_props, players

    cfg = _cfg()
    tg, pg = _world(15)
    pg.loc[pg.player_id == 0, "pts"] = 18.0
    plist = [{**p, "is_home": True} for p in players(cfg, pg, tg, 10, "Phoenix Suns")]
    r = player_props(cfg, _odds([_row("player_points", 17.5)]), plist, pg, tg)[0]
    assert r["sd"] > 3 and 0.4 < r["model"] < 0.7


def test_combined_variance_uses_the_sum_per_game():
    from sports.player_variance import combined, position_dispersion

    f = pd.DataFrame({"player_id": 1, "g": "G", "a": [0.0, 10] * 5, "b": [0.0, 10] * 5})
    assert combined(f, ["a", "b"]).tolist()[:2] == [0.0, 20.0]
    assert position_dispersion(f, ["a", "b"], "g")["G"] == pytest.approx(pd.Series([0, 20] * 5).var() / 10)


def test_team_probability_needs_15_games(sport_json):
    from sports.simple_model import project
    from tests.test_sports_model_nba import synthetic

    cfg = _cfg()
    tg = synthetic(days=60).assign(season_num=87)
    d = cfg.raw["dossier"]
    assert d["min_games_publish"] == 15
    early = pd.to_datetime(tg["start_utc"]).min() + pd.Timedelta(days=12)
    assert project(cfg, tg, 10, 1, early, 10.0, 5.0, min_games=15).status != "ok"
    assert project(cfg, tg, 10, 1, "2027-03-01", 10.0, 5.0, min_games=15).status == "ok"


def test_football_player_needs_15_matches():
    from analysis.players import MIN_APPS_FOR_PROPS, player_market_rows, player_rates

    assert MIN_APPS_FOR_PROPS == 15

    def sample(n):
        return pd.DataFrame([dict(match_id=i, player_id=1, player_name="A B", team_id=1, team_name="X",
                                  match_date=pd.Timestamp("2026-08-01") + pd.Timedelta(days=7 * i), minutes_played=90,
                                  is_starter=1, total_shots=2, shots_on_target=1, goals=0, xg=0.2, key_passes=1,
                                  fouls_committed=1, yellow_cards=0, red_cards=0, position_name="Delantero")
                             for i in range(n)])

    assert player_market_rows(player_rates(sample(14))).empty
    assert not player_market_rows(player_rates(sample(15))).empty
