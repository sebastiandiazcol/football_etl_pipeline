"""Mercados imposibles, cuotas guardadas, reintento ante fallos pasajeros y datos de fuera de los 90 minutos."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from analysis import odds as O
from core import market, quality as Q

KICK = datetime(2027, 2, 14, 20, 0, tzinfo=timezone.utc)


def _snapshot(prices: dict, house="Rushbet"):
    return pd.DataFrame([dict(house=house, market_key=k, odd=o, fetched_at="2027-02-14T17:00:00") for k, o in prices.items()])


def _fair(prices):
    return O.odds_from_snapshot(_snapshot(prices), KICK).odds.set_index("market_key")["fair_market"]


@pytest.mark.parametrize("fam", ["win_to_nil", "clean_sheet"])
def test_two_teams_same_bet_are_not_opposite_outcomes(fam):
    assert _fair({f"ft.{fam}.home": 2.9, f"ft.{fam}.away": 5.5}).isna().all()


def test_saved_market_without_every_outcome_has_no_probability():
    assert _fair({"ft.1x2.1": 1.5, "ft.1x2.2": 2.4}).isna().all()                     # falta el empate, aunque la suma parezca válida
    assert _fair({"count.corners_1x2.1": 1.6, "count.corners_1x2.2": 2.5}).isna().all()
    assert _fair({"ft.1x2.1": 2.0, "ft.1x2.X": 3.4, "ft.1x2.2": 4.0}).sum() == pytest.approx(1)
    assert _fair({"ft.dc.1X": 1.25, "ft.dc.12": 1.3, "ft.dc.X2": 1.9}).sum() == pytest.approx(2)


@pytest.mark.parametrize("odds,ok", [((1.9, 1.9), True), ((3.0, 5.0), False), ((1.1, 1.1), False), ((2.0, 2.0), True)])
def test_impossible_sum_never_gets_a_probability(odds, ok):
    fair = _fair({"ft.ou.2.5.over": odds[0], "ft.ou.2.5.under": odds[1]})
    assert fair.notna().all() == ok
    assert market.valid_sum(sum(1 / o for o in odds)) == ok


def test_us_market_with_impossible_sum_has_no_probability():
    from sports import odds as SO

    d = pd.DataFrame([dict(house="rsico", offer_id=i, side=s, odds=o) for i, (a, b) in enumerate(((1.9, 1.95), (3.2, 4.0)))
                      for s, o in (("over", a), ("under", b))])
    assert SO.devig(d)["fair"].notna().tolist() == [True, True, False, False]


def test_quality_removes_a_price_above_its_own_probability():
    row = dict(label="x", model=0.40, fair=0.60, odds=2.5, w=0.15, mix=0.57, value=0.425, cost=-0.5, sample=40, ci90=(.3, .5),
               column="CON VALOR", failed_value=[], failed_fun=[])
    now = KICK - timedelta(hours=5)
    q, rows = Q.review(Q.Checks(start_utc=KICK, has_odds=True, odds_fetched_at=now, lineup="oficial", providers=2), [row], now)
    assert rows[0]["column"] is None and q.excluded[0]["reason"] == market.BAD_MARKET


@pytest.mark.parametrize("hours,age_min,blocked", [(5, 65, False), (2, 45, True), (2, 20, False), (30, 400, True)])
def test_odds_expire_sooner_near_kickoff(hours, age_min, blocked):
    now = KICK - timedelta(hours=hours)
    q, _ = Q.review(Q.Checks(start_utc=KICK, has_odds=True, odds_fetched_at=now - timedelta(minutes=age_min)), [], now)
    assert any("cuotas de hace" in e for e in q.essential) == blocked


def test_failed_query_is_a_quality_reason():
    from analysis.selection_football import _odds_note

    saved = O.OddsResult("ok", 1, "x", 1.0, [], pd.DataFrame(), KICK, saved=True, missing={"BetPlay": "error 410 de la casa"})
    assert "guardadas a las 15:00" in _odds_note(saved) and "410" in _odds_note(saved)
    assert _odds_note(O.OddsResult("ok", 1, "x", 1.0, [], pd.DataFrame(), KICK)) is None
    q, _ = Q.review(Q.Checks(start_utc=KICK, has_odds=True, odds_fetched_at=KICK - timedelta(hours=5), lineup="oficial", providers=2,
                             odds_note="la consulta falló"), [], KICK - timedelta(hours=5))
    assert q.level == "MEDIA" and "la consulta falló" in q.reasons


def test_server_error_is_retried(monkeypatch):
    import requests

    calls = []

    class R:
        def __init__(self, code):
            self.status_code = code

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(response=self)

        def json(self):
            return {"ok": 1}

    monkeypatch.setattr(O, "RETRY_WAITS_S", (0.0, 0.0))
    monkeypatch.setattr(O.requests, "get", lambda *a, **k: calls.append(1) or R(503 if len(calls) < 3 else 200))
    assert O.kambi_json("u", {}) == {"ok": 1} and len(calls) == 3


def test_extra_time_and_shootout_are_not_match_shots():
    from analysis.shot_profile import match_stats
    from transform.bronze_to_silver import BronzeToSilverETL

    events = [dict(competitorNum=1, status=s, subType=t, xg=x, time="10'", outcome={"name": "Gol"})
              for s, t, x in ((6, 1, "0.20"), (8, 9, "0.79"), (174, 1, "0.50"), (11, 9, "0.79"), (8, 1, "-"))]
    st = match_stats({"game": {"chartEvents": {"events": events}}}, True)
    assert st["npxg_for"] == 0.2 and st["penalties_for"] == 1
    shots = BronzeToSilverETL._parse_shotmap(None, 1, events, 10, 20, {})
    assert [s["xg"] for s in shots] == [0.20, 0.79, None]                               # «-» es sin dato, nunca 0


def test_round_is_not_shown_for_every_cup_match():
    from analysis.context import competition_tier, short_competition_name

    assert short_competition_name("Alemania, DFB-Pokal - Octavos de final") == "DFB-Pokal"
    assert competition_tier("Alemania, DFB-Pokal - Octavos de final") == 2


def test_players_off_the_published_list_leave_the_table():
    from analysis.dossier import _split_unlisted

    p = pd.DataFrame([dict(player_id=i, player_name=f"J{i}", team_id=7, minutes=90) for i in (1, 12, 99)] + [dict(player_id=50, player_name="R", team_id=8, minutes=90)])
    block = dict(team_id=7, _ids=dict(starting=list(range(1, 12)), substitute=list(range(12, 20)), missing=[], doubtful=[]))
    kept, out = _split_unlisted(p, {"home": block, "away": dict(team_id=8, _ids=dict(starting=[1], substitute=[]))})
    assert out == ["J99"] and kept["player_name"].tolist() == ["J1", "J12", "R"]         # sin lista completa no se quita a nadie
    assert len(_split_unlisted(p, None)[0]) == 4


def test_template_explains_the_file_to_the_ai():
    from core import mixing, template

    assert template.VERSION == "plantilla-7"
    assert "salen de una regresión" in template.PROMPT and "qué cálculo se usó" in template.PROMPT
    for text in ("CONTEXTO", "PASOS", "el archivo pone la estadística", "El archivo NO sabe", "datos_completos.json", "Posibles errores del archivo", "NO APOSTAR", "VALE LA PENA", "SOLO DIVERSIÓN", "CANDIDATA"):
        assert text in template.PROMPT
    names = [r[0] for r in mixing.rows_text({"cards": mixing.Weight(0.15), "ht_ft": mixing.Weight(0.15)})]
    assert names == ["tarjetas", "descanso/final"]
