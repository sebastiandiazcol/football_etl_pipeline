"""Ofertas de un solo lado rotas o raras (revisión independiente del 23/12/2026): contengan lo que contengan, los
mercados de dos lados salen exactamente como los da el lector publicado, fila por fila, y la oferta rara queda contada
con su motivo. Las ofertas están en `fixtures/sports/kambi_ladders_hostile.json` y se ponen encima de la respuesta
real de `kambi_nba_event_<casa>.json` (274 mercados)."""
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

pytestmark = pytest.mark.usefixtures("new_writes_on")      # [store_new] encendido: aquí se prueba lo que hace

FIXTURES = Path(__file__).parent / "fixtures" / "sports"
CASES = json.loads((FIXTURES / "kambi_ladders_hostile.json").read_text(encoding="utf-8"))["cases"]
START = datetime(2026, 12, 19, 0, 0, tzinfo=timezone.utc)
HOUSES = ("rsico", "betplay")
EVENT = 1028754418
TEN = "10+ Points Scored By The Player - Including Overtime"
WHERE = ("una casa", "solo la segunda casa", "las dos casas")


def _rung(label=TEN, line=10000, odds=1500, offer_id=1, **outcome):
    return {"id": offer_id, "criterion": {"englishLabel": label}, "eventId": EVENT,
            "outcomes": [dict({"type": "OT_YES", "line": line, "odds": odds, "participant": "Jugador Uno", "status": "OPEN"}, **outcome)]}


NOT_IN_JSON = {          # valores que un archivo JSON no puede llevar
    "linea infinita en oferta sin familia": [{"id": 9, "criterion": {"englishLabel": "Whatever 5 - Including Overtime"},
                                              "outcomes": [{"type": "OT_YES", "line": float("inf"), "odds": 1500}]}],
    "linea infinita": [_rung(line=float("inf"))],
    "linea que no es un numero": [_rung(line=float("nan"))],
    "cuota infinita o que no es un numero": [_rung(odds=float("inf")), _rung("11+ Points Scored By The Player - Including Overtime", 11000,
                                                                              float("nan"), offer_id=2)],
}
ALL = dict(CASES, **NOT_IN_JSON)


def _base(house: str) -> dict:
    return json.loads((FIXTURES / f"kambi_nba_event_{house}.json").read_text(encoding="utf-8"))


def _payloads(offers, where: str) -> dict:
    """La respuesta real de cada casa, con las ofertas raras añadidas donde diga `where`."""
    out = {h: _base(h) for h in (HOUSES[:1] if where == "una casa" else HOUSES)}
    for house in (HOUSES[1:] if where == "solo la segunda casa" else list(out)):
        out[house]["betOffers"] = out[house]["betOffers"] + copy.deepcopy(offers)
    return out


def _ask(payloads):
    from sports.config import load_sport
    from sports.odds import get_sport_odds

    cfg = load_sport("nba")
    ev = payloads["rsico"]["events"][0]
    return cfg, get_sport_odds(cfg, ev["homeName"], ev["awayName"], ev["start"], list_fetcher=lambda c, op: [{"event": ev}],
                               event_fetcher=lambda op, eid: payloads.get(op) or {}, now=lambda: START - timedelta(hours=7))


def _published(cfg, payloads):
    """Lo que da el lector publicado, que no lee escaleras: (mercados combinados, filas por casa)."""
    from sports.odds import combine, devig, main_lines, parse_event

    by_house = devig(pd.concat([parse_event(cfg, p, h) for h, p in payloads.items()], ignore_index=True))
    return main_lines(combine(by_house)), by_house


def _assert_as_published(o, cfg, payloads):
    from sports.ladders import is_ladder

    markets, by_house = _published(cfg, payloads)
    assert o.status == "ok" and len(markets) == 274
    pd.testing.assert_frame_equal(o.markets, markets)
    pd.testing.assert_frame_equal(o.by_house[~is_ladder(o.by_house["family"])], by_house)     # las mismas filas, al principio
    assert is_ladder(o.by_house["family"].iloc[len(by_house):]).all()


@pytest.mark.parametrize("where", WHERE)
@pytest.mark.parametrize("case", sorted(ALL))
def test_no_one_sided_offer_changes_the_two_sided_markets(case, where):
    payloads = _payloads(ALL[case], where)
    cfg, o = _ask(payloads)
    _assert_as_published(o, cfg, payloads)
    assert set(o.ladder_summary) == set(payloads) and not any(s.get("failed") for s in o.ladder_summary.values())
    assert all(s["offers"] == s["stored"] + sum(_left(s).values()) for s in o.ladder_summary.values())


SEEN = {      # de las ofertas raras de cada caso: cuántas se guardan y cuántas quedan fuera, por motivo
    "cuota como texto": (0, {"cuota ilegible": 1}),
    "cuota como lista": (0, {"cuota ilegible": 1}),
    "cuota verdadero": (0, {"cuota ilegible": 1}),
    "cuota negativa o menor que uno": (1, {"cuota ilegible": 1}),                  # 0,50 se guarda, como hace `parse_event`
    "cuota infinita o que no es un numero": (0, {"cuota ilegible": 2}),
    "resultado vacio en oferta sin familia": (0, {}),                              # ni «Sí» suelto ni texto de escalera
    "resultados como diccionario": (0, {}),
    "resultado que es texto": (0, {}),
    "resultado vacio en una escalera": (0, {"no leído": 1}),
    "resultados como diccionario en una escalera": (0, {"no leído": 1}),
    "sin resultados en una escalera": (0, {"no leído": 2}),
    "linea como texto": (0, {"no leído": 1}),
    "linea ausente": (0, {"no leído": 1}),
    "linea que no es N por mil": (0, {"no leído": 3}),
    "linea infinita": (0, {"no leído": 1}),
    "linea que no es un numero": (0, {"no leído": 1}),
    "linea infinita en oferta sin familia": (0, {"sin modelo": 1}),
    "N cero y N negativo": (0, {"no leído": 1, "sin modelo": 1}),
    "numero dentro de otro numero": (0, {"no leído": 1}),
    "texto sin numero": (0, {"sin modelo": 2}),
    "faltan claves": (1, {"sin modelo": 2, "no leído": 1}),
    "criterion vacio": (0, {"sin modelo": 1}),
    "id de oferta que no es un entero": (0, {"no leído": 3}),
    "partido que no es un entero": (0, {"no leído": 2}),
    "jugador que no es texto": (0, {"no leído": 3}),
    "estado que no es texto": (0, {"cerrada o sin cuota": 2}),
    "misma id que un mercado de dos lados": (1, {}),
    "dos lados con texto de escalera": (0, {"no leído": 1}),
    "mas de en vez de si": (0, {"no leído": 1}),
    "suspendida arriba, cerrada y cuota 1.00": (2, {"cerrada o sin cuota": 3}),
    "textos que casi coinciden": (0, {"sin modelo": 7, "alcance desconocido": 1}),
    "escalones buenos": (4, {}),
    "mismo escalon dos veces": (3, {}),
}


def _left(summary: dict) -> dict:
    return {reason: sum(names.values()) for reason, names in summary["skipped"].items()}


def test_every_hostile_case_says_what_is_expected_of_it():
    assert set(SEEN) == set(ALL)


@pytest.mark.parametrize("case", sorted(ALL))
def test_every_one_sided_offer_seen_is_stored_or_counted_with_its_reason(case):
    """Vistas = guardadas + la suma de los motivos: ninguna oferta de un solo lado se pierde sin contar. La respuesta
    real ya trae tres escalones «16+ puntos» que se guardan."""
    cfg, o = _ask(_payloads(ALL[case], "una casa"))
    summary, (stored, left) = o.ladder_summary["rsico"], SEEN[case]
    assert (summary["stored"], _left(summary)) == (3 + stored, left)
    assert summary["offers"] == summary["stored"] + sum(left.values())


def test_a_price_that_is_not_a_number_is_counted_under_its_own_reason():
    from sports.ladders import BAD_PRICE, summary_text

    cfg, o = _ask(_payloads(CASES["cuota como texto"] + [_rung("11+ Points Scored By The Player - Including Overtime", 11000, [1500], 2)],
                            "una casa"))
    s = o.ladder_summary["rsico"]
    assert s["stored"] == 3 and s["skipped"] == {BAD_PRICE: {"N+ Points Scored By The Player": 2}}     # los 3 del archivo siguen
    assert BAD_PRICE == "cuota ilegible" and "2 cuota ilegible (N+ Points Scored By The Player 2)" in summary_text(o.ladder_summary)


def test_a_reader_that_breaks_leaves_the_markets_untouched(monkeypatch):
    """Si el lector de escaleras falla entero (un fallo que nadie previó), la consulta sale como sin escaleras y el
    resumen lo dice."""
    from sports import ladders

    def boom(cfg, payload, house):
        raise RuntimeError("lector roto")

    monkeypatch.setattr(ladders, "read", boom)
    payloads = _payloads([_rung()], "las dos casas")
    cfg, o = _ask(payloads)
    _assert_as_published(o, cfg, payloads)
    assert len(o.by_house) == len(_published(cfg, payloads)[1]) and o.ladders.empty
    assert all(s["failed"] == "RuntimeError: lector roto" and s["stored"] == 0 for s in o.ladder_summary.values())
    assert ladders.summary_text(o.ladder_summary) == "escaleras Rushbet y BetPlay: sin leer por un fallo (RuntimeError: lector roto)"


def test_one_offer_that_breaks_the_reader_is_counted_and_the_rest_are_read(monkeypatch):
    from sports import ladders

    rung_of = ladders.rung_of

    def picky(offer):
        if offer["criterion"]["englishLabel"].startswith("11+"):
            raise RuntimeError("esta no")
        return rung_of(offer)

    monkeypatch.setattr(ladders, "rung_of", picky)
    payloads = _payloads([_rung(), _rung("11+ Points Scored By The Player - Including Overtime", 11000, offer_id=2)], "una casa")
    cfg, o = _ask(payloads)
    _assert_as_published(o, cfg, payloads)
    s = o.ladder_summary["rsico"]
    assert s["stored"] == 4 and s["skipped"] == {ladders.FAILED: {"oferta ilegible": 1}} and s["offers"] == 5


@pytest.mark.parametrize("column,value", [("offer_id", None), ("event_id", "abc"), ("line", "abc")])
def test_rungs_that_would_change_the_two_sided_rows_are_left_out(monkeypatch, column, value):
    """Una fila de escalón con un valor de otro tipo cambiaría el tipo de la columna entera al unirla: se queda fuera."""
    from sports import ladders

    read = ladders.read

    def odd(cfg, payload, house):
        rows, summary = read(cfg, payload, house)
        return rows.astype({column: "object"}).assign(**{column: value}), summary

    monkeypatch.setattr(ladders, "read", odd)
    payloads = _payloads([_rung()], "las dos casas")
    cfg, o = _ask(payloads)
    _assert_as_published(o, cfg, payloads)
    assert len(o.by_house) == len(_published(cfg, payloads)[1]) and o.ladders.empty
    for s in o.ladder_summary.values():
        assert s["stored"] == 0 and s["offers"] == 4 and s["skipped"] == {ladders.FAILED: {"escalones leídos": 4}} and not s["by_family"]
