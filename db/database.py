# db/database.py
import os
import threading
import time
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, scoped_session, declarative_base

# 1. Rutas absolutas para que funcione desde cualquier directorio o Web App.
#    FOOTBALL_DATA_DIR permite apuntar a otro directorio (pruebas, despliegues).
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("FOOTBALL_DATA_DIR") or os.path.join(BASE_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

# 2. URLs de las tres bases de datos (SQLite locales)
bronze_path = os.path.join(DATA_DIR, "01_bronze.db").replace('\\', '/')
silver_path = os.path.join(DATA_DIR, "02_silver.db").replace('\\', '/')
gold_path   = os.path.join(DATA_DIR, "03_gold.db").replace('\\', '/')

BRONZE_DB_URL = f"sqlite:///{bronze_path}"
SILVER_DB_URL = f"sqlite:///{silver_path}"
GOLD_DB_URL   = f"sqlite:///{gold_path}"

# 3. Creación de los Engines
engine_bronze = create_engine(BRONZE_DB_URL, echo=False)
engine_silver = create_engine(SILVER_DB_URL, echo=False)
engine_gold   = create_engine(GOLD_DB_URL, echo=False)

# Un turno para escribir en Gold: quien reescribe tablas enteras (medias móviles, árbitros) borraría los partidos que otro
# hilo agregue entre su lectura y su escritura.
GOLD_WRITE = threading.RLock()

# 3b. Registro de predicciones y cuotas guardadas (prediction_log, odds_snapshot).
#     En Streamlit Community Cloud el disco se borra en cada reinicio: si hay una base Postgres externa (Neon) en
#     DATABASE_URL (variable de entorno, `.env` local o secreto de Streamlit), esas dos tablas viven allí. Sin ella,
#     o con FOOTBALL_TRACKING_LOCAL=1 (pruebas), se quedan en Gold como antes.
def _read_env_file(name: str):
    """Valor de `name` en `.env.local` (lo escribe `neon init`) o `.env` del proyecto; None si no está."""
    for fname in (".env.local", ".env"):
        path = os.path.join(BASE_DIR, fname)
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    key, sep, value = line.strip().partition("=")
                    if sep and key.strip().removeprefix("export ").strip() == name:
                        return value.strip().strip('"').strip("'")
        except OSError:
            continue
    return None


def _streamlit_secret(name: str):
    try:
        import streamlit as st

        return st.secrets.get(name)
    except Exception:  # noqa: BLE001 - sin archivo de secretos o fuera de Streamlit
        return None


def _tracking_url(name: str = "DATABASE_URL"):
    if os.environ.get("FOOTBALL_TRACKING_LOCAL") == "1":
        return None
    url = os.environ.get(name) or _read_env_file(name) or _streamlit_secret(name)
    url = (url or "").strip()
    if not url:
        return None
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


TRACKING_DB_URL = _tracking_url()                       # conexión pooled (PgBouncer): tráfico normal de la app
TRACKING_DB_URL_DIRECT = _tracking_url("DATABASE_URL_UNPOOLED")  # directa: crear tablas (opcional)
TRACKING_IS_EXTERNAL = TRACKING_DB_URL is not None
# pool_pre_ping: Neon suspende la base cuando no se usa y cierra las conexiones abiertas.
# prepare_threshold=None: sin sentencias preparadas del lado del servidor, que el pooler en modo transacción no garantiza.
_PG_ARGS = {"prepare_threshold": None}
engine_tracking = (create_engine(TRACKING_DB_URL, echo=False, pool_pre_ping=True, pool_recycle=300, connect_args=_PG_ARGS)
                   if TRACKING_IS_EXTERNAL else engine_gold)


def tracking_schema_engine():
    """Motor para crear las tablas del registro: la conexión directa si está configurada, si no la pooled."""
    if TRACKING_IS_EXTERNAL and TRACKING_DB_URL_DIRECT:
        return create_engine(TRACKING_DB_URL_DIRECT, echo=False, pool_pre_ping=True, connect_args=_PG_ARGS)
    return engine_tracking


# Motivo por el que la base externa configurada no se está usando. Mientras exista, el historial es DESCONOCIDO (no
# «vacío»): la app abre con Gold local para mostrar datos, pero no se exporta (`analysis.sample_guard`).
TRACKING_ERROR = None
RETRY_S = 120.0
_external_engine = engine_tracking if TRACKING_IS_EXTERNAL else None
_failed_at = 0.0


def tracking_reason(exc, name: str = "la base del historial") -> str:
    """Causa en palabras, sin nada de la conexión (el error original trae servidor y usuario)."""
    text = str(exc).lower()
    if "quota" in text or "53000" in text:
        return f"{name} agotó el límite mensual de su plan"
    return f"{name} no responde"


def use_local_tracking(reason: str = "la base del historial no responde") -> None:
    """La app abre con el registro en Gold porque la base externa falló; queda anotado y se reintenta."""
    global engine_tracking, TRACKING_IS_EXTERNAL, TRACKING_ERROR, _failed_at
    engine_tracking, TRACKING_IS_EXTERNAL = engine_gold, False
    TRACKING_ERROR, _failed_at = reason, time.monotonic()


def retry_external_tracking() -> None:
    """Pasados `RETRY_S` segundos del fallo, vuelve a intentar la base externa."""
    global engine_tracking, TRACKING_IS_EXTERNAL, TRACKING_ERROR
    if TRACKING_ERROR and _external_engine is not None and time.monotonic() - _failed_at >= RETRY_S:
        engine_tracking, TRACKING_IS_EXTERNAL, TRACKING_ERROR = _external_engine, True, None


# 4. Creación de las Sesiones
SessionBronze = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine_bronze))
SessionSilver = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine_silver))
SessionGold   = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine_gold))

# 5. Bases Declarativas independientes para evitar colisiones de tablas
BaseBronze = declarative_base()
BaseSilver = declarative_base()
BaseGold   = declarative_base()

def init_db():
    """Inicializa las tablas en todas las capas y agrega columnas faltantes."""
    from db.migrations import ensure_schema

    ensure_schema()