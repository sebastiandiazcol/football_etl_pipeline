"""Piezas compartidas de Gold NBA/NHL (`sports/gold_common.py`): tipos declarados al escribir y descanso."""
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, inspect


def _types(engine, table):
    return {c["name"]: str(c["type"]) for c in inspect(engine).get_columns(table)}


def test_write_gold_declares_the_type_of_every_column(tmp_path):
    """El tipo de cada columna de Gold es fijo: no depende de si ese lote trae nulos, decimales o ningún valor. Un lote
    pequeño (el de la actualización automática) y la base completa dan la misma tabla, aquí y en la base externa."""
    from sports.gold_common import write_gold

    small = pd.DataFrame({"game_id": [1, 2], "team_id": [10, 20], "sog": [30, 31], "shots_missed": [11, 9],
                          "rest_days": [np.nan, 2.0], "b2b": pd.array([None, True], dtype="boolean"), "is_home": [True, False],
                          "start_utc": ["2026-01-01 00:00:00", "2026-01-02 00:00:00"], "quality_flags": [None, None]})
    full = small.assign(sog=[30.0, np.nan], shots_missed=[np.nan, 9.5], quality_flags=["sog", None])
    kinds = []
    for name, frame in (("small", small), ("full", full)):
        engine = create_engine(f"sqlite:///{(tmp_path / (name + '.db')).as_posix()}")
        assert write_gold(engine, {"team_game": frame}) == {"team_game": 2}
        kinds.append(_types(engine, "team_game"))
        back = pd.read_sql("select * from team_game", engine)
        assert back.game_id.tolist() == [1, 2] and pd.isna(back.rest_days[0]) and back.rest_days[1] == 2
        assert back.is_home.tolist() == [1, 0] and pd.isna(back.b2b[0]) and back.b2b[1] == 1
        engine.dispose()
    assert kinds[0] == kinds[1] == {"game_id": "BIGINT", "team_id": "BIGINT", "sog": "FLOAT", "shots_missed": "FLOAT",
                                    "rest_days": "BIGINT", "b2b": "BOOLEAN", "is_home": "BOOLEAN", "start_utc": "TEXT",
                                    "quality_flags": "TEXT"}


def test_write_gold_leaves_unknown_text_columns_to_pandas(tmp_path):
    """Una columna de texto que nadie declaró sigue siendo texto: solo lo numérico pasa a FLOAT."""
    from sports.gold_common import write_gold

    engine = create_engine(f"sqlite:///{(tmp_path / 'x.db').as_posix()}")
    write_gold(engine, {"player_game": pd.DataFrame({"game_id": [1], "player_id": [7], "club": ["x"], "pts": [3]})})
    assert _types(engine, "player_game") == {"game_id": "BIGINT", "player_id": "BIGINT", "club": "TEXT", "pts": "FLOAT"}
    assert pd.read_sql("select * from player_game", engine).iloc[0].tolist() == [1, 7, "x", 3.0]
    engine.dispose()


# ----------------------------------------------------------------------------- descanso

def _at(day, hour=19, minute=0):
    """Hora de inicio en UTC de un partido de diciembre de 2026 que empieza a esa hora local (UTC-5)."""
    return datetime(2026, 12, day, hour, minute) + timedelta(hours=5)


def _games(*rows):
    """(partido, equipo, día, hora local) -> filas con `start_utc` y `start_local`, como en Gold y en la base externa."""
    out = []
    for gid, team, day, *hour in rows:
        local = datetime(2026, 12, day, *(hour or [19]))
        out.append(dict(game_id=gid, team_id=team, start_utc=local + timedelta(hours=5), start_local=local.isoformat() + "-05:00"))
    return pd.DataFrame(out)


def _listing(*rows):
    """(partido, local, visitante, día, hora local) -> `schedule_game`."""
    out = []
    for gid, home, away, day, *hour in rows:
        local = datetime(2026, 12, day, *(hour or [19]))
        out.append(dict(game_id=gid, home_id=home, away_id=away, start_utc=local + timedelta(hours=5),
                        start_local=local.isoformat() + "-05:00"))
    return pd.DataFrame(out)


def _stretch(teams, start, end):
    """`schedule_coverage`: el calendario de esos equipos se conoce completo entre esas dos horas."""
    return pd.DataFrame([dict(team_id=t, start_utc=start, end_utc=end) for t in teams])


def _rest(out):
    return {int(r.team_id): (None if pd.isna(r.rest_days) else int(r.rest_days), None if pd.isna(r.b2b) else bool(r.b2b),
                             None if pd.isna(r.three_in_four) else bool(r.three_in_four)) for r in out.itertuples()}


def test_rest_comes_from_the_previous_game_stored_in_the_external_base():
    """La actualización automática arranca con la carpeta vacía: solo tiene los partidos nuevos y la lista de los días
    desde el último guardado. El partido anterior de cada equipo está en la base externa, y de ahí sale el descanso:
    el 10 jugó anoche (primer partido del último día guardado), el 30 también (más tarde) y el 50 hace tres noches."""
    from sports.gold_common import add_rest

    old = [(90 + i, team, 10) for i, team in enumerate((10, 20, 30, 40, 50, 60))]      # la base trae historia de todos
    stored = _games(*old, (1, 10, 20), (1, 20, 20), (2, 30, 20, 22), (2, 40, 20, 22), (0, 50, 18), (0, 60, 18))
    new = _games((3, 10, 21, 19, 30), (3, 30, 21, 19, 30), (4, 50, 21, 20), (4, 60, 21, 20))
    listed = _listing((1, 10, 20, 20), (2, 30, 40, 20, 22), (3, 10, 30, 21, 19, 30), (4, 50, 60, 21, 20))
    window = _stretch([10, 20, 30, 40, 50, 60], _at(20), _at(21, 20))          # los días listados, del primero al último partido
    got = _rest(add_rest(new, listed, window, stored))
    assert got == {10: (0, True, False), 30: (0, True, False), 50: (2, False, False), 60: (2, False, False)}
    # sin base externa solo se sabe lo que cabe en la lista: el 50 y el 60 no tienen partido anterior a la vista
    alone = _rest(add_rest(new, listed, window))
    assert alone[10] == (0, True, None) and alone[50] == (None, None, None)


def test_the_external_base_answers_only_up_to_its_last_stored_day():
    """La base externa tiene todos los partidos hasta su último día guardado. De ahí al partido nuevo hace falta haber
    listado cada día: si quedó un día sin listar, el equipo pudo jugar ese día y el descanso no se sabe."""
    from sports.gold_common import add_rest

    stored = _games((90, 50, 10), (91, 60, 10), (0, 50, 17), (0, 60, 17), (9, 70, 18), (9, 80, 18))   # último día guardado: el 18
    new = _games((4, 50, 21, 20), (4, 60, 21, 20))
    listed = _listing((4, 50, 60, 21, 20))
    gap = _stretch([50, 60], _at(20), _at(21, 20))                             # se listó desde el 20: el 19 nadie lo miró
    assert _rest(add_rest(new, listed, gap, stored))[50] == (None, None, None)
    whole = _stretch([50, 60], _at(18), _at(21, 20))                           # se listó desde el último día guardado
    assert _rest(add_rest(new, listed, whole, stored))[50] == (3, False, False)


def test_a_game_already_in_the_external_base_gets_rest_on_its_last_stored_day_too():
    """Reconstruir Gold en el PC sin haber listado nada: los partidos del último día guardado en la base ya están en
    ella. De un equipo que jugó ese día se sabe todo hasta ese partido (un equipo no juega dos veces el mismo día), así
    que su descanso no puede quedar en blanco al volver a publicar; del que no jugó ese día solo se sabe hasta que
    empezó el día."""
    from sports.gold_common import add_rest

    stored = _games((90, 10, 10), (90, 20, 10), (91, 30, 10), (91, 40, 10), (92, 50, 10), (92, 60, 10),
                    (1, 10, 19), (1, 30, 19), (2, 20, 19, 21), (2, 50, 19, 21),
                    (3, 10, 20), (3, 40, 20), (4, 30, 20, 22), (4, 20, 20, 22))          # último día guardado: el 20
    gold = stored.copy()                                                        # el PC tiene los mismos partidos
    got = add_rest(gold, None, None, stored)
    last = _rest(got[got.game_id.isin([3, 4])])
    assert last == {10: (0, True, False), 40: (9, False, False),              # el primero del día
                    30: (0, True, False), 20: (0, True, False)}               # y el de las 22:00, que empezó después
    # el 50 y el 60 no jugaron el 20: un partido suyo del 21 sin listar ese tramo queda sin descanso
    new = _games((5, 50, 21), (5, 60, 21))
    assert _rest(add_rest(new, None, None, stored)) == {50: (None, None, None), 60: (None, None, None)}


def test_the_external_base_does_not_answer_before_a_teams_first_stored_game():
    """De un equipo sin partidos guardados (o cuyo primer partido guardado es reciente) la base no dice qué hizo antes:
    su descanso es nulo y «tres en cuatro noches» también."""
    from sports.gold_common import add_rest

    stored = _games((1, 10, 20), (1, 20, 20), (8, 90, 19), (8, 91, 19))
    new = _games((3, 10, 21), (3, 99, 21), (5, 90, 21, 21), (5, 20, 21, 21))
    listed = _listing((1, 10, 20, 20), (3, 10, 99, 21), (5, 90, 20, 21, 21))
    window = _stretch([10, 20, 90, 99], _at(20), _at(21, 21))
    got = _rest(add_rest(new, listed, window, stored))
    assert got[99] == (None, None, None)                                       # nunca visto
    assert got[90] == (1, False, None)                                         # jugó el 19; de antes del 19 no se sabe
    assert got[10] == (0, True, None) and got[20] == (0, True, None)


def test_a_listed_game_that_could_not_be_downloaded_is_still_the_previous_one():
    """Un partido que salió en la lista del día y no se pudo bajar no está guardado, pero se jugó: el descanso del
    siguiente se cuenta desde él, no desde el último guardado."""
    from sports.gold_common import add_rest

    stored = _games((90, 50, 10), (91, 60, 10), (0, 50, 18), (0, 60, 18), (1, 10, 19), (1, 20, 19))
    new = _games((4, 50, 21, 20), (4, 60, 21, 20))
    listed = _listing((1, 10, 20, 19), (5, 50, 70, 20), (4, 50, 60, 21, 20))     # el 5 (día 20) se listó y no se bajó
    window = _stretch([10, 20, 50, 60, 70], _at(19), _at(21, 20))
    got = _rest(add_rest(new, listed, window, stored))
    assert got[50] == (0, True, True) and got[60] == (2, False, False)         # 50: días 18, 20 y 21


def test_stretches_of_known_calendar_that_touch_are_joined():
    """Dos listados del mismo equipo que se pisan dan un tramo seguido; si entre ellos queda un hueco, no."""
    from sports.gold_common import add_rest

    new = _games((2, 1, 5))
    listed = _listing((1, 1, 9, 2), (2, 1, 8, 5))
    joined = pd.concat([_stretch([1], _at(1), _at(3, 12)), _stretch([1], _at(3, 10), _at(6))])
    assert _rest(add_rest(new, listed, joined))[1] == (2, False, False)
    apart = pd.concat([_stretch([1], _at(1), _at(2, 23)), _stretch([1], _at(4), _at(6))])
    assert _rest(add_rest(new, listed, apart))[1] == (None, None, None)


def test_three_in_four_counts_the_games_in_the_external_base():
    from sports.gold_common import add_rest

    stored = _games((1, 10, 17), (1, 11, 17), (2, 10, 18), (2, 12, 18), (3, 10, 19), (3, 13, 19), (4, 14, 20), (4, 15, 20))
    new = _games((5, 10, 21), (5, 14, 21))
    listed = _listing((4, 14, 15, 20), (5, 10, 14, 21))
    window = _stretch([10, 14, 15], _at(20), _at(21))
    got = _rest(add_rest(new, listed, window, stored))
    assert got[10] == (1, False, True)                                         # 18, 19 y 21 en cuatro noches
    assert got[14] == (0, True, None)                                          # su primer partido guardado es de anoche


def test_an_unreadable_external_base_is_told_apart_from_no_base(sport_dbs, remote_db, monkeypatch):
    """Sin partidos guardados en la base no hay calendario (None). Con la base configurada y sin responder,
    `read_stored_calendar` lo dice (lanza) y `stored_calendar`, la que usa Gold, sigue sin ella: el descanso sale de los
    listados, como siempre."""
    import pytest

    from sports import remote
    from sports.config import load_sport
    from sports.gold_common import read_stored_calendar, stored_calendar

    cfg = load_sport("nba")
    assert read_stored_calendar(cfg) is None and stored_calendar(cfg) is None        # base vacía

    def down(cfg):
        raise remote.RemoteUnavailable("la base del historial no responde")

    monkeypatch.setattr(remote, "remote_game_ids", down)
    with pytest.raises(remote.RemoteUnavailable):
        read_stored_calendar(cfg)
    assert stored_calendar(cfg) is None
    remote.set_remote_engine(None)
    assert read_stored_calendar(cfg) is None                                         # sin base externa
