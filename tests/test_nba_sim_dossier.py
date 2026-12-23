"""La simulación conjunta conectada al dossier NBA: con posición de los jugadores, sus líneas y su tabla salen de los
mismos sorteos que el partido; sin ella, apagada o si falla, los números son los de antes."""
import pytest

from sports.basketball import player_bridge as nb
from tests import test_nba_player_bridge as B
from tests.test_nba_player_bridge import NO_AST, STAR, fresh_engine, player, prop  # noqa: F401

SIM = "nba-jugadores-v1+sim-v1"
TEAM = ("markets", "projection", "period_markets", "team_context")


@pytest.fixture(autouse=True)
def switched_on(monkeypatch):
    monkeypatch.setattr(B, "SIMULATION", True)


def off(monkeypatch):
    monkeypatch.setattr(B, "SIMULATION", False)


def test_the_switch_is_on_in_the_repository():
    from sports.config import load_sport

    assert load_sport("nba").raw["dossier"]["player_simulation"] is True


def test_player_rows_come_from_the_runs_and_team_rows_do_not_move(sport_json, monkeypatch):
    on = B.dossier(sport_json)
    sim = nb._LAST["sim"][2]
    off(monkeypatch)
    nb._LAST.clear()
    before = B.dossier(sport_json)
    for key in TEAM:
        assert on["json"][key] == before["json"][key], key
    for family, stat in B.FAMILIES.items():
        r, old = prop(on, STAR, family), prop(before, STAR, family)
        assert r["model_name"] == SIM and "mismos partidos simulados" in r["why"] and "simulación" in r["calc_name"]
        assert r["model"] == pytest.approx(sim.prob_over(STAR, stat, r["line"])) and r["proj"] == pytest.approx(sim.mean(STAR, stat))
        assert old["model_name"] == "nba-jugadores-v1" and r["exp_minutes"] == old["exp_minutes"]
        if 0.1 < r["model"] < 0.9:                                      # el ancho de hoy, alrededor del número simulado
            assert r["ci90"][1] - r["ci90"][0] == pytest.approx(old["ci90"][1] - old["ci90"][0], abs=1e-9)
    assert {(r["player_id"], r["family"]) for r in on["json"]["props"] if r["model"] is None} == \
           {(r["player_id"], r["family"]) for r in before["json"]["props"] if r["model"] is None}
    assert "simulación conjunta" in on["md"] and "simulación conjunta" not in before["md"]


def test_the_table_and_the_lines_show_the_same_projection(sport_json):
    d = B.dossier(sport_json)
    row = player(d, STAR)
    assert row["model_name"] == SIM
    assert row["stats"]["pts"]["proj"] == pytest.approx(prop(d, STAR, "player_points")["proj"])
    assert prop(d, NO_AST, "player_points")["model_name"] == "nba-simple-v3"


def test_without_positions_everything_stays_and_one_line_says_so(sport_json, monkeypatch):
    on = B.dossier(sport_json, position=False)
    assert "sim" not in nb._LAST                                        # ni siquiera se calcula
    off(monkeypatch)
    nb._LAST.clear()
    before = B.dossier(sport_json, position=False)
    assert on["json"] == before["json"]
    a, b = on["md"].splitlines(), before["md"].splitlines()
    assert len(a) == len(b)
    changed = [x for x, y in zip(a, b) if x != y]
    assert len(changed) == 1 and "simulación conjunta" in changed[0]


def test_a_simulation_that_fails_leaves_the_engines_numbers_and_says_so(sport_json, monkeypatch):
    from sports.basketball import game_sim as gs

    def broken(*a, **k):
        raise ValueError("roto")

    monkeypatch.setattr(gs, "simulate", broken)
    d = B.dossier(sport_json)
    r = prop(d, STAR, "player_points")
    assert r["model_name"] == "nba-jugadores-v1" and r["model"] == pytest.approx(B.engine()[STAR].stats["pts"].prob_over(r["line"]))
    assert "Sin simulación conjunta" in d["md"]
