import io
import json
import re
import zipfile

from tests.test_silver_to_gold import _gold


def _result(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.pipeline import AnalysisSettings, run_analysis

    return run_analysis(
        154, 131, "Real Sociedad", "Real Madrid",
        AnalysisSettings(bootstrap_b=20),
        game_json=fixture_json("game_4732607_scheduled.json"),
        strength_fetcher=lambda tid: [],
    )


def test_sanitize():
    from analysis.dossier import sanitize_filename

    assert sanitize_filename("Alavés") == "Alaves" and sanitize_filename("Atlético/Madrid B") == "Atletico_Madrid_B"


def test_markdown_has_sections_and_no_ids(fixture_json, fresh_dbs):
    from analysis.dossier import build_markdown

    md = build_markdown(_result(fixture_json, fresh_dbs))
    for h in [
        "## Partido", "## Bajas", "## Resumen de señales", "## Contexto", "## Fuerza de rivales",
        "## Atípicos", "## Metodología", "## Mercados", "## Jugadores", "## Advertencias", "## Glosario",
    ]:
        assert h in md
    table_lines = [l for l in md.splitlines() if l.startswith("|")]
    assert table_lines and not any(re.search(r"\b\d{5,}\b", l) for l in table_lines)
    assert "Real Sociedad" in md and "Mario Di Loreto" in md


def test_json_and_zip(fixture_json, fresh_dbs):
    from analysis.dossier import build_json, build_zip, dossier_filenames

    res = _result(fixture_json, fresh_dbs)
    j = build_json(res)
    assert set(j) >= {
        "match", "lineups", "signals", "teams", "opponent_strength", "outliers", "methodology",
        "markets", "players", "warnings", "_meta",
    }
    json.dumps(j)
    z = zipfile.ZipFile(io.BytesIO(build_zip(res)))
    names = set(z.namelist())
    assert {
        "partidos_equipo.csv", "jugadores.csv", "tiros.csv", "eventos.csv", "mercados.csv", "senales.csv", "fuerza_rivales.csv",
    } <= names
    assert dossier_filenames(res)["md"].startswith("dossier_Real_Sociedad_vs_Real_Madrid_")
    header = z.read("partidos_equipo.csv").decode("utf-8-sig").splitlines()[0]
    assert "opponent_name" in header and "team_id" not in header and "date_key" not in header


def test_ai_package_has_full_context_sections(fixture_json, fresh_dbs):
    from analysis.dossier import build_markdown, package_stats

    res = _result(fixture_json, fresh_dbs)
    md = build_markdown(res)
    for h in ["## Resumen ejecutivo", "## Índice", "## Minuto de los goles", "## Marcadores más probables", "## Conteos",
              "## Tiros por jugador", "## Lambdas por período"]:
        assert h in md, h
    ctx = md[md.find("## Contexto de Real Sociedad"):md.find("## Contexto de Real Madrid")]
    header = next(l for l in ctx.splitlines() if l.startswith("| Fecha"))
    for col in ("Tiros a puerta", "Córners", "Faltas", "Amarillas", "Posesión", "Descanso"):
        assert col in header, col
    table_lines = [l for l in md.splitlines() if l.startswith("|")]
    assert not any(re.search(r"\b\d{5,}\b", l) for l in table_lines)
    stats = package_stats(md)
    assert stats["kb"] < 150 and stats["tokens"] > 1000


def test_ai_package_optional_json_appendix(fixture_json, fresh_dbs):
    from analysis.dossier import build_markdown

    res = _result(fixture_json, fresh_dbs)
    plain = build_markdown(res)
    assert "## Apéndice" not in plain
    full = build_markdown(res, include_json=True)
    assert "## Apéndice: datos en JSON" in full
    block = full.split("```json", 1)[1].split("```", 1)[0]
    assert set(json.loads(block)) >= {"match", "markets", "players"}
