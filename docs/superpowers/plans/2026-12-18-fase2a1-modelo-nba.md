# Fase 2A-1: modelo NBA de equipo + backtest — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Probabilidades NBA de ganador, hándicap, total y total por equipo a partir de un modelo de posesiones × eficiencia, medidas con un backtest hacia adelante en el tiempo, y mostradas en la vista del partido con la etiqueta «EN PRUEBA».

**Architecture:** `sports/basketball/model.py` ajusta por fecha, solo con partidos anteriores, una regresión ridge ponderada por recencia (vida media exponencial) sobre `team_game` (solo `in_model`): eficiencia por 100 posesiones = media + ataque propio + defensa rival + ventaja local + efecto back-to-back propio y rival; ritmo = media + ritmo de cada equipo. Puntos esperados de tiempo reglamentario = posesiones × eficiencia / 100. Simulación de 20.000 partidos con marcadores correlacionados (covarianza de los residuos de entrenamiento) y prórroga de 5 minutos hasta desempatar. `sports/basketball/backtest.py` hace la prueba hacia adelante: elige vida media y ridge en el primer tramo (validación) y reporta en el segundo (prueba) contra referencias. La app lee todo `team_game` (Neon + local) y proyecta el partido elegido.

**Tech Stack:** numpy, pandas; sin dependencias nuevas.

**Spec:** pedido original del usuario, «FASE 2A. MODELO NBA» y «FASE 4. VALIDACIÓN» (conversación del 2026-12-18, guardado en el informe de la fase); decisión del usuario: «modelo simple + backtest, decido con los números»; temporada actual solamente (398 partidos de temporada regular), la anterior solo si el backtest pide más.

## Alcance

Entra (2A-1): puntos esperados = posesiones esperadas × eficiencia, ajustados por fuerza del rival (punto 1); ventaja local y back-to-back estimados desde los datos (2); recencia exponencial con vida media elegida por validación temporal y contracción (ridge) hacia la media de liga (3); simulación ≥ 20.000 con margen y total correlacionados, dispersión desde residuos, con prórroga (6); mercados ganador, hándicap, total y total por equipo; validación hacia adelante con Brier, log loss, calibración por tramos e intervalos (Fase 4, puntos 1–3 sin mercado).

Queda para 2A-2 (se dice en el informe y en la app): contracción hacia la temporada previa (no descargada), minutos sin competencia (4), bajas con escenarios (5), mitades y cuartos, props de jugador y combinados. Sin cuotas históricas no hay comparación con el mercado ni retorno: se dice, no se simula.

## Global Constraints

- Ningún dato posterior al inicio del partido entra en su predicción (ni promedios de temporada completa).
- Pretemporada y etapas sin mapear fuera (`in_model`).
- Parámetros del modelo (candidatos de vida media y ridge, simulaciones, mínimo de partidos previos, semilla) en `config/sports/nba.toml` `[model]`.
- Toda proyección en la app lleva «EN PRUEBA» (menos de 200 partidos liquidados con cuota) y «sin ajuste por bajas».
- Nunca apuestas automáticas. Fútbol sin cambios.

## Review Focus

1. Fuga de información: cambiar resultados posteriores a una fecha no cambia ninguna predicción de esa fecha o anterior.
2. Equipo con pocos partidos previos (inicio de temporada): no predice o queda contraído a la media; nunca NaN que llegue a la UI.
3. Empate en tiempo reglamentario: la simulación resuelve en prórroga; P(local) + P(visitante) = 1.
4. `rest_days`/`b2b` nulos: efecto descanso = 0, no NaN.
5. Neon caído o vacío en la nube: la vista del partido no se rompe; dice que no hay datos para proyectar.

---

### Task 1: modelo y simulación
Files: Create `sports/basketball/model.py`, `tests/test_sports_model_nba.py`; Modify `config/sports/nba.toml`, `sports/config.py` (campo `model`).
Produces: `fit_ratings(team_game, as_of, half_life, ridge) -> Ratings`; `expected_points(r, home_id, away_id, home_b2b, away_b2b) -> (mu_h, mu_a, poss)`; `simulate(mu_h, mu_a, cov, n, seed, ot_points_per_min) -> SimResult` con `p_home`, `margin`, `total`, `home_pts`, `away_pts` y `prob_over(line)`, `prob_cover(line)`.
Tests: recupera ventaja local y fuerzas sintéticas; `as_of` excluye partidos en/después; ridge alto → todo a la media; empates resueltos y p_home+p_away=1; correlación de residuos preservada; b2b nulo = 0.

### Task 2: backtest
Files: Create `sports/basketball/backtest.py`, `tools/sport_backtest.py`, tests en el mismo archivo.
Produces: `walk_forward(team_game, half_life, ridge, min_prior) -> DataFrame` (una fila por partido predicho); `choose_params(...)`; `metrics(df) -> dict`; `report_markdown(...)`.
Tests: sin fuga (resultados futuros alterados no cambian predicciones pasadas); referencias (media de liga, modelo simple por % de victorias) presentes; métricas con intervalos bootstrap.

### Task 3: números reales
Correr `tools/sport_backtest.py --sport nba`, escribir `docs/superpowers/reports/2026-12-18-fase2a1-backtest-nba.md`.

### Task 4: proyección en la app
Files: `sports/remote.py` (`read_all_team_games`), `sports/service.py` (`project_game`), `ui/page_sport.py`, `tests/test_app_sports.py`.
Tabla: ganador, hándicap y total (líneas de la mediana del modelo), marcador esperado, «EN PRUEBA», «sin ajuste por bajas». Solo NBA y partidos por jugar.
