"""Informe de calidad de los datos guardados (`tools/data_quality_report.py`): cuenta bien, no escribe y lee bases viejas."""
from pathlib import Path

import pytest
from sqlalchemy import text

from db.database import DATA_DIR
from tests.test_silver_to_gold import _gold
from tools import data_quality_report as report


@pytest.fixture
def sample(fixture_json, fresh_dbs):
    """Un partido de verdad (dos filas de equipo) y lo que se le daña a propósito."""
    engine = _gold(fixture_json, fresh_dbs)

    def damage(*statements):
        with engine.begin() as conn:
            for sql in statements:
                conn.execute(text(sql))
        return report.measure(DATA_DIR)
    return damage


def test_healthy_match(sample):
    d = sample()
    assert (d["Partidos"], d["Equipos"]) == (1, 2)
    assert d["Partido y equipo repetidos"] == d["Tiros repetidos"] == d["Tiros en el minuto 0"] == 0
    assert d["1T + 2T distinto del total: corners"] == d["Tiros de los jugadores distintos de los del equipo"] == 0


def test_counts_what_does_not_add_up(sample):
    d = sample("UPDATE fact_team_match SET corners_for = corners_for + 1 WHERE team_id = 131",
               "UPDATE fact_team_match SET total_shots_for = total_shots_for + 1, total_shots_ht_for = total_shots_ht_for + 1 WHERE team_id = 131",
               "UPDATE fact_shot SET minute = 0 WHERE id = (SELECT MIN(id) FROM fact_shot)",
               "INSERT INTO fact_shot (match_id, team_id, player_id, minute, added_time, xg, outcome_name, position_x, position_y) "
               "SELECT match_id, team_id, player_id, minute, added_time, xg, outcome_name, position_x, position_y FROM fact_shot WHERE id = (SELECT MAX(id) FROM fact_shot)",
               "UPDATE fact_team_match SET fouls_for = NULL WHERE team_id = 154",
               "INSERT INTO data_check (match_id, team_id, \"check\", stat) VALUES (4750685, 131, 'mitades', 'corners'), (4750685, 154, 'mitades', 'corners')")
    assert d["1T + 2T distinto del total: corners"] == 1 and d["Tiros de los jugadores distintos de los del equipo"] == 1
    assert d["Tiros en el minuto 0"] == 1 and d["Tiros repetidos"] == 1 and d["Sin dato: fouls"] == 1
    assert d["Marcas en data_check: mitades"] == 2


def test_reads_a_base_from_before_and_writes_nothing(sample, tmp_path, capsys):
    """La versión anterior no tenía `data_check` ni la adición de los tiros."""
    sample("DROP TABLE data_check", "ALTER TABLE fact_shot DROP COLUMN added_time")
    content = Path(DATA_DIR, "03_gold.db").read_bytes()
    assert report.main(["--data", DATA_DIR, "--before", DATA_DIR]) == 0
    out = capsys.readouterr().out
    assert out.startswith("| Control | Antes | Después |") and "| Partidos | 1 | 1 |" in out
    assert "| Tiros con minutos de adición | no existía | no existía |" in out
    assert Path(DATA_DIR, "03_gold.db").read_bytes() == content


def test_missing_base_is_an_error_not_an_empty_report(tmp_path, capsys):
    assert report.main(["--data", str(tmp_path)]) == 1
    assert "No hay base" in capsys.readouterr().out and not list(tmp_path.iterdir())
