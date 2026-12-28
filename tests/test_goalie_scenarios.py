"""Sección 10, segunda parte: «cada portero» en NHL.

Las filas de equipo que el archivo imprime se calculan otra vez con cada pareja de porteros que puede salir: el de hoy
y el de más titularidades de cada equipo. Es el mismo cálculo y los mismos filtros del archivo; solo cambia el portero.
La prueba fuerte: la columna de una pareja dice lo mismo que diría el archivo exportado con esos dos confirmados.
"""
import pytest

from tests.test_dossier_scope import sport_dossier

KEYS = ("model", "mix", "value", "column", "failed_value", "failed_fun")


def _team(d: dict, letters: str) -> dict:
    """Filas de equipo impresas en esas tablas, por su nombre y en el orden en que se imprimen (V1, V2… C1, C2…)."""
    rows = [s for s in d["json"]["selections"] if s.get("ref") and s["ref"][0] in letters and s["kind"] == "team"]
    return {s["label"]: s for s in sorted(rows, key=lambda s: (s["ref"][0] != "V", int(s["ref"][1:])))}


def _same(cell: dict, row: dict) -> None:
    for k in KEYS:
        if isinstance(row[k], float):
            assert cell[k] == pytest.approx(row[k], abs=1e-12), k
        else:
            assert cell[k] == row[k], k


def test_one_scenario_per_pair_of_goalies_who_may_start(sport_json):
    """Local: dos porteros con titularidades (1007, el confirmado, y 1008). Visitante: uno (107)."""
    sc = sport_dossier(sport_json, "nhl", goalies=True)["json"]["scenarios"]["goalies"]
    assert [(p["id"], p["home"]["player_id"], p["away"]["player_id"], p["today"]) for p in sc["pairs"]] == [
        ("P1", 1007, 107, True), ("P2", 1008, 107, False)]
    assert [p["home"]["name"] for p in sc["pairs"]] == ["Portero 1007", "Portero 1008"]
    one, two = sc["pairs"]
    # 1008 para menos (25 de 30 contra 28 de 30): con él su equipo recibe más goles y el rival espera más
    assert two["home"]["factor"] > one["home"]["factor"] and two["mu_away"] > one["mu_away"]
    assert two["mu_home"] == pytest.approx(one["mu_home"])                  # el portero visitante es el mismo


def test_the_pair_of_today_is_the_printed_row(sport_json):
    d = sport_dossier(sport_json, "nhl", goalies=True)
    printed = _team(d, "VC")
    rows = d["json"]["scenarios"]["goalies"]["rows"]
    assert printed and [r["label"] for r in rows] == list(printed)          # las impresas, en su orden
    for r in rows:
        assert r["ref"] == printed[r["label"]]["ref"]
        _same(r["by_pair"]["P1"], printed[r["label"]])
        assert r["by_pair"]["P1"]["min_odds"] == printed[r["label"]]["min_odds_even"]      # candidata: 1 ÷ mezcla


def test_another_pair_says_what_a_new_export_would_say(sport_json):
    """Si sale el otro portero, la columna P2 es la fila del archivo exportado con ese portero confirmado."""
    rows = sport_dossier(sport_json, "nhl", goalies=True)["json"]["scenarios"]["goalies"]["rows"]
    again = {s["label"]: s for s in sport_dossier(sport_json, "nhl", goalies=True, confirmed=(1008, 107))["json"]["selections"]}
    moved = 0
    for r in rows:
        _same(r["by_pair"]["P2"], again[r["label"]])
        moved += abs(r["by_pair"]["P2"]["model"] - r["by_pair"]["P1"]["model"]) > 1e-6
    assert moved                                                             # y no es la misma cuenta repetida


def test_without_a_confirmed_goalie_the_blocked_team_rows_get_their_scenarios(sport_json):
    d = sport_dossier(sport_json, "nhl", goalies=True, confirmed=None)
    sc = d["json"]["scenarios"]["goalies"]
    assert [p["today"] for p in sc["pairs"]] == [False, False]              # nadie confirmado: ninguna es «la de hoy»
    blocked = _team(d, "F")
    assert blocked and all(s["failed_fun"] == ["portero sin confirmar"] for s in blocked.values())
    assert [r["label"] for r in sc["rows"]] == list(blocked)
    confirmed = {s["label"]: s for s in sport_dossier(sport_json, "nhl", goalies=True)["json"]["selections"]}
    for r in sc["rows"]:
        _same(r["by_pair"]["P1"], confirmed[r["label"]])
    # el archivo sigue sin selecciones: el escenario no desbloquea nada
    assert all("portero sin confirmar" in s["failed_fun"] for s in d["json"]["selections"])


def test_the_table_goes_in_section_5_after_what_to_confirm(sport_json):
    md = sport_dossier(sport_json, "nhl", goalies=True)["md"]
    assert md.index("### Qué confirmar antes de apostar") < md.index("### Escenarios por portero") < md.index("## 6. Fallan")
    block = md[md.index("### Escenarios por portero"):md.index("## 6. Fallan")]
    assert "| P1 (hoy) | Portero 1007 (" in block and "| P2 | Portero 1008 (" in block
    assert "| N.º | Selección | Cuota | P1 (hoy) | P2 |" in block
    assert "· CANDIDATA |" in block
    assert "modelo → mezcla · cuota mínima" in block


def test_no_goalie_history_or_other_sport_no_scenarios(sport_json):
    plain = sport_dossier(sport_json, "nhl")                                 # sin historial de porteros
    assert plain["json"]["scenarios"] == {"goalies": None} and "### Escenarios por portero" not in plain["md"]
    nba = sport_dossier(sport_json, "nba")
    assert nba["json"]["scenarios"] == {} and "Escenarios por portero" not in nba["md"]
    assert '"Escenarios: falta un compañero"' in nba["md"]                    # el prompt de NBA nombra el suyo


def test_what_to_confirm_points_at_the_scenarios(sport_json):
    ok = sport_dossier(sport_json, "nhl", goalies=True)
    item = next(i for i in ok["json"]["confirm"] if i["what"].startswith("Que sigan de titulares"))
    assert "«Escenarios por portero»" in item["otherwise"] and "se descartan" in item["otherwise"]
    wait = sport_dossier(sport_json, "nhl", goalies=True, confirmed=None)
    item = next(i for i in wait["json"]["confirm"] if i["what"].startswith("Que se confirme el portero"))
    assert "«Escenarios por portero»" in item["otherwise"] and "vuelve a exportar" in item["otherwise"]
