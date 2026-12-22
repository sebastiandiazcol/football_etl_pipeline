# core/history_job.py
"""Completa en segundo plano los últimos partidos oficiales de los dos equipos (`[data] official_matches`).

La primera vez de un equipo son unos 40 partidos a 10 segundos cada uno; el análisis solo necesita la muestra pedida y no
espera. Hay un trabajo por proceso: abrir otro partido lo reemplaza, y lo que falte se retoma al volver a abrirlo."""
from __future__ import annotations

import logging
import threading
import time
from typing import Optional, Sequence, Tuple

from extract.api_client import StopRun, data_config

Team = Tuple[int, str]
REPEAT_S = 3600.0        # un historial ya completado no se vuelve a revisar antes
RETRY_S = 900.0          # tampoco uno que falló: es la espera que deja un 429

log = logging.getLogger(__name__)
_lock = threading.Lock()
_job: Optional["Job"] = None


class _Replaced(Exception):
    """Otro partido pidió el turno."""


class Job:
    def __init__(self, teams: Tuple[Team, ...], previous: Optional["Job"]):
        self.teams, self._previous = teams, previous
        self.replaced = threading.Event()
        self.progress: Optional[Tuple[str, int, int]] = None      # equipo, partido, total
        self.problem: Optional[str] = None
        self.running, self.ended = True, 0.0
        self.thread = threading.Thread(target=self._run, name="historial", daemon=True)

    def _run(self) -> None:
        if self._previous is not None:
            self._previous.thread.join()                          # nunca dos a la vez
            self._previous = None
        try:
            added = sum(self._complete(team_id, name) for team_id, name in self.teams)
            if added:
                from transform import silver_to_gold

                silver_to_gold.compute_dim_referee()
        except _Replaced:
            pass
        except StopRun as exc:
            self.problem = str(exc)
        except Exception as exc:  # noqa: BLE001 - completar el historial nunca afecta al análisis
            log.exception("Historial en segundo plano")
            self.problem = f"falló: {type(exc).__name__}"
        finally:
            self.running, self.ended = False, time.monotonic()

    def _complete(self, team_id: int, name: str) -> int:
        import main
        from analysis import strength

        self._check()
        cfg = data_config()
        target = int(cfg["official_matches"])
        games = strength.fetch_team_history(team_id, target, max_pages=int(cfg["max_history_pages"]))
        problem = strength.last_problem(team_id)
        if problem:
            raise StopRun(problem)
        return main.process_team_matches(team_id, games=games, match_ids=main.history_match_ids(games, target),
                                         progress_callback=lambda i, total, _: self._step(name, i, total))

    def _step(self, name: str, i: int, total: int) -> None:
        self._check()
        self.progress = (name, i, total)

    def _check(self) -> None:
        if self.replaced.is_set():
            raise _Replaced


def start(teams: Sequence[Team]) -> Job:
    """Empieza a completar el historial de esos equipos. Si ya está en marcha o se acaba de revisar, no hace nada."""
    global _job
    wanted = tuple((int(i), str(name)) for i, name in teams)
    with _lock:
        if _job is not None and _job.teams == wanted and not _job.replaced.is_set():
            wait = RETRY_S if _job.problem else REPEAT_S
            if _job.running or time.monotonic() - _job.ended < wait:
                return _job
        previous = _job if _job is not None and _job.running else None
        if previous is not None:
            previous.replaced.set()
        _job = Job(wanted, previous)
        _job.thread.start()
        return _job


def stop_others(teams: Sequence[Team]) -> None:
    """Un análisis nuevo necesita la fuente: el trabajo de otro partido se detiene al terminar el partido en curso."""
    wanted = tuple((int(i), str(name)) for i, name in teams)
    with _lock:
        if _job is not None and _job.running and _job.teams != wanted:
            _job.replaced.set()


def status_text(teams: Sequence[Team]) -> Optional[str]:
    """Qué decirle al usuario; None si no hay nada pendiente."""
    job = _job
    if job is None or job.teams != tuple((int(i), str(name)) for i, name in teams):
        return None
    if job.problem:
        return f"Historial de {data_config()['official_matches']} partidos sin completar: {job.problem}. Se retoma más tarde."
    if not job.running:
        return None
    if job.progress is None:
        return "Revisando en segundo plano el historial de los dos equipos."
    name, i, total = job.progress
    return f"Completando en segundo plano el historial de {name}: {i} de {total}. El análisis ya se puede usar."
