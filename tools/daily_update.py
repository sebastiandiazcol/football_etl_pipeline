# tools/daily_update.py
"""Actualización ligera diaria de NBA y NHL (GitHub Actions o a mano): lo mismo que el botón «Actualizar datos».

Desde el último partido guardado en la base hasta hoy, lista cada día de la competición y baja solo los partidos
terminados que falten; los sube a la base externa (DATABASE_URL) y anota la hora en `sport_update_log` para que la
app la muestre. Misma pausa entre peticiones que la app; se detiene ante 403/429.

Los registros de GitHub Actions son públicos: nada de lo que imprime este script lleva la conexión. Todo texto pasa
por `safe_text` (quita la URL, el usuario, la clave, el servidor y direcciones IP) y los errores se muestran sin
traza. Uso: python -m tools.daily_update [nba nhl]
"""
from __future__ import annotations

import logging
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SPORTS = ("nba", "nhl")
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.I)
_HOST = re.compile(r"\b[\w.-]+\.(?:neon\.tech|neon\.build|amazonaws\.com|azure\.com)\b", re.I)
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_USER = re.compile(r"(for user|user=|role)\s*\"?[^\s\"]+\"?", re.I)


def _secret_parts() -> list:
    parts = []
    for name in ("DATABASE_URL", "DATABASE_URL_UNPOOLED", "FOOTBALL_STORE_URL"):
        url = (os.environ.get(name) or "").strip()
        if not url:
            continue
        parts.append(url)
        try:
            u = urlsplit(url)
            parts += [p for p in (u.password, u.username, u.hostname, u.path.strip("/")) if p and len(p) >= 3]
        except ValueError:
            pass
    return sorted(set(parts), key=len, reverse=True)


def safe_text(msg) -> str:
    """El texto sin nada de la conexión a la base."""
    out = str(msg)
    for part in _secret_parts():
        out = out.replace(part, "***")
    out = _URL.sub("***", out)
    out = _HOST.sub("***", out)
    out = _IP.sub("***", out)
    return _USER.sub(lambda m: m.group(1) + " ***", out)


class _SafeHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        msg = safe_text(record.getMessage())
        if record.exc_info and record.exc_info[0] is not None:
            msg += f" ({record.exc_info[0].__name__})"
        print(f"[{record.levelname}] {record.name}: {msg}", flush=True)


def _setup_logging() -> None:
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    root.addHandler(_SafeHandler())
    root.setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy").setLevel(logging.ERROR)


def run(sports=SPORTS) -> int:
    from db import database
    from sports import config as sport_config, freshness, update_log
    from sports.config import load_sport
    from sports.http import ApiClient, StopRun

    if not database.TRACKING_IS_EXTERNAL:
        print("Sin DATABASE_URL: no hay base externa donde guardar. Nada que hacer.")
        return 1
    code = 0
    for key in sports:
        cfg = load_sport(key)
        client = ApiClient(cfg.ui_pause_s, cfg.max_requests)
        try:
            res = freshness.update_recent(cfg, client)
        except StopRun as exc:
            res = {"days": None, "missing": None, "downloaded": None, "failed": None, "stopped": safe_text(exc)}
            code = 1
        except Exception as exc:  # noqa: BLE001 - un deporte que falla no frena al otro; sin traza en el registro
            print(f"{key.upper()}: error {type(exc).__name__}: {safe_text(exc)[:300]}")
            code = 1
            continue
        try:
            update_log.record_update(cfg, res, source="diaria")
        except Exception as exc:  # noqa: BLE001
            print(f"{key.upper()}: no se pudo anotar la hora ({type(exc).__name__})")
            code = 1
        print(f"{key.upper()}: {res.get('days')} días revisados, faltaban {res.get('missing')}, "
              f"bajados {res.get('downloaded')}, sin datos completos {res.get('failed')}, "
              f"peticiones {client.count}" + (f", detenida: {safe_text(res['stopped'])}" if res.get("stopped") else ""))
        if key == "nhl" and sport_config.stores(cfg, "league_reference"):      # lo que el motor de patinadores toma de toda la liga
            from sports.hockey import league_store

            ok, said = league_store.daily(cfg)
            print(f"NHL: referencia de la liga {safe_text(said)}")
            code = code if ok else 1
    return code


def main(argv=None) -> int:
    _setup_logging()
    sports = tuple(a.lower() for a in (argv if argv is not None else sys.argv[1:])) or SPORTS
    try:
        return run(sports)
    except Exception as exc:  # noqa: BLE001 - nunca una traza con la conexión en un registro público
        print(f"Error {type(exc).__name__}: {safe_text(exc)[:300]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
