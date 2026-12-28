# Football Analytics ⚽ — ETL Medallion + probabilidades honestas

Motor de datos de fútbol (API pública de 365scores) con arquitectura **Bronze → Silver → Gold** en SQLite y una
**app Streamlit** que convierte los últimos N partidos de dos equipos en probabilidades **con intervalo de confianza**,
atípicos marcados, contexto del partido y un **paquete listo para una IA**.

Para los partidos programados la app **sí consulta cuotas reales** de Rushbet y BetPlay, les quita el margen de la casa y
las compara con el modelo para marcar **valor** (con el intervalo del modelo en cuenta) y "océanos azules" (mercados poco
vigilados: córners, tarjetas, faltas, tiros, mitades, hándicap, jugadores). También cubre líneas de goles 0.5 a 5.5,
conteos en escalera completa y hándicap asiático y de tres vías, en tiempo completo, 1T y 2T; ajusta por el promedio de
cada liga, por el árbitro y por equipos de ligas distintas; y guarda un registro de predicciones para medir si el modelo
acierta. Las probabilidades son estimaciones, no garantías (ver "Uso responsable").

---

## Vista rápida

| Resumen (claro) | Resumen (oscuro) |
|---|---|
| ![Resumen claro](docs/screenshots/resumen_claro.png) | ![Resumen oscuro](docs/screenshots/resumen_oscuro.png) |

| Rendimiento (claro) | Goles y resultado (oscuro) |
|---|---|
| ![Rendimiento](docs/screenshots/rendimiento_claro.png) | ![Goles](docs/screenshots/goles_oscuro.png) |

Enlace directo a un análisis: `?home=<id local>&away=<id visitante>&game=<id partido>&n=10`. La app lo escribe en la URL
al confirmar un partido, así que basta con copiar la dirección del navegador para compartirlo. Los ids de equipo se
validan contra el partido; si no coinciden, mandan los del partido.

Modo claro y oscuro: tiles y tarjetas siguen el tema activo al instante; los gráficos toman el modo al ejecutar el
análisis, así que tras cambiar el tema en el menú de Streamlit conviene tocar cualquier control para que se
redibujen con los colores correctos.

## Baloncesto (NBA) y hockey (NHL)

**Cuotas, comparación y dossier (paso 1 a 3, 2026-12-18).**
- Cuotas Kambi (Rushbet y BetPlay = una referencia): `sports/odds.py`. El alcance de cada mercado (con prórroga, con
  prórroga y penaltis, 60 minutos, mitad, cuarto, período) sale del `englishLabel`; si no se reconoce, el mercado no
  sale. Cada consulta se guarda con su hora (`sports/odds_store.py`, tabla `<deporte>_odds_snapshot` en Neon o
  `data/<deporte>/odds.db`). «Cuota de cierre» solo si se tomó a 15 minutos o menos del inicio.
- Comparación de modelos con la temporada actual: `python tools/sport_compare.py --sports nba nhl --out <informe.md>`.
  Resultado del 2026-12-18 en `docs/superpowers/reports/2026-12-18-comparacion-modelos.md`: se queda el método simple.
- Dossier: botón «Exportar dossier» en un partido por jugar (`sports/dossier.py`). Cada exportación guarda la cuota y
  las predicciones (`sports/prediction_log.py`) para la prueba B a 200 partidos con resultado.
- Estadísticas NHL que 365scores omite cuando valen 0 (tiros, golpes, bloqueos, robos; puntos = goles + asistencias):
  se cuentan como 0 solo si el jugador jugó; verificado contra los totales de equipo (ver `config/sports/nhl.toml`).

La app abre con tres botones: **Fútbol**, **Baloncesto** y **Hockey**. Fútbol sigue igual. En NBA y NHL se ve la
cartelera del día y, al elegir un partido, la tarjeta, las bajas y dudas con la hora de consulta, un botón para
descargar los últimos partidos de los dos equipos y sus últimos resultados. Modelo, cuotas y dossier llegan en las
fases 2 a 5 (ver `docs/superpowers/specs/2026-12-18-multideporte-nba-nhl-design.md`).

Datos en bases propias por deporte: `data/nba/` y `data/nhl/` (`bronze.db`, `silver.db`, `gold.db`).

| Capa | Contenido |
|---|---|
| Bronze `raw_payload` | JSON crudo de cada respuesta: partido, estadísticas del partido y de cada cuarto (NBA), jugada a jugada, listados |
| Silver | `game` (fecha con zona, temporada, tipo, sede, prórroga y penales), `game_period`, `team_stat` y `player_stat` en formato largo (toda estadística entra), `availability` (bajas y dudas con hora de consulta, se acumulan), `pbp_event`, `shot_chart`, `game_event`, `team`, `player`, `alias` |
| Gold NBA | `team_game` (posesiones, ritmo, ratings, cuatro factores, puntos por cuarto, descanso, back-to-back, 3 en 4 noches) y `player_game` (minutos, tiro, rebotes, asistencias, +/-, uso) |
| Gold NHL | `team_game` (60 minutos y final, períodos, superioridad e inferioridad, intentos, faceoffs, porteros, tiempo con portero retirado, descanso) y `player_game` (jugadores y porteros) |

La pretemporada y las etapas sin mapear se guardan con `in_model = 0`; los playoffs llevan `is_playoffs`. Un dato
que la API no trae queda vacío, nunca en 0. Todos los parámetros están en `config/sports/nba.toml` y `nhl.toml`.

Descarga por consola (pausada, se detiene ante 403/429 y se puede relanzar sin repetir lo ya bajado):

```bash
python tools/sport_backfill.py --sport nba                    # temporada actual y anterior
python tools/sport_backfill.py --sport nhl --seasons 1
python tools/sport_backfill.py --sport nba --team 1311 --last 20
python tools/sport_backfill.py --sport nba --dry-run          # solo lista los partidos
```

Cuánto tarda: NBA pide 7 respuestas por partido (partido, estadísticas totales, cuatro cuartos y jugada a jugada) y
NHL 3; a la pausa de 2 s sale cerca de 2,5 s por respuesta. Dos temporadas son unas 12.600 respuestas en NBA (≈ 9 h) y
unas 5.800 en NHL (≈ 4 h). Cada corrida se detiene sola a las 3.000 respuestas (`max_requests`, código de salida 2):
vuelve a lanzar el mismo comando y sigue donde iba, sin repetir lo ya bajado (NBA ≈ 5 corridas, NHL ≈ 2). Si una
corrida se corta a mitad (Ctrl-C, sin internet), los partidos ya guardados en Bronze se pasan a Silver en la siguiente.

El descanso (`rest_days`, `b2b`, `three_in_four`) se calcula con el calendario completo del equipo que traen los
listados; si ese tramo del calendario no se conoce, queda vacío.

**En la nube (Neon).** Streamlit Cloud borra su disco en cada reinicio, así que lo que la app muestra de NBA/NHL se
guarda también en la base externa del registro (`DATABASE_URL`, Neon): `nba_team_game`, `nba_player_game`,
`nba_team`, `nba_availability` (igual `nhl_*`), unos pocos MB por temporada. Bronze y Silver (el detalle completo,
cientos de MB) se quedan solo en local. Cada descarga sube al final lo nuevo y todo lo del Gold local que aún no esté
en Neon; si Neon no responde, la app avisa y la próxima descarga lo vuelve a intentar. En la app, los partidos que ya
están en Neon no se vuelven a pedir a la API; la descarga por consola sí los baja para tener el archivo local
completo. Para subir a mano todo el Gold local:

```bash
python tools/sport_publish.py --sport nba
```

Lo que la API no trae (Fase 0): quintetos NBA, árbitros, xG NHL, líneas NHL, portero titular antes del partido,
portería vacía como dato y cuotas históricas.

## Cómo se usa

1. **Cartelera**: elige fecha, filtra por estado o torneo y haz clic en un partido.
2. **Validación**: define cuántos partidos históricos por equipo (3 a 40) y confirma.
3. **Análisis**: la app descarga solo los partidos que faltan (unos 10 segundos cada uno, por la pausa entre peticiones), calcula todo, consulta las cuotas si el partido está programado y muestra nueve pestañas. Con el análisis en pantalla sigue bajando, en segundo plano, hasta tener los últimos 40 partidos oficiales de cada equipo. La primera vez con rivales nuevos consulta también los resultados de cada uno (1 o 2 minutos; se recuerdan 7 días).
4. **Cuotas**: si el partido no se empareja solo con el de la casa, la pestaña **Cuotas y valor** permite elegirlo a mano; el botón "Actualizar cuotas" las vuelve a pedir (caché de 5 minutos).

### Barra lateral (ajustes del análisis)

| Ajuste | Qué hace |
|---|---|
| Últimos N partidos | Tamaño de la muestra por equipo (las N filas más recientes por fecha) |
| Vida media de recencia | Cada N partidos hacia atrás, el peso se reduce a la mitad (por defecto 6). Los remates, tiros a puerta y córners de equipo en partidos de liga, y las tasas de remates y tiros a puerta de jugadores, usan siempre 12 partidos; el control sigue moviendo lo demás, incluidos los minutos esperados de cada jugador y el nivel Alta/Media/Baja de todas las líneas |
| Partidos atípicos | `Marcar` (peso 1.0), `Atenuar` (peso 0.3, recomendado) o `Excluir` (peso 0). En remates, tiros a puerta y córners de liga cuentan completos |
| Ajustar por fuerza del rival | Escala goles y xG según la fuerza reciente del rival en los partidos de liga (si hay datos para ≥ 70% de esos partidos); los de copa, internacionales y amistosos no se ajustan porque la fuerza de un rival de otra división no es comparable |
| Actualizar los N partidos | Baja los que falten y vuelve a procesar los guardados; un partido terminado se descarga una sola vez |
| Reprocesar desde Bronze | Reconstruye Silver y Gold desde el JSON crudo guardado (sin llamadas a la API) |
| Usar promedio de la liga | El prior de goles sale de la competición del partido (base propia, tabla incluida o valores por defecto) |
| Corregir ligas distintas | Escala las lambdas cuando los equipos vienen de ligas de distinta fuerza (acotado a [0.80, 1.25]) |
| Ajustar por árbitro | Escala tarjetas, faltas y probabilidad de roja con el perfil del árbitro (acotado a [0.75, 1.35]) |
| Árbitro (manual) y tarjetas por partido | Para cuando la API no trae árbitro o no hay historial; tiene prioridad y cuenta como 20 partidos |
| Buscar cuotas (Rushbet / BetPlay) | Consulta las cuotas de los partidos programados; desactívalo para trabajar sin red |

### Pestañas

| Pestaña | Contenido |
|---|---|
| **Resumen** | Tiles honestos ("Sin datos suficientes" cuando falta), ranking de **señales** (mercados entre 55% y 85%, una línea por mercado y como mucho 3 por familia) con barra de intervalo 90% y nivel Alta/Media/Baja, top de **océanos azules** (una fila por opinión) y estado de las cuotas, advertencias de la muestra |
| **Cuotas y valor** | Tabla única con probabilidad del modelo, intervalo, cuota, casa, probabilidad de mercado sin margen, ventaja, EV, EV pesimista, opinión, cuarto de Kelly (una por opinión) y bandera (Valor firme, Valor posible, Sin intervalo, Revisar, Sin valor); aviso de distancia al mercado; filtros y gráfico modelo vs. mercado; elección manual del partido de la casa |
| **Mercados** | Selector de familia (resultado, goles, hándicap, mitades, córners, tiros a puerta, remates, faltas, tarjetas) y de período (completo, 1T, 2T): gráfico "escalera" de más/menos con banda del modelo y puntos de mercado, más la tabla; matriz de marcadores y Descanso/Final |
| **Jugadores** | Tasas por 90 minutos ponderadas, props (1+, 2+ y 3+ remates; 1+ y 2+ a puerta; gol, falta, tarjeta, 1+ y 2+ faltas recibidas) con minutos esperados y el modelo usado en cada fila, disponibilidad según bajas, mapa de tiros con xG, goles vs xG |
| **Rendimiento** | Timeline de goles y xG por partido con atípicos marcados y media móvil ponderada, distribuciones, radar comparado, lista de atípicos con motivo, splits local/visitante y por mitad |
| **Contexto** | Bajas, dudas y alineación probable (nombres) con su impacto, árbitro y su factor, liga y corrección entre ligas, H2H, rivales y su fuerza, descanso entre partidos |
| **Combinadas** | Dos sugeridas y constructor manual con patas de equipo y de **jugador**; la probabilidad de que se cumplan todas sale de la tabla de marcadores o de 20.000 partidos simulados, no de multiplicar |
| **Historial** | Registro de predicciones (un lado por mercado) y su calibración: "n predicciones en m partidos", esperado vs. observado, Brier, acierto y ROI por familia y bandera; exportar e importar el registro (CSV) |
| **Exportar** | **Paquete IA** en Markdown, tamaño Completo o Compacto (ver abajo), JSON, ZIP de CSV (incluye `cuotas.csv`, `valor.csv`, `historial.csv`), vista para copiar y utilidad para comparar con una cuota propia |

### Paquete IA

Un solo Markdown con prompt sugerido, resumen ejecutivo, índice y secciones con título claro y tablas compactas, con nombres reales y sin identificadores:
partido y ajustes, bajas, **cuotas y valor**, **océanos azules**, señales, últimos partidos (con goles y córners por mitad), minuto de goles, **H2H**,
**splits local/visitante y por mitad**, **impacto de bajas**, **rendimiento vs xG**, **árbitro**, **liga y corrección entre ligas**, rivales, atípicos,
metodología, lambdas, mercados con intervalo, **escaleras por familia y período**, marcadores, conteos, jugadores, tiros por jugador,
**otras cuotas de la casa**, **movimiento de cuota**, **calibración histórica del modelo**, advertencias y glosario.
El prompt pide usar solo el documento y las cuotas dadas, preferir EV pesimista positivo, desconfiar de la bandera Revisar y de los avisos de distancia
al mercado, elegir como mucho una apuesta por opinión, proponer el monto con el cuarto de Kelly de esa opinión (tope de 2% por apuesta y 10% en total), dar
como máximo 5 apuestas con su riesgo principal y decir "no apostar" cuando nada califique.

- **Completo**: todas las secciones, con escaleras de líneas y las otras cuotas de la casa (hasta 150); pensado para IA de contexto largo (unos 24 mil tokens en un partido típico, con tope de 60 mil).
- **Compacto**: sin escaleras ni cuotas no modeladas, y solo los mercados con cuota o entre 55% y 85%; objetivo de 20 mil tokens o menos.

---

## Qué hay detrás (metodología corta)

- **Pesos por partido**: recencia × sede (1.0 misma sede, 0.6 la otra) × tier de competición (liga 1.0, copa 0.85, internacional 0.9, amistoso/juvenil 0.5) × atípico.
- **Atípicos**: roja antes del minuto 60, goleada (≥ 4 de diferencia), tiempo extra, competición menor; además z robusto (MAD) por métrica. Los partidos sin estadísticas de la API pesan 0 en tiros, córners, faltas y tarjetas.
- **Goles**: total esperado = media de ataque propio y defensa rival ponderada; reparto entre equipos = ataque × defensa rival / promedio de liga; shrinkage hacia el promedio de liga (k = 1.5). Elegido con `tools/backtest.py` sobre partidos ya jugados. Variantes: solo goles, solo xG oficial, mezcla (titular). Goles por mitad: 1T = 44 % de los goles esperados del partido y 2T = el resto, igual para los dos equipos (`[goals] first_half_share` en `config/sports/football.toml`, medido en `docs/superpowers/reports/2026-12-23-futbol-mitades-medicion.md`); en la banda de 1T y 2T cada remuestreo mueve esa parte por equipo (`first_half_share_sd`).
- **Marcadores**: Dixon-Coles (rho = −0.10) para el partido completo. Desde `futbol-v10` las mitades salen de ese mismo marcador (`analysis/match_sim.py`): cada gol del partido cae en el 1T con la parte típica (44 %) y en el 2T si no, así que 1T, 2T, descanso/final y «ambas mitades» suman siempre lo que dice el partido completo. La banda de esas filas se mide con una tabla por mitad y se coloca con su mismo ancho alrededor del número publicado.
- **Remates, tiros a puerta y córners por equipo, en partidos de liga**: regresión de conteos (`core/count_regression.py`, `analysis/count_engine.py`) con los últimos partidos de los dos equipos y nada más. Cada partido da dos filas (quién ataca, contra quién, sede); la regresión separa el ataque y la defensa de cada equipo que aparece, los acerca al promedio cuando hay pocos datos (freno 25) y pesa cada partido con `0.5^(partidos atrás / 12)`. Tres valores típicos salen de `config/sports/football.toml`, medidos con `tools/count_engine_check.py`: ventaja de local, parte del partido que ocurre en el 1T y dispersión (Binomial Negativa solo si predijo mejor que Poisson partidos no vistos). Desde `futbol-v10` el total del partido, «quién tiene más» y las mitades se leen de 20.000 partidos simulados (`analysis/match_sim.py`, `config/sports/football_sim.toml`) con los dos equipos ligados como se midió (remates −0,26, córners −0,21), para que el total no contradiga a los dos equipos; «quién remata más» en el partido completo y la línea de un equipo conservan su cuenta. En copas y torneos europeos, o con menos de 8 partidos con el dato, se usa el promedio de abajo y el paquete lo dice.
- **Faltas, tarjetas y lo que no pasa por la regresión**: media ponderada de lo que hace un equipo y lo que recibe el otro; Binomial Negativa cuando varianza > 1.1 × media, si no Poisson; total = convolución.
- **Remates y tiros a puerta por jugador** (`analysis/player_shots.py`, desde `futbol-v11`): remates por 90 minutos con vida media de 12 partidos, acercados a los de su posición (pesa como 4 partidos), × lo que el equipo espera hoy frente a su media; a puerta = sus remates × la parte que va a puerta, acercada a la de su posición. Los minutos de hoy son un abanico de casos, no un número, y en un suplente la probabilidad es «si entra» (si no entra, la casa anula la apuesta). Parámetros en `config/sports/football_player_shots.toml`. Medido en `docs/superpowers/reports/2026-12-28-futbol-tiros-por-jugador.md`. Con menos de 15 partidos no hay probabilidad. Si falla, queda la fórmula anterior (tasa × minutos esperados) y se avisa.
- **Tarjeta y faltas recibidas por jugador** (`analysis/player_discipline.py`): tasa propia por 90 minutos, acercada a la de su posición tanto más cuantos menos partidos con minutos tiene, y movida por lo que se espera de su equipo hoy, rival y árbitro incluidos (`analysis/discipline_engine.py`, que solo se usa para esto: en faltas y tarjetas por equipo no mejoró al promedio). Una entrada de suplente cuenta sus minutos más unos fijos; los minutos de hoy son un abanico de casos, no un número; para un suplente la probabilidad es «si entra». Reciben número los mismos jugadores que en las demás probabilidades de jugador. Cada fila dice el modelo usado: «jugador + partido», o «jugador» si falta el cálculo del equipo. Las faltas cometidas siguen con la fórmula anterior. La casa no vende faltas recibidas por jugador: son informativas. Medición: `docs/superpowers/reports/2026-12-23-futbol-faltas-tarjetas-medicion.md`.
- **Intervalos**: bootstrap de 400 remuestreos con las líneas de conteo fijadas por el estimador puntual (en la regresión, el mismo remuestreo de partidos en su forma lineal); el valor mostrado es siempre el puntual y la banda P05–P95 lo rodea. Nivel **Alta** (n efectivo de Kish ≥ 8, ancho ≤ 12 puntos, acuerdo entre variantes ≤ 10), **Media** (n ≥ 5, ancho ≤ 20), **Baja**.
- **Partido ya jugado**: se excluye de la muestra y solo se usan partidos anteriores a su fecha (análisis "como se veía antes").
- **Fuerza del rival**: últimos 15 resultados de cada rival (solo marcadores), caché 7 días, ajuste acotado a [0.6, 1.6].
- **Mercados ampliados**: goles 0.5 a 5.5 (por equipo y por mitad), conteos (tiros a puerta, remates, córners, faltas, amarillas) en escalera completa para tiempo completo, 1T y 2T (las líneas donde la probabilidad de superar queda entre 3% y 97%), "quién tiene más" y hándicap asiático (líneas .0 y .5) y de tres vías. El hándicap de 1T y 2T se limita a ±1.5. En el hándicap de línea entera, la probabilidad excluye la nula (apuesta devuelta) y la nula se muestra aparte.
- **Promedio por liga**: cada lambda se encoge hacia el promedio de goles de la competición del partido. En ligas y torneos internacionales sale de todos los resultados de la temporada y la anterior jugados antes del partido (365Scores muestra hasta un año atrás). Si no están, base propia con 40 o más partidos de esa competición; si no una tabla incluida con valores aproximados (`config/leagues.py`, editable), si no 1.40 / 1.15.
- **Ligas distintas**: si los equipos vienen de ligas de distinta fuerza se escalan las lambdas con el cociente de fuerza (raíz, acotado a [0.80, 1.25]), se avisa y la confianza de goles se limita a Media. La fuerza de liga es una tabla aproximada, no medida; los conteos no se corrigen.
- **Árbitro**: el perfil sale de todo Gold (tarjetas y faltas por partido de ambos equipos); el factor encoge hacia la referencia de la competición (k = 8) y se acota a [0.75, 1.35]. Escala tarjetas, faltas y probabilidad de roja.
- **Valor**: la cuota se limpia de margen cuando la oferta tiene todos sus lados; EV = probabilidad × cuota − 1; EV pesimista usa el P05 del intervalo; cuarto de Kelly sobre la media entre modelo y mercado. *Valor firme* = EV pesimista > 0 y nivel ≠ Baja; *Valor posible* = EV de la media > 2%; *Sin intervalo* = ventaja aparente en una fila sin intervalo del modelo (hándicap entero, descanso/final, jugadores), sin forma de confirmarla; *Revisar* = modelo y mercado difieren en más de 15 puntos o en más de 0.75 en escala logit (casi siempre falta información al modelo; nunca se muestra como valor). El intervalo del 90% mide solo el ruido de la muestra de partidos, no los errores del modelo ni de sus ajustes: «firme» significa que la apuesta mantiene EV positivo en el extremo bajo de ese intervalo, no es una garantía. Las tarjetas (también las de jugador) son una comparación aproximada (la casa cuenta la roja como 2) y nunca son valor firme.
- **Opiniones y monto**: muchas filas expresan la misma idea (Gana Elche, Elche empate anula, Elche hándicap −0.5, 2T Gana Elche…). Cada fila lleva su *opinión* ("A favor de Elche", "Más goles", "Más córners: Sevilla"…); solo la mejor fila de cada opinión lleva monto (cuarto de Kelly, una por opinión) y el total se acota al 10% de la banca con reparto proporcional. Si el modelo se separa más de 8 puntos del mercado sin margen en el 1X2 o en el más/menos 2.5, se avisa y todas las filas que dependen de esa opinión quedan como mucho en *Valor posible*.
- **Combinadas sugeridas**: salen de su propio grupo de candidatos (un lado por mercado, probabilidad entre 55% y 85%, un mercado por grupo), con patas de familias distintas ordenadas por P05.
- **Probabilidad de una combinada del mismo partido** (`analysis/same_match.py`): las patas de goles del mismo período salen de la tabla de marcadores; las demás se leen todas de las mismas 20.000 vueltas. A cada jugador de la combinada le toca, en cada vuelta, una parte de los remates, tiros a puerta, goles, faltas o tarjetas de su equipo, y la tabla del reparto se ajusta para que su probabilidad suelta siga siendo la publicada. En 302 partidos pasados, multiplicar se quedaba corto en las patas ligadas (`docs/superpowers/reports/2026-12-28-futbol-combinadas-mismo-partido.md`). La casa suele pagar menos que el producto de las cuotas en una combinada del mismo partido: hay que comparar con la cuota que muestre su boleto.
- **Registro y calibración**: cada análisis de un partido programado guarda sus predicciones, un lado por mercado, y sus cuotas (`prediction_log`, `odds_snapshot`); al terminar el partido se liquidan contra el resultado real y la pestaña Historial mide Brier, calibración y ROI. El peso del modelo frente al mercado sale de ese registro por familia; una familia con cálculo nuevo (`evidence_since` en `football.toml`) empieza de cero en esa versión. El mercado suele ser más preciso que este modelo: úsalo como filtro, no como oráculo.

Todo esto vive en `analysis/` sin Streamlit y tiene pruebas en `tests/`.

### Fuente de los partidos y controles

- **365Scores, con pausa**: 2 a 3 segundos entre peticiones de todo el proceso, nunca en paralelo. Ante un 403 o un 429 la app se detiene, lo dice y no le pide nada durante 15 minutos. Sin proxies ni reintentos. Se ajusta en `config/sports/football.toml`, `[http]`.
- **Una sola descarga**: un partido terminado queda en Bronze y no se vuelve a pedir. Si llegó sin alguna estadística, se reintenta una vez pasadas 6 horas (`[data]`).
- **40 partidos oficiales por equipo** (`official_matches`): los amistosos de ese tramo se guardan, pero no cuentan.
- **Antes del partido**: la tabla y el promedio de goles se calculan solo con resultados anteriores a la hora de inicio. Si falta algún tramo de la liga no se usan; la tabla, además, necesita la primera jornada.
- **Lo que no cuadra se marca y se excluye**: 1T + 2T = total, jugadores = equipo, minutos válidos, sin repetidos. Se saca esa estadística de ese partido, no el partido entero, y el paquete para la IA lo dice. Ver `data_check` en `DATA_DICTIONARY.md`.
- **Sin dato es nulo, nunca 0.**
- **Con el partido empezado no se registra nada**: ni predicciones ni cuotas, aunque el cálculo hubiera arrancado antes.

---

## Arquitectura

```text
app.py                      # orquestador delgado: login, cartelera, validación, barra lateral, pestañas
ui/                         # Plotly + Streamlit: theme, components, charts, page_*.py (nueve pestañas)
config/                     # settings y leagues.py (tabla de ligas: goles típicos y fuerza)
analysis/
  loaders.py                # lectura de Gold con nombres (equipo, rival, jugador, competición, árbitro)
  context.py                # tier, recencia, sede, descanso, w_ctx
  robust.py                 # flags de atípicos, z robusto, pesos por modo
  strength.py               # fuerza de rivales (API results, caché en Gold, ajuste)
  models.py                 # lambdas, Dixon-Coles, mercados, HT/FT conjunto, conteos NB
  count_engine.py           # remates, a puerta y córners por equipo: regresión con los últimos partidos de los dos
  confidence.py             # tabla larga de mercados, bootstrap, niveles, ranking de señales
  parlays.py                # probabilidad conjunta de combinadas
  same_match.py             # combinadas del mismo partido leídas de la simulación, con jugadores
  players.py                # tasas por 90, minutos esperados, props
  player_discipline.py      # tarjeta y faltas recibidas por jugador: tasa propia, posición y partido de hoy
  discipline_engine.py      # faltas y amarillas esperadas de cada equipo hoy (contexto de la tarjeta por jugador)
  match_info.py             # árbitro, bajas, dudas, alineación probable
  odds.py                   # cuotas de Rushbet / BetPlay (JSON público), emparejamiento, mapeo de mercados, margen
  value.py                  # modelo vs. mercado: EV, EV pesimista, Kelly, banderas, océanos azules
  league.py                 # promedio de goles por liga, liga dominante, corrección entre ligas
  league_table.py           # resultados de la liga completa; tabla y promedios anteriores a un partido
  referee.py                # perfil del árbitro y factor sobre tarjetas y faltas
  extras.py                 # H2H, splits local/visitante y por mitad, impacto de bajas, goles vs xG
  tracking.py               # registro de predicciones, liquidación y calibración
  pipeline.py               # run_analysis(...) -> AnalysisResult
  summaries.py              # tablas puras: minuto de goles, tiros por jugador, marcadores, conteos, lambdas
  dossier.py                # paquete IA (Markdown completo/compacto), JSON, ZIP
core/
  count_regression.py       # regresión de conteos con freno (matriz dispersa y Cholesky), común a los tres deportes
  history_job.py            # completa en segundo plano los 40 partidos oficiales de cada equipo
  market_key.py             # clave de un mercado → periodo, familia, línea y lado
  settle.py                 # liquida partidos terminados y guarda la última cuota previa
extract/api_client.py       # cliente único de 365Scores: pausa, tope y parada ante 403/429
db/
  database.py               # engines SQLite (FOOTBALL_DATA_DIR permite otro directorio)
  bronze_store.py           # qué partidos hay en Bronze y cuáles hay que pedir
  football_store.py         # base compartida entre el PC y la nube (opcional)
  migrations.py             # ensure_schema() aditivo + schema_version
  models/                   # Bronze (JSON crudo), Silver (relacional), Gold (estrella)
transform/
  bronze_to_silver.py       # parseo defensivo del JSON (stats de jugador, posición, rating)
  silver_to_gold.py         # fact_team_match, fact_player_match, fact_shot, fact_event, post-proceso
  data_checks.py            # controles por partido: mitades, jugadores, minutos y repetidos
  reprocess.py              # reprocesar todo desde Bronze cuando cambia el esquema
  sqlite_to_sqlserver.py    # volcado a SQL Server para Power BI (sin cambios)
main.py                     # descarga de partidos (incremental) y pipeline por partido
tools/prepare_match.py      # asistente CLI
tools/data_quality_report.py  # calidad de los datos guardados, en una tabla (solo lee)
tools/push_store.py         # sube a la base compartida lo que ya está en este PC
tools/count_engine_check.py # regresión de conteos contra el promedio, en partidos ya jugados (solo lee)
tools/discipline_check.py   # tarjeta y faltas por jugador y por equipo contra la fórmula anterior, en partidos ya jugados (solo lee)
tests/                      # pytest + fixtures reales de la API + humo de Streamlit
```

### Fuente de cuotas y límites

Las cuotas salen del **JSON público del proveedor** que sirve la oferta de Rushbet y BetPlay (mismo proveedor, mismos eventos), sin iniciar sesión
ni raspar páginas. Es una fuente pensada para sus propias webs, no una API contratada:

- Uso personal y de baja frecuencia: una lista y un partido por casa y análisis, caché de 5 minutos, timeout de 10 s.
- Puede cambiar o dejar de funcionar sin previo aviso; si no responde, la app sigue sin cuotas (y lo dice).
- El emparejamiento del partido es por nombres y hora; si no es seguro, no se adivina: hay que elegir el partido de la casa a mano.
- Solo cuotas prepartido (no en vivo). Las ofertas que el modelo no sabe mapear se conservan y se muestran como "otras cuotas", sin comparar.
- No se apuesta automáticamente ni se guarda ninguna credencial.

### Uso responsable

Las probabilidades son estimaciones de un modelo con pocos partidos, no garantías; el mercado suele ser más preciso. Una "ventaja" grande suele ser un error del modelo.
Apuesta solo lo que puedas perder, respeta el tope de banca por apuesta y busca ayuda si el juego deja de ser un entretenimiento.

Capas de datos: **Bronze** guarda el JSON crudo de cada partido (permite reprocesar sin red); **Silver** lo normaliza;
**Gold** es el esquema estrella que consume la app y Power BI. Ver `DATA_DICTIONARY.md`.

Al abrir la app con una base anterior, `schema_version` detecta el esquema viejo y reprocesa todo desde Bronze una
sola vez (con barra de progreso).

---

## Ejecutar en local

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv -r requirements.txt -r requirements-dev.txt
.venv\Scripts\streamlit run app.py
```

O doble clic en `iniciar_app.bat`.

Credenciales: `AUTH_USER` y `AUTH_PASSWORD` en `.streamlit/secrets.toml` (ver `secrets.toml.example`) o variables de
entorno. Sin ellas la app usa un usuario por defecto y lo advierte en pantalla.

### Pruebas

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python tests\smoke_streamlit.py
```

Las fixtures en `tests/fixtures/` son respuestas reales de la API (un partido de LaLiga con stats, tiros y
alineaciones; un amistoso sin cobertura; un partido programado con bajas y árbitro; resultados de un equipo).

---

## Despliegue en Streamlit Community Cloud

1. Sube el repo a GitHub.
2. En [share.streamlit.io](https://share.streamlit.io) crea la app apuntando a `app.py`.
3. En *Settings → Secrets* define `AUTH_USER` y `AUTH_PASSWORD`.

El disco de Streamlit Cloud es efímero: la primera vez que analices un partido se descargan sus datos, unos 9 minutos con la
muestra de 20 partidos por equipo. Lo mismo tardan las tareas programadas, que empiezan siempre de cero. Con la base compartida de
abajo, unos 2 minutos (estimado).

### Datos de fútbol compartidos entre el PC y la nube (opcional)

Streamlit Cloud borra su disco en cada reinicio y volvería a pedir a 365Scores partidos que el PC ya tiene. Con una segunda
base Postgres en `FOOTBALL_STORE_URL` (un proyecto de Neon aparte del registro, para no gastar su cuota), lo que baja una
máquina lo usa la otra: el JSON de cada partido terminado, comprimido (unos 20 KB), y los resultados de las ligas completas.
Silver y Gold los rehace cada máquina con los mismos controles.

1. Crear el proyecto en Neon (plan gratis) y copiar su cadena de conexión.
2. Ponerla como `FOOTBALL_STORE_URL` en `.env.local` del PC, en los secretos de Streamlit Cloud y en los del repositorio de
   GitHub (los usan las tareas programadas).
3. En el PC, una sola vez, subir lo que ya está guardado: `python -m tools.push_store`. Después cada descarga se sube sola.

Si esa base no responde, la app lo avisa y sigue con lo guardado. No vuelve a bajar un equipo o una liga que le falten casi
enteros, salvo que se pulse «Actualizar los N partidos».

---

## Power BI / SQL Server

`transform/sqlite_to_sqlserver.py` migra todas las tablas de Gold (incluidas `fact_shot`, `fact_event`,
`dim_team_strength` y `meta_info`) a una instancia local de SQL Server. Ver el script para la cadena de conexión.
