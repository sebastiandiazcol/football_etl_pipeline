"""Informe de calidad de los datos NBA/NHL guardados (`tools/sport_quality_report.py`): cuenta bien, no escribe y lee
bases de antes de los controles."""
from pathlib import Path

import pytest
from sqlalchemy import text

from db.database import DATA_DIR
from tests.test_sports_silver import _load
from tools import sport_quality_report as report

OFFICIAL, GENERAL = "Partidos oficiales", "Descargas, calendario y cuotas"


@pytest.fixture
def nba(sport_dbs, sport_json):
    """Un partido NBA de verdad en Silver y Gold (sin jugada a jugada), y lo que se le daña a propósito en Gold."""
    from sports.basketball.gold import build_nba_gold
    from sports.config import load_sport

    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json")
    build_nba_gold(load_sport("nba"))

    def damage(*statements):
        with sport_dbs("nba").gold.begin() as conn:
            for sql in statements:
                conn.execute(text(sql))
        return report.measure(DATA_DIR, "nba")
    return damage


@pytest.fixture
def nhl(sport_dbs, sport_json):
    from sports.config import load_sport
    from sports.hockey.gold import build_nhl_gold

    _load(sport_dbs, sport_json, "nhl", "NHL_4774892_game.json", "NHL_4774892_stats.json", pbp="NHL_4774892_pbp.json")
    build_nhl_gold(load_sport("nhl"))

    def damage(*statements):
        with sport_dbs("nhl").gold.begin() as conn:
            for sql in statements:
                conn.execute(text(sql))
        return report.measure(DATA_DIR, "nhl")
    return damage


def test_healthy_nba_game(nba):
    d = nba()
    official, other = d[OFFICIAL], d["Pretemporada y otros"]
    assert (official["Partidos"], official["Equipos"], other["Partidos"]) == (1, 2, 0)
    assert official["Partido y equipo repetidos"] == official["Partido y jugador repetidos"] == 0
    assert official["Jugadores distintos del equipo: puntos"] == official["Puntos de un jugador distintos de lo que dan sus tiros"] == 0
    assert official["Períodos + prórroga distinto del marcador final (partidos)"] == 0
    assert official["Minutos de los jugadores distintos de 5 × la duración del partido"] == 0
    assert official["Partidos sin jugada a jugada"] == 1 and official["Marcas en data_check: todas"] == 0
    assert official["Sin dato: días de descanso"] == 2          # un solo partido guardado: no se conoce el anterior de ningún equipo
    assert d[GENERAL]["Partidos oficiales por equipo: mínimo"] == 1 and d[GENERAL]["Equipos con 15 o más partidos oficiales"] == 0
    assert d[GENERAL]["Partidos oficiales con los dos equipos en 15 o más partidos previos"] == 0


def test_counts_games_where_both_teams_already_had_enough_games(nba):
    """Cuántos partidos se pueden predecir con la regla de «menos de 15 partidos: sin probabilidad»: los dos equipos
    deben traer 15 partidos oficiales ANTES de ese. Aquí los mismos dos equipos juegan 17 veces: valen el 16.º y el 17.º."""
    d = nba(*[f"INSERT INTO team_game (game_id, team_id, opp_id, in_model, start_utc, pts, opp_pts) "
              f"SELECT game_id + {i}, team_id, opp_id, in_model, datetime(start_utc, '+{i} days'), pts, opp_pts FROM team_game "
              f"WHERE game_id = 4812554" for i in range(1, 17)])[GENERAL]
    assert d["Partidos oficiales por equipo: máximo"] == 17 and d["Equipos con 15 o más partidos oficiales"] == 2
    assert d["Partidos oficiales con los dos equipos en 15 o más partidos previos"] == 2
    assert d["Partidos oficiales con los dos equipos en 20 o más partidos previos"] == 0


def test_counts_what_does_not_add_up_in_nba(nba):
    d = nba("UPDATE player_game SET ast = ast + 1 WHERE player_id = 67210274",
            "UPDATE player_game SET pts = pts + 2 WHERE player_id = 67210274",
            "UPDATE player_game SET seconds = seconds + 600 WHERE player_id = 67210274",
            "UPDATE team_game SET went_ot = 1, minutes = 265 WHERE team_id = 1326",
            "UPDATE team_game SET fga = 0 WHERE team_id = 1326",
            "INSERT INTO player_game (game_id, team_id, player_id, name, in_model) SELECT game_id, team_id, player_id, name, in_model "
            "FROM player_game WHERE player_id = 67210274",
            "INSERT INTO data_check (game_id, team_id, stat, \"check\", detail, excluded) VALUES (4812554, 1311, 'stl', 'players_sum', 'x', 1), "
            "(4812554, 1311, 'seconds', 'team_minutes', 'x', 0)")[OFFICIAL]
    assert d["Jugadores distintos del equipo: asistencias"] == 1 and d["Jugadores distintos del equipo: puntos"] == 1
    assert d["Jugadores distintos del equipo: rebotes ofensivos"] == 0
    assert d["Puntos de un jugador distintos de lo que dan sus tiros"] == 1
    assert d["Minutos de los jugadores distintos de 5 × la duración del partido"] == 2          # uno juega de más; al otro se le alargó el partido
    assert d["Prórroga marcada sin empate en el tiempo reglamentario (partidos)"] == 1
    assert d["Hoja de equipo con 0 tiros (vacía, guardada como 0)"] == 1 and d["Partido y jugador repetidos"] == 1
    assert d["Marcas en data_check: todas"] == 2 and d["Marcas en data_check: jugadores no suman el equipo"] == 1
    assert d["Marcas que excluyen una estadística"] == 1 and d["Partidos y equipo con alguna estadística de jugadores excluida"] == 1


def test_a_marked_mismatch_no_longer_counts_as_a_mismatch(sport_dbs, sport_json):
    """Lo que un modelo puede leer sin aviso: un descuadre ya marcado (con el culpable señalado y su casilla excluida, o
    con la estadística excluida) no cuenta como descuadre; cuenta como marca, y lo excluido se cuenta aparte."""
    from sports.basketball.gold import build_nba_gold
    from sports.config import load_sport

    def drop_points(g, st):
        for m in g["game"]["homeCompetitor"]["lineups"]["members"]:
            if m.get("id") == 67210274:
                next(s for s in m["stats"] if s.get("name") == "Puntos")["value"] = "21"

    _load(sport_dbs, sport_json, "nba", "NBA_4812554_game.json", "NBA_4812554_stats.json", mutate=drop_points)
    build_nba_gold(load_sport("nba"))
    d = report.measure(DATA_DIR, "nba")[OFFICIAL]
    assert d["Jugadores distintos del equipo: puntos"] == 0 and d["Puntos de un jugador distintos de lo que dan sus tiros"] == 0
    assert d["Marcas en data_check: jugadores no suman el equipo"] == 1 and d["Marcas en data_check: puntos de un jugador contra sus tiros"] == 1
    assert d["Partidos y equipo con alguna estadística de jugadores excluida"] == 1
    assert d["Descuadres de jugadores con el culpable señalado (a los demás no se les quita nada)"] == 1
    assert d["Casillas de jugador excluidas (el valor original queda en excluded_value)"] == 1
    assert d["Casillas de equipo excluidas (períodos)"] == 0 and d["Marcas en data_check: falta la fila de un jugador"] == 0


def test_an_excluded_row_explains_every_mismatch_of_its_team_game(nba):
    """Una fila de jugador excluida entera (incompleta) deja a su equipo sin sumar también en lo que antes cuadraba. Eso
    no es un descuadre nuevo sin vigilar: la marca de la fila lo explica, igual que cuando falta la fila de un jugador."""
    gone = "UPDATE player_game SET pts = NULL, pf = NULL WHERE player_id = 67210274"
    d = nba(gone)[OFFICIAL]
    assert d["Jugadores distintos del equipo: puntos"] == 1 and d["Jugadores distintos del equipo: faltas"] == 1
    for check in ("truncated_row", "missing_player_row"):
        d = nba("DELETE FROM data_check", "INSERT INTO data_check (game_id, team_id, player_id, stat, \"check\", detail, excluded) "
                f"VALUES (4812554, 1311, 67210274, 'row', '{check}', 'x', 1)")[OFFICIAL]
        assert d["Jugadores distintos del equipo: puntos"] == 0 and d["Jugadores distintos del equipo: faltas"] == 0, check


def test_an_unmarked_mismatch_still_counts(nba):
    """Si el descuadre no tiene marca (los controles no lo vieron), el informe lo cuenta: es su trabajo comprobarlo por
    su cuenta."""
    d = nba("UPDATE player_game SET stl = stl + 1 WHERE player_id = 67210274")[OFFICIAL]
    assert d["Jugadores distintos del equipo: robos"] == 1 and d["Marcas en data_check: todas"] == 0
    d = nba("INSERT INTO data_check (game_id, team_id, stat, \"check\", detail, excluded) VALUES (4812554, 1311, 'stl', 'players_sum', 'x', 0)")[OFFICIAL]
    assert d["Jugadores distintos del equipo: robos"] == 0 and d["Marcas en data_check: todas"] == 1


def test_healthy_nhl_game_and_what_does_not_add_up(nhl):
    d = nhl()[OFFICIAL]
    assert (d["Partidos"], d["Jugadores (nulo = 0) distintos del equipo: tiros a puerta"], d["Jugadores (nulo = 0) distintos del equipo: asistencias"]) == (1, 0, 0)
    # el portero local perdió un disco: su hoja no lo trae, el equipo sí lo cuenta y el jugada a jugada lo explica
    assert d["Jugadores (nulo = 0) distintos del equipo: pérdidas"] == 1 and d["Jugadores + portero distintos del equipo: pérdidas"] == 0
    assert d["Del portero según el jugada a jugada: pérdidas"] == 1 and d["Del portero según el jugada a jugada: goles"] == 0
    assert d["Porteros con goles, asistencias, tiros o pérdidas en su hoja"] == 0 and d["Marcas en data_check: todas"] == 0
    assert d["Intentos de tiro: media por equipo y partido"] == 57.5 and d["Partidos sin jugada a jugada"] == 0
    assert d["Columna antigua attempts (cuenta dos veces los bloqueados): media"] == 71.5
    assert d["Equipos con un número de patinadores distinto de 18"] == 0 and d["Paradas + goles en contra distinto de tiros en contra"] == 0
    d = nhl("UPDATE player_game SET sog = COALESCE(sog, 0) + 1 WHERE player_id = (SELECT MIN(player_id) FROM player_game WHERE is_goalie = 0 AND team_id = 6420)",
            "UPDATE team_game SET goalie_giveaways = 0 WHERE team_id = 6420",
            "UPDATE team_game SET saves = saves - 1 WHERE team_id = 6393",
            "UPDATE team_game SET sog = 0 WHERE team_id = 6393",
            "DELETE FROM player_game WHERE player_id = (SELECT MAX(player_id) FROM player_game WHERE is_goalie = 0 AND team_id = 6393)")[OFFICIAL]
    assert d["Jugadores (nulo = 0) distintos del equipo: tiros a puerta"] == 2 and d["Jugadores + portero distintos del equipo: tiros a puerta"] == 2
    assert d["Jugadores (nulo = 0) distintos del equipo: pérdidas"] == 1 and d["Jugadores + portero distintos del equipo: pérdidas"] == 1
    assert d["Paradas + goles en contra distinto de tiros en contra"] == 1 and d["Equipos con un número de patinadores distinto de 18"] == 1
    assert d["Hoja de equipo con 0 tiros (vacía, guardada como 0)"] == 1


def test_nhl_base_from_before_has_no_goalie_part(nhl, capsys):
    """Antes no existían las columnas `goalie_*`: esas filas salen «no existía»; las demás se cuentan igual."""
    nhl(*[f"ALTER TABLE team_game DROP COLUMN goalie_{s}" for s in ("goals", "assists", "sog", "giveaways")])
    assert report.main(["--data", DATA_DIR, "--before", DATA_DIR, "--sport", "nhl"]) == 0
    out = capsys.readouterr().out
    assert "| Jugadores + portero distintos del equipo: pérdidas | no existía | no existía |" in out
    assert "| Jugadores (nulo = 0) distintos del equipo: pérdidas | 1 | 1 |" in out


def test_reads_a_base_from_before_and_writes_nothing(nba, capsys):
    """La versión anterior no tenía `data_check`, `quality_flags` ni las columnas nuevas: sale «no existía» y no falla."""
    nba("DROP TABLE data_check", "ALTER TABLE team_game DROP COLUMN quality_flags")
    gold = Path(DATA_DIR, "nba", "gold.db")
    content = gold.read_bytes()
    assert report.main(["--data", DATA_DIR, "--before", DATA_DIR, "--sport", "nba"]) == 0
    out = capsys.readouterr().out
    assert "## NBA" in out and "| Control | Antes | Después |" in out and "| Partidos | 1 | 1 |" in out
    assert "| Marcas en data_check: todas | no existía | no existía |" in out
    assert "| Jugadores distintos del equipo: puntos | 0 | 0 |" in out           # sin marcas se cuenta todo, como antes
    assert gold.read_bytes() == content


def test_one_folder_prints_one_column(nba, capsys):
    assert report.main(["--data", DATA_DIR, "--sport", "nba"]) == 0
    out = capsys.readouterr().out
    assert "| Control | Casos |" in out and "### Partidos oficiales" in out and "### Descargas, calendario y cuotas" in out


def test_missing_base_is_an_error_not_an_empty_report(tmp_path, capsys):
    assert report.main(["--data", str(tmp_path), "--sport", "nba"]) == 1
    assert "No hay base" in capsys.readouterr().out and not list(tmp_path.iterdir())
