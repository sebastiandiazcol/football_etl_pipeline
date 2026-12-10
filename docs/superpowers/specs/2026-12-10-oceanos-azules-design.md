# Diseño: cuotas reales, mercados ampliados, sesgo entre ligas, interfaz y exportación

Fecha: 2026-12-10
Estado: aprobado por el dueño en conversación (resumen corto); este documento lo detalla.
Rama: `oceanos-azules`. Base: `mejoras-visuales` (105 pruebas en verde).

---

## 1. Intención y por qué

El dueño decide apuestas con esta app. Hoy la app da probabilidad e intervalo, pero:

- solo mira un puñado de líneas (goles 1.5/2.5/3.5; tres líneas por conteo; casi nada por mitad);
- no sabe qué paga la casa, así que no puede decir dónde hay valor;
- usa el mismo promedio de goles para todas las ligas y mide a cada rival dentro de su propia liga;
- el árbitro se muestra pero no entra al modelo;
- algunos gráficos amontonan capas;
- el paquete para IA no lleva cuotas ni varias variables útiles.

Quiere encontrar "océanos azules": mercados menos vigilados (córners, tarjetas, faltas, tiros, mitades, totales
por equipo, hándicap, jugadores) donde el modelo y la casa discrepan a su favor, con rango amplio de líneas.

## 2. Objetivos

1. Cuotas reales de Rushbet y BetPlay por partido, sin intervención manual cuando el partido se empareja solo.
2. Todas las líneas útiles: goles 0.5 a 5.5; conteos en escalera completa; todo en tiempo completo, 1T y 2T.
3. Hándicap asiático (líneas .5 y enteras) y europeo de 3 vías.
4. Valor contra el mercado, con margen de la casa quitado y el intervalo del modelo tenido en cuenta.
5. Árbitro dentro del modelo de tarjetas y faltas.
6. Promedios por liga y corrección cuando los equipos vienen de ligas distintas.
7. Registro de predicciones y calibración (saber si el modelo acierta).
8. Interfaz sin capas amontonadas; tablas largas reemplazadas por selector + una vista.
9. Paquete IA con cuotas, valor, árbitro, liga, calibración y más variables.

## 3. No-objetivos

- No se apuesta automáticamente ni se inicia sesión en ninguna casa.
- No cuotas en vivo: solo prepartido.
- No hándicap asiático de cuarto (.25/.75), ni marcador exacto contra cuota, ni mercados por intervalos de minutos.
- No aprendizaje automático. No cambia Bronze/Silver.
- No raspado de páginas de árbitros de terceros (frágil, protegido). El historial del árbitro sale de la base propia
  más una entrada manual opcional.

## 4. Anti-objetivos

- Llamar "valor" a algo sin cuota real, o con cuota de un mercado distinto al modelado.
- Marcar valor cuando el modelo contradice al mercado por mucho sin avisar que lo más probable es error del modelo.
- Emparejar el partido equivocado en silencio.
- Que la app se rompa o se vuelva lenta si la casa no responde.
- Volver a amontonar: más mercados no puede significar más tablas apiladas.

## 5. Restricciones

- Stack actual (Python 3.12, Streamlit ≥ 1.49, pandas, numpy, scipy, plotly, SQLAlchemy, SQLite, requests). Sin
  dependencias nuevas.
- `analysis/` no importa Streamlit. Todo cambio de Gold es aditivo vía `db/migrations.py`.
- Fuente de cuotas (verificada 2026-12-10, JSON público sin autenticación, proveedor Kambi):
  - Lista: `https://us1.offering-api.kambicdn.com/offering/v2018/{op}/listView/football.json?lang=es_CO&market=CO&useCombined=true`
  - Partido: `https://us1.offering-api.kambicdn.com/offering/v2018/{op}/betoffer/event/{eventId}.json?lang=es_CO&market=CO`
  - `op` = `rsico` (Rushbet) o `betplay` (BetPlay). Mismos `eventId` en ambas.
  - Evento: `id, name, homeName, awayName, start` (UTC ISO), `group`, `path`, `state` (`NOT_STARTED`/`STARTED`).
  - Oferta: `criterion.label`, `criterion.englishLabel`, `criterion.lifetime`, `criterion.occurrenceType`,
    `betOfferType.englishName`, `outcomes[]` con `type` (`OT_ONE`, `OT_CROSS`, `OT_TWO`, `OT_OVER`, `OT_UNDER`,
    `OT_YES`, `OT_NO`…), `odds` (milésimas: 2150 = 2.15), `line` (milésimas: 4500 = 4.5), `participant`, `status`
    (`OPEN`/`SUSPENDED`; suspendida puede venir sin `odds`).
  - Fixtures reales guardadas: `tests/fixtures/kambi_listview_rsico.json` (40 eventos) y
    `tests/fixtures/kambi_event_1028946550.json` (Bayer Leverkusen – Beşiktaş, 613 ofertas).
- Uso personal y de baja frecuencia: 1 lista + 1 partido por casa y análisis, caché 5 minutos, `User-Agent` de navegador,
  timeout 10 s, sin reintentos agresivos.
- El análisis completo no puede tardar más de 1.5× lo actual con N = 10 (el bootstrap recalcula mercados 400 veces).
- Interfaz en español; identificadores en inglés. Nada de IDs en pantalla ni en el paquete.

## 6. Enfoques

| Enfoque | Qué es | Por qué sí / no |
|---|---|---|
| **A. JSON público de Kambi** (elegido) | Rushbet y BetPlay sirven su oferta desde el mismo proveedor, sin login | Estable, completo (600+ ofertas por partido), sin navegador. Depende de emparejar nombres |
| B. Raspado con navegador (Playwright) | Abrir la web de la casa y leer el DOM | Lento, frágil, no corre en Streamlit Cloud |
| C. API de pago de cuotas (The Odds API y similares) | Servicio con clave | Cuesta, no cubre Rushbet/BetPlay ni córners/tarjetas |
| D. Entrada manual | Lo que hay hoy | No escala a 100+ líneas |

El dueño dejó el cómo en manos del constructor. Se elige A; D queda como respaldo (utilidad manual ya existente).

---

## 7. Diseño

### 7.1 Cuotas (`analysis/odds.py`, nuevo)

- `fetch_event_list(op) -> list[dict]` y `fetch_event_offers(op, event_id) -> list[dict]`: `requests`, timeout 10 s,
  devuelven lista vacía ante cualquier fallo.
- `match_event(events, home, away, start_utc) -> (event | None, score, candidates)`:
  normaliza nombres (sin tildes, minúsculas, sin tokens `fc cf sc ac cd ca club deportivo de`), similitud
  `difflib.SequenceMatcher` más contención de tokens; exige inicio dentro de ±3 h, promedio ≥ 0.72 y cada equipo
  ≥ 0.55. Devuelve hasta 8 candidatos del mismo día ordenados por puntaje para elección manual. Nunca acepta
  un partido de otro día.
- `parse_offers(offers, home_kambi, away_kambi) -> DataFrame` con columnas
  `market_key, line, odd, outcome_type, offer_id, criterion, lifetime, status, mapped`.
  Mapeo por `criterion.englishLabel` (con el nombre del equipo sustituido por `{home}`/`{away}`), `betOfferType` y
  `lifetime`, hacia las claves del modelo (7.2). Lo no mapeado se conserva con `mapped = False` y su etiqueta en
  español (va al paquete IA como "otras cuotas de la casa").
- Mercados mapeados (FT, 1T, 2T cuando la casa los ofrece): 1X2, doble oportunidad, empate anula, ambos marcan,
  total de goles, goles por equipo, hándicap asiático (líneas .5 y enteras; las de cuarto se ignoran), hándicap
  3 vías, descanso/final, gol en ambas mitades, gana sin recibir; córners (total, por equipo, más córners),
  tarjetas (total, por equipo, más tarjetas, roja en el partido), tiros y tiros a puerta (total, por equipo, más
  tiros a puerta), faltas (total, por equipo). Jugadores: anota, tiros a puerta ≥ N, tiros ≥ N, faltas ≥ N,
  recibe tarjeta (emparejados por nombre con los jugadores de la base; sin emparejar → no mapeado).
- Margen: `devig(group)`; por oferta con todos sus resultados abiertos, probabilidad justa = (1/cuota) / Σ(1/cuota).
  Ofertas de un solo lado (jugadores) no se pueden limpiar: `fair_market = NaN`, se usa la implícita y se marca.
  Se guarda `overround` por oferta.
- `get_odds(home, away, start_utc, ops=("rsico","betplay"), event_id=None) -> OddsResult`
  (`status` ∈ `ok | sin_partido | sin_respuesta`, `event_name`, `match_score`, `candidates`, `odds` DataFrame largo
  con columna `house` ∈ {"Rushbet","BetPlay"}, `fetched_at`). `event_id` fuerza la elección manual.
- Tarjetas: la casa cuenta tarjetas (amarilla 1, roja 2 según reglas de la casa); el modelo cuenta amarillas. La
  comparación de tarjetas se marca `approx = True` y la interfaz lo dice.

### 7.2 Mercados ampliados (`analysis/models.py`, `analysis/confidence.py`, `analysis/parlays.py`)

- `MAX_GOALS` 8 → 10.
- Goles: líneas FT 0.5…5.5; 1T y 2T 0.5…3.5; por equipo FT 0.5…3.5, mitades 0.5…2.5.
- Hándicap asiático, perspectiva del local, líneas −3.5…+3.5 paso 0.5. Clave `ft.ah.<línea>.home|away`
  (también `ht.`). Línea .5: probabilidad directa. Línea entera: `prob` = P(gana) / (1 − P(nula)) y columna
  `push` = P(nula).
- Hándicap 3 vías, líneas −3…+3 enteras sin 0: `ft.h3w.<línea>.1|X|2`.
- Conteos (tiros a puerta, remates, córners, faltas, amarillas): períodos FT, 1T y **2T** (columnas `_2h`,
  bandera `stats_missing_2h`, mínimo 4 filas válidas como el 1T). Escalera: todas las líneas .5 cuya P(más de)
  cae entre 3% y 97%, máximo 14 por ámbito (total, local, visitante), siempre incluyendo las 3 centradas en la media.
  Clave igual que hoy con sufijo `_ht` / `_2h`.
- "Más X" (quién tiene más córners / tarjetas / tiros a puerta): `count.<fam>_1x2[_ht|_2h].1|X|2`, de las dos pmf
  asumiendo independencia.
- `parse_key` y `leg_mask` aprenden `ah` y `h3w` (las combinadas con hándicap de línea entera no son exactas).
- Ranking: entran al bootstrap todas las claves anteriores. La ventana 55–92% y "un lado por mercado" se mantienen
  para Señales.
- Rendimiento: `compute_all_markets` acepta `only_ranked=True` para el bootstrap y evita construir etiquetas y
  variantes; meta ≤ 1.5× el tiempo actual.

### 7.3 Liga y árbitro (`analysis/league.py` nuevo, `analysis/referee.py` nuevo)

**Promedio por liga.** `league_prior(competition_name) -> {home, away, source}`:
1. Base propia: si Gold tiene ≥ 40 partidos de esa competición, medias de goles local/visitante de esos partidos.
2. Tabla incluida `config/leagues.py` (≈ 40 competiciones por palabra clave: goles local/visitante típicos y
   `strength` 0.55–1.00). Valores aproximados, editables; el paquete IA dice la fuente.
3. Por defecto 1.40 / 1.15.
Los priors de 1T/2T conservan la proporción actual (0.44 / 0.56). `estimate_lambdas` recibe el prior como parámetro.

**Ligas distintas.** Liga dominante de un equipo = competición de tier 1 con más peso en su muestra.
Si las ligas dominantes difieren y ambas tienen `strength`: `rel = strength_local / strength_visitante`;
λ_local × `rel^0.5`, λ_visitante × `rel^-0.5`, factor acotado a [0.80, 1.25]. Siempre se avisa, el nivel de confianza
de los mercados de goles se limita a Media, y los conteos (sin corrección) llevan advertencia. Si falta `strength`
de alguna: sin corrección, advertencia, tope Media igual. Interruptor en barra lateral (encendido).

**Árbitro.** `referee_profile(name) -> {matches, cards_pg, fouls_pg, reds_pg}` desde **todo** Gold
(`fact_team_match` por `referee_id`, suma de ambos equipos por partido), no solo la muestra.
`referee_factor = shrink(media_árbitro, n, media_referencia, k = 8) / media_referencia`, acotado a [0.75, 1.35];
referencia = media de esa competición en Gold si hay ≥ 40 partidos, si no la global de Gold, si no 4.2 tarjetas y
24 faltas. Multiplica las medias de tarjetas y faltas de ambos equipos (y la probabilidad de roja, acotada).
Entrada manual en barra lateral: nombre del árbitro y sus tarjetas por partido (para cuando la API no lo trae o no
hay historial); tiene prioridad y cuenta como n = 20. Interruptor "Ajustar por árbitro" (encendido).

### 7.4 Valor (`analysis/value.py`, nuevo)

`value_table(markets, odds) -> DataFrame` une por `market_key` (mejor cuota entre casas, guardando ambas):
`odd, house, implied, fair_market, overround, edge = prob − fair_market, ev = prob·odd − 1,
ev_low = p05·odd − 1, prob_blend = (prob + fair_market)/2, ev_blend, kelly_quarter (sobre prob_blend), flag`.

- `Valor firme`: `ev_low > 0` y nivel ≠ Baja.
- `Valor posible`: `ev_blend > 0.02` y nivel ≠ Baja.
- `Revisar`: `|prob − fair_market| > 0.15` → "el modelo contradice mucho al mercado; lo más probable es que al modelo
  le falte información". Nunca se muestra como valor.
- Nicho (`niche = True`): familias córners, tarjetas, faltas, tiros, mitades, goles por equipo, hándicap, jugadores.
  "Océanos azules" = filas con valor firme o posible en familias nicho, ordenadas por `ev_low`.
- Comparaciones `approx` (tarjetas) solo pueden ser `Valor posible`.

### 7.5 Registro y calibración (`analysis/tracking.py` nuevo, Gold)

- Tabla `prediction_log`: `match_id, market_key, label, family, period, prob, p05, p95, tier, odd, house,
  fair_market, flag, created_at, home_name, away_name, fixture_date, outcome (NULL), settled_at`. Clave
  (`match_id`, `market_key`): al re-analizar un partido aún no jugado se reemplaza.
- Tabla `odds_snapshot`: `match_id, house, market_key, odd, fetched_at` (movimiento de cuota entre análisis).
- `log_predictions(result)`: solo partidos programados; guarda mercados rankeados y los que tengan cuota.
- `settle(match_id)`: cuando el partido está en Gold como finalizado, resuelve cada clave con
  `outcome(market_key, fila_local) -> 1 | 0 | None` (None = nula o dato faltante). Se ejecuta al abrir la pestaña
  Historial para los pendientes que ya estén en Gold; botón "Descargar resultados pendientes" los baja con el
  pipeline existente.
- `calibration(log) -> {bins, brier, log_loss, n, roi por familia y por flag}`.
- Disco efímero en Streamlit Cloud: botones exportar/importar el registro (CSV).

### 7.6 Integración (`analysis/pipeline.py`, `app.py`)

`AnalysisSettings` gana `use_league_prior, adjust_cross_league, adjust_referee, manual_referee, manual_referee_cards`.
`AnalysisResult` gana `odds` (OddsResult | None), `value` (DataFrame), `league` (dict), `referee_profile` (dict),
`h2h` (DataFrame), `absence_impact` (dict), `splits` (dict). `run_analysis` recibe `odds_fetcher` inyectable (pruebas
sin red). `app.py`: caché de cuotas 5 min, selector manual de partido de la casa si no hay emparejamiento, botón
"Actualizar cuotas".

Variables nuevas de análisis (se muestran y se exportan; no alteran lambdas):
- `h2h`: partidos entre ambos presentes en Gold.
- `splits`: medias local/visitante por equipo (goles, xG, córners, tarjetas) y por mitad.
- `absence_impact`: por equipo, % de los goles+xG+minutos de la muestra que aportan los jugadores marcados como baja.
- Sobre/infra rendimiento: goles − xG acumulado por equipo (riesgo de regresión).
- Movimiento de cuota: diferencia entre primer y último `odds_snapshot`.

### 7.7 Interfaz (`ui/`)

Pestañas (9): **Resumen · Cuotas y valor · Mercados · Jugadores · Rendimiento · Contexto · Combinadas · Historial ·
Exportar**.

- **Resumen**: tiles + Señales (como hoy) + bloque "Océanos azules" (top 5) cuando hay cuotas; estado de cuotas
  (casa, partido emparejado, hora).
- **Cuotas y valor**: filtros (familia, período, casa, bandera, solo nicho); tabla única con `column_config`
  (probabilidad modelo, intervalo, cuota, casa, prob. de mercado sin margen, ventaja, EV, EV pesimista, bandera);
  un gráfico modelo vs. mercado (puntos con intervalo, ordenado por EV pesimista, máximo 20). Sin cuotas: explica
  por qué y ofrece elegir el partido de la casa a mano.
- **Mercados**: selector de familia (Resultado, Goles, Hándicap, Mitades, Córners, Tiros a puerta, Remates, Faltas,
  Tarjetas) y de período (Completo, 1T, 2T); una vista por selección: gráfico "escalera" (x = línea, y = P(más de)
  con banda, puntos de mercado superpuestos) + tabla. Reemplaza `page_markets` + `page_props` (la matriz de
  marcadores y Descanso/Final viven en Resultado/Mitades).
- **Historial**: calibración (barras esperado vs. observado), Brier, aciertos y ROI por familia/bandera, tabla,
  exportar/importar.
- Reglas anti-solape para todo gráfico: un eje y por gráfico; máximo 3 series; leyenda horizontal bajo el área con
  margen inferior calculado; etiquetas de eje x truncadas y rotadas si hay más de 8; `automargin`; alturas
  explícitas; nada de anotaciones dentro del área de datos; dos columnas solo si cada gráfico tiene ≥ 480 px.
  El timeline de rendimiento se parte en dos paneles apilados (goles en barras; xG en líneas) con eje x común y los
  atípicos como borde del eje, no como marcador encima.
- Verificación: `tests/screenshots.py` en claro/oscuro a 1440 y 1024 px, revisadas a ojo todas las pestañas.

### 7.8 Paquete IA (`analysis/dossier.py`)

Secciones nuevas o ampliadas: cuotas y valor (todas las filas con cuota: modelo, intervalo, cuota, casa, mercado sin
margen, ventaja, EV, EV pesimista, bandera); océanos azules; otras cuotas de la casa no modeladas (etiqueta + cuota);
escaleras completas por familia y período; árbitro (perfil, factor aplicado, fuente); liga (prior usado y fuente,
fuerza de liga, corrección entre ligas); H2H; splits local/visitante y por mitad; últimos partidos con columnas por
mitad; impacto de bajas; sobre/infra rendimiento vs xG; movimiento de cuota; calibración histórica del modelo
(n, Brier, acierto por familia) para que la IA sepa cuánto fiarse. Prompt sugerido actualizado: usar las cuotas
dadas, desconfiar cuando modelo y mercado difieren > 15 puntos, priorizar EV pesimista, proponer stake con cuarto
de Kelly, declarar incertidumbre. Dos tamaños: **Completo** y **Compacto** (sin escaleras ni cuotas no modeladas).
JSON y ZIP (CSV nuevos: `cuotas.csv`, `valor.csv`, `historial.csv`) con lo mismo.

### 7.9 Pruebas

- `odds`: parseo de la fixture real (1X2, total goles 2.5, córners, tarjetas, hándicap presentes con cuota correcta);
  emparejamiento (acentos, "AC Milán" vs "Milan", rechaza otro día, rechaza baja similitud); `devig` suma 1;
  fallo de red → `sin_respuesta` sin excepción.
- `models/confidence`: líneas 0.5–5.5 presentes; over+under = 1; AH .5 home+away = 1; AH entera coherente con
  1X2 (línea 0 = empate anula); h3w suma 1; conteos 2T aparecen con ≥ 4 filas y no con menos; escalera monótona
  decreciente; "más X" suma 1; tiempo del bootstrap acotado.
- `league/referee`: prior desde Gold con ≥ 40, tabla, defecto; corrección acotada y simétrica; factor árbitro = 1 sin
  historial, acotado, manual con prioridad.
- `value`: EV y banderas en casos construidos; `Revisar` gana a valor; approx nunca firme.
- `tracking`: `outcome` para cada tipo de clave con una fila real; reemplazo al re-analizar; calibración en datos
  sintéticos.
- `dossier`: secciones nuevas presentes con y sin cuotas; sin IDs.
- UI: AppTest de las 9 pestañas con y sin cuotas; humo de Streamlit.

### 7.10 Lo que queda al constructor

Umbrales finos de emparejamiento, valores de `config/leagues.py`, redacción de etiquetas, estilo de gráficos,
firmas internas. Si un mapeo de mercado de la casa resulta ambiguo, se deja sin mapear (nunca se adivina).

### 7.11 Entrega

Commits en `oceanos-azules`; `README.md` y `DATA_DICTIONARY.md` actualizados; ZIP
`football_etl_pipeline-oceanos-azules.zip` junto a los anteriores. No se hace push.
