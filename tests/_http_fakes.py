"""Dobles sin red para el cliente HTTP: respuestas y sesión que anota cada petición."""


class FakeResp:
    def __init__(self, status, payload=None, text="{}"):
        self.status_code, self._payload, self.text = status, payload, text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeSession:
    """Devuelve las respuestas en orden; una petición de más es un error de la prueba, no un fallo de red."""

    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params))
        if not self.responses:
            raise AssertionError(f"petición inesperada: {url} {params}")
        return self.responses.pop(0)
