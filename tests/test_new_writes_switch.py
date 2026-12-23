"""Escrituras nuevas en la base real ([store_new] de cada deporte): aprobadas por el usuario el 23/12/2026. Con el
interruptor en `false` ninguna de las tres escribe nada.

Son tres: el registro de líneas de jugador (`sports/player_log.py`), la referencia de la liga de NHL
(`sports/hockey/league_store.py`) y los escalones «N+» de NBA dentro de las capturas de cuotas (`sports/ladders.py`)."""
import pandas as pd
import pytest
from sqlalchemy import inspect

from sports import config as sport_config
from sports.config import load_sport
from tests.test_player_log import _export, league, store  # noqa: F401 - se usan como fixtures


@pytest.fixture
def off(monkeypatch):
    monkeypatch.setattr(sport_config, "stores", lambda cfg, what: False)


def test_the_published_configuration_turns_the_three_writes_on():
    for sport, what in (("nba", "player_log"), ("nhl", "player_log"), ("nba", "ladders"), ("nhl", "league_reference")):
        assert load_sport(sport).raw["store_new"][what] is True and sport_config.stores(load_sport(sport), what), (sport, what)
    assert not sport_config.stores(load_sport("nba"), "algo que nadie ha declarado")


def test_an_export_leaves_no_player_log(league, store, remote_db, monkeypatch, off):  # noqa: F811
    out = _export(league, store, monkeypatch)
    assert len(out["dossier"]["json"]["props"]) >= 30 and out["saved_player_predictions"] == 0
    assert "nhl_player_prediction_log" not in inspect(remote_db).get_table_names()


def test_the_daily_job_does_not_store_the_league_reference(monkeypatch, capsys, off):
    from db import database
    from sports import freshness, update_log
    from sports.hockey import league_store
    from tools import daily_update

    done = {"days": 1, "missing": 0, "downloaded": 0, "failed": 0, "stopped": None}
    monkeypatch.setattr(database, "TRACKING_IS_EXTERNAL", True)
    monkeypatch.setattr(freshness, "update_recent", lambda cfg, client: done)
    monkeypatch.setattr(update_log, "record_update", lambda cfg, *a, **k: None)
    monkeypatch.setattr(league_store, "daily", lambda cfg: pytest.fail("la referencia está apagada"))
    assert daily_update.run(("nba", "nhl")) == 0
    assert "referencia de la liga" not in capsys.readouterr().out


def test_an_odds_query_brings_the_same_rows_without_the_rungs(sport_json, monkeypatch, off):
    from sports.ladders import is_ladder, saved_text
    from tests.test_sports_ladders import _odds

    _, off = _odds(sport_json)
    monkeypatch.setattr(sport_config, "stores", lambda cfg, what: True)
    _, on = _odds(sport_json)
    rungs = on.by_house["family"].map(is_ladder)
    assert rungs.any() and off.ladders.empty and off.ladder_summary == {}
    pd.testing.assert_frame_equal(off.by_house, on.by_house[~rungs].reset_index(drop=True))
    pd.testing.assert_frame_equal(off.markets, on.markets)
    assert saved_text(len(off.by_house), off.ladder_summary) == f"{len(off.by_house)} cuotas guardadas"
