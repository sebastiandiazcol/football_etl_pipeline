"""«Qué confirmar» (sección 10): cada punto dice qué debe cumplirse, dónde se comprueba, a qué filas impresas afecta y
qué les pasa si no se cumple. Sale de lo que cada fila ya trae; un punto que no toca ninguna fila impresa no se escribe."""
from types import SimpleNamespace

from core import confirm

CFG = SimpleNamespace(key="nba", label="NBA", timezone="America/Bogota", raw={"selection": {"same_bias": 0.08}})
AT = "2026-12-06T14:30:00+00:00"                       # 09:30 en Colombia


def _row(ref, label="Total más de 2.5", **kw):
    return {**dict(ref=ref, label=label, kind="team", column="CANDIDATA", odds=1.75, house="Rushbet", odds_at=AT, diff=0.01,
                   failed_fun=[], failed_value=["valor < 3 %"], player=None, team=None), **kw}


def _tables(V=(), C=(), F=()):
    return {"V": list(V), "C": list(C), "F": list(F)}


def _by_start(items, text):
    return next((i for i in items if i.what.startswith(text)), None)


def test_price_item_covers_every_row_that_can_be_chosen_and_gives_the_time_of_the_prices():
    tables = _tables(V=[_row("V1", "Gana A", column="CON VALOR", house="BetPlay")],
                     C=[_row("C1"), _row("C2", odds_at="2026-12-06T13:10:00+00:00")],
                     F=[_row("F1", column=None, failed_fun=["costo > 8 %"])])
    item = _by_start(confirm.items(CFG, tables, confirm.Facts()), "Que la casa siga pagando")
    assert item.affects == ("V1", "C1", "C2")                                # la sección 6 no se puede elegir
    assert "«Cuota mínima»" in item.what and "entre 06/12 08:10 y 06/12 09:30" in item.what
    assert "BetPlay o Rushbet" in item.where and "antes de apostar" in item.where
    assert "CON VALOR: no apostar" in item.otherwise
    only_fun = _by_start(confirm.items(CFG, _tables(C=[_row("C1")]), confirm.Facts()), "Que la casa siga pagando")
    assert "(cuotas del archivo: 06/12 09:30)" in only_fun.what
    assert "pierde de media" in only_fun.otherwise and "no apostar" not in only_fun.otherwise
    saved = _by_start(confirm.items(CFG, _tables(C=[_row("C1")]), confirm.Facts(saved_odds=True)), "Que la casa siga pagando")
    assert "guardadas" in saved.what


def test_with_nothing_to_choose_nothing_is_listed():
    facts = confirm.Facts(lineup=None, doubts=[dict(team="A", player="Uno")], missing={"A": 2}, providers=1)
    assert confirm.items(CFG, _tables(), facts) == []
    assert confirm.items(CFG, _tables(F=[_row("F1", column=None, failed_fun=["costo > 8 %"])]), facts) == []
    text = "\n".join(confirm.lines([]))
    assert "### Qué confirmar antes de apostar" in text and "Nada que confirmar" in text and "|" not in text


def test_unconfirmed_goalie_points_at_the_rows_it_blocks():
    goalies = {"home": dict(team="Flyers", name=None, status="sin dato"), "away": dict(team="Red Wings", name="John Gibson", status="confirmado")}
    blocked = [_row(f"F{i}", column=None, failed_fun=["portero sin confirmar"]) for i in (1, 2, 3)]
    other = _row("F4", column=None, failed_fun=["portero sin confirmar", "costo > 8 %"])     # no se imprime como «un solo filtro»
    items = confirm.items(CFG, _tables(F=blocked + [other]), confirm.Facts(goalies=goalies))
    assert len(items) == 1
    item = items[0]
    assert item.what == "Que se confirme el portero titular de Flyers" and item.affects == ("F1", "F2", "F3")
    assert "Daily Faceoff" in item.where and "vuelve a exportar" in item.where and "no hay selección" in item.otherwise


def test_confirmed_goalies_are_still_something_to_check_on_the_rows_that_pass():
    goalies = {"home": dict(team="Flyers", name="Dan Vladar", status="confirmado"),
               "away": dict(team="Red Wings", name="John Gibson", status="confirmado")}
    item = _by_start(confirm.items(CFG, _tables(C=[_row("C1"), _row("C2")]), confirm.Facts(goalies=goalies)), "Que sigan de titulares")
    assert "Dan Vladar (Flyers)" in item.what and "John Gibson (Red Wings)" in item.what and item.affects == ("C1", "C2")
    assert "vuelve a exportar" in item.otherwise


def test_goalie_change_sends_team_rows_to_their_scenario_when_the_file_has_it():
    """Segunda parte: un hecho cambia de escenario si el archivo lo trae; si no, descarta."""
    goalies = {"home": dict(team="Flyers", name="Dan Vladar", status="confirmado"),
               "away": dict(team="Red Wings", name="John Gibson", status="confirmado")}
    player = _row("C3", "Ana Ruiz (Flyers) · tiros a puerta más de 1.5", kind="player", player="Ana Ruiz", team="Flyers")
    tables = _tables(C=[_row("C1"), _row("C2"), player])
    item = _by_start(confirm.items(CFG, tables, confirm.Facts(goalies=goalies, goalie_scenarios=("C1", "C2"))), "Que sigan de titulares")
    assert item.affects == ("C1", "C2", "C3")
    assert item.otherwise == ("si cambia un portero: C1 y C2 pasan a la columna de esa pareja en «Escenarios por portero» (si la "
                              "pareja no está en la tabla, se descartan); el resto no cambia: el cálculo de jugadores no usa el portero")
    one = _by_start(confirm.items(CFG, _tables(C=[_row("C1")]), confirm.Facts(goalies=goalies, goalie_scenarios=("C1",))),
                    "Que sigan de titulares")
    assert one.otherwise == ("si cambia un portero: C1 pasa a la columna de esa pareja en «Escenarios por portero» (si la pareja "
                             "no está en la tabla, se descartan)")
    waiting = {"home": dict(team="Flyers", name=None, status="sin dato"), "away": goalies["away"]}
    blocked = [_row(f"F{i}", column=None, failed_fun=["portero sin confirmar"]) for i in (1, 2, 3)]
    item = confirm.items(CFG, _tables(F=blocked), confirm.Facts(goalies=waiting, goalie_scenarios=("F1", "F3")))[0]
    assert item.affects == ("F1", "F2", "F3")
    assert item.otherwise.endswith("«Escenarios por portero» dice cómo quedaría F1 y F3 con cada pareja; cuando se confirme, vuelve a exportar")
    assert item.otherwise.startswith("sin portero confirmado no hay selección")


def test_lineup_not_official_and_players_must_start():
    player = _row("C2", "Ana Ruiz (Norte) · puntos más de 17.5", kind="player", player="Ana Ruiz", team="Norte", exp_minutes=33.2)
    tables = _tables(C=[_row("C1"), player])
    items = confirm.items(CFG, tables, confirm.Facts(lineup="probable", missing={"Norte": 3, "Sur": 0}))
    lineup = _by_start(items, "Que la alineación oficial")
    assert "(hoy: probable; bajas ya informadas: 3 de Norte, sección 4)" in lineup.what and lineup.affects == ("C1", "C2")
    assert "se descartan las selecciones de jugadores de su equipo (el archivo no trae el escenario «falta un compañero»)" in lineup.otherwise
    assert "las de equipo a las que la ausencia perjudica" in lineup.otherwise and "no les sube la probabilidad" in lineup.otherwise
    starts = _by_start(items, "Que sea titular")
    assert "Ana Ruiz (Norte, 33 min)" in starts.what and starts.affects == ("C2",) and "se descarta" in starts.otherwise
    official = confirm.items(CFG, tables, confirm.Facts(lineup="oficial"))
    assert _by_start(official, "Que la alineación oficial") is None and _by_start(official, "Que sea titular") is not None
    unpublished = _by_start(confirm.items(CFG, _tables(C=[_row("C1")]), confirm.Facts(lineup=None)), "Que la alineación oficial")
    assert "(hoy: sin publicar)" in unpublished.what
    assert "«falta un compañero»" not in unpublished.otherwise                                               # sin filas de jugador
    assert "se descartan las selecciones a las que la ausencia perjudica" in unpublished.otherwise
    assert "no les sube la probabilidad" in unpublished.otherwise and "baja la confianza" not in unpublished.otherwise


def test_a_player_who_ends_on_the_bench_goes_to_his_scenario_when_the_file_has_it():
    """Segunda parte: con la tabla «Escenarios por jugador», ser suplente cambia de escenario; no jugar descarta."""
    ana = _row("C1", "Ana Ruiz: 1+ tiros a puerta", kind="player", player="Ana Ruiz", team="Norte", exp_minutes=70)
    eva = _row("C2", "Eva Gil: 2+ remates", kind="player", player="Eva Gil", team="Sur", exp_minutes=64)
    both = _by_start(confirm.items(CFG, _tables(C=[ana, eva]), confirm.Facts(minutes_scenarios=("Ana Ruiz", "Eva Gil"))), "Que sea titular")
    assert both.affects == ("C1", "C2")
    assert both.otherwise == ("si queda de suplente: C1 y C2 pasan al valor «suplente» de «Escenarios por jugador» (sección 9); "
                              "si no juega, se descarta")
    one = _by_start(confirm.items(CFG, _tables(C=[ana, eva]), confirm.Facts(minutes_scenarios=("Ana Ruiz",))), "Que sea titular")
    assert one.otherwise == ("si queda de suplente: C1 pasa al valor «suplente» de «Escenarios por jugador» (sección 9); si no "
                             "juega, se descarta. Las demás se descartan si su jugador no es titular o tiene los minutos limitados")
    none = _by_start(confirm.items(CFG, _tables(C=[ana, eva]), confirm.Facts()), "Que sea titular")
    assert none.otherwise == "si no es titular o tiene los minutos limitados, su selección se descarta"


def test_doubts_name_the_players_and_touch_every_row_that_can_be_chosen():
    doubts = [dict(team="Norte", player="Ana Ruiz"), dict(team="Norte", player="Eva Gil"), dict(team="Sur", player="Luz Paz")]
    player = _row("C2", "Ana Ruiz (Norte) · puntos más de 17.5", kind="player", player="Ana Ruiz", team="Norte", exp_minutes=33.0)
    item = _by_start(confirm.items(CFG, _tables(C=[_row("C1"), player]), confirm.Facts(doubts=doubts)), "Que jueguen")
    assert "Ana Ruiz y Eva Gil (Norte)" in item.what and "Luz Paz (Sur)" in item.what and item.affects == ("C1", "C2")
    assert item.otherwise.startswith("si uno no juega: se descartan") and "no les sube la probabilidad" in item.otherwise
    assert _by_start(confirm.items(CFG, _tables(C=[_row("C1")]), confirm.Facts()), "Que jueguen") is None


def test_card_rule_and_model_far_from_market_touch_only_their_rows():
    cards = _row("C1", "Tarjetas más de 3.5 (liquidación aprox.)", failed_value=["valor < 3 %", "liquidación aproximada"])
    far = _row("C2", "1T: B menos de 0.5", diff=0.125)
    items = confirm.items(CFG, _tables(C=[cards, far, _row("C3")]), confirm.Facts())
    card = _by_start(items, "Que el mercado de tarjetas")
    assert card.affects == ("C1",) and "el modelo cuenta amarillas" in card.what and "se descarta" in card.otherwise
    gap = _by_start(items, "Que ninguna noticia explique")
    assert gap.affects == ("C2",) and "8 puntos" in gap.what and "48 horas" in gap.where
    assert "se descarta" in gap.otherwise and "error del modelo" in gap.otherwise
    assert _by_start(confirm.items(CFG, _tables(C=[_row("C3")]), confirm.Facts()), "Que ninguna noticia") is None


def test_single_price_provider_is_listed_only_when_there_is_one():
    assert _by_start(confirm.items(CFG, _tables(C=[_row("C1")]), confirm.Facts(providers=1)), "Que otra casa").affects == ("C1",)
    assert _by_start(confirm.items(CFG, _tables(C=[_row("C1")]), confirm.Facts(providers=2)), "Que otra casa") is None


def test_sport_specific_items_are_kept_only_if_they_touch_a_printed_row():
    extra = [confirm.Item("Algo del deporte", "en su fuente", ("C1",), "pasa al escenario X"), confirm.Item("Otro", "x", (), "y")]
    items = confirm.items(CFG, _tables(C=[_row("C1")]), confirm.Facts(extra=extra))
    assert _by_start(items, "Algo del deporte") is not None and _by_start(items, "Otro") is None


def test_lines_are_a_table_that_names_the_rows():
    tables = _tables(C=[_row("C1", "Total más de 2.5"), _row("C2", "Gana A"), _row("C3"), _row("C4")])
    items = [confirm.Item("Una cosa", "en la casa", ("C1", "C2"), "se descarta"), confirm.Item("Otra", "prensa", ("C1", "C2", "C3", "C4"), "baja")]
    text = "\n".join(confirm.lines(items, tables))
    assert "| Qué confirmar | Dónde | Selecciones que afecta | Si no se cumple |" in text
    assert "| Una cosa | en la casa | C1 (Total más de 2.5) y C2 (Gana A) | se descarta |" in text       # pocas: con su nombre
    assert "| Otra | prensa | C1–C4 | baja |" in text
    assert confirm.as_dicts(items)[0] == {"what": "Una cosa", "where": "en la casa", "affects": ["C1", "C2"], "otherwise": "se descarta"}


def test_a_missing_teammate_goes_to_his_table_when_the_file_has_it():
    player = _row("C2", "Ana Ruiz (Norte) · puntos más de 17.5", kind="player", player="Ana Ruiz", team="Norte", exp_minutes=33.2)
    facts = confirm.Facts(lineup="probable", doubts=[dict(team="Norte", player="Eva Gil")], teammate_scenarios=("C2",))
    found = confirm.items(CFG, _tables(C=[_row("C1"), player]), facts)
    for start in ("Que la alineación oficial", "Que jueguen los que están en duda"):
        text = _by_start(found, start).otherwise
        assert "C2: busca a quien falta en «Escenarios: falta un compañero»" in text and "sin más confianza" in text
        assert "si quien falta no está en esa tabla, se descarta" in text
