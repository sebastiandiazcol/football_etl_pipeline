"""Cuotas Kambi NBA/NHL: alcance (prórroga), margen, una sola referencia y línea principal (respuestas reales)."""
import pandas as pd
import pytest


def _offers(sport_json, sport, house):
    return sport_json(f"kambi_{sport}_event_{house}.json")


def _parsed(sport_json, sport):
    from sports.config import load_sport
    from sports.odds import parse_event

    cfg = load_sport(sport)
    frames = [parse_event(cfg, _offers(sport_json, sport, h), h) for h in ("rsico", "betplay")]
    return cfg, pd.concat(frames, ignore_index=True)


@pytest.mark.parametrize("label,scope,ot,so", [
    ("Moneyline - Including Overtime", "game", True, False),
    ("Moneyline - Including Overtime and penalty shootout", "game", True, True),
    ("Total Goals - Including Overtime and Penalty Shootout", "game", True, True),
    ("Match Odds - Regular Time", "regulation", False, False),
    ("Exact Total Goals Scored - Regular Time Only", "regulation", False, False),
    ("Halftime/FullTime - Excludes OT", "regulation", False, False),
    ("Total Points - 1st Half", "h1", False, False),
    ("Handicap - Quarter 1", "q1", False, False),
    ("Total Goals - Period 3", "p3", False, False),
    ("Top points scorer of the game", None, None, None),
    ("Total Goals - 0:00-9:59", None, None, None),
])
def test_scope_from_english_label(label, scope, ot, so):
    from sports.odds import scope_of

    assert scope_of(label) == (scope, ot, so)


def test_nba_markets_and_overtime_flags(sport_json):
    cfg, df = _parsed(sport_json, "nba")
    ml = df[(df.family == "moneyline") & (df.house == "rsico")]
    assert set(ml.side) == {"home", "away"} and ml["includes_ot"].all() and (ml["scope"] == "game").all()
    assert ml.set_index("side").loc["home", "odds"] == pytest.approx(2.10)
    tot = df[(df.family == "total") & (df.scope == "game")]
    assert tot["line"].notna().all() and set(tot.side) == {"over", "under"}
    assert {"h1", "q1"} <= set(df[df.family == "spread"].scope)
    assert {"team_total_home", "team_total_away"} <= set(df.family)
    assert df["scope"].notna().all() and df["includes_ot"].notna().all()           # nada de alcance desconocido
    assert "Top points scorer of the game" not in set(df.label_en)
    props = df[df.family == "player_points"]
    assert len(props) and props["participant"].notna().all()


def test_nhl_separates_regulation_and_overtime_winner(sport_json):
    cfg, df = _parsed(sport_json, "nhl")
    reg = df[(df.family == "match_3way") & (df.house == "rsico")]
    assert set(reg.side) == {"home", "draw", "away"} and not reg["includes_ot"].any() and (reg.scope == "regulation").all()
    ml = df[(df.family == "moneyline") & (df.house == "rsico")]
    assert set(ml.side) == {"home", "away"} and ml["includes_ot"].all() and ml["includes_so"].all()
    assert {"regulation", "game"} <= set(df[df.family == "total"].scope)


def test_devig_and_single_reference(sport_json):
    from sports.odds import combine, devig

    cfg, df = _parsed(sport_json, "nba")
    d = devig(df)
    ml = d[(d.family == "moneyline") & (d.house == "rsico")]
    assert ml["fair"].sum() == pytest.approx(1.0) and ml["overround"].iloc[0] > 0
    c = combine(d)
    home = c[(c.family == "moneyline") & (c.side == "home")].iloc[0]
    assert home.best_odds == pytest.approx(2.14) and home.best_house == "BetPlay" and home.n_houses == 2
    rs = d[(d.family == "moneyline") & (d.side == "home")].set_index("house")["fair"]
    assert home.fair == pytest.approx(rs.mean())


def test_one_sided_markets_are_not_devigged(sport_json):
    from sports.odds import devig

    cfg, df = _parsed(sport_json, "nhl")
    d = devig(df)
    goal = d[d.family == "player_goal"]
    assert len(goal) and goal["fair"].isna().all()


def test_main_line_is_the_most_balanced(sport_json):
    from sports.odds import combine, devig, main_lines

    cfg, df = _parsed(sport_json, "nba")
    c = main_lines(combine(devig(df)))
    tot = c[(c.family == "total") & (c.scope == "game")]
    main = tot[tot.is_main]
    assert set(main.side) == {"over", "under"} and main["line"].nunique() == 1
    over = tot[tot.side == "over"].assign(gap=lambda t: (t.fair - 0.5).abs())
    assert main[main.side == "over"]["line"].iloc[0] == over.sort_values("gap")["line"].iloc[0]
    sp = c[(c.family == "spread") & (c.scope == "game") & c.is_main]
    assert len(sp) == 2 and sp.set_index("side")["line"].sum() == pytest.approx(0.0)


def test_match_event_with_365_names(sport_json):
    from sports.config import load_sport
    from sports.odds import find_event

    lv = sport_json("kambi_nba_listview.json")
    first = lv["events"][0]["event"]
    ev = find_event(load_sport("nba"), lv["events"], first["homeName"], first["awayName"], first["start"])
    assert ev is not None and ev["id"] == first["id"]
    assert find_event(load_sport("nba"), lv["events"], "Equipo Inexistente", "Otro", first["start"]) is None


def test_combine_tolerates_duplicate_index(sport_json):
    from sports.config import load_sport
    from sports.odds import combine, devig, parse_event

    cfg = load_sport("nba")
    df = pd.concat([parse_event(cfg, _offers(sport_json, "nba", h), h) for h in ("rsico", "betplay")])  # índice repetido
    c = combine(devig(df))
    assert (c["n_houses"] >= 1).all() and c["best_house"].isin(["Rushbet", "BetPlay"]).all()


def test_odds_table_labels_overtime_scope(sport_json):
    from sports.odds import combine, devig, main_lines
    from sports.service import odds_table

    cfg, df = _parsed(sport_json, "nhl")
    t = odds_table(main_lines(combine(devig(df))), "Pittsburgh Penguins", "Seattle Kraken")
    assert list(t.columns) == ["Mercado", "Alcance", "Lado", "Línea", "Prob. sin margen", "Mejor cuota", "Casa"]
    winners = t[t["Mercado"].isin(["Ganador", "1X2"])]
    assert set(winners["Alcance"]) == {"60 minutos (sin prórroga)", "Con prórroga y penaltis"}
    assert "Empate" in set(winners["Lado"]) and "Pittsburgh Penguins" in set(winners["Lado"])
    assert t["Alcance"].notna().all() and not t["Mercado"].str.startswith("player").any()
