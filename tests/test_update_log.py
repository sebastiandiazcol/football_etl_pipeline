"""Registro de la última actualización de datos (diaria o botón) y salida segura del script diario."""
import pandas as pd

from sports.config import load_sport


def test_record_and_last_update(remote_db):
    from sports import update_log

    cfg = load_sport("nba")
    assert update_log.last_update(cfg) is None
    update_log.record_update(cfg, {"days": 2, "missing": 3, "downloaded": 3, "failed": 0, "stopped": None},
                             source="diaria", now=pd.Timestamp("2026-12-19 10:05", tz="UTC"))
    update_log.record_update(cfg, {"days": 1, "missing": 0, "downloaded": 0, "failed": 0, "stopped": None},
                             source="botón", now=pd.Timestamp("2026-12-19 15:00", tz="UTC"))
    last = update_log.last_update(cfg)
    assert last["source"] == "botón" and last["downloaded"] == 0
    assert update_log.last_update(load_sport("nhl")) is None
    text = update_log.caption(cfg, last)
    assert "19/12/2026 10:00" in text and "botón" in text  # hora de Bogotá


def test_caption_without_update():
    from sports import update_log

    assert "sin registro" in update_log.caption(load_sport("nba"), None)


def test_safe_text_hides_connection_details(monkeypatch):
    from tools import daily_update

    url = "postgresql://user_x:s3cr3tP4ss@ep-abc-123.us-east-2.aws.neon.tech/neondb?sslmode=require"
    monkeypatch.setenv("DATABASE_URL", url)
    msg = (f'connection to server at "ep-abc-123.us-east-2.aws.neon.tech" (1.2.3.4), port 5432 failed: '
           f'password authentication failed for user "user_x" -- {url}')
    out = daily_update.safe_text(msg)
    for leak in ("s3cr3tP4ss", "user_x", "ep-abc-123", "neon.tech", "postgresql://", "1.2.3.4"):
        assert leak not in out


def test_workflow_runs_only_on_schedule_or_manual():
    import re
    from pathlib import Path

    raw = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "daily-update.yml").read_text(encoding="utf-8")
    on_block = raw.split("\non:", 1)[1].split("\npermissions:", 1)[0]
    triggers = set(re.findall(r"^  ([a-z_]+):", on_block, re.M))
    assert triggers == {"schedule", "workflow_dispatch"}
    assert "pull_request" not in raw and "push:" not in raw
    assert "${{ secrets.DATABASE_URL }}" in raw and "postgres" not in raw.lower()
    assert re.search(r"^permissions:\n  contents: read\n", raw, re.M)


def test_safe_text_hides_the_shared_store_too(monkeypatch):
    """`FOOTBALL_STORE_URL` es otra conexión: tampoco salen su clave ni su usuario sueltos en un registro público."""
    from tools import daily_update

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("FOOTBALL_STORE_URL", "postgresql://duenofutbol:claveLarga9@ep-otro.neon.tech/futbolbase")
    out = daily_update.safe_text("falló con claveLarga9 de duenofutbol en futbolbase")
    assert "claveLarga9" not in out and "duenofutbol" not in out and "futbolbase" not in out
