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
                "Ventaja (pts)", "EV", "EV pesimista", "Cuarto de Kelly (una por opinión)", "Opinión", "Bandera", "Nota"):
        assert col in sec, col
    assert "Real Sociedad - Real Madrid" in sec and "2026-12-06 04:00 (hora de Bogotá)" in sec and "aproxim" in sec.lower()
    assert "Rushbet" in sec and "2.20" in sec and "1.80" in sec
    assert any(f in sec for f in ("Valor firme", "Valor posible", "Revisar", "Sin valor"))
    other = md[md.find("## Otras cuotas de la casa"):md.find("## Movimiento de cuota")]
    assert "Primer goleador" in other and "Marcador exacto" in other
    assert _ids_in_text(md) == []
    # las cuotas viven solo en Cuotas y valor y en las escaleras, no en Mercados
    assert "Cuota casa" not in md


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


def test_prompt_is_fixed_text_and_fully_quoted(fixture_json, fresh_dbs):
    from analysis.dossier import build_markdown
    from core.template import PROMPT

    res = _result(fixture_json, fresh_dbs)
    res.settings.target_min_prob, res.settings.target_odd_min, res.settings.target_odd_max = 0.75, 1.25, 1.50
    for size in ("completo", "candidatas"):
        md = build_markdown(res, size=size)
        head = md[md.find("\n") + 1:md.find("_Generado")].strip()
        assert head == "\n".join(f"> {line}" if line else ">" for line in PROMPT.split("\n")), size


def test_broken_section_does_not_break_the_package(fixture_json, fresh_dbs, monkeypatch):
    from analysis import dossier as D

    res = _result_odds(fixture_json, fresh_dbs)

    def boom(*a, **k):
        raise KeyError("columna_rara")

    monkeypatch.setattr(D, "_ladders_section", boom)
    for size in ("completo", "compacto"):
        md = D.build_markdown(res, size=size)
        assert "## Cuotas y valor" in md and "## Glosario" in md
    full = D.build_markdown(res, size="completo")
    assert "Sección no disponible por un error interno (KeyError" in full
    assert D.build_zip(res)  # el ZIP usa el completo y tampoco se rompe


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
    assert "Brier" in cal and "8 predicciones liquidadas en 8 partidos" in cal and "goles" in cal.lower()
    assert build_json(res)["calibration"]["n"] == 8

    def boom():
        raise RuntimeError("sin base")

    monkeypatch.setattr(tracking, "load_log", boom)
    broken = build_markdown(res).lower()           # no poder leer el registro no es «no hay historial»
    assert "no se pudo leer el registro" in broken and "todavía no hay predicciones liquidadas" not in broken
    monkeypatch.setattr(tracking, "load_log", lambda: pd.DataFrame(columns=tracking.LOG_COLUMNS))
    assert "todavía no hay predicciones liquidadas" in build_markdown(res).lower()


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


def _value_row(res, key, flag, **kw):
    import numpy as np

    label = res.markets.loc[res.markets.market_key == key, "label"].iloc[0]
    base = {"market_key": key, "label": label, "family": "resultado", "period": "FT", "prob": 0.5, "p05": 0.4, "p95": 0.6,
            "tier": "Media", "odd": 2.0, "house": "Rushbet", "odd_rushbet": 2.0, "odd_betplay": np.nan, "implied": 0.5,
            "fair_market": 0.42, "overround": 0.05, "edge": 0.08, "ev": 0.20, "ev_low": 0.0, "prob_blend": 0.46, "ev_blend": 0.0,
            "kelly_quarter": 0.013, "stake_quarter_kelly": 0.0, "opinion": "x", "opinion_lead": False,
            "approx": False, "niche": False, "flag": flag}
    base.update(kw)
    return base


def test_value_section_explains_sin_prueba_and_prints_the_rule(fixture_json, fresh_dbs):
    import pandas as pd

    from analysis.value import VALUE_COLUMNS

    res = _result_odds(fixture_json, fresh_dbs)
    res.value = pd.DataFrame([_value_row(res, "ft.btts.no", "Sin valor", ev_low=0.9),
                              _value_row(res, "ft.1x2.2", "Revisar", ev_low=0.8),
                              _value_row(res, "ft.1x2.1", "Sin prueba", ev_low=0.10, kelly_quarter=0.0)], columns=VALUE_COLUMNS)
    md = build_md(res)
    sec = md[md.find("## Cuotas y valor"):md.find("## Océanos azules")]
    table = [l for l in sec.splitlines() if l.startswith("| ") and "Prob. modelo" not in l]
    assert [l.split(" | ")[-2] for l in table] == ["Sin prueba", "Revisar", "Sin valor"]   # tras las de valor, antes del resto
    assert table[0].split(" | ")[17] == "—"                                               # sin monto
    assert "**Sin prueba** = " in sec and "Qué debe demostrar una familia" in sec and "día 1 de cada mes" in sec
    assert "0 valor firme, 0 valor posible, 1 sin prueba" in md


def test_value_table_order_and_formats(fixture_json, fresh_dbs):
    import pandas as pd

    from analysis.value import VALUE_COLUMNS

    res = _result_odds(fixture_json, fresh_dbs)
    rows = [
        _value_row(res, "ft.btts.no", "Sin valor", ev_low=0.9),
        _value_row(res, "ft.1x2.2", "Revisar", ev_low=0.8),
        _value_row(res, "ft.btts.yes", "Valor posible", ev_low=0.02),
        _value_row(res, "ft.ah.-1.5.away", "Valor firme", ev_low=0.05, family="handicap", niche=True),
        _value_row(res, "ft.1x2.1", "Valor firme", ev_low=0.10, stake_quarter_kelly=0.013, opinion_lead=True,
                   opinion="A favor de Real Sociedad"),
        _value_row(res, "count.corners_total.9.5.over", "Valor posible", ev_low=0.07, p05=float("nan"), p95=float("nan"), family="corners"),
    ]
    res.value = pd.DataFrame(rows, columns=VALUE_COLUMNS)
    md = build_md(res)
    sec = md[md.find("## Cuotas y valor"):md.find("## Océanos azules")]
    table = [l for l in sec.splitlines() if l.startswith("| ") and "Prob. modelo" not in l]
    flags = [l.split(" | ")[-2] for l in table]
    assert flags == ["Valor firme", "Valor firme", "Valor posible", "Valor posible", "Revisar", "Sin valor"]
    assert "Gana Real Sociedad" in table[0] and "hándicap +1.5" in table[1] and "Real Madrid" in table[1]
    first = table[0].split(" | ")
    assert "+8.0" in first and "+20.0%" in first and "1.3%" in first and "2.00" in first and "42.0%" in first
    assert "Revisar" in table[4] and table[4].split(" | ")[17] == "—"  # sin Kelly en Revisar
    # una apuesta por opinión: la fila líder lleva monto, la otra fila firme no
    assert table[1].split(" | ")[17] == "—" and "A favor de Real Sociedad" in table[0]
    assert "Prob. que exige la cuota" in sec and "Costo frente a la casa" in sec
    assert "Cuarto de Kelly (una por opinión)" in sec and "no es una garantía" in sec
    # sin bootstrap: nivel «sin intervalo» y la nota lo explica
    sin = next(l for l in table if "Córners totales" in l)
    assert "sin intervalo" in sin and "nunca pueden ser Valor firme" in sec


def build_md(res, **kw):
    from analysis.dossier import build_markdown

    return build_markdown(res, **kw)


def test_markets_dedupe_and_compact_cap(fixture_json, fresh_dbs):
    from analysis.dossier import LINE_MARKET_RE, MAX_COMPACT_MARKET_ROWS

    res = _result_odds(fixture_json, fresh_dbs)
    full = build_md(res)
    mk = full[full.find("## Mercados completos"):full.find("## Escaleras por familia")]
    assert "Más de 2.5 goles" not in mk and "Córners totales" not in mk and "Faltas de" not in mk
    for kept in ("Gana Real Sociedad", "Ambos marcan", "Empate o Real Madrid", "hándicap", "Descanso", "gana ambas mitades", "sin recibir gol", "Más córners"):
        assert kept in mk, kept
    assert LINE_MARKET_RE.match("count.corners_total_ht.4.5.under") and not LINE_MARKET_RE.match("count.corners_1x2.1")
    compact = build_md(res, size="compacto")
    cm = compact[compact.find("## Mercados principales"):compact.find("## Marcadores")]
    rows = [l for l in cm.splitlines() if l.startswith("| ") and "Probabilidad" not in l]
    assert len(rows) <= MAX_COMPACT_MARKET_ROWS
    if "Se omitieron" in cm:
        assert len(rows) == MAX_COMPACT_MARKET_ROWS


def test_size_guard_cuts_progressively(fixture_json, fresh_dbs, monkeypatch):
    from analysis import dossier
    from analysis.dossier import package_stats

    res = _result_odds(fixture_json, fresh_dbs)
    base = build_md(res)
    assert "Paquete recortado" not in base and "## Otras cuotas de la casa" in base
    calls = []
    real = dossier.build_json
    monkeypatch.setattr(dossier, "build_json", lambda r: calls.append(1) or real(r))
    monkeypatch.setattr(dossier, "MAX_TOKENS_FULL", 100)
    cut = build_md(res, include_json=True)
    assert len(calls) == 1  # el JSON se arma una vez, no por pasada
    body = cut.split("```json", 1)[0]
    adv = body[body.find("## Advertencias"):]
    assert "Paquete recortado por tamaño" in adv
    for what in ("Otras cuotas de la casa", "segundo tiempo", "primer tiempo", "sin cuota de la casa"):
        assert what in adv, what
    assert "## Otras cuotas de la casa" not in body and "### Goles — Primer tiempo" not in body and "### Goles — Segundo tiempo" not in body
    monkeypatch.setattr(dossier, "MAX_TOKENS_FULL", 13000)
    mid = build_md(res)
    assert package_stats(mid)["tokens"] < package_stats(base)["tokens"]
    assert "Paquete recortado por tamaño" in mid
    monkeypatch.setattr(dossier, "MAX_TOKENS_COMPACT", 100)
    comp = build_md(res, size="compacto")
    assert "Paquete recortado por tamaño" in comp and "jugadores" in comp[comp.find("## Advertencias"):]


def test_fetched_text_and_odds_json_shape(fixture_json, fresh_dbs):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from analysis.dossier import _fetched_text, build_json

    assert _fetched_text(SimpleNamespace(fetched_at=datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc))) == "2026-12-06 04:00 (hora de Bogotá)"
    assert _fetched_text(SimpleNamespace(fetched_at=datetime(2026, 12, 6, 9, 0, tzinfo=timezone(timedelta(hours=-5))))) == "2026-12-06 09:00 (hora de Bogotá)"
    naive = _fetched_text(SimpleNamespace(fetched_at=datetime(2026, 12, 6, 9, 0)))
    assert "2026-12-06" in naive and "hora de Bogotá" in naive   # sin zona: hora del servidor
    ok = build_json(_result_odds(fixture_json, fresh_dbs))["odds"]
    none = build_json(_result(fixture_json, fresh_dbs))["odds"]
    assert set(ok) == set(none) and set(ok["_ids"]) == set(none["_ids"])


def test_guard_warning_on_top_of_value_section(fixture_json, fresh_dbs):
    """I-2c: el aviso de distancia al mercado encabeza la sección de valor y va en el JSON."""
    from analysis.dossier import build_json

    res = _result_odds(fixture_json, fresh_dbs)
    res.value.loc[res.value["market_key"] == "ft.1x2.1", "fair_market"] = 0.05
    md = build_md(res)
    sec = md[md.find("## Cuotas y valor"):md.find("## Océanos azules")]
    first = next(l for l in sec.splitlines() if l.startswith("- "))
    assert "distancia al mercado" in first and "El modelo ve a Real Sociedad" in first
    assert build_json(res)["value_guard"]["result"]["team"] == "Real Sociedad"


def test_signal_texts_use_new_window(fixture_json, fresh_dbs):
    md = build_md(_result(fixture_json, fresh_dbs))
    assert "92%" not in md


def test_unresolved_names_are_listed_without_asking_to_confirm():
    from types import SimpleNamespace

    from analysis import dossier
    from analysis.odds import OddsResult
    from core.names import resolve

    names = resolve(["Marcus Thuram", "Nadie Conocido"], [{"id": 1, "name": "Marcus Thuram"}])
    md = dossier._player_review_lines(SimpleNamespace(odds=OddsResult("ok", names=names)))
    assert "1 de 2" in md and "Nadie Conocido" in md and "player_aliases" not in md and "confirm" not in md
    assert dossier._player_review_lines(SimpleNamespace(odds=OddsResult("ok"))) == ""
