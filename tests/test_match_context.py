"""B2 paso 5 (informativo, no entra al modelo): posición en la tabla y próximo partido (365Scores, verificado 19/12)."""
import pandas as pd

from analysis import match_context as MC

_REAL_GET_JSON = MC._get_json      # conftest lo reemplaza en todas las pruebas; esta lo necesita de verdad

STANDINGS = {"standings": [{"competitionId": 17, "rows": [
    {"competitor": {"id": 236, "name": "Lazio"}, "position": 1, "gamePlayed": 16, "gamesWon": 13, "gamesEven": 3,
     "gamesLost": 0, "for": 40, "against": 15, "points": 42.0},
    {"competitor": {"id": 227, "name": "AC Milan"}, "position": 3, "gamePlayed": 15, "gamesWon": 10, "gamesEven": 4,
     "gamesLost": 1, "for": 31, "against": 15, "points": 34.0}]}]}
FIXTURES = {"games": [
    {"id": 4732585, "startTime": "2026-12-19T12:00:00-05:00", "homeCompetitor": {"id": 227, "name": "AC Milan"},
     "awayCompetitor": {"id": 6117, "name": "Como"}, "competitionDisplayName": "Serie A"},
    {"id": 4732575, "startTime": "2027-01-02T14:45:00-05:00", "homeCompetitor": {"id": 9, "name": "Monza"},
     "awayCompetitor": {"id": 227, "name": "AC Milan"}, "competitionDisplayName": "Serie A"}]}


def test_table_row_text_and_missing_team():
    assert MC.table_text(STANDINGS, 227) == "3.º, 34 pts en 15 PJ (10 G, 4 E, 1 P; goles 31:15)"
    assert MC.table_text(STANDINGS, 999) is None
    assert MC.table_text(None, 227) is None


def test_next_match_after_today():
    nxt = MC.next_match(FIXTURES, 227, game_id=4732585, kickoff="2026-12-19T12:00:00-05:00")
    assert nxt == {"date": "2027-01-02", "opponent": "Monza", "venue": "visitante", "competition": "Serie A",
                   "days_after": 14}
    assert MC.next_match({"games": []}, 227, 4732585, "2026-12-19T12:00:00-05:00") is None


def test_context_lines_without_network_say_sin_dato(monkeypatch):
    monkeypatch.setattr(MC, "_get_json", lambda *a, **k: None)
    MC._CACHE.clear()
    info = {"competition_id": 17, "game_id": 1, "start_time": "2026-12-19T12:00:00-05:00",
            "home": {"team_id": 227, "name": "AC Milan"}, "away": {"team_id": 6117, "name": "Como"}}
    ctx = MC.match_context(info)
    lines = MC.context_lines(ctx)
    assert any("Tabla" in l and "sin dato" in l for l in lines)
    assert any("Próximo partido de AC Milan" in l and "sin dato" in l for l in lines)


def test_context_with_data(monkeypatch):
    calls = []

    def fake(url, params):
        calls.append(url)
        return STANDINGS if "standings" in url else FIXTURES
    monkeypatch.setattr(MC, "_get_json", fake)
    monkeypatch.setattr(MC, "_now", lambda: pd.Timestamp("2026-12-19T10:00:00-05:00"))
    MC._CACHE.clear()
    info = {"competition_id": 17, "game_id": 4732585, "start_time": "2026-12-19T12:00:00-05:00",
            "home": {"team_id": 227, "name": "AC Milan"}, "away": {"team_id": 6117, "name": "Como"}}
    lines = MC.context_lines(MC.match_context(info))
    assert any("AC Milan 3.º, 34 pts" in l for l in lines)
    assert any("Próximo partido de AC Milan:** 2027-01-02 vs Monza (visitante, Serie A), 14 días después" in l for l in lines)
    assert len(calls) == 3


def test_export_shows_table_and_next_match(fixture_json, fresh_dbs, monkeypatch):
    from analysis.export_md import build_export
    from tests.test_dossier import _result_odds

    monkeypatch.setattr(MC, "_get_json", lambda url, params: STANDINGS if "standings" in url else FIXTURES)
    monkeypatch.setattr(MC, "_now", lambda: pd.Timestamp("2026-08-01T10:00:00-05:00"))
    MC._CACHE.clear()
    out = build_export(_result_odds(fixture_json, fresh_dbs))
    sec = out["md"][out["md"].index("## 2. Partido"):out["md"].index("## 3. Alertas")]
    assert "**Tabla (365Scores, informativo):**" in sec and "Próximo partido de" in sec
    assert "match_context" in out["json"]


def test_cup_without_table_uses_each_teams_league(monkeypatch):
    asked = []

    def fake(url, params):
        asked.append(params.get("competitions"))
        if "standings" not in url:
            return FIXTURES
        return {**STANDINGS, "competitions": [{"id": 17, "name": "Serie A"}]} if params["competitions"] == 17 else {"standings": []}
    monkeypatch.setattr(MC, "_get_json", fake)
    monkeypatch.setattr(MC, "_now", lambda: pd.Timestamp("2026-12-19T10:00:00-05:00"))
    MC._CACHE.clear()
    info = {"competition_id": 900, "game_id": 1, "start_time": "2026-12-19T12:00:00-05:00",
            "home": {"team_id": 227, "name": "AC Milan", "league_id": 17}, "away": {"team_id": 555, "name": "Otro", "league_id": 17}}
    table = MC.match_context(info)["table"]
    assert table["home"].startswith("3.º, 34 pts") and table["home"].endswith("en Serie A") and table["away"] is None
    assert asked.count(17) == 1                                   # la misma liga se pide una sola vez


def test_past_match_shows_the_table_before_it(fresh_dbs, monkeypatch):
    """La tabla de 365Scores es la de hoy: para un partido jugado ya trae su resultado y los posteriores."""
    from tests.test_league_table import SIX, _sync

    asked = []
    monkeypatch.setattr(MC, "_get_json", lambda url, params: asked.append(url) or FIXTURES)
    MC._CACHE.clear()
    info = {"competition_id": 11, "season_num": 99, "stage_num": 1, "group_num": None, "start_time": SIX[4]["startTime"],
            "home": {"team_id": 11, "name": "A", "league_id": 11}, "away": {"team_id": 14, "name": "B", "league_id": 11}}
    assert MC.match_context(info)["table"] == {"home": None, "away": None}          # liga sin guardar: nunca la de hoy
    _sync(SIX)
    lines = MC.context_lines(MC.match_context(info))
    assert lines[0].startswith("- **Tabla antes del partido (")
    assert "A 2.º, 4 pts en 2 PJ (1 G, 1 E, 0 P; goles 3:1)" in lines[0] and "B 3.º, 0 pts en 1 PJ" in lines[0]
    assert not [u for u in asked if "standings" in u]


def test_blowout_is_marked_and_says_it_counts_in_full():
    from analysis import robust
    from core import template

    d = robust.flag_matches(pd.DataFrame({"match_id": [1, 2], "goals_for": [0, 1], "goals_against": [5, 1]}))
    assert "cuenta completa" in d["flag_reasons"][0] and list(robust.outlier_weights(d, "atenuar")) == [1.0, 1.0]
    assert "las goleadas se marcan pero cuentan completas" in template.PROMPT and "estado del césped" in template.PROMPT


def test_context_get_json_none_when_blocked():
    from sports.http import ApiClient, Pacer
    from tests._http_fakes import FakeSession

    p = Pacer(0.0)
    p.block("HTTP 429")
    session = FakeSession([])
    assert _REAL_GET_JSON("https://x/standings/", {}, client=ApiClient(0, 5, session=session, pacer=p)) is None
    assert session.calls == []
