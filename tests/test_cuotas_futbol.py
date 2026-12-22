"""Cuotas de fútbol que no aparecían: lista general de ~24 horas, nombres distintos y fallos de red sin reintento."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
import requests

from analysis import odds

KICK = datetime(2026, 12, 21, 20, 0, tzinfo=timezone.utc)


def _ev(i, home, away, start="2026-12-21T20:00:00Z"):
    return {"id": i, "name": f"{home} - {away}", "homeName": home, "awayName": away, "start": start, "state": "NOT_STARTED"}


OFFER = {"betOffers": [{"id": 1, "criterion": {"englishLabel": "Full Time", "label": "Resultado Final"},
                        "betOfferType": {"englishName": "Match"},
                        "outcomes": [{"id": n, "type": t, "odds": o, "status": "OPEN"}
                                     for n, (t, o) in enumerate((("OT_ONE", 2000), ("OT_CROSS", 3300), ("OT_TWO", 3800)))]}]}


class _Resp:
    def __init__(self, status=200, payload=None):
        self.status_code, self._payload = status, payload or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(odds, "RETRY_WAITS_S", (0.0, 0.0))
    monkeypatch.setattr(odds, "_REGIONS", {"at": None, "names": {}})


# --- lista completa del país

def test_match_beyond_general_list_is_found_in_country_list():
    asked = []

    def region(op, path):
        asked.append((op, path))
        return [_ev(9, "Real Madrid", "Getafe", "2027-01-03T20:00:00Z")]

    res = odds.get_odds("Real Madrid", "Getafe", datetime(2027, 1, 3, 20, tzinfo=timezone.utc), competition="España, LaLiga",
                        list_fetcher=lambda op: [_ev(1, "Chelsea", "Aston Villa")], region_fetcher=region,
                        regions_fetcher=lambda: {"espana": "spain"}, offers_fetcher=lambda op, i: OFFER)
    assert res.status == "ok" and res.event_id == 9
    assert set(res.odds["house"]) == {"Rushbet", "BetPlay"} and res.missing == {}
    assert asked == [("rsico", "spain"), ("betplay", "spain")]


@pytest.mark.parametrize("competition,expected", [
    ("España, LaLiga", "spain"), ("Arabia Saudita, First Division", "saudi_arabia"), ("UEFA Champions League", "champions_league"),
    ("Sudán, Premier League", None), ("LaLiga", None), (None, None)])
def test_region_of_competition(competition, expected):
    names = {"espana": "spain", "arabia saudi": "saudi_arabia", "champions league": "champions_league"}
    assert odds.region_of(competition, names) == expected


# --- nombres distintos para el mismo partido

@pytest.mark.parametrize("home,away,k_home,k_away", [
    ("Athletic Club", "Real Betis", "Athletic Bilbao", "Real Betis"),
    ("Celta de Vigo", "RC Deportivo", "Celta Vigo", "Deportivo A Coruña"),
    ("N.E.C. Nijmegen", "Benfica", "NEC Nijmegen", "Benfica"),
    ("Sunderland Sub21", "Fulham Sub21", "Sunderland U21", "Fulham Sub-21"),
    ("Wolfsburg (F)", "Union Berlin (W)", "VfL Wolfsburg (F)", "1. FC Union Berlin (F)")])
def test_same_match_with_other_names(home, away, k_home, k_away):
    found, _, _ = odds.match_event([_ev(3, k_home, k_away)], home, away, KICK)
    assert found and found["id"] == 3


@pytest.mark.parametrize("home,away,k_home,k_away", [
    ("Real Madrid", "LASK Linz", "Real Madrid", "LASK"), ("Viking", "PSV Eindhoven", "Viking Stavanger", "PSV Eindhoven"),
    ("SC Braga", "Viseu", "S.C. Braga", "Académico Viseu"), ("AS Marsa", "Club Africain Tunis", "AS de la Marsa", "Club Africain")])
def test_exact_kickoff_in_same_country_accepts_shorter_name(home, away, k_home, k_away):
    others = [_ev(1, "Otro", "Distinto")]
    assert odds.match_in_region(others + [_ev(3, k_home, k_away)], home, away, KICK)["id"] == 3


@pytest.mark.parametrize("home,away,k_home,k_away,start", [
    ("Manchester United", "Sheffield Wednesday", "Manchester City", "Sheffield United", "2026-12-21T20:00:00Z"),
    ("Real Madrid", "Getafe", "Real Madrid Castilla", "Getafe", "2026-12-21T20:00:00Z"),
    ("Barcelona", "Getafe", "Barcelona Atletic", "Getafe B", "2026-12-21T20:00:00Z"),
    ("Barcelona", "Real Betis", "Barcelona (F)", "Real Betis (F)", "2026-12-21T20:00:00Z"),
    ("Luton", "Arsenal", "Luton Town", "Arsenal U21", "2026-12-21T20:00:00Z"),
    ("Viking", "PSV Eindhoven", "Viking Stavanger", "PSV Eindhoven", "2026-12-21T21:00:00Z"),
    ("PAOK", "Larissa", "Olympiakos", "Larissa", "2026-12-21T20:00:00Z")])
def test_region_match_never_picks_another_team(home, away, k_home, k_away, start):
    assert odds.match_in_region([_ev(3, k_home, k_away, start)], home, away, KICK) is None


def test_region_match_refuses_when_two_events_fit():
    assert odds.match_in_region([_ev(3, "Viking Stavanger", "PSV"), _ev(4, "Viking FK", "PSV Eindhoven")], "Viking",
                                "PSV Eindhoven", KICK) is None


# --- fallos de red

def test_timeout_is_retried(monkeypatch):
    calls = []

    def get(url, **k):
        calls.append(url)
        if len(calls) < 3:
            raise requests.ConnectTimeout("lento")
        return _Resp(payload={"events": [{"event": _ev(1, "A", "B")}]})

    monkeypatch.setattr(odds.requests, "get", get)
    assert len(odds.fetch_event_list("rsico")) == 1 and len(calls) == 3


@pytest.mark.parametrize("code", [403, 429, 404])
def test_refusal_is_not_retried(monkeypatch, code):
    calls = []
    monkeypatch.setattr(odds.requests, "get", lambda url, **k: calls.append(url) or _Resp(code))
    with pytest.raises(odds.KambiError) as err:
        odds.fetch_event_list("rsico")
    assert len(calls) == 1 and err.value.code == code


def test_no_response_says_why():
    def refused(op):
        raise odds.KambiError("límite de consultas (429)", 429)

    res = odds.get_odds("A", "B", KICK, list_fetcher=refused)
    assert res.status == "sin_respuesta" and res.missing == {"Rushbet": "límite de consultas (429)", "BetPlay": "límite de consultas (429)"}


def test_one_house_down_keeps_the_other_and_names_it():
    def offers(op, i):
        if op == "betplay":
            raise odds.KambiError("tiempo de espera agotado")
        return OFFER

    res = odds.get_odds("Real Madrid", "Getafe", KICK, list_fetcher=lambda op: [_ev(1, "Real Madrid", "Getafe")], offers_fetcher=offers)
    assert res.status == "ok" and set(res.odds["house"]) == {"Rushbet"}
    assert res.missing == {"BetPlay": "tiempo de espera agotado"}


# --- última cuota guardada

def _snapshot(hours_ago, now):
    t = (now - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S")
    return pd.DataFrame([{"house": "Rushbet", "market_key": k, "odd": o, "fetched_at": t}
                         for k, o in (("ft.1x2.1", 2.0), ("ft.1x2.X", 3.3), ("ft.1x2.2", 3.8))])


def test_recent_saved_odds_replace_a_failed_request():
    now = KICK - timedelta(hours=10)
    failed = odds.OddsResult("sin_respuesta", missing={"Rushbet": "x", "BetPlay": "x"})
    res = odds.use_saved(failed, _snapshot(2, now), KICK, now)
    assert res.status == "ok" and res.saved and res.missing == failed.missing and len(res.odds) == 3
    assert res.fetched_at == now - timedelta(hours=2)


def test_old_saved_odds_are_not_used():
    now = KICK - timedelta(hours=2)                       # a menos de 3 h del inicio solo valen 30 minutos
    failed = odds.OddsResult("sin_respuesta")
    assert odds.use_saved(failed, _snapshot(1, now), KICK, now) is failed
    assert odds.use_saved(failed, pd.DataFrame(), KICK, now) is failed


# --- lo que ve el usuario

def test_reason_reaches_screen_and_dossier():
    from types import SimpleNamespace

    from analysis.dossier import _odds_reason
    from ui.components import odds_status_text

    failed = SimpleNamespace(odds=odds.OddsResult("sin_respuesta", missing={"Rushbet": "límite de consultas (429)"}),
                             is_scheduled=True, settings=SimpleNamespace(fetch_odds=True, odds_event_id=None))
    assert "Rushbet: límite de consultas (429)" in _odds_reason(failed)
    assert "Rushbet: límite de consultas (429)" in odds_status_text(failed)
    now = datetime.now(timezone.utc)
    ok = odds.use_saved(failed.odds, _snapshot(1, now), now + timedelta(hours=10), now)
    failed.odds = ok
    assert "última cuota guardada" in odds_status_text(failed)


def test_other_sports_retry_too(monkeypatch):
    from sports import odds as sport_odds
    from sports.config import load_sport

    calls = []

    def get(url, **k):
        calls.append(url)
        if len(calls) == 1:
            raise requests.ConnectTimeout("lento")
        return _Resp(payload={"events": [{"event": _ev(1, "A", "B")}]})

    monkeypatch.setattr(odds.requests, "get", get)
    assert len(sport_odds.fetch_list(load_sport("nba"), "rsico")) == 1 and len(calls) == 2


# --- segunda medición con partidos reales

def test_country_tag_is_not_esports():
    path = [{"termKey": "football"}, {"termKey": "qatar"}, {"termKey": "stars_cup"}]
    real = dict(_ev(5, "Lusail", "Al Gharafa (QAT)"), path=path)
    assert odds.match_in_region([real], "Lusail Sports Club", "Al Gharafa", KICK)["id"] == 5
    esports = dict(_ev(6, "Lusail", "Al Gharafa"), path=[{"termKey": "football"}, {"termKey": "esports_football"}])
    assert odds.match_in_region([esports], "Lusail Sports Club", "Al Gharafa", KICK) is None
    assert odds.match_event([_ev(7, "Lusail (Tommy)", "Al Gharafa (Kray)")], "Lusail", "Al Gharafa", KICK)[0] is None


@pytest.mark.parametrize("home,away,k_home,k_away", [
    ("Ayr Utd", "Morton", "Ayr United", "Greenock Morton"), ("Kifisia", "Kalamata", "Kifisias", "PS PAE Kalamata"),
    ("Zulfi Club", "Al-Akhdoud", "Al-Zulfi FC", "Al Akhdood"),
    ("Wolves Sub21", "Derby Sub21", "Wolverhampton Wanderers Sub-21", "Derby County U21")])
def test_spelling_variants_in_region(home, away, k_home, k_away):
    assert odds.match_in_region([_ev(3, k_home, k_away)], home, away, KICK)["id"] == 3


# --- sección 1: pausa entre consultas a la casa y parada de 15 minutos ante 429 ---

def test_kambi_429_blocks_following_requests(monkeypatch):
    calls = []
    monkeypatch.setattr(odds.requests, "get", lambda url, **k: calls.append(url) or _Resp(429))
    with pytest.raises(odds.KambiError):
        odds.kambi_json("https://x/listView/football.json", {})
    with pytest.raises(odds.KambiError, match="429") as err:
        odds.kambi_json("https://x/group.json", {})
    assert len(calls) == 1 and err.value.code == 429


def test_kambi_pauses_between_requests(monkeypatch):
    import sports.http as http

    sleeps = []
    monkeypatch.setattr(http, "SLEEP", sleeps.append)
    monkeypatch.setattr(http, "JITTER", lambda a, b: 0.0)
    monkeypatch.setattr(http, "CLOCK", lambda: 10.0)
    monkeypatch.setattr(odds.requests, "get", lambda url, **k: _Resp(payload={"events": []}))
    odds.kambi_json("https://x/a.json", {})
    odds.kambi_json("https://x/b.json", {})
    assert sleeps == [odds.PAUSE_S] and odds.PAUSE_S >= 1.0


def test_kambi_429_does_not_send_the_app_to_the_browser(monkeypatch):
    monkeypatch.setattr(odds.requests, "get", lambda url, **k: _Resp(429))
    with pytest.raises(odds.KambiError):
        odds.kambi_json("https://x/listView/football.json", {})
    assert not odds.server_blocked()          # el navegador es para el 410 de centros de datos, no para saltar un 429


def test_waiting_query_is_not_sent_after_a_429(monkeypatch):
    """Dos sesiones preguntan a la vez a la casa: el 429 de la primera detiene a la que esperaba turno."""
    import threading
    import time

    asking, sent, codes = threading.Event(), [], []

    def get(url, **k):
        sent.append(url)
        asking.set()
        time.sleep(0.3)
        return _Resp(429)

    def ask():
        try:
            odds.fetch_event_list("rsico")
        except odds.KambiError as exc:
            codes.append(exc.code)

    monkeypatch.setattr(odds.requests, "get", get)
    first = threading.Thread(target=ask)
    first.start()
    asking.wait(5)
    ask()
    first.join(5)
    assert len(sent) == 1 and codes == [429, 429]
