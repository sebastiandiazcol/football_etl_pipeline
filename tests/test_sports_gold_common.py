"""Piezas compartidas de Gold NBA/NHL (`sports/gold_common.py`): tipos declarados al escribir."""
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
