# Overhaul analítico: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convertir la app Streamlit de apuestas en un analizador honesto: atípicos marcados, contexto de equipos, probabilidades con intervalo y nivel de confianza, nombres en todo, y dossier exportable para una IA.

**Architecture:** Se conserva el ETL Medallion (Bronze → Silver → Gold en SQLite). Gold gana tablas y columnas aditivas con migración automática y reprocesamiento desde Bronze. Una capa `analysis/` pura (DataFrames entran, dicts/DataFrames salen, sin Streamlit) calcula pesos, modelos, intervalos y dossier; `analysis/pipeline.py` la orquesta en un `AnalysisResult`. `ui/` dibuja con Plotly a partir de ese resultado y `app.py` queda como orquestador delgado.

**Tech Stack:** Python 3.12, Streamlit ≥ 1.49, pandas ≥ 2.2 (compatible con 3.x), numpy, scipy.stats, plotly, SQLAlchemy 2, SQLite, pytest, uv.

**Spec:** `docs/superpowers/specs/2026-12-05-analytics-overhaul-design.md`

## Global Constraints

- Interfaz y textos del dossier en español; identificadores de código en inglés.
- Ningún ID numérico (`team_id`, `player_id`, `match_id`, `date_key`) visible en pantalla ni en tablas del dossier Markdown. En JSON solo dentro de `_ids`.
- Nunca mostrar valores por defecto inventados: si falta dato, texto "Sin datos suficientes" o "muestra insuficiente".
- Probabilidades internas en [0, 1] como `float`; se formatean a porcentaje con 1 decimal solo en UI y dossier. Lambdas con 2 decimales.
- Paleta fija: local `#2563EB`, visitante `#EA580C`, atípico `#DC2626` hueco, neutro `#94A3B8`.
- Streamlit: usar `width="stretch"`, nunca `use_container_width`. Selección de filas con `event.selection.rows`.
- pandas 3 compatible: nada de asignación encadenada (`df[a][mask] = v`); usar `df.loc[mask, a] = v`. No usar `include_groups` en `groupby.apply`. No asumir dtype `object` para texto.
- `analysis/` no importa `streamlit`. Caching de red se hace en `app.py` con `st.cache_data`.
- Toda llamada HTTP con `timeout` explícito y `try/except requests.RequestException`.
- SQL con parámetros (`sqlalchemy.text` + bind), nunca f-strings con valores.
- Sin matplotlib ni mplsoccer en la app. Solo Plotly.
- Pesos de fila: `w_ctx` (contexto) × `w_out` (atípico) = `w`; `w_counts` = `w` × 0 si `stats_missing`.
- Prioridades de xG: stats de equipo → suma del shotmap → NULL. Columna `xg_source` ∈ {"stats", "shotmap", NULL}.
- Goles de 1T: `gameTime <= 45` (el descuento viene aparte en `addedTime`). Si no se pueden conocer, NULL, nunca 0.
- Commits: mensaje en inglés estilo `feat:`/`fix:`/`test:`/`refactor:`/`docs:`, y cada commit termina con la línea `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.
- Comandos de prueba se ejecutan con el entorno de uv: `uv run --python 3.12 pytest ...` desde la raíz del repo (`extracted/football_etl_pipeline-main`).
- Nada se guarda en memoria del asistente.

## Review Focus

1. **Analizar un partido ya jugado**: la muestra de ambos equipos incluiría ese mismo partido (fuga de datos). Esperado: `load_team_sample(..., exclude_match_id=<id del partido elegido>)` lo excluye. Test en Tarea 6.
2. **Equipo sin partidos finalizados en la API** (equipo nuevo o sin cobertura): esperado mensaje "Sin partidos disponibles para <nombre>" y la app sigue viva. Test en Tarea 16 (`InsufficientDataError`) y manejo en Tarea 21.
3. **Goles de 1T falsos**: hoy, si la API no trae eventos, el ETL escribe 0-0 al descanso aunque hubo goles, y el modelo 1T aprende "nunca hay goles en el 1T". Esperado: `goals_ht_*` NULL y `ht_available = 0` cuando los eventos de gol no cuadran con el marcador y no hay stats de "Goles" de 1T. Test en Tarea 4.
4. **Fuerza del rival calculada desde la perspectiva equivocada**: en `games/results` el rival puede ser local o visitante en cada fila; esperado: `summarize_strength` usa `team_id` para decidir qué marcador es "a favor". Test en Tarea 9 con el partido 4750685 donde el equipo 131 fue visitante.
5. **Nombres con acentos o barras en nombres de archivo** ("Alavés", "Atlético/Madrid"): esperado `sanitize_filename` produce solo `[A-Za-z0-9_-]`. Test en Tarea 17.

---

## Estructura de archivos

| Archivo | Responsabilidad |
|---|---|
| `db/database.py` (modificar) | `DATA_DIR` desde `FOOTBALL_DATA_DIR` si existe; `init_db()` llama a `ensure_schema()` |
| `db/migrations.py` (crear) | `SCHEMA_VERSION`, `ensure_schema()`, `get_meta()/set_meta()`, `ALTER TABLE ADD COLUMN` |
| `db/models/silver_models.py` (modificar) | columnas nuevas en `MatchLineupSilver` |
| `db/models/gold_models.py` (modificar) | `FactShot`, `FactEvent`, `DimTeamStrength`, `MetaInfo`; columnas nuevas |
| `transform/bronze_to_silver.py` (modificar) | stats y posición de jugador en lineups |
| `transform/silver_to_gold.py` (modificar) | STAT_MAP ampliado, xG con fuente, banderas por período, rojas, HT NULL, `fact_shot`, `fact_event`, tarjetas/asistencias/rating de jugador |
| `transform/reprocess.py` (crear) | `reprocess_all_from_bronze(progress_cb)` |
| `main.py` (modificar) | `process_team_matches(..., skip_match_ids, games)`; usa `strength.fetch_team_results` |
| `analysis/probabilities.py` (recortar) | solo `poisson_pmf`, `calculate_fair_odd`, `dixon_coles_tau` |
| `analysis/loaders.py` (crear) | lectura de Gold con nombres: muestra últimos N, jugadores, tiros, eventos, árbitro |
| `analysis/context.py` (crear) | tier, nombre corto de competición, recencia, sede, descanso, `w_ctx` |
| `analysis/robust.py` (crear) | flags de partido, z robusto, `w_out`, pesos por métrica |
| `analysis/strength.py` (crear) | fetch de resultados, resumen de fuerza, caché, ajuste por rival |
| `analysis/models.py` (crear) | lambdas, Dixon-Coles, mercados desde matriz, HT/FT conjunto, conteos NB |
| `analysis/confidence.py` (crear) | `compute_all_markets`, bootstrap, tiers, ranking |
| `analysis/parlays.py` (crear) | máscaras de patas, probabilidad conjunta, presets |
| `analysis/players.py` (crear) | tasas por 90, minutos esperados, props, disponibilidad |
| `analysis/match_info.py` (crear) | árbitro, bajas, dudas, alineación probable del partido a analizar |
| `analysis/pipeline.py` (crear) | `AnalysisSettings`, `AnalysisResult`, `run_analysis` |
| `analysis/dossier.py` (crear) | Markdown, JSON, ZIP, nombres de archivo |
| `ui/theme.py`, `ui/components.py` (crear) | paleta, layout Plotly, tiles, badges, formato |
| `ui/charts.py` (crear) | constructores puros de figuras Plotly |
| `ui/page_*.py` (crear) | `render_<page>(result)` |
| `app.py` (reescribir) | auth, cartelera, validación, barra lateral, carga, tabs |
| `tests/` | pytest; fixtures reales en `tests/fixtures/` (ya presentes) |

Fixtures ya presentes en `tests/fixtures/`: `game_4750685_general.json` (Real Sociedad 0-4 Real Madrid, LaLiga, 2026-12-02; con eventos, tiros y lineups), `game_4750685_stats_ft.json`, `game_4750685_stats_ht.json`, `game_4750685_stats_2h.json`, `game_4788258_general_friendly.json` (amistoso sin stats), `game_4732607_scheduled.json` (Genoa vs Torino programado con árbitro y bajas), `results_team_131.json` (26 resultados de Real Madrid).

Valores de referencia del partido 4750685 (para aserciones): local Real Sociedad `team_id` 154, visitante Real Madrid `team_id` 131, marcador 0-4, todos los goles después del minuto 45. Stats FT: Total Remates 8 / 16; Remates a Puerta 3 / 9; Remates bloqueados 4 / 2; Saques de Esquina 4 / 12; Faltas 10 / 9; Tarjetas Amarillas 3 / 1; Goles esperados 0.25 / 1.61; Posesión 44% / 56%. Eventos: 18 (4 goles, 4 amarillas, 10 cambios); amarilla de Héctor Fort (`player_id` 70994144, equipo 154) minuto 36. Tiros: 24 (8 locales, 16 visitantes; goles 4; "Gol"+"Atajado" = 15). Rüdiger (`player_id` 334865): Defensor, `yardFormation.line` 2, Goles 1, Remates a Puerta 1, xG 0.23, rating 7.8, Minutes "90'". Vinicius (3235657): Total Remates 4, Remates bloqueados 1. Arda Güler (61736514): Asistencias 2, rating 9.9, Minutes "79'". Árbitro "José Sánchez". Competición "España, LaLiga".

---

### Task 1: Entorno, git, fixtures y override de directorio de datos

**Files:**
- Modify: `db/database.py`
- Create: `requirements-dev.txt`, `tests/conftest.py`, `tests/test_env.py`, `.gitignore` (añadir `.venv/`, `tests/_tmp/`)

**Interfaces:**
- Produces: variable de entorno `FOOTBALL_DATA_DIR` respetada por `db/database.py`; fixture pytest `fresh_dbs` que deja Bronze/Silver/Gold vacías; fixture `fixture_json(name: str) -> dict`.

- [ ] **Step 1: Inicializar git y entorno**

```bash
cd extracted/football_etl_pipeline-main
git init -b main
uv venv --python 3.12 .venv
printf 'pytest>=8.0\n' > requirements-dev.txt
uv pip install --python .venv -r requirements.txt -r requirements-dev.txt
```

- [ ] **Step 2: Escribir test de entorno**

```python
# tests/test_env.py
import os
from sqlalchemy import inspect

def test_data_dir_override(fresh_dbs):
    from db import database
    assert database.DATA_DIR == os.environ["FOOTBALL_DATA_DIR"]

def test_init_db_creates_gold_tables(fresh_dbs):
    from db import database
    names = set(inspect(database.engine_gold).get_table_names())
    assert {"fact_team_match", "fact_player_match", "dim_team"} <= names
```

`tests/conftest.py`: al importarse, crea `tests/_tmp/<uuid>` y asigna `os.environ["FOOTBALL_DATA_DIR"]` antes de cualquier import de `db`. Fixture `fresh_dbs` (scope function): importa `db.database`, llama `init_db()`, luego `BaseX.metadata.drop_all` + `create_all` en los tres engines. Fixture `fixture_json(name)` lee `tests/fixtures/<name>` con `encoding="utf-8"`.

- [ ] **Step 3: Correr y ver fallar**

Run: `uv run --python 3.12 pytest tests/test_env.py -v`
Expected: FAIL en `test_data_dir_override` (`DATA_DIR` ignora la variable).

- [ ] **Step 4: Implementar override en `db/database.py`**

`DATA_DIR = os.environ.get("FOOTBALL_DATA_DIR") or os.path.join(BASE_DIR, "data")`. Resto igual.

- [ ] **Step 5: Correr y ver pasar**

Run: `uv run --python 3.12 pytest tests/test_env.py -v`
Expected: 2 passed.

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "chore: test environment, data dir override, real API fixtures"
```

---

### Task 2: Modelos nuevos y migración aditiva

**Files:**
- Create: `db/migrations.py`
- Modify: `db/models/gold_models.py`, `db/models/silver_models.py`, `db/database.py` (`init_db` llama `ensure_schema`)
- Test: `tests/test_migrations.py`

**Interfaces:**
- Produces: `SCHEMA_VERSION: int = 2`; `ensure_schema() -> list[str]` (devuelve columnas añadidas como `"tabla.columna"`); `get_meta(key: str) -> str | None`; `set_meta(key: str, value: str) -> None`.
- Modelos nuevos Gold: `FactShot(match_id, date_key, team_id, opponent_id, player_id, minute: Float, xg, xgot, body_part: String, outcome_name: String, is_goal: Integer, is_on_target: Integer, position_x, position_y)`; `FactEvent(match_id, date_key, team_id, minute, event_type_name, event_sub_type, primary_player_id, secondary_player_id, is_goal, is_yellow, is_red, is_sub)`; `DimTeamStrength(team_id PK, team_name, matches_n, ppg, gf_pg, ga_pg, gd_pg, fetched_at: DateTime, source)`; `MetaInfo(key PK, value)`.
- Columnas nuevas `FactTeamMatch`: `first_red_for_minute Float`, `first_red_against_minute Float`, `stats_missing Integer`, `stats_missing_ht Integer`, `stats_missing_2h Integer`, `ht_available Integer`, `xg_source String`, `total_shots_source String`, y para `{'', '_ht', '_2h'}` × `{for, against}`: `shots_blocked`, `shots_inside_box`, `big_chances`, `woodwork`, `passes_completed`, `passes_total` (Integer, default 0). `goals_ht_for/against`, `goals_2h_for/against`, `total_goals_ht`, `total_goals_2h` pasan a `nullable=True` sin default.
- Columnas nuevas `FactPlayerMatch`: `yellow_cards`, `red_cards`, `assists`, `shots_blocked` (Integer default 0), `rating Float`, `xgot Float`, `position_name String`, `formation_line Integer`, `stats_source String`.
- Columnas nuevas `DimCompetition`: `tier Integer`.
- Columnas nuevas `MatchLineupSilver`: `goals, assists, total_shots, shots_on_target, shots_off_target, shots_blocked` (Integer nullable), `xg, xgot, rating` (Float nullable), `position_name, formation_name` (String nullable).

- [ ] **Step 1: Test de migración**

```python
# tests/test_migrations.py
from sqlalchemy import text, inspect

def test_ensure_schema_adds_missing_columns(fresh_dbs):
    from db import database, migrations
    with database.engine_gold.begin() as conn:
        conn.execute(text("DROP TABLE fact_team_match"))
        conn.execute(text("CREATE TABLE fact_team_match (id INTEGER PRIMARY KEY, match_id INTEGER, team_id INTEGER, opponent_id INTEGER)"))
    added = migrations.ensure_schema()
    cols = {c["name"] for c in inspect(database.engine_gold).get_columns("fact_team_match")}
    assert "stats_missing_ht" in cols and "xg_source" in cols
    assert "fact_team_match.xg_source" in added

def test_ensure_schema_creates_new_tables_and_meta(fresh_dbs):
    from db import database, migrations
    migrations.ensure_schema()
    names = set(inspect(database.engine_gold).get_table_names())
    assert {"fact_shot", "fact_event", "dim_team_strength", "meta_info"} <= names
    migrations.set_meta("schema_version", "1")
    assert migrations.get_meta("schema_version") == "1"
```

- [ ] **Step 2: Correr y ver fallar**

Run: `uv run --python 3.12 pytest tests/test_migrations.py -v`
Expected: FAIL `ModuleNotFoundError: db.migrations`.

- [ ] **Step 3: Implementar modelos y `db/migrations.py`**

`ensure_schema()`: `create_all` en los tres metadatos; luego, por cada modelo de `BaseSilver` y `BaseGold`, compara `inspect(engine).get_columns(table)` con `model.__table__.columns` y ejecuta `ALTER TABLE <t> ADD COLUMN <c> <TYPE>` (tipo vía `col.type.compile(engine.dialect)`), sin default ni NOT NULL. Devuelve la lista añadida. `init_db()` en `db/database.py` termina llamando a `ensure_schema()`.

- [ ] **Step 4: Correr y ver pasar**

Run: `uv run --python 3.12 pytest tests/ -v`
Expected: todo passed.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat(db): additive gold/silver schema with fact_shot, fact_event, team strength and migrations"
```

---

### Task 3: Bronze → Silver: stats y posición de jugador

**Files:**
- Modify: `transform/bronze_to_silver.py` (`_parse_lineups`)
- Test: `tests/test_bronze_to_silver.py`

**Interfaces:**
- Consumes: fixture `game_4750685_general.json`; `BronzeToSilverETL.process_match(general_json: str, stats_json: str)` (existente).
- Produces: filas de `silver_match_lineups` con las columnas nuevas de la Tarea 2. Mapa de tipos de stat de jugador: 30 Minutes, 27 Goles, 26 Asistencias, 3 Total Remates, 4 Remates a Puerta, 5 Remates Fuera, 6 Remates bloqueados, 76 Goles esperados, 79 xGOT; `position_name = member["position"]["name"]`, `formation_name = member["formation"]["name"]`, `rating = member["ranking"]`.

- [ ] **Step 1: Test**

```python
# tests/test_bronze_to_silver.py
import json

def _load(fixture_json, fresh_dbs):
    from db.database import SessionSilver
    from transform.bronze_to_silver import BronzeToSilverETL
    general = fixture_json("game_4750685_general.json")
    stats = {"Partido_Completo": fixture_json("game_4750685_stats_ft.json"),
             "Primer_Tiempo": fixture_json("game_4750685_stats_ht.json"),
             "Segundo_Tiempo": fixture_json("game_4750685_stats_2h.json")}
    s = SessionSilver()
    BronzeToSilverETL(s).process_match(json.dumps(general), json.dumps(stats))
    return s

def test_lineup_player_stats_parsed(fixture_json, fresh_dbs):
    from db.models.silver_models import MatchLineupSilver
    s = _load(fixture_json, fresh_dbs)
    r = s.query(MatchLineupSilver).filter_by(match_id=4750685, player_id=334865).one()
    assert (r.goals, r.shots_on_target, r.total_shots) == (1, 1, 1)
    assert r.xg == 0.23 and r.rating == 7.8 and r.minutes_played == 90
    assert r.position_name == "Defensor" and r.formation_line == 2

def test_lineup_blocked_and_assists(fixture_json, fresh_dbs):
    from db.models.silver_models import MatchLineupSilver
    s = _load(fixture_json, fresh_dbs)
    v = s.query(MatchLineupSilver).filter_by(match_id=4750685, player_id=3235657).one()
    g = s.query(MatchLineupSilver).filter_by(match_id=4750685, player_id=61736514).one()
    assert v.total_shots == 4 and v.shots_blocked == 1
    assert g.assists == 2 and g.minutes_played == 79

def test_substitute_without_stats_has_nulls(fixture_json, fresh_dbs):
    from db.models.silver_models import MatchLineupSilver
    s = _load(fixture_json, fresh_dbs)
    rows = s.query(MatchLineupSilver).filter_by(match_id=4750685).filter(MatchLineupSilver.status_text == "Missing").all()
    assert rows and all(r.goals is None and r.total_shots is None for r in rows)
```

- [ ] **Step 2: Correr y ver fallar**

Run: `uv run --python 3.12 pytest tests/test_bronze_to_silver.py -v`
Expected: FAIL por columnas None / AttributeError.

- [ ] **Step 3: Implementar en `_parse_lineups`**

Añadir un dict `PLAYER_STAT_TYPES = {30: "minutes_played", 27: "goals", 26: "assists", 3: "total_shots", 4: "shots_on_target", 5: "shots_off_target", 6: "shots_blocked", 76: "xg", 79: "xgot", 42: "fouls_committed", 37: "fouls_received", 19: "passes_completed", 46: "key_passes", 78: "xa", 41: "interceptions", 40: "clearances"}` y un parser numérico único que quita `'`, `%`, toma la parte antes de `/`, cambia `,` por `.`, y devuelve `int` o `float` según la clave. Mantener la lógica previa por nombre como respaldo. Tomar `position_name`, `formation_name`, `rating`.

- [ ] **Step 4: Correr y ver pasar**

Run: `uv run --python 3.12 pytest tests/test_bronze_to_silver.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat(etl): parse player stats, position and rating from lineups"
```

---

### Task 4: Silver → Gold ampliado

**Files:**
- Modify: `transform/silver_to_gold.py`
- Test: `tests/test_silver_to_gold.py`

**Interfaces:**
- Consumes: Silver cargado como en Tarea 3; `SilverToGoldETL(db_silver, db_gold).process_match_to_gold(match_id)` (existente).
- Produces: `STAT_MAP` ampliado con `'Total Remates': 'total_shots'`, `'Remates bloqueados': 'shots_blocked'`, `'Remates dentro del área': 'shots_inside_box'`, `'Grandes chances': 'big_chances'`, `'Pelotas al poste': 'woodwork'`, `'Pases completados': 'passes_completed'`, `'Total de pases': 'passes_total'`, `'Goles esperados': 'xg_stat'`, `'Goles esperados recibidos': 'xga_stat'`. Funciones nuevas en la clase: `_build_fact_shots(match_s)`, `_build_fact_events(match_s)`, `_player_cards(match_id) -> dict[int, tuple[int, int]]`, `_first_red_minutes(match_id, home_id, away_id) -> dict`, `_period_stats_missing(stats_dict, home_id, away_id) -> dict`. `_get_ht_goals` devuelve `{'home_ht': int|None, 'away_ht': int|None, 'available': int}`. `compute_competition_tiers()` (módulo) llena `dim_competition.tier` usando `analysis.context.competition_tier` (Tarea 7; hasta entonces, importar perezosamente y tolerar ImportError dejando NULL).
- Reglas: `total_shots_*` = stat "Total Remates" si existe (`total_shots_source="stats"`), si no SOT + fuera + bloqueados (`"sum"`); `xg_for` = `xg_stat` si existe (`xg_source="stats"`), si no suma del shotmap si hay tiros (`"shotmap"`), si no NULL. `ht_available = 1` si (número de eventos de gol == home_score + away_score) o hay stat "Goles" de `Primer_Tiempo`; si 0, `goals_ht_*`, `goals_2h_*`, `total_goals_ht/_2h` NULL. `stats_missing_<p>` = 1 si no hay ninguna fila de stats de ese período o SOT+remates+córners+faltas = 0. SOT desde shotmap = outcome en {"gol", "goal", "atajado", "parada", "saved"}; nunca "poste". Jugador: `goals/total_shots/shots_on_target/xg` desde lineup si `total_shots` no es NULL (`stats_source="lineup"`), si no desde shotmap (`"shotmap"`); `yellow_cards/red_cards` desde eventos (`event_type_name` contiene "amarilla" → amarilla; contiene "roja" o "red" o `event_type_id` en {3, 4} → roja).

- [ ] **Step 1: Tests**

```python
# tests/test_silver_to_gold.py
import json, pandas as pd

def _gold(fixture_json, fresh_dbs, general="game_4750685_general.json", with_stats=True):
    from db.database import SessionSilver, SessionGold, engine_gold
    from transform.bronze_to_silver import BronzeToSilverETL
    from transform.silver_to_gold import SilverToGoldETL
    g = fixture_json(general)
    stats = {"Partido_Completo": fixture_json("game_4750685_stats_ft.json"),
             "Primer_Tiempo": fixture_json("game_4750685_stats_ht.json"),
             "Segundo_Tiempo": fixture_json("game_4750685_stats_2h.json")} if with_stats else {}
    s, go = SessionSilver(), SessionGold()
    BronzeToSilverETL(s).process_match(json.dumps(g), json.dumps(stats))
    SilverToGoldETL(s, go).process_match_to_gold(g["game"]["id"])
    return engine_gold

def test_team_row_uses_direct_total_shots_and_official_xg(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs)
    df = pd.read_sql("SELECT * FROM fact_team_match WHERE match_id=4750685", eng).set_index("team_id")
    rm, rs = df.loc[131], df.loc[154]
    assert (rm.total_shots_for, rm.shots_blocked_for, rs.total_shots_for) == (16, 2, 8)
    assert rm.total_shots_source == "stats"
    assert abs(rm.xg_for - 1.61) < 1e-9 and rm.xg_source == "stats"
    assert (rm.corners_for, rs.yellow_cards_for, rm.big_chances_for, rm.shots_inside_box_for) == (12, 3, 2, 11)
    assert (rm.stats_missing, rm.stats_missing_ht, rm.stats_missing_2h) == (0, 0, 0)

def test_ht_goals_known_and_zero(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs)
    rm = pd.read_sql("SELECT * FROM fact_team_match WHERE match_id=4750685 AND team_id=131", eng).iloc[0]
    assert rm.ht_available == 1 and rm.goals_ht_for == 0 and rm.goals_2h_for == 4
    assert rm.first_red_for_minute is None or pd.isna(rm.first_red_for_minute)

def test_fact_event_and_fact_shot(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs)
    ev = pd.read_sql("SELECT * FROM fact_event WHERE match_id=4750685", eng)
    sh = pd.read_sql("SELECT * FROM fact_shot WHERE match_id=4750685", eng)
    assert len(ev) == 18 and ev.is_goal.sum() == 4 and ev.is_yellow.sum() == 4 and ev.is_sub.sum() == 10
    assert len(sh) == 24 and sh.is_goal.sum() == 4 and sh.is_on_target.sum() == 15
    assert set(sh.opponent_id) == {131, 154}

def test_player_rows_from_lineup_stats_and_cards(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs)
    p = pd.read_sql("SELECT * FROM fact_player_match WHERE match_id=4750685", eng).set_index("player_id")
    rud, fort, vini = p.loc[334865], p.loc[70994144], p.loc[3235657]
    assert (rud.goals, rud.shots_on_target, rud.rating, rud.position_name, rud.formation_line, rud.stats_source) == (1, 1, 7.8, "Defensor", 2, "lineup")
    assert fort.yellow_cards == 1 and rud.yellow_cards == 0
    assert vini.total_shots == 4 and vini.shots_blocked == 1

def test_friendly_without_stats_is_flagged_and_xg_null(fixture_json, fresh_dbs):
    eng = _gold(fixture_json, fresh_dbs, general="game_4788258_general_friendly.json", with_stats=False)
    rm = pd.read_sql("SELECT * FROM fact_team_match WHERE match_id=4788258 AND team_id=131", eng).iloc[0]
    assert rm.stats_missing == 1 and pd.isna(rm.xg_for) and pd.isna(rm.xg_source)
    assert rm.ht_available == 1 and rm.goals_ht_for == 0  # único gol al 81', eventos cuadran con el marcador

def test_ht_null_when_events_do_not_match_score(fixture_json, fresh_dbs):
    g = fixture_json("game_4750685_general.json")
    g["game"]["events"] = []  # sin eventos pero 4 goles
    import json as _j
    from db.database import SessionSilver, SessionGold, engine_gold
    from transform.bronze_to_silver import BronzeToSilverETL
    from transform.silver_to_gold import SilverToGoldETL
    s, go = SessionSilver(), SessionGold()
    BronzeToSilverETL(s).process_match(_j.dumps(g), _j.dumps({}))
    SilverToGoldETL(s, go).process_match_to_gold(4750685)
    rm = pd.read_sql("SELECT * FROM fact_team_match WHERE match_id=4750685 AND team_id=131", engine_gold).iloc[0]
    assert rm.ht_available == 0 and pd.isna(rm.goals_ht_for) and pd.isna(rm.total_goals_ht)
```

- [ ] **Step 2: Correr y ver fallar**

Run: `uv run --python 3.12 pytest tests/test_silver_to_gold.py -v`
Expected: FAIL (columnas vacías, tablas vacías).

- [ ] **Step 3: Implementar en `transform/silver_to_gold.py`**

Ampliar `STAT_MAP` y `_stats_for_team` (las claves nuevas se pivotan igual que las existentes; `xg_stat`/`xga_stat` se leen aparte y no se escriben como columnas). Reescribir `_get_ht_goals` con la regla de disponibilidad. Añadir `_first_red_minutes` (eventos con roja, mínimo `game_minute` por equipo), `_period_stats_missing`, `_build_fact_shots`, `_build_fact_events` (borrar antes las filas del `match_id` igual que las facts actuales), `_player_cards`. En `_build_fact_player_match` elegir fuente por jugador. En `process_match_to_gold` llamar a las nuevas construcciones. `compute_competition_tiers()` como función de módulo junto a `compute_dim_referee`.

- [ ] **Step 4: Correr y ver pasar**

Run: `uv run --python 3.12 pytest tests/ -v`
Expected: todo passed.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat(etl): gold facts for shots and events, official xG, period stat flags, player cards"
```

---

### Task 5: Reprocesamiento desde Bronze, versión de esquema y descarga incremental

**Files:**
- Create: `transform/reprocess.py`, `analysis/__init__.py` (vacío ya existe), `analysis/strength.py` (solo `fetch_team_results` en esta tarea)
- Modify: `main.py`
- Test: `tests/test_reprocess.py`, `tests/test_main_incremental.py`

**Interfaces:**
- Produces: `reprocess_all_from_bronze(progress_cb: Callable[[int, int, str], None] | None = None) -> int` (devuelve partidos reprocesados; al final ejecuta `compute_rolling_averages()`, `compute_dim_referee()`, `compute_competition_tiers()`, `generate_dim_date()` y `set_meta("schema_version", str(SCHEMA_VERSION))`). `needs_reprocess() -> bool` (versión guardada ausente o menor que `SCHEMA_VERSION`, y Bronze no vacío).
- `analysis/strength.py::fetch_team_results(team_id: int, timeout: float = 8.0) -> list[dict]` (lista `games` del endpoint `games/results`, vacía si falla).
- `main.py::process_team_matches(team_id: int, max_matches: int = 10, progress_callback=None, skip_match_ids: set[int] | None = None, games: list[dict] | None = None) -> int`: usa `games` si viene, si no `fetch_team_results`; toma los `max_matches` finalizados más recientes (ordena por `startTime` descendente); omite los que están en `skip_match_ids`.
- `main.py::finished_match_ids(games: list[dict], max_matches: int) -> list[int]`.

- [ ] **Step 1: Tests**

```python
# tests/test_reprocess.py
import json

def test_reprocess_rebuilds_gold_and_sets_version(fixture_json, fresh_dbs):
    from db.database import SessionBronze, engine_gold
    from db.models.bronze_models import RawMatchData
    from db import migrations
    from transform.reprocess import reprocess_all_from_bronze, needs_reprocess
    b = SessionBronze()
    b.add(RawMatchData(match_id="4750685", endpoint_source="general_and_stats_all_periods",
                       raw_json=json.dumps({"general": fixture_json("game_4750685_general.json"),
                                            "stats": {"Partido_Completo": fixture_json("game_4750685_stats_ft.json"),
                                                      "Primer_Tiempo": fixture_json("game_4750685_stats_ht.json"),
                                                      "Segundo_Tiempo": fixture_json("game_4750685_stats_2h.json")}})))
    b.commit()
    assert needs_reprocess() is True
    seen = []
    n = reprocess_all_from_bronze(lambda i, t, d: seen.append((i, t)))
    assert n == 1 and seen == [(1, 1)]
    import pandas as pd
    assert len(pd.read_sql("SELECT * FROM fact_shot", engine_gold)) == 24
    assert migrations.get_meta("schema_version") == str(migrations.SCHEMA_VERSION)
    assert needs_reprocess() is False
```

```python
# tests/test_main_incremental.py
def test_finished_ids_most_recent_first(fixture_json):
    from main import finished_match_ids
    games = fixture_json("results_team_131.json")["games"]
    ids = finished_match_ids(games, 3)
    assert ids == [4750685, 4750774, 4828427]

def test_process_team_matches_skips_existing(fixture_json, fresh_dbs, monkeypatch):
    import main
    calls = []
    monkeypatch.setattr(main, "run_full_pipeline", lambda mid: calls.append(mid))
    games = fixture_json("results_team_131.json")["games"]
    n = main.process_team_matches(131, max_matches=3, skip_match_ids={4750774}, games=games)
    assert calls == [4750685, 4828427] and n == 2
```

- [ ] **Step 2: Correr y ver fallar**

Run: `uv run --python 3.12 pytest tests/test_reprocess.py tests/test_main_incremental.py -v`
Expected: FAIL (módulos/funciones inexistentes).

- [ ] **Step 3: Implementar**

`transform/reprocess.py`: lee todas las filas de `raw_match_data` ordenadas por `match_id`, por cada una `json.loads(raw_json)` → `BronzeToSilverETL.process_match(json.dumps(general), json.dumps(stats))` → `SilverToGoldETL.process_match_to_gold(int(match_id))`, llama `progress_cb(i, total, "<local> vs <visitante>")`; al final post-proceso y versión. `main.py`: extraer `finished_match_ids`, aceptar `skip_match_ids` y `games`, mover la petición HTTP a `strength.fetch_team_results`.

- [ ] **Step 4: Correr y ver pasar**

Run: `uv run --python 3.12 pytest tests/ -v`
Expected: todo passed.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat(etl): reprocess from bronze with schema version, incremental team download"
```

---

### Task 6: Loaders con nombres y muestra "últimos N"

**Files:**
- Create: `analysis/loaders.py`
- Test: `tests/test_loaders.py`

**Interfaces:**
- Produces:
  - `load_team_sample(team_id: int, n: int, exclude_match_id: int | None = None) -> pd.DataFrame`: filas de `fact_team_match` del equipo, join con `dim_team` (`team_name`, `opponent_name`), `dim_competition` (`competition_name`, `competition_tier`), `dim_referee` (`referee_name`), columna `match_date` (`datetime64`, desde `date_key`; NaT si NULL), `competition_short` (vía `analysis.context.short_competition_name`, Tarea 7; hasta entonces copia de `competition_name`), orden ascendente por `match_date` con NaT al final, recortado a las `n` últimas, `rank_recent` (0 = más reciente).
  - `load_players(team_ids: list[int]) -> pd.DataFrame` (join `player_name`, `team_name`, `opponent_name`, `match_date`).
  - `load_shots(team_ids: list[int]) -> pd.DataFrame` (join `player_name`, `team_name`, `opponent_name`).
  - `load_events(match_ids: list[int]) -> pd.DataFrame` (join `team_name`, `primary_player_name`).
  - `load_referee_history(referee_name: str) -> dict | None` (`matches_refereed`, `avg_yellow_cards`, `avg_red_cards`).
  - `existing_match_ids(team_id: int) -> set[int]`; `team_name(team_id: int) -> str | None`.

- [ ] **Step 1: Tests**

```python
# tests/test_loaders.py
import pandas as pd
from tests.test_silver_to_gold import _gold

def test_sample_has_names_and_rank(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.loaders import load_team_sample, existing_match_ids
    df = load_team_sample(131, 10)
    assert list(df.opponent_name) == ["Real Sociedad"] and df.team_name.iloc[0] == "Real Madrid"
    assert df.competition_name.iloc[0] == "España, LaLiga" and df.rank_recent.iloc[0] == 0
    assert df.referee_name.iloc[0] == "José Sánchez"
    assert existing_match_ids(131) == {4750685}

def test_sample_excludes_selected_match(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.loaders import load_team_sample
    assert load_team_sample(131, 10, exclude_match_id=4750685).empty

def test_sample_null_date_last_and_truncate(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from db.database import engine_gold
    from sqlalchemy import text
    with engine_gold.begin() as c:
        c.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against, date_key) VALUES (1, 131, 154, 1, 2, 0, NULL)"))
        c.execute(text("INSERT INTO fact_team_match (match_id, team_id, opponent_id, is_home, goals_for, goals_against, date_key) VALUES (2, 131, 154, 0, 1, 1, 20261120)"))
    from analysis.loaders import load_team_sample
    df = load_team_sample(131, 2)
    assert list(df.match_id) == [2, 4750685] and list(df.rank_recent) == [1, 0]
```

- [ ] **Step 2: Correr y ver fallar**

Run: `uv run --python 3.12 pytest tests/test_loaders.py -v`
Expected: FAIL `ModuleNotFoundError`.

- [ ] **Step 3: Implementar `analysis/loaders.py`** con `sqlalchemy.text` y parámetros bind (`:team_id`, lista expandida con `bindparam(expanding=True)`).

- [ ] **Step 4: Correr y ver pasar**

Run: `uv run --python 3.12 pytest tests/test_loaders.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "feat(analysis): gold loaders with names and last-N sample"
```

---

### Task 7: Contexto: tier, recencia, sede, descanso

**Files:**
- Create: `analysis/context.py`
- Test: `tests/test_context.py`

**Interfaces:**
- Produces:
  - `competition_tier(name: str | None) -> int` (reglas del spec 7.2; `None` → 1).
  - `short_competition_name(name: str | None) -> str` ("España, LaLiga" → "LaLiga": parte después de la última coma, sin espacios; sin coma devuelve igual; `None` → "Desconocida").
  - `TIER_WEIGHTS: dict[int, float] = {1: 1.0, 2: 0.85, 3: 0.9, 4: 0.5}`.
  - `recency_weights(rank_recent: np.ndarray, half_life: float = 6.0) -> np.ndarray` (`0.5 ** (rank / half_life)`).
  - `venue_weights(is_home: np.ndarray, analyzing_home: bool) -> np.ndarray` (1.0 si coincide la sede, 0.6 si no).
  - `context_weights(df: pd.DataFrame, analyzing_home: bool, half_life: float = 6.0) -> pd.Series` = recencia × sede × `TIER_WEIGHTS[competition_tier]` (tier NULL → 1).
  - `rest_days(df: pd.DataFrame) -> pd.Series` (días desde el partido anterior en orden cronológico; NaN el primero).
  - `days_to_fixture(df: pd.DataFrame, fixture_date: datetime) -> int | None`.

- [ ] **Step 1: Tests**

```python
# tests/test_context.py
import numpy as np, pandas as pd
from analysis import context as c

def test_tier_and_short_name():
    assert c.competition_tier("España, LaLiga") == 1
    assert c.competition_tier("Internacional, Partido Amistoso") == 4
    assert c.competition_tier("UEFA Champions League") == 3
    assert c.competition_tier("Copa del Rey") == 2
    assert c.competition_tier("Primera División Sub 20") == 4
    assert c.short_competition_name("España, LaLiga") == "LaLiga"
    assert c.short_competition_name(None) == "Desconocida"

def test_recency_and_venue():
    w = c.recency_weights(np.array([0, 6, 12]), 6.0)
    assert np.allclose(w, [1.0, 0.5, 0.25])
    assert np.allclose(c.venue_weights(np.array([1, 0]), analyzing_home=True), [1.0, 0.6])
    assert np.allclose(c.venue_weights(np.array([1, 0]), analyzing_home=False), [0.6, 1.0])

def test_context_weights_product_and_rest_days():
    df = pd.DataFrame({"rank_recent": [1, 0], "is_home": [0, 1], "competition_tier": [4, 1],
                       "match_date": pd.to_datetime(["2026-11-20", "2026-11-27"])})
    w = c.context_weights(df, analyzing_home=True, half_life=6.0)
    assert np.isclose(w.iloc[1], 1.0) and np.isclose(w.iloc[0], 0.5 ** (1 / 6) * 0.6 * 0.5)
    assert list(c.rest_days(df).fillna(-1)) == [-1, 7]
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_context.py -v` — Expected: FAIL.

- [ ] **Step 3: Implementar `analysis/context.py`**. Palabras clave del tier en minúsculas y sin acentos (normalizar con `unicodedata`).

- [ ] **Step 4: Correr y ver pasar** — Expected: 3 passed. Volver a correr `tests/test_loaders.py` tras conectar `short_competition_name` en `load_team_sample`.

- [ ] **Step 5: Commit** — `git commit -m "feat(analysis): context weights (recency, venue, competition tier, rest days)"`

---

### Task 8: Atípicos

**Files:**
- Create: `analysis/robust.py`
- Test: `tests/test_robust.py`

**Interfaces:**
- Produces:
  - `OUTLIER_MODES = ("marcar", "atenuar", "excluir")`; `MODE_WEIGHT = {"marcar": 1.0, "atenuar": 0.3, "excluir": 0.0}`.
  - `METRIC_COLUMNS = ["goals_for", "goals_against", "xg_for", "xg_against", "shots_on_target_for", "shots_on_target_against", "corners_for", "corners_against", "fouls_for", "yellow_cards_for", "possession_for"]`; `COUNT_METRICS = [c for c in METRIC_COLUMNS if c not in ("goals_for", "goals_against", "xg_for", "xg_against")] + ["total_shots_for", "total_shots_against", "red_cards_for"]`.
  - `robust_z(values: np.ndarray) -> np.ndarray` (ceros si `n < 5`; MAD → fallback desviación absoluta media × 1.2533 → ceros).
  - `flag_matches(df: pd.DataFrame, events: pd.DataFrame | None = None) -> pd.DataFrame`: añade `flags: list[str]`, `flag_reasons: str` (razones en español separadas por "; "), `is_outlier_match: bool`. Flags: `roja_temprana` (`first_red_for_minute` o `first_red_against_minute` < 60), `goleada` (|gf − ga| ≥ 4), `tiempo_extra` (algún evento del `match_id` con `minute > 90`), `sin_stats` (`stats_missing == 1`), `competicion_menor` (`competition_tier == 4`). `sin_stats` NO cuenta para `is_outlier_match` (tiene su propio tratamiento por `w_counts`).
  - `flag_metric_outliers(df: pd.DataFrame) -> pd.DataFrame`: añade `out_<col>: bool` por cada `METRIC_COLUMNS` presente (|z| > 3.5).
  - `outlier_weights(df: pd.DataFrame, mode: str) -> pd.Series` (`w_out`: `MODE_WEIGHT[mode]` si `is_outlier_match`, si no 1.0).
  - `metric_weight(df: pd.DataFrame, w: pd.Series, metric: str, mode: str) -> pd.Series`: `w` × (`MODE_WEIGHT[mode]` si `out_<metric>`) × (0 si `metric in COUNT_METRICS` y `stats_missing == 1`).
  - `outlier_table(df: pd.DataFrame) -> pd.DataFrame` (columnas: `Fecha`, `Rival`, `Competición`, `Sede`, `Resultado`, `Motivo`).

- [ ] **Step 1: Tests**

```python
# tests/test_robust.py
import numpy as np, pandas as pd
from analysis import robust as r

def test_robust_z_flags_extreme_and_skips_small_n():
    z = r.robust_z(np.array([1, 1, 2, 1, 1, 1, 9.0]))
    assert abs(z[-1]) > 3.5 and all(abs(z[:-1]) < 3.5)
    assert np.all(r.robust_z(np.array([1, 2, 30.0])) == 0)
    assert np.all(r.robust_z(np.array([2, 2, 2, 2, 2, 2.0])) == 0)

def _df():
    return pd.DataFrame({
        "match_id": [1, 2, 3, 4], "goals_for": [1, 5, 0, 2], "goals_against": [1, 0, 0, 1],
        "first_red_for_minute": [np.nan, np.nan, 30.0, np.nan], "first_red_against_minute": [np.nan] * 4,
        "stats_missing": [0, 0, 0, 1], "competition_tier": [1, 1, 1, 4],
        "match_date": pd.to_datetime(["2026-11-01", "2026-11-08", "2026-11-15", "2026-11-22"]),
        "opponent_name": ["A", "B", "C", "D"], "competition_short": ["L"] * 4, "is_home": [1, 0, 1, 0]})

def test_flag_matches():
    ev = pd.DataFrame({"match_id": [1, 1], "minute": [44.0, 97.0]})
    out = r.flag_matches(_df(), ev)
    assert out.flags.tolist() == [["tiempo_extra"], ["goleada"], ["roja_temprana"], ["sin_stats", "competicion_menor"]]
    assert out.is_outlier_match.tolist() == [True, True, True, True]
    assert "Roja antes del minuto 60" in out.flag_reasons.iloc[2]

def test_sin_stats_alone_is_not_outlier_match():
    df = _df().iloc[[3]].assign(competition_tier=1)
    out = r.flag_matches(df)
    assert out.flags.iloc[0] == ["sin_stats"] and out.is_outlier_match.iloc[0] is np.False_

def test_weights_by_mode_and_count_metrics():
    out = r.flag_matches(_df())
    w = pd.Series([1.0, 1.0, 1.0, 1.0])
    assert r.outlier_weights(out, "atenuar").tolist() == [0.3, 0.3, 0.3, 0.3]
    assert r.outlier_weights(out, "marcar").tolist() == [1.0] * 4
    out["out_goals_for"] = [False, True, False, False]
    assert r.metric_weight(out, w, "goals_for", "excluir").tolist() == [1.0, 0.0, 1.0, 1.0]
    out["shots_on_target_for"] = [3, 4, 5, 0]
    assert r.metric_weight(out, w, "shots_on_target_for", "marcar").tolist() == [1.0, 1.0, 1.0, 0.0]
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_robust.py -v`

- [ ] **Step 3: Implementar `analysis/robust.py`**. Textos de razón: `roja_temprana` → "Roja antes del minuto 60", `goleada` → "Diferencia de 4 o más goles", `tiempo_extra` → "Partido con tiempo extra", `sin_stats` → "La API no entregó estadísticas", `competicion_menor` → "Competición menor (amistoso, juvenil o reserva)".

- [ ] **Step 4: Correr y ver pasar** — Expected: 4 passed.

- [ ] **Step 5: Commit** — `git commit -m "feat(analysis): outlier flags, robust z-scores and weight modes"`

---

### Task 9: Fuerza de rivales

**Files:**
- Modify: `analysis/strength.py`
- Test: `tests/test_strength.py`

**Interfaces:**
- Produces:
  - `summarize_strength(games: list[dict], team_id: int, last_n: int = 15) -> dict | None` (`matches_n, ppg, gf_pg, ga_pg, gd_pg`, redondeo a 3 decimales; `None` si 0 partidos finalizados del equipo).
  - `get_opponent_strengths(opponent_ids: list[int], names: dict[int, str], ttl_days: int = 7, max_workers: int = 4, budget_s: float = 40.0, fetcher: Callable[[int], list[dict]] = fetch_team_results) -> pd.DataFrame` (columnas `team_id, team_name, matches_n, ppg, gf_pg, ga_pg, gd_pg, fetched_at`; lee `dim_team_strength` y solo pide a la API los vencidos o ausentes; escribe lo obtenido; usa `concurrent.futures.ThreadPoolExecutor`).
  - `adjust_for_opponent(df: pd.DataFrame, strengths: pd.DataFrame) -> pd.DataFrame`: añade `has_strength: bool`, `gf_adj`, `ga_adj`, `xg_adj`, `xga_adj` con factores `clip(mean_ga_pg / opp_ga_pg, 0.6, 1.6)` para lo marcado y `clip(mean_gf_pg / opp_gf_pg, 0.6, 1.6)` para lo recibido (medias sobre `strengths`); sin dato → factor 1.0.
  - `strength_coverage(df: pd.DataFrame, w: pd.Series) -> float` (fracción del peso con `has_strength`).

- [ ] **Step 1: Tests**

```python
# tests/test_strength.py
import numpy as np, pandas as pd
from analysis import strength as s

def test_summarize_real_madrid_last_15(fixture_json):
    games = fixture_json("results_team_131.json")["games"]
    out = s.summarize_strength(games, 131, last_n=15)
    assert out == {"matches_n": 15, "ppg": 2.6, "gf_pg": 2.933, "ga_pg": 1.133, "gd_pg": 1.8}

def test_summarize_uses_team_perspective_when_away(fixture_json):
    games = [g for g in fixture_json("results_team_131.json")["games"] if g["id"] == 4750685]
    assert s.summarize_strength(games, 131) == {"matches_n": 1, "ppg": 3.0, "gf_pg": 4.0, "ga_pg": 0.0, "gd_pg": 4.0}
    assert s.summarize_strength(games, 154) == {"matches_n": 1, "ppg": 0.0, "gf_pg": 0.0, "ga_pg": 4.0, "gd_pg": -4.0}

def test_cache_avoids_refetch(fresh_dbs, fixture_json):
    calls = []
    def fetcher(tid):
        calls.append(tid); return fixture_json("results_team_131.json")["games"]
    df1 = s.get_opponent_strengths([131], {131: "Real Madrid"}, fetcher=fetcher)
    df2 = s.get_opponent_strengths([131], {131: "Real Madrid"}, fetcher=fetcher)
    assert calls == [131] and df1.ppg.iloc[0] == 2.6 and len(df2) == 1

def test_adjust_clips_and_coverage():
    df = pd.DataFrame({"opponent_id": [1, 2], "goals_for": [2.0, 2.0], "goals_against": [1.0, 1.0], "xg_for": [1.5, np.nan], "xg_against": [1.0, 1.0]})
    st = pd.DataFrame({"team_id": [1], "gf_pg": [1.0], "ga_pg": [4.0]})  # rival 1 muy débil en defensa
    out = s.adjust_for_opponent(df, st)
    assert out.has_strength.tolist() == [True, False]
    assert np.isclose(out.gf_adj.iloc[0], 2.0 * 0.6) and np.isclose(out.gf_adj.iloc[1], 2.0)
    assert np.isclose(s.strength_coverage(out, pd.Series([1.0, 3.0])), 0.25)
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_strength.py -v`

- [ ] **Step 3: Implementar**. Partidos finalizados = `statusGroup == 4`; ordenar por `startTime` descendente antes de cortar `last_n`. Puntos 3/1/0.

- [ ] **Step 4: Correr y ver pasar** — Expected: 4 passed.

- [ ] **Step 5: Commit** — `git commit -m "feat(analysis): opponent strength fetch, cache and schedule adjustment"`

---

### Task 10: Modelos de goles: lambdas, Dixon-Coles, mercados

**Files:**
- Create: `analysis/models.py`
- Modify: `analysis/probabilities.py` (dejar solo `poisson_pmf`, `calculate_fair_odd`, `dixon_coles_tau`; el resto se borra en Tarea 22 cuando `app.py` ya no lo use)
- Test: `tests/test_models_goals.py`

**Interfaces:**
- Produces:
  - `weighted_mean(x, w) -> float`, `weighted_var(x, w) -> float` (ignoran NaN en `x`; devuelven `nan` si el peso válido es 0).
  - `shrink(lam_data: float, n_eff: float, prior: float, k: float = 3.0) -> float`.
  - `PRIORS = {"ft": (1.40, 1.15), "ht": (0.62, 0.50), "2h": (0.78, 0.65)}`; `RHO = -0.10`; `MAX_GOALS = 8`.
  - `period_columns(period: str, kind: str) -> tuple[str, str]` → (`for`, `against`) para `kind` ∈ {"goals", "xg"} y `period` ∈ {"ft", "ht", "2h"} (xg solo FT; para ht/2h devuelve las de goles).
  - `estimate_lambdas(home_df, away_df, w_home: pd.Series, w_away: pd.Series, period: str = "ft", kind: str = "goals", adjusted: bool = False) -> dict` con claves `lam_home, lam_away, n_eff_home, n_eff_away, venue_fallback: bool, available: bool` (`available=False` si `kind="xg"` y el peso con xG no nulo < 70% del total, o si no hay filas con `ht_available` para `period != "ft"`). Lambda = media de (ataque propio, defensa rival) con pesos; sin multiplicador de sede salvo `venue_fallback` (peso de sede nulo → ×1.10 local / ×0.91 visitante); después `shrink` con `PRIORS[period]`.
  - `lambda_variants(home_df, away_df, w_home, w_away, period: str, adjusted: bool) -> dict[str, dict]` con claves `"goles"`, `"xg"` (solo si available) y `"mezcla"` (media de ambos si hay xg; si no igual a goles).
  - `rescale_halves(ft: tuple[float, float], ht: tuple[float, float], h2: tuple[float, float]) -> tuple[tuple, tuple]`.
  - `dixon_coles_matrix(lam_h, lam_a, rho: float = RHO, max_goals: int = MAX_GOALS) -> np.ndarray` (normalizada).
  - `poisson_matrix(lam_h, lam_a, max_goals: int = MAX_GOALS) -> np.ndarray`.
  - `goal_markets_from_matrix(mat: np.ndarray, lines: tuple = (0.5, 1.5, 2.5, 3.5, 4.5), team_lines: tuple = (0.5, 1.5, 2.5)) -> dict`: `{"1x2": {"1","X","2"}, "double_chance": {"1X","12","X2"}, "dnb": {"1","2"}, "btts": {"yes","no"}, "ou": {line: {"over","under"}}, "home_totals": {...}, "away_totals": {...}, "clean_sheet": {"home","away"}, "win_to_nil": {"home","away"}, "top_scores": [(h, a, p), ...6]}` todo en [0, 1].
  - `empirical_rates(df, w) -> dict` (`btts, over_1_5, over_2_5, over_3_5, clean_sheet, scored, over_0_5_ht` con pesos; `over_0_5_ht` solo filas `ht_available`).

- [ ] **Step 1: Tests**

```python
# tests/test_models_goals.py
import numpy as np, pandas as pd
from analysis import models as m

def test_shrink_limits():
    assert m.shrink(2.0, 0.0, 1.4) == 1.4
    assert abs(m.shrink(2.0, 1e9, 1.4) - 2.0) < 1e-6

def test_dc_matrix_normalized_and_symmetric():
    mat = m.dixon_coles_matrix(1.3, 1.3, rho=0.0)
    assert abs(mat.sum() - 1) < 1e-12 and np.allclose(mat, mat.T)
    mk = m.goal_markets_from_matrix(mat)
    assert abs(mk["1x2"]["1"] + mk["1x2"]["X"] + mk["1x2"]["2"] - 1) < 1e-12
    assert abs(mk["1x2"]["1"] - mk["1x2"]["2"]) < 1e-12
    assert mk["ou"][2.5]["over"] + mk["ou"][2.5]["under"] == 1.0 or abs(mk["ou"][2.5]["over"] + mk["ou"][2.5]["under"] - 1) < 1e-12

def test_dc_rho_raises_draw_mass():
    p0 = m.goal_markets_from_matrix(m.dixon_coles_matrix(1.2, 1.0, rho=0.0))["1x2"]["X"]
    p1 = m.goal_markets_from_matrix(m.dixon_coles_matrix(1.2, 1.0, rho=-0.10))["1x2"]["X"]
    assert p1 > p0

def _teams():
    h = pd.DataFrame({"goals_for": [2, 1, 3, 2], "goals_against": [0, 1, 1, 0], "xg_for": [1.8, 1.2, 2.4, 1.9], "xg_against": [0.5, 1.0, 0.9, 0.6], "is_home": [1, 0, 1, 0], "ht_available": [1, 1, 1, 1], "goals_ht_for": [1, 0, 2, 1], "goals_ht_against": [0, 1, 0, 0]})
    a = pd.DataFrame({"goals_for": [0, 1, 1, 0], "goals_against": [2, 2, 1, 3], "xg_for": [0.6, 0.9, 1.1, 0.4], "xg_against": [1.9, 2.0, 1.3, 2.5], "is_home": [0, 1, 0, 1], "ht_available": [1, 1, 1, 1], "goals_ht_for": [0, 0, 1, 0], "goals_ht_against": [1, 1, 0, 2]})
    for d in (h, a):
        d["goals_2h_for"] = d.goals_for - d.goals_ht_for
        d["goals_2h_against"] = d.goals_against - d.goals_ht_against
    return h, a

def test_lambdas_no_double_home_advantage():
    h, a = _teams()
    w = pd.Series([1.0] * 4)
    out = m.estimate_lambdas(h, a, w, w, "ft", "goals")
    raw = (h.goals_for.mean() + a.goals_against.mean()) / 2
    assert out["venue_fallback"] is False
    assert abs(out["lam_home"] - m.shrink(raw, 4.0, 1.40)) < 1e-9
    assert out["lam_home"] > out["lam_away"]

def test_xg_variant_requires_coverage_and_mix():
    h, a = _teams()
    w = pd.Series([1.0] * 4)
    v = m.lambda_variants(h, a, w, w, "ft", adjusted=False)
    assert set(v) == {"goles", "xg", "mezcla"}
    assert abs(v["mezcla"]["lam_home"] - (v["goles"]["lam_home"] + v["xg"]["lam_home"]) / 2) < 1e-9
    h2 = h.assign(xg_for=[np.nan, np.nan, np.nan, 1.9])
    v2 = m.lambda_variants(h2, a, w, w, "ft", adjusted=False)
    assert "xg" not in v2 and v2["mezcla"] == v2["goles"]

def test_rescale_halves_sums_to_ft():
    ht, h2 = m.rescale_halves((1.5, 1.0), (0.5, 0.3), (0.9, 0.9))
    assert abs(ht[0] + h2[0] - 1.5) < 1e-12 and abs(ht[1] + h2[1] - 1.0) < 1e-12
    assert abs(ht[0] / h2[0] - 0.5 / 0.9) < 1e-9
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_models_goals.py -v`

- [ ] **Step 3: Implementar `analysis/models.py`** (parte goles). `estimate_lambdas` con `adjusted=True` usa `gf_adj/ga_adj/xg_adj/xga_adj` si existen, si no cae a las columnas base. Para `period != "ft"` filtra `ht_available == 1`.

- [ ] **Step 4: Correr y ver pasar** — Expected: 6 passed.

- [ ] **Step 5: Commit** — `git commit -m "feat(analysis): weighted lambdas with shrinkage, Dixon-Coles matrix and goal markets"`

---

### Task 11: Modelos de conteo (Binomial Negativa) y roja

**Files:**
- Modify: `analysis/models.py`
- Test: `tests/test_models_counts.py`

**Interfaces:**
- Produces:
  - `SUPPORT = 60`.
  - `count_pmf(mean: float, var: float, support: int = SUPPORT) -> tuple[np.ndarray, str]` → (pmf normalizada de longitud `support + 1`, `"nb"` si `var > 1.1 * mean` con `r = max(mean**2 / (var - mean), 0.5)` y `scipy.stats.nbinom(n=r, p=r / (r + mean))`, si no `"poisson"` con `scipy.stats.poisson(mean)`). Si `mean` es `nan` o ≤ 0 → pmf degenerada en 0 y `"none"`.
  - `count_pmf_from_sample(x: pd.Series, w: pd.Series) -> dict` → `{"pmf", "kind", "mean", "var", "n_eff"}`.
  - `convolve_pmf(p1: np.ndarray, p2: np.ndarray, support: int = SUPPORT) -> np.ndarray`.
  - `ou_from_pmf(pmf: np.ndarray, lines: list[float]) -> dict[float, dict[str, float]]`.
  - `quantiles_from_pmf(pmf: np.ndarray, qs=(0.05, 0.25, 0.5, 0.75, 0.95)) -> dict[float, int]`.
  - `main_lines(mean: float) -> list[float]` (`k = floor(mean)`; si `mean - k >= 0.5` → `[k-0.5, k+0.5, k+1.5]` si no `[k-1.5, k-0.5, k+0.5]`; nunca < 0.5).
  - `red_card_probability(home_df, away_df, w_home, w_away, prior: float = 0.17, k: float = 5.0) -> float` (proporción ponderada de partidos con `red_cards_for + red_cards_against > 0`, shrink hacia prior).
  - `COUNT_FAMILIES = {"sot": ("shots_on_target_for", "shots_on_target_against"), "shots": ("total_shots_for", "total_shots_against"), "corners": ("corners_for", "corners_against"), "fouls": ("fouls_for", "fouls_against"), "cards": ("yellow_cards_for", "yellow_cards_against")}`.
  - `count_markets(home_df, away_df, w_home_counts: pd.Series, w_away_counts: pd.Series, period: str = "ft") -> dict`: por familia → `{"home": {...pmf dict}, "away": {...}, "total": {"pmf", "mean"}, "lines_total": list, "lines_home": list, "lines_away": list, "ou_total", "ou_home", "ou_away", "quantiles_total"}`; lambda del local = media de (`for` del local, `against` del visitante), igual que goles; `period="ht"` usa columnas `_ht_` y requiere ≥ 4 filas con peso > 0 por equipo, si no omite la familia.

- [ ] **Step 1: Tests**

```python
# tests/test_models_counts.py
import numpy as np, pandas as pd
from analysis import models as m

def _moments(pmf):
    k = np.arange(len(pmf)); mu = (k * pmf).sum(); return mu, ((k - mu) ** 2 * pmf).sum()

def test_nb_chosen_and_moments_match():
    pmf, kind = m.count_pmf(5.0, 10.0)
    mu, var = _moments(pmf)
    assert kind == "nb" and abs(pmf.sum() - 1) < 1e-9 and abs(mu - 5.0) < 0.02 and abs(var - 10.0) < 0.1

def test_poisson_when_not_overdispersed():
    pmf, kind = m.count_pmf(5.0, 5.2)
    mu, var = _moments(pmf)
    assert kind == "poisson" and abs(var - 5.0) < 0.05

def test_convolution_and_ou():
    p1, _ = m.count_pmf(4.0, 4.0); p2, _ = m.count_pmf(3.0, 3.0)
    tot = m.convolve_pmf(p1, p2)
    assert abs(tot.sum() - 1) < 1e-9 and abs(_moments(tot)[0] - 7.0) < 0.02
    ou = m.ou_from_pmf(tot, [6.5])
    assert abs(ou[6.5]["over"] + ou[6.5]["under"] - 1) < 1e-12 and 0.4 < ou[6.5]["over"] < 0.7
    q = m.quantiles_from_pmf(tot)
    assert q[0.5] == 7 and q[0.05] < q[0.95]

def test_main_lines():
    assert m.main_lines(8.3) == [6.5, 7.5, 8.5]
    assert m.main_lines(8.7) == [7.5, 8.5, 9.5]
    assert m.main_lines(0.4) == [0.5, 1.5, 2.5]

def test_red_card_shrinks_to_prior():
    h = pd.DataFrame({"red_cards_for": [0, 0], "red_cards_against": [0, 0]})
    a = pd.DataFrame({"red_cards_for": [1, 0], "red_cards_against": [0, 0]})
    w = pd.Series([1.0, 1.0])
    p = m.red_card_probability(h, a, w, w)
    assert abs(p - (1 * 1.0 + 5 * 0.17) / (4 + 5)) < 1e-9
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_models_counts.py -v`

- [ ] **Step 3: Implementar** la parte de conteos en `analysis/models.py`.

- [ ] **Step 4: Correr y ver pasar** — Expected: 5 passed.

- [ ] **Step 5: Commit** — `git commit -m "feat(analysis): negative binomial count markets with convolution and red card rate"`

---

### Task 12: HT/FT conjunto y combinadas

**Files:**
- Modify: `analysis/models.py` (`ht_ft_joint`)
- Create: `analysis/parlays.py`
- Test: `tests/test_parlays.py`

**Interfaces:**
- Produces:
  - `models.ht_ft_joint(mat_ht: np.ndarray, mat_2h: np.ndarray) -> dict`: `{"ht_ft": {"1/1","1/X","1/2","X/1","X/X","X/2","2/1","2/X","2/2"}, "home_wins_both_halves", "away_wins_both_halves", "goal_in_both_halves", "ft_matrix": np.ndarray}` (convolución 4D: para cada (h1,a1,h2,a2), FT = (h1+h2, a1+a2), truncado a `MAX_GOALS`).
  - `parlays.MARKET_KEY` formato: `"<period>.<family>.<selection>"`, p. ej. `"ft.1x2.1"`, `"ft.dc.1X"`, `"ft.dnb.1"`, `"ft.btts.yes"`, `"ft.ou.2.5.over"`, `"ft.home_totals.1.5.over"`, `"ft.away_totals.0.5.under"`, `"ft.clean_sheet.home"`, `"ft.win_to_nil.away"`, `"ht.ou.0.5.over"`, `"2h.1x2.X"`, `"count.sot_total.8.5.over"`, `"count.corners_home.4.5.under"`, `"count.fouls_total.22.5.over"`, `"count.cards_total.3.5.under"`, `"count.sot_total_ht.4.5.over"`.
  - `parlays.leg_mask(market_key: str, max_goals: int = 8) -> np.ndarray | None` (máscara booleana `(max_goals+1, max_goals+1)` para patas de goles; `None` para patas `count.*`).
  - `parlays.period_of(market_key: str) -> str`.
  - `parlays.joint_probability(legs: list[str], mats: dict[str, np.ndarray], count_probs: dict[str, float]) -> tuple[float, bool]` → (probabilidad, `exact`). Patas del mismo período de goles se resuelven con `AND` de máscaras sobre `mats[period]`; patas de períodos distintos de goles y patas `count.*` se multiplican (`exact=False`). `mats` tiene claves `"ft"`, `"ht"`, `"2h"`.
  - `parlays.build_presets(signals: pd.DataFrame, mats, count_probs) -> dict[str, dict]` → `{"conservadora": {"legs": [...], "prob", "fair_odd", "exact", "tier"}, "equilibrada": {...}}`; legs de familias distintas (`family` del signals df), `prob <= 0.85` por pata, orden por `p05`; `None` si no alcanza.

- [ ] **Step 1: Tests**

```python
# tests/test_parlays.py
import numpy as np
from analysis import models as m, parlays as p

def test_ht_ft_cells_sum_to_one_and_both_halves():
    j = m.ht_ft_joint(m.dixon_coles_matrix(0.6, 0.5), m.poisson_matrix(0.8, 0.6))
    assert abs(sum(j["ht_ft"].values()) - 1) < 1e-9
    assert j["ht_ft"]["1/1"] > j["ht_ft"]["2/1"]
    assert 0 < j["home_wins_both_halves"] < j["ht_ft"]["1/1"]
    assert abs(j["ft_matrix"].sum() - 1) < 1e-9

def _mats():
    return {"ft": m.dixon_coles_matrix(1.5, 1.2), "ht": m.dixon_coles_matrix(0.65, 0.5), "2h": m.poisson_matrix(0.85, 0.7)}

def test_joint_leq_min_and_exclusive_zero():
    mats = _mats()
    p1, ex = p.joint_probability(["ft.1x2.1", "ft.ou.2.5.over"], mats, {})
    mk = m.goal_markets_from_matrix(mats["ft"])
    assert ex is True and p1 <= min(mk["1x2"]["1"], mk["ou"][2.5]["over"]) + 1e-12
    assert p.joint_probability(["ft.1x2.1", "ft.1x2.2"], mats, {})[0] == 0.0

def test_over25_btts_positively_correlated():
    mats = _mats(); mk = m.goal_markets_from_matrix(mats["ft"])
    joint, _ = p.joint_probability(["ft.ou.2.5.over", "ft.btts.yes"], mats, {})
    assert joint > mk["ou"][2.5]["over"] * mk["btts"]["yes"]

def test_count_leg_is_independent_and_not_exact():
    mats = _mats()
    pr, ex = p.joint_probability(["ft.btts.yes", "count.corners_total.9.5.over"], mats, {"count.corners_total.9.5.over": 0.5})
    mk = m.goal_markets_from_matrix(mats["ft"])
    assert ex is False and abs(pr - mk["btts"]["yes"] * 0.5) < 1e-12
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_parlays.py -v`

- [ ] **Step 3: Implementar** `ht_ft_joint` y `analysis/parlays.py`.

- [ ] **Step 4: Correr y ver pasar** — Expected: 4 passed.

- [ ] **Step 5: Commit** — `git commit -m "feat(analysis): correct HT/FT joint distribution and exact parlay probabilities"`

---

### Task 13: Confianza: mercados largos, bootstrap, niveles, ranking

**Files:**
- Create: `analysis/confidence.py`
- Test: `tests/test_confidence.py`

**Interfaces:**
- Consumes: `models.lambda_variants`, `models.dixon_coles_matrix`, `models.poisson_matrix`, `models.goal_markets_from_matrix`, `models.count_markets`, `models.ht_ft_joint`, `models.empirical_rates`, `parlays.MARKET_KEY`.
- Produces:
  - `@dataclass MarketSettings: rho: float = -0.10; adjusted: bool = False; half_life: float = 6.0; outlier_mode: str = "atenuar"`.
  - `WEIGHT_COLUMNS = ["w", "w_counts", "w_goals", "w_xg", "w_sot", "w_shots", "w_corners", "w_fouls", "w_cards"]`.
  - `compute_all_markets(home_df, away_df, weights_home: pd.DataFrame, weights_away: pd.DataFrame, settings: MarketSettings, *, home_name: str, away_name: str) -> tuple[pd.DataFrame, dict]`: `weights_*` tienen las columnas de `WEIGHT_COLUMNS` (el pipeline las construye en la Tarea 16; `w_goals` alimenta las lambdas de goles, `w_xg` las de xG, `w_<familia>` cada conteo). Aplica `models.rescale_halves` a las lambdas mezcla de 1T y 2T antes de construir las matrices. Devuelve DataFrame largo con columnas `market_key, family, period, label, prob, fair_odd, variant` (variantes `"mezcla"` para todo, más `"goles"`, `"xg"`, `"empirico"` para los mercados donde existen) y un dict `aux` con `lambdas` (por período y variante), `mats` (`ft/ht/2h` de la variante mezcla), `counts` (salida de `count_markets` FT y HT), `ht_ft`, `red_card`. Etiquetas en español, p. ej. `"Gana Real Madrid"`.
  - `RANKED_FAMILIES = {"resultado", "goles", "equipo", "mitades", "tiros", "corners", "faltas", "tarjetas"}`; `is_ranked(market_key, aux) -> bool` (1X2, DC, DNB, BTTS, O/U 1.5/2.5/3.5, totales por equipo 0.5/1.5, `ht.ou.0.5.over`, y las líneas de `main_lines` de cada conteo total/local/visitante FT).
  - `bootstrap_markets(home_df, away_df, weights_home, weights_away, settings, B: int = 400, seed: int = 42, **names) -> pd.DataFrame`: remuestreo uniforme con reemplazo de filas (los pesos viajan con la fila); solo recalcula `market_key` con `is_ranked`; devuelve `market_key, p05, p95`.
  - `confidence_tier(n_eff_min: float, width: float, agreement_gap: float) -> str` ("Alta" si `n_eff_min >= 8 and width <= 0.12 and agreement_gap <= 0.10`; "Media" si `n_eff_min >= 5 and width <= 0.20`; si no "Baja").
  - `attach_confidence(markets: pd.DataFrame, boot: pd.DataFrame, n_eff_home: float, n_eff_away: float) -> pd.DataFrame`: filas `variant == "mezcla"` con `p05, p95` (ensanchadas para incluir `prob`), `width`, `agreement_gap` (máx |mezcla − otras variantes| del mismo `market_key`, 0 si no hay), `n_eff_min`, `tier`, `ranked`.
  - `rank_signals(markets: pd.DataFrame, lower: float = 0.55, upper: float = 0.92, top: int = 15) -> pd.DataFrame`: solo `ranked`, un lado por `market_key` base (quita `.over/.under`, `.yes/.no`, y para 1x2/dc deja el de mayor prob), `lower <= prob <= upper`, orden por `p05` descendente.

- [ ] **Step 1: Tests**

```python
# tests/test_confidence.py
import numpy as np, pandas as pd
from analysis import confidence as c
from tests.test_models_goals import _teams

def _weights(n):
    return pd.DataFrame({col: [1.0] * n for col in c.WEIGHT_COLUMNS})

def _full(h):
    return h.assign(shots_on_target_for=[5, 4, 6, 5], shots_on_target_against=[3, 4, 2, 3], total_shots_for=[14, 12, 15, 13], total_shots_against=[9, 10, 8, 9],
                    corners_for=[6, 5, 7, 6], corners_against=[4, 5, 3, 4], fouls_for=[11, 12, 10, 13], fouls_against=[12, 11, 13, 10],
                    yellow_cards_for=[2, 1, 2, 3], yellow_cards_against=[2, 2, 1, 2], red_cards_for=[0, 0, 0, 0], red_cards_against=[0, 0, 1, 0], stats_missing=[0] * 4)

def test_compute_all_markets_shape():
    h, a = _teams()
    df, aux = c.compute_all_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), home_name="Local FC", away_name="Visita FC")
    assert {"ft.1x2.1", "ft.btts.yes", "ht.ou.0.5.over", "2h.1x2.X"} <= set(df.market_key)
    assert df[df.market_key == "ft.1x2.1"].label.iloc[0] == "Gana Local FC"
    assert set(df.variant) >= {"mezcla", "goles", "xg", "empirico"}
    assert any(k.startswith("count.sot_total.") for k in df.market_key)
    assert 0 < aux["red_card"] < 1

def test_tiers():
    assert c.confidence_tier(9, 0.10, 0.05) == "Alta"
    assert c.confidence_tier(6, 0.15, 0.30) == "Media"
    assert c.confidence_tier(4, 0.05, 0.0) == "Baja"

def test_bootstrap_and_rank():
    h, a = _teams()
    df, aux = c.compute_all_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), home_name="H", away_name="A")
    boot = c.bootstrap_markets(_full(h), _full(a), _weights(4), _weights(4), c.MarketSettings(), B=50, home_name="H", away_name="A")
    out = c.attach_confidence(df, boot, 4.0, 4.0)
    row = out[(out.market_key == "ft.1x2.1")].iloc[0]
    assert row.p05 <= row.prob <= row.p95 and row.tier == "Baja"
    sig = c.rank_signals(out)
    assert (sig.prob.between(0.55, 0.92)).all()
    assert not {"ft.ou.0.5.over", "ft.ou.0.5.under"} <= set(sig.market_key)
    assert sig.p05.is_monotonic_decreasing
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_confidence.py -v`

- [ ] **Step 3: Implementar `analysis/confidence.py`**. `compute_all_markets` debe correr en < 50 ms para que 400 bootstraps queden bajo 20 s: evitar pandas dentro del bucle (usar numpy sobre arrays extraídos una vez).

- [ ] **Step 4: Correr y ver pasar** — Expected: 3 passed.

- [ ] **Step 5: Commit** — `git commit -m "feat(analysis): long market table, bootstrap intervals, confidence tiers and signal ranking"`

---

### Task 14: Jugadores por 90 minutos y props

**Files:**
- Create: `analysis/players.py`
- Test: `tests/test_players.py`

**Interfaces:**
- Consumes: `loaders.load_players` DataFrame (`player_id, player_name, team_id, team_name, match_id, match_date, minutes_played, is_starter, goals, assists, total_shots, shots_on_target, xg, key_passes, fouls_committed, yellow_cards, red_cards, position_name, rating`).
- Produces:
  - `PER90 = ["total_shots", "shots_on_target", "goals", "xg", "key_passes", "fouls_committed", "yellow_cards"]`.
  - `player_rates(df: pd.DataFrame, half_life: float = 6.0, unavailable_ids: set[int] | None = None, probable_ids: set[int] | None = None) -> pd.DataFrame`: una fila por jugador con `player_name, team_name, position (POR/DEF/MED/DEL desde position_name, "—" si NULL), apps, starts, minutes, <m>_p90` para cada `PER90` (suma ponderada por recencia / minutos ponderados × 90; NaN si minutos 0), `expected_minutes` (media ponderada por recencia de minutos en las últimas 5 apariciones), `recent_absent` (no apareció o 0 minutos en los 2 partidos más recientes del equipo), `available` (`False` si en `unavailable_ids`), `probable_starter`, `rating_mean`, `p_sot_1, p_sot_2, p_goal, p_foul_1, p_foul_2, p_card` con `λ = rate_p90 × expected_minutes / 90` y Poisson (`P(≥1) = 1 − e^−λ`, `P(≥2) = 1 − e^−λ(1 + λ)`); NaN en props si `apps < 2`. Orden: disponibles primero, luego `shots_on_target_p90` descendente.
  - `position_label(position_name: str | None) -> str`.
  - `shots_for_map(shots: pd.DataFrame, team_id: int | None = None, player_id: int | None = None) -> pd.DataFrame` con `size = 6 + 40 * xg`, `category` ∈ {"Gol", "Atajado", "Bloqueado", "Fallado", "Poste", "Otro"}.

- [ ] **Step 1: Tests**

```python
# tests/test_players.py
import numpy as np, pandas as pd
from analysis import players as pl

def _df():
    dates = pd.to_datetime(["2026-11-01", "2026-11-08", "2026-11-15"])
    rows = []
    for i, d in enumerate(dates):
        rows.append(dict(player_id=1, player_name="Vini", team_id=131, team_name="RM", match_id=i, match_date=d, minutes_played=90, is_starter=1, goals=1, assists=0, total_shots=4, shots_on_target=2, xg=0.5, key_passes=1, fouls_committed=1, yellow_cards=0, red_cards=0, position_name="Delantero", rating=8.0))
        rows.append(dict(player_id=2, player_name="Sub", team_id=131, team_name="RM", match_id=i, match_date=d, minutes_played=0 if i > 0 else 10, is_starter=0, goals=0, assists=0, total_shots=0, shots_on_target=0, xg=0.0, key_passes=0, fouls_committed=0, yellow_cards=0, red_cards=0, position_name=None, rating=None))
    return pd.DataFrame(rows)

def test_per90_and_props():
    out = pl.player_rates(_df()).set_index("player_name")
    v = out.loc["Vini"]
    assert abs(v.shots_on_target_p90 - 2.0) < 1e-9 and v.position == "DEL" and v.apps == 3
    assert abs(v.p_sot_1 - (1 - np.exp(-2.0))) < 1e-9 and abs(v.expected_minutes - 90) < 1e-9

def test_zero_minutes_and_recent_absent():
    out = pl.player_rates(_df()).set_index("player_name")
    s = out.loc["Sub"]
    assert s.recent_absent and s.position == "—" and np.isnan(s.shots_on_target_p90) or s.shots_on_target_p90 == 0.0
    assert not np.isinf(out.filter(like="_p90").fillna(0).to_numpy()).any()

def test_unavailable_sorted_last():
    out = pl.player_rates(_df(), unavailable_ids={1})
    assert out.iloc[-1].player_name == "Vini" and out.iloc[-1].available is np.False_
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_players.py -v`

- [ ] **Step 3: Implementar `analysis/players.py`**.

- [ ] **Step 4: Correr y ver pasar** — Expected: 3 passed.

- [ ] **Step 5: Commit** — `git commit -m "feat(analysis): per-90 player rates, availability and props"`

---

### Task 15: Información del partido a analizar (árbitro, bajas, alineación)

**Files:**
- Create: `analysis/match_info.py`
- Test: `tests/test_match_info.py`

**Interfaces:**
- Produces:
  - `fetch_game_detail(game_id: int, timeout: float = 12.0) -> dict | None` (JSON completo del endpoint `game/?gameId=`).
  - `parse_match_info(game_json: dict) -> dict`: `{"game_id", "competition", "start_time" (ISO str), "venue": str|None, "referee": str|None, "home": {"team_id", "name", "is_probable": bool, "formation": str|None, "starting": [names], "missing": [{"name","position","reason","expected_return"}], "doubtful": [...]}, "away": {...}, "has_lineups": bool}`. Nombres vía `game["members"]` (id → name); `position` = `position.name`; `reason`/`expected_return` de `injury` (None si falta).
  - `unavailable_player_ids(info: dict) -> set[int]`; `probable_starter_ids(info: dict) -> set[int]` (requiere mantener ids dentro de `info["home"]["_ids"]` por categoría).

- [ ] **Step 1: Tests**

```python
# tests/test_match_info.py
from analysis import match_info as mi

def test_parse_scheduled_match(fixture_json):
    info = mi.parse_match_info(fixture_json("game_4732607_scheduled.json"))
    assert info["referee"] == "Mario Di Loreto" and info["venue"] == "Stadio Comunale Luigi Ferraris"
    assert info["home"]["name"] == "Genoa" and info["home"]["is_probable"] is True and len(info["home"]["starting"]) == 11
    names = {m["name"] for m in info["home"]["missing"]}
    assert {"Leo Oestigaard", "Lorenzo Colombo"} <= names
    oest = next(m for m in info["home"]["missing"] if m["name"] == "Leo Oestigaard")
    assert oest["position"] == "Defensor" and oest["reason"] == "Virus"
    assert {d["name"] for d in info["away"]["doubtful"]} == {"Ricardo Rodriguez"}
    assert 13854543 in mi.unavailable_player_ids(info) and len(mi.probable_starter_ids(info)) == 22

def test_parse_match_without_lineups(fixture_json):
    info = mi.parse_match_info(fixture_json("game_4788258_general_friendly.json"))
    assert info["has_lineups"] is False and info["referee"] is None and info["home"]["missing"] == []
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_match_info.py -v`

- [ ] **Step 3: Implementar `analysis/match_info.py`**.

- [ ] **Step 4: Correr y ver pasar** — Expected: 2 passed.

- [ ] **Step 5: Commit** — `git commit -m "feat(analysis): referee, missing players and probable lineup from match JSON"`

---

### Task 16: Orquestador `run_analysis`

**Files:**
- Create: `analysis/pipeline.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: todo lo anterior.
- Produces:
  - `class InsufficientDataError(Exception)` con atributo `team_name`.
  - `@dataclass AnalysisSettings: n_matches: int = 10; half_life: float = 6.0; outlier_mode: str = "atenuar"; adjust_strength: bool = True; rho: float = -0.10; bootstrap_b: int = 400; exclude_match_id: int | None = None`.
  - `@dataclass TeamBlock: team_id: int; name: str; sample: pd.DataFrame` (con flags, `out_*`, `w_ctx`, `w_out`, `w`, `w_counts`, `rest_days`, `gf_adj`... ), `n_eff: float; n_available: int; empirical: dict`.
  - `@dataclass AnalysisResult: home: TeamBlock; away: TeamBlock; settings: AnalysisSettings; markets: pd.DataFrame; signals: pd.DataFrame; aux: dict; strengths: pd.DataFrame; strength_used: bool; strength_coverage: float; players: pd.DataFrame; shots: pd.DataFrame; events: pd.DataFrame; match_info: dict | None; referee_history: dict | None; parlays: dict; outliers_home: pd.DataFrame; outliers_away: pd.DataFrame; warnings: list[str]; generated_at: datetime`.
  - `build_weights(sample: pd.DataFrame, analyzing_home: bool, settings: AnalysisSettings) -> pd.DataFrame` con las columnas de `confidence.WEIGHT_COLUMNS`: `w = w_ctx × w_out`; `w_counts = w × (0 si stats_missing)`; `w_goals = min(metric_weight(goals_for), metric_weight(goals_against))`; `w_xg` igual con `xg_for/xg_against`; `w_sot/w_shots/w_corners/w_fouls/w_cards` = `metric_weight` de la columna `_for` de cada familia sobre `w_counts`.
  - `run_analysis(home_id: int, away_id: int, home_name: str, away_name: str, settings: AnalysisSettings, game_json: dict | None = None, fixture_date: datetime | None = None, strength_fetcher=None, progress_cb=None) -> AnalysisResult`. Orden: cargar muestras (`InsufficientDataError` si alguna está vacía) → eventos → flags → pesos de contexto → pesos de atípico → `build_weights` → fuerza de rivales (si `adjust_strength`; `strength_used = coverage >= 0.7`) → `compute_all_markets` + bootstrap + `attach_confidence` + `rank_signals` → presets → jugadores (con bajas de `match_info`) → tiros → advertencias (`"Muestra de <equipo>: X de N partidos"` si X < N; `"Sin xG en ..."` si variante xg ausente; `"Sin datos de fuerza para K rivales"`; `"Sin información de bajas"`; `"Estadísticas faltantes en K partidos"`).

- [ ] **Step 1: Tests**

```python
# tests/test_pipeline.py
import pytest, pandas as pd
from tests.test_silver_to_gold import _gold

def test_run_analysis_degrades_with_one_match(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.pipeline import run_analysis, AnalysisSettings
    res = run_analysis(154, 131, "Real Sociedad", "Real Madrid", AnalysisSettings(n_matches=10, bootstrap_b=20),
                       game_json=fixture_json("game_4732607_scheduled.json"), strength_fetcher=lambda tid: [])
    assert any("1 de 10" in w for w in res.warnings)
    assert (res.markets[res.markets.variant == "mezcla"].tier == "Baja").all()
    assert isinstance(res.signals, pd.DataFrame) and {"market_key", "prob", "p05", "p95", "tier"} <= set(res.signals.columns)
    assert res.strength_used is False and res.match_info["referee"] == "Mario Di Loreto"
    assert "Real Sociedad" in res.home.sample.team_name.tolist()

def test_run_analysis_raises_when_no_data(fresh_dbs):
    from analysis.pipeline import run_analysis, AnalysisSettings, InsufficientDataError
    with pytest.raises(InsufficientDataError) as e:
        run_analysis(1, 2, "Nadie", "Ninguno", AnalysisSettings(), strength_fetcher=lambda tid: [])
    assert e.value.team_name == "Nadie"
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_pipeline.py -v`

- [ ] **Step 3: Implementar `analysis/pipeline.py`**.

- [ ] **Step 4: Correr y ver pasar** — Expected: 2 passed, y toda la suite verde.

- [ ] **Step 5: Commit** — `git commit -m "feat(analysis): run_analysis orchestrator with AnalysisResult"`

---

### Task 17: Dossier IA (Markdown, JSON, ZIP)

**Files:**
- Create: `analysis/dossier.py`
- Test: `tests/test_dossier.py`

**Interfaces:**
- Produces:
  - `sanitize_filename(s: str) -> str` (NFKD → ASCII, no alfanumérico → `_`, colapsa `_`, recorta a 40).
  - `dossier_filenames(result) -> dict` → `{"md": "dossier_<local>_vs_<visitante>_<YYYYMMDD>.md", "json": "...json", "zip": "datos_<...>.zip"}`.
  - `build_markdown(result) -> str` con las 12 secciones del spec 7.10 en ese orden, encabezados `##`, tablas Markdown, prompt sugerido en bloque de cita al inicio.
  - `build_json(result) -> dict` con claves de nivel superior `match, lineups, signals, teams, opponent_strength, outliers, methodology, markets, players, warnings, _meta` (`_meta` lleva `generated_at`, `settings`, `schema_version`); los IDs solo bajo `_ids`.
  - `build_zip(result) -> bytes` con `partidos_equipo.csv, jugadores.csv, tiros.csv, eventos.csv, mercados.csv, senales.csv, fuerza_rivales.csv` más el `.md` y el `.json`. CSVs con `encoding="utf-8-sig"`, columnas de nombres y sin columnas `*_id` ni `date_key`.

- [ ] **Step 1: Tests**

```python
# tests/test_dossier.py
import io, json, re, zipfile
from tests.test_silver_to_gold import _gold

def _result(fixture_json, fresh_dbs):
    _gold(fixture_json, fresh_dbs)
    from analysis.pipeline import run_analysis, AnalysisSettings
    return run_analysis(154, 131, "Real Sociedad", "Real Madrid", AnalysisSettings(bootstrap_b=20),
                        game_json=fixture_json("game_4732607_scheduled.json"), strength_fetcher=lambda tid: [])

def test_sanitize():
    from analysis.dossier import sanitize_filename
    assert sanitize_filename("Alavés") == "Alaves" and sanitize_filename("Atlético/Madrid B") == "Atletico_Madrid_B"

def test_markdown_has_sections_and_no_ids(fixture_json, fresh_dbs):
    from analysis.dossier import build_markdown
    md = build_markdown(_result(fixture_json, fresh_dbs))
    for h in ["## Partido", "## Bajas", "## Resumen de señales", "## Contexto", "## Fuerza de rivales", "## Atípicos", "## Metodología", "## Mercados", "## Jugadores", "## Advertencias", "## Glosario"]:
        assert h in md
    table_lines = [l for l in md.splitlines() if l.startswith("|")]
    assert table_lines and not any(re.search(r"\b\d{5,}\b", l) for l in table_lines)
    assert "Real Sociedad" in md and "Mario Di Loreto" in md

def test_json_and_zip(fixture_json, fresh_dbs):
    from analysis.dossier import build_json, build_zip, dossier_filenames
    res = _result(fixture_json, fresh_dbs)
    j = build_json(res)
    assert set(j) == {"match", "lineups", "signals", "teams", "opponent_strength", "outliers", "methodology", "markets", "players", "warnings", "_meta"}
    json.dumps(j)
    z = zipfile.ZipFile(io.BytesIO(build_zip(res)))
    names = set(z.namelist())
    assert {"partidos_equipo.csv", "jugadores.csv", "tiros.csv", "eventos.csv", "mercados.csv", "senales.csv", "fuerza_rivales.csv"} <= names
    assert dossier_filenames(res)["md"].startswith("dossier_Real_Sociedad_vs_Real_Madrid_")
    header = z.read("partidos_equipo.csv").decode("utf-8-sig").splitlines()[0]
    assert "opponent_name" in header and "team_id" not in header and "date_key" not in header
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_dossier.py -v`

- [ ] **Step 3: Implementar `analysis/dossier.py`**. Prompt sugerido literal: "Actúa como analista cuantitativo de fútbol. Usa solo los datos de este documento. Señala la incertidumbre de cada conclusión. No inventes cuotas ni datos externos."

- [ ] **Step 4: Correr y ver pasar** — Expected: 3 passed.

- [ ] **Step 5: Commit** — `git commit -m "feat(analysis): AI dossier in markdown, json and zip"`

---

### Task 18: Tema, componentes y constructores de gráficos

**Files:**
- Create: `ui/__init__.py`, `ui/theme.py`, `ui/components.py`, `ui/charts.py`
- Test: `tests/test_charts.py`

**Interfaces:**
- Produces (`ui/theme.py`): `HOME = "#2563EB"`, `AWAY = "#EA580C"`, `OUTLIER = "#DC2626"`, `NEUTRAL = "#94A3B8"`, `TIER_COLORS = {"Alta": "#15803D", "Media": "#CA8A04", "Baja": "#94A3B8"}`, `base_layout(fig: go.Figure, height: int = 340) -> go.Figure`, `fmt_pct(p: float) -> str` ("61.3%"), `fmt_odd(p: float) -> str`.
- Produces (`ui/components.py`, importa streamlit): `kpi_tile(label: str, value: str | None, sub: str = "", accent: str = NEUTRAL)` (si `value is None` → tile "Sin datos suficientes"), `tier_badge(tier: str) -> str` (HTML), `names_table(df: pd.DataFrame, columns: dict[str, str])` (renombra y oculta `*_id`), `warning_list(warnings: list[str])`.
- Produces (`ui/charts.py`, solo plotly): `fig_timeline(sample: pd.DataFrame, team_name: str, color: str) -> go.Figure` (barras GF arriba, GA abajo, líneas xG, media móvil ponderada con `w_ctx`, símbolos por tier, borde `OUTLIER` en `is_outlier_match`, hover con `opponent_name`, `competition_short`, sede y `flag_reasons`); `fig_distributions(home: pd.DataFrame, away: pd.DataFrame, home_name, away_name) -> go.Figure`; `fig_radar(home_stats: dict, away_stats: dict, home_name, away_name) -> go.Figure`; `fig_market_bars(signals: pd.DataFrame) -> go.Figure` (barras horizontales `prob` con error `p05/p95`, color por `tier`); `fig_score_matrix(mat: np.ndarray, home_name, away_name, max_show: int = 6) -> go.Figure`; `fig_goal_minutes(events: pd.DataFrame, team_id: int, team_name: str) -> go.Figure`; `fig_shot_map(shots: pd.DataFrame) -> go.Figure` (media cancha con `layout.shapes`, `line` 0–100 en eje y, `side` 0–100 en eje x); `fig_opponent_scatter(home: pd.DataFrame, away: pd.DataFrame, strengths: pd.DataFrame, home_name, away_name) -> go.Figure`; `fig_rest_days(sample: pd.DataFrame, team_name: str, color: str) -> go.Figure`.

- [ ] **Step 1: Tests**

```python
# tests/test_charts.py
import numpy as np, pandas as pd, plotly.graph_objects as go
from ui import charts, theme

def _sample():
    return pd.DataFrame({"match_date": pd.to_datetime(["2026-11-01", "2026-11-08", "2026-11-15"]), "opponent_name": ["A", "B", "C"], "competition_short": ["L", "L", "C"], "competition_tier": [1, 1, 2],
                         "is_home": [1, 0, 1], "goals_for": [2, 0, 5], "goals_against": [1, 1, 0], "xg_for": [1.5, 0.8, 2.1], "xg_against": [1.0, 1.2, 0.4],
                         "is_outlier_match": [False, False, True], "flag_reasons": ["", "", "Diferencia de 4 o más goles"], "w_ctx": [0.7, 0.85, 1.0], "rest_days": [np.nan, 7, 7]})

def test_timeline_marks_outliers():
    fig = charts.fig_timeline(_sample(), "Equipo", theme.HOME)
    assert isinstance(fig, go.Figure) and len(fig.data) >= 4
    outl = [t for t in fig.data if getattr(t, "name", "") == "Atípico"]
    assert outl and len(outl[0].x) == 1

def test_market_bars_and_shot_map():
    sig = pd.DataFrame({"label": ["Gana H", "Over 2.5"], "prob": [0.62, 0.58], "p05": [0.5, 0.45], "p95": [0.72, 0.7], "tier": ["Media", "Baja"], "family": ["resultado", "goles"]})
    fig = charts.fig_market_bars(sig)
    assert fig.data[0].error_x is not None
    shots = pd.DataFrame({"position_x": [85.0], "position_y": [50.0], "xg": [0.3], "category": ["Gol"], "player_name": ["X"], "minute": [10], "opponent_name": ["Y"], "xgot": [0.5], "body_part": ["Pie derecho"]})
    fig2 = charts.fig_shot_map(shots)
    assert len(fig2.layout.shapes) >= 4 and len(fig2.data) >= 1

def test_fmt():
    assert theme.fmt_pct(0.6134) == "61.3%" and theme.fmt_odd(0.5) == "2.00"
```

- [ ] **Step 2: Correr y ver fallar** — Run: `uv run --python 3.12 pytest tests/test_charts.py -v`

- [ ] **Step 3: Implementar** `ui/theme.py`, `ui/charts.py`, `ui/components.py`.

- [ ] **Step 4: Correr y ver pasar** — Expected: 3 passed.

- [ ] **Step 5: Commit** — `git commit -m "feat(ui): theme, components and plotly chart builders"`

---

### Task 19: Páginas: resumen, rendimiento, contexto

**Files:**
- Create: `ui/page_overview.py`, `ui/page_form.py`, `ui/page_context.py`

**Interfaces:**
- Produces: `render_overview(result: AnalysisResult) -> None`: 5 tiles (`Señal más firme` = primera de `signals` con `fmt_pct(prob)` y badge, o `None`; `Goles esperados` = `lam_home + lam_away` mezcla FT con "H x.xx - y.yy A"; `Ambos marcan`; `Nivel general` = mediana de tiers; `Muestra` = "X y Y partidos"), luego `fig_market_bars(result.signals)` con filtros por `tier` y `family`, tabla de señales con `names_table`, y `warning_list`.
- `render_form(result) -> None`: dos `fig_timeline` (local azul, visitante naranja), `fig_distributions`, `fig_radar`, tabla `outlier_table` de cada equipo bajo "Partidos atípicos detectados", selector del modo mostrado como texto ("Modo actual: atenuar").
- `render_context(result) -> None`: bloque "Bajas, dudas y alineación probable" (dos columnas, tablas de nombres; "Sin información de bajas" si no hay), árbitro + historial, `fig_opponent_scatter` + tabla de rivales (nombre, competición corta, fuerza `gd_pg`, resultado, sede, peso `w`), `fig_rest_days` por equipo, cobertura de fuerza y si el ajuste se usó.

- [ ] **Step 1: Implementar las tres páginas** (sin test unitario; se cubren en el humo de la Tarea 21).

- [ ] **Step 2: Verificar importación**

Run: `uv run --python 3.12 python -c "import ui.page_overview, ui.page_form, ui.page_context; print('ok')"`
Expected: `ok`.

- [ ] **Step 3: Commit** — `git commit -m "feat(ui): overview, form and context pages"`

---

### Task 20: Páginas: mercados, props, jugadores, combinadas, exportación

**Files:**
- Create: `ui/page_markets.py`, `ui/page_props.py`, `ui/page_players.py`, `ui/page_parlays.py`, `ui/page_export.py`

**Interfaces:**
- `render_markets(result)`: tablas FT (1X2, DC/DNB, BTTS, O/U, totales por equipo, portería a cero) con `prob`, `p05–p95`, `fair_odd`, badge; columnas de variantes `goles`/`xg`/`empírico` en un expander "Acuerdo entre modelos"; 1T y 2T; `fig_score_matrix`; tabla HT/FT con etiquetas "Local/Empate/Visitante" por nombre; línea aclaratoria del marginal FT del conjunto.
- `render_props(result)`: por familia (tiros a puerta, remates, córners, faltas, tarjetas) tablas total/local/visitante con líneas y `tier` donde exista; cuantiles P05/P50/P95; roja; 1T solo si existe en `aux["counts"]["ht"]`.
- `render_players(result)`: filtro equipo, tabla `names_table` de `result.players` (props con `fmt_pct`), marca "no disponible" y "probable titular", `fig_shot_map` con filtros equipo/jugador, barras top 8 SOT p90 y goles vs xG.
- `render_parlays(result)`: presets `conservadora`/`equilibrada` (patas, prob conjunta, cuota justa, `exact` → texto "resuelta con probabilidad conjunta exacta" o "independencia asumida", nivel), constructor manual con `st.multiselect` sobre `markets` mezcla ranked y `joint_probability`.
- `render_export(result)`: tres `st.download_button` (`width="stretch"`) con `dossier_filenames`, `st.code(markdown, language="markdown")`, y la calculadora manual de cuota (EV y edge) tal como existe hoy, bajo un expander "Utilidad: comparar con una cuota que tengas".

- [ ] **Step 1: Implementar las cinco páginas.**

- [ ] **Step 2: Verificar importación**

Run: `uv run --python 3.12 python -c "import ui.page_markets, ui.page_props, ui.page_players, ui.page_parlays, ui.page_export; print('ok')"`
Expected: `ok`.

- [ ] **Step 3: Commit** — `git commit -m "feat(ui): markets, props, players, parlays and export pages"`

---

### Task 21: `app.py` orquestador y humo

**Files:**
- Rewrite: `app.py`
- Create: `tests/smoke_streamlit.py` (script, no pytest)

**Interfaces:**
- Consumes: `analysis.pipeline.run_analysis`, `analysis.loaders.existing_match_ids`, `analysis.strength.fetch_team_results`, `main.process_team_matches`, `main.finished_match_ids`, `transform.reprocess.needs_reprocess/reprocess_all_from_bronze`, `analysis.match_info.fetch_game_detail`, `ui.page_*`.
- Comportamiento:
  1. `st.set_page_config` + CSS (conservar estilos de tiles existentes, quitar los de parlays "Océano").
  2. `init_db()`; si `needs_reprocess()`: `st.status("Actualizando base de datos a la versión nueva...")` + barra con `reprocess_all_from_bronze(progress_cb)`.
  3. Auth: `get_credentials() -> tuple[str, str, bool]` (usuario, clave, `is_default`) con `try/except Exception` alrededor de `st.secrets`; si `is_default`, `st.warning("Credenciales por defecto activas. Configura secrets.")` en la pantalla de login y en la barra lateral.
  4. Barra lateral (solo tras elegir partido): `n_matches` slider 3–25 (default 10), `half_life` slider 3–12 (default 6), `outlier_mode` selectbox con etiquetas "Marcar", "Atenuar (recomendado)", "Excluir", `adjust_strength` toggle, botón "Reprocesar todo desde Bronze", botón "Forzar re-descarga".
  5. Cartelera y validación como hoy, con `event.selection.rows` y `width="stretch"`.
  6. Paso 3: `fetch_game_detail` cacheado 30 min (`@st.cache_data(ttl=1800)`); por equipo: `games = fetch_team_results(id)`; `wanted = finished_match_ids(games, n)`; `missing = set(wanted) - existing_match_ids(id)`; si `missing` o forzar → `process_team_matches(id, n, progress_callback, skip_match_ids=existing if not force else None, games=games)`; luego `compute_rolling_averages()`, `compute_dim_referee()`, `compute_competition_tiers()`, `generate_dim_date()` una vez si hubo descargas. `exclude_match_id = game_id` si el partido elegido está `Finalizado`.
  7. `run_analysis(...)` dentro de `try/except InsufficientDataError as e: st.error(f"Sin partidos disponibles para {e.team_name}."); st.stop()`.
  8. Tabs: "Resumen", "Rendimiento", "Contexto", "Goles y resultado", "Tiros, córners, faltas y tarjetas", "Jugadores", "Combinadas", "Exportar", cada uno llama a su `render_*`.
  9. Sin `importlib.reload`; sin imports de `analysis.probabilities` salvo `calculate_fair_odd`.

- [ ] **Step 1: Escribir `tests/smoke_streamlit.py`**: lanza `subprocess.Popen([sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true", "--server.port", "8599"], stdout=PIPE, stderr=STDOUT)`, espera 15 s, hace `urllib.request.urlopen("http://localhost:8599/_stcore/health")` y exige `b"ok"`, termina el proceso, y falla (`sys.exit(1)`) si la salida contiene `Traceback`.

- [ ] **Step 2: Reescribir `app.py`.**

- [ ] **Step 3: Correr humo**

Run: `uv run --python 3.12 python tests/smoke_streamlit.py`
Expected: imprime `SMOKE OK` y sale con código 0.

- [ ] **Step 4: Suite completa**

Run: `uv run --python 3.12 pytest -q`
Expected: todo passed.

- [ ] **Step 5: Commit** — `git commit -m "feat(app): thin orchestrator with sidebar settings, incremental download and new pages"`

---

### Task 22: Limpieza, dependencias, documentación y entrega

**Files:**
- Delete: `analysis/shot_map.py`, `analysis/player_heatmap.py`
- Modify: `analysis/probabilities.py` (dejar solo las 3 funciones), `requirements.txt`, `pyproject.toml`, `README.md`, `DATA_DICTIONARY.md`, `.gitignore`

- [ ] **Step 1: Recortar `analysis/probabilities.py`** y verificar que nada lo importa salvo lo permitido:

Run: `grep -rn "from analysis.probabilities import\|analysis.probabilities" --include=*.py . | grep -v "^./.venv"`
Expected: solo `app.py` (o `ui/page_export.py`) importando `calculate_fair_odd`, y `analysis/models.py` importando `poisson_pmf`/`dixon_coles_tau` si los usa.

- [ ] **Step 2: Dependencias**

`requirements.txt`:
```
streamlit>=1.49,<2
pandas>=2.2,<4
numpy>=1.26,<3
scipy>=1.11
requests>=2.31
sqlalchemy>=2.0,<3
plotly>=5.18
openpyxl>=3.1
```
`pyproject.toml` `dependencies` igual a esa lista más `pyodbc>=5.3.0`; quitar matplotlib, mplsoccer, mplcursors. `.gitignore` añade `.venv/`, `tests/_tmp/`.

- [ ] **Step 3: Documentación**: `README.md` describe la app nueva (pestañas, modos de atípicos, pesos, dossier, reprocesamiento), y `DATA_DICTIONARY.md` añade `fact_shot`, `fact_event`, `dim_team_strength`, `meta_info` y las columnas nuevas. Quitar menciones a Monte Carlo, "+EV", Kelly y "Océano".

- [ ] **Step 4: Suite y humo finales**

Run: `uv run --python 3.12 pytest -q && uv run --python 3.12 python tests/smoke_streamlit.py`
Expected: todo passed y `SMOKE OK`.

- [ ] **Step 5: Commit y ZIP de entrega**

```bash
git add -A
git commit -m "chore: trim legacy modules, align dependencies, update docs"
cd ..
python -c "import shutil; shutil.make_archive('../football_etl_pipeline-mejorado', 'zip', 'football_etl_pipeline-main')"
```
Antes de empaquetar, excluir `.venv/`, `data/`, `__pycache__/`, `tests/_tmp/` y `.git/` (usar `git archive -o ../football_etl_pipeline-mejorado.zip HEAD` desde la raíz del repo en lugar de `shutil` si git está disponible).

Expected: existe `C:\Users\adato\OneDrive\Desktop\Sebastian\football_etl_pipeline-mejorado.zip`.
