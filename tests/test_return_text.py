"""Fecha de regreso de una baja: 365Scores la manda a medio traducir o en formato de Estados Unidos."""
import pytest

from core.return_text import return_text


@pytest.mark.parametrize("raw, shown", [
    ("Early Enero 2027", "principios de enero de 2027"),
    ("Mid December 2026", "mediados de diciembre de 2026"),
    ("Late march 2027", "finales de marzo de 2027"),
    ("About 1-2 weeks", "aprox. 1-2 semanas"),
    ("About 1 week", "aprox. 1 semana"),
    ("About 3 days", "aprox. 3 días"),
    ("About 2 months", "aprox. 2 meses"),
    ("About a week", "aprox. 1 semana"),
    ("about a month", "aprox. 1 mes"),
    ("About a day", "aprox. 1 día"),
    ("A few days", "unos días"),
    ("A few weeks", "unas semanas"),
    ("a few months", "unos meses"),
    ("12/27/2026", "27 de diciembre de 2026"),
    ("1/3/2027", "3 de enero de 2027"),                             # mes/día/año: no es el 1 de marzo
])
def test_known_forms_are_put_in_spanish(raw, shown):
    assert return_text(raw) == shown


@pytest.mark.parametrize("raw", ["En duda para el juego", "Fuera de la temporada", "Desconocido", "De vuelta a los entrenamientos",
                                 "Out indefinitely", "Early doors", "13/40/2026", "About a while", "Early Sept 2026",
                                 "13/1/2027", "31/12/2026", "2/30/2027", "0/5/2027", "4/31/2027", "A few", "About a fortnight"])
def test_anything_else_is_left_as_it_came(raw):
    """Nunca se inventa una fecha: lo que no se reconoce pasa tal cual."""
    assert return_text(raw) == raw


@pytest.mark.parametrize("raw", [None, "", "   ", float("nan")])
def test_nothing_stays_nothing(raw):
    assert return_text(raw) is None


@pytest.mark.parametrize("raw", [20270103, 3.5, ["Early Enero 2027"], {"fecha": "1/3/2027"}])
def test_what_is_not_text_is_not_shown(raw):
    """La fuente siempre manda texto: un número o una lista no es una fecha de regreso y no se enseña como si lo fuera."""
    assert return_text(raw) is None
