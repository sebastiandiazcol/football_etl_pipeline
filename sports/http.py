# sports/http.py
"""Cliente HTTP prudente: pausa entre peticiones, un reintento ante 5xx o fallo de red, tope por ejecución y parada
inmediata si el servidor responde 403 o 429 (señal de bloqueo: no se insiste)."""
from __future__ import annotations

import random
import time
from typing import Callable, Optional, Tuple

import requests

BASE = "https://webws.365scores.com/web"
SITE = "https://webws.365scores.com"
BASE_PARAMS = {"appTypeId": 5, "langId": 14, "timezoneName": "America/Bogota"}
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/124.0 Safari/537.36"}
TIMEOUT_S = 20.0


class StopRun(RuntimeError):
    """La descarga debe detenerse (403/429 o tope de peticiones)."""


class ApiClient:
    def __init__(self, pause_s: float, max_requests: int, session=None, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, jitter: Callable[[float, float], float] = random.uniform):
        self.pause_s, self.max_requests = float(pause_s), int(max_requests)
        self.session = session or requests.Session()
        self._sleep, self._clock, self._jitter = sleep, clock, jitter
        self.count = 0
        self._last: Optional[float] = None

    def _wait(self) -> None:
        if self._last is None:
            return
        wait = self.pause_s + self._jitter(0.0, self.pause_s / 2) - (self._clock() - self._last)
        if wait > 0:
            self._sleep(wait)

    def _request(self, url: str, params: Optional[dict]):
        if self.count >= self.max_requests:
            raise StopRun(f"tope de {self.max_requests} peticiones alcanzado")
        self._wait()
        self.count += 1
        self._last = self._clock()
        try:
            return self.session.get(url, params=params, headers=HEADERS, timeout=TIMEOUT_S)
        except requests.RequestException:
            return None

    def get_json(self, url: str, params: Optional[dict] = None) -> Tuple[int, Optional[dict]]:
        """(código HTTP, JSON). JSON None si no es 200 o no se puede leer; código 0 si no hubo respuesta."""
        response = None
        for attempt in range(2):
            response = self._request(url, params)
            status = getattr(response, "status_code", 0)
            if status in (403, 429):
                raise StopRun(f"el servidor respondió {status}: se detiene la descarga")
            if response is not None and status < 500:
                break
        status = getattr(response, "status_code", 0)
        if status != 200:
            return status, None
        try:
            return status, response.json()
        except ValueError:
            return status, None
