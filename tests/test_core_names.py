"""Nombres de jugador: casos generales de los tres deportes, no solo los del encargo."""
import pytest

from core.names import resolve


def _r(*players):
    return [dict(id=i, name=p[0], url=p[1] if len(p) > 1 else None, short=p[2] if len(p) > 2 else None,
                 position=p[3] if len(p) > 3 else "Delantero", team_id=1, team_name="Equipo Uno") for i, p in enumerate(players, 1)]


def _one(house, *players, markets=()):
    return resolve([{"name": house, "markets": markets}], _r(*players))[house]


@pytest.mark.parametrize("house,players", [
    ("Cucho Hernández", [("Juan Camilo Hernández", "cucho-hernandez"), ("Aitor Ruibal",)]),
    ("Fran García", [("Francisco Garcia", None), ("Isco",)]), ("Vinicius Junior", [("Vinicius", None), ("Rodrygo",)]),
    ("Vakoun Issouf Bayo", [("Vakoun Bayo",), ("Keinan Davis",)]),
    # no vienen en el encargo
    ("Paco Alcácer", [("Francisco Alcácer",), ("Gerard Moreno",)]), ("Mitch Marner", [("Mitchell Marner",), ("Jack Eichel",)]),
    ("Martin Ødegaard", [("Martin Odegaard",), ("Declan Rice",)]), ("Nikola Jokić", [("Nikola Jokic",), ("Jamal Murray",)]),
    ("P.J. Washington", [("PJ Washington",), ("Luka Doncic",)]), ("Karl Anthony Towns", [("Karl-Anthony Towns",), ("Josh Hart",)]),
    ("K’Andre Miller", [("K'Andre Miller",), ("Seth Jarvis",)]), ("Derrick Jones Jr.", [("Derrick Jones",), ("Kris Dunn",)]),
    ("Heung-Min Son", [("Son Heung-min",), ("James Maddison",)]), ("Evgeny Kuznetsov", [("Evgeni Kuznetsov",), ("Tom Wilson",)]),
    ("Alexandre Texier", [("Alex Texier",), ("Nick Suzuki",)]), ("Natan Bernanrdo de Souza", [("Natan",), ("Marc Bartra",)]),
    ("Gabriel Magalhães", [("Gabriel", "gabriel-magalhaes"), ("Ben White",)]), ("Matías Viña", [("Matias Vina",), ("Luiz Araújo",)]),
    ("Robert Williams III", [("Robert Williams",), ("Deni Avdija",)]), ("Şükrü Yılmaz", [("Sukru Yilmaz",), ("Arda Güler",)]),
    ("Viktor Nygaard", [("Victor Nygaard",), ("Emil Holm",)]), ("Alexei Sidorenko", [("Aliaksei Sidorenko",), ("Ilya Sidorenko",)])])
def test_same_person_is_found(house, players):
    m = _one(house, *players)
    assert m.ok and m.player_id == 1 and 0.7 <= m.confidence <= 1.0 and m.method


@pytest.mark.parametrize("house,players", [
    ("Williams", [("Nico Williams",), ("Iñaki Williams",)]),
    ("J. Williams", [("Jalen Williams",), ("Jaylin Williams",)]),
    ("Thompson", [("Amen Thompson",), ("Ausar Thompson",)]),
    ("Luis Hernández", [("Juan Camilo Hernández", "cucho-hernandez"), ("Luis Rioja",)]),        # otra persona: nombre corriente distinto
    ("Marcus Morris Sr.", [("Marcus Morris Jr.",), ("Paul George",)]),
    ("Seth Curry", [("Stephen Curry",), ("Seth Lundy",)]),
    ("Quinn Hughes", [("Jack Hughes",), ("Luke Hughes",)]),
    ("Gabriel Jesus", [("Gabriel", "gabriel-magalhaes", "Gabriel"), ("Ben White",)]),
    ("Danilo Pereira", [("Danilo Luiz",), ("Marquinhos",)]),
    ("Nadie Conocido", [("Isco",), ("Antony",)])])
def test_doubt_is_excluded_with_a_reason(house, players):
    m = _one(house, *players)
    assert not m.ok and m.player_id is None and m.reason


def test_shared_surname_needs_the_first_name():
    out = resolve(["Nico Williams", "Iñaki Williams", "I. Williams"], _r(("Nico Williams",), ("Iñaki Williams",)))
    assert out["Nico Williams"].player_id == 1 and out["Iñaki Williams"].player_id == 2
    assert not out["I. Williams"].ok                          # su candidato ya es otro nombre de la casa


def test_two_house_names_for_one_player_are_both_dropped():
    out = resolve(["Pipo Rossi", "Tato Rossi"], _r(("Gianluca Rossi",), ("Marco Verdi",)))
    assert not out["Pipo Rossi"].ok and not out["Tato Rossi"].ok


def test_goalkeeper_is_not_a_nickname_for_a_scorer():
    assert not _one("Chuky Navas", ("Keylor Navas", None, None, "Portero"), markets=("goal",)).ok


def test_team_tag_separates_namesakes():
    roster = [dict(id=1, name="Sebastian Aho", team_id=1, team_name="Carolina Hurricanes", position="Forward"),
              dict(id=2, name="Sebastian Aho", team_id=2, team_name="New York Islanders", position="Defenseman")]
    assert resolve(["Sebastian Aho (CAR)"], roster)["Sebastian Aho (CAR)"].player_id == 1
    assert not resolve(["Sebastian Aho"], roster)["Sebastian Aho"].ok


def test_coach_is_never_a_player():
    assert not _one("Rod Brind'Amour", ("Rod Brind'Amour", None, None, "Dirección"), ("Jordan Staal",)).ok


def test_stored_match_is_reused_only_while_it_is_the_only_option():
    old = {"cucho hernandez": {"player_id": 1}}
    roster = _r(("Juan Camilo Hernández", "cucho-hernandez"), ("Isco",))
    assert resolve(["Cucho Hernandez"], roster, stored={"cucho hernandez": {"player_id": 99}})["Cucho Hernandez"].player_id == 1
    roster[0]["url"] = None
    assert resolve(["Cucho Hernández"], roster, stored=old)["Cucho Hernández"].reused
    roster.append(dict(id=3, name="Aarón Hernández", team_id=2, position="Defensor"))
    assert not resolve(["Hernández"], roster, stored={"hernandez": {"player_id": 1}})["Hernández"].ok


def test_roster_joins_saved_players_with_the_current_squad():
    from core.squads import roster

    saved = [dict(id=10, name="Juan Camilo Hernández", team_id=5, position="Delantero", recent=True),
             dict(id=11, name="Pedro Salinas", team_id=5, position="Defensor", recent=False),      # ya no está en el equipo
             dict(id=12, name="Canterano Nuevo", team_id=5, position="Defensor", recent=True)]
    squad = {5: [dict(name="Juan Camilo Hernández", url="cucho-hernandez", short="Hernández", position="Delantero"),
                 dict(name="Fichaje Reciente", url="fichaje-reciente", short=None, position="Delantero"),
                 dict(name="El Míster", url="el-mister", short=None, position="Dirección")]}
    people = {p["name"]: p for p in roster(saved, squad, {5: "Betis"})}
    assert people["Juan Camilo Hernández"]["id"] == 10 and people["Juan Camilo Hernández"]["url"] == "cucho-hernandez"
    assert set(people) == {"Juan Camilo Hernández", "Canterano Nuevo", "Fichaje Reciente"}
    m = resolve(["Cucho Hernández", "Fichaje Reciente"], people.values())
    assert m["Cucho Hernández"].player_id == 10 and m["Fichaje Reciente"].ok and m["Fichaje Reciente"].player_id is None


def test_store_keeps_id_confidence_and_date():
    from sqlalchemy import create_engine, text

    from core import name_store

    eng = create_engine("sqlite://")
    out = resolve(["Cucho Hernández", "Nadie"], _r(("Juan Camilo Hernández", "cucho-hernandez"),))
    assert name_store.save("football", [1, 2], out.values(), engine=eng) == 2
    assert name_store.save("football", [1, 2], out.values(), engine=eng) == 2                # repetir no duplica
    got = name_store.load("football", [1, 2], engine=eng)
    assert got["cucho hernandez"]["player_id"] == 1 and got["cucho hernandez"]["confidence"] == 1.0
    with eng.connect() as c:
        rows = c.execute(text("SELECT house_key, reason, first_seen FROM player_name_map ORDER BY house_key")).all()
    assert len(rows) == 2 and rows[1][1] and all(r[2] for r in rows)


def test_one_row_per_person_with_repeated_ids_and_trades():
    from core.squads import roster

    saved = [dict(id=1, name="Jack Williams", team_id=7, recent=False, last="2026-09-24"),      # id de pretemporada
             dict(id=2, name="Jack Williams", team_id=7, recent=True, last="2026-12-20"),
             dict(id=3, name="Kris Dunn", team_id=8, recent=True, last="2026-12-17"),            # equipo anterior
             dict(id=3, name="Kris Dunn", team_id=7, recent=True, last="2026-12-20"),
             dict(id=4, name="Aaron Gordon", team_id=7, recent=True, last="2026-12-16")]         # fichado por el 8, sin debutar
    sq = lambda *n: [dict(name=x, url=None, short=None, position=None) for x in n]  # noqa: E731
    people = roster(saved, {7: sq("Jack Williams", "Kris Dunn"), 8: sq("Aaron Gordon", "Otro Nombre")})
    assert sorted((p["name"], p["id"], p["team_id"]) for p in people if p["id"]) == [
        ("Aaron Gordon", 4, 8), ("Jack Williams", 2, 7), ("Kris Dunn", 3, 7)]
    assert all(m.ok for m in resolve(["Jack Williams", "Kris Dunn", "Aaron Gordon"], people).values())


def test_namesakes_of_two_teams_stay_apart():
    from core.squads import roster

    sq = [dict(name="Sebastian Aho", url=None, short=None, position=None)]
    people = roster([dict(id=1, name="Sebastian Aho", team_id=1, last="2026-12-01"),
                     dict(id=2, name="Sebastian Aho", team_id=2, last="2026-12-02")], {1: sq, 2: sq})
    assert len(people) == 2 and not resolve(["Sebastian Aho"], people)["Sebastian Aho"].ok


def test_similar_sound_never_beats_two_candidates():
    m = _one("Erik Larsen", ("Eric Larsen",), ("Erick Larsen",))
    assert not m.ok and "varios candidatos" in m.reason
