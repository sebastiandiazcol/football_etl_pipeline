# Sección 1 (NBA y NHL): fuentes y calidad de datos — diseño

Fecha: 2026-12-23. Rama `deportes-seccion1-datos`, creada desde `4f3b2e6`. Nada está publicado: ni `main` ni la base
externa que lee la nube. Las cifras y el antes y después están en
`docs/superpowers/reports/2026-12-23-seccion1-nba-nhl-calidad.md`. El precedente de fútbol es
`2026-12-22-seccion1-datos-futbol-design.md`.

## 1. Pedido (sección 1, textual)

- «Revisa términos de uso y robots.txt. No uses sitios que prohíban scraping ni evadas bloqueos. Pausa entre
  peticiones; ante error 429, detente.» (Los términos ya los revisó el usuario; aquí no se usó la red.)
- «Descarga cada partido terminado una sola vez y guárdalo en base local.»
- «Últimos 40 partidos oficiales de cada equipo (configurable), tabla de posiciones y promedios de la liga vigentes
  antes del partido.»
- «Guarda cada cuota con casa, mercado, línea y hora, y la última previa.»
- «Comprueba: 1T + 2T = total, jugadores suman el equipo, minutos válidos, sin duplicados. Lo que no cuadre se marca y
  se excluye.»
- «Dato faltante = nulo, nunca 0. No inventes ni rellenes en silencio.»

## 2. Qué había (archivo y línea en esta rama)

| Punto | Qué existía | Qué faltaba |
|---|---|---|
| Pausa y 429 | `sports/http.py:36` `Pacer` (pausa con azar y bloqueo de 15 minutos tras 403 o 429), `:89` `ApiClient` (pausa, tope de peticiones, un reintento, parada en `:120`). | Los clientes de NBA y NHL se crean sin el `Pacer` común (`sports/service.py:296`, `ui/page_sport.py:23`, `tools/sport_backfill.py:40`, `tools/daily_update.py:85`, `tools/settle.py:59`, `tools/capture_odds.py:106`): cada uno se detiene en su 429, pero el siguiente clic u otra sesión vuelve a preguntar. |
| Una sola descarga | `sports/extract.py:162` `already_downloaded` y `:179` `run_ingest`: un partido terminado guardado no se vuelve a pedir. | Nada. Medido: 0 partidos terminados bajados dos veces. |
| 40 partidos, tabla, promedios | `sports/extract.py:100` `fetch_team_schedule` (hasta 6 páginas de historial por equipo). | No había tabla de posiciones ni promedios de liga «antes del partido»: `sports/service.py:31` solo copia el balance que da la fuente hoy, y los modelos calculan sus promedios por dentro. No había un número configurable de partidos. |
| Cuotas | `sports/odds_store.py:22`: cada fila lleva casa, mercado (`family`), período (`scope`), lado, línea, hora de consulta y hora de inicio. | Ninguna función daba «la última antes del inicio»: `core/settle.py:207` la saca solo para partidos con predicción guardada. |
| Controles | Ninguno para NBA ni NHL. `in_model` solo dice si el partido es oficial (`sports/silver.py:150`). | Todo: períodos, sumas de jugadores, minutos, repetidos, marca y exclusión. |
| Nulos | Marcador ausente a nulo (`sports/silver.py:28`). En NHL la fuente omite los ceros de los patinadores y Gold deja nulo; el 0 lo deduce `sports/dossier.py:120`. | Una hoja de equipo vacía se guardaba como ceros (NHL 4862916). |

## 3. Qué se encontró en los datos guardados (resumen)

Con la copia de la base real del 21/12/2026: NBA 491 partidos (424 oficiales), NHL 612 (584 oficiales).

- Períodos + prórroga = marcador final en los 491 y los 612. Ningún partido, equipo o jugador repetido. Todos los
  partidos oficiales terminados del calendario están guardados, cada uno bajado una vez.
- **NBA, prórrogas mal contadas en 2 partidos oficiales**: uno figuraba con prórroga sin haberla (la fuente manda una
  prórroga 0–0) y otro con una en vez de dos. La duración salía de ahí, y con ella el ritmo y el uso.
- **NBA, jugadores que no suman el equipo** en 5 equipos y partido oficiales (de 848), más 1 partido oficial sin
  ninguna fila de jugador. Las pérdidas del equipo superan a las de sus jugadores en 534 de 980: son las «pérdidas de
  equipo», no un error.
- **NHL, `attempts` (intentos de tiro) contaba dos veces los tiros bloqueados**: media 70,3 por equipo y partido
  oficial; lo correcto es 56,5.
- **NHL, los «jugadores que no suman» son el portero.** Su hoja solo trae paradas, tiros en contra y tiempo; sus
  goles, asistencias, tiros a puerta y pérdidas sí están en el total del equipo. Contando lo que dice el jugada a
  jugada, de 1.168 equipos y partido oficiales solo queda 1 descuadre real (bloqueos, 11 contra 10).
- **NHL, una hoja de equipo vacía guardada como ceros** (pretemporada) y un jugador repetido en un partido oficial.
- **Días de descanso atrasados.** En la base real no tenían días de descanso 45 de las 848 filas oficiales de NBA y
  53 de las 1.168 de NHL, casi todas de los partidos del 18 al 21 de diciembre. La actualización diaria guarda el
  calendario día por día, que no alcanza para unir un partido con el anterior, y Gold no se reconstruye cuando solo
  cambia el calendario. Ya era así antes de la rama.
- Cuotas: en la copia local solo hay 2 partidos por deporte con cuotas, ninguna a menos de 60 minutos del inicio.
- Muestra: ningún equipo tiene 40 partidos oficiales esta temporada (NBA 26 a 30, NHL 33 a 39).

## 4. Decisiones

| Qué | Decisión | Por qué, y qué cuesta si es un error |
|---|---|---|
| Cómo excluir | Se anula la estadística que no cuadra, no el partido. Nunca se toca `in_model` ni el marcador. | `sports/service.py:243` compara los partidos del equipo con su balance oficial: si bajan «sin explicación», el dossier sale sin selecciones. Costo: un partido con marcador malo seguiría entrando (se encontraron 0). |
| Jugadores que no suman el equipo | Esa estadística queda nula en **todos** los jugadores de ese equipo y partido, y lo que se calcula con ella (rebotes totales, puntos de NHL, uso). La fila del equipo se conserva y se marca. | Es la lectura literal del pedido y no obliga a adivinar el culpable. Costo: se pierden 214 casillas de jugador en NBA oficial (5 equipos y partido) y 8 en NHL (1), casi todas buenas; el total del equipo, que podría ser el dato malo, sigue en los modelos de equipo. |
| Dónde se anota | Tabla nueva `data_check` (partido, equipo, jugador, estadística, control, los números, si excluye) y columna nueva `quality_flags` en `team_game` y `player_game`. | Solo se añade: la nube recibe el código antes que los datos y no puede encontrarse una columna cambiada. `data_check` queda local (`sports/remote.py:28` solo publica las dos tablas). |
| Avisos que no anulan | Partido sin jugadores o sin hoja, minutos del equipo, jugador repetido, número de patinadores, paradas contra tiros en contra, marcador contra tiros del equipo. | No hay una casilla concreta que quitar. Costo: esas casillas siguen como las dio la fuente. |
| Lo que es así por definición | No se marca: las pérdidas de equipo (NBA) y las penalizaciones de banquillo (NHL) están en el total del equipo y en ningún jugador. Ahí solo se marca si los jugadores suman **más** que el equipo. | Costo: un error real más pequeño que esa holgura no se ve. |
| Prórrogas | Arreglo en Silver: hay prórroga solo si el tiempo reglamentario acabó empatado; cuántas, según el último período del jugada a jugada. | Comprobado con los minutos de los jugadores de los 2 partidos. Costo: un jugada a jugada con un período de más daría una duración mala. |
| `attempts` de NHL | Se corrige el valor (tiros a puerta + fuera + bloqueados) y se añaden las partes: `shots_missed`, `shots_blocked`. Un tiro bloqueado se reconoce porque la jugada trae dos jugadores. | La columna ya decía «todos los intentos»; el número era el que estaba mal. Nadie la lee hoy. Costo: 17 jugadas sin el segundo jugador cuentan como tiro fuera. |
| El portero de NHL | Su fila no se toca. Lo que hizo según el jugada a jugada va en cuatro columnas nuevas del equipo: `goalie_goals`, `goalie_assists`, `goalie_sog`, `goalie_giveaways` (nulo sin jugada a jugada). El control es jugadores + portero = equipo. | Una primera versión copiaba el dato a la fila del portero: con datos reales, el dossier de hoy pasó a decir que un portero promediaba 1 asistencia, porque solo veía los partidos con dato. Costo: la regla que deduce los ceros (`sports/dossier.py:120`) sigue sin aplicar en los 5 equipos y partido donde el portero tiró a puerta, hasta que sume la columna nueva. |
| Hoja de equipo vacía | 0 tiros en un partido terminado (o todo en 0): toda la hoja a nulo, con aviso. | Ningún partido terminado tiene 0 tiros. |
| Posición en NBA | Columnas nuevas `position_group` (Base, Atacante, Pivot) y `position_role` (PG a C). No se llaman `position`. | `sports/dossier.py:186` cambia su grupo de comparación en cuanto existe una columna `position`: sería cambiar el modelo sin validarlo. |
| Tabla y promedios | Módulo nuevo `sports/standings.py`: partidos oficiales anteriores, últimos N, tabla y promedios de la liga, todo con lo empezado al menos 4 horas antes (`settle_hours`) y nunca el propio partido. Tabla de toda la liga, ordenada por porcentaje y diferencia. | La fuente no da conferencia ni división. Costo: el puesto puede diferir del oficial en los empates; un partido de esa misma tarde ya terminado queda fuera. |
| Cuotas | `odds_store.last_before_start`: la última consulta de cada precio antes del inicio, con los minutos que faltaban. Se sigue guardando cada consulta entera. | Los lectores actuales toman la última consulta como un mercado completo. Costo: entre 4 y 5 veces más filas que guardando solo los cambios. |
| Pausa común ante un 429 | `sports/http.py` no se tocó. El cambio se propone en los seis sitios donde se crean los clientes. | El arreglo va donde se crea cada cliente, y esos archivos estaban fuera del encargo. Costo: tras un 429 en NBA o NHL, otro clic u otra sesión manda una petición más. |
| Días de descanso atrasados | Se informan y no se corrigen. | Corregirlo cambia cómo se guarda el calendario y qué filas se vuelven a publicar, y la publicación estaba fuera del encargo. Costo: el modelo de valoraciones de NBA lee «no jugó ayer» donde falta el dato (4 de 848 filas en la copia); el modelo de equipo del dossier ya lo rellena con las fechas de los partidos. |

Valores configurables, en `config/sports/nba.toml` y `nhl.toml`: `[data] last_games = 40`, `settle_hours = 4.0`,
`overtime_loss_point`; `[quality] exclude = true`, `minutes_tolerance_s = 60`.

## 5. Qué cambió

- `sports/silver.py`: prórrogas realmente jugadas.
- `sports/hockey/gold.py`: `attempts`, `shots_missed`, `shots_blocked`, `assists` del equipo, hoja vacía, columnas
  `goalie_*`, controles.
- `sports/basketball/gold.py`: hoja vacía, `position_group`, `position_role`, controles.
- `sports/gold_common.py`: `null_empty_sheets`.
- `sports/quality.py` (nuevo): los controles y `apply_marks`.
- `sports/standings.py` (nuevo): tabla, promedios y últimos N antes de un partido.
- `sports/odds_store.py`: `last_before_start`.
- `tools/sport_quality_report.py` (nuevo): el informe, solo lectura, con `--before` para comparar dos carpetas.
- Pruebas: `tests/test_sports_quality.py`, `test_sports_standings.py`, `test_sport_quality_report.py` (nuevas) y
  añadidos en `test_sports_silver.py`, `test_sports_gold_nba.py`, `test_sports_gold_nhl.py`, `test_sports_odds_store.py`.

## 6. Qué no se tocó y se propone

Estos archivos estaban fuera del encargo. Cada cambio es pequeño y está descrito para quien los lleve:

1. Pasar `pacer=shared_pacer("365scores", ...)` en los seis sitios de la sección 2, para que un 429 detenga a todas
   las sesiones como en fútbol.
2. `sports/dossier.py:136`: restar `goalie_<estadística>` del total del equipo antes de comparar. Con eso los ceros se
   deducen en 1.168 de 1.168 equipos y partido en tiros a puerta (hoy 1.163) y las pérdidas podrían entrar en la
   regla (hoy cuadran en 718; con el portero, en 1.168).
3. Que el dossier y los modelos lean `quality_flags`, y usen `sports.standings` para la tabla, los promedios y los
   últimos 40.
4. Agrupar a los jugadores de NBA por `position_group`: es un cambio de modelo y hay que validarlo antes.
5. `DATA_DICTIONARY.md` y `README.md`: columnas y tabla nuevas.
6. Capturar cuotas cerca del inicio: sin eso no hay «última previa» que mirar.
7. Días de descanso: que la actualización diaria guarde el calendario de forma que una un día con el siguiente
   (`sports/freshness.py:155`, `sports/extract.py:131`), que Gold se reconstruya cuando cambia el calendario y que
   esas filas se vuelvan a publicar (`sports/extract.py:232` solo publica los partidos nuevos). La final de la Copa
   NBA (competición 8036) no sale en el listado de la liga: el descanso de los dos finalistas quedó mal hasta que se
   pidió su calendario.

## 7. Qué habría que volver a publicar

`nba_team_game`, `nba_player_game`, `nhl_team_game` y `nhl_player_game`, enteras, después de reconstruir Silver y Gold
desde Bronze (sin red). Cambian: la duración y el ritmo de 2 partidos de NBA, `attempts` en todas las filas de NHL,
las casillas anuladas, las columnas nuevas y los días de descanso que estaban atrasados. No se publicó nada.
