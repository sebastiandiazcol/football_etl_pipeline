"""El paquete dice con qué cálculo salió cada conteo y por qué, y trae los remates por jugador."""
import pandas as pd

from tests.test_pipeline import _run
from tests.test_pipeline_count_engine import LEAGUE_NAME, _settings, match  # noqa: F401


def _section(md, title):
    body = md[md.index(title):]
    end = body.find("\n## ", 5)
    return body[: end if end > 0 else None]


def _row(md, *cells):
    return next(line for line in md.splitlines() if line.startswith("|") and all(f"| {c} |" in line for c in cells))


def test_dossier_says_which_calculation_each_count_used(match):  # noqa: F811
    from analysis.dossier import build_json, build_markdown

    res = _run(match, _settings(), competition_name=LEAGUE_NAME)
    md = build_markdown(res)
    assert _row(md, "Tiempo completo", "Córners").rstrip(" |").endswith("regresión")
    assert _row(md, "Tiempo completo", "Faltas").rstrip(" |").endswith("promedio")
    assert "últimos partidos de los dos equipos" in md
    counts = {(r["Período"], r["Métrica"]): r["Cálculo"] for r in build_json(res)["counts"]}
    assert counts[("Tiempo completo", "Remates")] == counts[("Primer tiempo", "Remates")] == "regresión" and counts[("Tiempo completo", "Faltas")] == "promedio"


def test_dossier_gives_the_reason_when_the_engine_was_not_used(match):  # noqa: F811
    from analysis.dossier import build_markdown
    from analysis.export_md import build_markdown as short_file

    res = _run(match, _settings(), competition_name="Europa, UEFA Champions League")
    md = build_markdown(res)
    assert "Remates, tiros a puerta y córners con el promedio de siempre" in short_file(res)
    assert md.count("Remates, tiros a puerta y córners con el promedio de siempre: el cálculo nuevo solo está probado en partidos de liga") >= 2
    assert _row(md, "Tiempo completo", "Córners").rstrip(" |").endswith("promedio")


def test_player_table_has_shots():
    from types import SimpleNamespace

    from analysis import players as pl
    from analysis.dossier import _players_section
    from tests.test_player_shots import _squad
    from ui.page_players import PROP_COLUMNS, _format_players

    players = pl.player_rates(_squad(), team_factors={1: {"goals": 1.1, "shots": 1.2, "sot": 1.3, "fouls": 0.9, "cards": 0.8}})
    md = _players_section(SimpleNamespace(players=players, match_info=None))
    header = next(line for line in md.splitlines() if line.startswith("| Jugador"))
    for col in ("P(≥1 remate)", "P(≥2 remates)", "P(≥3 remates)"):
        assert f"| {col} |" in header and col in PROP_COLUMNS and col in _format_players(players).columns
    assert "Ajuste rival (gol / remate / tiro a puerta / falta / tarjeta)" in header and "1.10 / 1.20 / 1.30 / 0.90 / 0.80" in md
    assert "Remates y tiros a puerta: recencia fija de 12 partidos" in md and "acercada a la de su posición" in md
    n = len(header.split("|"))
    assert all(len(line.split("|")) == n for line in md.splitlines() if line.startswith("| "))


def test_screens_say_what_the_recency_control_does_not_move():
    from pathlib import Path

    app = (Path(__file__).parents[1] / "app.py").read_text(encoding="utf-8")
    control = app[app.index('"Vida media de recencia (partidos)"'):][:900]
    assert "12 partidos" in control and "minutos esperados" in control and "Alta/Media/Baja" in control
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    row = next(line for line in readme.splitlines() if line.startswith("| Vida media de recencia"))
    assert "12 partidos" in row and "minutos esperados" in row and "Alta/Media/Baja" in row
    assert "córners de liga cuentan completos" in app


def test_count_summary_without_source_is_the_average():
    from analysis import summaries as sm

    block = {"label": "Faltas", "home": {"mean": 10, "kind": "nb"}, "away": {"mean": 9, "kind": "nb"}, "total": {"mean": 19}}
    t = sm.count_summary({"counts": {"ft": {"fouls": block, "shots": {**block, "source": "regresión"}}}}, "H", "A")
    assert isinstance(t, pd.DataFrame) and list(t["Cálculo"]) == ["promedio", "regresión"]


def test_short_file_says_how_each_count_was_calculated(match):  # noqa: F811
    from analysis.export_md import build_markdown as short_file

    def table(name):
        md = short_file(_run(match, _settings(), competition_name=name))
        return {line.split("|")[1].strip(): line for line in _section(md, "### De dónde sale cada dato").splitlines()
                if line.startswith("| ")}

    league, cup = table(LEAGUE_NAME), table("España, Copa del Rey")
    engine = league["Remates, tiros a puerta y córners de equipo"]
    assert "regresión con los últimos partidos de los dos equipos" in engine and "cada 12 partidos" in engine
    assert "cada 6 partidos el peso baja a la mitad" in league["Goles, faltas y tarjetas"]
    assert "cada 6 partidos" not in league["Resultados, estadísticas y jugadores"]
    assert "cada 12 partidos" in league["Remates y tiros a puerta de jugadores"]
    average = cup["Remates, tiros a puerta y córners de equipo"]
    assert "promedio ponderado" in average and "solo está probado en partidos de liga" in average
    assert "cada 12 partidos" in cup["Remates y tiros a puerta de jugadores"]


def test_dossier_does_not_describe_the_old_weights_for_the_regression(match):  # noqa: F811
    from analysis.dossier import build_markdown

    league = build_markdown(_run(match, _settings(), competition_name=LEAGUE_NAME))
    cup = build_markdown(_run(match, _settings(), competition_name="España, Copa del Rey"))
    own = "Remates, tiros a puerta y córners de equipo no usan esa vida media ni ese modo de atípicos"
    assert own in league and own not in cup
    full = "En remates, tiros a puerta y córners de equipo cuentan completos"
    assert full in league and full not in cup
    for md in (league, cup):
        assert "la regresión de remates, tiros a puerta y córners usa sus propios pesos" in md


def test_simple_average_is_described_as_what_it_is():
    from analysis.selection_football import football_cfg

    text = football_cfg().raw["selection"]["observed_text"]
    assert "el mismo modelo" not in text and "ni regresión" in text
