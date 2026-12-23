# tools/sport_migration_check.py
"""Comprueba la base externa de NBA/NHL y ensaya la migración en una COPIA desechable. No usa la red.

La dirección de la base va SOLO en la variable de entorno SPORT_CHECK_DATABASE_URL y nunca se imprime: todo lo que
sale por pantalla pasa por `scrub` (quita la dirección, el usuario, la clave y el servidor) y los errores van sin traza.

  python -m tools.sport_migration_check                            # SOLO MIRA: comprueba la base, no escribe nada
  python -m tools.sport_migration_check --save-counts antes.json   # ... y guarda cuántas filas hay ahora
  python -m tools.sport_migration_check --counts antes.json        # ... y exige que no haya menos filas que entonces
  python -m tools.sport_migration_check --rehearse --data data     # ENSAYO: escribe en la base. Solo en una copia
  python -m tools.sport_migration_check --rehearse --data <proyecto>/data --real-root <proyecto>   # ... desde un worktree

Qué comprueba (cada línea dice OK o FALLA; termina en 0 solo si todo está bien):
  - filas no menos que antes (contra `--counts`, o contra el inicio del ensayo);
  - las dos prórrogas de NBA corregidas (4812297 no tuvo prórroga; 4812414 tuvo dos);
  - ninguna fila con el conteo viejo `attempts` y sin las columnas nuevas (NHL), ningún partido sin grupo de posición
    (NBA): serían partidos que no se volvieron a publicar con este código;
  - la tabla de valores excluidos existe y cada valor guardado en ella corresponde a una casilla que quedó en nulo;
  - ninguna fila que tenía días de descanso los perdió (contra `--counts`, o contra el inicio del ensayo).

El ensayo (`--rehearse`) hace en la copia lo mismo que pasará al publicar este código:
  1. exige que la carpeta de datos (`--data`; se lee, no se modifica) tenga todos los partidos de la base;
  2. quita de la copia los partidos de los últimos días y corre la actualización diaria como en GitHub: carpeta de
     datos vacía, y cada respuesta de 365Scores sale de lo guardado en Bronze (ninguna petición sale a la red);
  3. copia la carpeta de datos, rehace Silver y Gold con este código y lo publica todo (como `tools/sport_publish.py`);
  4. comprueba lo de arriba, y que la columna vieja `attempts` no cambió de valor en ninguna fila.
Se niega a ensayar si la dirección es la de la base de verdad configurada en el proyecto (variables de entorno,
`.env.local`, `.env`, `.streamlit/secrets.toml`), y también si no encuentra ninguna con la que comparar: entonces hay
que decirle dónde está el proyecto (`--real-root <carpeta>`, cuando la herramienta corre en un worktree de la rama) o
que en este equipo no hay base de verdad (`--no-real-check`).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ENV_NAME = "SPORT_CHECK_DATABASE_URL"
REAL_NAMES = ("DATABASE_URL", "DATABASE_URL_UNPOOLED", "FOOTBALL_STORE_URL")
TABLES = ("team_game", "player_game", "team", "availability", "excluded_value")
# Partido -> (went_ot, ot_periods) correctos. Estaban mal en la base publicada: el primero figuraba con prórroga y no
# la tuvo; el segundo tuvo dos y figuraba con una.
OVERTIME = {"nba": {4812297: (0, 0), 4812414: (1, 2)}}
NEW_NHL = ("shot_attempts", "shots_missed", "shots_blocked")
REST_KEY = "_rest"                        # en el archivo de --save-counts: las filas que tenían días de descanso, por deporte
LIST_KEYS = ("id", "competitionId", "seasonNum", "stageNum", "statusGroup", "startTime")
SHOWN = 10                                # cuántos partidos se nombran en un aviso

_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.I)
_HOST = re.compile(r"\b[\w.-]+\.(?:neon\.tech|neon\.build|amazonaws\.com|azure\.com|supabase\.co)\b", re.I)
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_USER = re.compile(r"\b(for user|user=|role)\s*\"?[^\s\"]+\"?", re.I)


class Check(NamedTuple):
    ok: bool
    text: str


# ----------------------------------------------------------------------------- la dirección: se usa, no se muestra

def _normal(url: str) -> str:
    """Misma forma que usa la app (`db/database.py`): Postgres con el conector psycopg."""
    url = (url or "").strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def _address() -> Optional[str]:
    return _normal(os.environ.get(ENV_NAME) or "") or None


def _parts(url: Optional[str]) -> List[str]:
    """Trozos de una dirección que no deben verse: entera, clave, usuario, servidor y nombre o archivo de la base."""
    url = (url or "").strip()
    if not url:
        return []
    found = [url, _normal(url)]
    try:
        u = urlsplit(url)
        found += [p for p in (u.password, u.username, u.hostname, u.path.strip("/")) if p]
    except ValueError:
        pass
    try:
        from sqlalchemy.engine import make_url

        name = make_url(_normal(url)).database
        if name:
            found += [name, name.replace("/", "\\"), str(Path(name)), Path(name).as_posix()]
    except Exception:  # noqa: BLE001 - una dirección mal escrita igual se tapa entera
        pass
    found += [unquote(p) for p in found]
    return sorted({p for p in found if len(p) >= 3}, key=len, reverse=True)


def scrub(msg) -> str:
    """El texto sin nada de la conexión a la base (la del ensayo y las de verdad que haya en el entorno)."""
    out = str(msg)
    for name in (ENV_NAME,) + REAL_NAMES:
        for part in _parts(os.environ.get(name)):
            out = out.replace(part, "***")
    out = _URL.sub("***", out)
    out = _HOST.sub("***", out)
    out = _IP.sub("***", out)
    return _USER.sub(lambda m: m.group(1) + " ***", out)


def say(msg="") -> None:
    print(scrub(msg), flush=True)


def _identity(url: str) -> Tuple[str, str]:
    from sqlalchemy.engine import make_url

    try:
        u = make_url(_normal(url))
    except Exception:  # noqa: BLE001
        return "?", (url or "").strip()
    if u.drivername.startswith("sqlite"):
        return "sqlite", os.path.normcase(os.path.abspath(u.database or ""))
    return (u.host or "").lower().replace("-pooler", ""), (u.database or "").lower()


def same_database(a: str, b: str) -> bool:
    """Las dos direcciones llevan a la misma base (mismo servidor y nombre; da igual el usuario, el conector o si
    pasa por el `-pooler`). En SQLite, el mismo archivo."""
    return _identity(a) == _identity(b)


def configured_addresses(root: Path = ROOT) -> List[str]:
    """Las bases de verdad que este proyecto tiene configuradas: variables de entorno, `.env.local`, `.env` y
    `.streamlit/secrets.toml`. Solo sirven para negarse a ensayar sobre ellas; nunca se imprimen ni se abren."""
    found: List[Optional[str]] = [os.environ.get(name) for name in REAL_NAMES]
    for fname in (".env.local", ".env"):
        path = Path(root, fname)
        if not path.exists():
            continue
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                key, sep, value = line.strip().partition("=")
                if sep and key.strip().removeprefix("export ").strip() in REAL_NAMES:
                    found.append(value.strip().strip('"').strip("'"))
        except OSError:
            continue
    secrets = Path(root, ".streamlit", "secrets.toml")
    if secrets.exists():
        try:
            import tomllib

            data = tomllib.loads(secrets.read_text(encoding="utf-8"))
            found += [data.get(name) for name in REAL_NAMES]
        except (OSError, ValueError):
            pass
    return sorted({str(v).strip() for v in found if v and str(v).strip()})


def _engine(url: str):
    from sqlalchemy import create_engine

    args = {"prepare_threshold": None} if url.startswith("postgresql") else {}       # como la app: sirve con el pooler
    return create_engine(url, echo=False, pool_pre_ping=True, connect_args=args)


class _Quiet(logging.Handler):
    """Los avisos del código, sin traza y sin nada de la conexión."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001
            msg = str(record.msg)
        if record.exc_info and record.exc_info[0] is not None:
            msg += f" ({record.exc_info[0].__name__})"
        say(f"[{record.levelname}] {record.name}: {msg}")


def _safe_logging() -> Callable[[], None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    for h in handlers:
        root.removeHandler(h)
    quiet = _Quiet()
    root.addHandler(quiet)
    root.setLevel(logging.WARNING)

    def restore() -> None:
        root.removeHandler(quiet)
        for h in handlers:
            root.addHandler(h)
        root.setLevel(level)

    return restore


# ----------------------------------------------------------------------------- lecturas de la base

def _has(engine, name: str) -> bool:
    from sqlalchemy import inspect

    return inspect(engine).has_table(name)


def _columns(engine, name: str) -> List[str]:
    from sqlalchemy import inspect

    return [c["name"] for c in inspect(engine).get_columns(name)]


def _frame(engine, sql: str, ids: Optional[List[int]] = None):
    """La consulta en una tabla de pandas. Con `ids`, `:ids` es la lista de partidos."""
    import pandas as pd
    from sqlalchemy import bindparam, text

    stmt = text(sql)
    if ids is not None:
        stmt = stmt.bindparams(bindparam("ids", expanding=True))
    with engine.connect() as conn:
        return pd.read_sql(stmt, conn, params={"ids": [int(i) for i in ids]} if ids is not None else None)


def counts(engine, sport: str) -> Dict[str, int]:
    """Filas de cada tabla del deporte que exista en la base, y partidos distintos."""
    from sqlalchemy import text

    out: Dict[str, int] = {}
    with engine.connect() as conn:
        for table in TABLES:
            if _has(engine, f"{sport}_{table}"):
                out[table] = int(conn.execute(text(f"SELECT COUNT(*) FROM {sport}_{table}")).scalar() or 0)
        if "team_game" in out:
            out["games"] = int(conn.execute(text(f"SELECT COUNT(DISTINCT game_id) FROM {sport}_team_game")).scalar() or 0)
    return out


def _counts_text(sport: str, c: Dict[str, int]) -> str:
    return ", ".join(f"{sport}_{t} {c[t]}" for t in TABLES if t in c) + f"; partidos {c.get('games', 0)}"


def _ids_text(ids) -> str:
    ids = sorted(int(i) for i in ids)
    return ", ".join(str(i) for i in ids[:SHOWN]) + (f" y {len(ids) - SHOWN} más" if len(ids) > SHOWN else "")


def _rest_column(engine, sport: str) -> str:
    """`rest_days`, o un nulo con ese nombre si la base todavía no tiene la columna (nunca recibió un valor)."""
    return "rest_days" if "rest_days" in _columns(engine, f"{sport}_team_game") else "NULL AS rest_days"


def _with_rest(engine, sport: str) -> List[List[int]]:
    """Las filas (partido, equipo) que tienen días de descanso."""
    df = _frame(engine, f"SELECT game_id, team_id, {_rest_column(engine, sport)} FROM {sport}_team_game")
    df = df.dropna(subset=["game_id", "team_id", "rest_days"])
    return sorted([int(g), int(t)] for g, t in zip(df["game_id"], df["team_id"]))


def _rest_missing(engine, sport: str) -> Tuple[int, int]:
    """(filas de partidos oficiales sin días de descanso, filas oficiales)."""
    import pandas as pd

    if "in_model" not in _columns(engine, f"{sport}_team_game"):
        return 0, 0
    df = _frame(engine, f"SELECT in_model, {_rest_column(engine, sport)} FROM {sport}_team_game")
    official = df[pd.to_numeric(df["in_model"], errors="coerce") == 1]
    return int(official["rest_days"].isna().sum()), int(len(official))


# ----------------------------------------------------------------------------- comprobaciones

def check_counts(sport: str, before: Dict[str, int], after: Dict[str, int]) -> Check:
    lower = [t for t in before if after.get(t, 0) < before[t]]
    moves = ", ".join(f"{sport}_{t} {before[t]} -> {after.get(t, 0)}" for t in TABLES if t in before)
    text = f"filas no menos que antes: {moves}; partidos {before.get('games', 0)} -> {after.get('games', 0)}"
    if lower:
        text += ". HAY MENOS en: " + ", ".join("partidos" if t == "games" else f"{sport}_{t}" for t in lower)
    return Check(not lower, text)


def check_overtime(engine, sport: str) -> Optional[Check]:
    """Los partidos de `OVERTIME` con su prórroga corregida en sus dos filas. None si el deporte no tiene ninguno."""
    import pandas as pd

    wanted = OVERTIME.get(sport)
    if not wanted:
        return None
    df = _frame(engine, f"SELECT game_id, went_ot, ot_periods FROM {sport}_team_game WHERE game_id IN :ids", sorted(wanted))
    bad = []
    for gid, (went, periods) in wanted.items():
        rows = df[df["game_id"] == gid]
        if len(rows) != 2:
            bad.append(f"{gid} tiene {len(rows)} filas en la base")
            continue
        got = {(None if pd.isna(r.went_ot) else int(bool(r.went_ot)), None if pd.isna(r.ot_periods) else int(r.ot_periods))
               for r in rows.itertuples()}
        if got != {(went, periods)}:
            bad.append(f"{gid} tiene went_ot/ot_periods {sorted(got, key=str)} y debe ser ({went}, {periods})")
    if bad:
        return Check(False, "prórrogas SIN corregir: " + "; ".join(bad))
    return Check(True, "prórrogas corregidas: " + "; ".join(
        f"{gid} {'sin prórroga' if not went else f'con {periods} prórrogas'}" for gid, (went, periods) in wanted.items()))


def check_new_columns(engine, sport: str) -> Check:
    """Ningún partido se quedó sin las columnas nuevas. NHL: fila con el conteo viejo `attempts` y sin `shot_attempts`,
    `shots_missed` o `shots_blocked`. NBA: partido en el que ningún jugador tiene `position_group`."""
    if sport == "nhl":
        table, cols = f"{sport}_team_game", _columns(engine, f"{sport}_team_game")
        lacking = [c for c in NEW_NHL if c not in cols]
        if lacking:
            return Check(False, f"a {table} le faltan las columnas nuevas: {', '.join(lacking)}")
        if "attempts" not in cols:
            return Check(True, f"{table} no tiene la columna vieja attempts: nada que comparar")
        blank = " OR ".join(f"{c} IS NULL" for c in NEW_NHL)
        df = _frame(engine, f"SELECT game_id FROM {table} WHERE attempts IS NOT NULL AND ({blank})")
        what = "filas con el conteo viejo attempts y sin shot_attempts, shots_missed o shots_blocked"
    else:
        table = f"{sport}_player_game"
        if not _has(engine, table):
            return Check(False, f"la base no tiene la tabla {table}")
        if "position_group" not in _columns(engine, table):
            return Check(False, f"a {table} le falta la columna nueva position_group")
        df = _frame(engine, f"SELECT game_id FROM {table} GROUP BY game_id HAVING COUNT(position_group) = 0")
        what = "partidos en los que ningún jugador tiene position_group"
    if df.empty:
        return Check(True, f"columnas nuevas en todos los partidos: 0 {what}")
    games = sorted(set(int(g) for g in df["game_id"]))
    return Check(False, f"{len(df)} {what}; son {len(games)} partidos que no se volvieron a publicar: {_ids_text(games)}")


def check_kept(engine, sport: str) -> Check:
    """La tabla de valores excluidos existe, y cada valor guardado corresponde a una casilla que quedó en nulo."""
    import pandas as pd

    name = f"{sport}_excluded_value"
    if not _has(engine, name):
        return Check(False, f"no existe la tabla {name} (lo que los controles de calidad excluyen, con su valor original)")
    kept = _frame(engine, f"SELECT * FROM {name}")
    if kept.empty:
        return Check(True, f"tabla de valores excluidos presente ({name}), sin filas")
    lacking = [c for c in ("value", "rule") if c not in kept.columns]
    if lacking:
        return Check(False, f"a {name} le faltan columnas: {', '.join(lacking)}")
    games, bad = sorted(set(int(g) for g in kept["game_id"].dropna())), 0
    for table, key, part in (("player_game", "player_id", kept[kept["player_id"].notna()]),
                             ("team_game", "team_id", kept[kept["player_id"].isna()])):
        if part.empty:
            continue
        rows = _frame(engine, f"SELECT * FROM {sport}_{table} WHERE game_id IN :ids", games)
        rows = rows.dropna(subset=["game_id", key]).drop_duplicates(["game_id", key])
        cells = rows.set_index([rows["game_id"].astype(int), rows[key].astype(int)])
        for r in part.itertuples():
            at = (int(r.game_id), int(getattr(r, key)))
            if at not in cells.index or r.stat not in cells.columns or pd.notna(cells.at[at, r.stat]):
                bad += 1
    if bad:
        return Check(False, f"{name}: {len(kept)} valores guardados, y {bad} de ellos tienen la casilla SIN anular en la base")
    return Check(True, f"tabla de valores excluidos presente ({name}): {len(kept)} valores guardados, cada uno con su casilla en nulo")


def _attempts(engine, sport: str):
    """La columna vieja `attempts` por partido y equipo; None si el deporte no la tiene."""
    if "attempts" not in _columns(engine, f"{sport}_team_game"):
        return None
    df = _frame(engine, f"SELECT game_id, team_id, attempts FROM {sport}_team_game")
    return df.dropna(subset=["game_id", "team_id"]).drop_duplicates(["game_id", "team_id"]).set_index(["game_id", "team_id"])["attempts"]


def check_attempts(engine, sport: str, old) -> Check:
    """Una columna no cambia de significado: `attempts` tiene el mismo número que antes en cada fila que ya estaba (solo
    puede pasar a nulo, cuando la hoja entera del partido quedó excluida)."""
    import pandas as pd

    new = _attempts(engine, sport)
    new = new.reindex(old.index) if new is not None else pd.Series(index=old.index, dtype=float)
    a, b = pd.to_numeric(old, errors="coerce"), pd.to_numeric(new, errors="coerce")
    changed = a.notna() & b.notna() & (a != b)
    to_null = a.notna() & b.isna()
    text = (f"la columna vieja attempts no cambió: {int((a.notna() & b.notna() & (a == b)).sum())} filas con el mismo número, "
            f"{int(changed.sum())} con otro número")
    if to_null.any():
        text += f", {int(to_null.sum())} pasaron a nulo (partidos {_ids_text({g for g, _ in a[to_null].index})})"
    return Check(not changed.any(), text)


def check_rest_kept(engine, sport: str, had) -> Check:
    """Publicar no puede dejar sin dato lo que la base ya sabía: cada fila que tenía días de descanso los sigue teniendo.
    Los pierde cuando se publica entero un Gold rehecho sin ver la base externa (el PC solo tenía sus listados)."""
    now = {(g, t) for g, t in _with_rest(engine, sport)}
    lost = sorted({(int(g), int(t)) for g, t in had} - now)
    text = f"días de descanso: {len(had)} filas los tenían antes y {len(lost)} los perdieron; ahora los tienen {len(now)}"
    if lost:
        text += (f" (partidos {_ids_text({g for g, _ in lost})}). El Gold publicado se rehízo sin ver la base externa: "
                 f"repite python -m tools.sport_rebuild --sport {sport} --gold-only con la base accesible y vuelve a publicar")
    return Check(not lost, text)


# ----------------------------------------------------------------------------- 365Scores de mentira (lee Bronze)

def _read_only(path: Path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


class ReplayClient:
    """Responde como 365Scores con lo que la carpeta de datos tiene guardado (Bronze y el calendario de Silver, solo
    lectura). Ninguna petición sale a la red: lo que no está guardado responde 404."""

    def __init__(self, cfg, folder: Path):
        self.bronze, self.silver = _read_only(Path(folder, "bronze.db")), _read_only(Path(folder, "silver.db"))
        self.periods = {filter_id: period for period, filter_id in cfg.stats_filters.items()}
        self.count = 0

    def _payload(self, game_id, endpoint: str):
        row = self.bronze.execute("SELECT raw_json FROM raw_payload WHERE game_id = ? AND endpoint = ? AND status_code = 200 "
                                  "ORDER BY fetched_at DESC, id DESC LIMIT 1", (int(game_id), endpoint)).fetchone()
        return json.loads(row[0]) if row and row[0] else None

    def _day(self, date: str) -> dict:
        day, month, year = date.split("/")
        games = []
        for (gid,) in self.silver.execute("SELECT game_id FROM game WHERE substr(start_local, 1, 10) = ? ORDER BY game_id",
                                          (f"{year}-{month}-{day}",)).fetchall():
            g = (self._payload(gid, "game") or {}).get("game") or {}
            if g.get("id") is not None:
                games.append({**{k: g.get(k) for k in LIST_KEYS},
                              **{side: {"id": (g.get(side) or {}).get("id")} for side in ("homeCompetitor", "awayCompetitor")}})
        return {"games": games}

    def get_json(self, url: str, params: Optional[dict] = None):
        self.count += 1
        params = dict(params or {})
        if url.endswith("/games/allscores/"):
            return 200, self._day(params["startDate"])
        if url.endswith("/game/stats/"):
            period = self.periods.get(params.get("filterId"))
            data = self._payload(params["games"], f"stats_{period}") if period else None
        elif url.endswith("/game/"):
            data = self._payload(params["gameId"], "game")
        else:                             # la dirección del jugada a jugada viene dentro del partido
            row = self.bronze.execute("SELECT game_id FROM raw_payload WHERE endpoint = 'pbp' AND url = ? AND status_code = 200 "
                                      "LIMIT 1", (url,)).fetchone()
            data = self._payload(row[0], "pbp") if row else None
        return (200, data) if data is not None else (404, None)


# ----------------------------------------------------------------------------- las dos fases del ensayo (otro proceso)

def _phase_runner(sport: str, plan: dict) -> dict:
    """La actualización diaria como la corre GitHub: carpeta de datos vacía, base externa = la copia."""
    import pandas as pd

    from sports import freshness, update_log
    from sports.config import load_sport

    cfg = load_sport(sport)
    client = ReplayClient(cfg, Path(plan["data"], sport))
    now = pd.Timestamp(plan["now"])
    result = freshness.update_recent(cfg, client, now=now)
    update_log.record_update(cfg, result, source="ensayo", now=now)
    return {"result": result, "requests": client.count}


def _phase_publish(sport: str) -> dict:
    """El PC después de traer este código: Silver y Gold rehechos desde Bronze y publicación completa."""
    from sports import remote
    from sports.config import load_sport
    from tools.sport_rebuild import rebuild

    code = rebuild(sport)
    if code != 0:
        raise RuntimeError("la copia de la carpeta de datos no tiene partidos en Bronze" if code == 1 else
                           "Gold se rehízo sin poder leer la base (ver el aviso de arriba): no se publica")
    return {"published": remote.publish(load_sport(sport))}


def _child(args) -> int:
    _safe_logging()
    if os.environ.get("FOOTBALL_TRACKING_LOCAL") != "1" or any(os.environ.get(n) for n in REAL_NAMES) or not args.out:
        say("Fase interna del ensayo: no se lanza a mano.")
        return 2
    try:
        from sports import remote

        remote.set_remote_engine(_engine(_address()))
        sport = args.sport[0]
        out = _phase_runner(sport, json.loads(Path(args.plan).read_text(encoding="utf-8"))) if args.phase == "runner" \
            else _phase_publish(sport)
        Path(args.out).write_text(json.dumps(out), encoding="utf-8")
        return 0
    except Exception as exc:  # noqa: BLE001 - nunca una traza con la conexión
        say(f"Error {type(exc).__name__}: {scrub(exc)[:300]}")
        return 1


def _run_child(phase: str, sport: str, work: Path, data_dir: Path, plan: Optional[Path] = None) -> Optional[dict]:
    """Corre una fase en un proceso aparte, como una máquina distinta: su carpeta de datos es `data_dir`, no ve las
    direcciones de las bases de verdad y su única base externa es la del ensayo."""
    out = work / f"{phase}_{sport}.json"
    env = {k: v for k, v in os.environ.items() if k not in REAL_NAMES}
    env.update(FOOTBALL_TRACKING_LOCAL="1", FOOTBALL_DATA_DIR=str(data_dir), PYTHONIOENCODING="utf-8",
               PYTHONDONTWRITEBYTECODE="1")
    cmd = [sys.executable, "-m", "tools.sport_migration_check", "--phase", phase, "--sport", sport, "--out", str(out)]
    if plan is not None:
        cmd += ["--plan", str(plan)]
    proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace")
    for line in proc.stdout:
        if line.strip():
            say("    " + line.rstrip())
    if proc.wait() != 0 or not out.exists():
        return None
    return json.loads(out.read_text(encoding="utf-8"))


# ----------------------------------------------------------------------------- ensayo y comprobación

def _report(checks: List[Check]) -> None:
    for c in checks:
        say(("  OK     " if c.ok else "  FALLA  ") + c.text)


def _final_checks(engine, sport: str) -> List[Check]:
    return [c for c in (check_overtime(engine, sport), check_new_columns(engine, sport), check_kept(engine, sport)) if c]


def verify(engine, sport: str, saved: Optional[Dict[str, int]], had: Optional[list] = None) -> Tuple[List[Check], Dict[str, int]]:
    """Solo mira. Devuelve las comprobaciones y las filas que hay ahora. `saved` y `had`: lo guardado con --save-counts
    (filas de cada tabla, y qué filas tenían días de descanso)."""
    if not _has(engine, f"{sport}_team_game"):
        return [Check(False, f"la base no tiene la tabla {sport}_team_game")], {}
    now = counts(engine, sport)
    say("  filas: " + _counts_text(sport, now))
    checks = [check_counts(sport, saved, now)] if saved else []
    checks += _final_checks(engine, sport)
    if had is not None:
        checks.append(check_rest_kept(engine, sport, had))
    blank, official = _rest_missing(engine, sport)
    say(f"  DATO   filas de partidos oficiales sin días de descanso: {blank} de {official}")
    return checks, now


def _pc_games(folder: Path) -> set:
    con = _read_only(folder / "gold.db")
    try:
        return {int(r[0]) for r in con.execute("SELECT DISTINCT game_id FROM team_game") if r[0] is not None}
    except sqlite3.Error:
        return set()
    finally:
        con.close()


def _remove_games(engine, sport: str, ids: List[int]) -> None:
    from sqlalchemy import bindparam, text

    with engine.begin() as conn:
        for table in ("team_game", "player_game", "excluded_value"):
            if _has(engine, f"{sport}_{table}"):
                conn.execute(text(f"DELETE FROM {sport}_{table} WHERE game_id IN :ids").bindparams(bindparam("ids", expanding=True)),
                             {"ids": [int(i) for i in ids]})


def rehearse(engine, sport: str, data: Path, work: Path, days: int) -> List[Check]:
    """El ensayo completo de un deporte en la copia. Escribe en la base de `engine`."""
    import pandas as pd

    folder = Path(data, sport)
    if not _has(engine, f"{sport}_team_game"):
        return [Check(False, f"la base no tiene la tabla {sport}_team_game")]
    lacking = [n for n in ("bronze.db", "silver.db", "gold.db") if not (folder / n).exists()]
    if lacking:
        return [Check(False, f"en la carpeta de datos falta {sport}/" + f", {sport}/".join(lacking))]
    before = counts(engine, sport)
    say("  antes: " + _counts_text(sport, before))
    listed = _frame(engine, f"SELECT game_id, start_local FROM {sport}_team_game").dropna()
    listed = listed.assign(day=listed["start_local"].astype(str).str[:10]).drop_duplicates("game_id")
    absent = sorted(set(int(g) for g in listed["game_id"]) - _pc_games(folder))
    if absent:
        return [Check(False, f"la carpeta de datos no tiene {len(absent)} partidos que la base sí tiene ({_ids_text(absent)}). "
                             f"No se tocó nada. Primero hay que bajarlos al PC: python tools/sport_backfill.py --sport {sport} --seasons 1")]
    say(f"  la carpeta de datos tiene los {len(listed)} partidos de la base")
    all_days = sorted(listed["day"].unique())
    if len(all_days) <= days:
        return [Check(False, f"la base tiene partidos de {len(all_days)} días: no alcanza para ensayar la corrida de {days} días")]
    rest_before, old_attempts, had_rest = _rest_missing(engine, sport), _attempts(engine, sport), _with_rest(engine, sport)

    # 1. la corrida programada: la copia vuelve a como estaba antes de los últimos días
    last = all_days[-days:]
    ids = sorted(int(g) for g in listed.loc[listed["day"].isin(last), "game_id"])
    now = (pd.Timestamp(last[-1]) + pd.Timedelta(days=1, hours=10)).tz_localize("UTC")
    say(f"  ENSAYO 1 de 2, actualización diaria: se quitan de la copia los {len(ids)} partidos de {' y '.join(last)} "
        f"y corre como en GitHub (carpeta vacía, {now.strftime('%Y-%m-%d %H:%M')} UTC)")
    _remove_games(engine, sport, ids)
    plan = work / f"plan_{sport}.json"
    plan.write_text(json.dumps({"data": str(Path(data).resolve()), "now": now.isoformat()}), encoding="utf-8")
    ran = _run_child("runner", sport, work, work / "runner", plan)
    checks: List[Check] = []
    if ran is None:
        checks.append(Check(False, "la actualización diaria falló en la copia (ver las líneas de arriba)"))
    else:
        r = ran["result"]
        say(f"    {r.get('days')} días listados, faltaban {r.get('missing')}, bajados {r.get('downloaded')}, sin datos completos "
            f"{r.get('failed')}, publicada: {'sí' if r.get('published') else 'NO'}; {ran.get('requests')} respuestas, todas de Bronze"
            + (f"; detenida: {r['stopped']}" if r.get("stopped") else ""))
        rows = _frame(engine, f"SELECT game_id, team_id, start_utc, {_rest_column(engine, sport)} FROM {sport}_team_game")
        mine = rows[rows["game_id"].isin(ids)]
        per_game = mine.groupby("game_id").size()
        lost = [g for g in ids if per_game.get(g, 0) != 2]
        checks.append(Check(not lost, f"la actualización diaria volvió a traer los {len(ids)} partidos quitados"
                            + (f"; NO volvieron {len(lost)}: {_ids_text(lost)}" if lost else "")))
        start = pd.to_datetime(rows["start_utc"], errors="coerce")
        first = start.groupby(rows["team_id"]).min()
        blank = mine[mine["rest_days"].isna()]
        unexplained = blank[pd.to_datetime(blank["start_utc"], errors="coerce") > blank["team_id"].map(first)]
        checks.append(Check(unexplained.empty and not mine.empty,
                            f"las filas que publicó traen días de descanso: {len(mine) - len(blank)} de {len(mine)}"
                            + (f"; SIN descanso teniendo partido anterior en la base: partidos {_ids_text(set(unexplained['game_id']))}"
                               if len(unexplained) else "")))
        checks.append(Check(_has(engine, f"{sport}_excluded_value"),
                            f"la actualización diaria dejó creada la tabla {sport}_excluded_value"))

    # 2. el PC: copia de la carpeta de datos, Silver y Gold rehechos con este código, publicación completa
    say("  ENSAYO 2 de 2, publicación completa: copia de la carpeta de datos, Silver y Gold rehechos con este código")
    (work / "pc" / sport).mkdir(parents=True, exist_ok=True)
    for name in ("bronze.db", "silver.db", "gold.db"):
        shutil.copyfile(folder / name, work / "pc" / sport / name)
    pub = _run_child("publish", sport, work, work / "pc")
    if pub is None:
        checks.append(Check(False, "la publicación completa falló en la copia (ver las líneas de arriba)"))
    else:
        say("    subido: " + ", ".join(f"{t} {n}" for t, n in pub["published"].items()))

    # 3. cómo quedó la copia
    after = counts(engine, sport)
    checks.append(check_counts(sport, before, after))
    checks += _final_checks(engine, sport)
    if pub is not None and "excluded_value" in pub["published"]:
        same = after.get("excluded_value") == pub["published"]["excluded_value"]
        checks.append(Check(same, f"los valores excluidos de la base son los de la carpeta de datos: {after.get('excluded_value')} "
                                  f"en la base, {pub['published']['excluded_value']} subidos"))
    if old_attempts is not None:
        checks.append(check_attempts(engine, sport, old_attempts))
    checks.append(check_rest_kept(engine, sport, had_rest))
    blank, official = _rest_missing(engine, sport)
    say(f"  DATO   filas de partidos oficiales sin días de descanso: antes {rest_before[0]} de {rest_before[1]}, "
        f"después {blank} de {official}")
    return checks


def _run(args, url: str) -> int:
    engine = _engine(url)
    work: Optional[Path] = None
    try:
        if args.rehearse:
            known = configured_addresses(Path(args.real_root) if args.real_root else ROOT)
            if any(same_database(url, real) for real in known):
                say(f"NO se ensaya: {ENV_NAME} apunta a la base de verdad de este proyecto. El ensayo quita partidos y los "
                    "vuelve a subir: solo se corre sobre una copia desechable.")
                return 2
            if not known and not args.no_real_check:
                say("NO se ensaya: no encuentro la dirección de la base de verdad (ni en las variables de entorno ni en "
                    ".env.local, .env o .streamlit/secrets.toml de la carpeta del proyecto), así que no puedo comprobar que "
                    "esta sea una copia. Si la herramienta corre en otra carpeta que el proyecto (un worktree de la rama), "
                    "indica la del proyecto con --real-root <carpeta>. Si en este equipo no hay ninguna base de verdad "
                    "configurada, añade --no-real-check.")
                return 2
            if not args.data or not Path(args.data).is_dir():
                say("Para ensayar hace falta --data con la carpeta de datos del PC (la que tiene nba/ y nhl/).")
                return 2
            if args.work:
                Path(args.work).mkdir(parents=True, exist_ok=True)
            work = Path(tempfile.mkdtemp(prefix="ensayo_", dir=args.work or None))
        saved = json.loads(Path(args.counts).read_text(encoding="utf-8")) if args.counts else {}
        now_counts: Dict[str, dict] = {REST_KEY: {}}
        failed = 0
        for sport in args.sport:
            say(f"== {sport.upper()} ==")
            if args.rehearse:
                checks = rehearse(engine, sport, Path(args.data), work, args.days)
            else:
                checks, now_counts[sport] = verify(engine, sport, saved.get(sport), saved.get(REST_KEY, {}).get(sport))
                if args.save_counts and now_counts[sport]:
                    now_counts[REST_KEY][sport] = _with_rest(engine, sport)
            _report(checks)
            bad = sum(1 for c in checks if not c.ok)
            failed += bad
            say(f"  RESULTADO {sport.upper()}: " + (f"{len(checks)} comprobaciones, todas bien" if not bad
                                                    else f"FALLAN {bad} de {len(checks)} comprobaciones"))
        if args.save_counts and not args.rehearse:
            Path(args.save_counts).write_text(json.dumps(now_counts), encoding="utf-8")
            say("Filas de ahora (y cuáles tienen días de descanso) guardadas en el archivo de --save-counts.")
        return 1 if failed else 0
    finally:
        engine.dispose()
        if work is not None and not args.keep:
            shutil.rmtree(work, ignore_errors=True)


def main(argv=None) -> int:
    from sports.config import SPORTS

    ap = argparse.ArgumentParser(description="Comprueba la base externa de NBA/NHL o ensaya la migración en una copia. "
                                             f"La dirección va en la variable de entorno {ENV_NAME}.")
    ap.add_argument("--sport", nargs="+", choices=SPORTS, default=list(SPORTS))
    ap.add_argument("--rehearse", action="store_true", help="ENSAYO: quita partidos, corre la actualización diaria y "
                                                            "publica todo. Escribe en la base: solo en una copia desechable")
    ap.add_argument("--data", help="carpeta de datos del PC (con nba/ y nhl/); el ensayo la copia, no la modifica")
    ap.add_argument("--days", type=int, choices=range(1, 6), default=2, help="días que repite la actualización diaria del ensayo")
    ap.add_argument("--work", help="dónde poner los archivos temporales del ensayo (por defecto, la carpeta temporal del sistema)")
    ap.add_argument("--keep", action="store_true", help="no borrar los archivos temporales al terminar")
    ap.add_argument("--real-root", help="carpeta del proyecto donde están .env.local, .env o .streamlit/secrets.toml con la "
                                        "base de verdad (por defecto, la de esta herramienta); solo se usa para negarse a ensayar sobre ella")
    ap.add_argument("--no-real-check", action="store_true", help="ensayar aunque no se encuentre ninguna base de verdad "
                                                                 "configurada con la que comparar (equipo sin base de verdad)")
    ap.add_argument("--counts", help="sin --rehearse: archivo de --save-counts; exige que ninguna tabla tenga menos filas que "
                                     "entonces y que ninguna fila haya perdido sus días de descanso")
    ap.add_argument("--save-counts", help="sin --rehearse: guarda en este archivo cuántas filas tiene cada tabla ahora y "
                                          "cuáles tienen días de descanso")
    ap.add_argument("--phase", choices=("runner", "publish"), help=argparse.SUPPRESS)
    ap.add_argument("--plan", help=argparse.SUPPRESS)
    ap.add_argument("--out", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if not _address():
        say(f"Falta la variable de entorno {ENV_NAME} con la dirección de la base que se va a comprobar.")
        return 2
    if args.phase:
        return _child(args)
    restore = _safe_logging()
    try:
        return _run(args, _address())
    except Exception as exc:  # noqa: BLE001 - nunca una traza con la conexión
        say(f"Error {type(exc).__name__}: {scrub(exc)[:300]}")
        return 1
    finally:
        restore()


if __name__ == "__main__":
    sys.exit(main())
