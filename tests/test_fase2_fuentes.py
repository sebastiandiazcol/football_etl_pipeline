"""Fase 2: árbitros con poca muestra, copa contra divisiones inferiores, portero de NHL y segunda casa (bwin)."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from sports.config import load_sport

REF = {"cards_pg": 4.0, "fouls_pg": 20.0, "reds_pg": 0.2}


# ------------------------------------------------------------------- árbitros

def _profile(n, fouls_n=None):
    return {"name": "X", "matches": n, "cards_pg": 6.0, "n_cards": n, "fouls_pg": 30.0,
            "n_fouls": n if fouls_n is None else fouls_n, "reds_pg": 0.4, "n_reds": n}


def test_referee_with_less_than_10_matches_does_not_move_anything():
    from analysis.referee import referee_factors

    nine = referee_factors(_profile(9), REF)
    assert (nine["cards"], nine["fouls"], nine["reds"]) == (1.0, 1.0, 1.0) and nine["n"] == 9
    ten = referee_factors(_profile(10), REF)
    assert ten["cards"] > 1 and ten["fouls"] > 1
    assert referee_factors(_profile(12, fouls_n=8), REF)["fouls"] == 1.0       # cada dato con su propia muestra
    assert referee_factors(_profile(2), REF, manual_cards_pg=6.0)["cards"] > 1  # el promedio puesto a mano sigue valiendo


# ------------------------------------------------------------------- copa

def test_cup_against_lower_division_weighs_less():
    from analysis.context import context_weights

    df = pd.DataFrame({"rank_recent": [0, 0, 0], "is_home": [1, 1, 1], "competition_tier": [1, 2, 2],
                       "lower_division": [False, False, True]})
    assert context_weights(df, True).tolist() == pytest.approx([1.0, 0.85, 0.5])
    assert context_weights(df.drop(columns="lower_division"), True).tolist() == pytest.approx([1.0, 0.85, 0.85])


@pytest.mark.parametrize("n_league,expected", [(15, [False, True, False]), (5, [False, False, False])])
def test_lower_division_is_a_cup_rival_never_seen_in_a_league(fresh_dbs, n_league, expected):
    """Con pocos equipos de liga conocidos (la nube arranca vacía) no se puede saber: no se marca."""
    from sqlalchemy import text

    from analysis.context import mark_lower_division
    from db import database, migrations

    migrations.ensure_schema()
    with database.engine_gold.begin() as c:
        c.execute(text("INSERT INTO dim_competition (competition_id, competition_name, tier) VALUES (1,'España, LaLiga',1),"
                       "(2,'España, Copa del Rey',2)"))
        league = [(100 + i, 10, 20 + i, 1) for i in range(n_league)]
        for m, t, o, comp in [*league, (2, 10, 99, 2), (3, 10, 20, 2)]:
            c.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, competition_id, date_key, is_home) "
                           "VALUES (:m,:t,:o,:c,20261201,1)"), {"m": m, "t": t, "o": o, "c": comp})
    df = pd.DataFrame({"opponent_id": [20, 99, 20], "competition_tier": [1, 2, 2],
                       "competition_name": ["España, LaLiga", "España, Copa del Rey", "España, Copa del Rey"]})
    assert mark_lower_division(df)["lower_division"].tolist() == expected


# ------------------------------------------------------------------- portero

def _goalies():
    rows = []
    for i in range(12):
        rows.append(dict(game_id=i, team_id=1, player_id=7 if i % 3 else 8, name="Bueno" if i % 3 else "Suplente",
                         is_goalie=1, started=1, in_model=1, toi_s=3600, shots_against=30, saves=28 if i % 3 else 25,
                         start_utc=pd.Timestamp("2026-12-01") + pd.Timedelta(days=i)))
        rows.append(dict(game_id=i, team_id=2, player_id=9, name="Rival", is_goalie=1, started=1, in_model=1, toi_s=3600,
                         shots_against=30, saves=27, start_utc=pd.Timestamp("2026-12-01") + pd.Timedelta(days=i)))
    return pd.DataFrame(rows)


START = pd.Timestamp("2026-12-13 01:00")


def test_goalie_without_source_is_unknown_not_guessed():
    from sports.hockey.goalies import report

    r = report(_goalies(), 1, START, None)
    assert r["status"] == "sin dato" and r["name"] is None and r["save_pct"] is None
    assert [g["name"] for g in r["roster"]] == ["Bueno", "Suplente"] and r["roster"][0]["starts"] == 8


def test_goalie_save_pct_and_recent_load():
    from sports.hockey.goalies import report

    r = report(_goalies(), 1, START, {"player_id": 7, "status": "confirmado"})
    assert r["status"] == "confirmado" and r["name"] == "Bueno"
    assert r["save_pct"] == pytest.approx(28 / 30) and r["shots"] == 240
    assert r["starts_7d"] == 5 and r["days_since_start"] == 1
    future = _goalies().assign(start_utc=START + pd.Timedelta(days=1))
    assert report(future, 1, START, None)["roster"] == []                       # nada posterior al inicio


def test_goalie_factor_is_relative_to_his_team_and_shrunk():
    from sports.hockey.goalies import factor

    pg = _goalies()
    good, backup = factor(pg, 1, 7, START, 600.0), factor(pg, 1, 8, START, 600.0)
    assert 0.9 < good < 1 < backup < 1.2
    assert factor(pg, 2, 9, START, 600.0) == pytest.approx(1.0)                 # único portero: ya está en su defensa
    assert factor(pg, 1, 999, START, 600.0) == 1.0


def _nhl_dossier(goalies):
    from sports.dossier import build_dossier
    from tests.test_sports_compare import nhl_synthetic

    cfg = load_sport("nhl")
    tg = nhl_synthetic(days=70).assign(season_num=118)
    pg = _goalies().assign(team_id=lambda d: d["team_id"].map({1: 10, 2: 1}))
    pg = pg.assign(start_utc=pd.to_datetime(tg["start_utc"]).max() - pd.Timedelta(days=1), position="G")
    markets = pd.DataFrame([dict(family="moneyline", scope="game", includes_ot=True, includes_so=True, side=s, line=np.nan,
                                 participant=None, label_en="Moneyline - Including Overtime and Penalty Shootout", fair=.5,
                                 overround=.04, best_odds=2.05, best_house="Rushbet", n_houses=1, is_main=True)
                            for s in ("home", "away")])
    odds = SimpleNamespace(status="ok", markets=markets, by_house=pd.DataFrame(), fetched_at=pd.Timestamp.now(tz="UTC"))
    view = {"game_id": 1, "home": {"id": 10, "name": "Local"}, "away": {"id": 1, "name": "Visita"},
            "start_utc": pd.to_datetime(tg["start_utc"]).max() + pd.Timedelta(days=1), "start_local": "2027-01-20T19:00",
            "injuries": [], "goalies": goalies}
    return build_dossier(cfg, view, tg, pg, odds)


def test_no_nhl_selection_without_confirmed_goalies():
    conf = lambda pid, st="confirmado": {"player_id": pid, "status": st}  # noqa: E731
    for g in (None, {"home": conf(7)}, {"home": conf(7), "away": conf(9, "probable")}):
        d = _nhl_dossier(g)
        assert d["json"]["selections"] and all(s["column"] is None for s in d["json"]["selections"])
        assert all("portero sin confirmar" in s["failed_fun"] for s in d["json"]["selections"])
        assert "Portero" in d["md"] and "Ninguna selección pasa los filtros." in d["md"]
    ok = _nhl_dossier({"home": conf(7), "away": conf(9)})["json"]
    assert not any("portero sin confirmar" in s["failed_fun"] for s in ok["selections"])
    assert ok["goalies"]["home"]["factor"] < 1


# ------------------------------------------------------------------- segunda casa

def _line(kind, options, value=None, line_id=1):
    return {"lineId": line_id, "bookmakerId": 4, "lineTypeId": kind, "lineType": {"id": kind}, "internalOptionValue": value,
            "options": [{"num": i + 1, "name": n, "rate": {"decimal": o}, "originalRate": {"decimal": o0}}
                        for i, (n, o, o0) in enumerate(options)]}


NHL_LINES = {"lines": [
    _line(16, [("1", 2.25, 2.18), ("2", 1.67, 1.70)], line_id=1),
    _line(48, [("Local", 1.48, 1.45), ("Visitante", 2.70, 2.80)], "1.5", 2),
    _line(45, [("Menos de", 1.78, 1.83), ("Más de", 1.98, 2.00)], "6", 3),
    _line(45, [("Menos de", 2.00, 1.98), ("Más de", 1.83, 1.85)], "6.5", 4),
    _line(45, [("Menos de", 2.65, 2.60), ("Más de", 1.45, 1.48)], "7", 5)],
    "bookmakers": [{"id": 4, "name": "BWIN"}]}


def test_inverted_total_labels_are_corrected_by_coherence():
    """365Scores llama «Menos de» a la primera opción aunque lleve el precio de «más de»: con sus textos, más de 7 sería
    más probable que más de 6. Solo la línea 7 se puede leer; 6 y 6,5 admiten las dos lecturas y quedan fuera, contadas."""
    from sports.reference_odds import parse_lines

    d = parse_lines(load_sport("nhl"), NHL_LINES)
    over = d[(d["family"] == "total") & (d["side"] == "over")].set_index("line")
    assert list(over.index) == [7.0] and over.loc[7.0, "odds"] == 2.65 and over.loc[7.0, "fair"] < 0.4
    assert d.attrs["totals_left_out"] == 2


def test_ambiguous_totals_are_dropped():
    from sports.reference_odds import parse_lines

    one = {"lines": [NHL_LINES["lines"][0], NHL_LINES["lines"][3]], "bookmakers": NHL_LINES["bookmakers"]}
    assert set(parse_lines(load_sport("nhl"), one)["family"]) == {"moneyline"}
    assert parse_lines(load_sport("nhl"), {}).empty


def test_spread_line_and_opening_price():
    from sports.reference_odds import parse_lines

    d = parse_lines(load_sport("nhl"), NHL_LINES)
    sp = d[d["family"] == "spread"].set_index("side")
    assert sp.loc["home", "line"] == 1.5 and sp.loc["away", "line"] == -1.5
    ml = d[d["family"] == "moneyline"].set_index("side")
    assert ml.loc["home", "odds"] == 2.25 and ml.loc["home", "opening"] == 2.18
    assert ml["fair"].sum() == pytest.approx(1.0) and set(d["house"]) == {"bwin"}


def test_consensus_counts_providers_not_houses():
    from sports.reference_odds import consensus

    kambi = pd.DataFrame([dict(house=h, family="moneyline", scope="game", side="home", line=np.nan, participant=None,
                               fair=f, odds=2.0) for h, f in (("rsico", .50), ("betplay", .52))])
    ref = pd.DataFrame([dict(house="bwin", family="moneyline", scope="game", side="home", line=np.nan, participant=None,
                             fair=.45, odds=2.1)])
    r = consensus(pd.concat([kambi, ref])).iloc[0]
    assert r["consensus"] == pytest.approx((.51 + .45) / 2) and r["n_providers"] == 2
    alone = consensus(kambi).iloc[0]
    assert alone["n_providers"] == 1 and alone["consensus"] == pytest.approx(.51)


def test_reference_request_sends_the_country():
    """Sin `userCountryId` 365Scores responde 200 con cero cuotas: la segunda casa salía siempre «sin dato»."""
    from sports.reference_odds import fetch

    class Client:
        def get_json(self, url, params=None):
            assert url.endswith("/bets/lines/") and params["userCountryId"] == 109 and params["games"] == 5
            return 200, NHL_LINES

    assert not fetch(load_sport("nhl"), 5, Client()).empty


def test_reference_prices_are_stored_with_opening(sport_dbs, monkeypatch):
    from sports.odds_store import read_snapshots, save_snapshot
    from sports.reference_odds import parse_lines

    cfg = load_sport("nhl")
    kambi = pd.DataFrame([dict(house="rsico", event_id=1, offer_id=1, family="moneyline", scope="game", includes_ot=True,
                               includes_so=True, side="home", line=np.nan, odds=2.3, fair=.42, overround=.05,
                               participant=None, label_en="Moneyline")])
    odds = SimpleNamespace(status="ok", by_house=kambi, reference=parse_lines(cfg, NHL_LINES),
                           fetched_at=pd.Timestamp("2026-12-21T15:00Z"))
    assert save_snapshot(cfg, 5, "2026-12-22T00:00Z", odds) == 1 + 6 + 6      # bwin: ganador, hándicap y el total legible (7)
    s = read_snapshots(cfg, 5)
    assert set(s["house"]) == {"rsico", "bwin", "bwin:apertura"} and s["fetched_at"].notna().all()
    first = s[(s["house"] == "bwin:apertura") & (s["family"] == "moneyline") & (s["side"] == "home")].iloc[0]
    assert first["odds"] == 2.18 and pd.isna(first["fair"])
