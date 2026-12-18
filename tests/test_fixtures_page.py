"""Cartelera: búsqueda sin tildes, filtros, agrupación y etiqueta de cada partido."""
from ui import page_fixtures as pf

FIX = [
    {"game_id": 1, "Hora": "15:00", "Torneo": "LaLiga", "Equipo Local": "Atlético Madrid", "Marcador": "vs",
     "Equipo Visitante": "Sevilla FC", "Estado": "Prog.", "Categoría": "Programado"},
    {"game_id": 2, "Hora": "06:00", "Torneo": "Liga Siria", "Equipo Local": "Jaish", "Marcador": "2 - 1",
     "Equipo Visitante": "Damascus *Club*", "Estado": "Finalizado", "Categoría": "Finalizado"},
    {"game_id": 3, "Hora": "10:00", "Torneo": "LaLiga", "Equipo Local": "Elche CF", "Marcador": "1 - 0",
     "Equipo Visitante": "Getafe", "Estado": "63'", "Categoría": "En Vivo"},
]


def test_search_ignores_accents_and_matches_all_words():
    assert [g["game_id"] for g in pf.filter_fixtures(FIX, query="atletico")] == [1]
    assert [g["game_id"] for g in pf.filter_fixtures(FIX, query="laliga elche")] == [3]
    assert pf.filter_fixtures(FIX, query="no existe") == []


def test_status_and_league_filters_and_counts():
    assert [g["game_id"] for g in pf.filter_fixtures(FIX, status="Finalizado")] == [2]
    assert [g["game_id"] for g in pf.filter_fixtures(FIX, league="LaLiga")] == [1, 3]
    assert pf.status_counts(FIX) == {"Todos": 3, "Programado": 1, "En Vivo": 1, "Finalizado": 1}


def test_groups_put_most_popular_leagues_first_and_sort_by_time():
    fix = [dict(g, popularity=100 if g["Torneo"] == "LaLiga" else 5) for g in FIX]
    groups = pf.group_by_league(fix[1:] + fix[:1])  # la liga menor llega primero
    assert [name for name, _ in groups] == ["LaLiga", "Liga Siria"]
    assert [g["game_id"] for g in groups[0][1]] == [3, 1]


def test_row_label_escapes_markdown_and_marks_state():
    label = pf.row_label(FIX[1])
    assert label.startswith("`06:00` **Jaish** *2 - 1* **Damascus \\*Club\\***") and label.endswith(":gray[Final]")
    assert ":green[En vivo" in pf.row_label(FIX[2]) and ":gray[Por jugar]" in pf.row_label(FIX[0])


def test_long_date_in_spanish():
    from datetime import date

    assert pf.long_date(date(2026, 12, 11)) == "viernes 11 de diciembre"
# La fecha por defecto de la cartelera es la de Colombia, no la del reloj del servidor (UTC en la nube).
from datetime import date, datetime, timezone


def test_local_today_uses_colombia_time():
    from ui.page_fixtures import local_today

    late_night_utc = datetime(2026, 12, 19, 1, 30, tzinfo=timezone.utc)   # 20:30 del 18 en Bogotá
    assert local_today(now=late_night_utc) == date(2026, 12, 18)
    assert local_today(now=datetime(2026, 12, 19, 5, 30, tzinfo=timezone.utc)) == date(2026, 12, 19)
