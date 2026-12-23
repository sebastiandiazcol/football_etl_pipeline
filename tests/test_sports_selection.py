"""B3 para NBA/NHL: CON VALOR / CANDIDATA con umbrales por deporte y el filtro que falla en cada fila."""
import pandas as pd
import pytest


def _sel(**kw):
    base = dict(kind="team", family="total", side="over", model=0.58, fair=0.53, odds=1.95, obs_total=0.60,
                obs_venue=0.62, w=0.5, family_ok=True, ci90=(0.54, 0.62), p_simple=0.56, same_bias=False, starter=None, has_history=None, exp_minutes=None)
    base.update(kw)
    return base


def test_formulas_and_con_valor_pass_nba():
    from sports.config import load_sport
    from core.selection import classify

    r = classify(load_sport("nba"), _sel())
    assert r["mix"] == pytest.approx(0.555) and r["value"] == pytest.approx(0.555 * 1.95 - 1)
    assert r["cost"] == pytest.approx(1 - 0.53 * 1.95) and r["diff"] == pytest.approx(0.05)
    assert r["column"] == "CON VALOR" and r["failed_value"] == [] and r["failed_fun"] == []


@pytest.mark.parametrize("kw,flag", [
    (dict(odds=2.6, family="team_total_home"), "cuota fuera de rango"),       # no es mercado principal
    (dict(obs_venue=0.45), "observado ≤ 1/cuota"),
    (dict(obs_venue=None), "observado sin dato"),
    (dict(p_simple=0.45), "valor con promedio simple < 0"),
    (dict(model=0.56, fair=0.52, odds=1.88), "valor < 3 %"),
    (dict(w=0.15, odds=1.90), "valor < 3 %"),            # con el peso por defecto la misma ventaja ya no alcanza
    (dict(ci90=None), "sin intervalo"),
    (dict(family_ok=False), "familia sin prueba superada frente al mercado"),
    (dict(ci90=(0.53, 0.63)), "mínimo del intervalo ≤ mercado"),
])
def test_single_failure_is_named(kw, flag):
    from sports.config import load_sport
    from core.selection import classify

    r = classify(load_sport("nba"), _sel(**kw))
    assert flag in r["failed_value"]
    assert r["column"] in ("CANDIDATA", None)


def test_con_valor_needs_a_family_that_passed_the_test_not_just_a_lower_error():
    from core.mixing import Weight
    from core.selection import classify
    from sports import dossier as D
    from sports.config import load_sport

    cfg = load_sport("nba")
    lower_error = {"total": Weight(0.5, 400, 60, True, 0.20, 0.25)}                    # menos error en la tabla, sin prueba
    passed = {"total": Weight(0.5, 400, 60, True, 0.20, 0.25, proven=True)}
    assert D._weight_fields(cfg, lower_error, "total")["family_ok"] is False
    r = classify(cfg, _sel(**D._weight_fields(cfg, lower_error, "total")))
    assert r["column"] != "CON VALOR" and "familia sin prueba superada frente al mercado" in r["failed_value"]
    assert classify(cfg, _sel(**D._weight_fields(cfg, passed, "total")))["column"] == "CON VALOR"


def test_dossier_block_says_what_a_family_must_show_and_who_meets_it_today():
    from core.mixing import Weight
    from sports.config import load_sport
    from sports.dossier import selection_block

    cfg = load_sport("nba")
    none = "\n".join(selection_block(cfg, [], weights={"total": Weight(0.2, 400, 60, True, 0.24, 0.25)}))
    assert "Qué debe demostrar una familia" in none and "día 1 de cada mes" in none and "Hoy no la cumple ninguna familia" in none
    assert "familia con la prueba frente al mercado superada" in none and "igual o menor que el mercado" not in none
    some = "\n".join(selection_block(cfg, [], weights={"total": Weight(0.2, 400, 60, True, 0.24, 0.25, proven=True)}))
    assert "Hoy la cumple: total." in some
    assert "Qué debe demostrar una familia" in "\n".join(selection_block(cfg, []))            # sin evidencia también se dice la regla


def test_same_bias_blocks_both_columns():
    from sports.config import load_sport
    from core.selection import classify

    r = classify(load_sport("nba"), _sel(same_bias=True))
    assert r["column"] is None and "MISMO SESGO" in r["failed_value"] and r["failed_fun"] == ["MISMO SESGO"]


def test_main_market_long_odds_need_five_percent():
    from sports.config import load_sport
    from core.selection import classify

    cfg = load_sport("nba")
    ok = classify(cfg, _sel(family="moneyline", side="home", model=0.40, fair=0.33, odds=2.9, obs_total=0.40,
                            obs_venue=0.41, p_simple=0.38, ci90=(0.34, 0.46)))
    assert ok["value"] >= 0.05 and "cuota fuera de rango" not in ok["failed_value"]
    prop = classify(cfg, _sel(kind="player", family="player_points", model=0.40, fair=0.33, odds=2.9, obs_total=0.4,
                              obs_venue=0.41, starter=True, has_history=True, exp_minutes=34))
    assert "cuota fuera de rango" in prop["failed_value"]


def test_players_need_starter_history_and_minutes():
    from sports.config import load_sport
    from core.selection import classify

    cfg = load_sport("nba")
    r = classify(cfg, _sel(kind="player", family="player_points", starter=False, has_history=True, exp_minutes=20))
    assert "no titular" in r["failed_value"] and "minutos bajos" in r["failed_fun"] and r["column"] is None
    r = classify(cfg, _sel(kind="player", family="player_points", starter=True, has_history=False, exp_minutes=34))
    assert "sin historial por partido" in r["failed_value"] and r["column"] == "CANDIDATA"


def test_nhl_value_column_disabled():
    from sports.config import load_sport
    from core.selection import classify

    r = classify(load_sport("nhl"), _sel())
    assert r["column"] == "CANDIDATA" and "modelo sin ventaja demostrada" in r["failed_value"]


def test_same_bias_sides():
    from core.selection import bias_sides

    rows = [dict(family="moneyline", scope="game", side="home", model=0.70, fair=0.60),
            dict(family="total", scope="game", side="over", model=0.50, fair=0.52)]
    assert bias_sides(rows, 0.08) == {"winner": "home", "total": None}
    from core.selection import favours
    assert favours(dict(family="spread", side="home"), {"winner": "home", "total": None})
    assert favours(dict(family="team_total_away", side="under"), {"winner": "home", "total": None})
    assert not favours(dict(family="total", side="over"), {"winner": "home", "total": None})
    assert favours(dict(family="team_total_home", side="over"), {"winner": None, "total": "over"})


def test_same_bias_of_the_total_is_set_only_by_rows_of_the_whole_game():
    """Una fila de mitad o de cuarto con modelo no fija el lado sobreestimado del total: lo fija el partido (con prórroga o
    los 60 minutos del hockey), venga en el orden que venga."""
    from core.selection import bias_sides

    half = dict(family="total", scope="h1", side="over", model=0.70, fair=0.50)
    game = dict(family="total", scope="game", side="over", model=0.40, fair=0.52)
    assert bias_sides([half], 0.08) == {"winner": None, "total": None}
    assert bias_sides([half, game], 0.08) == {"winner": None, "total": "under"}
    assert bias_sides([game, half], 0.08) == {"winner": None, "total": "under"}
    sixty = dict(family="total", scope="regulation", side="over", model=0.62, fair=0.50)
    assert bias_sides([dict(family="total", scope="p1", side="over", model=0.30, fair=0.50), sixty], 0.08)["total"] == "over"
    assert bias_sides([dict(family="moneyline", scope="q1", side="home", model=0.80, fair=0.50)], 0.08)["winner"] is None


def test_observed_team_rates_total_and_venue():
    from sports.config import load_sport
    from core.selection import observed_team

    cfg = load_sport("nba")
    rows = []
    for gid, (h, a, hp, ap) in enumerate([(1, 3, 110, 100), (3, 1, 120, 90), (2, 4, 100, 105), (4, 2, 99, 101)]):
        for team, opp, own, other, home in ((h, a, hp, ap, 1), (a, h, ap, hp, 0)):
            rows.append(dict(game_id=gid, team_id=team, opp_id=opp, is_home=home, pts=own, opp_pts=other,
                             pts_reg=own, opp_pts_reg=other, start_utc=pd.Timestamp("2026-11-01") + pd.Timedelta(days=gid),
                             in_model=1, season_num=87))
    tg = pd.DataFrame(rows)
    o = observed_team(cfg, tg, 1, 2, dict(family="moneyline", scope="game", side="home", line=None))
    # local 1 ganó 1 de 2; visitante 2 perdió 1 de 2 → 2 de 4. Sede: 1 en casa ganó 1/1; 2 fuera perdió 0/1 → 1 de 2
    assert (o["obs_total"], o["n_total"], o["obs_venue"], o["n_venue"]) == (0.5, 4, 0.5, 2)
    o = observed_team(cfg, tg, 1, 2, dict(family="total", scope="game", side="over", line=205.5))
    assert o["n_total"] == 4 and o["obs_total"] == 0.5


def _quarter_games() -> pd.DataFrame:
    """Cuatro partidos con los puntos de cada cuarto (propios, del rival): el 1 y el 2 juegan dos cada uno."""
    games = [(1, 3, (30, 25, 28, 27), (20, 24, 30, 26)),      # el 1 en casa gana 110-100; 1.ª mitad 55-44; 1.er cuarto 30-20
             (3, 1, (31, 29, 30, 30), (22, 20, 25, 23)),      # el 1 fuera pierde 90-120; 1.ª mitad 42-60; 1.er cuarto 22-31
             (2, 4, (24, 26, 25, 25), (28, 27, 25, 25)),      # el 2 en casa pierde 100-105; 1.ª mitad 50-55; 1.er cuarto 24-28
             (4, 2, (25, 28, 23, 25), (26, 23, 26, 24))]      # el 2 fuera pierde 99-101; 1.ª mitad 49-53; 1.er cuarto 26-25
    rows = []
    for gid, (h, a, hq, aq) in enumerate(games):
        for team, opp, own, other, home in ((h, a, hq, aq, 1), (a, h, aq, hq, 0)):
            row = dict(game_id=gid, team_id=team, opp_id=opp, is_home=home, pts=sum(own), opp_pts=sum(other), pts_reg=sum(own),
                       opp_pts_reg=sum(other), start_utc=pd.Timestamp("2026-11-01") + pd.Timedelta(days=gid), in_model=1, season_num=87)
            for k in range(4):
                row[f"q{k + 1}"], row[f"opp_q{k + 1}"] = own[k], other[k]
            rows.append(row)
    return pd.DataFrame(rows)


def test_observed_of_a_half_or_a_quarter_counts_the_points_of_that_period():
    """Antes contaba los 48 minutos para cualquier alcance: «más de 100,5 en la 1.ª mitad» salía con 100 % observado."""
    from sports.config import load_sport
    from core.selection import observed_team

    cfg, tg = load_sport("nba"), _quarter_games()
    # totales de la 1.ª mitad: 99, 102, 105 y 102 → 3 de 4 por encima de 100,5. Sede: el 1 en casa 99 (no), el 2 fuera 102 (sí)
    o = observed_team(cfg, tg, 1, 2, dict(family="total", scope="h1", side="over", line=100.5))
    assert (o["obs_total"], o["n_total"], o["obs_venue"], o["n_venue"]) == (0.75, 4, 0.5, 2)
    assert observed_team(cfg, tg, 1, 2, dict(family="total", scope="h1", side="under", line=100.5))["obs_total"] == 0.25
    # 1.er cuarto, local −2,5: el 1 lo cubrió una de dos (+10, −9); para el 2 cuenta su rival como «local» (+4, −1): una de dos
    o = observed_team(cfg, tg, 1, 2, dict(family="spread", scope="q1", side="home", line=-2.5))
    assert (o["obs_total"], o["n_total"], o["obs_venue"], o["n_venue"]) == (0.5, 4, 0.5, 2)
    # puntos del local en la 1.ª mitad, más de 54,5: el 1 hizo 55 y 42; al 2 le hicieron 55 y 49
    o = observed_team(cfg, tg, 1, 2, dict(family="team_total_home", scope="h1", side="over", line=54.5))
    assert (o["obs_total"], o["n_total"]) == (0.5, 4)
    # 2.ª mitad (cuartos 3 y 4): totales 111, 108, 100 y 98
    assert observed_team(cfg, tg, 1, 2, dict(family="total", scope="h2", side="over", line=105.5))["obs_total"] == 0.5
    # el partido entero y el tiempo reglamentario siguen como estaban
    assert observed_team(cfg, tg, 1, 2, dict(family="total", scope="game", side="over", line=205.5))["obs_total"] == 0.5
    assert observed_team(cfg, tg, 1, 2, dict(family="total", scope="regulation", side="over", line=205.5))["obs_total"] == 0.5


def test_observed_of_a_scope_it_does_not_know_is_sin_dato_never_another_score():
    from sports.config import load_sport
    from core.selection import observed_team

    nothing = dict(obs_total=None, n_total=0, obs_venue=None, n_venue=0)
    cfg, tg = load_sport("nba"), _quarter_games()
    for scope in ("p1", "q5", "ot", None):
        assert observed_team(cfg, tg, 1, 2, dict(family="total", scope=scope, side="over", line=50.5)) == nothing
    hockey = tg.rename(columns={"pts": "goals_final", "opp_pts": "opp_goals_final", "pts_reg": "goals_reg", "opp_pts_reg": "opp_goals_reg"})
    assert observed_team(load_sport("nhl"), hockey, 1, 2, dict(family="total", scope="p1", side="over", line=1.5)) == nothing
    assert observed_team(load_sport("nhl"), hockey, 1, 2, dict(family="total", scope="regulation", side="over", line=205.5))["n_total"] == 4
    old = tg.drop(columns=["q2", "opp_q2"])                      # una base sin esa columna: la mitad no se puede contar
    assert observed_team(cfg, old, 1, 2, dict(family="total", scope="h1", side="over", line=100.5)) == nothing
    assert observed_team(cfg, old, 1, 2, dict(family="total", scope="q1", side="over", line=50.5))["n_total"] == 4
    # un partido sin el dato de un cuarto se queda fuera de la cuenta: no vale 0
    holes = tg.astype({"q2": float})
    holes.loc[(holes["game_id"] == 0) & (holes["team_id"] == 1), "q2"] = float("nan")
    o = observed_team(cfg, holes, 1, 2, dict(family="total", scope="h1", side="over", line=100.5))
    assert (o["obs_total"], o["n_total"]) == (1.0, 3)


def test_nba_player_props_blocked_from_con_valor():
    from sports.config import load_sport
    from core.selection import classify

    cfg = load_sport("nba")
    r = classify(cfg, _sel(kind="player", family="player_points", starter=True, has_history=True, exp_minutes=34))
    assert r["column"] == "CANDIDATA" and cfg.raw["selection"]["player_disabled_note"] in r["failed_value"]
    assert classify(cfg, _sel())["column"] == "CON VALOR"                 # equipo: sin cambio
