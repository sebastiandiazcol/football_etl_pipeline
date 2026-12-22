# sports/http.py
"""Cliente HTTP prudente: pausa entre peticiones, un reintento ante 5xx o fallo de red, tope por ejecución y parada
inmediata si el servidor responde 403 o 429 (señal de bloqueo: no se insiste).

Con un `Pacer` compartido (`shared_pacer`), la pausa y el bloqueo valen para todos los clientes de esa fuente en el
proceso: dos sesiones de la app no piden a la vez y un 429 de una detiene a la otra durante `cooldown_s`, también si ya
esperaba su turno."""
from __future__ import annotations

import random
import threading
import time
from contextlib import contextmanager
from typing import Callable, Dict, Iterator, Optional, Tuple

import requests

BASE = "https://webws.365scores.com/web"
SITE = "https://webws.365scores.com"
BASE_PARAMS = {"appTypeId": 5, "langId": 14, "timezoneName": "America/Bogota"}
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/124.0 Safari/537.36"}
TIMEOUT_S = 20.0


# Reloj, espera y azar de los `Pacer`; se leen en cada llamada para que las pruebas los reemplacen.
SLEEP: Callable[[float], None] = time.sleep
CLOCK: Callable[[], float] = time.monotonic
JITTER: Callable[[float, float], float] = random.uniform


class StopRun(RuntimeError):
    """La descarga debe detenerse (403/429 o tope de peticiones)."""


class Pacer:
    """Pausa entre peticiones y bloqueo tras 403/429, comunes a todos los clientes que lo comparten."""

    def __init__(self, pause_s: float, cooldown_s: float = 900.0, label: str = "El servidor"):
        self.pause_s, self.cooldown_s, self.label = float(pause_s), float(cooldown_s), label
        self._lock = threading.Lock()          # una petición a la vez: el turno dura hasta que llega la respuesta
        self._last: Optional[float] = None
        self._block: Tuple[Optional[float], str] = (None, "")

    @contextmanager
    def turn(self) -> Iterator[None]:
        """Turno para una petición, con su pausa; se cede al salir. Si la respuesta pide parar, `block` va dentro: así quien
        espera ya no pregunta. Lanza `StopRun` si la fuente está en pausa obligada."""
        with self._lock:
            reason = self.blocked()
            if reason:
                raise StopRun(reason)
            if self._last is not None:
                wait = self.pause_s + JITTER(0.0, self.pause_s / 2) - (CLOCK() - self._last)
                if wait > 0:
                    SLEEP(wait)
            self._last = CLOCK()
            yield

    def block(self, reason: str) -> None:
        self._block = (CLOCK() + self.cooldown_s, reason)

    def blocked(self) -> Optional[str]:
        """Texto para el usuario si la fuente está en pausa obligada; None si se puede pedir."""
        until, reason = self._block
        if until is None:
            return None
        left = until - CLOCK()
        if left <= 0:
            return None
        minutes = max(1, int(round(left / 60)))
        return (f"{self.label} pidió parar ({reason}): no se le pide nada durante {int(self.cooldown_s // 60)} minutos "
                f"(faltan {minutes}).")


_PACERS: Dict[str, Pacer] = {}
_PACERS_LOCK = threading.Lock()


def shared_pacer(name: str, pause_s: float, cooldown_s: float, label: Optional[str] = None) -> Pacer:
    """El `Pacer` del proceso para la fuente `name` (se crea la primera vez)."""
    with _PACERS_LOCK:
        pacer = _PACERS.get(name)
        if pacer is None:
            pacer = _PACERS[name] = Pacer(pause_s, cooldown_s, label or name)
        return pacer


class ApiClient:
    def __init__(self, pause_s: float, max_requests: int, session=None, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, jitter: Callable[[float, float], float] = random.uniform,
                 pacer: Optional[Pacer] = None):
        self.pause_s, self.max_requests = float(pause_s), int(max_requests)
        self.pacer = pacer
        self.session = session or requests.Session()
        self._sleep, self._clock, self._jitter = sleep, clock, jitter
        self.count = 0
        self._last: Optional[float] = None

    @contextmanager
    def _own_turn(self) -> Iterator[None]:
        """Sin `Pacer`: la pausa es solo la de este cliente."""
        if self._last is not None:
            wait = self.pause_s + self._jitter(0.0, self.pause_s / 2) - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
        self._last = self._clock()
        yield

    def _request(self, url: str, params: Optional[dict]):
        """La respuesta; None si no hubo. Un 403/429 lanza `StopRun` y, con `Pacer`, detiene a los demás clientes."""
        if self.count >= self.max_requests:
            raise StopRun(f"tope de {self.max_requests} peticiones alcanzado")
        with self.pacer.turn() if self.pacer is not None else self._own_turn():
            self.count += 1
            try:
                response = self.session.get(url, params=params, headers=HEADERS, timeout=TIMEOUT_S)
            except requests.RequestException:
                return None
            if response.status_code in (403, 429):
                if self.pacer is None:
                    raise StopRun(f"el servidor respondió {response.status_code}: se detiene la descarga")
                self.pacer.block(f"HTTP {response.status_code}")
                raise StopRun(self.pacer.blocked() or f"HTTP {response.status_code}")
            return response

    def get_json(self, url: str, params: Optional[dict] = None) -> Tuple[int, Optional[dict]]:
        """(código HTTP, JSON). JSON None si no es 200 o no se puede leer; código 0 si no hubo respuesta."""
        response = None
        for attempt in range(2):
            response = self._request(url, params)
            if response is not None and response.status_code < 500:
                break
        status = getattr(response, "status_code", 0)
        if status != 200:
            return status, None
        try:
            return status, response.json()
        except ValueError:
            return status, None
