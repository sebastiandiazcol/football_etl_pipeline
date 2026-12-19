"""Tarjetas: se liquidan con las estadísticas de 365Scores; los eventos solo avisan («revisar») si no coinciden.
No cuentan entrenadores, ausentes ni suplentes que no entraron."""
from analysis import card_check as CC


def _game(events, stats):
    lineup = lambda cid, ids: {"members": [{"id": i, "status": s, "competitorId": cid} for i, s in ids]}
    return {"general": {"game": {
        "homeCompetitor": {"id": 10, "lineups": lineup(10, [(1, 1), (2, 2), (3, 2), (9, 4)])},
        "awayCompetitor": {"id": 20, "lineups": lineup(20, [(11, 1), (12, 1)])},
        "events": events}},
        "stats": {"Partido_Completo": {"statistics": [
            {"competitorId": c, "name": n, "value": str(v)} for (c, n), v in stats.items()]}}}


def _ev(pid, cid, kind, sub=-1):
    return {"playerId": pid, "competitorId": cid, "eventType": {"id": {"Y": 2, "R": 3, "S": 1000}[kind], "subTypeId": sub}}


STATS_OK = {(10, "Tarjetas Amarillas"): 1, (10, "Tarjetas Rojas"): 0, (20, "Tarjetas Amarillas"): 1, (20, "Tarjetas Rojas"): 1}


def test_coach_and_unused_sub_cards_are_excluded():
    ev = [_ev(1, 10, "Y"), _ev(9, 10, "Y"), _ev(3, 10, "Y"), _ev(11, 20, "Y"), _ev(12, 20, "R", 21)]
    out = CC.card_check(_game(ev, STATS_OK))
    assert out["status"] == "ok" and out["excluded"] == 2


def test_sub_who_came_on_counts():
    ev = [_ev(2, 10, "S"), _ev(2, 10, "Y"), _ev(11, 20, "Y"), _ev(12, 20, "R")]
    assert CC.card_check(_game(ev, STATS_OK))["status"] == "ok"


def test_mismatch_says_revisar_with_detail():
    ev = [_ev(1, 10, "Y"), _ev(11, 20, "Y"), _ev(11, 20, "Y"), _ev(12, 20, "R")]
    out = CC.card_check(_game(ev, STATS_OK))
    assert out["status"] == "revisar" and "visitante" in out["detail"]


def test_without_events_or_stats_is_unknown():
    assert CC.card_check(_game([], STATS_OK))["status"] is None
    assert CC.card_check(_game([_ev(1, 10, "Y")], {}))["status"] is None
    assert CC.card_check({})["status"] is None


def test_card_markets():
    assert CC.is_card_market("count.cards_total.over.4.5", "tarjetas")
    assert CC.is_card_market("player.card.Nicolo Barella.1", "jugadores")
    assert not CC.is_card_market("count.fouls_home.over.11.5", "faltas")
