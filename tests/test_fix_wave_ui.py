"""Funciones de presentación tocadas en la ola de correcciones (sin navegador)."""
import numpy as np
import pandas as pd


def test_rivals_table_hides_strength_for_cup_rows():
    from ui.page_context import _rivals_table

    sample = pd.DataFrame({
        "match_date": pd.to_datetime(["2026-10-01", "2026-10-08"]), "opponent_name": ["Pinatar CF", "Sevilla FC"],
        "opponent_id": [1, 2], "competition_short": ["Copa del Rey", "LaLiga"], "is_home": [0, 1],
        "goals_for": [3, 1], "goals_against": [1, 1], "strength_skipped": [True, False],
        "rest_days": [np.nan, 7], "w": [0.2, 1.0], "flag_reasons": ["", ""],
    })
    strengths = pd.DataFrame({"team_id": [1, 2], "gd_pg": [3.0, 0.4]})
    t = _rivals_table(sample, strengths)
    assert t["Fuerza del rival"].tolist() == ["—", "0.40"]
    assert list(t.columns[:3]) == ["Fecha", "Marcador", "Rival"]


def test_plural_helper():
    from analysis.text import plural
    from ui import theme

    assert plural(1, "partido", "partidos") == "1 partido"
    assert plural(0, "partido", "partidos") == "0 partidos"
    assert plural(3.0, "fila importada", "filas importadas") == "3 filas importadas"
    assert theme.plural(1, "mercado", "mercados") == "1 mercado"


def test_export_calculator_rounding():
    from ui.page_export import ev_message

    kind, text = ev_message(1.09, 1 / 1.0899)  # cuota justa 1.0899: igual a la de la casa al redondear
    assert kind == "info" and "1.090" in text and "prácticamente igual" in text
    kind, text = ev_message(2.10, 0.55)
    assert kind == "success" and "(1.818)" in text
    assert ev_message(1.50, 0.55)[0] == "error"


def test_export_calculator_suggests_no_stake():
    """La calculadora compara una cuota con la justa del modelo, pero no sabe de qué familia es el mercado ni si esa
    familia pasó la prueba frente al mercado: no sugiere monto (regla de `core.validation.gate`)."""
    from ui.page_export import ev_message

    kind, text = ev_message(2.10, 0.55)
    assert kind == "success" and "+15.5%" in text
    assert "Kelly" not in text and "banca" not in text.lower() and "monto" in text and "prueba frente al mercado" in text
