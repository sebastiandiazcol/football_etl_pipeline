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


# --- pausa y bloqueo comunes a todos los clientes de una fuente (sección 1) ---

from tests._http_fakes import FakeResp, FakeSession  # noqa: E402


def test_block_after_429_stops_other_clients():
    from sports.http import ApiClient, Pacer, StopRun

    p = Pacer(0.0, cooldown_s=900)
    a = ApiClient(0, 10, session=FakeSession([FakeResp(429)]), pacer=p)
    b_session = FakeSession([FakeResp(200, {"ok": 1})])
    b = ApiClient(0, 10, session=b_session, pacer=p)
    with pytest.raises(StopRun):
        a.get_json("u")
    with pytest.raises(StopRun):
        b.get_json("u")
    assert b_session.calls == []


def test_403_also_blocks_the_source():
    from sports.http import ApiClient, Pacer, StopRun

    p = Pacer(0.0)
    with pytest.raises(StopRun):
        ApiClient(0, 10, session=FakeSession([FakeResp(403)]), pacer=p).get_json("u")
    assert "403" in p.blocked()


def test_block_expires_after_cooldown(monkeypatch):
    import sports.http as h

    now = [1000.0]
    monkeypatch.setattr(h, "CLOCK", lambda: now[0])
    p = h.Pacer(0.0, cooldown_s=900)
    p.block("HTTP 429")
    assert p.blocked()
    now[0] += 901
    assert p.blocked() is None


def test_shared_pacer_waits_between_clients(monkeypatch):
    import sports.http as h

    sleeps = []
    monkeypatch.setattr(h, "SLEEP", sleeps.append)
    monkeypatch.setattr(h, "CLOCK", lambda: 50.0)
    monkeypatch.setattr(h, "JITTER", lambda a, b: 0.0)
    p = h.Pacer(2.0)
    h.ApiClient(0, 10, session=FakeSession([FakeResp(200, {})]), pacer=p).get_json("u")
    h.ApiClient(0, 10, session=FakeSession([FakeResp(200, {})]), pacer=p).get_json("u")
    assert sleeps == [2.0]


def test_shared_pacer_is_one_per_name():
    from sports.http import shared_pacer

    assert shared_pacer("x", 1.0, 60) is shared_pacer("x", 1.0, 60)
    assert shared_pacer("x", 1.0, 60) is not shared_pacer("y", 1.0, 60)


def test_waiting_turn_stops_when_the_source_says_stop():
    """Quien espera su turno mientras otra sesión recibe un 429 ya no pregunta, y nunca hay dos peticiones a la vez."""
    import threading
    import time

    from sports.http import ApiClient, Pacer, StopRun

    asking, answer = threading.Event(), []

    class Slow(FakeSession):
        def get(self, *args, **kwargs):
            asking.set()
            time.sleep(0.3)                                     # la otra sesión llega mientras esta espera la respuesta
            return super().get(*args, **kwargs)

    pacer, second = Pacer(0.0), FakeSession([FakeResp(200, {})])

    def other_session():
        asking.wait(5)
        try:
            answer.append(ApiClient(0, 10, session=second, pacer=pacer).get_json("b"))
        except StopRun as exc:
            answer.append(str(exc))

    worker = threading.Thread(target=other_session)
    worker.start()
    with pytest.raises(StopRun):
        ApiClient(0, 10, session=Slow([FakeResp(429)]), pacer=pacer).get_json("a")
    worker.join(5)
    assert second.calls == [] and "429" in answer[0]


def test_stop_reason_is_said_even_without_a_cooldown():
    from sports.http import ApiClient, Pacer, StopRun

    with pytest.raises(StopRun, match="429"):
        ApiClient(0, 10, session=FakeSession([FakeResp(429)]), pacer=Pacer(0.0, cooldown_s=0)).get_json("u")
