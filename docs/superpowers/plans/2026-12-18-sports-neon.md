# NBA/NHL Gold en Neon — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que los datos de NBA/NHL que la app muestra sobrevivan a los reinicios de Streamlit Cloud, guardando en Neon solo Gold (`team_game`, `player_game`), los equipos y el historial de bajas.

**Architecture:** Bronze y Silver siguen en SQLite local por deporte (detalle completo, reconstruible). Tras cada ingesta, `sports/remote.py` publica en la base externa del registro (Neon, `db.database.engine_tracking` cuando `TRACKING_IS_EXTERNAL`) las filas de Gold de los partidos tocados, sin borrar lo demás (borrar por `game_id` + insertar, en una transacción). La app lee de Neon si está configurado; si no, del Gold local. La ingesta no vuelve a pedir partidos que ya estén en Neon.

**Tech Stack:** SQLAlchemy, pandas `to_sql`, Postgres (Neon) / SQLite en pruebas.

**Spec:** decisión del usuario del 2026-12-18 (conversación): "ok en Neon" + "Neon solo con Gold, calendario y bajas; descarga de la temporada actual; modelo simple con backtest". Medido: Neon 16,6 MB usados; Silver de 2 temporadas ≈ 600 MB (no cabe en 0,5 GB); Gold ≈ 10–30 MB.

## Global Constraints

- Fútbol no cambia; sus pruebas siguen pasando.
- Nunca imprimir `DATABASE_URL` / `DATABASE_URL_UNPOOLED`.
- Las pruebas nunca escriben en Neon (`FOOTBALL_TRACKING_LOCAL=1`); usan una SQLite como base remota.
- Tablas remotas con prefijo del deporte: `nba_team_game`, `nba_player_game`, `nba_team`, `nba_availability` (igual `nhl_*`).
- Un fallo de Neon no pierde datos locales ni rompe la descarga: se informa y se puede volver a publicar.
- Dato faltante = NULL.

## Review Focus

1. Volver a publicar los mismos partidos no duplica filas.
2. Gold gana una columna nueva: la tabla remota la agrega sin perder filas.
3. Bajas: publicar desde una sesión nueva (Cloud reiniciado) no borra el historial ya guardado ni lo duplica.
4. Cloud reiniciado (Gold local vacío): la vista del partido sigue mostrando los últimos partidos desde Neon y la descarga no repite partidos ya publicados.
5. Neon caído durante la publicación: la ingesta termina, informa `published=False`, Gold local intacto.

---

### Task 1: `sports/remote.py` — publicar y leer

**Files:** Create `sports/remote.py`; Test `tests/test_sports_remote.py`; Modify `tests/conftest.py` (fixture `remote_db`).

**Interfaces — Produces:**
- `remote_engine() -> Optional[Engine]`; `set_remote_engine(engine | None)` (pruebas).
- `remote_table(cfg, name) -> str` → `f"{cfg.key}_{name}"`.
- `publish(cfg, game_ids: Optional[Iterable[int]] = None) -> Dict[str, int]` (None = todo el Gold local).
- `remote_game_ids(cfg) -> Set[int]` (partidos con sus 2 filas en `team_game`).
- `read_team_games(cfg, team_id) -> DataFrame` y `team_names(cfg) -> Series` (remoto si hay, si no local).

- [ ] Tests (RED): `test_publish_copies_gold_without_duplicates`, `test_publish_adds_new_columns`, `test_availability_history_is_appended_once`, `test_read_team_games_prefers_remote`.
- [ ] Implement; GREEN; commit `feat(sports): publish NBA/NHL Gold to the external database`.

### Task 2: ingesta, app y CLI

**Files:** Modify `sports/extract.py` (`run_ingest` salta lo que ya está en remoto y publica al final; `IngestReport.published`), `sports/service.py` (`team_recent` usa `read_team_games`/`team_names`), `ui/page_sport.py` (aviso si no se pudo publicar); Create `tools/sport_publish.py` (`--sport`, publica todo el Gold local); Test `tests/test_sports_remote.py`.

- [ ] Tests (RED): `test_ingest_skips_games_already_remote_and_publishes_new`, `test_ingest_survives_remote_failure`, `test_team_recent_after_cloud_restart`.
- [ ] Implement; GREEN; suite completa; commit `feat(sports): ingest skips and publishes to the external database; publish CLI`.

### Task 3: datos reales

- [ ] Cuando termine la descarga de la temporada actual: `tools/sport_publish.py --sport nba` y `--sport nhl` contra Neon; contar filas remotas = locales; tamaño de Neon antes/después.
- [ ] README: sección Neon. Commit.
- [ ] Pedir permiso para desplegar.
