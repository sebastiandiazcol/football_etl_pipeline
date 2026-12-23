"""La pantalla dice qué cuenta «cuotas guardadas»: cuántas son escalones «N+» de jugador y cuántos escalones no se
guardaron, con el motivo. Las dos leyendas: la de «Consultar cuotas» y la de «Exportar dossier»."""
from datetime import datetime, timezone

from tests.test_app_sports import _app, _open_nba_match, _patch, _scheduled_game
import pytest

pytestmark = pytest.mark.usefixtures("new_writes_on")      # [store_new] encendido: aquí se prueba lo que hace

RUNGS = "(3 son escalones «N+» de jugador; sin guardar 3 ofertas de un solo lado: 3 iguales en las dos casas)"


def _odds_with_rungs(monkeypatch, sport_json):
    """Las dos casas con la respuesta real de `kambi_nba_event_<casa>.json`, que trae tres escalones «16+ puntos»."""
    from sports import odds as sodds
    from sports.config import load_sport

    cfg = load_sport("nba")
    payloads = {h: sport_json(f"kambi_nba_event_{h}.json") for h in ("rsico", "betplay")}
    ev = payloads["rsico"]["events"][0]
    fake = sodds.get_sport_odds(cfg, ev["homeName"], ev["awayName"], ev["start"], list_fetcher=lambda c, op: [{"event": ev}],
                                event_fetcher=lambda op, eid: payloads[op], now=lambda: datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc))
    monkeypatch.setattr(sodds, "get_sport_odds", lambda *a, **k: fake)
    return cfg, fake


def test_odds_caption_says_how_many_saved_prices_are_rungs(fresh_dbs, sport_dbs, monkeypatch, sport_json):
    from sports.ladders import is_ladder
    from sports.odds_store import read_snapshots

    cfg, fake = _odds_with_rungs(monkeypatch, sport_json)
    _patch(monkeypatch)
    _scheduled_game(monkeypatch)
    at = _app()
    _open_nba_match(at)
    at.run()
    at.button(key="sp_odds").click().run()
    assert not at.exception, [e.value for e in at.exception]
    snap = read_snapshots(cfg, 4812554)
    assert len(snap) == len(fake.by_house) and int(is_ladder(snap["family"]).sum()) == 3
    captions = " ".join(c.value for c in at.caption)
    assert f"· {len(snap)} cuotas guardadas {RUNGS} · cada mercado dice si incluye prórroga." in captions


def test_export_caption_says_how_many_saved_prices_are_rungs(fresh_dbs, sport_dbs, monkeypatch, sport_json):
    from sports import freshness, remote
    from sports.odds_store import read_snapshots
    from tests.test_sports_dossier import _players
    from tests.test_sports_model_nba import synthetic

    tg = synthetic(days=50).assign(season_num=87)
    ids = {10: 1311, 1: 1326}
    for col in ("team_id", "opp_id"):
        tg[col] = tg[col].map(lambda t: ids.get(t, t))
    pg = _players(tg, ["pts", "reb", "ast", "fg3m"], "seconds", 60)
    monkeypatch.setattr(remote, "read_all_team_games", lambda c, strict=False: tg)
    monkeypatch.setattr(remote, "read_player_games", lambda c, t, strict=False: pg)
    monkeypatch.setattr(freshness, "check_and_update", lambda *a, **k: {"stale": False, "missing": [], "downloaded": 0})
    cfg, fake = _odds_with_rungs(monkeypatch, sport_json)
    _patch(monkeypatch)
    _scheduled_game(monkeypatch)
    at = _app()
    _open_nba_match(at)
    at.run()
    at.button(key="sp_export").click().run()
    assert not at.exception, [e.value for e in at.exception]
    saved = len(read_snapshots(cfg, 4812554))
    captions = " ".join(c.value for c in at.caption)
    assert saved == len(fake.by_house) and f"KB · {saved} cuotas guardadas {RUNGS} · " in captions
