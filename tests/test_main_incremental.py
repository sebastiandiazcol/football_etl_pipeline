def test_finished_ids_most_recent_first(fixture_json):
    from main import finished_match_ids

    games = fixture_json("results_team_131.json")["games"]
    ids = finished_match_ids(games, 3)
    assert ids == [4750685, 4750774, 4828427]


def test_process_team_matches_skips_existing(fixture_json, fresh_dbs, monkeypatch):
    import main

    calls = []
    monkeypatch.setattr(main, "run_full_pipeline", lambda mid: calls.append(mid))
    games = fixture_json("results_team_131.json")["games"]
    n = main.process_team_matches(131, max_matches=3, skip_match_ids={4750774}, games=games)
    assert calls == [4750685, 4828427] and n == 2
