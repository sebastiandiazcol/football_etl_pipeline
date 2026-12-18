"""Cliente HTTP pausado de los deportes nuevos: pausa, reintento único, tope y parada ante 403/429."""
import pytest


class _Resp:
    def __init__(self, status, payload=None, text="{}"):
        self.status_code, self._payload, self.text = status, payload, text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class _Session:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params))
        return self.responses.pop(0)


def _client(responses, **kw):
    from sports.http import ApiClient

    sleeps = []
    kw.setdefault("pause_s", 1.0)
    kw.setdefault("max_requests", 10)
    c = ApiClient(session=_Session(responses), sleep=sleeps.append, clock=lambda: 100.0, jitter=lambda a, b: 0.0, **kw)
    return c, sleeps


def test_stops_on_429():
    from sports.http import StopRun

    c, _ = _client([_Resp(200, {"a": 1}), _Resp(429)])
    assert c.get_json("u") == (200, {"a": 1})
    with pytest.raises(StopRun):
        c.get_json("u")
    assert c.count == 2


def test_respects_pause():
    c, sleeps = _client([_Resp(200, {}), _Resp(200, {})], pause_s=1.5)
    c.get_json("u")
    c.get_json("u")
    assert sleeps and sleeps[-1] >= 1.5


def test_retries_once_on_500():
    c, _ = _client([_Resp(500), _Resp(200, {"a": 1})])
    assert c.get_json("u") == (200, {"a": 1})
    assert c.count == 2


def test_max_requests():
    from sports.http import StopRun

    c, _ = _client([_Resp(200, {}), _Resp(200, {})], max_requests=1)
    c.get_json("u")
    with pytest.raises(StopRun):
        c.get_json("u")


def test_non_json_returns_none():
    c, _ = _client([_Resp(200, None)])
    assert c.get_json("u") == (200, None)
