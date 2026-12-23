"""Referencia de la liga del motor de patinadores NHL guardada en la base del registro (`sports/hockey/league_store.py`):
su tabla, cuándo se refresca y los dos sitios desde donde se refresca (trabajo diario y comando del PC).
La base externa de las pruebas es un SQLite (`remote_db`)."""
import json

import pandas as pd
import pytest
from sqlalchemy import inspect, text

from sports.config import load_sport
from sports.hockey import skater_engine as SE, skater_features as SF
from tests import nhl_gold_league as L

pytestmark = pytest.mark.usefixtures("new_writes_on")      # [store_new] encendido: aquí se prueba lo que hace

CFG = load_sport("nhl")
P = SE.load_params()
NOW = pd.Timestamp("2026-11-03 10:05", tz="UTC")


@pytest.fixture(scope="module")
def gold():
    tg, pg = L.gold_league()
    table = SF.skater_table(CFG, pg, tg)
    return dict(tg=tg, pg=pg, table=table, reference=SE.league_reference(table, P))


def test_nothing_stored_reads_as_none(remote_db):
    from sports.hockey import league_store

    assert league_store.load(CFG, P.name) is None                    # ni siquiera existe la tabla


def test_the_reference_is_saved_and_read_back_without_losing_a_decimal(remote_db, gold):
    from sports.hockey import league_store

    moved = {str(L.TRADED): {str(L.OTHER): 6, str(L.HOME): 18}}
    league_store.save(CFG, gold["reference"], moved, now=NOW)
    got = league_store.load(CFG, P.name)
    assert got["reference"] == json.loads(json.dumps(gold["reference"].to_dict())) and got["moved"] == moved
    assert got["saved_at"] == "2026-11-03T10:05:00Z" and got["last_game"] == gold["reference"].last_game
    assert (got["games"], got["teams"]) == (gold["reference"].games, 16)
    back = SE.LeagueReference.from_dict(got["reference"])
    assert back.to_dict() == gold["reference"].to_dict()


def test_the_table_declares_the_type_of_every_column(remote_db, gold):
    from sports.hockey import league_store

    league_store.save(CFG, gold["reference"], {}, now=NOW)
    columns = {c["name"]: (str(c["type"]).upper(), c["nullable"]) for c in inspect(remote_db).get_columns(league_store.TABLE)}
    assert columns == {"sport": ("VARCHAR(16)", False), "model": ("VARCHAR(64)", False), "saved_at": ("VARCHAR(32)", False),
                       "last_game": ("VARCHAR(32)", True), "games": ("INTEGER", True), "teams": ("INTEGER", True),
                       "player_rows": ("INTEGER", True), "payload": ("TEXT", False), "moved": ("TEXT", False)}


def test_saving_again_replaces_the_row_of_that_sport_and_model(remote_db, gold):
    from sports.hockey import league_store

    league_store.save(CFG, gold["reference"], {}, now=NOW)
    league_store.save(CFG, gold["reference"], {"1": {"2": 3, "4": 5}}, now=NOW + pd.Timedelta(days=1))
    with remote_db.connect() as conn:
        assert conn.execute(text(f"SELECT COUNT(*) FROM {league_store.TABLE}")).scalar() == 1
    got = league_store.load(CFG, P.name)
    assert got["saved_at"] == "2026-11-04T10:05:00Z" and got["moved"] == {"1": {"2": 3, "4": 5}}
    assert league_store.load(CFG, "otro-modelo") is None and league_store.load(load_sport("nba"), P.name) is None


# ----------------------------------------------------------------------------- refresco

def put(engine, tg, pg, prefix=""):
    """Gold en una base: local (sin prefijo) o la externa de mentira (tablas `nhl_...`)."""
    tg.to_sql(f"{prefix}team_game", engine, index=False, if_exists="replace")
    pg.to_sql(f"{prefix}player_game", engine, index=False, if_exists="replace")


def by_hand(gold) -> dict:
    """Lo que tiene que quedar guardado, calculado aquí con la receta del motor."""
    from sports.hockey.league_store import moved_skaters

    return {"reference": json.loads(json.dumps(gold["reference"].to_dict())), "moved": moved_skaters(gold["table"], P)}


def test_refresh_reads_the_whole_league_from_the_store_and_saves_the_reference(sport_dbs, remote_db, gold):
    """Donde corre el trabajo diario el Gold entero solo está en la base externa."""
    from sports.hockey import league_store

    put(remote_db, gold["tg"], gold["pg"], "nhl_")
    out = league_store.refresh(CFG, now=NOW)
    assert out["status"] == "guardada" and (out["teams"], out["games"]) == (16, gold["reference"].games)
    assert out["last_game"] == gold["reference"].last_game and out["bytes"] > 1000 and out["moved"] == 1
    got = league_store.load(CFG, P.name)
    assert {k: got[k] for k in ("reference", "moved")} == by_hand(gold) and got["saved_at"] == "2026-11-03T10:05:00Z"


def test_refresh_joins_the_store_with_the_local_gold(sport_dbs, remote_db, gold):
    """En el PC, después de un backfill, lo más nuevo puede estar solo en el Gold local."""
    from sports.hockey import league_store

    last = gold["tg"]["start_utc"].max().normalize()
    old_tg, old_pg = gold["tg"][gold["tg"]["start_utc"] < last], gold["pg"][gold["pg"]["start_utc"] < last]
    put(remote_db, old_tg, old_pg, "nhl_")
    put(sport_dbs("nhl").gold, gold["tg"][gold["tg"]["start_utc"] >= last], gold["pg"][gold["pg"]["start_utc"] >= last])
    assert league_store.refresh(CFG, now=NOW)["status"] == "guardada"
    assert league_store.load(CFG, P.name)["reference"] == by_hand(gold)["reference"]


def test_refresh_does_nothing_while_the_stored_reference_has_the_newest_game(sport_dbs, remote_db, gold, monkeypatch):
    """Sin partidos nuevos no se vuelve a leer la tabla de jugadores de toda la liga (es la lectura grande)."""
    from sports import remote
    from sports.hockey import league_store

    put(remote_db, gold["tg"], gold["pg"], "nhl_")
    league_store.refresh(CFG, now=NOW)
    real = remote.read_all_player_games
    monkeypatch.setattr(remote, "read_all_player_games", lambda *a, **k: pytest.fail("no hacía falta leer la liga"))
    again = league_store.refresh(CFG, now=NOW + pd.Timedelta(days=1))
    assert again["status"] == "al día" and again["last_game"] == gold["reference"].last_game
    assert league_store.load(CFG, P.name)["saved_at"] == "2026-11-03T10:05:00Z"
    monkeypatch.setattr(remote, "read_all_player_games", real)
    forced = league_store.refresh(CFG, force=True, now=NOW + pd.Timedelta(days=1))       # después de un backfill
    assert forced["status"] == "guardada" and league_store.load(CFG, P.name)["saved_at"] == "2026-11-04T10:05:00Z"


def test_refresh_with_rows_that_do_not_cover_the_league_saves_nothing(sport_dbs, remote_db, gold):
    from sports.hockey import league_store

    few = gold["pg"][gold["pg"]["team_id"].isin([L.HOME, L.AWAY])]
    put(remote_db, gold["tg"], few, "nhl_")
    out = league_store.refresh(CFG, now=NOW)
    assert out["status"] == "liga incompleta" and "la tabla trae 2 equipos y hacen falta 16" in out["detail"]
    assert league_store.load(CFG, P.name) is None


def test_refresh_without_any_stored_game_says_so(sport_dbs, remote_db):
    from sports.hockey import league_store

    assert league_store.refresh(CFG, now=NOW)["status"] == "sin datos"
    assert league_store.load(CFG, P.name) is None


# ----------------------------------------------------------------------------- trabajo diario y comando del PC

ADDRESS = "postgresql://user_x:s3cr3tP4ss@ep-abc-123.us-east-2.aws.neon.tech/neondb?sslmode=require"
LEAKS = ("s3cr3tP4ss", "user_x", "ep-abc-123", "neon.tech", "postgresql://")


def test_daily_sentence_for_each_outcome_and_never_a_trace_of_the_connection(sport_dbs, remote_db, gold, monkeypatch):
    from sports.hockey import league_store

    assert league_store.daily(CFG) == (True, "sin partidos guardados: nada que calcular")
    put(remote_db, gold["tg"], gold["pg"], "nhl_")
    ok, said = league_store.daily(CFG)
    assert ok and said.startswith("guardada: 16 equipos, 192 partidos hasta el 2026-11-02") and "1 jugador con más de un equipo" in said
    assert league_store.daily(CFG) == (True, "al día: ya incluye el último partido guardado (2026-11-02)")

    def broken(*a, **k):
        raise RuntimeError(f'connection to server at "ep-abc-123.us-east-2.aws.neon.tech" failed for user "user_x" -- {ADDRESS}')

    monkeypatch.setattr(league_store, "refresh", broken)
    ok, said = league_store.daily(CFG)
    assert not ok and said == "no se pudo refrescar (RuntimeError)" and not any(x in said for x in LEAKS)


def test_daily_sentence_when_the_league_is_incomplete(sport_dbs, remote_db, gold):
    from sports.hockey import league_store

    put(remote_db, gold["tg"], gold["pg"][gold["pg"]["team_id"].isin([L.HOME, L.AWAY])], "nhl_")
    ok, said = league_store.daily(CFG)
    assert not ok and said == "no guardada: la tabla trae 2 equipos y hacen falta 16: la referencia de la liga se calcula con la liga entera"


def test_daily_job_refreshes_the_reference_after_updating_nhl_and_only_nhl(monkeypatch, capsys):
    from db import database
    from sports import freshness, update_log
    from sports.hockey import league_store
    from tools import daily_update

    calls, answer = [], [(True, "al día: ya incluye el último partido guardado (2026-12-22)")]
    done = {"days": 1, "missing": 0, "downloaded": 0, "failed": 0, "stopped": None}
    monkeypatch.setattr(database, "TRACKING_IS_EXTERNAL", True)
    monkeypatch.setattr(freshness, "update_recent", lambda cfg, client: calls.append(("update", cfg.key)) or done)
    monkeypatch.setattr(update_log, "record_update", lambda cfg, *a, **k: calls.append(("log", cfg.key)))
    monkeypatch.setattr(league_store, "daily", lambda cfg: calls.append(("reference", cfg.key)) or answer[0])
    assert daily_update.run(("nba", "nhl")) == 0
    assert calls == [("update", "nba"), ("log", "nba"), ("update", "nhl"), ("log", "nhl"), ("reference", "nhl")]
    assert "NHL: referencia de la liga al día: ya incluye el último partido guardado (2026-12-22)" in capsys.readouterr().out
    answer[0] = (False, f"no se pudo refrescar ({ADDRESS})")              # aunque el aviso trajera la conexión, no sale
    monkeypatch.setenv("DATABASE_URL", ADDRESS)
    assert daily_update.run(("nhl",)) == 1
    out = capsys.readouterr().out
    assert "NHL: referencia de la liga no se pudo refrescar" in out and not any(x in out for x in LEAKS)


def test_daily_job_skips_the_reference_when_the_update_itself_failed(monkeypatch, capsys):
    from db import database
    from sports import freshness
    from sports.hockey import league_store
    from tools import daily_update

    def down(cfg, client):
        raise RuntimeError("sin red")

    monkeypatch.setattr(database, "TRACKING_IS_EXTERNAL", True)
    monkeypatch.setattr(freshness, "update_recent", down)
    monkeypatch.setattr(league_store, "daily", lambda cfg: pytest.fail("no toca refrescar si la actualización falló"))
    assert daily_update.run(("nhl",)) == 1


def test_the_reference_is_never_refreshed_inside_an_analysis():
    """`run_ingest` corre también en cada análisis de la app: ahí no se lee la liga entera."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    for name in ("sports/extract.py", "sports/freshness.py", "sports/service.py", "sports/dossier.py"):
        source = (root / name).read_text(encoding="utf-8")
        assert "league_store.refresh" not in source and "league_store.daily" not in source, name


@pytest.fixture
def tool(monkeypatch):
    """El comando del PC, sin que cambie el registro de mensajes del proceso para el resto de las pruebas."""
    from tools import nhl_league_reference

    monkeypatch.setattr(nhl_league_reference, "_setup_logging", lambda: None)
    return nhl_league_reference


def test_pc_command_dry_run_shows_what_it_would_save_and_writes_nothing(sport_dbs, remote_db, gold, capsys, tool):
    from sports.hockey import league_store

    put(remote_db, gold["tg"], gold["pg"], "nhl_")
    assert tool.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Calculada, SIN guardar" in out and "16 equipos" in out and "192 partidos hasta el 2026-11-02" in out
    assert league_store.load(CFG, P.name) is None and not inspect(remote_db).has_table(league_store.TABLE)


def test_pc_command_saves_even_if_nothing_is_newer_and_can_show_what_is_stored(sport_dbs, remote_db, gold, capsys, tool):
    from sports.hockey import league_store

    assert tool.main(["--show"]) == 0 and "No hay ninguna referencia guardada" in capsys.readouterr().out
    put(remote_db, gold["tg"], gold["pg"], "nhl_")
    league_store.refresh(CFG, now=NOW)
    assert tool.main([]) == 0                                  # después de un backfill: recalcula siempre
    out = capsys.readouterr().out
    assert "Guardada en la base externa" in out and "16 equipos" in out
    assert league_store.load(CFG, P.name)["saved_at"] != "2026-11-03T10:05:00Z"
    assert tool.main(["--show"]) == 0
    shown = capsys.readouterr().out
    assert "Guardada ahora" in shown and "partidos hasta el 2026-11-02" in shown and "nhl-patinadores-v1" in shown


def test_pc_command_never_prints_a_database_address(sport_dbs, remote_db, gold, monkeypatch, capsys, tool):
    from sports.hockey import league_store

    def broken(*a, **k):
        raise RuntimeError(f'connection to server at "ep-abc-123.us-east-2.aws.neon.tech" (1.2.3.4) failed for user "user_x" -- {ADDRESS}')

    monkeypatch.setenv("DATABASE_URL", ADDRESS)
    monkeypatch.setattr(league_store, "refresh", broken)
    assert tool.main([]) == 1
    out = capsys.readouterr()
    assert "RuntimeError" in out.out and not any(x in out.out + out.err for x in (*LEAKS, "1.2.3.4"))
