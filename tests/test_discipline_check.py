"""Piezas de la herramienta que mide faltas y tarjetas (`tools/discipline_check.py`): líneas, comparación, valores típicos."""
import numpy as np
import pandas as pd
import pytest

from analysis.discipline_engine import count_pmf
from tools import discipline_check as DC


def test_over_and_lines():
    pmf = np.array([0.2, 0.3, 0.5])
    assert DC.over(pmf) == pytest.approx([0.8, 0.5, 0.0])
    assert DC.lines_for([8, 9, 10, 11, 12, 13, 14, 15, 16, 30]) == [10, 12, 14]     # cuantiles 30, 50 y 70 %; el 30 suelto no mueve nada
    assert DC.lines_for([2, 2, 2, 2]) == [2]


def test_losses():
    assert DC.brier([0.8, 0.2], [1, 1]) == pytest.approx([0.04, 0.64])
    assert DC.log_loss([0.5, 1.0], [1, 1]) == pytest.approx([np.log(2), 1e-6], abs=1e-6)       # nunca infinito


def test_compare_resamples_whole_matches():
    rng = np.random.default_rng(3)
    matches = np.repeat(np.arange(60), 4)
    before = rng.uniform(0.2, 0.3, len(matches))
    better = DC.compare(matches, before, before - 0.02)
    assert better["matches"] == 60 and better["rows"] == 240
    assert better["diff"] == pytest.approx(-0.02) and better["high"] < 0 and better["low"] == pytest.approx(-0.02)
    same = DC.compare(matches, before, before)
    assert same["diff"] == same["low"] == same["high"] == 0.0
    # una mejora que solo está en un partido no es una mejora segura: el intervalo incluye el cero
    lucky = np.where(matches == 0, before - 0.5, before + 0.005)
    one = DC.compare(matches, before, lucky)
    assert one["low"] < 0 < one["high"]


def test_prior_counts_only_earlier_days():
    rows = pd.DataFrame({"team_id": [1, 1, 1, 1, 2], "date_key": [20260801, 20260808, 20260808, 20260815, 20260815]})
    usable = pd.Series([True, False, True, True, True])
    assert DC.prior_counts(rows, usable, "team_id").tolist() == [0, 1, 1, 2, 0]           # el mismo día no cuenta; el no usable tampoco


def test_split_date_leaves_sixty_percent_before():
    days = np.arange(20260801, 20260811)
    cut = DC.split_date(days)
    assert cut == 20260807 and (days < cut).mean() == pytest.approx(0.6)


def test_overrides():
    over = DC.parse_overrides(["teams.fouls.ridge=50", "players.min_matches=10", "teams.fouls.level={\"cup\": 0.9}"])
    assert over == {"teams": {"fouls": {"ridge": 50, "level": {"cup": 0.9}}}, "players": {"min_matches": 10}}
    base = {"fouls": {"ridge": 35.0, "level": {"cup": 1.0, "friendly": 1.0}}, "half_life": 12}
    merged = DC.deep_merge(base, over["teams"])
    assert merged == {"fouls": {"ridge": 50, "level": {"cup": 0.9, "friendly": 1.0}}, "half_life": 12}
    assert base["fouls"]["ridge"] == 35.0                                                # no toca el original


def test_level_within_teams_compares_the_same_teams():
    """Dos equipos, uno de muchas tarjetas y otro de pocas; en copa cada uno saca el 80 % de lo suyo."""
    rows = []
    for team, level in ((1, 6.0), (2, 2.0)):
        rows += [{"team_id": team, "competition_tier": 1, "yellow_cards_for": level / 2, "yellow_cards_against": level / 2}] * 6
        rows += [{"team_id": team, "competition_tier": 2, "yellow_cards_for": 0.8 * level / 2, "yellow_cards_against": 0.8 * level / 2}] * 3
    rows += [{"team_id": 3, "competition_tier": 2, "yellow_cards_for": 9.0, "yellow_cards_against": 9.0}] * 5      # sin liga: no entra
    ratio, teams, matches = DC.level_within_teams(pd.DataFrame(rows), "yellow_cards", 2)
    assert ratio == pytest.approx(0.8) and teams == 2 and matches == 6
    assert DC.level_within_teams(pd.DataFrame(rows), "yellow_cards", 4)[1] == 0


def test_fit_card_recovers_the_risk():
    rng = np.random.default_rng(11)
    n = 6000
    pos = rng.choice(["DEF", "MED"], n)
    X = rng.normal(0.0, 0.5, (n, 3))
    base, powers = {"DEF": np.log(0.20), "MED": np.log(0.12)}, np.array([0.5, 0.3, 0.9])
    weights = [np.array([0.5, 0.5])] * n
    exposure = [np.array([1.0, 0.6])] * n
    risk = np.exp(np.array([base[p] for p in pos]) + X @ powers)
    p = 0.5 * (1 - np.exp(-risk)) + 0.5 * (1 - np.exp(-0.6 * risk))
    fit = DC.fit_card(pos, X, weights, exposure, (rng.uniform(size=n) < p).astype(float))
    assert fit["base"]["DEF"] == pytest.approx(base["DEF"], abs=0.12) and fit["base"]["MED"] == pytest.approx(base["MED"], abs=0.15)
    assert fit["powers"] == pytest.approx(powers, abs=0.15)


def test_reference_players_only_know_the_position():
    from analysis import player_discipline as PD

    c = DC.reference_players(PD.config())
    assert c["card"]["foul_power"] == c["card"]["card_power"] == c["card"]["team_power"] == 0.0
    assert c["card"]["base"]["DEF"] == pytest.approx(np.log(PD.config()["card"]["rate"]["DEF"]))
    assert c["fouls"]["prior_strength"] > 1e9 and PD.config()["fouls"]["prior_strength"] < 100      # copia: no cambia la configuración


def bwin_line(value, over_odds, under_odds, won, kind=141, opening=(None, None)):
    option = lambda name, odd, first, hit: {"name": name, "rate": {"decimal": odd}, "isWon": hit,  # noqa: E731
                                            **({"originalRate": {"decimal": first}} if first else {})}
    return {"lineTypeId": kind, "internalOptionValue": str(value),
            "options": [option("Menos de", under_odds, opening[1], won == "under"), option("Más de", over_odds, opening[0], won == "over")]}


def test_bwin_card_lines_remove_the_margin():
    payload = {"lines": [bwin_line(4.5, 1.80, 1.80, "over", opening=(2.0, 1.6)), bwin_line(3.5, 1.5, 2.5, "under"),
                         bwin_line(5.5, 2.0, 1.7, None), bwin_line(2.5, 1.9, 1.9, "over", kind=3)]}
    lines = DC.bwin_card_lines(payload)
    assert [x["line"] for x in lines] == [4.5, 3.5] and [x["hit"] for x in lines] == [True, False]      # sin liquidar y goles: fuera
    assert lines[0]["close"] == pytest.approx(0.5) and lines[0]["open"] == pytest.approx((1 / 2.0) / (1 / 2.0 + 1 / 1.6))
    assert lines[1]["close"] == pytest.approx((1 / 1.5) / (1 / 1.5 + 1 / 2.5)) and np.isnan(lines[1]["open"])
    assert DC.bwin_card_lines({}) == []


def frame(n=40, seed=5):
    """Partidos con faltas de verdad Poisson(12) y dos modelos: el «nuevo» sabe la media, el «viejo» cree que es 9."""
    rng = np.random.default_rng(seed)
    rows = []
    for match in range(n):
        y = rng.poisson(12.0, 2)
        for scope, value in (("home", y[0]), ("away", y[1]), ("total", y.sum())):
            mean = 24.0 if scope == "total" else 12.0
            wrong = 18.0 if scope == "total" else 9.0
            most = {"home": 0.44, "draw": 0.12, "away": 0.44}
            rows.append({"match_id": match, "date_key": 20260801 + match, "tier": 1 + match % 2, "family": "fouls", "period": "ft",
                         "prior": 10, "home_id": 1, "away_id": 2, "scope": scope, "y": float(value),
                         "mean_new": mean, "over_new": DC.over(count_pmf(mean)), "mean_old": wrong, "over_old": DC.over(count_pmf(wrong)),
                         "mean_ref": mean, "over_ref": DC.over(count_pmf(mean)), "most_new": most,
                         "most_old": {"home": 0.8, "draw": 0.1, "away": 0.1}})
    return pd.DataFrame(rows)


def test_line_rows_and_report_show_the_better_model():
    f = frame()
    lines = DC.line_rows(f)
    assert set(lines["kind"]) == {"team", "total"} and lines["line"].apply(lambda v: v % 1 == 0.5).all()
    team = lines[lines["kind"] == "team"]
    assert len(team) == 40 * 2 * team["line"].nunique()
    one = team.iloc[0]
    assert one["hit"] == float(one["y"] > one["line"]) and one["p_new"] == pytest.approx(DC.over(count_pmf(12.0))[int(one["line"])])
    c = DC.compare(team["match_id"], DC.brier(team["p_old"], team["hit"]), DC.brier(team["p_new"], team["hit"]))
    assert c["after"] < c["before"] and c["high"] < 0
    most = DC.most_rows(f)
    assert len(most) == 40 and most["brier_new"].mean() < most["brier_old"].mean()
    text = "\n".join(DC.team_report(lines, most, "prueba"))
    assert "fouls ft por equipo" in text and "fouls ft total del partido" in text and "quién tiene más" in text and "40" in text
    assert DC.line_rows(f.assign(over_old=None)).empty                         # sin producción no hay comparación


def test_line_rows_count_only_strictly_more_than_the_line():
    lines = DC.line_rows(frame())
    exact = lines[lines["y"] == lines["line"] - 0.5]                           # justo el número de la línea: no es «más de»
    assert len(exact) > 0 and (exact["hit"] == 0).all()
    assert (lines["hit"] == (lines["y"] > lines["line"]).astype(float)).all()


def test_most_rows_score_the_side_that_had_more():
    most = {"home": 0.7, "draw": 0.1, "away": 0.2}
    rows = [{"match_id": match, "date_key": 20260801, "tier": 1, "family": "fouls", "period": "ft", "prior": 10, "scope": scope,
             "y": y, "most_new": most, "most_old": most}
            for match, pair in enumerate(((14.0, 9.0), (8.0, 13.0), (11.0, 11.0))) for scope, y in zip(("home", "away"), pair)]
    out = DC.most_rows(pd.DataFrame(rows)).set_index("match_id")
    assert out.loc[0, "brier_new"] == pytest.approx(0.3 ** 2 + 0.1 ** 2 + 0.2 ** 2)   # cometió más el local, al que se daba 0.7
    assert out.loc[1, "brier_new"] == pytest.approx(0.7 ** 2 + 0.1 ** 2 + 0.8 ** 2)   # cometió más el visitante
    assert out.loc[2, "log_new"] == pytest.approx(-np.log(0.1))                        # iguales
    assert (out["brier_old"] == out["brier_new"]).all()


def test_player_report_groups_by_role():
    rng = np.random.default_rng(2)
    n = 400
    p = rng.uniform(0.05, 0.4, n)
    d = pd.DataFrame({"match_id": np.arange(n) // 10, "role": np.where(np.arange(n) % 4 == 0, "suplente", "titular"),
                      "carded": (rng.uniform(size=n) < p).astype(float), "fouls_received": 0.0, "fouls_committed": 1.0,
                      "p_card": p, "p_card_simple": 0.2, "p_card_early": p, "p_card_simple_early": np.where(np.arange(n) < 200, 0.2, np.nan),
                      "p_foul_1": 0.5})
    text = "\n".join(DC.player_report(d, "prueba"))
    assert "| card | todos | 40 | 400 |" in text and "| card | suplentes | 40 | 100 |" in text
    assert "fouled_1" not in text and "foul_1" not in text         # sin columnas no hay fila; las faltas cometidas no cambian
    early = "\n".join(DC.player_report(d, "antes de la alineación", DC.EARLY))
    assert "| card | todos | 20 | 200 |" in early                  # solo las filas que también tenían número antes


def test_player_frame_keeps_who_played_with_what_the_analysis_said():
    said = pd.DataFrame({"player_id": [7, 8, 9], "team_id": 1, "apps": [16, 16, 10], "p_card": [0.2, 0.1, np.nan],
                         "p_card_simple": [0.25, 0.05, np.nan], "discipline_played": [14.0, 9.0, np.nan]})
    did = pd.DataFrame({"match_id": 5, "player_id": [7, 8, 9, 10], "team_id": 1, "minutes_played": [90, 0, 30, 90], "is_starter": [1, 0, 0, 1],
                        "fouls_committed": [2.0, np.nan, 0.0, 1.0], "fouls_received": [1.0, np.nan, 1.0, 0.0], "carded": [1.0, 0.0, 0.0, 0.0],
                        "position_name": "Defensor"})
    result = {"matches": pd.DataFrame({"match_id": [5], "date_key": [20261201], "competition_tier": [1]}),
              "old": {5: {"match_id": 5, "players": said}, 6: {"match_id": 6, "players": None}}}
    f = DC.player_frame(result, {5: did})
    assert sorted(f["player_id"]) == [7, 9]                        # el 8 no jugó; del 10 el análisis no tenía fila
    seven = f.set_index("player_id").loc[7]
    assert seven["role"] == "titular" and seven["carded"] == 1.0 and seven["p_card"] == 0.2 and seven["date_key"] == 20261201
    assert f.set_index("player_id").loc[9, "role"] == "suplente" and np.isnan(f.set_index("player_id").loc[9, "p_card"])


def test_wired_players_keep_the_analysis_numbers_and_add_the_rivals():
    """De la corrida real se guarda lo que salió y, al lado, la fórmula de producción aplicada a las faltas recibidas y todo lo
    mismo como se habría visto antes de la alineación."""
    from analysis import player_discipline as PD
    from analysis import players as plr
    from tests.test_player_discipline import raw

    history = pd.concat([raw(7, fouled=2.0), raw(8, fouled=0.5), raw(70, team=2)])
    ctx = {1: {"yellow_today": 2.4}, 2: {"yellow_today": 1.8}}
    args, kwargs = (6.0, set(), {7}), {"team_factors": {1: {"goals": 1.0, "shots": 1.0, "sot": 1.0, "fouls": 1.2, "cards": 1.1}},
                                       "doubtful_ids": set(), "lineup_by_team": {1: "oficial"}}
    players = PD.for_match(plr.player_rates(history, *args, **kwargs), history, ctx)
    out = DC.wired_players(players, {"rates": (history, args, kwargs), "context": ctx}).set_index("player_id")
    assert out.loc[7, "p_card"] == players.set_index("player_id").loc[7, "p_card"] and out.loc[7, "discipline_played"] == 16
    swapped = history.assign(fouls_committed=history["fouls_received"])
    fair = plr.player_rates(swapped, *args, **{**kwargs, "team_factors": None}).set_index("player_id")
    assert out.loc[7, "p_fouled_1_fair"] == fair.loc[7, "p_foul_1"] and out.loc[8, "p_fouled_2_fair"] == fair.loc[8, "p_foul_2"]
    early = PD.for_match(plr.player_rates(history, 6.0, team_factors=kwargs["team_factors"], doubtful_ids=set()), history, ctx).set_index("player_id")
    assert out.loc[8, "p_card_early"] == early.loc[8, "p_card"] and out.loc[8, "p_card_simple_early"] == early.loc[8, "p_card_simple"]
    assert out.loc[8, "p_card_early"] > out.loc[8, "p_card"]       # con la alineación el 8 es suplente; antes, una mezcla
    assert out.loc[7, "p_fouled_1_fair_early"] == plr.player_rates(swapped, 6.0, doubtful_ids=set()).set_index("player_id").loc[7, "p_foul_1"]
    assert DC.wired_players(None, {}) is None and DC.wired_players(players, {}) is None


def test_calibration_bins():
    p = np.r_[np.full(30, 0.72), np.full(30, 0.25), np.full(5, 0.95)]
    hit = np.r_[np.ones(21), np.zeros(9), np.ones(6), np.zeros(24), np.ones(5)]
    assert DC.calibration(p, hit) == "0.25/0.20 (30)  0.72/0.70 (30)"          # el tramo con 5 casos no se muestra


def test_line_rows_keep_matches_without_production_when_it_is_optional():
    f = frame()
    f.loc[f["match_id"] == 0, ["over_old", "mean_old"]] = None
    assert DC.line_rows(f)["match_id"].nunique() == 39                          # exigiendo producción, ese partido sale
    lines = DC.line_rows(f, models=("new", "ref"), extra=("old",))
    assert lines["match_id"].nunique() == 40
    assert lines.loc[lines["match_id"] == 0, "p_old"].isna().all() and lines.loc[lines["match_id"] != 0, "p_old"].notna().all()


def test_prediction_tables_have_what_is_needed_to_recompute():
    f = frame()
    players = pd.DataFrame({"match_id": [0, 39], "date_key": [20260801, 20260840], "tier": [1, 1], "team_id": [1, 2], "player_id": [7, 8],
                            "role": ["titular", "suplente"], "apps": [18, 16], "discipline_played": [17.0, 9.0],
                            "expected_minutes": [85.0, 22.0], "fouls_committed": [2.0, 0.0], "fouls_received": [1.0, np.nan],
                            "carded": [1.0, 0.0], "card_model": "jugador + partido", "fouled_model": "jugador",
                            "p_foul_1": [0.66, 0.31], "p_foul_2": [0.30, 0.06], "p_card": [0.17, 0.05], "p_card_simple": [0.2, 0.03],
                            "p_fouled_1": [0.58, 0.25], "p_fouled_2": [0.22, 0.04], "p_fouled_1_fair": [0.6, 0.3],
                            "p_fouled_2_fair": [0.25, 0.05], "p_card_early": [0.16, 0.09], "p_card_simple_early": [0.19, np.nan]})
    teams, people = DC.prediction_tables(f, players, cut=20260825)
    assert set(teams["part"]) == {"eleccion", "veredicto"} and (teams.loc[teams["date_key"] >= 20260825, "part"] == "veredicto").all()
    home = teams[(teams["scope"] == "home")].iloc[0]
    assert home["team_id"] == 1 and teams.loc[teams["scope"] == "total", "team_id"].isna().all()
    needed = {"match_id", "date_key", "team_id", "family", "period", "scope", "line", "p_old", "mean_old", "p_new", "mean_new",
              "p_ref", "mean_ref", "y", "hit"}
    assert needed <= set(teams.columns)
    # las líneas son las del informe: las de cada parte, no las del conjunto
    verdict = f[f["date_key"] >= 20260825]
    saved = teams.loc[(teams["part"] == "veredicto") & (teams["scope"] == "total"), "line"].unique()
    assert sorted(saved) == [k + 0.5 for k in DC.lines_for(verdict.loc[verdict["scope"] == "total", "y"])]
    assert len(people) == 2 * len(DC.PLAYER_MARKETS) and set(people["part"]) == {"eleccion", "posterior"}
    one = people[(people["player_id"] == 7) & (people["stat"] == "card")].iloc[0]
    assert one["line"] == 0.5 and one["p_new"] == 0.17 and one["p_old"] == 0.2 and one["p_new_early"] == 0.16 and one["p_old_early"] == 0.19
    assert one["y"] == 1.0 and one["hit"] == 1.0 and one["model"] == "jugador + partido" and one["played"] == 17
    two = people[(people["player_id"] == 7) & (people["stat"] == "fouled_2")].iloc[0]
    assert two["line"] == 1.5 and two["p_new"] == 0.22 and two["p_old"] == 0.25 and two["model"] == "jugador" and two["hit"] == 0.0
    same = people[(people["player_id"] == 7) & (people["stat"] == "foul_2")].iloc[0]
    assert same["p_new"] == 0.30 and np.isnan(same["p_old"]) and same["hit"] == 1.0        # faltas cometidas: no hay «antes» distinto
    missing = people[(people["player_id"] == 8) & (people["stat"] == "fouled_1")].iloc[0]
    assert np.isnan(missing["y"]) and np.isnan(missing["hit"])                  # dato que falta: vacío, no «no se dio»


def test_bwin_red_line():
    red = {"lineTypeId": 142, "options": [{"name": "Sí", "rate": {"decimal": 5.0}, "originalRate": {"decimal": 4.0}},
                                          {"name": "No", "rate": {"decimal": 1.15}, "originalRate": {"decimal": 1.2}, "isWon": True}]}
    line = DC.bwin_red_line({"lines": [bwin_line(4.5, 1.8, 1.8, "over"), red]})
    assert line["hit"] is False
    assert line["close"] == pytest.approx((1 / 5.0) / (1 / 5.0 + 1 / 1.15)) and line["open"] == pytest.approx((1 / 4.0) / (1 / 4.0 + 1 / 1.2))
    assert DC.bwin_red_line({"lines": [bwin_line(4.5, 1.8, 1.8, "over")]}) is None                      # sin línea de rojas
    red["options"][1].pop("isWon")
    assert DC.bwin_red_line({"lines": [red]}) is None                                                   # sin liquidar


def test_added_minutes_compare_each_player_with_himself():
    """400 jugadores con tasas muy distintas, 10 partidos de titular (90 minutos) y 10 entradas de 20 minutos. Si cada entrada
    «vale» 8 minutos más, se recuperan; si un minuto es un minuto, sale 0. Que unos jugadores cometan más que otros no engaña."""
    rng = np.random.default_rng(11)
    players = np.repeat(np.arange(400), 20)
    substitute = np.tile(np.r_[np.zeros(10), np.ones(10)], 400).astype(bool)
    minutes = np.where(substitute, 20.0, 90.0)
    rate = np.repeat(rng.gamma(2.0, 0.8, 400), 20)
    for extra in (8.0, 0.0):
        events = rng.poisson(rate * (minutes + substitute * extra) / 90.0)
        assert DC.added_minutes(players, minutes, substitute, events) == pytest.approx(extra, abs=1.5)
