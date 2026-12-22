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
    assert "Tiros y córners con el promedio de siempre" in short_file(res)
    assert md.count("Tiros y córners con el promedio de siempre: el cálculo nuevo solo está probado en partidos de liga") >= 2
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
    n = len(header.split("|"))
    assert all(len(line.split("|")) == n for line in md.splitlines() if line.startswith("| "))


def test_screens_say_what_the_recency_control_does_not_move():
    from pathlib import Path

    app = (Path(__file__).parents[1] / "app.py").read_text(encoding="utf-8")
    control = app[app.index('"Vida media de recencia (partidos)"'):][:600]
    assert "remates" in control and "12 partidos" in control
    assert "córners de liga cuentan completos" in app


def test_count_summary_without_source_is_the_average():
    from analysis import summaries as sm

    block = {"label": "Faltas", "home": {"mean": 10, "kind": "nb"}, "away": {"mean": 9, "kind": "nb"}, "total": {"mean": 19}}
    t = sm.count_summary({"counts": {"ft": {"fouls": block, "shots": {**block, "source": "regresión"}}}}, "H", "A")
    assert isinstance(t, pd.DataFrame) and list(t["Cálculo"]) == ["promedio", "regresión"]
