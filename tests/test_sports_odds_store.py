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


def _snap(fetched, start, house="rsico", family="total", scope="full", side="over", line=220.5, odds=1.90, participant=None, game_id=7):
    return dict(fetched_at=fetched, game_id=game_id, start_utc=start, house=house, family=family, scope=scope, side=side,
                line=line, odds=odds, participant=participant)


def test_last_price_before_the_start_of_each_market():
    """«La última previa»: de cada casa, mercado, línea, lado y jugador, la última cuota guardada antes del inicio, con
    los minutos que faltaban. Lo capturado con el partido empezado no cuenta."""
    from sports.odds_store import last_before_start

    start = "2026-12-19T00:00:00Z"
    snaps = pd.DataFrame([
        _snap("2026-12-18T20:00:00Z", start, odds=1.90),
        _snap("2026-12-18T23:50:00Z", start, odds=1.83),                               # la última previa de esa línea
        _snap("2026-12-19T00:20:00Z", start, odds=1.40),                               # ya empezó: no cuenta
        _snap("2026-12-18T20:00:00Z", start, line=221.5, odds=1.95),                   # otra línea, retirada después
        _snap("2026-12-18T23:50:00Z", start, house="betplay", odds=1.85),
        _snap("2026-12-18T21:00:00Z", start, family="moneyline", side="home", line=None, odds=1.55),
        _snap("2026-12-18T23:50:00Z", start, family="moneyline", side="home", line=None, odds=1.50),
        _snap("2026-12-18T22:00:00Z", start, family="player_points", side="over", line=24.5, odds=1.88, participant="Uno"),
        _snap("2026-12-18T23:00:00Z", start, family="player_points", side="over", line=24.5, odds=1.80, participant="Dos"),
        _snap("2026-12-19T03:00:00Z", "2026-12-20T00:00:00Z", game_id=8, odds=2.05)])
    last = last_before_start(snaps, closing_window_minutes=15)
    assert len(last) == 7 and (last.minutes_before >= 0).all()
    key = last.set_index(["game_id", "house", "family", "line", "participant"], drop=False)
    main = last[(last.game_id == 7) & (last.house == "rsico") & (last.family == "total") & (last.line == 220.5)].iloc[0]
    assert (main.odds, main.minutes_before, bool(main.is_closing)) == (1.83, 10, True)
    gone = last[(last.family == "total") & (last.line == 221.5)].iloc[0]
    assert (gone.odds, gone.minutes_before, bool(gone.is_closing)) == (1.95, 240, False)
    money = last[last.family == "moneyline"].iloc[0]
    assert money.odds == 1.50 and pd.isna(money.line)
    assert sorted(last[last.family == "player_points"].participant) == ["Dos", "Uno"]
    assert last[last.game_id == 8].iloc[0].minutes_before == 21 * 60 and len(key) == 7


def test_last_price_of_nothing_is_empty():
    from sports.odds_store import COLUMNS, last_before_start

    assert last_before_start(pd.DataFrame(columns=COLUMNS)).empty
    late = pd.DataFrame([_snap("2026-12-19T00:20:00Z", "2026-12-19T00:00:00Z")])
    assert last_before_start(late).empty


def test_a_capture_at_the_start_time_is_not_a_previous_price():
    """«Previa» es antes del inicio: lo capturado en el mismo instante en que empieza el partido ya no cuenta."""
    from sports.odds_store import last_before_start

    start = "2026-12-19T00:00:00Z"
    snaps = pd.DataFrame([_snap("2026-12-18T23:59:00Z", start, odds=1.83), _snap(start, start, odds=1.40)])
    last = last_before_start(snaps, closing_window_minutes=15)
    assert list(last.odds) == [1.83] and list(last.minutes_before) == [1]
    assert last_before_start(pd.DataFrame([_snap(start, start, odds=1.40)])).empty


def test_the_stored_opening_price_is_never_the_last_price():
    """Cada consulta guarda también la cuota de apertura de la referencia (casa «…:apertura») con la hora de la consulta,
    aunque ese precio es del día en que abrió el mercado. No es una «última previa» ni un cierre."""
    from sports.odds_store import OPENING_SUFFIX, last_before_start

    start = "2026-12-19T00:00:00Z"
    snaps = pd.DataFrame([
        _snap("2026-12-18T23:50:00Z", start, house="bwin", family="moneyline", side="home", line=None, odds=1.60),
        _snap("2026-12-18T23:55:00Z", start, house="bwin" + OPENING_SUFFIX, family="moneyline", side="home", line=None, odds=1.95)])
    last = last_before_start(snaps, closing_window_minutes=15)
    assert list(last.house) == ["bwin"] and list(last.odds) == [1.60]
    only_opening = snaps[snaps.house.str.endswith(OPENING_SUFFIX)]
    assert last_before_start(only_opening, closing_window_minutes=15).empty
