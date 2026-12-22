"""Los 40 oficiales de cada equipo se completan en segundo plano: el análisis no espera y nunca hay dos trabajos a la vez."""
import threading

import pytest

import main
from analysis import strength
from core import history_job
from core.history_job import start, status_text, stop_others      # la de verdad: conftest la reemplaza en las demás pruebas
from sports.http import StopRun
from transform import silver_to_gold

MADRID, SOCIEDAD = (131, "Real Madrid"), (154, "Real Sociedad")


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    monkeypatch.setattr(history_job, "_job", None)
    monkeypatch.setattr(strength, "_PROBLEMS", {})
    monkeypatch.setattr(strength, "fetch_team_history", lambda team_id, target, **k: [{"id": team_id * 10}])
    monkeypatch.setattr(main, "history_match_ids", lambda games, target: [g["id"] for g in games])
    monkeypatch.setattr(silver_to_gold, "compute_dim_referee", lambda: None)


def _processed(monkeypatch, behave=None):
    seen = []

    def process(team_id, games, match_ids, progress_callback):
        progress_callback(1, len(match_ids), "x")
        seen.append((team_id, match_ids))
        if behave:
            behave(team_id)
        return len(match_ids)

    monkeypatch.setattr(main, "process_team_matches", process)
    return seen


def test_completes_both_teams_and_ends_silent(monkeypatch):
    seen, refs = _processed(monkeypatch), []
    monkeypatch.setattr(silver_to_gold, "compute_dim_referee", lambda: refs.append(1))
    job = start([MADRID, SOCIEDAD])
    job.thread.join(5)
    assert seen == [(131, [1310]), (154, [1540])] and refs == [1]
    assert not job.running and status_text([MADRID, SOCIEDAD]) is None


def test_same_match_does_not_start_again(monkeypatch):
    seen = _processed(monkeypatch)
    job = start([MADRID, SOCIEDAD])
    job.thread.join(5)
    assert start([MADRID, SOCIEDAD]) is job and len(seen) == 2
    monkeypatch.setattr(history_job, "REPEAT_S", 0.0)
    again = start([MADRID, SOCIEDAD])
    again.thread.join(5)
    assert again is not job and len(seen) == 4


def test_block_stops_the_job_and_says_why(monkeypatch):
    def blocked(team_id):
        raise StopRun("HTTP 429: espera 15 min")

    seen = _processed(monkeypatch, blocked)
    job = start([MADRID, SOCIEDAD])
    job.thread.join(5)
    assert [t for t, _ in seen] == [131]                               # al segundo equipo no se le pide nada
    assert "429" in status_text([MADRID, SOCIEDAD])
    assert start([MADRID, SOCIEDAD]) is job                            # no insiste en cada clic


def test_incomplete_history_is_not_processed(monkeypatch):
    seen = _processed(monkeypatch)
    monkeypatch.setattr(strength, "_PROBLEMS", {131: "HTTP 503"})
    job = start([MADRID, SOCIEDAD])
    job.thread.join(5)
    assert seen == [] and "503" in status_text([MADRID, SOCIEDAD])


def test_unexpected_failure_is_reported_not_raised(monkeypatch):
    def broken(team_id):
        raise ValueError("x")

    _processed(monkeypatch, broken)
    job = start([MADRID])
    job.thread.join(5)
    assert not job.running and "ValueError" in status_text([MADRID])


def test_another_match_replaces_the_running_job(monkeypatch):
    entered, go, second_began, seen = threading.Event(), threading.Event(), threading.Event(), []

    def process(team_id, games, match_ids, progress_callback):
        if team_id == 154:
            second_began.set()
        for i in range(1, 4):
            progress_callback(i, 3, "x")
            seen.append((team_id, i))
            if (team_id, i) == (131, 1):
                entered.set()
                go.wait(5)
        return 3

    monkeypatch.setattr(main, "process_team_matches", process)
    first = start([MADRID])
    assert entered.wait(5)
    assert "Real Madrid: 1 de 3" in status_text([MADRID]) and status_text([SOCIEDAD]) is None
    stop_others([MADRID])                                              # el mismo partido no se interrumpe
    assert not first.replaced.is_set()
    second = start([SOCIEDAD])
    assert not second_began.wait(0.3)                                  # espera a que el primero suelte la fuente
    go.set()
    first.thread.join(5)
    second.thread.join(5)
    assert seen == [(131, 1), (154, 1), (154, 2), (154, 3)]            # el primero no siguió con sus partidos 2 y 3


def test_stop_others_frees_the_source_for_a_new_analysis(monkeypatch):
    entered, go = threading.Event(), threading.Event()
    seen = _processed(monkeypatch, lambda team_id: (entered.set(), go.wait(5)))
    job = start([MADRID, SOCIEDAD])
    assert entered.wait(5)
    stop_others([(143, "Osasuna"), (133, "Villarreal")])
    go.set()
    job.thread.join(5)
    assert [t for t, _ in seen] == [131]
