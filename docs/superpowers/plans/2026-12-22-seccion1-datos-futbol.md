# Sección 1 (fútbol): fuentes y calidad de datos — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que los datos de fútbol se pidan con pausa y se detengan ante 429, se bajen una sola vez, lleguen a 40
partidos oficiales por equipo, den tabla y promedios de liga anteriores al partido, pasen controles (1T + 2T = total,
jugadores = equipo, minutos, repetidos) y nunca guarden un 0 o una fecha inventados.

**Architecture:** Un cliente HTTP único con pausa global y bloqueo tras 403/429 (`sports/http.py` + fábrica de fútbol
en `extract/api_client.py`) por el que pasan todas las llamadas a 365Scores; Kambi con su propia pausa y bloqueo.
Bronze es la fuente de verdad (completo / intentos); Silver → Gold aplica lectura correcta de minutos y nulos, y un
módulo de controles (`transform/data_checks.py`) que marca en `data_check` y anula solo la estadística que no cuadra.
Listados de liga en `league_result` alimentan tabla y promedios con fecha < inicio. Para la nube (opción A, elegida
el 22/12): Bronze comprimido y `league_result` se comparten en un proyecto Neon aparte; cada máquina reconstruye Silver
y Gold desde ahí sin llamar a la API.

**Tech Stack:** Python 3.12, pandas, numpy, SQLAlchemy 2 (SQLite local, Postgres/Neon para el registro), requests,
Streamlit, pytest. Sin dependencias nuevas.

**Spec:** `docs/superpowers/specs/2026-12-22-seccion1-datos-futbol-design.md`

## Global Constraints

- Dato faltante = `NULL`, nunca 0; no inventar fechas ni valores (spec §1). Un 0 solo sale de un 0 de la API o de una
  regla verificada y documentada (ver Task 7).
- 365Scores: pausa mínima `pause_s = 2.0` s + azar hasta `pause_s/2`, global para todo el proceso (todas las sesiones y
  clientes); nunca peticiones en paralelo; ante 403 o 429: parar la operación y bloquear 365Scores
  `cooldown_min = 15` minutos en ese proceso. Kambi (servidor): pausa `1.0` s y el mismo bloqueo ante 429.
- Sin proxies, sin rotación de direcciones, sin reintentos ante 403/429/410.
- Las pruebas nunca salen a la red (sesiones falsas); `FOOTBALL_TRACKING_LOCAL=1` (ya en `tests/conftest.py`).
- Base compartida de fútbol: variable `FOOTBALL_STORE_URL` (entorno, `.env` o secreto de Streamlit), proyecto Neon
  distinto del de `DATABASE_URL`. Nunca se imprime ni se guarda en el repositorio (es público).
- No cambia matemática del modelo, filtros ni umbrales. Únicos cambios de entrada: datos corregidos o excluidos,
  hasta 40 partidos disponibles y promedio de goles de liga con la liga completa (Task 11).
- Textos al usuario en español. Mensajes de commit en inglés, formato `type: summary`, con
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Rama `seccion1-datos-futbol`; nada a `main`. La base real `data/*.db` no se toca durante el trabajo: la verificación
  usa una copia (Task 13).
- Ejecutar pruebas con `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider <archivos>`; suite completa al cerrar
  las Tasks 4, 8 y 13 (unos 7 minutos).

## Review Focus

1. Filas de Bronze guardadas antes de este cambio (sin `complete` ni `attempts`): deben leerse como «completitud por
   calcular», no como incompletas para siempre ni como completas sin mirar. Prueba en Task 9.
2. Un 429 a mitad del paginado de un equipo: la historia parcial no puede quedar en caché como si estuviera completa.
   Prueba en Task 10.
3. Partido con prórroga: el total ya es 1T + 2T (90 minutos); el control de mitades no debe marcarlo. Prueba en Task 8.
4. Listados de liga con partidos sin marcador válido (aplazado, suspendido, `score` −1): no entran a la tabla ni a los
   promedios. Prueba en Task 11.
5. Dos sesiones de Streamlit pidiendo a la vez: la pausa es global y un 429 de una bloquea a la otra. Prueba en Task 1.

---

### Task 1: Pausa global y bloqueo ante 403/429 en el cliente HTTP

**Files:**
- Modify: `sports/http.py` (clases `ApiClient`, nueva `Pacer`)
- Create: `extract/api_client.py` (hoy vacío): fábrica del cliente de fútbol
- Create: `tests/_http_fakes.py`: `FakeResp(status, payload=None)` y `FakeSession(responses)` (con `.calls`), que usan
  las pruebas de las Tasks 1–3, 9–11 y 13 (`from tests._http_fakes import FakeResp, FakeSession`)
- Modify: `config/sports/football.toml` (nueva sección `[http]`)
- Modify: `tests/conftest.py` (fixture autouse que deja las pausas en 0)
- Test: `tests/test_sports_http.py`, `tests/test_football_http.py` (nuevo)

**Interfaces:**
- Produces:
  - `sports.http.Pacer(pause_s: float, cooldown_s: float = 900.0)` con `wait() -> None`, `blocked() -> Optional[str]`,
    `block(reason: str) -> None`; seguro entre hilos (`threading.Lock`). Usa `sports.http.SLEEP`, `CLOCK`, `JITTER`
    (módulo) resueltos en cada llamada, para que las pruebas los reemplacen.
  - `sports.http.shared_pacer(name: str, pause_s: float, cooldown_s: float) -> Pacer` (uno por nombre y proceso).
  - `ApiClient(pause_s, max_requests, session=None, sleep=..., clock=..., jitter=..., pacer: Optional[Pacer] = None)`:
    sin `pacer` se comporta como hoy; con `pacer`, espera y bloqueo son los del `pacer`. 403/429 → `pacer.block(...)`
    y `StopRun`; con el `pacer` bloqueado, `get_json` lanza `StopRun` sin tocar la red.
  - `extract.api_client.football_client(max_requests: Optional[int] = None) -> ApiClient` (pacer `"365scores"`),
    `extract.api_client.football_pacer() -> Pacer`, re-exporta `StopRun`, `BASE`, `SITE`, `BASE_PARAMS`.
  - `football.toml`: `[http] pause_s = 2.0`, `cooldown_min = 15`, `max_requests = 1500`.

- [ ] **Step 1: Write the failing tests** (`tests/test_sports_http.py`)

```python
def test_block_after_429_stops_other_clients():
    from sports.http import ApiClient, Pacer, StopRun
    p = Pacer(0.0, cooldown_s=900)
    a = ApiClient(0, 10, session=FakeSession([FakeResp(429)]), pacer=p)
    b_session = FakeSession([FakeResp(200, {"ok": 1})])
    b = ApiClient(0, 10, session=b_session, pacer=p)
    with pytest.raises(StopRun):
        a.get_json("u")
    with pytest.raises(StopRun):
        b.get_json("u")
    assert b_session.calls == []

def test_block_expires_after_cooldown(monkeypatch):
    import sports.http as h
    now = [1000.0]
    monkeypatch.setattr(h, "CLOCK", lambda: now[0])
    p = h.Pacer(0.0, cooldown_s=900)
    p.block("HTTP 429")
    assert p.blocked()
    now[0] += 901
    assert p.blocked() is None

def test_shared_pacer_waits_between_clients(monkeypatch):
    import sports.http as h
    sleeps = []
    monkeypatch.setattr(h, "SLEEP", sleeps.append)
    monkeypatch.setattr(h, "CLOCK", lambda: 50.0)
    monkeypatch.setattr(h, "JITTER", lambda a, b: 0.0)
    p = h.Pacer(2.0)
    h.ApiClient(0, 10, session=FakeSession([FakeResp(200, {})]), pacer=p).get_json("u")
    h.ApiClient(0, 10, session=FakeSession([FakeResp(200, {})]), pacer=p).get_json("u")
    assert sleeps == [2.0]
```

(Review Focus 5.) Las pruebas existentes del archivo deben seguir pasando sin cambios.

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests/test_sports_http.py`
Expected: FAIL (`Pacer` no existe).

- [ ] **Step 3: Implement `Pacer`, `shared_pacer` and the `pacer` parameter in `sports/http.py`**

El bloqueo guarda `(hasta, motivo)`; `blocked()` devuelve un texto en español con la hora de fin
(«365Scores pidió parar (HTTP 429); se reintenta después de las HH:MM») o `None`.

- [ ] **Step 4: Write `tests/test_football_http.py` and implement `extract/api_client.py`**

```python
def test_football_client_reads_config_and_shares_pacer():
    from extract.api_client import football_client, football_pacer
    a, b = football_client(), football_client(max_requests=3)
    assert a.pacer is b.pacer is football_pacer()
    assert football_pacer().pause_s == 2.0 and football_pacer().cooldown_s == 900
    assert b.max_requests == 3
```

Agregar en `tests/conftest.py` un fixture autouse que haga `monkeypatch.setattr(sports.http, "SLEEP", lambda s: None)`
y vacíe el registro de pacers compartidos (`sports.http._PACERS.clear()`).

- [ ] **Step 5: Run tests**

Run: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests/test_sports_http.py tests/test_football_http.py tests/test_sports_extract.py tests/test_sports_freshness.py`
Expected: PASS.

- [ ] **Step 6: Commit** — `feat: shared pause and 15-minute stop after 403/429 for 365Scores`

---

### Task 2: La descarga de partidos se detiene ante 429 (fallo A)

**Files:**
- Modify: `main.py` (`fetch_and_save_bronze`, `run_full_pipeline`, `process_team_matches`)
- Modify: `tools/backfill.py` (quitar `Throttle` y el parche de `requests.get`; nueva `run_backfill`)
- Modify: `core/settle.py:146-200` (`settle_football`: parar el ciclo ante `StopRun`)
- Modify: `app.py:424-441` (`ensure_team_data`: mostrar la parada)
- Test: `tests/test_main_incremental.py`, `tests/test_backfill.py` (nuevo), `tests/test_core_settle.py`

**Interfaces:**
- Consumes: `extract.api_client.football_client`, `StopRun` (Task 1).
- Produces:
  - `main.fetch_and_save_bronze(match_id: int, db_bronze, client=None) -> tuple[Optional[str], Optional[str]]`:
    4 peticiones por `client.get_json` (`/game/` y `/game/stats/` FT, `filterId=6`, `filterId=8`). `StopRun` no se
    captura. Respuesta general distinta de 200 → `(None, None)`; periodo de estadísticas distinto de 200 → `{}`.
  - `main.run_full_pipeline(match_id: int, client=None) -> None` (deja pasar `StopRun`).
  - `main.process_team_matches(team_id, max_matches=10, progress_callback=None, skip_match_ids=None, games=None,
    client=None) -> int`: `StopRun` corta el ciclo y se relanza.
  - `tools.backfill.run_backfill(seed: int, n: int, max_teams: int, client) -> tuple[int, Optional[str]]`
    (partidos hechos, motivo de parada); `main()` devuelve 2 si hubo parada.
  - `core.settle.Report` gana `stopped: Optional[str]`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_main_incremental.py
def test_429_stops_team_download(fixture_json, fresh_dbs):
    import main
    from sports.http import ApiClient, Pacer, StopRun
    session = FakeSession([FakeResp(429)] * 10)
    client = ApiClient(0, 100, session=session, pacer=Pacer(0.0))
    games = fixture_json("results_team_131.json")["games"]
    with pytest.raises(StopRun):
        main.process_team_matches(131, max_matches=3, games=games, client=client)
    assert len(session.calls) == 1

# tests/test_backfill.py
def test_backfill_stops_and_reports_on_429(fresh_dbs, monkeypatch):
    from tools import backfill
    # cliente falso: lista del equipo semilla 200, primer partido 429
    done, stopped = backfill.run_backfill(131, 3, 2, client)
    assert done == 0 and "429" in stopped

# tests/test_core_settle.py
def test_settle_stops_on_429():
    # download lanza StopRun en el primer partido pendiente de dos
    rep = settle_football(engine, download=raise_stop, detail=finished_detail, reference=empty_ref, now=...)
    assert rep.stopped and "429" in rep.stopped and calls == [first_match_id]
```

(Completar los dobles con los existentes de cada archivo de prueba; los dos partidos de `test_settle_stops_on_429` salen
del mismo armado que usan las pruebas actuales de `settle_football`.)

- [ ] **Step 2: Run to verify they fail** — `tests/test_main_incremental.py tests/test_backfill.py tests/test_core_settle.py`; Expected: FAIL.

- [ ] **Step 3: Implement** los cambios de Interfaces. En `app.py`, `ensure_team_data` captura `StopRun`, registra
  `_data_problem(team_id, str(exc))` y deja el análisis con lo ya guardado.

- [ ] **Step 4: Run tests** — los tres archivos más `tests/test_app_apptest.py tests/test_pages_apptest.py`; Expected: PASS.

- [ ] **Step 5: Commit** — `fix: a 429 now stops football match downloads, backfill and settlement`

---

### Task 3: Las demás llamadas a 365Scores pasan por el cliente

**Files:**
- Modify: `analysis/strength.py` (`fetch_team_results`), `analysis/match_info.py` (`fetch_game_detail`),
  `analysis/match_context.py` (`_get_json`, quitar `_pause`), `app.py:153-165` (`fetch_day_fixtures`),
  `tools/prepare_match.py` (búsqueda), `analysis/reference_football.py:99-105` (`fetch`)
- Test: `tests/test_team_results_fetch.py`, `tests/test_match_info.py`, `tests/test_match_context.py`, `tests/test_bwin_futbol.py`

**Interfaces:**
- Consumes: `football_client` (Task 1).
- Produces (firmas nuevas, parámetro `client=None` al final; sin él se usa `football_client()`):
  - `fetch_team_results(team_id: int, timeout: float = 8.0, client=None) -> list[dict]`: ante `StopRun` devuelve `[]`
    y `last_problem(team_id)` = el texto del bloqueo; `retryable()` de ese texto es `False`.
  - `fetch_game_detail(game_id: int, timeout: float = 12.0, client=None) -> Optional[dict]` (`None` ante `StopRun`).
  - `match_context._get_json(url, params, client=None) -> Optional[dict]` (`None` ante `StopRun`, «sin dato»).
  - `reference_football.fetch(game_id: int, client=None)` usa `football_client(max_requests=3)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_team_results_blocked_does_not_touch_network():
    from analysis import strength
    from sports.http import ApiClient, Pacer
    p = Pacer(0.0); p.block("HTTP 429")
    session = FakeSession([])
    assert strength.fetch_team_results(131, client=ApiClient(0, 5, session=session, pacer=p)) == []
    assert session.calls == [] and "429" in strength.last_problem(131)
    assert strength.retryable(strength.last_problem(131)) is False

def test_game_detail_none_when_blocked():
    ...  # mismo armado: fetch_game_detail(1, client=blocked) is None y sin llamadas
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement** según Interfaces; quitar `requests.get` directo de esos módulos.
- [ ] **Step 4: Run tests** — los cuatro archivos de prueba; Expected: PASS. Comprobar con
  `git grep -n "requests.get" -- analysis/ main.py app.py tools/prepare_match.py` que solo queda `analysis/odds.py`.
- [ ] **Step 5: Commit** — `fix: every football call to 365Scores goes through the paced client`

---

### Task 4: Fuerza de rivales: una petición a la vez y sin caché en análisis retrospectivos (fallo B)

**Files:**
- Modify: `analysis/strength.py:145-190` (`get_opponent_strengths`)
- Modify: `analysis/pipeline.py:244-250` (pasar `use_cache`)
- Test: `tests/test_strength.py`

**Interfaces:**
- Produces: `get_opponent_strengths(opponent_ids, names, ttl_days=7, budget_s=40.0, fetcher=fetch_team_results,
  use_cache: bool = True, clock=time.monotonic) -> DataFrame`. Sin hilos: un rival por vez; corta al agotar
  `budget_s`. `use_cache=False`: no lee ni escribe `dim_team_strength`. El pipeline pasa
  `use_cache=settings.before_date is None`.

- [ ] **Step 1: Write the failing tests** (reproducen B1 y B2 de la revisión)

```python
def test_retrospective_strength_ignores_cache(fresh_dbs):
    # dim_team_strength con el rival 100 a ppg 2.5 y fecha de hoy; fetcher del pasado da 10 derrotas 0-2
    out = strength.get_opponent_strengths([100], {100: "R"}, fetcher=past, use_cache=False)
    assert float(out.loc[out.team_id == 100, "ppg"].iloc[0]) == 0.0

def test_retrospective_strength_does_not_write_cache(fresh_dbs):
    strength.get_opponent_strengths([200], {200: "S"}, fetcher=past, use_cache=False)
    assert _cache_rows(200) == 0

def test_strengths_fetched_one_at_a_time(fresh_dbs):
    active, peak = [0], [0]
    def fetcher(tid):
        active[0] += 1; peak[0] = max(peak[0], active[0]); active[0] -= 1
        return past(tid)
    strength.get_opponent_strengths([1, 2, 3, 4, 5], {}, fetcher=fetcher)
    assert peak[0] == 1
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_strength.py tests/test_pipeline.py`; luego **suite completa**. Expected: PASS.
- [ ] **Step 5: Commit** — `fix: retrospective analyses no longer read or write today's opponent-strength cache`

---

### Task 5: Kambi con pausa y parada ante 429 (servidor y navegador)

**Files:**
- Modify: `analysis/odds.py:505-567` (`kambi_json`, `_BLOCK`, `server_blocked`)
- Modify: `ui/browser_odds_component/index.html` (peticiones de una en una)
- Modify: `tests/conftest.py` (fixture autouse: `odds.PAUSE_S = 0`)
- Test: `tests/test_odds.py`, `tests/test_cuotas_navegador.py`

**Interfaces:**
- Produces: `analysis.odds.PAUSE_S = 1.0`; `_BLOCK = {"at": None, "code": None}` (leer `code` con `.get`, la fixture
  existente pone `{"at": None}`); 429 bloquea `COOLDOWN_429_S = 900` s, 410 sigue con `BLOCK_TTL_S`;
  `server_blocked() -> Optional[int]` (código que bloquea o `None`). Navegador: una URL a la vez, 700 ms entre
  peticiones; tras un 429 las restantes se devuelven `{status: 429, body: ""}` sin pedirlas.

- [ ] **Step 1: Write the failing tests**

```python
def test_kambi_429_blocks_following_requests(monkeypatch):
    calls = []
    monkeypatch.setattr(odds.requests, "get", lambda *a, **k: calls.append(a) or _HTTP(429))
    with pytest.raises(odds.KambiError):
        odds.kambi_json("https://x/listView/football.json", {})
    with pytest.raises(odds.KambiError, match="429"):
        odds.kambi_json("https://x/group.json", {})
    assert len(calls) == 1

def test_browser_component_fetches_one_by_one_and_stops_on_429():
    html = Path("ui/browser_odds_component/index.html").read_text(encoding="utf-8")
    assert "Promise.all" not in html and "429" in html and "700" in html
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_odds.py tests/test_cuotas_navegador.py tests/test_cuotas_futbol.py tests/test_sports_odds.py`; Expected: PASS.
- [ ] **Step 5: Commit** — `fix: pause between Kambi requests and stop for 15 minutes after a 429`

---

### Task 6: Silver lee el minuto de descuento y no inventa marcador ni fecha

**Files:**
- Modify: `transform/bronze_to_silver.py:113` (fecha), `:146-147` (marcador), `:302-307` (minuto del tiro)
- Modify: `db/models/silver_models.py` (`MatchShotSilver.shot_added_time = Column(Float)`),
  `db/models/gold_models.py` (`FactShot.added_time = Column(Float)`), `transform/silver_to_gold.py` (`_build_fact_shots`
  copia `added_time`)
- Test: `tests/test_bronze_to_silver.py`

**Interfaces:**
- Produces: `transform.bronze_to_silver.parse_shot_time(raw) -> tuple[Optional[float], Optional[float]]`
  (`"90 + 2"` → `(90.0, 2.0)`, `"45'"` → `(45.0, 0.0)`, `None`/`""`/`"abc"` → `(None, None)`);
  `_score(competitor: dict) -> Optional[float]` (`None` si falta o es negativo). Fecha ilegible → `None` + aviso en el log.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("raw,expected", [("90 + 2", (90.0, 2.0)), ("45 + 1", (45.0, 1.0)), ("3'", (3.0, 0.0)),
                                          ("90", (90.0, 0.0)), (None, (None, None)), ("abc", (None, None))])
def test_parse_shot_time(raw, expected):
    assert parse_shot_time(raw) == expected

def test_missing_score_is_null(fixture_json):      # game_4750685_general.json sin "score" en el local
    meta = BronzeToSilverETL(None)._parse_match_metadata(general_without_home_score)
    assert meta["home_score"] is None

def test_bad_start_time_is_null(fixture_json):
    assert BronzeToSilverETL(None)._parse_match_metadata(general_with_start("??"))["match_date"] is None
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_bronze_to_silver.py tests/test_silver_to_gold.py tests/test_reprocess.py`; Expected: PASS.
- [ ] **Step 5: Commit** — `fix: read stoppage-time shot minutes and keep missing scores and dates empty`

---

### Task 7: Gold sin ceros inventados

**Files:**
- Modify: `transform/silver_to_gold.py` (`_build_fact_team_match:217-303`, `_get_ht_goals:380-397`,
  `_betting_flags:431-470`, `_build_fact_player_match:484-545`, `compute_rolling_averages` en `:631` y `:666`)
- Modify: `analysis/loaders.py` (`load_team_sample`: sin filas con `goals_for` nulo)
- Modify: `db/migrations.py` (`SCHEMA_VERSION = 5`, comentario «5: minuto de descuento, controles y nulos»)
- Test: `tests/test_silver_to_gold.py`, `tests/test_loaders.py`, `tests/test_migrations.py`

**Interfaces:**
- Produces: marcador desconocido → `goals_*`, `total_goals*`, banderas de resultado y de mitad en `None`; goles del 1T
  desde estadísticas con un equipo sin dato → `ht_available = 0`. Jugadores (regla verificada el 22/12: con lista de
  estadísticas, lo ausente es 0 — los tiros, a puerta y faltas de los jugadores suman el total del equipo en
  1.000 de 1.002 partidos): jugador con lista → ausente = 0; jugador sin lista y con minutos > 0 → estadísticas
  `None`; suplente sin lista y sin minutos → 0 (no jugó); titular sin minutos → `minutes_played = None`. Medias
  móviles sin `fillna(0)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_unknown_score_gives_null_goals_and_flags(fresh_dbs):    # silver_matches con home_score None
    row = _team_row(match_id, team_id)
    assert row.goals_for is None and row.total_goals is None and row.match_result is None and row.is_btts is None

def test_ht_goals_from_stats_missing_team_is_null(fresh_dbs):
    assert _team_row(m, home).ht_available == 0 and _team_row(m, home).goals_ht_for is None

def test_played_player_without_stats_is_null(fresh_dbs):
    p = _player_row(m, starter_without_stats)
    assert p.total_shots is None and p.fouls_committed is None

def test_bench_player_without_stats_is_zero(fresh_dbs):
    p = _player_row(m, unused_sub)
    assert p.minutes_played == 0 and p.total_shots == 0

def test_rolling_averages_keep_nulls(fresh_dbs):
    assert _team_row(first_match, team).goals_for_roll3 is None

def test_sample_skips_rows_without_score(fresh_dbs):
    assert no_score_match not in set(load_team_sample(team, 10)["match_id"])
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_silver_to_gold.py tests/test_loaders.py tests/test_migrations.py tests/test_reprocess.py tests/test_fase1_nulos.py tests/test_extra_time_fixes.py`; Expected: PASS.
- [ ] **Step 5: Commit** — `fix: unknown scores, half-time goals and player stats stay empty instead of zero`

---

### Task 8: Controles: marcar y excluir lo que no cuadra

**Files:**
- Create: `transform/data_checks.py`
- Modify: `db/models/gold_models.py` (nueva tabla `DataCheck`), `transform/silver_to_gold.py` (aplicar controles al
  construir el partido), `analysis/loaders.py` (`load_data_checks`), `analysis/pipeline.py` (aviso)
- Test: `tests/test_data_checks.py` (nuevo)

**Interfaces:**
- Produces:
  - Tabla `data_check`: `match_id`, `team_id` (0 = del partido), `check` (`mitades`, `jugadores`, `minutos`,
    `tiro_repetido`, `evento_repetido`, `sin_marcador`, `sin_fecha`), `stat` (`""` si no aplica), `detail`,
    `created_at`; clave (`match_id`, `team_id`, `check`, `stat`). Se borra y se vuelve a escribir con cada partido.
  - `data_checks.halves_mismatches(team_stats: dict) -> list[str]`: estadísticas base de `COUNT_KEYS` y
    `total_shots` con FT, 1T y 2T presentes (lado `_for`) y FT ≠ 1T + 2T.
  - `data_checks.player_sum_mismatches(players: list[dict], team_row: dict, own_goals_for: int) -> list[str]`:
    `total_shots`, `shots_on_target`, `fouls_committed`↔`fouls_for` y `goals` (jugadores + autogoles a favor = goles
    del equipo); solo jugadores con `stats_source = 'lineup'`. Autogoles a favor = eventos `Gol en contra` con
    `team_id` del equipo (verificado el 22/12: explica 46 de 48 diferencias).
  - `data_checks.minutes_problems(players: list[dict], extra_time: bool) -> list[int]` (ids con minutos < 0 o mayores
    que 90, o 120 con prórroga).
  - `data_checks.duplicate_shots(shots: list[dict]) -> list[int]` (índices repetidos; clave: equipo, jugador, minuto,
    adición, xG, resultado, `position_x`, `position_y`); `duplicate_events(events) -> list[int]` (tipo, subtipo,
    minuto, equipo, jugador).
  - Exclusión: mitades → la estadística (FT, 1T y 2T) queda `None` en la fila del equipo (`_for`) y en la del rival
    (`_against`). Jugadores en tiros, a puerta o faltas → `None` en la estadística del equipo (las dos perspectivas) y
    en la de sus jugadores de ese partido; en goles → `None` solo en los goles de sus jugadores. Minutos → `None` en
    los minutos de ese jugador. Repetidos → se guarda uno.
  - `loaders.load_data_checks(match_ids: list[int]) -> DataFrame`; el pipeline agrega el aviso
    «Control de datos: N estadísticas excluidas en M partidos de la muestra (mitades a, jugadores b, …)».

- [ ] **Step 1: Write the failing tests**

```python
def test_halves_mismatch_nulls_stat_and_records_check(fresh_dbs):   # córners local FT 7, 1T 3, 2T 3
    home, away = _rows(m)
    assert home.corners_for is None and home.corners_ht_for is None and away.corners_against is None
    assert _checks(m) == [(home_id, "mitades", "corners")]

def test_consistent_halves_untouched(fresh_dbs):
    assert _rows(m)[0].corners_for == 7 and _checks(m) == []

def test_extra_time_match_not_flagged(fresh_dbs):          # Review Focus 3
    assert not [c for c in _checks(m_extra) if c[1] == "mitades"]

def test_player_shots_mismatch_excluded(fresh_dbs):        # jugadores suman 9, equipo 10
    assert _rows(m)[0].total_shots_for is None and all(p.total_shots is None for p in _players(m, home_id))

def test_own_goal_explains_goal_difference(fresh_dbs):     # equipo 2 goles, jugadores 1, un «Gol en contra» a favor
    assert not [c for c in _checks(m) if c[2] == "goals"]

def test_goal_difference_without_own_goal_flags_players(fresh_dbs):
    assert all(p.goals is None for p in _players(m, home_id)) and _rows(m)[0].goals_for == 2

def test_minutes_over_90_flagged(fresh_dbs):
    assert _player(m, pid).minutes_played is None and (home_id, "minutos", "") in _checks(m)

def test_duplicate_shot_dropped(fresh_dbs):
    assert _shot_count(m) == n_unique and (home_id, "tiro_repetido", "") in _checks(m)

def test_null_corners_excluded_from_count_mean():
    from analysis.models import weighted_mean
    assert weighted_mean(pd.Series([4.0, None, 6.0]), pd.Series([1.0, 1.0, 1.0])) == 5.0
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_data_checks.py tests/test_silver_to_gold.py tests/test_pipeline.py tests/test_dossier.py`; luego **suite completa**. Expected: PASS.
- [ ] **Step 5: Commit** — `feat: data checks mark and exclude statistics that do not add up`

---

### Task 9: Cada partido terminado se baja una sola vez

**Files:**
- Create: `db/bronze_store.py`
- Modify: `db/models/bronze_models.py` (`complete = Column(Integer)`, `attempts = Column(Integer, default=1)`)
- Modify: `main.py` (`process_team_matches`, `run_full_pipeline`, `fetch_and_save_bronze`), `transform/reprocess.py`
  (nueva `reprocess_match`), `app.py:424-441` («Forzar re-descarga» = reprocesar)
- Modify: `config/sports/football.toml` (`[data] retry_incomplete_after_h = 6`)
- Test: `tests/test_download_once.py` (nuevo)

**Interfaces:**
- Produces:
  - `db.bronze_store.BronzeInfo(match_id: int, complete: Optional[bool], attempts: int, scraped_at: datetime)`.
  - `db.bronze_store.is_complete(payload: dict) -> bool`: `general.game` presente y las tres estadísticas
    (`Partido_Completo`, `Primer_Tiempo`, `Segundo_Tiempo`) no vacías.
  - `db.bronze_store.stored(match_ids: Iterable[int]) -> dict[int, BronzeInfo]` (si `complete` es `None`, lo calcula
    del JSON y lo guarda).
  - `db.bronze_store.needs_download(info: Optional[BronzeInfo], now: datetime, retry_after_h: float = 6) -> bool`:
    sin fila → `True`; completo → `False`; incompleto con `attempts < 2` y al menos `retry_after_h` horas → `True`.
  - `transform.reprocess.reprocess_match(match_id: int) -> bool` (Silver + Gold desde Bronze, sin red).
  - `process_team_matches(..., force: bool = False)`: lo que está en Bronze y no necesita bajarse se reprocesa si
    falta en Gold (o siempre con `force`); solo se pide lo que `needs_download` marca. Un reintento reemplaza el JSON
    y suma `attempts`.

- [ ] **Step 1: Write the failing tests**

```python
def test_finished_match_in_bronze_not_downloaded_again(fresh_dbs):    # Bronze completo + Gold
    main.process_team_matches(131, 1, games=g, client=c)
    assert session.calls == []

def test_bronze_without_gold_is_reprocessed_without_api(fresh_dbs):
    main.process_team_matches(131, 1, games=g, client=c)
    assert session.calls == [] and m in existing_match_ids(131)

def test_incomplete_bronze_retried_once_after_6h(fresh_dbs):
    assert needs_download(BronzeInfo(m, False, 1, now - timedelta(hours=7)), now) is True
    assert needs_download(BronzeInfo(m, False, 1, now - timedelta(hours=5)), now) is False
    assert needs_download(BronzeInfo(m, False, 2, now - timedelta(hours=30)), now) is False

def test_legacy_bronze_row_completeness_computed(fresh_dbs):          # Review Focus 1: fila sin complete
    assert stored([m])[m].complete is True

def test_force_reprocesses_from_bronze(fresh_dbs):
    main.process_team_matches(131, 1, games=g, client=c, force=True)
    assert session.calls == []
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_download_once.py tests/test_main_incremental.py tests/test_reprocess.py tests/test_core_settle.py tests/test_app_apptest.py`; Expected: PASS.
- [ ] **Step 5: Commit** — `feat: download each finished match once; force re-download rebuilds from stored data`

---

### Task 10: Hasta 40 partidos oficiales por equipo

**Files:**
- Modify: `analysis/strength.py` (nueva `fetch_team_history`), `main.py` (nueva `history_match_ids`),
  `app.py` (`cached_team_results`, `ensure_team_data`, sliders `:290`, `:395`, `:454` de 25 a 40),
  `tools/auto_export.py`, `tools/prepare_match.py`, `tools/backfill.py`
- Modify: `config/sports/football.toml` (`[data] official_matches = 40`, `max_history_pages = 6`, `max_sample = 40`)
- Test: `tests/test_team_history.py` (nuevo)

**Interfaces:**
- Consumes: `football_client` (Task 1), `analysis.context.competition_tier` (1 liga, 2 copa, 3 internacional, 4 amistoso).
- Produces:
  - `fetch_team_history(team_id: int, official_target: int = 40, client=None, max_pages: int = 6) -> list[dict]`:
    `games/results/?competitors=<id>` y luego `SITE + paging.previousPage` hasta reunir `official_target` partidos
    terminados con tier ≤ 3, o sin página anterior, o `max_pages`. Sin repetidos. Si una página falla o hay
    `StopRun`, devuelve lo reunido y deja `last_problem(team_id)` con el motivo.
  - `main.history_match_ids(games: list[dict], official_target: int) -> list[int]`: terminados del más nuevo al más
    viejo hasta contar `official_target` oficiales; los amistosos de ese tramo entran pero no cuentan.
  - App: descarga con `official_matches` de la configuración; el slider de muestra sube a `max_sample`. Si
    `last_problem` tiene motivo, `cached_team_results` lanza `TeamResultsUnavailable` y la historia parcial no queda
    en caché.

- [ ] **Step 1: Write the failing tests**

```python
def test_history_follows_pages_until_40_official():
    # página 1: 26 partidos (20 oficiales + 6 amistosos) con previousPage; página 2: 26 (22 oficiales); página 3 nunca se pide
    games = strength.fetch_team_history(131, 40, client=c)
    assert len(session.calls) == 2 and len({g["id"] for g in games}) == 52

def test_history_ids_count_only_official():
    ids = main.history_match_ids(games_with_friendlies, 3)    # oficiales en posiciones 1, 3, 4; amistoso en 2
    assert ids == [id1, id2_friendly, id3, id4]

def test_history_stops_without_previous_page():
    assert len(session.calls) == 1

def test_history_partial_on_429_reports_problem():             # Review Focus 2
    games = strength.fetch_team_history(131, 40, client=c_429_on_page_2)
    assert len(games) == 26 and "429" in strength.last_problem(131)
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_team_history.py tests/test_main_incremental.py tests/test_app_apptest.py tests/test_app_deeplink.py tests/test_pages_apptest.py`; Expected: PASS.
- [ ] **Step 5: Commit** — `feat: keep up to 40 official matches per team, following older result pages`

---

### Task 11: Tabla y promedios de la liga anteriores al partido

**Files:**
- Create: `analysis/league_table.py`
- Modify: `db/models/gold_models.py` (tabla `LeagueResult`), `analysis/league.py` (`league_prior` usa la liga
  completa primero), `analysis/pipeline.py` (`_league_block` recibe `competition_id` y la hora de inicio),
  `app.py` (sincroniza la liga del partido antes de analizar)
- Test: `tests/test_league_table.py` (nuevo), `tests/test_league.py`

**Interfaces:**
- Consumes: `football_client` (Task 1).
- Produces:
  - Tabla `league_result`: `match_id` (PK), `competition_id`, `season_num`, `start_utc` (texto ISO UTC), `home_id`,
    `away_id`, `home_score`, `away_score`, `fetched_at`; índice (`competition_id`, `season_num`, `start_utc`).
  - `sync_league_results(competition_id: int, client=None, seasons_back: int = 2, max_pages: int = 60) -> int`
    (filas nuevas): pagina `games/results/?competitions=<id>`; guarda terminados (`statusGroup` 4) con los dos
    marcadores ≥ 0; corta cuando una página no trae nada nuevo, cuando aparece una temporada más vieja que
    `seasons_back` o en `max_pages`.
  - `standings_before(competition_id: int, season_num: int, before_utc: datetime) -> DataFrame` columnas
    `position, team_id, played, won, drawn, lost, gf, ga, gd, points`; solo partidos con `start_utc < before_utc`;
    orden puntos, diferencia, goles a favor (desempates oficiales por liga no se replican; se informa).
  - `league_goal_means_before(competition_id: int, before_utc: datetime, min_matches: int = 40) -> Optional[dict]`
    `{"home", "away", "n"}` con la temporada en curso y la anterior.
  - `league_stat_means_before(competition_name: str, before_date, min_matches: int = 30) -> dict[str, Optional[dict]]`
    para `corners`, `yellow_cards`, `fouls`, `total_shots`, `shots_on_target` (`{"mean", "n"}` o `None`), con los
    partidos completos guardados en `fact_team_match`.
  - `league_prior(...)` gana `competition_id=None, before_utc=None`: primero `league_goal_means_before` (fuente
    «liga completa»), después la cadena actual.

- [ ] **Step 1: Write the failing tests**

```python
def test_standings_before_excludes_matches_at_or_after_kickoff(fresh_dbs):  # 6 partidos, corte en el 5.º
    t = standings_before(1, 2026, kickoff_5)
    assert int(t.played.sum()) == 8                                        # 4 partidos × 2 equipos

def test_standings_order_points_gd_gf(fresh_dbs):
    assert list(standings_before(1, 2026, end).team_id) == [11, 12, 13, 14]

def test_unscored_games_ignored(fresh_dbs):                                # Review Focus 4
    sync_league_results(1, client=c_with_postponed)
    assert postponed_id not in _ids()

def test_sync_league_results_incremental_stops_at_stored(fresh_dbs):
    sync_league_results(1, client=c); sync_league_results(1, client=c2)
    assert len(session2.calls) == 1

def test_league_goal_means_before_min_matches(fresh_dbs):
    assert league_goal_means_before(1, end, min_matches=100) is None
    assert league_goal_means_before(1, end, min_matches=4)["n"] == 6

def test_league_prior_prefers_full_league_results(fresh_dbs):
    assert league_prior("España, LaLiga", competition_id=1, before_utc=end)["source"] == "liga completa"
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_league_table.py tests/test_league.py tests/test_pipeline.py tests/test_app_apptest.py`; Expected: PASS.
- [ ] **Step 5: Commit** — `feat: league table and goal averages as they stood before kickoff`

---

### Task 12: Cuotas: periodo y línea en columnas, última previa de cada mercado

**Files:**
- Create: `core/market_key.py`
- Modify: `db/models/gold_models.py` (`OddsSnapshot.period`, `OddsSnapshot.line`), `db/migrations.py`
  (`ensure_tracking_schema` agrega las columnas y rellena las filas viejas), `analysis/tracking.py:331-352`
  (`log_odds_snapshot` escribe `period` y `line`), `core/settle.py:126-145` (`football_closing` usa todos los mercados
  guardados del partido, no solo los del registro de predicciones)
- Test: `tests/test_market_key.py` (nuevo), `tests/test_core_settle.py`, `tests/test_tracking.py`

**Interfaces:**
- Produces: `core.market_key.split_market_key(key: str) -> dict` con `period` («FT», «1T», «2T», «1T/FT»), `family`,
  `line` (`float` o `None`), `side` (`str` o `None`).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("key,expected", [
    ("ft.ou.2.5.over", ("FT", "ou", 2.5, "over")),
    ("ht.btts.yes", ("1T", "btts", None, "yes")),
    ("2h.away_totals.0.5.over", ("2T", "away_totals", 0.5, "over")),
    ("ft.ah.-1.5.home", ("FT", "ah", -1.5, "home")),
    ("ht.dc.1X", ("1T", "dc", None, "1X")),
    ("htft.ht_ft.2/2", ("1T/FT", "ht_ft", None, "2/2")),
    ("count.corners_total_ht.4.5.over", ("1T", "corners_total", 4.5, "over")),
    ("count.red_card.yes", ("FT", "red_card", None, "yes")),
    ("player.goal.diego moreira.2", ("FT", "player_goal", 2.0, None)),
])
def test_split_market_key(key, expected):
    d = split_market_key(key)
    assert (d["period"], d["family"], d["line"], d["side"]) == expected

def test_snapshot_rows_store_period_and_line(fresh_dbs):
    tracking.log_odds_snapshot(1, odds_df_with("ft.ou.2.5.over", 1.9))
    assert _snapshot(1) == [("FT", 2.5)]

def test_closing_saved_for_every_stored_market(fresh_dbs):
    # odds_snapshot: mercado fuera de prediction_log antes del inicio y otro después del inicio
    rows = football_closing(engine, m, kick, empty_ref)
    assert {r["market_key"] for r in rows} == {"count.corners_total.9.5.over", "ft.ou.2.5.over"}
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_market_key.py tests/test_core_settle.py tests/test_tracking.py tests/test_capture_odds.py tests/test_merge_history.py`; Expected: PASS.
- [ ] **Step 5: Commit** — `feat: store period and line of each saved price and the last pre-kickoff price of every market`

---

### Task 13: Datos de fútbol compartidos en Neon (opción A)

El PC descarga y sube; la nube baja de Neon y reconstruye Silver y Gold sin llamar a la API. Se comparte Bronze
comprimido (no Gold): un solo formato que no cambia con `SCHEMA_VERSION`, y cada máquina aplica los mismos controles.
Medido el 22/12: Bronze local 113 MB para 555 partidos (JSON sin comprimir).

**Files:**
- Create: `db/football_store.py`, `tools/push_store.py`
- Modify: `main.py` (`process_team_matches`), `analysis/league_table.py` (`sync_league_results`), `app.py`
  (`ensure_team_data` muestra `StoreUnavailable`), `.streamlit/secrets.toml.example` (solo el nombre), `README.md`
- Test: `tests/test_football_store.py` (nuevo; la base remota es un SQLite temporal)

**Interfaces:**
- Consumes: `db.bronze_store.stored`, `needs_download`, `BronzeInfo` y `transform.reprocess.reprocess_match` (Task 9);
  tabla `league_result` y `sync_league_results` (Task 11); `db.database._tracking_url(name)` (existe; devuelve `None`
  con `FOOTBALL_TRACKING_LOCAL=1`).
- Produces:
  - `db.football_store.store_engine() -> Optional[Engine]` (URL `FOOTBALL_STORE_URL`), `set_store_engine(engine:
    Optional[Engine]) -> None` (pruebas), `class StoreUnavailable(Exception)`.
  - Tablas remotas (creadas con `create_all`, idempotente): `football_bronze` (`match_id` BIGINT PK, `home_id`,
    `away_id`, `competition_id`, `start_utc` TEXT, `payload` LargeBinary = gzip del JSON
    `{endpoint_source: raw_json}`, `complete` BOOLEAN, `attempts` INTEGER, `scraped_at` TIMESTAMP) y
    `football_league_result` (columnas de `league_result`).
  - `push_matches(match_ids: Iterable[int]) -> int`: Bronze local → remoto; borra e inserta por `match_id` en una
    transacción.
  - `pull_matches(match_ids: Iterable[int]) -> list[int]`: los que están en remoto y no en Bronze local se escriben en
    Bronze local; devuelve los traídos.
  - `push_league_results(competition_id: int) -> int`, `pull_league_results(competition_id: int) -> int`.
  - Falla de red o de la base remota → `StoreUnavailable`; nunca se toma como «no hay datos» ni dispara descargas.
  - `process_team_matches`, por partido buscado: Bronze local → `pull_matches` y `reprocess_match` → descarga con pausa
    si `needs_download` y `push_matches([id])` en el acto (un 429 posterior no pierde lo ya bajado). Sin
    `store_engine()` el flujo es el de la Task 9.
  - `sync_league_results`: `pull_league_results` antes de pedir a la API y `push_league_results` al final.
  - `tools/push_store.py`: sube todo el Bronze local y todo `league_result`; imprime filas y MB comprimidos, nunca la URL.

- [ ] **Step 1: Write the failing tests**

```python
def test_push_then_pull_roundtrip(fresh_dbs, store):
    original = _seed_bronze(4750685)                     # fixtures game_4750685_*
    assert football_store.push_matches([4750685]) == 1
    _clear_local_bronze()
    assert football_store.pull_matches([4750685]) == [4750685]
    assert _local_payload(4750685) == original

def test_cold_start_uses_store_without_api(fresh_dbs, store):
    _seed_store(4750685)                                 # solo en la base compartida
    session = FakeSession([])
    main.process_team_matches(131, 1, games=g, client=ApiClient(0, 10, session=session, pacer=Pacer(0.0)))
    assert session.calls == [] and 4750685 in existing_match_ids(131)

def test_download_is_pushed_at_once(fresh_dbs, store):
    session = FakeSession([FakeResp(200, general), FakeResp(200, ft), FakeResp(200, ht), FakeResp(200, h2)])
    main.process_team_matches(131, 1, games=g, client=ApiClient(0, 10, session=session, pacer=Pacer(0.0)))
    assert _store_ids() == {4750685}

def test_store_down_stops_instead_of_downloading(fresh_dbs, broken_store):
    session = FakeSession([])
    with pytest.raises(football_store.StoreUnavailable):
        main.process_team_matches(131, 1, games=g, client=ApiClient(0, 10, session=session, pacer=Pacer(0.0)))
    assert session.calls == []

def test_league_results_shared_between_machines(fresh_dbs, store):
    sync_league_results(1, client=client_a)              # máquina A sube
    _clear_local_league_results()
    sync_league_results(1, client=client_b)              # máquina B baja y solo pide la página más nueva
    assert len(session_b.calls) == 1 and _local_league_count(1) == expected_rows

def test_without_store_url_nothing_is_sent(fresh_dbs):
    assert football_store.store_engine() is None
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_football_store.py tests/test_download_once.py tests/test_main_incremental.py tests/test_league_table.py tests/test_app_apptest.py`; Expected: PASS.
- [ ] **Step 5: Commit** — `feat: share football raw data and league results through a separate Neon project`
- [ ] **Step 6 (usuario):** crear un proyecto Neon gratis aparte (nombre sugerido `futbol-datos`) y poner su cadena de
  conexión como `FOOTBALL_STORE_URL` en el `.env` del PC y en los secretos de Streamlit Cloud. Sin esto, la tarea queda
  probada solo con la base de prueba.
- [ ] **Step 7: Comprobación real en el PC:** `tools/push_store.py` (filas y MB subidos). Arranque en frío simulado:
  `FOOTBALL_DATA_DIR=<carpeta vacía>` con la base compartida; `process_team_matches` de un equipo ya subido con el
  cliente real. Esperado: solo las 1–2 páginas del historial, ninguna descarga de partido, y las sumas de goles y
  córners de ese equipo iguales a las del PC. La nube de Streamlit se prueba al publicar (requiere aprobación).

---

### Task 14: Informe antes/después, versión y documentación

**Files:**
- Create: `tools/data_quality_report.py` (versión del diagnóstico de solo lectura usado el 22/12, más el conteo de
  `data_check`), `docs/superpowers/reports/2026-12-22-seccion1-calidad.md`
- Modify: `config/sports/football.toml` (`model_version = "futbol-v6"` con su nota), `README.md`, `DATA_DICTIONARY.md`

- [ ] **Step 1: Copia de seguridad** de `data/01_bronze.db`, `02_silver.db`, `03_gold.db` en
  `data/backups/2026-12-22-antes-seccion1/` (la app reprocesará la base real al abrir con `SCHEMA_VERSION = 5`).
- [ ] **Step 2: Antes**: `.venv/Scripts/python.exe tools/data_quality_report.py --data <copia de data>` → guardar salida.
- [ ] **Step 3: Después**: `FOOTBALL_DATA_DIR=<copia>` y `reprocess_all_from_bronze()` (sin red) → mismo informe.
  Esperado: 0 tiros en minuto 0 por descuento; filas de mitades y jugadores que no cuadraban ahora en `data_check` y
  sus valores nulos; duplicados de tiros resueltos; resto igual.
- [ ] **Step 4: Comprobación real mínima** (con la pausa normal): `sync_league_results` de una liga y
  `standings_before(ahora)` contra `web/standings/` de 365Scores: puntos, jugados, goles a favor y en contra por
  equipo iguales; diferencias de posición solo por desempates, anotadas.
- [ ] **Step 5: Versión y documentos**: `futbol-v6`; README y diccionario con `data_check`, `league_result`,
  `added_time`, `complete`/`attempts`, `period`/`line`, `FOOTBALL_STORE_URL`, secciones `[http]` y `[data]`.
- [ ] **Step 6: Suite completa** — Expected: todo en verde; anotar el número en el informe.
- [ ] **Step 7: Commit** — `docs: section 1 before/after data quality report and futbol-v6`
