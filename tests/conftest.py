"""Pytest configuration.

Sets FOOTBALL_DATA_DIR to a fresh temporary directory *before* any import of
``db.database`` so the SQLite engines point at throwaway files.
"""
import json
import os
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TMP_ROOT = ROOT / "tests" / "_tmp"
_TMP_ROOT.mkdir(parents=True, exist_ok=True)
_SESSION_DIR = _TMP_ROOT / uuid.uuid4().hex
_SESSION_DIR.mkdir()
os.environ["FOOTBALL_DATA_DIR"] = str(_SESSION_DIR)
os.environ["FOOTBALL_TRACKING_LOCAL"] = "1"   # las pruebas nunca escriben en la base externa del registro

FIXTURES = ROOT / "tests" / "fixtures"


@pytest.fixture(autouse=True)
def _house_not_blocked(monkeypatch):
    """Un 410 simulado en una prueba no deja la casa bloqueada para las demás."""
    from analysis import odds

    monkeypatch.setattr(odds, "_BLOCK", {"at": None})


@pytest.fixture(autouse=True)
def _no_http_pause(monkeypatch):
    """Sin esperas reales entre peticiones simuladas y sin pausas ni bloqueos que pasen de una prueba a otra."""
    import sports.http as http

    monkeypatch.setattr(http, "SLEEP", lambda s: None)
    monkeypatch.setattr(http, "_PACERS", {})


@pytest.fixture(autouse=True)
def _no_background_history(monkeypatch):
    """La app no deja hilos descargando historial después de una prueba (`tests/test_history_job.py` usa el de verdad)."""
    from core import history_job

    monkeypatch.setattr(history_job, "start", lambda teams: None)


@pytest.fixture(autouse=True)
def _no_league_download(monkeypatch):
    """La app no baja la liga entera en una prueba (`tests/test_league_table.py` usa la descarga de verdad)."""
    from analysis import league_table

    monkeypatch.setattr(league_table, "sync_if_due", lambda *a, **k: (0, None))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Ninguna prueba sale a la red: una sesión real de requests responde como si no hubiera conexión."""
    import requests

    def offline(self, method, url, *args, **kwargs):
        raise requests.ConnectionError(f"red bloqueada en las pruebas: {url}")

    monkeypatch.setattr(requests.sessions.Session, "request", offline)


@pytest.fixture
def fresh_dbs():
    """Bronze/Silver/Gold empty, with all tables created."""
    from db import database

    database.init_db()
    for base, engine in (
        (database.BaseBronze, database.engine_bronze),
        (database.BaseSilver, database.engine_silver),
        (database.BaseGold, database.engine_gold),
    ):
        base.metadata.drop_all(bind=engine)
        base.metadata.create_all(bind=engine)
    yield database
    database.SessionBronze.remove()
    database.SessionSilver.remove()
    database.SessionGold.remove()


@pytest.fixture
def fixture_json():
    def _load(name: str) -> dict:
        with open(FIXTURES / name, encoding="utf-8") as fh:
            return json.load(fh)

    return _load


@pytest.fixture
def sport_dbs():
    """Bases de NBA y NHL vacías (Bronze, Silver y Gold), con las tablas creadas."""
    from sqlalchemy import MetaData

    from sports.models import SportBronze, SportSilver
    from sports.storage import ensure_sport_schema, get_engines

    for sport in ("nba", "nhl"):
        ensure_sport_schema(sport)
        eng = get_engines(sport)
        SportBronze.metadata.drop_all(bind=eng.bronze)
        SportSilver.metadata.drop_all(bind=eng.silver)
        gold = MetaData()
        gold.reflect(bind=eng.gold)
        gold.drop_all(bind=eng.gold)
        ensure_sport_schema(sport)
        from sports.config import load_sport
        from sports.odds_store import _local_engine

        with _local_engine(load_sport(sport)).begin() as conn:
            conn.exec_driver_sql("DROP TABLE IF EXISTS odds_snapshot")
            conn.exec_driver_sql("DROP TABLE IF EXISTS prediction_log")
    yield get_engines


@pytest.fixture
def sport_json():
    def _load(name: str) -> dict:
        with open(FIXTURES / "sports" / name, encoding="utf-8") as fh:
            return json.load(fh)

    return _load


@pytest.fixture
def remote_db():
    """Base externa de mentira (SQLite) en lugar de Neon; al terminar, la app vuelve a no tener base externa."""
    from sqlalchemy import create_engine

    from sports import remote

    path = _SESSION_DIR / f"remote_{uuid.uuid4().hex}.db"
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    remote.set_remote_engine(engine)
    yield engine
    remote.set_remote_engine(None)
    engine.dispose()


@pytest.fixture(autouse=True)
def _no_match_context_network(monkeypatch):
    """Tabla y próximo partido (B2): nunca red en las pruebas; cada prueba que lo necesite pone sus datos."""
    from analysis import match_context

    monkeypatch.setattr(match_context, "_get_json", lambda *a, **k: None)
    match_context._CACHE.clear()


@pytest.fixture
def new_writes_on(monkeypatch):
    """Las escrituras nuevas de [store_new] encendidas: para probar lo que hacen cuando el usuario las apruebe."""
    from sports import config as sport_config

    monkeypatch.setattr(sport_config, "stores", lambda cfg, what: True)
