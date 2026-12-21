"""Portero de NHL desde la página pública del día y tabla de procedencia de los datos."""
import json

import pandas as pd
import pytest
import requests

from core import template
from sports.hockey import goalies, starters

START = pd.Timestamp("2027-01-20T00:30:00Z")
HOME, AWAY = 11, 22


def _side(side, team, name, strength, at="2027-01-19T16:00:00Z", by="Prensa"):
    return {f"{side}TeamName": team, f"{side}GoalieName": name, f"{side}NewsStrengthName": strength,
            f"{side}NewsCreatedAt": at, f"{side}NewsSourceName": by}


def _page(*games):
    data = {"props": {"pageProps": {"data": list(games)}}}
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></html>'


def _game(home=("Boston Bruins", "Jeremy Swayman", "Confirmed"), away=("St Louis Blues", "Joel Hofer", "Confirmed"), start=START, **kw):
    return {"dateGmt": start.isoformat(), **_side("home", *home, **kw), **_side("away", *away, **kw)}


def _pg(extra=()):
    rows = [(HOME, 1, "Jeremy Swayman"), (HOME, 2, "Joonas Korpisalo"), (AWAY, 3, "Jordan Binnington"), (AWAY, 4, "Joel Hofer"), *extra]
    return pd.DataFrame([dict(team_id=t, player_id=p, name=n, start_utc=pd.Timestamp("2027-01-10") + pd.Timedelta(days=i), started=1,
                              saves=27, shots_against=30, is_goalie=1, in_model=1) for i, (t, p, n) in enumerate(rows)])


def _view(**kw):
    return {"home": {"id": HOME, "name": "Boston Bruins"}, "away": {"id": AWAY, "name": "St. Louis Blues"}, "start_utc": START,
            "goalies": {"home": None, "away": None}, **kw}


@pytest.fixture(autouse=True)
def _no_memory(monkeypatch):
    monkeypatch.setattr(starters, "_CACHE", {})


def _fill(*games, view=None, pg=None):
    return starters.fill(view or _view(), _pg() if pg is None else pg, lambda date: _page(*games))["goalies"]


def test_confirmed_goalies_are_taken_with_their_source():
    g = _fill(_game())
    assert (g["home"]["player_id"], g["away"]["player_id"]) == (1, 4)
    assert {x["status"] for x in g.values()} == {"confirmado"} and g["home"]["source"] == "Daily Faceoff" and g["home"]["by"] == "Prensa"


def test_page_is_asked_by_new_york_date_once():
    asked = []
    for _ in range(3):
        starters.fill(_view(), _pg(), lambda d: asked.append(d) or _page(_game()))
    assert asked == ["2027-01-19"]


@pytest.mark.parametrize("strength,at", [("Likely", "2027-01-19T16:00:00Z"), (None, "2027-01-19T16:00:00Z"),
                                         ("Confirmed", "2027-01-15T16:00:00Z"), ("Confirmed", None), ("Confirmed", "2027-01-20T05:00:00Z")])
def test_anything_else_is_only_probable(strength, at):
    g = _fill(_game(home=("Boston Bruins", "Jeremy Swayman", strength), at=at))
    assert g["home"]["status"] == "probable"


def test_official_lineup_wins():
    g = _fill(_game(), view=_view(goalies={"home": {"player_id": 2, "status": "confirmado"}, "away": None}))
    assert g["home"] == {"player_id": 2, "status": "confirmado"} and g["away"]["player_id"] == 4


def test_unknown_goalie_or_other_match_stays_without_data():
    assert _fill(_game(home=("Boston Bruins", "Portero Nuevo", "Confirmed")))["home"] is None
    assert _fill(_game(start=START + pd.Timedelta(days=1)))["home"] is None
    assert _fill(_game(home=("St Louis Blues", "Joel Hofer", "Confirmed"), away=("Boston Bruins", "Jeremy Swayman", "Confirmed")))["home"] is None


def test_goalie_whose_number_changed_uses_the_latest():
    assert _fill(_game(), pg=_pg(extra=[(HOME, 901, "Jeremy Swayman")]))["home"]["player_id"] == 901


def test_refusal_or_new_page_format_leaves_no_data_and_does_not_insist():
    asked = []

    def refuse(date):
        asked.append(date)
        raise requests.HTTPError("403")

    for _ in range(2):
        assert starters.fill(_view(), _pg(), refuse)["goalies"] == {"home": None, "away": None}
    assert len(asked) == 1
    assert starters.parse("<html></html>") == [] and starters.parse(_page().replace('"data"', '"otro"')) == []


def test_block_shows_source_and_only_confirmed_enables_selections():
    from sports.dossier import _goalie_block

    g = _fill(_game(away=("St Louis Blues", "Joel Hofer", "Likely")))
    r = {s: goalies.report(_pg(), t, START, g[s]) for s, t in (("home", HOME), ("away", AWAY))}
    text = "\n".join(_goalie_block(r, "Boston Bruins", "St. Louis Blues"))
    assert "Daily Faceoff (Prensa, 19/01 11:00)" in text and "no hay selecciones" in text
    r["away"]["status"] = "confirmado"
    assert "no hay selecciones" not in "\n".join(_goalie_block(r, "Boston Bruins", "St. Louis Blues"))


def test_every_file_says_where_data_comes_from_and_what_it_lacks():
    text = "\n".join(template.sources([("Cuotas", "Rushbet", "20/01 10:00")]))
    assert "| Cuotas | Rushbet | 20/01 10:00 |" in text and "NO está en el archivo" in text and "clima" in text
    assert "sección 2" in template.PROMPT and "nunca suben una probabilidad" in template.PROMPT and "clima" in template.PROMPT
