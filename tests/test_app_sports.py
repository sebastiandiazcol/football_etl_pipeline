"""Inicio por deporte: botones Fútbol / Baloncesto / Hockey, cartelera NBA/NHL y vista del partido (sin red)."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
SPORTS_FIX = ROOT / "tests" / "fixtures" / "sports"


def _fix(name):
    return json.loads((SPORTS_FIX / name).read_text(encoding="utf-8"))


def _patch(monkeypatch):
    import streamlit as st

    st.cache_data.clear()
    from analysis.match_info import parse_fixtures
    from sports import service

    def fake_fixtures(cfg, date_str, client):
        name = "allscores_nba.json" if cfg.key == "nba" else "allscores_nhl.json"
        return parse_fixtures(_fix(name), sport_id=cfg.sport_id, competition_ids=set(cfg.competition_ids))

    monkeypatch.setattr(service, "day_fixtures", fake_fixtures)
    monkeypatch.setattr(service, "fetch_game", lambda cfg, game_id, client: _fix("NBA_4812554_game.json"))

    def no_download(*a, **k):
        raise AssertionError("la vista no descarga nada sin que el usuario lo pida")

    monkeypatch.setattr(service, "ensure_teams_history", no_download)
    monkeypatch.setattr(service, "_reference", lambda *a, **k: __import__("pandas").DataFrame())      # sin red


def _app():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["authenticated"] = True
    at.session_state["reprocess_checked"] = True
    return at


def _labels(at):
    return [b.label for b in at.button]


def test_home_shows_three_sports(fresh_dbs, sport_dbs, monkeypatch):
    _patch(monkeypatch)
    at = _app()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert {"Fútbol", "Baloncesto", "Hockey"} <= set(_labels(at))


def test_basketball_button_opens_nba_fixtures(fresh_dbs, sport_dbs, monkeypatch):
    _patch(monkeypatch)
    at = _app()
    at.run()
    at.button(key="home_nba").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["sport"] == "nba"
    assert any(b.key and b.key.startswith("fxrow_") for b in at.button)


def test_sport_match_view_shows_injuries(fresh_dbs, sport_dbs, monkeypatch):
    _patch(monkeypatch)
    at = _app()
    at.session_state["sport"] = "nba"
    at.session_state["sport_match"] = {"game_id": 4812554, "home_id": 1311, "away_id": 1326, "home_name": "Charlotte Hornets",
                                       "away_name": "Los Angeles Clippers", "Torneo": "NBA", "Hora": "19:00",
                                       "Estado": "Finalizado", "Categoría": "Finalizado", "start_time": "2026-12-16T19:00:00-05:00"}
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    tables = " ".join(df.value.to_string() for df in at.dataframe)
    assert "Bradley Beal" in tables and "Baja" in tables
    assert "Descargar datos de ambos equipos" in _labels(at)


def test_inicio_button_returns_home(fresh_dbs, sport_dbs, monkeypatch):
    _patch(monkeypatch)
    at = _app()
    at.session_state["sport"] = "nhl"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    at.button(key="go_home").click().run()
    assert {"Fútbol", "Baloncesto", "Hockey"} <= set(_labels(at))
    assert at.session_state["sport"] is None


PROJECTION = {"status": "ok", "p_home": 0.71, "p_away": 0.29, "exp_home": 116.2, "exp_away": 109.4, "exp_total": 225.6,
              "spread_line": -6.5, "p_cover": 0.50, "total_line": 225.5, "p_over": 0.50, "home_total_line": 115.5,
              "p_home_over": 0.52, "away_total_line": 109.5, "p_away_over": 0.49, "p_overtime": 0.05,
              "home_b2b": False, "away_b2b": True, "simulations": 20000, "half_life": 14.0, "n_games": 398}


def _scheduled_game(monkeypatch):
    from sports import service

    g = _fix("NBA_4812554_game.json")
    g["game"]["statusGroup"] = 2
    # por jugar de verdad: mañana. El récord real (25 partidos) no corresponde a la liga sintética de estas pruebas
    g["game"]["startTime"] = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    for side in ("homeCompetitor", "awayCompetitor"):
        g["game"][side].pop("record", None)
    monkeypatch.setattr(service, "fetch_game", lambda cfg, game_id, client: g)


def _open_nba_match(at):
    at.session_state["sport"] = "nba"
    at.session_state["sport_match"] = {"game_id": 4812554, "home_id": 1311, "away_id": 1326, "home_name": "Charlotte Hornets",
                                       "away_name": "Los Angeles Clippers", "Torneo": "NBA", "Hora": "19:00",
                                       "Estado": "Por jugar", "Categoría": "Por jugar", "start_time": "2026-12-16T19:00:00-05:00"}


def test_match_view_shows_projection_en_prueba(fresh_dbs, sport_dbs, monkeypatch):
    from sports import service

    _patch(monkeypatch)
    _scheduled_game(monkeypatch)
    monkeypatch.setattr(service, "project_game", lambda cfg, h, a, start: PROJECTION)
    at = _app()
    _open_nba_match(at)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    text = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert "EN PRUEBA" in text and "sin ajuste por bajas" in text
    captions = " ".join(c.value for c in at.caption)
    assert "{" not in captions and "20.000 simulaciones" in captions and "14 días" in captions
    tables = " ".join(df.value.to_string() for df in at.dataframe)
    assert "71.0 %" in tables and "-6.5" in tables and "225.5" in tables


def test_match_view_projection_without_data(fresh_dbs, sport_dbs, monkeypatch):
    from sports import service

    _patch(monkeypatch)
    _scheduled_game(monkeypatch)
    monkeypatch.setattr(service, "project_game", lambda cfg, h, a, start: {"status": "pocos_datos"})
    at = _app()
    _open_nba_match(at)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("pocos partidos" in i.value for i in at.info)


def test_match_view_queries_and_saves_odds(fresh_dbs, sport_dbs, monkeypatch, sport_json):
    from datetime import datetime, timezone

    import pandas as pd

    from sports import odds as sodds
    from sports.config import load_sport
    from sports.odds_store import read_snapshots

    cfg = load_sport("nba")
    frames = [sodds.parse_event(cfg, sport_json(f"kambi_nba_event_{h}.json"), h) for h in ("rsico", "betplay")]
    by_house = sodds.devig(pd.concat(frames, ignore_index=True))
    fake = sodds.SportOdds("ok", 1028754418, "Toronto Raptors - Golden State Warriors",
                           datetime(2026, 12, 18, 15, 0, tzinfo=timezone.utc),
                           sodds.main_lines(sodds.combine(by_house)), by_house)
    monkeypatch.setattr(sodds, "get_sport_odds", lambda *a, **k: fake)
    _patch(monkeypatch)
    _scheduled_game(monkeypatch)
    at = _app()
    _open_nba_match(at)
    at.run()
    at.button(key="sp_odds").click().run()
    assert not at.exception, [e.value for e in at.exception]
    tables = " ".join(df.value.to_string() for df in at.dataframe)
    assert "Con prórroga" in tables and "Ganador" in tables
    captions = " ".join(c.value for c in at.caption)
    assert "última cuota guardada" in captions and "Rushbet y BetPlay" in captions
    assert len(read_snapshots(cfg, 4812554)) == len(by_house)


def _export_setup(monkeypatch, sport_json, fresh):
    from datetime import datetime, timezone

    import pandas as pd

    from sports import freshness
    from sports import odds as sodds
    from sports import remote
    from sports.config import load_sport
    from tests.test_sports_dossier import _players
    from tests.test_sports_model_nba import synthetic

    cfg = load_sport("nba")
    tg = synthetic(days=50).assign(season_num=87)
    ids = {10: 1311, 1: 1326}
    for col in ("team_id", "opp_id"):
        tg[col] = tg[col].map(lambda t: ids.get(t, t))
    pg = _players(tg, ["pts", "reb", "ast", "fg3m"], "seconds", 60)
    monkeypatch.setattr(remote, "read_all_team_games", lambda c, strict=False: tg)
    monkeypatch.setattr(remote, "read_player_games", lambda c, t, strict=False: pg)
    monkeypatch.setattr(freshness, "check_and_update", lambda *a, **k: fresh)
    frames = [sodds.parse_event(cfg, sport_json(f"kambi_nba_event_{h}.json"), h) for h in ("rsico", "betplay")]
    by_house = sodds.devig(pd.concat(frames, ignore_index=True))
    fake = sodds.SportOdds("ok", 1, "x", datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc),
                           sodds.main_lines(sodds.combine(by_house)), by_house)
    monkeypatch.setattr(sodds, "get_sport_odds", lambda *a, **k: fake)
    _patch(monkeypatch)
    _scheduled_game(monkeypatch)
    at = _app()
    _open_nba_match(at)
    at.run()
    at.button(key="sp_export").click().run()
    assert not at.exception, [e.value for e in at.exception]
    return cfg, at


def test_stale_data_export_says_desactualizados_and_nothing_counts(fresh_dbs, sport_dbs, monkeypatch, sport_json):
    """19/12: si falta un partido ya jugado, aviso con la fecha del último y ninguna fila pasa."""
    from sports.prediction_log import read_log, scored_log

    stale = {"stale": True, "missing": [{"game_id": 5, "date": "18/12/2026"}], "last_date": "17/12/2026", "downloaded": 0}
    cfg, at = _export_setup(monkeypatch, sport_json, stale)
    assert any("DATOS DESACTUALIZADOS" in e.value and "17/12/2026" in e.value for e in at.error)
    assert scored_log(read_log(cfg)).empty and len(read_log(cfg)) > 0


def test_match_view_exports_dossier_saves_odds_and_predictions(fresh_dbs, sport_dbs, monkeypatch, sport_json):
    from datetime import datetime, timezone

    import pandas as pd

    from sports import odds as sodds
    from sports import remote
    from sports.config import load_sport
    from sports.odds_store import read_snapshots
    from sports.prediction_log import read_log
    from tests.test_sports_dossier import _players
    from tests.test_sports_model_nba import synthetic

    cfg = load_sport("nba")
    tg = synthetic(days=50).assign(season_num=87)
    ids = {10: 1311, 1: 1326}
    for col in ("team_id", "opp_id"):
        tg[col] = tg[col].map(lambda t: ids.get(t, t))
    pg = _players(tg, ["pts", "reb", "ast", "fg3m"], "seconds", 60)
    monkeypatch.setattr(remote, "read_all_team_games", lambda c, strict=False: tg)
    monkeypatch.setattr(remote, "read_player_games", lambda c, t, strict=False: pg)
    frames = [sodds.parse_event(cfg, sport_json(f"kambi_nba_event_{h}.json"), h) for h in ("rsico", "betplay")]
    by_house = sodds.devig(pd.concat(frames, ignore_index=True))
    fake = sodds.SportOdds("ok", 1, "x", datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc),
                           sodds.main_lines(sodds.combine(by_house)), by_house)
    monkeypatch.setattr(sodds, "get_sport_odds", lambda *a, **k: fake)
    from sports import freshness

    monkeypatch.setattr(freshness, "check_and_update", lambda *a, **k: {"stale": False, "missing": [], "downloaded": 0})
    _patch(monkeypatch)
    _scheduled_game(monkeypatch)
    at = _app()
    _open_nba_match(at)
    at.run()
    at.button(key="sp_export").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(read_snapshots(cfg, 4812554)) == len(by_house)
    assert len(read_log(cfg)) > 0
    captions = " ".join(c.value for c in at.caption)
    assert "KB" in captions and "de 200" in captions


def test_nba_nhl_marked_en_prueba(fresh_dbs, sport_dbs, monkeypatch):
    _patch(monkeypatch)
    at = _app()
    at.run()
    at.button(key="home_nhl").click().run()
    assert not at.exception, [e.value for e in at.exception]
    warn = " ".join(w.value for w in at.warning)
    assert "EN PRUEBA" in warn and "modelo sin ventaja demostrada" in warn


def test_export_button_disappears_when_the_match_started(fresh_dbs, sport_dbs, monkeypatch):
    """La API aún dice «por jugar» (vista guardada), pero la hora de inicio ya pasó."""
    from sports import service

    _patch(monkeypatch)
    _scheduled_game(monkeypatch)
    g = service.fetch_game(None, 0, None)
    g["game"]["startTime"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    at = _app()
    _open_nba_match(at)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert not [b for b in at.button if b.key == "sp_export"]
    assert any("Exportación bloqueada" in e.value and "ya empezó" in e.value for e in at.error)


def test_update_button_records_and_shows_last_update(fresh_dbs, sport_dbs, monkeypatch, sport_json):
    """19/12: la página del partido muestra la fecha de la última actualización; el botón la anota."""
    from sports import freshness

    monkeypatch.setattr(freshness, "update_recent",
                        lambda *a, **k: {"days": 2, "missing": 1, "downloaded": 1, "failed": 0, "stopped": None})
    cfg, at = _export_setup(monkeypatch, sport_json, {"stale": False, "missing": [], "downloaded": 0})
    assert any("Última actualización de datos: sin registro" in c.value for c in at.caption)
    at.button(key="sp_update").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Última actualización de datos:" in c.value and "botón, 1 partidos bajados" in c.value
               for c in at.caption), [c.value for c in at.caption]
