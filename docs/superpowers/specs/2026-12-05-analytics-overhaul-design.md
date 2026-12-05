# Diseño: Overhaul analítico de Football Analytics & Betting Engine

Fecha: 2026-12-05
Estado: borrador para aprobación del dueño del proyecto
Alcance: app Streamlit (`app.py`), capa `analysis/`, capa Gold y su ETL. Bronze y Silver no cambian de estructura.

---

## 1. Intención y por qué

El dueño usa la app para decidir apuestas de fútbol a partir de probabilidades calculadas con los últimos N partidos (3 a 25) de cada equipo. Hoy la app muestra tablas de probabilidades sin intervalo de confianza, sin manejo de atípicos, sin contexto del rival, con varios errores de cálculo y con identificadores numéricos en vez de nombres. La exportación es CSV crudo.

Lo que quiere:

1. Ver cómo viene cada equipo (rendimiento reciente) con los partidos atípicos marcados, y poder ignorarlos.
2. Que el modelo considere el contexto: local/visita, recencia, tipo de competición, fuerza del rival, rojas tempranas.
3. Gráficos claros que muestren dónde hay señal fuerte y dónde no.
4. Decidir con honestidad: probabilidad más intervalo de confianza más nivel de confianza. Sin cuotas de casas (decisión del dueño: opción B). Nada de "+EV" ni Kelly en rankings.
5. Exportar un dossier legible por una IA externa: nombres, no códigos; metodología incluida; advertencias incluidas.

---

## 2. Objetivos

- Toda probabilidad principal sale con IC 90% (bootstrap) y un nivel: Alta / Media / Baja.
- Atípicos detectados a nivel partido (flags con razón) y a nivel métrica (z robusto). Siempre marcados en gráficos. Modo seleccionable: marcar, atenuar, excluir.
- Pesos de contexto por partido: recencia, local/visita, tier de competición, atípico. Ajuste por fuerza del rival cuando hay datos.
- Nombres legibles en toda pantalla y en todo archivo exportado: equipo, rival, jugador, competición, árbitro.
- Dossier IA en Markdown + JSON + ZIP de CSVs.
- Corrección de los errores de cálculo listados en la sección 8.
- Código modular y con pruebas en `analysis/`.

## 3. No-objetivos

- No se obtienen cuotas de casas de apuestas de ninguna fuente. La calculadora manual de EV existente se conserva como utilidad secundaria.
- No se cambia Bronze. Silver solo recibe columnas aditivas en `silver_match_lineups` (sección 7.2). Gold solo recibe tablas y columnas nuevas (aditivo).
- No se toca `transform/sqlite_to_sqlserver.py` ni la integración Power BI.
- No se agrega aprendizaje automático (boosting, redes). Con 3 a 25 partidos por equipo no hay base para ello.
- No se rediseña el login ni el flujo de cartelera. Solo se agrega un aviso cuando se usan credenciales por defecto.
- No se adapta a móvil.

## 4. Anti-objetivos (sería un fracaso aunque funcione)

- Mostrar números inventados cuando faltan datos. Hoy los KPI muestran "1X 75%" por defecto si no hay picks. Debe decir "Sin datos suficientes".
- Falsa precisión: una probabilidad con decimal y sin intervalo.
- Llamar "valor" o "+EV" a algo que no se compara con una cuota real.
- Un ID numérico visible en pantalla o en el dossier.
- Probabilidad conjunta de combinada que ignora correlación entre patas de goles.

## 5. Restricciones

- Stack existente: Python 3.12, Streamlit, pandas, numpy, scipy, plotly, SQLAlchemy, SQLite. `requirements.txt` es lo que instala Streamlit Cloud. No agregar matplotlib ni mplsoccer a la app; todo gráfico en Plotly.
- Streamlit Cloud tiene disco efímero: el primer análisis descarga datos. Cada partido cuesta 4 llamadas a la API (1 general + 3 de stats por período). La fuerza de rivales cuesta 1 llamada por rival distinto (solo marcadores). Debe cachearse y fallar sin romper la app.
- La API de 365scores no está documentada. Todo parseo defensivo. Hechos verificados el 2026-12-05 contra JSON real (partido LaLiga finalizado y partido Serie A programado):
  - `games/results?competitors=<id>` devuelve ~26 partidos en orden descendente (más reciente primero) con `paging`. El corte `[:N]` actual toma los más recientes; correcto.
  - Eventos: `eventType.id` 1 = "Gol" (subtipos "Gol de campo", "Penalti"; verificar autogol con datos), 2 = "Tarjeta amarilla", 1000 = "Substitution" (en inglés). Roja no observada: el constructor acepta id 3 o 4, o nombre que contenga "roja" o "red". Cada evento trae `gameTime` y `addedTime` separados: minuto 45 con `addedTime` 2 es descuento del 1T.
  - Tiros (`chartEvents.events`): `outcome.name` ∈ {"Gol", "Atajado", "Bloqueado", "Fallado"} (posible "Poste"); `line` = profundidad, `side` = lateral, `xg` y `xgot` como texto, `bodyPart`, `goalDescription`, `time` como "7'".
  - Stats de equipo (`game/stats`): 44 métricas por período, no 7. Incluyen "Total Remates", "Remates bloqueados", "Remates dentro del área", "Goles esperados", "Goles esperados recibidos", "Grandes chances", "Pelotas al poste", "Total de pases", "Pases completados", "Faltas recibidas", además de las 7 ya mapeadas.
  - Lineups: `statusText` ∈ {"Starting", "Substitute", "Missing", "Doubtful", "Management"}; cada jugador trae `position.name` ("Portero", "Defensor", "Mediocampista", "Delantero"), `formation.name`, `ranking` (rating), y `stats` con tipos 27 Goles, 26 Asistencias, 3 Total Remates, 4 Remates a Puerta, 5 Remates Fuera, 6 Remates bloqueados, 76 Goles esperados, 79 xGOT, 30 Minutes, más los ya parseados. Los "Missing" traen `injury.reason` y `injury.expectedReturn`.
  - Partido programado de liga grande: el JSON ya trae `officials` (árbitro con nombre), `lineups.isProbable` y las bajas/dudas de ambos equipos. `hasBets` es falso en todos los casos probados: no hay cuotas.
  - Partidos de ligas menores o amistosos pueden venir sin stats, sin tiros y sin lineups; `hasStats`, `hasShotChart`, `hasLineups` lo indican.
- Muestra por equipo entre 3 y 25 partidos. Todo debe degradar con n=3 (mostrar "muestra insuficiente", nunca romper).
- Interfaz en español. Identificadores de código en inglés.
- Los Gold existentes del dueño deben seguir funcionando. `create_all` no agrega columnas a tablas existentes, así que hace falta un helper de migración aditiva (`ALTER TABLE ADD COLUMN` si falta) y un backfill desde Silver.
- Verificar API vigente de Streamlit antes de escribir UI (por ejemplo `use_container_width` está en vías de deprecación en versiones recientes).

## 6. Enfoques considerados

| Enfoque | Qué implica | Costo | Riesgo |
|---|---|---|---|
| **1. Reestructurar en módulos, conservar ETL** (elegido) | `app.py` orquestador delgado; `ui/` por página; `analysis/` por responsabilidad; Gold gana `fact_shot`, `fact_event`, `dim_team_strength`, tarjetas por jugador | Alto | Bajo: cada pieza aislada y testeable |
| 2. Parchar en sitio | Corregir bugs dentro de `app.py` (1338 líneas), sumar gráficos a tabs existentes, toggle de atípicos | Medio | Alto: el archivo pasa de 2000 líneas, contexto y dossier quedan a medias |
| 3. Reescribir desde cero (otro almacenamiento, otro framework) | Nuevo repo | Muy alto | Rompe despliegue y Power BI que ya funcionan |

El dueño habla de resultados, no de herramientas; aceptó la recomendación 1. El 3 se descarta por romper lo que funciona. El 2 se descarta porque no permite dossier ni contexto limpios.

---

## 7. Diseño

### 7.1 Arquitectura de módulos

```
app.py                       # auth, cartelera, validación, carga de datos, llama a ui/
ui/
  theme.py                   # paleta, layout base Plotly, colores local/visitante/atípico
  components.py              # tiles honestos, badge de confianza, tabla con nombres, aviso "sin datos"
  page_overview.py           # resumen: tiles + ranking de señales con IC
  page_form.py               # rendimiento: timelines, distribuciones, lista de atípicos
  page_context.py            # contexto: rivales y su fuerza, competición, local/visita, descanso, árbitro
  page_markets.py            # goles FT/1T/2T, HT/FT correcto, matriz de marcadores
  page_props.py              # tiros, remates, córners, faltas, tarjetas (Binomial Negativa)
  page_players.py            # jugadores por 90 minutos, props con minutos, mapa de tiros
  page_parlays.py            # combinadas con probabilidad conjunta exacta
  page_export.py             # dossier IA (MD, JSON, ZIP) + calculadora manual EV
analysis/
  robust.py                  # flags de partido, z robusto por métrica, pesos de atípico
  context.py                 # decaimiento, local/visita, tier de competición, descanso, peso final
  strength.py                # fuerza de rivales: fetch results API (solo marcadores) + cache en Gold
  models.py                  # lambdas con shrinkage y mezcla xG, matriz Dixon-Coles, HT/FT conjunto, conteos NB
  confidence.py              # bootstrap ponderado, IC 90%, tiers, acuerdo entre variantes
  parlays.py                 # prob conjunta desde matrices, flags de independencia asumida
  players.py                 # tasas por 90 minutos, minutos esperados, props jugador
  dossier.py                 # genera MD, JSON y ZIP
  probabilities.py           # se conserva: poisson_pmf, calculate_fair_odd, dixon_coles_tau. El resto se elimina.
db/
  models/gold_models.py      # + FactShot, FactEvent, DimTeamStrength; columnas nuevas (ver 7.2)
  migrations.py              # ensure_schema(): create_all + ALTER TABLE ADD COLUMN faltantes
transform/silver_to_gold.py  # + fact_shot, fact_event, tarjetas por jugador, flags de roja y stats faltantes
tests/                       # pytest sobre analysis/ y transform/
```

Se eliminan `analysis/shot_map.py` y `analysis/player_heatmap.py` (apuntan a tablas inexistentes; su función pasa a `page_players.py` en Plotly).

### 7.2 Datos: cambios en Gold (todos aditivos)

**`fact_team_match`** (columnas nuevas):
- `first_red_for_minute` (float, null): minuto de la primera roja del equipo. Desde eventos.
- `first_red_against_minute` (float, null): ídem del rival.
- `stats_missing`, `stats_missing_ht`, `stats_missing_2h` (int): 1 si el JSON trae `hasStats` falso o si SOT, remates, córners y faltas de ese período son todos 0 a la vez. Las tres llamadas de stats (FT, `filterId=6`, `filterId=8`) fallan de forma independiente, por eso una bandera por período.
- Ampliación de `STAT_MAP` (for/against, en los 3 períodos como las demás): "Total Remates" → `total_shots` (directo; hoy se calcula SOT + fuera y omite los bloqueados), "Remates bloqueados" → `shots_blocked`, "Remates dentro del área" → `shots_inside_box`, "Grandes chances" → `big_chances`, "Pelotas al poste" → `woodwork`, "Pases completados" → `passes_completed`, "Total de pases" → `passes_total`.
- xG: `xg_for` / `xg_against` toman "Goles esperados" / "Goles esperados recibidos" de stats cuando existen; si no, suma del shotmap; si no hay ninguna fuente, **NULL** (hoy queda 0.0 y el modelo lo lee como "cero xG real"). Columna `xg_source` ∈ {"stats", "shotmap", NULL}.

Corrección en el cálculo de goles de primer tiempo: el filtro actual `game_minute <= 50` cuenta goles del 46 al 50 como de 1T. Pasa a `<= 45`. Si la API trae `addedTime` separado, el minuto 45 incluye descuento, que es lo correcto.

**`silver_match_lineups`** (columnas aditivas; `bronze_to_silver.py` las llena desde `stats` y `position` del jugador): `goals`, `assists`, `total_shots`, `shots_on_target`, `shots_off_target`, `shots_blocked`, `xg`, `xgot`, `rating`, `position_name`, `formation_name`. Si el jugador no tiene `stats` (no jugó), quedan NULL.

**`fact_player_match`** (columnas nuevas):
- `yellow_cards`, `red_cards` (int): desde `silver_match_events` por `primary_player_id`, con `event_type_name` que contenga "amarilla" o "roja"/"red" (minúsculas) o id 2/3/4. Segunda amarilla cuenta como roja.
- `assists`, `rating`, `shots_blocked`, `xgot`, `position_name` (texto: Portero / Defensor / Mediocampista / Delantero), `formation_line` (int, 1 a 4 desde `yardFormation.line`).
- `goals`, `total_shots`, `shots_on_target`, `xg`: se toman de las stats del jugador en lineups cuando existen; si no, del shotmap como hoy. Columna `stats_source` ∈ {"lineup", "shotmap", NULL}.

Corrección de SOT por jugador desde shotmap: hoy cuenta "poste" como tiro a puerta. Las casas no lo cuentan. SOT = "Gol" + "Atajado" únicamente.

**`fact_shot`** (nueva, grano 1 tiro): `match_id, date_key, team_id, opponent_id, player_id, minute, xg, xgot, body_part, outcome_name, is_goal, is_on_target, position_x, position_y`.

**`fact_event`** (nueva, grano 1 evento): `match_id, date_key, team_id, minute, event_type_name, event_sub_type, primary_player_id, secondary_player_id, is_goal, is_yellow, is_red, is_sub`.

**`dim_team_strength`** (nueva): `team_id, team_name, matches_n, ppg, gf_pg, ga_pg, gd_pg, fetched_at, source`. Llenada por `strength.py`.

**`dim_competition`** (columna nueva): `tier` (int). Heurística por palabras clave del nombre: "Amistoso"/"Friendly" o "Sub"/"U19"/"U20"/"U21"/"U23"/"Reserv"/"Juvenil" → 4; "Copa"/"Cup"/"Pokal"/"Coppa"/"Coupe"/"Taça" → 2; "Champions"/"Libertadores"/"Sudamericana"/"Europa"/"Conference"/"Concacaf"/"AFC"/"CAF" → 3; resto → 1.

**Migración y backfill**: `db/migrations.py::ensure_schema()` se llama desde `init_db()`: `create_all` más `ALTER TABLE ADD COLUMN` para cada columna faltante en Silver y Gold. Tabla nueva `meta_info(key, value)` en Gold con `schema_version`. Si la versión guardada es menor que la del código, al iniciar la app se reprocesa **todo desde Bronze** (Bronze conserva el JSON crudo de cada partido, así que Silver y Gold se reconstruyen completos con las columnas nuevas) con barra de progreso, y se actualiza la versión. Además botón en barra lateral "Reprocesar todo desde Bronze".

### 7.2.1 Selección de la muestra ("últimos N")

Hoy la app carga todas las filas del equipo en Gold y solo descarga si la tabla está vacía: pedir 5 cuando hay 25 usa 25; pedir 15 cuando hay 8 usa 8. Regla nueva:

- La muestra de análisis son las **N filas más recientes por `date_key`** del equipo en Gold, con N el valor del slider.
- Antes de analizar, la app consulta `games/results` del equipo (1 llamada), toma los N partidos finalizados más recientes y descarga **solo los que no están en Gold** (hoy se re-descargan todos). "Forzar actualización" re-descarga los N.
- Si tras descargar hay menos de N (equipo nuevo, API sin cobertura), se analiza con lo que hay y la pantalla y el dossier dicen "muestra disponible: X de N".
- Rango de recencia, n_ef, niveles, bootstrap y tabla "últimos N" del dossier usan esa muestra y nada más.

### 7.3 Atípicos (`analysis/robust.py`)

**Nivel partido** (flags, cada uno con texto de razón en español):

| Flag | Condición | Efecto |
|---|---|---|
| `roja_temprana` | roja propia o rival antes del minuto 60 | atípico |
| `goleada` | diferencia de goles ≥ 4 | atípico |
| `tiempo_extra` | algún evento con `gameTime` > 90 (el descuento va aparte en `addedTime`) o `statusText` de prórroga/penales | atípico |
| `sin_stats` | `stats_missing = 1` | peso 0 en métricas de conteo, siempre; goles sí se usan |
| `competicion_menor` | tier 4 | atípico |

**Nivel métrica** (z robusto): para cada métrica en {goles a favor, goles en contra, xG a favor, xG en contra, SOT a favor/en contra, córners a favor/en contra, faltas, amarillas, posesión}: z = 0.6745 × (x − mediana) / MAD. |z| > 3.5 marca ese valor como atípico para esa métrica. Con n < 5 no se calcula (solo flags). Si MAD = 0, usar desviación absoluta media × 1.2533; si sigue en 0, no hay atípicos en esa métrica.

**Modo** (selector en barra lateral, persistente en sesión):
- `marcar`: peso 1.0, solo se señalan.
- `atenuar` (por defecto): peso 0.3 en filas con flag y en valores atípicos por métrica.
- `excluir`: peso 0.

Peso final de la fila = peso de contexto × peso de atípico. Gráficos siempre marcan atípicos aunque el modo sea `marcar` (marcador hueco con borde rojo, hover con la razón). `page_form.py` lista "Partidos atípicos detectados" con nombre del rival, fecha, competición y razón.

### 7.4 Contexto (`analysis/context.py`, `analysis/strength.py`)

Peso de contexto por fila w = recencia × sede × tier:

- **Recencia**: exponencial por orden (no por días; el calendario se congestiona). w = 0.5^(rango / H), rango 0 = más reciente, H = 6 por defecto. Slider en barra lateral de 3 a 12.
- **Sede**: al estimar al local, sus partidos de local pesan 1.0 y los de visita 0.6. Simétrico para el visitante. No se parte la muestra en dos (n muy pequeño).
- **Tier de competición**: tier 1 → 1.0, tier 2 → 0.85, tier 3 → 0.9, tier 4 → 0.5.
- **Fuerza del rival** (`strength.py`): por cada rival distinto en la muestra usada (a lo sumo 2N; con N = 10, 20 llamadas), llamada a `games/results?competitors=<id>` (ya usada por el pipeline) y de ella solo marcadores de los últimos 15 partidos finalizados: ppg, gf_pg, ga_pg, gd_pg. Se ejecuta automáticamente al confirmar el análisis, en paralelo (4 hilos), timeout 8 s por llamada y presupuesto total 40 s; lo que no llegue queda sin datos. Cache en `dim_team_strength` con TTL 7 días (en Streamlit Cloud el disco es efímero: la caché es de mejor esfuerzo, se acepta). Interruptor en barra lateral "Ajustar por fuerza del rival" (encendido por defecto). Ajuste por rival (strength of schedule) multiplicativo: gf_ajustado = gf × (media_ga_rivales / ga_pg_rival) acotado a [0.6, 1.6]; ga_ajustado = ga × (media_gf_rivales / gf_pg_rival) acotado igual. **Regla de reproducibilidad**: el modelo titular usa el ajuste solo si ≥ 70% del peso de la muestra tiene datos de fuerza; si no, usa la versión sin ajuste y lo dice. Las tablas muestran ambas columnas (sin ajuste / ajustado) y el dossier registra qué rivales tenían datos y cuándo se obtuvieron. Si la API falla por completo, el análisis continúa sin ajuste y lo anuncia.
- **Descanso**: días entre partidos consecutivos dentro de la muestra, y días desde el último partido hasta el partido a analizar. Se muestra; ≤ 3 días marca "congestión". No entra en los pesos.
- **Árbitro**: el JSON del partido a analizar (1 llamada a `game/?gameId=`, cacheada 30 minutos) trae `officials` con nombre en ligas grandes. Se muestra su historial de `dim_referee` (partidos, promedio de amarillas y rojas) si ya lo vimos; si no, "sin historial". Si no hay `officials`, tabla de árbitros vistos en la muestra con nombre.
- **Bajas, dudas y alineación probable** (misma llamada): de `lineups.members` de cada equipo se listan los `Missing` y `Doubtful` con nombre, posición, motivo (`injury.reason`) y retorno esperado; y si `lineups.isProbable` es verdadero, los 11 probables. Los jugadores `Missing` se marcan "no disponible" y salen de los props; los probables titulares se destacan en la tabla de jugadores. Si el partido no trae lineups, la sección dice "sin información de bajas" y nada más cambia.

### 7.5 Modelos (`analysis/models.py`)

**Lambdas de goles**, tres variantes, todas con pesos w:

1. `goles`: ataque_local = media ponderada de gf (ajustado por rival); defensa_visitante = media ponderada de ga (ajustado). λ_local = (ataque_local + defensa_visitante) / 2. La sede ya entra por los pesos (partidos de local del local pesan 1.0 y los de visita 0.6; simétrico para el visitante), así que **no** se multiplica además por una ventaja local: sería contar la sede dos veces. Solo si un equipo no tiene ningún partido en la sede que le toca (peso de sede nulo), se aplica un factor fijo 1.10 al local y 0.91 al visitante y se avisa. Shrinkage hacia prior: λ = (n_ef × λ_datos + k × prior) / (n_ef + k), con k = 3 partidos ficticios, n_ef = suma de pesos, prior 1.40 local y 1.15 visitante (promedio de ligas).
2. `xg`: mismo procedimiento con `xg_for` / `xg_against`. Solo si el xG existe en ≥ 70% del peso de la muestra; si no, la variante no se produce.
3. `mezcla` (titular en pantalla): 0.5 × goles + 0.5 × xg cuando existe xg; si no, igual a `goles`.

Períodos: FT, 1T y 2T con el mismo procedimiento sobre sus columnas. Se reescala para que λ_1T + λ_2T = λ_FT conservando la proporción de los datos, así las pestañas no se contradicen.

**Dixon-Coles**: se conserva tau con rho fijo en −0.10 (no estimable con 10 partidos). Matriz 0..8 goles. Mercados derivados de la matriz: 1X2, doble oportunidad, DNB, BTTS, O/U totales, totales por equipo, portería a cero, gana a cero, marcadores más probables.

**HT/FT correcto**: matriz 1T (DC con lambdas 1T) convolucionada con matriz 2T (Poisson independiente con lambdas 2T). Para cada marcador al descanso (h1, a1) y cada marcador del 2T (h2, a2), el final es (h1+h2, a1+a2). Las 9 celdas HT/FT salen de esa conjunta y suman 1. El marginal FT de esa conjunta puede diferir levemente del modelo FT directo; la pestaña lo aclara en una línea. Se agregan "gana ambas mitades" y "gol en ambas mitades" como mercados derivados.

**Conteos** (SOT, remates, córners, faltas, amarillas), por equipo y lado: media ponderada m y varianza ponderada v. Si v > 1.1 × m → Binomial Negativa con r = m² / (v − m), acotado r ≥ 0.5. Si no → Poisson. El total del partido = convolución numérica de las dos distribuciones (soporte 0..60). Definición de remates: "Total Remates" de stats (incluye bloqueados); si falta, SOT + fuera + bloqueados; si tampoco hay bloqueados, SOT + fuera y se marca `total_shots_source`. Períodos: FT para todos; 1T para SOT, córners y faltas, calculado con las columnas `_ht` y excluyendo filas con `stats_missing_ht` (si quedan menos de 4 filas válidas, el mercado 1T no se muestra). Probabilidad de roja en el partido: proporción ponderada de partidos con alguna roja (de ambos equipos), con shrinkage hacia 0.17 con k = 5. Se eliminan los pisos arbitrarios actuales (`max(..., 4.0)`).

**Monte Carlo**: se elimina como "modelo". Era Poisson independiente y contradecía al Dixon-Coles. Los percentiles de conteos salen de los cuantiles analíticos de NB/Poisson.

**Empírico**: frecuencias ponderadas observadas (BTTS, Over 1.5/2.5/3.5, portería a cero, gol en 1T) mostradas junto al modelo para ver acuerdo.

### 7.6 Confianza (`analysis/confidence.py`)

- **Bootstrap**: B = 400 remuestreos **uniformes** con reemplazo de las filas de cada equipo; cada fila remuestreada conserva su peso w y las lambdas se recalculan con esos pesos (así la ponderación entra una sola vez). En cada remuestreo se recalculan las probabilidades de los mercados que entran al ranking (lista abajo). Percentiles 5 y 95 → IC 90%.
- **Valor central**: el número que se muestra y exporta es siempre el estimador puntual (`mezcla` sobre la muestra completa). El IC del bootstrap es la banda alrededor de él; si el puntual cae fuera de la banda, la banda se ensancha hasta incluirlo. Un solo número por mercado en toda la app.
- **Mercados que entran al bootstrap y al ranking** (acota el costo): 1X2, doble oportunidad, DNB, BTTS; O/U goles 1.5, 2.5, 3.5; totales por equipo 0.5 y 1.5; gol en 1T (Over 0.5 1T); y para SOT, córners, faltas y amarillas las tres líneas centradas en la media (la línea .5 inmediatamente inferior a la media, la siguiente y la anterior). El resto de líneas se muestra en las tablas completas sin IC.
- **Deduplicación y ventana de utilidad**: por cada mercado y línea se muestra un solo lado, el que tiene P50 ≥ 50%. Al ranking "Señales" y al top 10 del dossier entran solo mercados con probabilidad puntual entre 55% y 92% (cuota justa entre 1.09 y 1.82). Lo que queda fuera (Under 5.5, Over 0.5 al 97%, 1X al 95%) no es señal, es trivialidad, y vive solo en las tablas completas.
- **Nivel por mercado**:
  - `Alta`: n_ef ≥ 8 en ambos equipos, ancho de IC ≤ 12 puntos, variantes `goles`/`xg`/empírico dentro de 10 puntos entre sí.
  - `Media`: n_ef ≥ 5 y ancho ≤ 20.
  - `Baja`: lo demás. Con n < 5 todo es `Baja` y se dice por qué.
- **Ranking "Señales"** (reemplaza "Radar de Oportunidades"): orden por el límite inferior del IC (P05). Barra P05–P50–P95 coloreada por nivel. Sin umbral fijo; se muestran las 15 primeras con filtro por nivel y por familia de mercado. Sin Kelly ni "+EV".

### 7.7 Combinadas (`analysis/parlays.py`)

- Patas derivadas de la matriz FT (1X2, DC, DNB, BTTS, O/U, totales por equipo, portería a cero): probabilidad conjunta exacta sumando las celdas de la matriz que cumplen todas las condiciones. Patas de 1T o 2T: igual sobre la conjunta HT×2T.
- Patas de conteo (córners, SOT, faltas, tarjetas): independencia asumida, con etiqueta visible "independencia asumida".
- Cada combinada muestra: probabilidad conjunta, cuota justa (1/P), nivel = el mínimo de sus patas, y si contiene patas correlacionadas resueltas exactamente.
- Presets: "Conservadora" (2 patas) y "Equilibrada" (3 patas), elegidas del conjunto ya filtrado por la ventana de utilidad (7.6), de familias distintas, con probabilidad puntual por pata ≤ 85% (evita patas a cuota 1.05) y ordenadas por P05. Se elimina "Agresiva" y el vocabulario de marketing ("Océano Azul", "Sweet Spot", "+EV"). Se conserva el constructor manual, que sí permite cualquier pata.

### 7.8 Jugadores (`analysis/players.py`, `ui/page_players.py`)

- Tabla por nombre: Jugador, Equipo, Posición (POR/DEF/MED/DEL desde `formation_line`), PJ, Titular, Minutos, y por 90 minutos: remates, SOT, goles, xG, pases clave, faltas, amarillas (ahora reales).
- Props: λ = tasa por 90 × minutos esperados / 90; minutos esperados = media ponderada de minutos recientes; si no jugó en los últimos 2 partidos, se marca "ausente reciente" y se baja al final. Mínimo 2 apariciones para mostrar props; si no, "muestra insuficiente". Mercados: P(≥1 SOT), P(≥2 SOT), P(gol), P(≥1 falta), P(≥2 faltas), P(amarilla), cada uno con cuota justa.
- Mapa de tiros: media cancha dibujada con formas Plotly (sistema de coordenadas de la API: `line` = profundidad 0–100, `side` = lateral 0–100; el constructor confirma orientación con datos reales). Marcadores con tamaño proporcional a xG y color por resultado (Gol / Atajado / Bloqueado / Fallado / Poste si aparece). Filtros por equipo y jugador. Hover: jugador, minuto, rival, xG, xGOT, parte del cuerpo.
- Barras: top 8 por equipo en SOT por 90, y goles vs xG acumulado (quién sobre o sub rinde).

### 7.9 Gráficos (`ui/`)

Paleta fija: local azul `#2563EB`, visitante naranja `#EA580C`, atípico rojo `#DC2626` hueco, neutro gris `#94A3B8`. Misma en todos los gráficos. Todo Plotly.

1. **Timeline de rendimiento** (uno por equipo): eje x = partido (fecha + nombre del rival), barras goles a favor hacia arriba y en contra hacia abajo, líneas xG a favor y en contra, línea de media móvil ponderada (con los pesos de contexto), símbolo de marcador por tier de competición, borde rojo en atípicos, hover con razón del flag y sede.
2. **Distribución de métricas**: caja + puntos por métrica (goles, xG, SOT, córners, faltas, amarillas), ambos equipos lado a lado, puntos atípicos rojos huecos.
3. **Radar comparativo**: 7 ejes normalizados 0–100 (ataque xG, finalización goles−xG, defensa, SOT, córners, disciplina, posesión).
4. **Barras de mercados con IC**: barras horizontales en P50 con barra de error P05–P95, color por nivel, agrupadas por familia. Es el gráfico que responde "dónde hay señal".
5. **Matriz de marcadores**: heatmap con nombres de equipos en los ejes.
6. **Minuto de goles**: histograma en 6 tramos (0–15, 16–30, 31–45, 46–60, 61–75, 76–90+), marcados y recibidos, por equipo, desde `fact_event`.
7. **Mapa de tiros** (7.8).
8. **Contexto de rivales**: dispersión fuerza del rival (gd_pg) vs diferencia de goles obtenida en ese partido, por equipo, atípicos marcados; tabla de rivales con nombre, competición, fuerza, resultado, sede.
9. **Descanso**: barras de días entre partidos con línea en 3 días.
10. **HT/FT**: tabla de 9 celdas con nombres de equipos en vez de 1/X/2 cuando aplica.

### 7.10 Dossier IA (`analysis/dossier.py`, `ui/page_export.py`)

Nombres de archivo con nombres de equipos saneados y fecha. Tres descargas más una vista para copiar:

- **`dossier_<local>_vs_<visitante>_<fecha>.md`**. Secciones en este orden:
  1. Encabezado con prompt sugerido para la IA ("Actúa como analista cuantitativo de fútbol. Usa solo los datos de este documento. Señala la incertidumbre. No inventes cuotas.").
  2. Partido: equipos, competición, fecha, hora, estadio, árbitro con su historial si se conoce.
  3. Bajas, dudas y alineación probable por equipo (nombres, posición, motivo, retorno), o "sin información".
  4. Resumen de señales: top 10 con P50, IC 90%, nivel y familia.
  5. Contexto de cada equipo: tabla de últimos N partidos con fecha, rival (nombre), competición, sede, resultado, goles, xG, flags de atípico, peso usado.
  6. Fuerza de rivales: tabla con nombre, ppg, gd_pg, partidos considerados.
  7. Atípicos detectados y modo aplicado.
  8. Metodología y supuestos (texto corto: lambdas, shrinkage, DC, NB, bootstrap, pesos).
  9. Mercados completos por familia y período (tablas Markdown).
  10. Jugadores destacados (tabla por 90 con props; disponibilidad según bajas).
  11. Advertencias: n pequeño, xG ausente, stats faltantes, rivales sin fuerza, sin información de bajas.
  12. Glosario corto.
  Sin ningún ID en las tablas. Porcentajes con 1 decimal, lambdas con 2.
- **`dossier_<...>.json`**: mismo contenido estructurado. Claves en inglés snake_case. Los nombres van en los campos principales; los IDs solo dentro de un subobjeto `_ids` por entidad para trazabilidad.
- **`datos_<...>.zip`**: CSVs con nombres (`partidos_equipo.csv` con team_name, opponent_name, competition_name, referee_name, flags y pesos; `jugadores.csv`; `tiros.csv`; `eventos.csv`; `mercados.csv`; `senales.csv`; `fuerza_rivales.csv`) más el MD y el JSON.
- Vista `st.code` del Markdown para copiar y pegar directo en un chat de IA.

### 7.11 Correcciones puntuales

- Quitar `importlib.reload(analysis.probabilities)`.
- Consultas SQL con parámetros (`text()` + bind), no f-strings.
- Loaders hacen join con `dim_team`, `dim_competition`, `dim_referee` para nombres; orden por `date_key`.
- Tiles del resumen: si falta dato, tile en estilo "Sin datos suficientes". Nunca valores por defecto.
- Auth: si se están usando las credenciales por defecto (sin secrets ni variables de entorno), banner de advertencia visible. No se cambia el comportamiento.
- `pyproject.toml`: dependencias alineadas con `requirements.txt` (quitar matplotlib, mplsoccer, mplcursors; agregar streamlit, scipy, plotly, openpyxl; conservar pyodbc para el script de SQL Server).
- `README.md` y `DATA_DICTIONARY.md` actualizados con tablas y módulos nuevos.

### 7.12 Pruebas (`tests/`, pytest)

- `robust`: detección MAD en series sintéticas; flags con eventos sintéticos; MAD = 0 no explota.
- `context`: pesos de recencia decrecen y son positivos; tier por nombre de competición; peso final = producto.
- `models`: matriz DC suma 1; 1X2 suma 1; HT/FT 9 celdas suman 1; NB elegido cuando v > 1.1m y Poisson si no; convolución de totales suma 1; shrinkage con n_ef = 0 devuelve el prior; reescalado 1T + 2T = FT.
- `confidence`: IC contiene al P50; con n < 5 nivel `Baja`.
- `parlays`: conjunta ≤ mínimo de patas; patas excluyentes dan 0; Over 2.5 + BTTS conjunta mayor que el producto de marginales (correlación positiva).
- `players`: por 90 con minutos 0 no divide por cero; "ausente reciente".
- `dossier`: el MD no contiene patrones de ID numérico en tablas; el JSON carga y tiene las claves de nivel superior; el ZIP tiene los 7 CSVs.
- `bronze_to_silver`: con los JSON reales guardados en `tests/fixtures/` (partido LaLiga 4750685 finalizado con stats, tiros y lineups; partido Serie A 4732607 programado con bajas y árbitro; partido amistoso 4788258 sin cobertura) se parsean stats de jugador, posición, rating, eventos con `addedTime`, y los tres períodos de stats de equipo. El constructor puede llamar a la API durante la construcción para ampliar las fixtures.
- `silver_to_gold`: desde esas mismas fixtures se construyen `fact_shot`, `fact_event`, tarjetas por jugador, `first_red_*_minute`, `stats_missing*`, `total_shots` directo, `xg_source`.
- Humo de UI: lanzar `streamlit run app.py --server.headless true` unos segundos y verificar que no hay traza de excepción en el log.

### 7.13 Lo que queda al constructor

- Estilo fino de Plotly, dimensiones de la media cancha, orden exacto de pestañas.
- Redacción exacta de etiquetas y textos en español.
- B del bootstrap entre 300 y 500; rho entre −0.08 y −0.13.
- Firmas internas de funciones y estructura de los dicts de retorno.
- Cómo mostrar el progreso del backfill y del fetch de fuerza de rivales.
- Qué hacer con el tab de glosario actual: se puede conservar recortado.

### 7.14 Entrega

- Carpeta de trabajo: `extracted/football_etl_pipeline-main`. Se inicializa git local ahí para control de cambios durante la construcción.
- Entregable: la carpeta modificada más un ZIP `football_etl_pipeline-mejorado.zip` en el escritorio del dueño, listo para subir a su repo de GitHub y redeplegar en Streamlit Cloud.
- Validación final con el dueño: el constructor no tiene los `data/*.db` del dueño. Tras la entrega, el dueño abre la app con sus bases, el reprocesamiento desde Bronze corre solo, y revisa un partido real. Lo que falle ahí vuelve como corrección.
- Nada se guarda en la memoria del asistente (pedido explícito del dueño).

---

## 9. Decisiones tomadas tras la revisión del constructor

Un revisor leyó el documento sin contexto y dejó 8 preguntas. Ninguna requería al dueño; se resolvieron así (todas revisables):

1. **"Últimos N"**: N filas más recientes por fecha; se descargan solo las que faltan; se informa "X de N" (7.2.1).
2. **Ventaja local**: la sede entra solo por pesos; no hay multiplicador adicional salvo muestra sin partidos en esa sede (7.5).
3. **Conteos por período**: se conservan SOT, córners y faltas de 1T con bandera `stats_missing_ht` propia (7.2, 7.5).
4. **Remates totales**: "Total Remates" de stats con cascada de respaldo y columna de fuente (7.5).
5. **Ranking útil**: un lado por mercado, ventana 55–92%, líneas centradas en la media, presets con pata ≤ 85% (7.6, 7.7).
6. **Fuerza de rivales**: automática, en paralelo, acotada a los rivales de la muestra, con interruptor, y regla del 70% para entrar al modelo titular (7.4).
7. **Acceso a la API**: el constructor sí puede llamarla; fixtures reales ya guardadas; `gameTime` confirmado sin descuento (7.3, 7.12).
8. **Bootstrap**: remuestreo uniforme con pesos conservados; el valor mostrado es el puntual y el IC es la banda (7.6).

---

## 8. Errores que se corrigen (lista cerrada)

| # | Error actual | Corrección |
|---|---|---|
| 1 | HT/FT calcula P(1T) × P(2T) (mercado "ambas mitades" mal etiquetado) | Conjunta HT×2T, 9 celdas correctas |
| 2 | Combinadas multiplican probabilidades asumiendo independencia | Conjunta exacta desde matrices para goles; etiqueta cuando se asume independencia |
| 3 | P(tarjeta) jugador siempre 0% (columna inexistente) | `yellow_cards`/`red_cards` en `fact_player_match` desde eventos |
| 4 | KPIs con valores inventados cuando no hay picks | Tile "Sin datos suficientes" |
| 5 | Monte Carlo Poisson independiente contradice DC | Se elimina; cuantiles analíticos |
| 6 | "Sobredispersión" prometida pero Poisson simple | NB con r estimado, fallback Poisson |
| 7 | Roja hardcodeada en λ = 0.18 | Estimada de datos con shrinkage |
| 8 | Pisos arbitrarios `max(..., 4.0)` en SOT y córners 1T | Eliminados |
| 9 | Goles de 1T con minuto ≤ 50 | ≤ 45 |
| 10 | "Poste" contado como SOT en jugadores | Solo gol + atajado |
| 11 | Props de jugador ignoran minutos (suplente de 5 minutos = partido completo) | Tasa por 90 × minutos esperados |
| 12 | Sin manejo de atípicos | Sección 7.3 |
| 13 | Sin contexto (recencia, rival, competición) | Sección 7.4 |
| 14 | IDs en pantalla (`opponent_id`, `player_id`) y en CSV | Join con dimensiones; nombres en todo |
| 15 | `shot_map.py` / `player_heatmap.py` apuntan a tablas inexistentes | Eliminados; mapa de tiros en la app |
| 16 | Rolling averages, xG, eventos, posesión, árbitro calculados pero sin uso | Usados en 7.5, 7.9, 7.4 |
| 17 | `importlib.reload` en producción, SQL por f-string | Quitado; parámetros bind |
| 18 | Kelly y "+EV" sin cuota real | Eliminados de rankings; calculadora manual se conserva aparte |
| 19 | `total_shots` = SOT + fuera, omite remates bloqueados (subestima ~30%) | "Total Remates" directo de stats |
| 20 | xG = 0.0 cuando no hay shotmap; el modelo lo lee como cero real | xG oficial de stats primero, shotmap después, NULL si no hay fuente |
| 21 | Solo 7 de 44 stats de equipo se aprovechan | Mapa ampliado: bloqueados, dentro del área, grandes chances, poste, pases |
| 22 | Stats de jugador (goles, asistencias, SOT, xG, rating, posición) ignoradas; se derivan del shotmap que a veces no existe | Parseo de `stats` y `position` del lineup; shotmap como respaldo |
| 23 | Árbitro, bajas y alineación probable del partido a analizar nunca se consultan aunque la API los trae | Sección 7.4 |
