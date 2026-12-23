"""Cada consulta de cuotas se guarda con su hora; «cuota de cierre» solo cerca del inicio."""
from datetime import datetime, timedelta, timezone

import pandas as pd

START = datetime(2026, 12, 19, 0, 0, tzinfo=timezone.utc)


def _odds(sport_json, sport, fetched):
    from sports.config import load_sport
    from sports.odds import get_sport_odds

    cfg = load_sport(sport)
    lv = sport_json(f"kambi_{sport}_listview.json")
    ev = sport_json(f"kambi_{sport}_event_rsico.json")["events"][0]
    lv["events"].append({"event": ev})
    payload = {h: sport_json(f"kambi_{sport}_event_{h}.json") for h in ("rsico", "betplay")}
    return cfg, ev, get_sport_odds(cfg, ev["homeName"], ev["awayName"], ev["start"],
                                   list_fetcher=lambda c, op: lv["events"], event_fetcher=lambda op, eid: payload[op],
                                   now=lambda: fetched)


def test_get_sport_odds_end_to_end(sport_json):
    cfg, ev, o = _odds(sport_json, "nhl", START - timedelta(hours=3))
    assert o.status == "ok" and o.event_id == ev["id"] and o.fetched_at == START - timedelta(hours=3)
    assert set(o.by_house["house"]) == {"rsico", "betplay"} and o.markets["is_main"].any()


def test_each_query_is_saved_with_its_time(sport_json, sport_dbs):
    from sports.odds_store import read_snapshots, save_snapshot

    cfg, ev, first = _odds(sport_json, "nba", START - timedelta(hours=5))
    _, _, second = _odds(sport_json, "nba", START - timedelta(minutes=8))
    n1 = save_snapshot(cfg, 4242, START, first)
    n2 = save_snapshot(cfg, 4242, START, second)
    snap = read_snapshots(cfg, 4242)
    assert n1 == len(first.by_house) and n2 == len(second.by_house) and len(snap) == n1 + n2
    assert snap["fetched_at"].nunique() == 2 and snap["includes_ot"].notna().all()
    assert read_snapshots(cfg, 9999).empty


def test_snapshots_go_to_external_db_when_configured(sport_json, sport_dbs, remote_db):
    from sports.odds_store import read_snapshots, save_snapshot

    cfg, ev, o = _odds(sport_json, "nhl", START - timedelta(hours=1))
    save_snapshot(cfg, 77, START, o)
    remote = pd.read_sql("SELECT * FROM nhl_odds_snapshot", remote_db)
    assert len(remote) == len(o.by_house) and len(read_snapshots(cfg, 77)) == len(o.by_house)


def test_price_label_closing_only_near_start():
    from sports.odds_store import price_label

    assert price_label(START - timedelta(minutes=10), START, 15) == "cuota de cierre"
    assert price_label(START - timedelta(hours=2), START, 15) == "última cuota guardada"
    assert price_label(START + timedelta(minutes=5), START, 15) == "última cuota guardada"
    assert price_label(None, START, 15) == "sin cuota guardada"


def test_failed_query_saves_nothing(sport_dbs):
    from sports.config import load_sport
    from sports.odds import SportOdds
    from sports.odds_store import read_snapshots, save_snapshot

    cfg = load_sport("nba")
    assert save_snapshot(cfg, 1, START, SportOdds("sin_respuesta")) == 0
    assert read_snapshots(cfg, 1).empty
