"""Cruce de nombres: tildes, apóstrofes, sufijos y alias; lo que no cruza se lista."""
import pytest

from sports.identity import NameIndex, normalize_name


@pytest.mark.parametrize("a,b", [
    ("Luka Dončić", "Luka Doncic"), ("D'Angelo Russell", "DAngelo Russell"), ("D’Angelo Russell", "D'Angelo Russell"),
    ("Jaren Jackson Jr.", "Jaren Jackson"), ("Marvin Bagley III", "Marvin Bagley"), ("J.T. Miller", "JT Miller"),
    ("Alexis Lafrenière", "Alexis Lafreniere"), ("Karl-Anthony Towns", "Karl Anthony Towns"),
])
def test_normalize_equivalences(a, b):
    assert normalize_name(a) == normalize_name(b)


def test_index_resolves_alias_and_lists_unmatched():
    ix = NameIndex()
    ix.add(1, "Nikola Jokić")
    ix.add(2, "Shai Gilgeous-Alexander")
    ix.add(2, "SGA", source="kambi")
    assert ix.resolve("Nikola Jokic") == 1 and ix.resolve("SGA") == 2 and ix.resolve("shai gilgeous alexander") == 2
    assert ix.resolve("Unknown Guy") is None and ix.resolve("Unknown Guy") is None
    assert ix.unmatched() == ["Unknown Guy"]


def test_ambiguous_name_does_not_resolve():
    ix = NameIndex()
    ix.add(1, "Jalen Williams")
    ix.add(2, "Jalen Williams")
    assert ix.resolve("Jalen Williams") is None and ix.unmatched() == ["Jalen Williams"]


def test_same_id_twice_is_not_ambiguous():
    ix = NameIndex()
    ix.add(7, "Brandon Miller")
    ix.add(7, "Brandon Miller")
    assert ix.resolve("brandon miller") == 7


def test_load_index_from_silver(sport_dbs):
    from sqlalchemy.orm import Session

    from sports.identity import load_index
    from sports.models import Alias, Player

    eng = sport_dbs("nba")
    with Session(eng.silver) as s:
        s.add(Player(player_id=10, name="Luka Dončić", normalized=normalize_name("Luka Dončić")))
        s.add(Alias(kind="player", entity_id=10, alias="L. Doncic", normalized=normalize_name("L. Doncic"), source="kambi"))
        s.commit()
    ix = load_index(eng.silver, "player")
    assert ix.resolve("Luka Doncic") == 10 and ix.resolve("L. Doncic") == 10
