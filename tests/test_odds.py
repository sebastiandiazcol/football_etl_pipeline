import json
import math
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from analysis import odds

FIX = Path(__file__).parent / "fixtures"
KICKOFF = datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc)


def _load(name):
    with open(FIX / name, encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture(scope="module")
def event_json():
    return _load("kambi_event_1028946550.json")


@pytest.fixture(scope="module")
def listview():
    return _load("kambi_listview_rsico.json")


@pytest.fixture(scope="module")
def events(listview, event_json):
    # La lista real guardada no incluye el partido del evento guardado: se añade para poder emparejarlo.
    return [item["event"] for item in listview["events"]] + [event_json["events"][0]]


@pytest.fixture(scope="module")
def parsed(event_json):
    return odds.parse_offers(event_json["betOffers"], "Bayer Leverkusen", "Beşiktaş", "Rushbet")


def _keys(df):
    return set(df.loc[df["mapped"], "market_key"])


def test_parse_real_event_core_markets(parsed):
    keys = _keys(parsed)
    for k in ("ft.1x2.1", "ft.1x2.X", "ft.1x2.2", "ft.btts.yes", "ft.dc.1X", "ft.dnb.1", "htft.goal_both_halves.yes",
              "ft.win_to_nil.home", "ft.win_to_nil.away", "count.cards_total.4.5.over", "count.red_card.yes",
              "ht.1x2.1", "2h.1x2.2", "count.corners_1x2.1", "count.sot_1x2.1", "count.cards_1x2.2",
              "htft.ht_ft.1/1", "htft.ht_ft.2/2"):
        assert k in keys, k
    for prefix in ("ft.ou.", "ht.ou.", "2h.ou.", "ft.home_totals.", "ft.ah.", "ft.h3w.", "count.corners_total.",
                   "count.corners_home.", "count.corners_total_ht.", "count.fouls_total.", "count.sot_total.",
                   "count.shots_total."):
        assert any(k.startswith(prefix) for k in keys), prefix
    assert len({k for k in keys if k.startswith("ft.ou.") and k.endswith(".over")}) >= 5
    cards = parsed[parsed["market_key"] == "count.cards_total.4.5.over"].iloc[0]
    assert cards["odd"] == pytest.approx(2.15) and bool(cards["approx"])
    assert not parsed.loc[parsed["market_key"] == "ft.1x2.1", "approx"].any()
    assert (parsed.loc[parsed["mapped"], "odd"] > 1.0).all()
    assert (parsed["house"] == "Rushbet").all() and list(parsed.columns) == odds.ODDS_COLUMNS


def test_mapped_key_values(parsed):
    row = parsed[parsed["market_key"] == "ft.1x2.1"].iloc[0]
    assert row["odd"] == pytest.approx(1.42)
    ah = parsed[parsed["market_key"].fillna("").str.startswith("ft.ah.")]
    assert {"ft.ah.-1.home", "ft.ah.-1.5.home", "ft.ah.0.5.away"} <= set(ah["market_key"])  # entera y .5
    assert not ah["market_key"].str.contains(r"\.(?:25|75)\.").any()  # las de cuarto de línea no se mapean
    assert (parsed.loc[~parsed["mapped"], "criterion"].str.contains(r"Asiático.*\| Bayer Leverkusen \| -1.25")).any()
    h3w = parsed[parsed["market_key"].fillna("").str.startswith("ft.h3w.")]
    assert "ft.h3w.-2.1" in set(h3w["market_key"])


def test_unmapped_kept(parsed):
    unmapped = parsed[~parsed["mapped"]]
    assert len(unmapped) > 50
    assert unmapped["market_key"].isna().all() and (unmapped["criterion"].str.len() > 0).all()
    # Ningún mercado por intervalos queda mapeado
    mapped_crit = parsed.loc[parsed["mapped"], "criterion"]
    assert not mapped_crit.str.contains(r"\d:\d\d-\d").any()
    assert unmapped["criterion"].str.contains(r"0:00-14:59").any()
    # El cuarto de línea del hándicap asiático se conserva sin mapear
    assert unmapped["criterion"].str.contains("siático").any()


def test_devig_sums_to_one(parsed):
    full = parsed.dropna(subset=["fair_market"])
    assert len(full) > 100
    # Doble oportunidad paga con 2 de 3 resultados: sus probabilidades justas suman 2; el resto suma 1
    expected = full.groupby(["house", "offer_id"])["market_key"].first().fillna("").str.contains(r"\.dc\.").map(
        {True: 2.0, False: 1.0})
    sums = full.groupby(["house", "offer_id"])["fair_market"].sum()
    assert ((sums - expected).abs() < 1e-9).all() and (expected == 2.0).any()
    assert (full.loc[full["mapped"], "overround"] > 0).all()
    assert ((full["implied"] - 1 / full["odd"]).abs() < 1e-12).all()
    one_sided = parsed[parsed.groupby(["house", "offer_id"])["odd"].transform("size") == 1]
    assert one_sided["fair_market"].isna().all() and one_sided["implied"].notna().all()


def test_suspended_outcome_dropped(parsed):
    goals = parsed[(parsed["criterion"].str.startswith("Total de goles de Bayer Leverkusen"))
                   & (parsed["line"] == 5.5)]
    assert list(goals["market_key"]) == ["ft.home_totals.5.5.over"]
    assert math.isnan(goals.iloc[0]["fair_market"])
    assert goals.iloc[0]["odd"] == pytest.approx(12.5)
    assert (parsed["status"] == "OPEN").all()


def test_player_markets_need_name_match(event_json):
    names = ["Patrik Schick", "Nathan Tella"]
    df = odds.parse_offers(event_json["betOffers"], "Bayer Leverkusen", "Beşiktaş", "Rushbet", player_names=names)
    keys = _keys(df)
    assert "player.goal.patrik schick.1" in keys
    assert "player.goal.nathan tella.1" in keys
    players = {k.split(".")[2] for k in keys if k.startswith("player.")}
    assert players == {"patrik schick", "nathan tella"}
    without = odds.parse_offers(event_json["betOffers"], "Bayer Leverkusen", "Beşiktaş", "Rushbet")
    assert not any(k.startswith("player.") for k in _keys(without))


def test_match_event_accents_and_suffixes(events):
    ev, score, cands = odds.match_event(events, "Bayer 04 Leverkusen", "Besiktas JK", KICKOFF)
    assert ev["id"] == 1028946550 and score >= 0.72 and cands[0]["event_id"] == 1028946550
    ev, _, _ = odds.match_event(events, "Mjallby AIF", "Pafos FC", KICKOFF)
    assert ev["id"] == 1029243121
    synthetic = {"id": 9, "name": "AC Milán - Sunderland", "homeName": "AC Milán", "awayName": "Sunderland",
                 "start": "2026-12-10T20:00:00Z", "state": "NOT_STARTED"}
    ev, _, _ = odds.match_event(events + [synthetic], "AC Milan", "Sunderland AFC", KICKOFF)
    assert ev["id"] == 9


def test_match_rejects_other_day_and_low_similarity(events):
    ev, score, cands = odds.match_event(events, "Bayer 04 Leverkusen", "Besiktas JK",
                                        datetime(2026, 12, 12, 20, 0, tzinfo=timezone.utc))
    assert ev is None and cands == []
    ev, _, cands = odds.match_event(events, "Real Madrid", "Getafe", KICKOFF)
    assert ev is None and 0 < len(cands) <= 8
    assert set(cands[0]) == {"event_id", "name", "start", "score"}


def test_match_skips_started_events(events):
    # Getafe - Inter Club d'Escaldes está STARTED en la lista real
    ev, _, _ = odds.match_event(events, "Getafe", "Inter Club d'Escaldes", KICKOFF)
    assert ev is None


def test_match_without_start_needs_strong_similarity(events):
    ev, _, _ = odds.match_event(events, "Bayer Leverkusen", "Besiktas", None)
    assert ev["id"] == 1028946550
    ev, _, cands = odds.match_event(events, "Bayer Leverkusen", "Basel", None)
    assert ev is None and cands


_GENERIC = {"fc", "cf", "sc", "ac", "cd", "ca", "afc", "aif", "if", "ik", "fk", "bk", "sk", "jk", "sv", "tsv", "vfb",
            "vfl", "fsv", "ssc", "ss", "as", "us", "rc", "rcd", "ud", "sd", "cs", "cp", "se", "ec", "fbc", "club",
            "deportivo", "de", "calcio", "futbol", "football"}


def _short(name):
    import re
    import unicodedata
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    words = re.sub(r"[^A-Za-z0-9]+", " ", plain).split()
    return " ".join(w for w in words if w.lower() not in _GENERIC and len(w) > 1)


def test_short_names_match_real_events(listview):
    real = [dict(item["event"], state="NOT_STARTED") for item in listview["events"]
            if "(" not in item["event"]["name"]]
    assert len(real) >= 20
    checked = 0
    for event in real:
        home, away = _short(event["homeName"]), _short(event["awayName"])
        if not home or not away or (home == event["homeName"] and away == event["awayName"]):
            continue  # solo equipos que realmente cambian al abreviar
        found, _, _ = odds.match_event(real, home, away, _parse(event["start"]))
        assert found is not None and found["id"] == event["id"], (home, away)
        checked += 1
    assert checked >= 6
    mj = next(e for e in real if e["id"] == 1029243121)
    found, _, _ = odds.match_event(real, "Mjällby", "Pafos", _parse(mj["start"]))
    assert found["id"] == 1029243121


def _parse(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def test_match_does_not_pick_extended_names():
    def ev(i, h, a):
        return {"id": i, "name": f"{h} - {a}", "homeName": h, "awayName": a, "start": "2026-12-10T20:00:00Z",
                "state": "NOT_STARTED"}

    for home, away in (("Real Madrid Castilla", "Getafe B"), ("Real Madrid Castilla", "Getafe")):
        found, _, cands = odds.match_event([ev(1, home, away)], "Real Madrid", "Getafe", KICKOFF)
        assert found is None and cands and cands[0]["event_id"] == 1
    found, _, _ = odds.match_event([ev(2, "Inter Miami", "Orlando City")], "Inter", "Orlando City", KICKOFF)
    assert found is None
    found, _, _ = odds.match_event([ev(3, "Barcelona Atletic", "Getafe")], "Barcelona", "Getafe", KICKOFF)
    assert found is None
    found, _, _ = odds.match_event([ev(4, "S.C. Braga", "AS Mónaco")], "Braga", "Monaco", KICKOFF)
    assert found["id"] == 4


def test_match_does_not_pick_lookalike():
    def ev(i, name, h, a):
        return {"id": i, "name": name, "homeName": h, "awayName": a, "start": "2026-12-10T20:00:00Z",
                "state": "NOT_STARTED"}

    events = [ev(1, "Barcelona (F) - Madrid CFF", "Barcelona (F)", "Madrid CFF"),
              ev(2, "Barcelona U19 - Madrid U19", "Barcelona U19", "Madrid U19")]
    found, _, _ = odds.match_event(events, "Barcelona", "Real Madrid", KICKOFF)
    assert found is None


def test_normalize_team():
    assert odds.normalize_team("Beşiktaş JK") == odds.normalize_team("Besiktas")
    assert odds.normalize_team("AC Milan") == "milan"


def test_devig_double_chance_target_is_per_offer():
    df = pd.DataFrame({"house": "H", "market_key": ["ft.dc.1X", "ft.dc.12", None], "odd": [1.2, 1.3, 2.5],
                       "offer_id": 1})
    out = odds.devig(df)
    assert out["fair_market"].sum() == pytest.approx(2.0)


def test_get_odds_network_failure():
    res = odds.get_odds("A", "B", KICKOFF, list_fetcher=lambda op: [], offers_fetcher=lambda op, i: [])
    assert res.status == "sin_respuesta" and res.odds.empty and list(res.odds.columns) == odds.ODDS_COLUMNS

    def boom(*a, **k):
        raise RuntimeError("red caída")

    res = odds.get_odds("A", "B", KICKOFF, list_fetcher=boom, offers_fetcher=boom)
    assert res.status == "sin_respuesta" and res.odds.empty and res.event_id is None


def test_get_odds_no_match(events):
    res = odds.get_odds("Real Madrid", "Getafe", KICKOFF, list_fetcher=lambda op: events,
                        offers_fetcher=lambda op, i: [])
    assert res.status == "sin_partido" and res.odds.empty and res.candidates


def test_get_odds_ok_two_houses(events, event_json):
    res = odds.get_odds("Bayer Leverkusen", "Beşiktaş", KICKOFF, list_fetcher=lambda op: events,
                        offers_fetcher=lambda op, i: event_json["betOffers"])
    assert res.status == "ok" and res.event_id == 1028946550 and res.fetched_at is not None
    assert set(res.odds["house"]) == {"Rushbet", "BetPlay"}
    assert res.event_name == "Bayer Leverkusen - Beşiktaş" and res.match_score >= 0.72


def test_get_odds_manual_event_id_forces_choice(events, event_json):
    seen = []

    def offers(op, event_id):
        seen.append((op, event_id))
        return event_json["betOffers"]

    res = odds.get_odds("Otro", "Equipo", KICKOFF, event_id=1028946550, ops=("rsico",),
                        list_fetcher=lambda op: events, offers_fetcher=offers)
    assert res.status == "ok" and seen == [("rsico", 1028946550)] and set(res.odds["house"]) == {"Rushbet"}


def test_goal_both_halves_no_and_player_cards_approx():
    """M-1: el 'No' de gol en ambas mitades se mapea; M-2: tarjeta de jugador es comparación aproximada."""
    both = {"id": 1, "criterion": {"englishLabel": "Goal in Both Halves", "label": "Gol en ambas mitades", "lifetime": "FULL_TIME"},
            "outcomes": [{"type": "OT_YES", "odds": 1300, "status": "OPEN", "label": "Sí"},
                         {"type": "OT_NO", "odds": 3050, "status": "OPEN", "label": "No"}]}
    card = {"id": 2, "criterion": {"englishLabel": "To Get a Card", "label": "Recibe tarjeta", "lifetime": "FULL_TIME"},
            "outcomes": [{"type": "OT_YES", "odds": 4000, "status": "OPEN", "participant": "Patrik Schick", "line": 500}]}
    df = odds.parse_offers([both, card], "Bayer Leverkusen", "Beşiktaş", "Rushbet", player_names=["Patrik Schick"])
    keys = df.set_index("market_key")
    assert {"htft.goal_both_halves.yes", "htft.goal_both_halves.no"} <= set(keys.index)
    assert keys.loc[["htft.goal_both_halves.yes", "htft.goal_both_halves.no"], "fair_market"].sum() == pytest.approx(1.0)
    card_keys = [k for k in keys.index if str(k).startswith("player.card.")]
    assert card_keys and bool(keys.loc[card_keys[0], "approx"])
    assert not bool(keys.loc["htft.goal_both_halves.no", "approx"])


# ----------------------------------------------------------------------------- alias de equipos (punto 14)

def test_team_aliases_match_names_that_text_similarity_misses():
    from analysis import odds as O

    for stats_name, house_name in (("Inter Milan", "Inter"), ("Brujas", "Club Brugge"), ("Estrella Roja", "Crvena Zvezda"),
                                   ("Colonia", "FC Köln")):
        assert O._text_similarity(stats_name, house_name) < O.MIN_TEAM, stats_name   # antes: no emparejaba
        assert O._team_similarity(stats_name, house_name) == 1.0, stats_name         # ahora: alias declarado
        assert O._team_similarity(house_name, stats_name) == 1.0
    # un alias no sube el puntaje de otros clubes ni de otras categorías: queda la similitud de texto de siempre
    for other in ("Inter Miami", "Inter Club d'Escaldes", "Inter (F)"):
        assert O._team_similarity("Inter Milan", other) == O._text_similarity("Inter Milan", other) < 1.0
    assert O._team_similarity("Inter Milan", "Inter (F)") <= 0.5


def test_alias_lets_match_event_find_the_game():
    from datetime import datetime, timezone

    from analysis import odds as O

    start = datetime(2026, 12, 9, 20, 0, tzinfo=timezone.utc)
    events = [{"id": 1, "name": "Borussia Dortmund - Inter", "homeName": "Borussia Dortmund", "awayName": "Inter",
               "start": "2026-12-09T20:00:00Z", "state": "NOT_STARTED"},
              {"id": 2, "name": "Inter Miami - Orlando", "homeName": "Inter Miami", "awayName": "Orlando City",
               "start": "2026-12-09T20:00:00Z", "state": "NOT_STARTED"}]
    event, score, _ = O.match_event(events, "Borussia Dortmund", "Inter Milan", start)
    assert event is not None and event["id"] == 1 and score == 1.0


def _team_total_offer(label, offer_id):
    return {"id": offer_id, "criterion": {"englishLabel": label, "label": label},
            "outcomes": [{"type": "OT_OVER", "line": 1500, "odds": 2100, "status": "OPEN"},
                         {"type": "OT_UNDER", "line": 1500, "odds": 1700, "status": "OPEN"}]}


def test_team_totals_mapped_when_kambi_localizes_names():
    """Niza-Toulouse: homeName llega en español ('Niza') y la etiqueta inglesa dice 'Nice'."""
    event = {"id": 77, "name": "Niza - Toulouse", "englishName": "Nice - Toulouse", "homeName": "Niza",
             "awayName": "Toulouse", "start": "2026-12-20T20:00:00Z", "state": "NOT_STARTED"}
    offers = [_team_total_offer("Total Goals by Nice", 1), _team_total_offer("Total Goals by Toulouse", 2)]
    res = odds.get_odds("Nice", "Toulouse", None, ops=("rsico",), event_id=77,
                        list_fetcher=lambda op: [event], offers_fetcher=lambda op, i: offers)
    keys = set(res.odds.loc[res.odds["mapped"], "market_key"])
    assert any(k.startswith("ft.home_totals") for k in keys), keys
    assert any(k.startswith("ft.away_totals") for k in keys), keys


def test_english_names_split_from_event():
    assert odds.english_names({"englishName": "Nice - Toulouse"}) == ("Nice", "Toulouse")
    assert odds.english_names({"englishName": "Sin separador"}) == (None, None)
    assert odds.english_names({}) == (None, None)


def test_get_odds_resolves_players_or_says_why_not():
    """El mercado de un nombre resuelto entra; el del que tiene dos candidatos queda fuera, sin pedir confirmación."""
    event = {"id": 5, "englishName": "A - B", "homeName": "A", "awayName": "B"}
    offer = {"id": 1, "criterion": {"englishLabel": "Player's shots on target", "label": "Tiros", "lifetime": "FULL_TIME"},
             "outcomes": [{"type": "OT_OVER", "line": 500, "odds": 1800, "status": "OPEN", "participant": p}
                          for p in ("Pio Esposito", "M. Thuram", "Martínez")]}
    res = odds.get_odds("A", "B", None, ops=("rsico",), event_id=5, player_names=["Marcus Thuram", "Francesco Pio Esposito", "Lautaro Martínez", "Josep Martínez"],
                        list_fetcher=lambda op: [event], offers_fetcher=lambda op, i: [offer])
    assert set(res.odds["market_key"].dropna()) == {"player.sot.francesco pio esposito.1", "player.sot.marcus thuram.1"}
    assert not res.names["Martínez"].ok and res.names["Martínez"].reason


def test_club_suffixes_and_acronyms_match():
    """Hallazgo 19/12: «Coventry» vs «Coventry City» daba 0.225 y el partido quedaba sin cuotas guardadas."""
    from analysis import odds as O

    for a, b in (("Coventry", "Coventry City"), ("Dunfermline", "Dunfermline Athletic"), ("Ceuta", "AD Ceuta FC"),
                 ("Doncaster", "Doncaster Rovers"), ("Wigan", "Wigan Athletic"), ("QPR", "Queens Park Rangers"),
                 ("PSG", "Paris Saint-Germain"), ("Hamilton", "Hamilton Academical"), ("Plymouth", "Plymouth Argyle")):
        assert O._team_similarity(a, b) >= O.MIN_AVG, (a, b)
        assert O._team_similarity(b, a) >= O.MIN_AVG, (b, a)
    # siguen siendo otros clubes: filiales, otra ciudad, otro club con el mismo comienzo
    for a, b in (("Real Madrid", "Real Madrid Castilla"), ("Barcelona", "Barcelona Atletic"), ("Inter", "Inter Miami"),
                 ("Queens Park", "Queens Park Rangers"), ("Getafe", "Getafe B")):
        assert O._team_similarity(a, b) < O.MIN_TEAM, (a, b)


def test_match_event_finds_suffixed_names():
    ev = {"id": 9, "name": "AFC Bournemouth - Coventry City", "homeName": "AFC Bournemouth", "awayName": "Coventry City",
          "start": "2026-12-10T20:00:00Z", "state": "NOT_STARTED"}
    found, score, _ = odds.match_event([ev], "Bournemouth", "Coventry", KICKOFF)
    assert found is not None and found["id"] == 9 and score >= odds.MIN_AVG


def test_odds_from_snapshot_uses_last_price_before_kickoff_and_devigs_offers():
    """Recalcular un partido terminado con las cuotas guardadas: la última de cada casa antes del inicio, sin margen
    por oferta; las que no se guardaron no aparecen (no se inventan)."""
    import pandas as pd
    from analysis import odds as O

    kick = pd.Timestamp("2026-12-18T19:45:00Z")
    snap = pd.DataFrame([
        ("Rushbet", "ft.ou.2.5.over", 1.80, "2026-12-18T15:00:00"), ("Rushbet", "ft.ou.2.5.over", 1.90, "2026-12-18T19:15:00"),
        ("Rushbet", "ft.ou.2.5.under", 1.90, "2026-12-18T19:15:00"),
        ("Rushbet", "ft.ou.2.5.over", 2.50, "2026-12-18T20:30:00"),            # después del inicio: no cuenta
        ("BetPlay", "ft.1x2.1", 2.0, "2026-12-18T19:00:00"), ("BetPlay", "ft.1x2.X", 3.5, "2026-12-18T19:00:00"),
        ("BetPlay", "ft.1x2.2", 4.0, "2026-12-18T19:00:00"),
        ("BetPlay", "player.sot.nueve.1", 1.8, "2026-12-18T19:00:00"), ("BetPlay", "player.sot.nueve.2", 3.6, "2026-12-18T19:00:00"),
    ], columns=["house", "market_key", "odd", "fetched_at"])
    res = O.odds_from_snapshot(snap, kick)
    assert res.status == O.STATUS_OK and res.fetched_at == pd.Timestamp("2026-12-18T19:15:00", tz="UTC")
    d = res.odds.set_index(["house", "market_key"])
    assert d.loc[("Rushbet", "ft.ou.2.5.over"), "odd"] == 1.90
    assert abs(d.loc[("Rushbet", "ft.ou.2.5.over"), "fair_market"] - 0.5) < 1e-9
    s = 1 / 2 + 1 / 3.5 + 1 / 4
    assert abs(d.loc[("BetPlay", "ft.1x2.1"), "fair_market"] - 0.5 / s) < 1e-9
    assert pd.isna(d.loc[("BetPlay", "player.sot.nueve.1"), "fair_market"])   # un solo lado: sin margen conocido
    assert O.odds_from_snapshot(snap.iloc[:0], kick).status == O.STATUS_NO_MATCH
    # cada precio conserva la hora en que se guardó (la fila del archivo dice de cuándo es su cuota)
    assert res.times[("Rushbet", "ft.ou.2.5.over")] == pd.Timestamp("2026-12-18T19:15:00", tz="UTC")
    assert res.times[("BetPlay", "ft.1x2.1")] == pd.Timestamp("2026-12-18T19:00:00", tz="UTC") and len(res.times) == 7
    assert O.OddsResult(O.STATUS_OK).times == {}


def test_opta_settled_flag_from_kambi_text(parsed):
    """«Resuelto con Opta»: sí cuando el criterio de Kambi dice «(Settled using Opta data)»."""
    assert "opta" in parsed.columns
    shots = parsed[parsed["market_key"].fillna("").str.startswith("count.sot_total")]
    assert len(shots) and shots["opta"].all()
    assert not parsed.loc[parsed["market_key"] == "ft.1x2.1", "opta"].any()
