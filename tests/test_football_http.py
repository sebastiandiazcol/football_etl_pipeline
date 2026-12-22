"""Cliente de 365Scores para fútbol: configuración y pausa compartida por todo el proceso."""


def test_football_client_reads_config_and_shares_pacer():
    from extract.api_client import football_client, football_pacer

    a, b = football_client(), football_client(max_requests=3)
    assert a.pacer is b.pacer is football_pacer()
    assert football_pacer().pause_s == 2.0 and football_pacer().cooldown_s == 900
    assert a.max_requests == 1500 and b.max_requests == 3
