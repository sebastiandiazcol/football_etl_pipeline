"""El portero titular sale solo de la alineación publicada: nadie lo elige ni lo confirma en pantalla."""
from datetime import datetime

from sports.config import load_sport
from sports.service import match_view


def _game(status_home, status_away):
    side = lambda i, st: {"id": i, "name": f"Equipo {i}", "lineups": {"members": [  # noqa: E731
        {"id": i * 10, "statusText": st, "position": {"name": "Goalie"}},
        {"id": i * 10 + 1, "statusText": st, "position": {"name": "Forward"}},
        {"id": i * 10 + 2, "statusText": "Missing", "position": {"name": "Goalie"}}]}}
    return {"game": {"id": 1, "statusGroup": 2, "startTime": "2027-02-03T19:00:00-05:00", "homeCompetitor": side(1, status_home),
                     "awayCompetitor": side(2, status_away)}}


def test_goalie_read_from_published_lineup():
    v = match_view(load_sport("nhl"), _game("Starting", "Starting"), datetime(2027, 2, 3, 20))
    assert v["lineup"] == "oficial"
    assert v["goalies"] == {"home": {"player_id": 10, "status": "confirmado"}, "away": {"player_id": 20, "status": "confirmado"}}


def test_without_lineup_there_is_no_guess():
    v = match_view(load_sport("nhl"), _game("Starting", "Substitute"), datetime(2027, 2, 3, 20))
    assert v["lineup"] is None and v["goalies"]["away"] is None


def test_no_screen_asks_to_confirm_or_edit_names():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    for p in [*root.glob("ui/*.py"), *root.glob("analysis/*.py"), *root.glob("sports/**/*.py"), root / "app.py"]:
        t = p.read_text(encoding="utf-8")
        assert "player_aliases" not in t and "confírmalo" not in t, p
