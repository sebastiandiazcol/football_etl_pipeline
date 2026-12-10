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


def _odds_rows():
    import numpy as np

    def row(house, key, odd, fair, criterion, mapped=True, approx=False):
        return {"house": house, "market_key": key if mapped else np.nan, "line": np.nan, "odd": odd, "implied": 1 / odd,
                "fair_market": fair, "overround": 0.05, "offer_id": 123456789, "criterion": criterion,
                "mapped": mapped, "approx": approx, "status": "OPEN"}

    return [
        row("Rushbet", "ft.1x2.1", 2.10, 0.45, "Resultado | 1"),
        row("BetPlay", "ft.1x2.1", 2.20, 0.45, "Resultado | 1"),
        row("BetPlay", "ft.btts.yes", 1.80, 0.53, "Ambos marcan | Sí"),
        row("Rushbet", "count.corners_total.9.5.over", 1.90, 0.52, "Córners totales | Más de 9.5"),
        row("Rushbet", "count.cards_total.1.5.over", 1.50, 0.66, "Tarjetas totales | Más de 1.5", approx=True),
        row("Rushbet", None, 3.40, np.nan, "Primer goleador | Local", mapped=False),
        row("BetPlay", None, 5.00, np.nan, "Marcador exacto | 1-0", mapped=False),
    ]


def _result_odds(fixture_json, fresh_dbs):
    from datetime import datetime, timezone

    import pandas as pd

    _gold(fixture_json, fresh_dbs)
    from analysis.odds import ODDS_COLUMNS, OddsResult
    from analysis.pipeline import AnalysisSettings, run_analysis

    def fetcher(home, away, start_utc, event_id=None, player_names=None):
        return OddsResult("ok", event_id=77, event_name="Real Sociedad - Real Madrid", match_score=0.93,
                          odds=pd.DataFrame(_odds_rows(), columns=ODDS_COLUMNS),
                          fetched_at=datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc))

    return run_analysis(
        154, 131, "Real Sociedad", "Real Madrid", AnalysisSettings(bootstrap_b=20),
        game_json=fixture_json("game_4732607_scheduled.json"), strength_fetcher=lambda tid: [],
        odds_fetcher=fetcher, is_scheduled=True, match_id=4732607, competition_name="España, LaLiga",
    )


NEW_SECTIONS = [
    "## Cuotas y valor", "## Océanos azules", "## H2H", "## Splits local/visitante", "## Impacto de bajas",
    "## Rendimiento vs xG", "## Árbitro", "## Liga y corrección entre ligas", "## Mercados completos",
    "## Movimiento de cuota", "## Calibración histórica del modelo",
]


def _ids_in_text(md):
    body = md.split("```json", 1)[0]
    return [l for l in body.splitlines() if re.search(r"\b\d{5,}\b", l)]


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


def test_new_sections_present_without_odds(fixture_json, fresh_dbs):
    from analysis.dossier import build_markdown

    md = build_markdown(_result(fixture_json, fresh_dbs))
    for h in NEW_SECTIONS + ["## Escaleras por familia y período", "## Otras cuotas de la casa"]:
        assert h in md, h
    sec = md[md.find("## Cuotas y valor"):md.find("## Océanos azules")]
    assert "no programado" in sec.lower() or "not scheduled" in sec.lower() or "sin cuotas" in sec.lower()
    assert "| Mercado | Período | Prob. modelo" not in sec
    assert _ids_in_text(md) == []
    # el índice lista las secciones nuevas
    idx = md[md.find("## Índice"):md.find("## Partido y ajustes")]
    assert "Cuotas y valor" in idx and "Calibración histórica" in idx


def test_odds_value_section(fixture_json, fresh_dbs):
    from analysis.dossier import build_markdown

    md = build_markdown(_result_odds(fixture_json, fresh_dbs))
    for h in NEW_SECTIONS:
        assert h in md, h
    sec = md[md.find("## Cuotas y valor"):md.find("## Océanos azules")]
    for col in ("Mercado", "Período", "Prob. modelo", "Intervalo 90%", "Nivel", "Cuota", "Casa", "Prob. mercado sin margen",
                "Ventaja (pts)", "EV", "EV pesimista", "Cuarto de Kelly", "Bandera", "Nota"):
        assert col in sec, col
    assert "Real Sociedad - Real Madrid" in sec and "2026-12-06 09:00" in sec and "aproxim" in sec.lower()
    assert "Rushbet" in sec and "2.20" in sec and "1.80" in sec
    assert any(f in sec for f in ("Valor firme", "Valor posible", "Revisar", "Sin valor"))
    other = md[md.find("## Otras cuotas de la casa"):md.find("## Movimiento de cuota")]
    assert "Primer goleador" in other and "Marcador exacto" in other
    assert _ids_in_text(md) == []
    # las cuotas aparecen también en Mercados
    assert "Cuota casa" in md[md.find("## Mercados completos"):]


def test_compact_size_drops_ladders_and_extra_odds(fixture_json, fresh_dbs):
    from analysis.dossier import build_markdown, package_stats

    res = _result_odds(fixture_json, fresh_dbs)
    full, compact = build_markdown(res, size="completo"), build_markdown(res, size="compacto")
    assert "## Escaleras por familia y período" in full and "## Otras cuotas de la casa" in full
    assert "Escaleras" not in compact and "Otras cuotas" not in compact
    assert "## Cuotas y valor" in compact and "## Calibración histórica" in compact
    assert package_stats(full)["tokens"] <= 60000
    assert package_stats(compact)["tokens"] <= 20000
    assert package_stats(compact)["tokens"] < package_stats(full)["tokens"]
    assert _ids_in_text(compact) == []
    try:
        build_markdown(res, size="enorme")
    except ValueError:
        pass
    else:
        raise AssertionError("size inválido debe fallar")


def test_prompt_instructions(fixture_json, fresh_dbs):
    from analysis.dossier import SUGGESTED_PROMPT

    p = SUGGESTED_PROMPT.lower()
    for token in ("analista cuantitativo", "solo", "ev pesimista", "revisar", "cuarto de kelly", "2%", "5", "no apostar", "incertidumbre"):
        assert token in p, token


def test_ladders_and_last_matches_columns(fixture_json, fresh_dbs):
    from analysis.dossier import build_markdown

    md = build_markdown(_result_odds(fixture_json, fresh_dbs))
    lad = md[md.find("## Escaleras por familia y período"):md.find("## Marcadores más probables")]
    assert "Tiempo completo" in lad and "Primer tiempo" in lad and "Segundo tiempo" in lad
    assert "Córners" in lad and "Línea" in lad and "(c. 1.90)" in lad
    ctx = md[md.find("## Contexto de Real Sociedad"):md.find("## Contexto de Real Madrid")]
    header = next(l for l in ctx.splitlines() if l.startswith("| Fecha"))
    for col in ("Goles 1T", "Goles 2T", "Córners 1T", "Córners 2T"):
        assert col in header, col


def test_calibration_block(fixture_json, fresh_dbs, monkeypatch):
    import pandas as pd

    from analysis import tracking
    from analysis.dossier import build_json, build_markdown

    res = _result(fixture_json, fresh_dbs)
    rows = [{"match_id": i, "market_key": "ft.btts.yes", "family": "goles", "flag": "Valor firme", "prob": 0.6, "odd": 2.0,
             "outcome": int(i % 2 == 0)} for i in range(1, 9)]
    monkeypatch.setattr(tracking, "load_log", lambda: pd.DataFrame(rows))
    md = build_markdown(res)
    cal = md[md.find("## Calibración histórica del modelo"):md.find("## Advertencias")]
    assert "Brier" in cal and "8 predicciones" in cal and "goles" in cal.lower()
    assert build_json(res)["calibration"]["n"] == 8

    def boom():
        raise RuntimeError("sin base")

    monkeypatch.setattr(tracking, "load_log", boom)
    assert "sin historial todavía" in build_markdown(res).lower()


def test_json_new_keys_and_ids_only_under_ids(fixture_json, fresh_dbs):
    from analysis.dossier import build_json

    j = build_json(_result_odds(fixture_json, fresh_dbs))
    assert set(j) >= {"odds", "value", "blue_oceans", "league", "referee", "h2h", "splits", "absence_impact",
                      "xg_performance", "odds_movement", "calibration"}
    json.dumps(j)
    assert j["odds"]["status"] == "ok" and j["odds"]["event_name"] == "Real Sociedad - Real Madrid"
    assert {"odd", "flag", "ev_low"} <= set(j["value"][0])
    assert {"home", "away"} <= set(j["splits"]) and "goals_for" in j["splits"]["home"][0]

    def walk(o, path=()):
        if isinstance(o, dict):
            for k, v in o.items():
                if str(k).endswith("_id") and "_ids" not in path:
                    raise AssertionError(f"id fuera de _ids: {path + (k,)}")
                walk(v, path + (k,))
        elif isinstance(o, list):
            for v in o:
                walk(v, path)

    walk(j)


def test_zip_has_odds_value_and_history(fixture_json, fresh_dbs):
    from analysis.dossier import build_zip

    z = zipfile.ZipFile(io.BytesIO(build_zip(_result_odds(fixture_json, fresh_dbs))))
    assert {"cuotas.csv", "valor.csv", "historial.csv"} <= set(z.namelist())
    assert "market_key" in z.read("valor.csv").decode("utf-8-sig").splitlines()[0]
    assert "offer_id" not in z.read("cuotas.csv").decode("utf-8-sig").splitlines()[0]
    z2 = zipfile.ZipFile(io.BytesIO(build_zip(_result(fixture_json, fresh_dbs))))
    assert {"cuotas.csv", "valor.csv", "historial.csv"} <= set(z2.namelist())
