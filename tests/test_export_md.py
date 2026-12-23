"""B4: exportación de fútbol en el orden pedido, ≤ 66 KB; el resto en datos_completos.json."""
from analysis import export_md as E
from tests.test_dossier import _result, _result_odds

ORDER = ["## PROMPT PARA LA IA", "## 2. Partido, horarios y alineaciones", "## 3. Alertas", "## 4. Bajas",
         "## 5. Selecciones que PASAN", "## 6. Fallan un solo filtro", "## 7. Comparación de equipos",
         "## 8. Últimos 10 partidos", "## 9. Jugadores", "## 10. Árbitro y calibración"]


def test_sections_in_order_and_old_parts_removed(fixture_json, fresh_dbs):
    from analysis.export_md import build_export
    from core.template import PROMPT

    out = build_export(_result_odds(fixture_json, fresh_dbs))
    md = out["md"]
    assert PROMPT in md
    pos = [md.index(h) for h in ORDER]
    assert pos == sorted(pos)
    for gone in ("Glosario", "Otras cuotas de la casa", "Escaleras", "Prompt sugerido"):
        assert gone not in md
    assert len(md.encode("utf-8")) <= E.MAX_BYTES
    assert out["filenames"]["json"] == "datos_completos.json" and out["filenames"]["md"].endswith(".md")
    assert "selections" in out["json"] and "markets" in out["json"]


def test_without_odds_says_so(fixture_json, fresh_dbs):
    from analysis.export_md import build_export

    md = build_export(_result(fixture_json, fresh_dbs))["md"]
    assert "## 5. Selecciones que PASAN" in md and "sin cuotas" in md.lower()


def test_selection_table_has_opta_column(fixture_json, fresh_dbs):
    from analysis.export_md import build_export

    from sports.dossier import _sel_rows

    res = _result_odds(fixture_json, fresh_dbs)
    assert res.selections and "Resuelto con Opta" in _sel_rows(res.selections, failed=True)
    assert "## 5. Selecciones que PASAN" in build_export(res)["md"]


def test_json_selections_carry_what_the_tables_print(fixture_json, fresh_dbs):
    """Sección 10: el JSON lleva por selección lo mismo que la fila del resumen (referencia, cuotas mínimas, cálculo, hora)."""
    from analysis.export_md import build_export

    sels = build_export(_result_odds(fixture_json, fresh_dbs))["json"]["selections"]
    assert sels and all({"ref", "min_odds_value", "min_odds_even", "calc", "calc_name", "calc_why", "odds_at", "w_family"} <= set(s)
                        for s in sels)
    assert all(s["odds_at"] for s in sels)


def test_what_to_confirm_is_in_section_5_and_in_the_json(fixture_json, fresh_dbs):
    """Sección 10: lista «Qué confirmar», atada a las filas impresas por su referencia."""
    from analysis.export_md import build_export

    out = build_export(_result_odds(fixture_json, fresh_dbs))
    md, data = out["md"], out["json"]
    assert md.index("## 5. Selecciones que PASAN") < md.index("### Qué confirmar antes de apostar") < md.index("## 6. Fallan un solo filtro")
    refs = {s["ref"] for s in data["selections"] if s["ref"]}
    assert isinstance(data["confirm"], list) and all(set(i["affects"]) <= refs for i in data["confirm"])
    if any(r[0] in "VC" for r in refs):
        assert data["confirm"][0]["what"].startswith("Que la casa siga pagando")
    else:
        assert data["confirm"] == [] and "Nada que confirmar" in md


def _with_priced_players(res, **lineup):
    """La base de pruebas no trae mercados de jugador ni jugadores con 15 partidos: se ponen los de `test_player_scenarios`."""
    import pandas as pd

    from analysis import players as pl
    from tests.test_player_scenarios import KEYS, _games

    res.players = pl.player_rates(_games(), **lineup)
    extra = [{**res.value.iloc[0].to_dict(), "market_key": k, "label": k} for k in KEYS if k.startswith("player.")]
    res.value = pd.concat([res.value, pd.DataFrame(extra)], ignore_index=True)
    return res


def test_player_scenarios_go_in_section_9_while_the_lineup_is_not_official(fixture_json, fresh_dbs):
    """Sección 10, segunda parte: titular / suplente / sin alineación de los jugadores con cuota hoy."""
    from analysis.export_md import build_export

    out = build_export(_with_priced_players(_result_odds(fixture_json, fresh_dbs)))
    md = out["md"]
    assert md.index("## 9. Jugadores") < md.index("### Escenarios por jugador") < md.index("### Últimos 10 partidos por jugador")
    assert "| Fijo (T1) | sin alineación | 90/15/90 |" in md and len(md.encode("utf-8")) <= E.MAX_BYTES
    rows = out["json"]["scenarios"]["players"]
    assert [r["player"] for r in rows] == ["Fijo", "Mixto"]
    assert rows[1]["markets"][0]["market_key"] == "player.shots.mixto.2" and 0 < rows[1]["markets"][0]["sub"] < rows[1]["markets"][0]["starter"] < 1


def test_no_player_scenario_table_once_the_lineup_is_official(fixture_json, fresh_dbs):
    from analysis.export_md import build_export

    res = _with_priced_players(_result_odds(fixture_json, fresh_dbs), probable_ids={1, 2}, lineup_by_team={1: "oficial"})
    out = build_export(res)
    assert "### Escenarios por jugador" not in out["md"]
    assert [(r["player"], r["official"]) for r in out["json"]["scenarios"]["players"]] == [("Fijo", True), ("Mixto", True)]


def test_without_priced_players_the_file_is_the_same_and_the_json_says_none(fixture_json, fresh_dbs):
    from analysis.export_md import build_export

    out = build_export(_result_odds(fixture_json, fresh_dbs))
    assert "### Escenarios por jugador" not in out["md"] and out["json"]["scenarios"] == {"players": []}
    assert "\n\n\n\n" not in out["md"]


def test_compare_has_informative_shot_profile(fixture_json, fresh_dbs):
    """B2 paso 1: xG sin penaltis, xG por remate, xG por mitad, % en el área y ocasiones claras, con n; informativo."""
    from analysis.export_md import build_export

    out = build_export(_result_odds(fixture_json, fresh_dbs))
    comp = out["md"][out["md"].index("## 7. Comparación de equipos"):out["md"].index("## 8. Últimos 10 partidos")]
    assert "Remates y xG (informativo: no entra al modelo)" in comp
    for row in ("xG sin penaltis a favor", "xG por remate (sin penaltis) en contra", "xG 1T a favor", "xG 2T en contra",
                "% remates en el área a favor", "Ocasiones claras en contra"):
        assert f"| {row} |" in comp
    assert "últimos 5" in comp
    prof = out["json"]["shot_profile"]
    assert {"home", "away"} <= set(prof) and "xG sin penaltis a favor" in prof["home"]


def test_compare_has_game_state_table(fixture_json, fresh_dbs):
    """B2 paso 2: goles, xG, remates y tiros a puerta ganando, empatando y perdiendo; córners no (sin minuto)."""
    from analysis.export_md import build_export

    out = build_export(_result_odds(fixture_json, fresh_dbs))
    comp = out["md"][out["md"].index("## 7. Comparación de equipos"):out["md"].index("## 8. Últimos 10 partidos")]
    assert "Según el marcador (últimos 10, informativo: no entra al modelo)" in comp
    assert "| Ganando |" in comp and "| Perdiendo |" in comp and "Goles a favor /90" in comp
    assert "córner" in comp.split("Según el marcador")[1].lower()
    st = out["json"]["shot_profile"]["state"]
    assert set(st) == {"home", "away"} and [r["Estado"] for r in st["home"]] == ["Ganando", "Empatando", "Perdiendo"]


def test_players_section_has_last_games_block(fixture_json, fresh_dbs):
    """B2 paso 3: bloque de últimos 10 partidos por jugador (informativo) en la sección 9 y en el JSON."""
    from analysis.export_md import build_export

    out = build_export(_result_odds(fixture_json, fresh_dbs))
    md = out["md"]
    sec = md[md.index("## 9. Jugadores"):md.index("## 10. Árbitro y calibración")]
    assert "Últimos 10 partidos por jugador (informativo: no entra al modelo)" in sec
    pg = out["json"]["player_games"]
    assert isinstance(pg, list)
    for p in pg:
        assert {"player", "team", "hits", "games"} <= set(p) and len(p["games"]) <= 10


def test_compare_has_half_and_discipline_table(fixture_json, fresh_dbs):
    """B2 paso 3: goles, remates, tiros a puerta y córners por mitad; faltas y tarjetas; últimos 5, 10 y sede."""
    from analysis.export_md import build_export

    out = build_export(_result_odds(fixture_json, fresh_dbs))
    comp = out["md"][out["md"].index("## 7. Comparación de equipos"):out["md"].index("## 8. Últimos 10 partidos")]
    assert "Por mitad, faltas y tarjetas (informativo: no entra al modelo)" in comp
    for row in ("Goles 1T a favor", "Córners 2T en contra", "Faltas recibidas", "Amarillas del rival"):
        assert f"| {row} |" in comp
    assert "Goles 1T a favor" in out["json"]["shot_profile"]["halves"]["home"]


def test_export_keeps_as_many_players_as_fit_under_the_limit(monkeypatch):
    """El recorte al tope de tamaño quita jugadores de pocos en pocos: se queda con el tope más alto que cabe."""
    from analysis import export_md as E

    asked = []

    def fake(result, cap=E.PLAYER_CAPS[0]):
        asked.append(cap)
        return "x" * (E.MAX_BYTES - 4_800 + 200 * cap)       # 25 jugadores: 200 por encima del tope (no cabe); 20: 800 por debajo (cabe)

    monkeypatch.setattr(E, "build_markdown", fake)
    monkeypatch.setattr(E, "build_json", lambda result: {})
    monkeypatch.setattr(E.D, "dossier_filenames", lambda result: {"md": "a.md"})
    out = E.build_export(object())
    assert asked[0] == 40 and asked[-1] == 20 and len(out["md"]) == E.MAX_BYTES - 800
    assert list(E.PLAYER_CAPS) == sorted(E.PLAYER_CAPS, reverse=True) and E.PLAYER_CAPS[-1] == 8 and E.MAX_BYTES == 66_000
