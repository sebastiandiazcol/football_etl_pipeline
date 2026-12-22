# Motor de conteos (sección 2 corta) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Tiros, tiros a puerta y córners por equipo salen de una regresión con los últimos partidos de los dos equipos; tiros y
tiros a puerta por jugador, de la fórmula de hoy mejor calibrada, con 1+, 2+ y 3+ remates nuevos.

**Architecture:** `core/count_regression.py` resuelve la regresión (común a los tres deportes). `analysis/count_engine.py` arma las
filas de fútbol y devuelve medias, varianzas y réplicas. `models.count_markets` usa esas medias en vez del promedio cuando
existen; todo lo demás (líneas, escaleras, más/menos, quién tiene más) sigue igual.

**Tech Stack:** Python 3.12, numpy, scipy (sparse, linalg), pandas, Streamlit.

**Spec:** `docs/superpowers/specs/2026-12-22-seccion2-motor-conteos-design.md`

## Global Constraints

- Rama `seccion2-motor-conteos`; nada a `main`. Repositorio en LF. Textos visibles en español simple.
- Las bases reales `data/*.db` no se tocan: pruebas con bases temporales, mediciones con copias.
- Goles, resultado, faltas, tarjetas y sus intervalos no cambian ni un decimal.
- Vida media 12, freno 25, ventaja de local fija, mínimo 8 partidos por equipo, solo ligas nacionales (tier 1). (Al construir
  cambiaron el freno, 15 en el plan inicial, y la ventaja de local, que iba a estimarse en cada análisis.)
- Jugadores: vida media 12, freno 270 minutos, factor del rival en [0.70, 1.40], mínimo 15 partidos.

## Review Focus

- Los dos equipos ya se enfrentaron: el partido está en las dos muestras y debe contar una sola vez.
- Estadística faltante o excluida en algunos partidos: sale esa fila, no cuenta como 0.
- El motor falla o no aplica: el análisis termina igual que hoy y lo dice.
- 1T + 2T = total en las tres familias, y ningún intervalo de ancho cero.
- Jugador nuevo o con pocos minutos: cerca de su posición, nunca 0 %.

### Task 1: Regresión común

**Files:** Create `core/count_regression.py`; Test `tests/test_count_regression.py`

**Interfaces:** Produces `fit_counts(X, y, weights, ridge, offset=None, groups=None) -> CountFit`; `CountFit.log_mean(X, offset)`,
`CountFit.covariance(X)`, `CountFit.condition`; `CountFitError`.

- [ ] Pruebas que fallan: sin freno coincide con la media por grupo; con freno acerca al promedio al que tiene pocos datos; el
  offset actúa como exposición; matriz dispersa y densa dan lo mismo; la covarianza coincide con el remuestreo de
  partidos; todo ceros, pesos nulos o matriz casi singular dan `CountFitError`; en datos simulados el intervalo 90 % cubre
  el valor real entre 85 % y 95 % de las veces.
- [ ] Implementar, pasar, commit `feat: penalized count regression shared by the three sports`.

### Task 2: Motor de fútbol

**Files:** Create `analysis/count_engine.py`; Modify `config/sports/football.toml`; Test `tests/test_count_engine.py`

**Interfaces:** Consumes Task 1. Produces `build(home_sample, away_sample, tier) -> CountEngine` con `moments(family, period) ->
{"home": (media, varianza), "away": …, "total": …} | None`, `draw(rng) -> CountEngine`, `own_mean[family] -> (local, visitante)`,
`skipped: Dict[str, str]`.

- [ ] Pruebas que fallan: un equipo que remata más que sus rivales sale por encima; la fuerza del rival compartido cuenta; un partido entre
  los dos cuenta una vez; filas sin dato fuera; menos de 8 partidos, copa o motor apagado: `skipped` con motivo; 1T + 2T = total; las réplicas
  varían alrededor de la media y son reproducibles.
- [ ] Implementar, pasar, commit `feat: football count engine from both teams' recent matches`.

### Task 3: Mercados e intervalos

**Files:** Modify `analysis/models.py` (`count_markets`), `analysis/confidence.py`; Test `tests/test_count_engine_markets.py`

**Interfaces:** `count_markets(..., engine=None)`; `MarketSettings.count_engine`; cada bloque de conteo trae `source` = «regresión» o
«promedio».

- [ ] Pruebas que fallan: con motor cambian solo tiros, a puerta y córners; el total usa su propia varianza; el remuestreo de goles, faltas y
  tarjetas da los mismos P05 y P95 que sin motor; las familias del motor tienen banda con ancho y contienen el puntual.
- [ ] Implementar, pasar, commit `feat: shots, shots on target and corners use the count engine`.

### Task 4: Análisis completo

**Files:** Modify `analysis/pipeline.py`; Test `tests/test_pipeline_count_engine.py`

- [ ] Pruebas que fallan: liga usa motor; copa no, con aviso; un fallo del motor no rompe el análisis; `simple_prob` no cambia con el motor;
  `AnalysisSettings(count_engine=False)` da los conteos de hoy.
- [ ] Implementar, pasar, commit `feat: run the count engine inside the match analysis`.

### Task 5: Jugadores

**Files:** Modify `analysis/players.py`, `analysis/pipeline.py`, `analysis/tracking.py`; Test `tests/test_player_shots.py`, `tests/test_players.py`

- [ ] Pruebas que fallan: tasa = (Σ peso × dato + 3 × posición) / (Σ peso × minutos/90 + 3) con vida media 12; 1+, 2+ y 3+ remates con intervalo;
  claves `player.shots.<nombre>.<n>`; se liquidan con `total_shots`; faltas, tarjetas y gol no cambian.
- [ ] Implementar, pasar, commit `feat: player shots markets and steadier shots on target rates`.

### Task 6: Textos y pantallas

**Files:** Modify `analysis/dossier.py`, `analysis/summaries.py`, `ui/page_players.py`; Test `tests/test_dossier_count_engine.py`

- [ ] Pruebas que fallan: el paquete dice qué cálculo usó cada conteo y por qué no aplicó el motor; tabla de jugadores con remates.
- [ ] Implementar, pasar, commit `feat: say in the dossier which count model was used`.

### Task 7: Medición, versión y documentos

**Files:** Create `tools/count_engine_check.py`, `docs/superpowers/reports/2026-12-22-seccion2-antes-despues.md`; Modify
`config/sports/football.toml`, `README.md`, `DATA_DICTIONARY.md`; Test `tests/test_count_engine_check.py`

- [ ] La herramienta repite la prueba con y sin motor e imprime los valores típicos; los de la configuración salen de ahí.
- [ ] `futbol-v7`; antes y después con el código final; commit `docs: section 2 before/after report and futbol-v7`.
- [ ] Suite completa, revisión independiente de la rama, app real en local.
