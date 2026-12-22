"""Cliente de 365Scores para fútbol: configuración y pausa compartida por todo el proceso."""


def test_football_client_reads_config_and_shares_pacer():
    from extract.api_client import football_client, football_pacer

    a, b = football_client(), football_client(max_requests=3)
    assert a.pacer is b.pacer is football_pacer()
    assert football_pacer().pause_s == 2.0 and football_pacer().cooldown_s == 900
    assert a.max_requests == 1500 and b.max_requests == 3


def test_squads_go_through_the_football_client(monkeypatch):
    """Las plantillas también se piden a 365Scores: su 429 detiene a las demás y, con la fuente en pausa, no salen."""
    from core import squads
    from extract.api_client import football_pacer
    from tests._http_fakes import FakeResp, FakeSession

    session = FakeSession([FakeResp(429)])
    monkeypatch.setattr("sports.http.requests.Session", lambda: session)
    monkeypatch.setattr(squads, "_CACHE", {})
    assert squads.fetch_squads([131, 154]) == {} and "429" in football_pacer().blocked()
    assert squads.fetch_squads([131, 154]) == {} and len(session.calls) == 1


def test_bwin_history_goes_through_the_football_client(monkeypatch, tmp_path):
    from extract.api_client import football_pacer
    from tests._http_fakes import FakeResp, FakeSession
    from tools import bwin_history

    session, connect = FakeSession([FakeResp(429)]), bwin_history.connect
    monkeypatch.setattr("sports.http.requests.Session", lambda: session)
    monkeypatch.setattr(bwin_history, "connect", lambda: connect(tmp_path / "bwin.db"))
    monkeypatch.setattr(bwin_history, "pending", lambda sport, conn: [1, 2])
    monkeypatch.setattr("sys.argv", ["bwin_history", "football"])
    assert bwin_history.main() == 1 and len(session.calls) == 1
    assert football_pacer().blocked()
