"""19/12 fallo «Sin partidos disponibles para Osasuna»: la consulta del historial dice por qué falló y no se guarda
vacía en caché. Desde la sección 1 pasa por el cliente con pausa (sin red en las pruebas)."""
import requests

from analysis import strength
from tests._http_fakes import FakeResp, FakeSession


def _client(*responses):
    from sports.http import ApiClient, Pacer

    session = FakeSession(responses)
    return ApiClient(0, 10, session=session, pacer=Pacer(0.0)), session


class _Timeout:
    def __init__(self):
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(url)
        raise requests.Timeout("t")


def test_problem_recorded_per_cause():
    cases = (((FakeResp(429),), "429"), ((FakeResp(403),), "403"), ((FakeResp(200, {"games": []}),), "sin partidos"),
             ((FakeResp(503), FakeResp(503)), "503"), ((FakeResp(200, None),), "no válida"))
    for responses, expect in cases:
        client, _ = _client(*responses)
        assert strength.fetch_team_results(143, client=client) == []
        assert expect in strength.last_problem(143)

    from sports.http import ApiClient, Pacer

    client = ApiClient(0, 10, session=_Timeout(), pacer=Pacer(0.0))
    assert strength.fetch_team_results(143, client=client) == [] and "tiempo" in strength.last_problem(143)
    client, _ = _client(FakeResp(200, {"games": [{"id": 1}]}))
    assert strength.fetch_team_results(143, client=client) == [{"id": 1}] and strength.last_problem(143) is None


def test_team_results_blocked_does_not_touch_network():
    from sports.http import ApiClient, Pacer

    p = Pacer(0.0)
    p.block("HTTP 429")
    session = FakeSession([])
    assert strength.fetch_team_results(131, client=ApiClient(0, 5, session=session, pacer=p)) == []
    assert session.calls == [] and "429" in strength.last_problem(131)
    assert strength.retryable(strength.last_problem(131)) is False


def test_default_client_is_the_shared_football_one():
    from extract.api_client import football_pacer

    football_pacer().block("HTTP 429")
    assert strength.fetch_team_results(131) == [] and "429" in strength.last_problem(131)


def test_retryable():
    assert strength.retryable("sin respuesta a tiempo") and strength.retryable("HTTP 503")
    assert strength.retryable(strength.NO_RESPONSE)
    assert not strength.retryable("HTTP 429: 365Scores limitó las consultas")
    assert not strength.retryable("la API respondió sin partidos") and not strength.retryable(None)
