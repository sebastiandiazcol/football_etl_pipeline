"""B4: exportación de fútbol en el orden pedido, ≤ 60 KB; el resto en datos_completos.json."""
from tests.test_dossier import _result, _result_odds

ORDER = ["## PROMPT PARA LA IA", "## 2. Partido, horarios y alineaciones", "## 3. Alertas", "## 4. Bajas",
         "## 5. Selecciones que PASAN", "## 6. Fallan un solo filtro", "## 7. Comparación de equipos",
         "## 8. Últimos 10 partidos", "## 9. Jugadores", "## 10. Árbitro y calibración"]


def test_sections_in_order_and_old_parts_removed(fixture_json, fresh_dbs):
    from analysis.export_md import build_export
    from sports.dossier import PROMPT

    out = build_export(_result_odds(fixture_json, fresh_dbs))
    md = out["md"]
    assert md.startswith("## PROMPT PARA LA IA") and PROMPT in md
    pos = [md.index(h) for h in ORDER]
    assert pos == sorted(pos)
    for gone in ("Glosario", "Otras cuotas de la casa", "Escaleras", "Prompt sugerido"):
        assert gone not in md
    assert len(md.encode("utf-8")) <= 60000
    assert out["filenames"]["json"] == "datos_completos.json" and out["filenames"]["md"].endswith(".md")
    assert "selections" in out["json"] and "markets" in out["json"]


def test_without_odds_says_so(fixture_json, fresh_dbs):
    from analysis.export_md import build_export

    md = build_export(_result(fixture_json, fresh_dbs))["md"]
    assert "## 5. Selecciones que PASAN" in md and "sin cuotas" in md.lower()


def test_selection_table_has_opta_column(fixture_json, fresh_dbs):
    from analysis.export_md import build_export

    md = build_export(_result_odds(fixture_json, fresh_dbs))["md"]
    sel = md[md.index("## 5. Selecciones que PASAN"):md.index("## 7. Comparación de equipos")]
    assert "Resuelto con Opta" in sel
