# analysis/referee_store.py
"""Una fila por partido de fútbol con árbitro, en la base externa.

El Gold de fútbol vive en el disco de la nube, que se borra en cada reinicio: el perfil de un árbitro pasaba de 4
partidos a 2 el mismo día. Aquí queda lo mínimo para rehacer ese perfil (amarillas, faltas y rojas de los dos equipos).
Sin base externa se usa solo el Gold local."""
from __future__ import annotations

import pandas as pd
from sqlalchemy import bindparam, inspect, text

TABLE = "football_referee_match"
COLUMNS = ["match_id", "referee_id", "referee_name", "competition_name", "date_key", "yellows", "fouls", "reds"]
KEPT = ("referee_id", "referee_name", "competition_name", "date_key")      # si aquí faltan, vale lo que ya estaba allá
_DDL = (f"CREATE TABLE IF NOT EXISTS {TABLE} (match_id BIGINT PRIMARY KEY, referee_id BIGINT, referee_name VARCHAR(120), "
        "competition_name VARCHAR(200), date_key INTEGER, yellows INTEGER, fouls INTEGER, reds INTEGER)")
_LOCAL = ("SELECT f.match_id, f.referee_id, r.referee_name, c.competition_name, f.date_key, "
          "f.yellow_cards_for + f.yellow_cards_against AS yellows, f.fouls_for + f.fouls_against AS fouls, "
          "f.red_cards_for + f.red_cards_against AS reds FROM fact_team_match f "
          "LEFT JOIN dim_referee r ON r.referee_id = f.referee_id "
          "LEFT JOIN dim_competition c ON c.competition_id = f.competition_id "
          "WHERE f.is_home = 1 AND COALESCE(f.stats_missing, 0) != 1")


def _external():
    from db import database

    return database.engine_tracking if database.TRACKING_IS_EXTERNAL else None


def local_rows() -> pd.DataFrame:
    from db.database import engine_gold

    return pd.read_sql(text(_LOCAL), engine_gold).drop_duplicates("match_id")


def publish(engine=None) -> int:
    """Sube los partidos del Gold local (inserta o reemplaza por `match_id`; nunca borra otros). Una estadística que un control
    de datos dejó nula reemplaza al número que hubiera. Devuelve cuántos."""
    eng = engine if engine is not None else _external()
    if eng is None:
        return 0
    df = local_rows()
    if df.empty:
        return 0
    rows = [{c: (None if pd.isna(v) else v if isinstance(v, str) else int(v)) for c, v in zip(COLUMNS, r)}
            for r in df[COLUMNS].itertuples(index=False, name=None)]
    sets = ", ".join(f"{c} = excluded.{c}" for c in COLUMNS[1:])
    with eng.begin() as conn:
        conn.execute(text(_DDL))
        have = {r["match_id"]: dict(r) for r in conn.execute(text(f"SELECT {', '.join(COLUMNS)} FROM {TABLE} WHERE match_id IN :i")
                                                             .bindparams(bindparam("i", expanding=True)),
                                                             {"i": [r["match_id"] for r in rows]}).mappings()}
        for r in rows:
            r.update({c: have.get(r["match_id"], {}).get(c) for c in KEPT if r[c] is None})
        rows = [r for r in rows if r != have.get(r["match_id"])]
        if rows:
            conn.execute(text(f"INSERT INTO {TABLE} ({', '.join(COLUMNS)}) VALUES ({', '.join(':' + c for c in COLUMNS)}) "
                              f"ON CONFLICT (match_id) DO UPDATE SET {sets}"), rows)
    return len(rows)


def load(engine=None) -> pd.DataFrame:
    """Partidos con sus totales: base externa más Gold local (gana la local). Un fallo de lectura se propaga."""
    from db import read_cache

    eng = engine if engine is not None else _external()
    parts = [local_rows()]
    if eng is not None and inspect(eng).has_table(TABLE):
        parts.insert(0, read_cache.read(eng, f"SELECT {', '.join(COLUMNS)} FROM {TABLE}",
                                        f"SELECT COUNT(*), MAX(match_id), SUM(yellows), SUM(fouls) FROM {TABLE}"))
    parts = [p for p in parts if not p.empty]
    if not parts:
        return pd.DataFrame(columns=COLUMNS)
    df = pd.concat(parts, ignore_index=True)
    names = df.dropna(subset=["referee_name"]).drop_duplicates("match_id", keep="last").set_index("match_id")["referee_name"]
    df = df.drop_duplicates("match_id", keep="last").reset_index(drop=True)
    df["referee_name"] = df["referee_name"].fillna(df["match_id"].map(names))
    return df
