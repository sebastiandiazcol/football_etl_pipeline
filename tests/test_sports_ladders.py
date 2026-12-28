"""Escaleras de jugador de Kambi («N+ <estadística>», solo el «Sí»): cada escalón se guarda como «más de N − 0,5», con
familia propia y sin probabilidad de mercado, y nada de lo que hoy lee el dossier cambia. Respuestas reales del
23/12/2026 (Atlanta Hawks - Detroit Pistons) recortadas a dos jugadores."""
import copy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pandas as pd
import pytest

pytestmark = pytest.mark.usefixtures("new_writes_on")      # [store_new] encendido: aquí se prueba lo que hace

START = datetime(2026, 12, 24, 0, 0, tzinfo=timezone.utc)
HOUSES = ("rsico", "betplay")
SCOPE = " - Including Overtime"


def _payload(sport_json, house):
    return sport_json(f"kambi_nba_ladders_{house}.json")


def _rung(label, line, odds=1500, player="Jugador Uno", status="OPEN", kind="OT_YES", offer_id=1):
    return {"id": offer_id, "criterion": {"englishLabel": label}, "eventId": 7,
            "outcomes": [{"type": kind, "line": line, "odds": odds, "participant": player, "status": status}]}


def _event(offers):
    return {"events": [{"id": 7, "homeName": "Local", "awayName": "Visita"}], "betOffers": offers}


def _cfg(ladders, markets=None):
    return SimpleNamespace(key="x", kambi_markets=markets or {}, kambi_ladders=ladders)


def _without_rungs(payloads):
    from sports.ladders import rung_of

    bare = {h: copy.deepcopy(p) for h, p in payloads.items()}
    for p in bare.values():
        p["betOffers"] = [o for o in p["betOffers"] if rung_of(o) is None]
    return bare


def _odds(sport_json, payloads=None, fetched=START - timedelta(hours=7)):
    from sports.config import load_sport
    from sports.odds import get_sport_odds

    cfg = load_sport("nba")
    payloads = payloads or {h: _payload(sport_json, h) for h in HOUSES}
    ev = payloads["rsico"]["events"][0]
    return cfg, get_sport_odds(cfg, ev["homeName"], ev["awayName"], ev["start"], list_fetcher=lambda c, op: [{"event": ev}],
                               event_fetcher=lambda op, eid: payloads[op], now=lambda: fetched)


# ----------------------------------------------------------------------------- qué es un escalón

@pytest.mark.parametrize("offer,expected", [
    (_rung("10+ Points Scored By The Player" + SCOPE, 10000), ("{n}+ Points Scored By The Player", 10)),
    (_rung("1+ Three-Point Field Goals Made By The Player" + SCOPE, 1000), ("{n}+ Three-Point Field Goals Made By The Player", 1)),
    (_rung("Player to score at least 2 points" + SCOPE, 2000), ("Player to score at least {n} points", 2)),
    (_rung("To record a double-double" + SCOPE, 2000), None),                      # la línea no está en el texto
    (_rung("10+ Points Scored By The Player" + SCOPE, 12000), None),               # el número del texto no es la línea
    (_rung("10+ Points Scored By The Player" + SCOPE, 10500), None),               # medio punto: no es «N o más»
    (_rung("10+ Points Scored By The Player" + SCOPE, 10000, kind="OT_OVER"), None),
    (_rung("To score" + SCOPE, None), None),
])
def test_what_a_rung_looks_like(offer, expected):
    from sports.ladders import rung_of

    found = rung_of(offer)
    assert (found if found is None else found[:2]) == expected


def test_two_sided_offer_is_not_a_rung():
    from sports.ladders import rung_of

    offer = _rung("3+ Three-Point Field Goals Made By The Player" + SCOPE, 3000)
    offer["outcomes"].append(dict(offer["outcomes"][0], type="OT_NO"))
    assert rung_of(offer) is None


def test_ladder_family_names():
    from sports import ladders as L

    assert L.ladder_family("player_points") == "player_points_ladder" and L.base_family("player_points_ladder") == "player_points"
    assert L.base_family("player_points") == "player_points"
    assert L.is_ladder("player_ra_ladder") and not L.is_ladder("player_ra") and not L.is_ladder(None)
    assert list(L.is_ladder(pd.Series(["total", "player_pr_ladder", None]))) == [False, True, False]


# ----------------------------------------------------------------------------- lectura de una respuesta

def test_rungs_become_over_rows_at_n_minus_half(sport_json):
    from sports.config import load_sport
    from sports.ladders import read
    from sports.odds import COLUMNS

    df, _ = read(load_sport("nba"), _payload(sport_json, "rsico"), "rsico")
    assert list(df.columns) == COLUMNS and set(df["house"]) == {"rsico"}
    assert df.groupby("family").size().to_dict() == {"player_pr_ladder": 2, "player_rebounds_ladder": 9, "player_threes_ladder": 5}
    reb = df[df.family == "player_rebounds_ladder"].sort_values("line")
    assert list(reb["line"]) == [n - 0.5 for n in range(5, 14)]                    # «5+» … «13+» de Dyson Daniels
    assert set(reb["side"]) == {"over"} and set(reb["participant"]) == {"Dyson Daniels"} and set(reb["scope"]) == {"game"}
    assert reb["includes_ot"].all() and not reb["includes_so"].any() and reb["offer_id"].nunique() == 9
    nine = reb[reb.line == 8.5].iloc[0]
    assert nine.odds == pytest.approx(1.91) and nine.label_en == "9+ Rebounds By The Player - Including Overtime"


def test_rungs_carry_no_market_probability_like_every_one_sided_offer(sport_json):
    """Una oferta de un solo lado se reconoce hoy por no tener `fair` ni `overround` (Rushbet vende puntos + rebotes
    solo con «más de»). Los escalones quedan marcados igual."""
    from sports.config import load_sport
    from sports.ladders import is_ladder, read
    from sports.odds import devig, parse_event

    cfg, payload = load_sport("nba"), _payload(sport_json, "rsico")
    d = devig(pd.concat([parse_event(cfg, payload, "rsico"), read(cfg, payload, "rsico")[0]], ignore_index=True))
    rungs, one_sided = d[is_ladder(d.family)], d[d.family == "player_pr"]
    assert len(rungs) == 16 and rungs["fair"].isna().all() and rungs["overround"].isna().all()
    assert len(one_sided) == 1 and one_sided["fair"].isna().all() and one_sided["overround"].isna().all()
    assert d[d.family == "player_threes"]["fair"].notna().all()                    # la línea de dos lados sigue igual


def test_ladders_without_a_model_are_counted_named_and_left_out(sport_json):
    from sports.config import load_sport
    from sports.ladders import read

    df, summary = read(load_sport("nba"), _payload(sport_json, "rsico"), "rsico")
    assert summary["offers"] == 25 and summary["stored"] == 16 == len(df)
    assert summary["skipped"] == {"sin modelo": {"N+ Blocks By The Player": 1, "N+ Steals & Blocks By The Player": 4,
                                                 "N+ Steals By The Player": 2, "To record a double-double": 1,
                                                 "To record a triple-double": 1}}          # un «Sí» suelto sin «N+»
    assert summary["by_family"] == {"player_pr": 2, "player_rebounds": 9, "player_threes": 5}
    assert not df["label_en"].str.contains("Steals|Blocks|double").any()


def test_closed_rungs_and_unknown_scope_are_skipped_with_the_reason():
    from sports.ladders import read

    cfg = _cfg({"{n}+ Points Scored By The Player": "player_points"})
    offers = [_rung("10+ Points Scored By The Player" + SCOPE, 10000, offer_id=1),
              _rung("12+ Points Scored By The Player" + SCOPE, 12000, status="SUSPENDED", offer_id=2),
              _rung("14+ Points Scored By The Player" + SCOPE, 14000, odds=None, offer_id=3),
              _rung("16+ Points Scored By The Player - Some New Period", 16000, offer_id=4),
              _rung("4+ Points Scored By The Player - Quarter 1", 4000, offer_id=5)]
    df, summary = read(cfg, _event(offers), "rsico")
    assert [(r.line, r.scope, r.includes_ot) for r in df.itertuples()] == [(9.5, "game", True), (3.5, "q1", False)]
    assert summary["offers"] == 5 and summary["stored"] == 2
    assert summary["skipped"] == {"cerrada o sin cuota": {"N+ Points Scored By The Player": 2},
                                  "alcance desconocido": {"N+ Points Scored By The Player": 1}}


def test_the_table_decides_not_the_sport():
    """Otro deporte, otro texto: basta una línea en `[kambi_ladders]`. Sin tabla no se guarda nada y se dice qué se vio."""
    from sports.config import load_sport
    from sports.ladders import read

    offers = [_rung("Player to score at least 2 points" + SCOPE, 2000, odds=3400, player="Sidney Crosby"),
              _rung("3+ Shots on Goal By The Player" + SCOPE, 3000, odds=1450, player="Sidney Crosby", offer_id=2)]
    cfg = _cfg({"Player to score at least {n} points": "player_points_total", "{n}+ shots on goal by the player": "player_sog"})
    df, summary = read(cfg, _event(offers), "betplay")
    assert [(r.family, r.side, r.line, r.odds, r.participant, r.house) for r in df.itertuples()] == [
        ("player_points_total_ladder", "over", 1.5, 3.4, "Sidney Crosby", "betplay"),
        ("player_sog_ladder", "over", 2.5, 1.45, "Sidney Crosby", "betplay")]
    nhl = load_sport("nhl")                                                        # hoy sin tabla de escaleras
    assert nhl.kambi_ladders == {}
    df, summary = read(nhl, _event(offers), "betplay")
    assert df.empty and summary["stored"] == 0
    assert summary["skipped"] == {"sin modelo": {"Player to score at least N points": 1, "N+ Shots on Goal By The Player": 1}}


def test_markets_already_read_are_not_read_twice():
    """«Player to score at least 1 points» ya es un mercado de NHL (lado «sí», línea 1): sigue igual y no se cuenta
    como escalera."""
    from sports.config import load_sport
    from sports.ladders import read
    from sports.odds import parse_event

    nhl, payload = load_sport("nhl"), _event([_rung("Player to score at least 1 points" + SCOPE, 1000)])
    df = parse_event(nhl, payload, "rsico")
    assert len(df) == 1 and df.iloc[0].family == "player_points_1plus" and df.iloc[0].side == "yes" and df.iloc[0].line == 1.0
    rungs, summary = read(nhl, payload, "rsico")
    assert rungs.empty and summary == {"offers": 0, "stored": 0, "skipped": {}, "by_family": {}}


def test_nhl_assists_are_read_with_both_sides():
    """Etiqueta y campos copiados de una respuesta de Rushbet del 28/12/2026: «sí» y «no», línea 1000 (al menos 1)."""
    from sports.config import load_sport
    from sports.odds import devig, parse_event

    outcomes = [dict(type="OT_YES", line=1000, odds=2300, participant="Seth Jarvis", status="OPEN"),
                dict(type="OT_NO", line=1000, odds=1530, participant="Seth Jarvis", status="OPEN")]
    payload = {"events": [dict(id=1, homeName="CAR Hurricanes", awayName="TB Lightning")], "betOffers": [
        dict(id=5, criterion=dict(englishLabel="Player to record at least 1 assists - Including Overtime"), outcomes=outcomes),
        dict(id=6, criterion=dict(englishLabel="Player to record at least 2 assists - Including Overtime"), outcomes=outcomes)]}
    df = devig(parse_event(load_sport("nhl"), payload, "rsico"))
    assert list(df["family"]) == ["player_assists_1plus"] * 2 and list(df["side"]) == ["yes", "no"]        # 2 o más: no se lee
    assert set(df["line"]) == {1.0} and set(df["participant"]) == {"Seth Jarvis"} and df["fair"].sum() == pytest.approx(1)


def test_nba_table_covers_the_eight_modelled_statistics():
    from sports.config import load_sport

    cfg = load_sport("nba")
    assert set(cfg.kambi_ladders.values()) == set(cfg.raw["dossier"]["prop_stats"]) and len(cfg.kambi_ladders) == 8
    assert all("{n}" in pattern for pattern in cfg.kambi_ladders)


def test_every_configured_statistic_reads_its_own_real_text(sport_json):
    """Dos escalones reales de cada escalera de un jugador (Kingston Flemings, Rushbet, 23/12/2026). Cada texto real cae
    en su familia: un texto mal escrito en `[kambi_ladders]`, o dos estadísticas cruzadas, rompen esta prueba."""
    from sports.config import load_sport
    from sports.ladders import NO_MODEL, base_family, read

    expected = {"Points Scored By The Player": ("player_points", [(7.5, 1.13), (9.5, 1.30)]),
                "Rebounds By The Player": ("player_rebounds", [(1.5, 1.07), (2.5, 1.28)]),
                "Assists By The Player": ("player_assists", [(3.5, 1.09), (4.5, 1.24)]),
                "Three-Point Field Goals Made By The Player": ("player_threes", [(0.5, 1.52), (1.5, 3.30)]),
                "Points, Rebounds & Assists By The Player": ("player_pra", [(19.5, 1.30), (24.5, 1.98)]),
                "Points & Rebounds By The Player": ("player_pr", [(14.5, 1.44), (19.5, 2.50)]),
                "Points & Assists By The Player": ("player_pa", [(14.5, 1.21), (19.5, 1.81)]),
                "Rebounds & Assists By The Player": ("player_ra", [(9.5, 1.56), (14.5, 5.00)])}
    rows, summary = read(load_sport("nba"), sport_json("kambi_nba_ladders_stats.json"), "rsico")
    got = {}
    for r in rows.itertuples():
        text = r.label_en.rsplit(" - ", 1)[0].split("+ ", 1)[1]
        got.setdefault(text, (base_family(r.family), []))[1].append((r.line, r.odds))
        assert got[text][0] == base_family(r.family) and r.participant == "Kingston Flemings" and r.side == "over"
    assert got == expected
    assert summary["offers"] == 21 and summary["by_family"] == {family: 2 for family, _ in expected.values()}
    assert summary["skipped"] == {NO_MODEL: {"N+ Blocks By The Player": 1, "N+ Steals & Blocks By The Player": 2,
                                             "N+ Steals By The Player": 2}}


def test_the_old_reader_does_not_change(sport_json):
    """`parse_event` devuelve lo mismo con y sin escaleras en la respuesta: quien arma las cuotas a mano no las ve."""
    from sports.config import load_sport
    from sports.odds import parse_event

    cfg, payloads = load_sport("nba"), {h: _payload(sport_json, h) for h in HOUSES}
    bare = _without_rungs(payloads)
    for h in HOUSES:
        assert len(bare[h]["betOffers"]) == len(payloads[h]["betOffers"]) - 23
        pd.testing.assert_frame_equal(parse_event(cfg, payloads[h], h), parse_event(cfg, bare[h], h))
    assert len(parse_event(cfg, payloads["rsico"], "rsico")) == 2 + 2 + 1 + 2      # ganador, triples, pts+reb (un lado), rebotes


# ----------------------------------------------------------------------------- las dos casas y lo que lee el dossier

def test_rung_with_the_same_price_in_both_houses_is_stored_once(sport_json):
    """Rushbet y BetPlay traen el mismo precio en los 16 escalones: se guarda una fila, la de la primera casa de la
    configuración, y las de la otra se cuentan como iguales. Las filas de dos lados siguen siendo las de las dos."""
    from sports.ladders import SAME_PRICE, is_ladder

    cfg, o = _odds(sport_json)
    rungs = o.by_house[is_ladder(o.by_house.family)]
    assert o.status == "ok" and len(rungs) == 16 and set(rungs.house) == {"rsico"} == {cfg.odds["houses"][0]}
    assert len(o.ladders) == 16 and (o.ladders["n_houses"] == 1).all() and set(o.ladders["best_house"]) == {"Rushbet"}
    assert o.ladders["fair"].isna().all() and SAME_PRICE == "iguales en las dos casas"
    first, second = o.ladder_summary["rsico"], o.ladder_summary["betplay"]
    assert first["stored"] == 16 and SAME_PRICE not in first["skipped"] and sum(first["by_family"].values()) == 16
    assert second["stored"] == 0 and sum(second["skipped"][SAME_PRICE].values()) == 16 and second["by_family"] == {}
    for s in (first, second):
        assert s["offers"] == 25 == s["stored"] + sum(sum(names.values()) for names in s["skipped"].values())
    two_sided = o.by_house[~is_ladder(o.by_house.family)]
    assert two_sided.groupby("house").size().to_dict() == {"betplay": 8, "rsico": 7}        # las de siempre, de las dos


def test_rungs_with_different_prices_keep_both_rows(sport_json):
    from sports.ladders import SAME_PRICE, is_ladder

    payloads = {h: copy.deepcopy(_payload(sport_json, h)) for h in HOUSES}
    rung = next(o for o in payloads["betplay"]["betOffers"] if o["criterion"]["englishLabel"].startswith("3+ Three-Point"))
    assert rung["outcomes"][0]["odds"] == 2280
    rung["outcomes"][0]["odds"] = 2350
    cfg, o = _odds(sport_json, payloads)
    rungs = o.by_house[is_ladder(o.by_house.family)]
    both = rungs[(rungs.family == "player_threes_ladder") & (rungs.line == 2.5) & (rungs.participant == "Corey Kispert")]
    assert len(rungs) == 17 and sorted(zip(both.house, both.odds)) == [("betplay", 2.35), ("rsico", 2.28)]
    assert o.ladder_summary["betplay"]["stored"] == 1 and sum(o.ladder_summary["betplay"]["skipped"][SAME_PRICE].values()) == 15
    assert o.ladder_summary["betplay"]["by_family"] == {"player_threes": 1}
    row = o.ladders[(o.ladders.family == "player_threes_ladder") & (o.ladders.line == 2.5)].iloc[0]
    assert row.n_houses == 2 and row.best_odds == pytest.approx(2.35) and row.best_house == "BetPlay"


def test_the_first_house_given_keeps_the_row_and_a_house_never_drops_its_own(sport_json):
    """El orden es el de las casas de la configuración; dos ofertas del mismo escalón dentro de una casa no se quitan
    entre sí; otro jugador, otra estadística, otro N u otro precio es otra fila."""
    from sports.config import load_sport
    from sports.ladders import SAME_PRICE, attach, read
    from sports.odds import devig, parse_event

    cfg = load_sport("nba")
    ten = "10+ Points Scored By The Player" + SCOPE
    a = _event([_rung(ten, 10000, 1500, "Uno", offer_id=1), _rung(ten, 10000, 1500, "Uno", offer_id=2),
                _rung(ten, 10000, 1500, "Dos", offer_id=3), _rung("11+ Points Scored By The Player" + SCOPE, 11000, 1600, "Uno", offer_id=4)])
    b = _event([_rung(ten, 10000, 1500, "Uno", offer_id=5), _rung(ten, 10000, 1550, "Dos", offer_id=6),
                _rung("11+ Assists By The Player" + SCOPE, 11000, 1600, "Uno", offer_id=7),
                _rung("12+ Points Scored By The Player" + SCOPE, 12000, 1600, "Uno", offer_id=8)])
    for order in (("betplay", "rsico"), ("rsico", "betplay")):
        read_ = {h: read(cfg, p, h) for h, p in zip(order, (a, b))}
        summaries = {h: r[1] for h, r in read_.items()}
        by_house, combined = attach(devig(parse_event(cfg, a, order[0])), {h: r[0] for h, r in read_.items()}, summaries)
        assert list(by_house.house) == [order[0]] * 4 + [order[1]] * 3 and len(combined) == 5
        assert summaries[order[0]]["stored"] == 4 and SAME_PRICE not in summaries[order[0]]["skipped"]
        assert summaries[order[1]]["stored"] == 3 and summaries[order[1]]["skipped"] == {SAME_PRICE: {"N+ Points Scored By The Player": 1}}
        assert summaries[order[1]]["by_family"] == {"player_assists": 1, "player_points": 2}


def test_rung_on_the_main_line_keeps_its_own_price(sport_json):
    """«3+ triples» es «más de 2,5», la misma apuesta que la línea de dos lados: se guardan los dos precios, cada uno
    en su fila. Aquí se le cambia el precio al escalón para ver que no pisa al de la línea."""
    payloads = {h: copy.deepcopy(_payload(sport_json, h)) for h in HOUSES}
    for p in payloads.values():
        rung = next(o for o in p["betOffers"] if o["criterion"]["englishLabel"].startswith("3+ Three-Point"))
        assert rung["outcomes"][0]["odds"] == 2280                                 # hoy la casa pone el mismo precio
        rung["outcomes"][0]["odds"] = 2600
    cfg, o = _odds(sport_json, payloads)
    main = o.markets[(o.markets.family == "player_threes") & (o.markets.side == "over")].iloc[0]
    rung = o.ladders[(o.ladders.family == "player_threes_ladder") & (o.ladders.line == 2.5)].iloc[0]
    assert main.line == 2.5 and main.best_odds == pytest.approx(2.28) and main.fair == pytest.approx((1 / 2.28) / (1 / 2.28 + 1 / 1.57))
    assert rung.best_odds == pytest.approx(2.60) and pd.isna(rung.fair) and rung.participant == main.participant == "Corey Kispert"
    same = o.by_house[(o.by_house.participant == "Corey Kispert") & (o.by_house.line == 2.5) & (o.by_house.side == "over")
                      & (o.by_house.house == "rsico")]
    assert sorted(same.family) == ["player_threes", "player_threes_ladder"] and sorted(same.odds) == pytest.approx([2.28, 2.60])


def test_what_the_dossier_reads_does_not_change(sport_json):
    """`markets` es lo que el dossier lee de las cuotas: idéntico con y sin escaleras en la respuesta de la casa."""
    payloads = {h: _payload(sport_json, h) for h in HOUSES}
    _, with_ladders = _odds(sport_json)
    _, without = _odds(sport_json, _without_rungs(payloads))
    pd.testing.assert_frame_equal(with_ladders.markets, without.markets)
    assert not with_ladders.markets.family.str.endswith("_ladder").any()
    assert without.ladders.empty and all(s["stored"] == 0 and s["offers"] == 2 for s in without.ladder_summary.values())
    assert all(set(s["skipped"]["sin modelo"]) == {"To record a double-double", "To record a triple-double"}
               for s in without.ladder_summary.values())                              # un «Sí» suelto que no es escalera
    assert len(with_ladders.by_house) == len(without.by_house) + 16         # iguales en las dos casas: una vez


def test_dossier_files_are_the_same_with_and_without_ladders(sport_json):
    """Nada se muestra todavía: el .md y `datos_completos.json` salen idénticos aunque la casa venda escaleras."""
    from sports.config import load_sport
    from sports.dossier import build_dossier
    from tests.test_sports_dossier import NOW, _players, _view
    from tests.test_sports_model_nba import synthetic

    tg = synthetic(days=60).assign(season_num=87)
    tg = tg.assign(start_utc=pd.to_datetime(tg.start_utc) + pd.Timedelta(days=30))
    pg = _players(tg, ["pts", "reb", "ast", "fg3m"], "seconds", 60)
    pg["name"] = pg["name"].replace({"Jugador 1000": "Corey Kispert", "Jugador 100": "Dyson Daniels"})
    payloads = {h: _payload(sport_json, h) for h in HOUSES}
    out = []
    for p in (payloads, _without_rungs(payloads)):
        cfg, o = _odds(sport_json, p, fetched=NOW)
        out.append(build_dossier(load_sport("nba"), _view(10, 1), tg, pg, o, now=NOW))
    assert out[0]["md"] == out[1]["md"] and out[0]["json"] == out[1]["json"]
    assert {r["name"] for r in out[0]["json"]["props"]} == {"Corey Kispert", "Dyson Daniels"}       # sus líneas normales sí
    assert not any(str(r["family"]).endswith("_ladder") for r in out[0]["json"]["odds_by_house"])


def test_snapshot_stores_the_rungs(sport_json, sport_dbs):
    from sports.ladders import is_ladder
    from sports.odds_store import read_snapshots, save_snapshot

    cfg, o = _odds(sport_json)
    assert save_snapshot(cfg, 5150, START, o) == len(o.by_house)
    snap = read_snapshots(cfg, 5150)
    rungs = snap[is_ladder(snap.family)]
    assert len(rungs) == 16 and rungs["fair"].isna().all() and rungs["overround"].isna().all() and set(rungs["side"]) == {"over"}
    row = rungs[(rungs.house == "rsico") & (rungs.family == "player_pr_ladder") & (rungs.line == 14.5)].iloc[0]
    assert row.odds == pytest.approx(1.66) and row.participant == "Corey Kispert" and row.label_en.startswith("15+ Points & Rebounds")
    keys = ["house", "family", "scope", "side", "line", "participant"]              # un precio = una combinación
    assert not snap.duplicated(keys).any()


# ----------------------------------------------------------------------------- resumen de la captura

def test_capture_summary_names_what_was_left_out(sport_json):
    from sports.ladders import summary_text

    cfg, o = _odds(sport_json)
    left = ("9 sin modelo (N+ Blocks By The Player 1, N+ Steals & Blocks By The Player 4, N+ Steals By The Player 2, "
            "To record a double-double 1, To record a triple-double 1)")
    assert summary_text(o.ladder_summary) == (
        f"escaleras Rushbet: 16 escalones guardados; no guardados: {left}; "
        f"escaleras BetPlay: 0 escalones guardados; no guardados: {left}; 16 iguales en las dos casas")
    assert summary_text({}) == "" and summary_text(None) == ""
    assert summary_text({"rsico": {"offers": 0, "stored": 0, "skipped": {}, "by_family": {}}}) == ""
    one = dict(o.ladder_summary, betplay={"offers": 3, "stored": 3, "skipped": {}, "by_family": {"player_points": 3}})
    assert summary_text(one).endswith("; escaleras BetPlay: 3 escalones guardados") and "escaleras Rushbet: 16" in summary_text(one)
    same = {h: {"offers": 3, "stored": 3, "skipped": {}, "by_family": {"player_points": 3}} for h in HOUSES}
    assert summary_text(same) == "escaleras Rushbet y BetPlay: 3 escalones guardados"          # misma lectura: juntas


def test_screen_text_says_what_the_saved_count_holds(sport_json):
    """Para las dos leyendas de la pantalla: sin escaleras, lo de siempre; con escaleras, cuántas de las cuotas
    guardadas son escalones y cuántos escalones no se guardaron, sumando las casas, con cada motivo."""
    from sports.ladders import saved_text

    cfg, o = _odds(sport_json)
    assert saved_text(31, o.ladder_summary) == ("31 cuotas guardadas (16 son escalones «N+» de jugador; sin guardar 34 "
                                                "ofertas de un solo lado: 18 sin modelo, 16 iguales en las dos casas)")
    nothing = {"offers": 0, "stored": 0, "skipped": {}, "by_family": {}}
    for none in (None, {}, {"rsico": nothing}):
        assert saved_text(45, none) == "45 cuotas guardadas"                          # NHL, o NBA sin escaleras: igual que hoy
    assert saved_text(0, o.ladder_summary) == "0 cuotas guardadas"                   # no se guardó nada: nada que contar
    stored = {"rsico": {"offers": 3, "stored": 3, "skipped": {}, "by_family": {"player_points": 3}}}
    assert saved_text(10, stored) == "10 cuotas guardadas (3 son escalones «N+» de jugador)"
    failed = dict(stored, betplay=dict(nothing, failed="TypeError: x"))
    assert saved_text(10, failed) == "10 cuotas guardadas (3 son escalones «N+» de jugador; escaleras sin leer por un fallo)"


def test_capture_log_line_carries_the_ladder_summary(sport_json, sport_dbs, monkeypatch):
    """La línea que escribe la captura de cierre dice cuántos escalones guardó y qué escaleras dejó fuera."""
    import sports.odds as sodds
    import sports.service as service
    from tools import capture_odds as cap

    cfg, o = _odds(sport_json)
    _, bare = _odds(sport_json, _without_rungs({h: _payload(sport_json, h) for h in HOUSES}))
    monkeypatch.setattr(sodds, "get_sport_odds", lambda *a, **k: o)
    monkeypatch.setattr(service, "_reference", lambda *a, **k: pd.DataFrame())
    detail = {"game": {"id": 5151, "statusGroup": 2, "startTime": "2026-12-23T19:00:00-05:00",
                       "homeCompetitor": {"id": 1, "name": "Atlanta Hawks"}, "awayCompetitor": {"id": 2, "name": "Detroit Pistons"}}}
    line = cap.capture_sport("nba", 5151, lambda: START - timedelta(minutes=8), detail)
    assert line.startswith(f"{len(o.by_house)} cuotas; escaleras Rushbet: 16 escalones guardados; no guardados: 9 sin modelo")
    assert line.endswith("16 iguales en las dos casas")
    monkeypatch.setattr(sodds, "get_sport_odds", lambda *a, **k: bare)
    assert cap.capture_sport("nba", 5152, lambda: START - timedelta(minutes=8), detail) == (
        f"{len(o.by_house) - 16} cuotas; escaleras Rushbet y BetPlay: 0 escalones guardados; no guardados: 2 sin modelo "
        "(To record a double-double 1, To record a triple-double 1)")               # sin escalones: los dos «Sí» sueltos


# ----------------------------------------------------------------------------- una casa sin nada reconocible

def test_house_with_nothing_recognised_does_not_break_the_other(sport_json):
    """Una casa responde, pero con todo cerrado o sin ningún mercado conocido: valen las cuotas de la otra."""
    from sports.config import load_sport
    from sports.odds import get_sport_odds

    cfg = load_sport("nba")
    good = sport_json("kambi_nba_event_rsico.json")
    ev = good["events"][0]
    closed = {"events": [ev], "betOffers": [{"id": 1, "criterion": {"englishLabel": "Moneyline - Including Overtime"},
                                             "outcomes": [{"type": "OT_ONE", "odds": 1900, "status": "SUSPENDED"},
                                                          {"type": "OT_TWO", "odds": 1900, "status": "SUSPENDED"}]}]}
    for payloads in ({"rsico": good, "betplay": closed}, {"rsico": closed, "betplay": good}):
        o = get_sport_odds(cfg, ev["homeName"], ev["awayName"], ev["start"], list_fetcher=lambda c, op: [{"event": ev}],
                           event_fetcher=lambda op, eid: payloads[op], now=lambda: START - timedelta(hours=1))
        assert o.status == "ok" and o.by_house["house"].nunique() == 1 and o.markets["fair"].notna().any()
    o = get_sport_odds(cfg, ev["homeName"], ev["awayName"], ev["start"], list_fetcher=lambda c, op: [{"event": ev}],
                       event_fetcher=lambda op, eid: closed, now=lambda: START)
    assert o.status == "ok" and o.by_house.empty and o.markets.empty and o.ladders.empty


# ----------------------------------------------------------------------------- suspendido y sin precio: como `parse_event`

@pytest.mark.parametrize("state,offer_extra,outcome_extra,kept", [
    ("abierta", {}, {}, True),
    ("suspendida arriba, en la oferta", {"suspended": True}, {}, True),             # `parse_event` no mira ese campo
    ("resultado suspendido", {}, {"status": "SUSPENDED"}, False),
    ("resultado sin estado", {}, {"status": None}, False),
    ("cuota 1,00", {}, {"odds": 1000}, True),                                       # se guarda con precio 1,00
    ("sin cuota", {}, {"odds": None}, False),
    ("cuota 0", {}, {"odds": 0}, False),
])
def test_a_rung_is_kept_or_skipped_like_a_two_sided_market_in_the_same_state(state, offer_extra, outcome_extra, kept):
    """Un escalón y el «más de» de una línea normal, en el mismo estado: o se guardan los dos o ninguno."""
    from sports.ladders import CLOSED, read
    from sports.odds import parse_event

    cfg = _cfg({"{n}+ Points Scored By The Player": "player_points"}, {"Points Scored By The Player": "player_points"})
    over = dict({"type": "OT_OVER", "line": 9500, "odds": 1500, "participant": "Uno", "status": "OPEN"}, **outcome_extra)
    two_sided = dict({"id": 1, "criterion": {"englishLabel": "Points Scored By The Player" + SCOPE}, "eventId": 7,
                      "outcomes": [over, {"type": "OT_UNDER", "line": 9500, "odds": 2400, "participant": "Uno", "status": "OPEN"}]},
                     **offer_extra)
    rung = dict(_rung("10+ Points Scored By The Player" + SCOPE, 10000, player="Uno", offer_id=2), **offer_extra)
    rung["outcomes"][0].update(outcome_extra)
    payload = _event([two_sided, rung])
    normal = parse_event(cfg, payload, "rsico")
    rows, summary = read(cfg, payload, "rsico")
    assert (len(normal[normal.side == "over"]) == 1) is kept and (len(rows) == 1) is kept and len(normal[normal.side == "under"]) == 1
    if kept:
        assert rows.odds.iloc[0] == normal[normal.side == "over"].odds.iloc[0] == outcome_extra.get("odds", 1500) / 1000
    else:
        assert summary["skipped"] == {CLOSED: {"N+ Points Scored By The Player": 1}}
