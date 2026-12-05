# Pase visual: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que la app se lea limpia y jerarquizada en claro y oscuro, sin tocar el análisis.

**Architecture:** Tokens de color por modo en `ui/theme.py`; tema de Streamlit en `.streamlit/config.toml`; CSS acotado a contenedores con `key`; constructores de gráficos leen los tokens del modo actual; enlace directo por `st.query_params`; capturas con Playwright para el bucle mirar-corregir.

**Tech Stack:** Streamlit 1.68 (theming, `st.context.theme`, `st.query_params`, `st.container(key=)`), Plotly 7, Playwright (solo dev).

**Spec:** `docs/superpowers/specs/2026-12-05-visual-pass-design.md`

## Global Constraints
- Sin cambios en `analysis/`. Pruebas existentes (79) deben seguir verdes.
- Reglas `craft`: sin degradados, sin brillos, sin `transition: all`, neutros afinados (nada de `#000`/`#fff`), espaciado múltiplo de 4 px, bordes finos para estructura, estados hover/focus diseñados.
- Reglas `dataviz`: marcas finas (líneas 2 px, marcadores ≥ 8 px), leyenda siempre con ≥ 2 series, etiquetas directas selectivas, grilla fina sólida, un solo eje y, texto en tinta (no en color de serie).
- CSS solo vía `.st-key-<key>`; Streamlit API: `width="stretch"`.
- Commits en inglés con el trailer `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.
- Pruebas: `.venv/Scripts/python -m pytest -q`.

## Review Focus
1. Modo oscuro: tiles y gráficos legibles (no texto oscuro sobre fondo oscuro). Pin: test de `theme.tokens("dark")` + captura oscura revisada.
2. Enlace directo con ids inválidos o partido sin datos: mensaje, no traza. Pin: AppTest con `?home=1&away=2&game=0`.
3. Nombres largos de equipo en la cabecera no rompen la tarjeta. Pin: captura con nombres largos simulados (AppTest con "Club Deportivo Universidad Católica de Ecuador").
4. Sin fuente externa (sin red) la app sigue legible. Pin: `font` con fallback `sans-serif` en config.
5. Capturas no se cuelan al repo en masa. Pin: solo 4 PNG en `docs/screenshots/`, `.gitignore` para `tests/_shots/`.

---

### Task 1: Tokens por modo y tema de Streamlit
**Files:** Modify `ui/theme.py`; Create `.streamlit/config.toml`; Test `tests/test_theme.py`.
**Interfaces:** `tokens(mode: str) -> dict` con claves `bg, bg2, ink, ink2, border, home, away, neutral, outlier, tier (dict), shots (dict)`; `current_mode() -> str` ("light"/"dark", lee `st.context.theme.type`, cae a "light"); `base_layout(fig, height, mode=None)` usa los tokens; constantes `HOME/AWAY/...` se mantienen como alias del modo claro para compatibilidad.
- [ ] Test: `tokens("light")["home"] == "#2563EB"`, `tokens("dark")["home"] == "#3B82F6"`, `tokens("dark")["ink"] != tokens("light")["ink"]`; `config.toml` carga con `tomllib` y tiene `theme.font` con "Inter" y `theme.dark.backgroundColor == "#0F1115"`; `base_layout(fig, mode="dark").layout.font.color == tokens("dark")["ink"]`.
- [ ] RED → implementar → GREEN → commit `feat(ui): theme tokens per mode and Streamlit theme config`.

### Task 2: Enlace directo y capturas
**Files:** Modify `app.py`; Create `tests/screenshots.py` (dev), `tests/test_app_deeplink.py`; Modify `.gitignore` (`tests/_shots/`).
**Interfaces:** `app.py` lee `st.query_params` (`home, away, game, n`) al inicio si no hay partido elegido: pide `fetch_game_detail(game)` para nombres y fecha, arma `selected_match`, marca `analysis_confirmed`; al confirmar un partido escribe los mismos params. `tests/screenshots.py`: lanza la app en 8601 con `FOOTBALL_DATA_DIR` temporal, abre `?home=231&away=235&game=4732607&n=10`, hace login, espera el análisis, captura cada pestaña a 1440 px en claro y en oscuro (`embed_options=dark_theme`) en `tests/_shots/`.
- [ ] Test AppTest: con `query_params` válidos y red simulada, aparece `analysis_cache`; con `game=0` (detalle None) aparece `st.error` y no traza.
- [ ] RED → implementar → GREEN → ejecutar `tests/screenshots.py` (capturas "antes") → commit `feat(app): deep link to an analysis; screenshot tooling`.

### Task 3: CSS global, cabecera de partido y login
**Files:** Modify `ui/components.py`, `app.py`.
**Interfaces:** `components.inject_css(mode)` genera CSS con los tokens del modo (variables `--ink`, `--bg2`, `--border`, etc.), escala de espaciado 4 px, 4 tamaños tipográficos, `tabular-nums` en tablas; `components.match_header(result_or_match, info)` dibuja la tarjeta de partido (dos bloques de equipo con franja de color, centro con competición, fecha/hora, árbitro, bajas resumidas) dentro de `st.container(key="match_header")`; login dentro de `st.container(key="login_card")`.
- [ ] Prueba de página (AppTest) `render` de cabecera con nombres largos sin excepción; verificar en captura.
- [ ] Implementar → capturas → commit `feat(ui): global css tokens, match header card, login card`.

### Task 4: Resumen con jerarquía y helper de sección
**Files:** Modify `ui/components.py` (`section(title, help=None)`, `hero_tile`, `mini_tile`), `ui/page_overview.py`, demás `page_*.py` (reemplazar `st.markdown("####")` + `st.caption` largos por `section` con tooltip).
- [ ] AppTest de página_overview sigue verde; captura revisada: héroe visible a distancia, 4 mini tiles alineados, ranking con barras.
- [ ] Commit `feat(ui): hero tile, compact tiles and section helper`.

### Task 5: Gráficos unificados
**Files:** Modify `ui/charts.py`, `ui/page_players.py` (barras inline → `charts`), `ui/theme.py`.
**Interfaces:** todas las figuras reciben `mode` (o lo toman de `current_mode()`), marcas finas, símbolos por resultado de tiro, títulos cortos (el título va en la sección, no en la figura), ejes en español, leyenda horizontal arriba, altura por tipo (timeline 360, barras 32 px por fila + 80, matriz 360, cancha 520).
- [ ] Tests existentes de charts verdes + test nuevo: `fig_shot_map` usa símbolos distintos por categoría; `fig_timeline(..., mode="dark")` usa tinta oscura.
- [ ] Commit `feat(ui): unified chart styling with mode-aware tokens and shot symbols`.

### Task 6: Bucle mirar-corregir
- [ ] Capturas "después" claro y oscuro de las 8 pestañas; critique con las 12 reglas `craft`; corregir lo que salga (máx. dos iteraciones); guardar 4 PNG finales en `docs/screenshots/` y enlazarlas en el README.
- [ ] Suite completa + humo + AppTests verdes. Commit `docs: screenshots and visual notes`.

### Task 7: Entrega
- [ ] Rama `mejoras-visuales` sobre `origin/main`, push (el dueño), merge a main.
