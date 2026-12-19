"""19/12 fallo «Sin partidos disponibles para Osasuna»: la consulta del historial dice por qué falló y no se guarda
vacía en caché."""
import requests

from analysis import strength


class _Resp:
    def __init__(self, code, payload=None):
        self.status_code, self._p = code, payload

    def json(self):
        if self._p is None:
            raise ValueError("no json")
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def test_problem_recorded_per_cause(monkeypatch):
    for resp, expect in ((_Resp(429), "429"), (_Resp(403), "403"), (_Resp(200, {"games": []}), "sin partidos"),
                         (_Resp(503), "503"), (_Resp(200, None), "no válida")):
        monkeypatch.setattr(strength.requests, "get", lambda *a, _r=resp, **k: _r)
        assert strength.fetch_team_results(143) == []
        assert expect in strength.last_problem(143)

    def boom(*a, **k):
        raise requests.Timeout("t")
    monkeypatch.setattr(strength.requests, "get", boom)
    assert strength.fetch_team_results(143) == [] and "tiempo" in strength.last_problem(143)
    monkeypatch.setattr(strength.requests, "get", lambda *a, **k: _Resp(200, {"games": [{"id": 1}]}))
    assert strength.fetch_team_results(143) == [{"id": 1}] and strength.last_problem(143) is None


def test_retryable():
    assert strength.retryable("sin respuesta a tiempo") and strength.retryable("HTTP 503")
    assert not strength.retryable("HTTP 429: 365Scores limitó las consultas")
    assert not strength.retryable("la API respondió sin partidos") and not strength.retryable(None)
