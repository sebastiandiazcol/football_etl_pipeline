# Multideporte Fase 1 (datos NBA/NHL + inicio por deporte) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Descargar de 365scores todos los datos de NBA y NHL a Bronze, normalizarlos en Silver, derivar tablas Gold listas para los modelos de la Fase 2, y abrir la app con una pantalla de inicio Fútbol / Baloncesto / Hockey que lleva a la cartelera y a la vista del partido de cada deporte.

**Architecture:** Paquete nuevo `sports/` independiente de fútbol: configuración TOML por deporte, cliente HTTP pausado, bases SQLite propias por deporte (`data/<sport>/bronze.db|silver.db|gold.db`), Bronze append-only con el JSON crudo de cada endpoint, Silver en formato largo (toda estadística entra, sin lista cerrada), Gold por deporte reconstruido con pandas desde Silver. `app.py` solo gana un enrutador por deporte; el flujo de fútbol no cambia.

**Tech Stack:** Python 3.12, Streamlit ≥ 1.49, pandas, SQLAlchemy/SQLite, requests, `tomllib` (stdlib), `zoneinfo`, pytest. Sin dependencias nuevas.

**Spec:** `docs/superpowers/specs/2026-12-18-multideporte-nba-nhl-design.md` (secciones 2 y 3 tienen los campos reales de la API).

## Global Constraints

- Pruebas: `.venv/Scripts/python -m pytest -q` (Git Bash). Base: 373 passed. Las pruebas de fútbol no se tocan y siguen verdes.
- Sin red en pruebas: fixtures en `tests/fixtures/sports/` y clientes inyectados.
- Dato faltante = `None`/NULL, nunca 0. Un texto que no se puede leer también es NULL.
- No inventar campos: todo nombre de campo sale de la sección 2 del spec o de los fixtures.
- Todo parámetro (ids, filtros, pausa, temporadas, minutos por período, tipos de etapa) vive en `config/sports/<sport>.toml`, nunca en el código.
- Red: `User-Agent` de navegador, timeout 20 s, pausa mínima entre peticiones de la configuración, parada inmediata ante 403 o 429 (`StopRun`), tope de peticiones por ejecución, reintento único ante error 5xx o de conexión.
- Textos de la interfaz en español; identificadores en inglés. `width="stretch"` en Streamlit.
- `data/**/*.db` queda fuera de git.
- Commit al final de cada tarea solo con sus archivos, rama `oceanos-azules`, mensaje en inglés con la línea `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. No hacer push sin permiso del usuario.

## Review Focus

1. Partido NBA con prórroga o NHL que termina en penales: el resultado reglamentario y el final deben diferir y quedar marcados (`went_ot`, `went_so`); los penales no suman goles a los totales de tiempo reglamentario. Pruebas en Task 5 y Task 7.
2. Estadística con formato inesperado («-», vacío, «12/0», «—») o presente para un solo equipo: NULL en ese lado, sin excepción y sin 0. Prueba en Task 5.
3. Relanzar la descarga a mitad de camino (corte de red, 429): lo ya descargado no se vuelve a pedir y Silver/Gold quedan coherentes. Prueba en Task 8.
4. Jugador con nombre con tilde, apóstrofe o sufijo («Luka Dončić», «D'Angelo Russell», «Jaren Jackson Jr.», «Marvin Bagley III») contra la versión de la casa de apuestas: cruza; uno que no cruza queda listado, nunca descartado en silencio. Prueba en Task 4.
5. Partido de pretemporada o con `stageNum` sin mapear: entra a Bronze/Silver/Gold pero con `in_model = False`; nunca se cuela en las medias. Prueba en Task 6.

---

### Task 1: Configuración por deporte y fixtures

**Files:**
- Create: `config/sports/nba.toml`, `config/sports/nhl.toml`, `sports/__init__.py`, `sports/config.py`
- Create: `tests/fixtures/sports/` copiando desde `C:\Users\adato\AppData\Local\Temp\claude\s\778914377067\scratchpad\probe_data\`: `NBA_4812554_game.json`, `NBA_4812554_stats.json`, `NBA_4812554_pbp.json`, `NBA_OT_4812441_game.json`, `NBA_results_1311.json`, `NHL_4774892_game.json`, `NHL_4774892_stats.json`, `NHL_4774892_pbp.json`, `NHL_SO_4774877_game.json`, `NHL_sched_4774904_game.json`, `comp103_results.json`, `allscores_sport2.json` (renombrado `allscores_nba.json`), `allscores_sport4_today.json` (renombrado `allscores_nhl.json`)
- Modify: `.gitignore` (añadir `data/**/*.db`)
- Test: `tests/test_sports_config.py`

**Interfaces:**
- Produces: `SportConfig` (dataclass congelada) con campos `key: str` ("nba"/"nhl"), `label: str`, `sport_id: int`, `competition_ids: tuple[int, ...]`, `stats_filters: dict[str, int | None]` (período → filterId; `"full": None`), `stage_types: dict[int, str]`, `model_types: tuple[str, ...]`, `regulation_periods: int`, `period_minutes: float`, `ot_minutes: float`, `timezone: str`, `pause_s: float`, `ui_pause_s: float`, `max_requests: int`, `seasons_back: int`, `kambi_path: str`; `load_sport(key: str) -> SportConfig`; `SPORTS: tuple[str, ...] = ("nba", "nhl")`.

- [ ] **Step 1: Write the failing test**

```python
def test_nba_config_values():
    from sports.config import load_sport
    c = load_sport("nba")
    assert (c.sport_id, c.competition_ids, c.regulation_periods, c.period_minutes, c.ot_minutes) == (2, (103,), 4, 12.0, 5.0)
    assert c.stats_filters == {"full": None, "q1": 16, "q2": 17, "q3": 18, "q4": 19}
    assert c.stage_types == {1: "pretemporada", 2: "regular"} and c.model_types == ("regular", "play_in", "playoffs")
    assert c.timezone == "America/Bogota" and c.seasons_back == 2 and c.kambi_path == "basketball/nba"

def test_nhl_config_values():
    from sports.config import load_sport
    c = load_sport("nhl")
    assert (c.sport_id, c.competition_ids, c.regulation_periods, c.period_minutes, c.ot_minutes) == (4, (366,), 3, 20.0, 5.0)
    assert c.stats_filters == {"full": None} and c.kambi_path == "ice_hockey/nhl"

def test_unknown_sport_raises():
    import pytest
    from sports.config import load_sport
    with pytest.raises(ValueError):
        load_sport("cricket")
```

- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest -q tests/test_sports_config.py` → FAIL (`No module named 'sports'`).
- [ ] **Step 3: Write the TOML files and `load_sport`.** Valores: `pause_s = 2.0`, `ui_pause_s = 0.6`, `max_requests = 3000`, `label` «Baloncesto · NBA» / «Hockey · NHL». `stage_types` en TOML como tabla con claves texto (`"1" = "pretemporada"`) convertidas a `int`. Leer con `tomllib` desde `config/sports/<key>.toml` relativo a la raíz del repo.
- [ ] **Step 4: Run** the test → PASS. Copia los fixtures listados y añade la línea a `.gitignore`.
- [ ] **Step 5: Commit** `feat(sports): per-sport TOML config for NBA and NHL plus API fixtures`.

---

### Task 2: Cliente HTTP pausado

**Files:**
- Create: `sports/http.py`
- Test: `tests/test_sports_http.py`

**Interfaces:**
- Produces: `class StopRun(RuntimeError)`; `class ApiClient(pause_s: float, max_requests: int, session=None, sleep=time.sleep, clock=time.monotonic)` con `get_json(url: str, params: dict | None = None) -> tuple[int, dict | None]` (código HTTP y JSON; `None` si no es 200 o no es JSON) y atributo `count: int`. `BASE = "https://webws.365scores.com/web"`, `BASE_PARAMS = {"appTypeId": 5, "langId": 14, "timezoneName": "America/Bogota"}`.

- [ ] **Step 1: Write the failing tests** con una sesión falsa (objeto con `get(url, params, headers, timeout)` que devuelve respuestas programadas) y `sleep`/`clock` falsos:
  - `test_stops_on_429`: la segunda respuesta es 429 → `get_json` lanza `StopRun`; `count == 2`.
  - `test_respects_pause`: dos llamadas seguidas con `clock` fijo → `sleep` recibe un valor ≥ `pause_s`.
  - `test_retries_once_on_500`: respuestas 500 y luego 200 con `{"a": 1}` → devuelve `(200, {"a": 1})`, `count == 2`.
  - `test_max_requests`: `max_requests=1`, segunda llamada → `StopRun`.
  - `test_non_json_returns_none`: 200 con cuerpo no JSON → `(200, None)`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest -q tests/test_sports_http.py` → FAIL.
- [ ] **Step 3: Implement `ApiClient`** (pausa = `pause_s` + aleatorio en `[0, pause_s/2]` menos el tiempo transcurrido; el aleatorio se inyecta como `jitter=random.uniform` para que la prueba lo fije a 0).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(sports): throttled API client that stops on 403/429`.

---

### Task 3: Bases por deporte y tablas

**Files:**
- Create: `sports/storage.py`, `sports/models.py`
- Test: `tests/test_sports_storage.py`

**Interfaces:**
- Consumes: `load_sport`, `SPORTS` (Task 1); `db.migrations._add_missing_columns(engine, base)` (existente).
- Produces: `get_engines(sport: str) -> SportEngines` (dataclass `bronze`, `silver`, `gold`: `sqlalchemy.Engine`), cacheado por deporte; las rutas son `<FOOTBALL_DATA_DIR o data>/<sport>/{bronze,silver,gold}.db`. `ensure_sport_schema(sport: str) -> None` (crea tablas y columnas faltantes en Bronze y Silver). `reset_engines() -> None` para pruebas.
- Tablas (`sports/models.py`, bases `SportBronze`, `SportSilver`; Gold no tiene ORM, lo escribe pandas):
  - Bronze `raw_payload`: `id` PK, `game_id` int nullable índice, `endpoint` str (`game`, `stats_full`, `stats_q1`…, `pbp`, `list`, `allscores`), `url` str, `params_json` str, `status_code` int, `raw_json` text, `fetched_at` datetime UTC.
  - Silver `game`: `game_id` PK, `competition_id`, `season_num`, `stage_num`, `game_type` str, `in_model` bool, `is_playoffs` bool, `start_utc` datetime, `start_local` str ISO con zona, `venue_name`, `attendance` int nullable, `home_id`, `away_id`, `status_group` int, `status_text`, `home_score` float nullable, `away_score` float nullable, `home_reg` float nullable, `away_reg` float nullable, `went_ot` bool, `ot_periods` int, `went_so` bool, `fetched_at`.
  - Silver `game_period`: (`game_id`, `period_key`) PK, `period_raw`, `home` float nullable, `away` float nullable.
  - Silver `team_stat`: (`game_id`, `team_id`, `period_key`, `stat_id`) PK, `stat_name`, `category`, `raw_value`, `num`, `made`, `attempted`, `pct` (todos float nullable).
  - Silver `player_stat`: (`game_id`, `player_id`, `stat_key`) PK, `team_id`, `athlete_id`, `status_text`, `position`, `formation`, `category_id`, `stat_name`, `raw_value`, `num`, `made`, `attempted`, `pct`, `seconds`.
  - Silver `availability`: `id` PK, `game_id`, `team_id`, `player_id`, `status_text`, `reason`, `expected_return`, `fetched_at` (hora de consulta; se acumula, no se pisa).
  - Silver `pbp_event`: (`game_id`, `event_id`) PK, `seq` int (orden cronológico, 0 = primer evento), `period`, `clock`, `type_name`, `type_id`, `competitor_num`, `player_ids` (JSON), `score_home`, `score_away`, `comment`, `strength` str nullable (`pp`/`sh`/None, NHL), `is_major` bool nullable.
  - Silver `shot_chart`: (`game_id`, `event_key`) PK, `competitor_num`, `player_id`, `clock`, `status`, `x` (`line`), `y` (`side`), `type`, `sub_type`.
  - Silver `game_event` (NHL `events`): (`game_id`, `order`) PK, `team_id`, `period_stage_id`, `game_minute`, `clock`, `player_id`, `extra_player_ids` JSON, `event_name`, `sub_type_name`.
  - Silver `team` (`team_id` PK, `name`, `short_name`, `normalized`), `player` (`player_id` PK, `athlete_id`, `team_id`, `name`, `short_name`, `normalized`, `jersey`), `alias` (`id` PK, `kind` "team"/"player", `entity_id`, `alias`, `normalized`, `source`).

- [ ] **Step 1: Write the failing test** `test_schema_per_sport`: con `FOOTBALL_DATA_DIR` de conftest, `ensure_sport_schema("nba")` crea `data/nba/bronze.db` y `silver.db` con las tablas listadas; las bases de fútbol (`01_bronze.db`) no ganan tablas nuevas; `ensure_sport_schema("nhl")` crea archivos distintos.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `sports/models.py` y `sports/storage.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(sports): per-sport SQLite bronze/silver schema`.

---

### Task 4: Identidad y alias

**Files:**
- Create: `sports/identity.py`
- Test: `tests/test_sports_identity.py`

**Interfaces:**
- Produces: `normalize_name(name: str) -> str`; `class NameIndex` con `add(entity_id: int, name: str, source: str = "api") -> None`, `resolve(name: str) -> int | None`, `unmatched() -> list[str]` (los nombres que no cruzaron, en orden de consulta, sin repetir). `load_index(silver_engine, kind: str) -> NameIndex` (carga `team`/`player` y `alias`).

- [ ] **Step 1: Write the failing tests**

```python
import pytest
from sports.identity import NameIndex, normalize_name

@pytest.mark.parametrize("a,b", [
    ("Luka Dončić", "Luka Doncic"), ("D'Angelo Russell", "DAngelo Russell"), ("D’Angelo Russell", "D'Angelo Russell"),
    ("Jaren Jackson Jr.", "Jaren Jackson"), ("Marvin Bagley III", "Marvin Bagley"), ("J.T. Miller", "JT Miller"),
    ("Alexis Lafrenière", "Alexis Lafreniere"), ("Karl-Anthony Towns", "Karl Anthony Towns"),
])
def test_normalize_equivalences(a, b):
    assert normalize_name(a) == normalize_name(b)

def test_index_resolves_alias_and_lists_unmatched():
    ix = NameIndex()
    ix.add(1, "Nikola Jokić"); ix.add(2, "Shai Gilgeous-Alexander"); ix.add(2, "SGA", source="kambi")
    assert ix.resolve("Nikola Jokic") == 1 and ix.resolve("SGA") == 2 and ix.resolve("shai gilgeous alexander") == 2
    assert ix.resolve("Unknown Guy") is None and ix.resolve("Unknown Guy") is None
    assert ix.unmatched() == ["Unknown Guy"]

def test_ambiguous_name_does_not_resolve():
    ix = NameIndex(); ix.add(1, "Jalen Williams"); ix.add(2, "Jalen Williams")
    assert ix.resolve("Jalen Williams") is None and ix.unmatched() == ["Jalen Williams"]
```

- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `normalize_name`: NFKD sin marcas diacríticas, minúsculas, apóstrofes rectos y curvos y puntos eliminados, guiones a espacio, sufijos finales `jr`, `sr`, `ii`, `iii`, `iv` eliminados, espacios colapsados. Un nombre normalizado con dos ids distintos es ambiguo y no resuelve.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(sports): name normalization and alias index with unmatched list`.

---

### Task 5: Bronze → Silver (común a los dos deportes)

**Files:**
- Create: `sports/values.py`, `sports/silver.py`
- Test: `tests/test_sports_silver.py`

**Interfaces:**
- Consumes: `SportConfig`, `get_engines`, `ensure_sport_schema`, `normalize_name`.
- Produces: `parse_stat_value(raw: str | None) -> ParsedValue` (dataclass `num`, `made`, `attempted`, `pct`, `seconds`, todos `float | None`); `game_to_silver(cfg: SportConfig, session, game_json: dict, stats_by_period: dict[str, dict | None], pbp_json: dict | None, fetched_at: datetime) -> int` (game_id; reemplaza las filas de ese partido salvo `availability`, que agrega); `rebuild_silver_from_bronze(cfg) -> int` (último payload de cada endpoint por partido).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("raw,exp", [
    ("39/85 (45.9%)", dict(made=39, attempted=85, pct=0.459)), ("1/6", dict(made=1, attempted=6, pct=None)),
    (".926", dict(num=0.926)), ("30", dict(num=30.0)), ("31:43", dict(seconds=1903.0)), ("60:00", dict(seconds=3600.0)),
    ("-", {}), ("", {}), (None, {}), ("—", {}), ("12/0", dict(made=12, attempted=0, pct=None)),
])
def test_parse_stat_value(raw, exp): ...   # los campos no listados en exp son None
```

  Con los fixtures (helper `_load_nba(session)` / `_load_nhl(session)` que llama a `game_to_silver`):
  - `test_nba_game_row`: juego 4812554 → `home_id 1311` (Charlotte Hornets), `away_id 1326`, `home_score 109`, `away_score 86`, `season_num 87`, `game_type "regular"`, `in_model True`, `venue_name "Spectrum Center"`, `attendance 16529`, `went_ot False`, `start_local` termina en `-05:00`, `start_utc == datetime(2026, 12, 17, 0, 0)`.
  - `test_nba_periods`: `game_period` q1 35–27, q2 13–20, q3 32–16, q4 29–23; no hay fila «Resultado».
  - `test_nba_ot_regulation_vs_final`: juego 4812441 → `went_ot True`, `ot_periods 1`, `home_reg 111`, `away_reg 111`, finales 118 y 114, período `ot1` 7–3.
  - `test_nhl_shootout`: juego 4774877 → `went_ot True`, `went_so True`, `home_reg 3`, `away_reg 3`, `home_score 4`, `away_score 3`, período `so` 2–1.
  - `test_team_stats_long`: Hornets `full` «Tiro de campo» made 39 / attempted 85 / pct 0.459; Clippers «Rebotes Ofensivos» num 11; NBA con `stats_by_period` para `q1` guarda filas con `period_key "q1"`.
  - `test_player_stats`: Brandon Miller (`player_id 67210274`) Minutos seconds 1903, Puntos 23, Triples made 1 attempted 9, Plus/Minus 14; NHL Joseph Woll Salvadas 25, Save % 0.926, Time On Ice 3600.
  - `test_availability_keeps_history`: cargar el mismo juego dos veces con `fetched_at` distintos → `availability` tiene el doble de filas; Clippers incluye Bradley Beal «Missing» «Knee» y Aaron Gordon «Doubtful» «Rest».
  - `test_pbp_chronological`: NBA `seq 0` es el primer evento (marcador 0–0, período 1) y el de mayor `seq` tiene marcador 109–86; NHL los goles con texto que empieza por «Superioridad numérica» o «Power play» → `strength "pp"`, «Inferioridad numérica» o «Shorthanded» → `"sh"`, el resto `None`.
  - `test_missing_stat_is_null`: quitar una estadística a un equipo en el JSON → ese equipo no tiene fila de esa estadística (no hay 0) y el otro sí.
  - `test_preseason_flag`: cambiar `stageNum` a 1 → `game_type "pretemporada"`, `in_model False`; a 9 → `"desconocido"`, `in_model False`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest -q tests/test_sports_silver.py` → FAIL.
- [ ] **Step 3: Implement.** Claves de período: nombres que empiezan por un dígito seguido de «C» → `q<n>`, `P<n>` → `p<n>`, `OT` → `ot1`, `OT<n>` → `ot<n>`, `Penalti` → `so`, «Resultado» se omite, cualquier otro → texto en minúsculas. `home_reg`/`away_reg` = suma de los `regulation_periods` primeros períodos (NULL si falta alguno). `player_stat.stat_key` = `f"{category_id}:{type}"` (en NHL el `type` se repite entre jugador y portero). `pbp_event.seq` se asigna invirtiendo el orden de `Messages`. `game_type` = `cfg.stage_types.get(stage_num, "desconocido")`; `in_model` = `game_type in cfg.model_types`; `is_playoffs` = `game_type == "playoffs"`. Los equipos y jugadores se insertan en `team`/`player` con `normalized`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(sports): bronze to silver for NBA and NHL (periods, OT/SO, team and player stats, injuries, play-by-play)`.

---

### Task 6: Gold NBA

**Files:**
- Create: `sports/basketball/__init__.py`, `sports/basketball/gold.py`
- Test: `tests/test_sports_gold_nba.py`

**Interfaces:**
- Consumes: Silver de Task 5.
- Produces: `build_nba_gold(cfg: SportConfig) -> dict[str, int]` (filas por tabla) que escribe con `to_sql(if_exists="replace")` en Gold:
  - `team_game` (una fila por equipo y partido): `game_id`, `team_id`, `opp_id`, `is_home`, `start_utc`, `season_num`, `game_type`, `in_model`, `is_playoffs`, `pts`, `opp_pts`, `pts_reg`, `went_ot`, `ot_periods`, `minutes` (= 5 × (48 + 5 × `ot_periods`)), `fgm`, `fga`, `fg3m`, `fg3a`, `ftm`, `fta`, `oreb`, `dreb`, `ast`, `stl`, `blk`, `tov`, `pf`, `poss`, `opp_poss`, `pace`, `off_rtg`, `def_rtg`, `net_rtg`, `efg`, `tov_pct`, `orb_pct`, `ft_rate`, `rest_days`, `b2b`, `three_in_four`, `q1..q4` (puntos por cuarto), `opp_q1..opp_q4`.
  - `player_game`: `game_id`, `team_id`, `player_id`, `name`, `started` (bool), `seconds`, `pts`, `reb`, `oreb`, `dreb`, `ast`, `stl`, `blk`, `tov`, `pf`, `fgm`, `fga`, `fg3m`, `fg3a`, `ftm`, `fta`, `plus_minus`, `usage` (NULL si faltan datos), `in_model`, `start_utc`.
- Fórmulas (fijas, documentadas en el docstring): `poss = fga − oreb + tov + 0.44 × fta`; `pace = 48 × (poss + opp_poss) / (2 × minutes / 5)`; `off_rtg = 100 × pts / ((poss + opp_poss) / 2)`; `def_rtg = 100 × opp_pts / ((poss + opp_poss) / 2)`; `efg = (fgm + 0.5 × fg3m) / fga`; `tov_pct = tov / (fga + 0.44 × fta + tov)`; `orb_pct = oreb / (oreb + opp_dreb)`; `ft_rate = ftm / fga`; `usage = 100 × ((fga + 0.44 × fta + tov) × (minutes / 5)) / (seconds / 60 × (team_fga + 0.44 × team_fta + team_tov))`. `rest_days` = días completos desde el partido anterior del mismo equipo (cualquier tipo, solo partidos anteriores; NULL para el primero); `b2b` = `rest_days == 0`; `three_in_four` = el equipo jugó 3 o más partidos en las 4 noches que terminan en esta (contando esta).

- [ ] **Step 1: Write the failing tests**
  - `test_four_factors_hornets`: 4812554 Hornets → `poss 92.36`, `opp_poss 95.24`, `pace 93.80`, `off_rtg 116.20`, `def_rtg 91.68`, `net_rtg 24.52`, `efg 0.5471`, `tov_pct 0.1384`, `orb_pct 0.3556`, `ft_rate 0.1882` (tolerancia 0.01), `q1 35`, `opp_q1 27`.
  - `test_ot_minutes`: 4812441 → `minutes 265`, `pts_reg 111`.
  - `test_rest_and_b2b_use_only_past`: tres partidos sintéticos del mismo equipo en días 1, 2 y 4 → `rest_days` None, 0, 1; `b2b` False, True, False; `three_in_four` del tercero True; agregar un partido futuro no cambia ninguna fila anterior.
  - `test_preseason_not_in_model`: partido con `stage_num 1` → fila presente con `in_model False`.
  - `test_player_usage_and_null`: Brandon Miller `seconds 1903`, `pts 23`, `fg3a 9`, `usage` entre 15 y 45; un jugador sin estadística de pérdidas → `tov` NULL y `usage` NULL.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** con pandas leyendo `game`, `game_period`, `team_stat` (`period_key "full"`), `player_stat`. Mapear por `stat_name` exacto: «Tiro de campo», «Triples», «Tiros Libres», «Rebotes Ofensivos», «Rebotes Defensivos», «Asistencias», «Robos», «Bloqueos», «Pérdida de balón», «FP», «Puntos», «Rebotes», «Minutos», «Plus/Minus». El mapeo va en `nba.toml` (`[stat_names]`), no en el código.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(nba): gold team_game and player_game with possessions, ratings, four factors and rest`.

---

### Task 7: Gold NHL

**Files:**
- Create: `sports/hockey/__init__.py`, `sports/hockey/gold.py`
- Test: `tests/test_sports_gold_nhl.py`

**Interfaces:**
- Consumes: Silver de Task 5; misma convención que Task 6 (`to_sql` replace, mapeo de nombres en `nhl.toml`).
- Produces: `build_nhl_gold(cfg: SportConfig) -> dict[str, int]` con:
  - `team_game`: `game_id`, `team_id`, `opp_id`, `is_home`, `start_utc`, `season_num`, `game_type`, `in_model`, `is_playoffs`, `goals_final`, `opp_goals_final`, `goals_reg`, `opp_goals_reg`, `went_ot`, `went_so`, `p1`, `p2`, `p3`, `opp_p1..opp_p3`, `sog`, `shots_against`, `attempts` (tiros a puerta + `Miss` del jugada a jugada + tiros propios bloqueados por el rival; NULL sin jugada a jugada), `pp_goals`, `pp_opps`, `sh_goals`, `ev_goals` (= `goals_reg` − `pp_goals` − `sh_goals`, NULL si falta alguno), `pim`, `penalties`, `hits`, `blocks`, `giveaways`, `takeaways`, `fo_won`, `fo_total`, `saves`, `save_pct`, `starting_goalie_id`, `goalie_pulled_s` (3600 − TOI del portero titular en partidos sin prórroga, si es > 0; NULL si no), `rest_days`, `b2b`.
  - `player_game`: `game_id`, `team_id`, `player_id`, `name`, `position`, `is_goalie`, `started`, `toi_s`, `goals`, `assists`, `points`, `sog`, `hits`, `blocks`, `pim`, `giveaways`, `takeaways`, `saves`, `shots_against`, `save_pct`, `in_model`, `start_utc`.

- [ ] **Step 1: Write the failing tests**
  - `test_flyers_rangers`: 4774892 Flyers (6420) → `goals_final 4`, `opp_goals_final 2`, `sog 30`, `shots_against 27`, `pp_goals 1`, `pp_opps 6`, `sh_goals 0`, `ev_goals 3`, `pim 21`, `hits 21`, `blocks 17`, `fo_won 24`, `fo_total 57`, `saves 25`, `save_pct 0.926`, `p1 2`, `opp_p3 2`; Rangers (6393) `pp_goals 2`, `goalie_pulled_s 131` (Dylan Garand 57:49).
  - `test_shootout_regulation`: 4774877 → `goals_reg 3`, `opp_goals_reg 3`, `went_so True`, `goals_final 4`.
  - `test_attempts_from_pbp`: con el jugada a jugada del fixture, `attempts` ≥ `sog` para los dos equipos; sin jugada a jugada → NULL.
  - `test_goalie_row`: Joseph Woll `is_goalie True`, `started True`, `toi_s 3600`, `saves 25`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `pp_opps` sale de «Power Play» `attempted`; `sh_goals` de «Short Handed Goals». Penales (`went_so`) nunca suman a `goals_reg` ni a períodos.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(nhl): gold team_game and player_game with regulation vs final, special teams, attempts and goalies`.

---

### Task 8: Extracción a Bronze y descarga de temporadas

**Files:**
- Create: `sports/extract.py`, `sports/gold.py` (despachador), `tools/sport_backfill.py`
- Test: `tests/test_sports_extract.py`

**Interfaces:**
- Consumes: `ApiClient`, `StopRun`, `SportConfig`, `get_engines`, `ensure_sport_schema`, `game_to_silver`, `build_nba_gold`, `build_nhl_gold`.
- Produces:
  - `fetch_game_bundle(client: ApiClient, cfg: SportConfig, game_id: int, bronze_session) -> bool` — pide `game/`, `game/stats/` por cada filtro de `cfg.stats_filters` (sin `filterId` para `full`) y el `playByPlay.feedURL` si existe; guarda cada respuesta en `raw_payload`; devuelve si el partido quedó con `game` y `stats_full`.
  - `list_competition_games(client, cfg, seasons_back: int) -> list[dict]` — empieza en `games/results/?competitions=<id>` y sigue `paging.previousPage` (URL relativa a `https://webws.365scores.com`) mientras aparezcan partidos con `seasonNum >= temporada_actual − seasons_back + 1`; guarda cada página como `endpoint "list"`; devuelve los juegos finalizados (`statusGroup == 4`) de esas temporadas sin repetir.
  - `list_team_games(client, cfg, team_id: int, last_n: int) -> list[dict]` — `games/results/?competitors=<id>` filtrado a `cfg.competition_ids`, finalizados, los `last_n` más recientes.
  - `already_downloaded(bronze_session, game_id: int) -> bool` (hay `game` y `stats_full` con status 200 de un partido finalizado).
  - `run_ingest(cfg, game_ids: list[int], client, progress=None) -> IngestReport` (dataclass `downloaded`, `skipped`, `failed`, `stopped: str | None`) — salta lo ya descargado, pasa cada partido a Silver y al final reconstruye Gold con `sports.gold.build_gold(cfg)`.
  - CLI: `python tools/sport_backfill.py --sport nba|nhl [--seasons 2] [--team ID --last N] [--pause S] [--max-requests N] [--dry-run]`; imprime avance cada partido y un resumen final; código de salida 2 si se detuvo por 403/429 o tope.

- [ ] **Step 1: Write the failing tests** con un `ApiClient` falso que sirve los fixtures por URL:
  - `test_bundle_saves_every_endpoint`: NBA 4812554 → `raw_payload` con `game`, `stats_full`, `stats_q1..stats_q4`, `pbp` (7 filas); NHL 4774892 → `game`, `stats_full`, `pbp` (3 filas).
  - `test_list_competition_follows_paging_and_stops_at_season`: dos páginas falsas (temporada 87 y luego 85) con `seasons_back=2` → devuelve solo los de 87; detiene el paginado al ver 85.
  - `test_resume_skips_downloaded`: `run_ingest` con 2 partidos, el cliente lanza `StopRun` en el segundo → `stopped` lleno, 1 descargado; segunda corrida con cliente sano → el primero queda en `skipped` y no se vuelve a pedir (el cliente falso cuenta las URLs).
  - `test_ingest_builds_silver_and_gold`: tras `run_ingest` de 4812554 → Gold `team_game` tiene 2 filas.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `sports/extract.py`, `sports/gold.py` (`build_gold(cfg)` despacha por `cfg.key`) y el CLI.
- [ ] **Step 4: Run** → PASS; además `.venv/Scripts/python tools/sport_backfill.py --sport nba --team 1311 --last 3 --dry-run` imprime los 3 ids sin descargar.
- [ ] **Step 5: Commit** `feat(sports): bronze ingestion, season listing and resumable backfill CLI`.

---

### Task 9: Servicio para la interfaz

**Files:**
- Create: `sports/service.py`
- Modify: `analysis/match_info.py` (`parse_fixtures(data, sport_id: int = 1, competition_ids: set[int] | None = None)`; por defecto igual que hoy)
- Test: `tests/test_sports_service.py`

**Interfaces:**
- Consumes: `parse_fixtures`, `ApiClient`, `list_team_games`, `run_ingest`, Silver/Gold.
- Produces:
  - `day_fixtures(cfg, date_str: str, client) -> list[dict]` — `games/allscores/?sports=<sport_id>&startDate=<d>&endDate=<d>&showOdds=false`, filtrado a `cfg.competition_ids`; mismas claves que la cartelera de fútbol más `home_id`, `away_id`, `start_time`.
  - `match_view(cfg, game_json: dict, fetched_at: datetime) -> dict` — `home`, `away` (nombre, id, récord «8-17» o «13-17-6» en NHL), `start_local`, `venue`, `status_text`, `game_type`, `injuries` (lista de dicts `team`, `player`, `status` en español: «Baja» / «Duda», `reason`, `expected_return`, `checked_at` hora de Colombia «HH:MM»), `periods` si ya se jugó.
  - `team_recent(cfg, team_id: int, n: int) -> pandas.DataFrame` — últimos `n` partidos de Gold `team_game` del equipo: `Fecha`, `Rival`, `Sede` («Casa»/«Fuera»), `Resultado` («109-86 G»), `Tipo`, más `Pace`/`ORtg`/`DRtg` (NBA) o `SOG`/`PP`/`Sv%` (NHL).
  - `ensure_teams_history(cfg, team_ids: list[int], last_n: int, client, progress=None) -> IngestReport`.

- [ ] **Step 1: Write the failing tests**
  - `test_parse_fixtures_default_unchanged`: los tests de fútbol existentes siguen verdes (correr `tests/test_review_fixes.py`).
  - `test_day_fixtures_nba_only`: con `allscores_nba.json` → solo partidos de `competitionId 103` (16), cada uno con `home_id`/`away_id`.
  - `test_match_view_injuries`: con `NBA_4812554_game.json` → Clippers incluye `{"player": "Bradley Beal", "status": "Baja", "reason": "Knee", "expected_return": "12/31/2026"}` y Aaron Gordon con «Duda»; `home.record == "8-17"`; con `NHL_4774892_game.json` el récord de Flyers es `"13-17-6"`.
  - `test_team_recent_columns`: tras cargar 4812554 → `team_recent(nba, 1311, 10)` tiene 1 fila con `Resultado "109-86 G"` y columna `Pace`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS y toda la suite verde.
- [ ] **Step 5: Commit** `feat(sports): fixtures, match view and recent games service for the UI`.

---

### Task 10: Inicio por deporte, cartelera y vista del partido

**Files:**
- Create: `ui/page_home.py`, `ui/page_sport.py`
- Modify: `app.py` (enrutador después de `apply_deep_link()` y del encabezado), `ui/page_fixtures.py` (`render_fixtures(fetch, title_prefix: str = "")` sin cambiar claves)
- Test: `tests/test_app_sports.py`

**Interfaces:**
- Consumes: `load_sport`, `SPORTS`, `day_fixtures`, `match_view`, `team_recent`, `ensure_teams_history`, `ApiClient`, `render_fixtures`.
- Produces: `render_home() -> str | None` (devuelve `"futbol"`, `"nba"` o `"nhl"` al tocar un botón); `render_sport_app(cfg: SportConfig) -> None`.
- Reglas de enrutado en `app.py`: `sport = st.session_state.get("sport")`; si hay `selected_match` (fútbol) o el enlace directo trae `home/away/game` → `"futbol"`; `?sport=nba|nhl|futbol` en la URL lo fija. Sin deporte → `render_home()` y `st.stop()`. `nba`/`nhl` → `render_sport_app(load_sport(sport))` y `st.stop()`. Fútbol sigue exactamente como hoy. El encabezado gana el botón «Inicio» (limpia `sport`, `selected_match`, `sport_match` y la URL).
- `render_sport_app`: sin partido elegido → `render_fixtures` con la cartelera del deporte (caché 180 s). Con partido elegido (`st.session_state["sport_match"]`) → tarjeta del partido (equipos, hora de Colombia, sede, estado, tipo), tabla de bajas con «Consultado HH:MM», selector «Partidos por equipo» (5 a 40, por defecto 20), botón «Descargar datos de ambos equipos» con barra de progreso (usa `ApiClient(cfg.ui_pause_s, cfg.max_requests)`; si se detiene por 403/429 lo dice en un `st.warning` con el texto del motivo), tablas de últimos partidos de cada equipo y un aviso fijo: «Modelo, cuotas y dossier llegan en las fases 2 a 5.» Botón «Volver a la cartelera».

- [ ] **Step 1: Write the failing tests** (AppTest, red simulada con monkeypatch de `sports.service.day_fixtures`/`ApiClient.get_json`):
  - `test_home_shows_three_sports`: sesión autenticada sin `sport` ni partido → botones «Fútbol», «Baloncesto», «Hockey»; sin excepción.
  - `test_basketball_button_opens_nba_fixtures`: tocar «Baloncesto» → `session_state["sport"] == "nba"` y aparece al menos un botón de partido de la cartelera falsa.
  - `test_sport_match_view_shows_injuries`: `sport="nba"` y `sport_match` = 4812554 con detalle del fixture → aparece «Bradley Beal» en una tabla y el botón «Descargar datos de ambos equipos».
  - `test_inicio_button_returns_home`: desde la cartelera NBA, «Inicio» → vuelven los tres botones.
  - Las pruebas `tests/test_app_apptest.py` y `tests/test_app_deeplink.py` pasan sin cambios.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_app_sports.py tests/test_app_apptest.py tests/test_app_deeplink.py` → PASS; luego la suite completa verde.
- [ ] **Step 5: Commit** `feat(app): home screen with sport buttons, NBA/NHL fixtures and match view`.

---

### Task 11: Datos reales, revisión a mano y documentación

**Files:**
- Modify: `README.md` (sección «Baloncesto y hockey»: comandos del CLI, rutas de las bases, qué hay en cada capa, qué falta según la Fase 0)
- Create: `docs/superpowers/reports/2026-12-18-fase1-verificacion.md`

- [ ] **Step 1:** `.venv/Scripts/python tools/sport_backfill.py --sport nba --team 1311 --last 5` y `--sport nhl --team 6420 --last 5` (datos reales, pausa 2 s). Expected: resumen sin `Detenido`, 5 partidos por liga.
- [ ] **Step 2:** Revisar a mano contra la fuente (página del partido en 365scores) un partido por liga: marcador por período, tiros de campo/triples/tiros libres de un equipo, minutos y puntos de un jugador (NBA); goles por período, tiros a puerta, power play y atajadas del portero (NHL). Anotar en el informe: dato | Gold | fuente | coincide.
- [ ] **Step 3:** Abrir la app (`iniciar_app.bat` o `streamlit run app.py`), recorrer Inicio → Baloncesto → partido → Descargar; Inicio → Hockey; Inicio → Fútbol → un análisis. Anotar en el informe que funcionó o el error exacto.
- [ ] **Step 4:** Suite completa verde; actualizar README.
- [ ] **Step 5: Commit** `docs(sports): phase 1 verification report and README for NBA/NHL data`.
- [ ] **Step 6:** Preguntar al usuario si lanza la descarga completa de dos temporadas (`--seasons 2`, ~3,6 h NBA y ~1,6 h NHL en segundo plano) y si se publica en `main`.
