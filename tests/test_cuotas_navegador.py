"""La casa no atiende al servidor (410): las cuotas las trae el navegador de quien usa la app."""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlsplit

import pytest
import requests

from analysis import odds
from core import browser_fetch
from sports import odds as sport_odds
from sports.config import load_sport

KICK = datetime(2027, 2, 6, 19, 30, tzinfo=timezone.utc)
SEEN = datetime(2027, 2, 6, 15, 0, tzinfo=timezone.utc)


def _event(i, home, away, start=KICK):
    return {"id": i, "name": f"{home} - {away}", "homeName": home, "awayName": away, "start": f"{start:%Y-%m-%dT%H:%M:%SZ}",
            "state": "NOT_STARTED"}


OFFER = {"betOffers": [{"id": 1, "criterion": {"englishLabel": "Full Time", "label": "Resultado Final"},
                        "betOfferType": {"englishName": "Match"},
                        "outcomes": [{"id": n, "type": t, "odds": o, "status": "OPEN"}
                                     for n, (t, o) in enumerate((("OT_ONE", 1750), ("OT_CROSS", 3700), ("OT_TWO", 4600)))]}]}
GROUPS = {"group": {"groups": [{"termKey": "football", "groups": [{"name": "Portugal", "termKey": "portugal"}]}]}}


class House:
    """Kambi de mentira: `server` = código para el servidor; al navegador le responde siempre con datos."""

    def __init__(self, server=410, browser=200):
        self.server, self.browser, self.hits = server, browser, []

    def get(self, url, params=None, **_):
        self.hits.append(url)
        house = self

        class Response:
            status_code = house.server if not isinstance(house.server, dict) else next(
                (c for part, c in house.server.items() if part in url), 200)

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise requests.HTTPError(str(self.status_code), response=self)

            def json(self):
                return house.data(url)
        return Response()

    @staticmethod
    def data(url):
        if "group.json" in url:
            return GROUPS
        if "/betoffer/event/" in url:
            return OFFER
        if "/portugal/" in url:
            return {"events": [{"event": _event(77, "Vitória SC", "Rio Ave")}]}
        return {"events": [{"event": _event(5, "Otro", "Partido")}]}

    def answer(self, urls):
        return {u: {"status": self.browser, "body": json.dumps(self.data(u)) if self.browser == 200 else ""} for u in urls}


@pytest.fixture
def house(monkeypatch):
    h = House()
    monkeypatch.setattr(odds, "RETRY_WAITS_S", (0.0, 0.0))
    monkeypatch.setattr(odds, "_REGIONS", {"at": None, "names": {}})
    monkeypatch.setattr(odds.requests, "get", h.get)
    return h


def _ask():
    return odds.get_odds("Vitória SC", "Rio Ave", KICK, competition="Portugal, Primeira Liga")


def _rounds(house, ask, limit=5):
    """Lo que hace la app: repetir hasta que no falte ninguna respuesta."""
    got = {}
    for n in range(limit):
        with browser_fetch.using(got, SEEN) as asker:
            result = ask()
        if not asker.wanted:
            return result, n
        got.update(browser_fetch.accept(asker.wanted, house.answer(asker.wanted)))
    raise AssertionError(f"no termina: {asker.wanted}")


# --- bloqueo del servidor

def test_410_is_not_retried_and_is_remembered(house, monkeypatch):
    for _ in range(3):
        with pytest.raises(odds.KambiError) as e:
            odds.kambi_json("https://casa/listView/football.json", {})
        assert e.value.code == 410
    assert len(house.hits) == 1 and odds.server_blocked()
    monkeypatch.setitem(odds._BLOCK, "at", odds._BLOCK["at"] - odds.BLOCK_TTL_S - 1)      # una hora después se vuelve a probar
    assert not odds.server_blocked()


def test_closed_match_does_not_block_the_house(house):
    with pytest.raises(odds.KambiError):
        odds.fetch_event_raw("rsico", 1)
    assert not odds.server_blocked()


@pytest.mark.parametrize("code", [403, 404, 429])
def test_other_refusals_are_not_sent_to_the_browser(house, code):
    house.server = code
    odds.check_server()
    assert not odds.server_blocked() and len(house.hits) == 1


# --- consulta por el navegador

def test_football_by_browser_equals_direct_query(house):
    house.server = 200
    direct = _ask()
    assert direct.status == "ok"
    house.hits.clear()
    res, rounds = _rounds(house, _ask)
    assert res.status == "ok" and rounds <= 3 and house.hits == [] and res.missing == {}
    assert set(res.odds["house"]) == {"Rushbet", "BetPlay"}
    assert res.odds.drop(columns="fetched_at", errors="ignore").equals(direct.odds.drop(columns="fetched_at", errors="ignore"))
    assert res.fetched_at == SEEN                                  # la hora es la de la consulta, no la del cálculo


def test_nhl_by_browser(house, sport_json, monkeypatch):
    data = {"listView": sport_json("kambi_nhl_listview.json"), "rsico/betoffer": sport_json("kambi_nhl_event_rsico.json"),
            "betplay/betoffer": sport_json("kambi_nhl_event_betplay.json")}
    monkeypatch.setattr(House, "data", staticmethod(lambda url: next(v for k, v in data.items() if k in url)))
    ev = next(e["event"] for e in data["listView"]["events"] if e["event"]["state"] == "NOT_STARTED")
    res, _ = _rounds(house, lambda: sport_odds.get_sport_odds(load_sport("nhl"), ev["homeName"], ev["awayName"],
                                                                 datetime.fromisoformat(ev["start"].replace("Z", "+00:00"))))
    assert res.status == "ok" and res.fetched_at == SEEN and set(res.raw["responses"]) == {"rsico", "betplay"} and house.hits == []


def test_browser_failure_ends_and_says_why(house):
    house.browser = 0
    res, _ = _rounds(house, _ask)
    assert res.status == "sin_respuesta" and "navegador" in odds.missing_text(res)
    house.browser = 429
    res, _ = _rounds(house, _ask)
    assert "429" in odds.missing_text(res)


def test_only_what_was_asked_is_accepted():
    good, bad = "https://a/1", "https://a/2"
    out = browser_fetch.accept([good, bad], {good: {"status": 200, "body": "{}", "x": 1}, bad: "texto", "https://otra": {"status": 200, "body": "{}"}})
    assert out == {good: {"status": 200, "body": "{}"}, bad: {"status": 0, "body": ""}}
    assert browser_fetch.accept([good], None) == {good: {"status": 0, "body": ""}}


def test_unreadable_answer_is_a_failure():
    url = "https://casa/x.json"
    with browser_fetch.using({url: {"status": 200, "body": "<html>"}}):
        with pytest.raises(odds.KambiError, match="ilegible"):
            odds.kambi_json(url, {})


def test_browser_data_stays_in_its_session(house):
    _rounds(house, _ask)
    assert odds._REGIONS == {"at": None, "names": {}} and browser_fetch.current() is None


def test_every_address_is_one_the_page_accepts(house):
    from pathlib import Path

    from ui import browser_odds

    page = (Path(browser_odds.__file__).parent / "browser_odds_component" / "index.html").read_text(encoding="utf-8")
    host = page.split('const HOST = "')[1].split('"')[0]
    with browser_fetch.using({}) as asker:
        _ask()
        sport_odds.fetch_list(load_sport("nba"), "betplay")
        sport_odds.fetch_event("rsico", 9)
    assert len(asker.wanted) >= 5 and all(u.startswith(host) for u in asker.wanted)
    assert dict(parse_qsl(urlsplit(asker.wanted[0]).query)) == odds.PARAMS and 'credentials: "omit"' in page


# --- pantalla

def _screen():
    import streamlit as st

    from tests.test_cuotas_navegador import _ask
    from ui import browser_odds

    if not browser_odds.ready("p", _ask):
        st.stop()
    with browser_odds.context("p"):
        r = _ask()
    st.write(f"fin {r.status}")


def _texts(at):
    return " ".join([x.value for x in at.markdown] + [x.value for x in at.info])


@pytest.fixture
def screen(house, monkeypatch):
    from streamlit.testing.v1 import AppTest

    from ui import browser_odds

    calls = []
    monkeypatch.setattr(browser_odds, "_component", lambda urls, key, default: calls.append((key, urls)) or screen_answer["value"](urls))
    screen_answer = {"value": lambda urls: None}
    return AppTest.from_function(_screen, default_timeout=20), calls, screen_answer


def test_screen_waits_then_calculates(screen, house):
    at, calls, answer = screen
    at.run()
    assert "desde tu navegador" in _texts(at) and "fin" not in _texts(at)
    answer["value"] = house.answer
    at.run()
    assert "fin ok" in _texts(at) and not at.exception
    assert len({k for k, _ in calls}) >= 2                          # cada ronda es un componente nuevo


def test_screen_can_go_on_without_new_odds(screen):
    at, _, _ = screen
    at.run()
    at.button[0].click().run()
    assert "fin sin_respuesta" in _texts(at) and not at.exception


def test_screen_does_not_use_the_browser_if_the_house_answers(screen, house):
    at, calls, _ = screen
    house.server = 200
    at.run()
    assert "fin ok" in _texts(at) and calls == []


def test_answers_expire(screen, house, monkeypatch):
    from ui import browser_odds

    at, calls, answer = screen
    answer["value"] = house.answer
    at.run()
    n = len(calls)
    at.run()
    assert len(calls) == n                                          # menos de 5 minutos: no se vuelve a preguntar
    monkeypatch.setattr(browser_odds, "TTL_S", -1.0)
    answer["value"] = lambda urls: None
    at.run()
    assert len(calls) > n and "desde tu navegador" in _texts(at)


def test_browser_component_fetches_one_by_one_and_stops_on_429():
    from pathlib import Path

    html = (Path(__file__).resolve().parent.parent / "ui" / "browser_odds_component" / "index.html").read_text(encoding="utf-8")
    assert "Promise.all" not in html                       # nada en paralelo
    assert "GAP_MS = 700" in html and "status === 429" in html
