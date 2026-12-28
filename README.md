# Football Analytics ⚽🏀🏒

App Streamlit para analizar **un partido** de fútbol, NBA o NHL: junta los últimos partidos de los dos equipos (API pública de
365Scores), calcula probabilidades con intervalo, las compara con las cuotas de Rushbet y BetPlay y arma un **archivo listo
para una IA**. Los datos pasan por capas **Bronze → Silver → Gold** en SQLite; el historial de predicciones vive en Postgres (Neon).

Las probabilidades son estimaciones, no garantías. A fecha de 2026-12-28 **ningún mercado ha demostrado ganarle a la casa**, así
que la columna CON VALOR sale vacía (ver «Selecciones»).

| Documento | Para qué |
|---|---|
| [Guía de uso](docs/GUIA_DE_USO.md) | Usar la app, sin tecnicismos |
| Este README | Cómo está hecha, cómo calcula y cómo se mantiene |
| [Diccionario de datos](DATA_DICTIONARY.md) | Tablas y columnas |
| [Informes](docs/superpowers/reports/) | Qué se midió antes de cada cambio, también lo que no funcionó |

| Deporte | Mercados con probabilidad propia |
|---|---|
| Fútbol | Resultado, goles, hándicap, mitades, descanso/final, córners, remates, tiros a puerta, faltas, tarjetas, jugadores y combinadas del mismo partido |
| NBA | Ganador, hándicap, total, total por equipo; mitad y cuarto (solo información); puntos, rebotes, asistencias, triples y sus sumas por jugador, por los dos lados, y los escalones «N o más» |
| NHL | Ganador, 60 minutos, hándicap, total, total por equipo; goles por periodo (solo información); tiros a puerta, puntos 1+ y asistencias 1+ por jugador |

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

La app abre con tres botones: **Fútbol**, **Baloncesto** y **Hockey**. En NBA y NHL se elige el partido en la cartelera y se
pulsa **Exportar dossier**: la app baja los partidos terminados que falten de los dos equipos y de sus últimos rivales, consulta
las cuotas, calcula y entrega el resumen (Markdown, hasta 66 KB) y `datos_completos.json`. Si aún falta algún partido, el archivo
dice «DATOS DESACTUALIZADOS» y no trae selecciones. Los dos deportes siguen marcados **EN PRUEBA**.

| Pieza | NBA | NHL |
|---|---|---|
| Equipos | Puntos a favor y en contra, acercados al promedio de la liga; lo reciente pesa más (vida media 10 partidos) | Lo mismo con goles (vida media 20), corrección de empates a 60 minutos y de partidos en días seguidos. En el hándicap, «por cuántos se gana» se corrige con lo medido en la liga |
| Jugadores | Producción por minuto × minutos de hoy (`player_engine.py`), leída en 20.000 partidos simulados junto con los equipos (`game_sim.py`) | Motor de patinadores (`skater_engine.py`) para tiros a puerta, puntos y asistencias |
| Periodos | Mitad y cuarto, solo información | 20.000 partidos simulados, solo información |
| Bajas y titulares | Escenario «falta un compañero» si una figura que jugó el último partido hoy no está (`missing_teammate.py`). Informa; nunca sube una selección | Portero titular: alineación de 365Scores o, si no está, la página del día de Daily Faceoff. Sin los dos confirmados no hay selecciones |

Con menos de 15 partidos de un equipo o de un jugador no se publica probabilidad. Cada fila del archivo dice con qué cálculo se
hizo. Las cuotas se leen en `sports/odds.py`: el alcance de cada mercado (con prórroga, 60 minutos, mitad, cuarto) sale del nombre
que le da la casa y, si no se reconoce, el mercado no sale. Solo se llama «cuota de cierre» a la tomada 15 minutos o menos antes
del inicio.

Estadísticas NHL que 365Scores omite cuando valen 0 (tiros, golpes, bloqueos, robos): cuentan como 0 solo si el jugador jugó y la
suma cuadra con el total del equipo; si no, «sin dato».

Datos en bases propias por deporte: `data/nba/` y `data/nhl/` (`bronze.db`, `silver.db`, `gold.db`).

| Capa | Contenido |
|---|---|
| Bronze `raw_payload` | JSON crudo de cada respuesta: partido, estadísticas del partido y de cada cuarto (NBA), jugada a jugada, listados |
| Silver | `game` (fecha con zona, temporada, tipo, sede, prórroga y penales), `game_period`, `team_stat` y `player_stat` en formato largo (toda estadística entra), `availability` (bajas y dudas con hora de consulta, se acumulan), `pbp_event`, `shot_chart`, `game_event`, `team`, `player`, `alias` |
| Gold NBA | `team_game` (posesiones, ritmo, ratings, cuatro factores, puntos por cuarto, descanso, back-to-back, 3 en 4 noches) y `player_game` (minutos, tiro, rebotes, asistencias, +/-, uso) |
| Gold NHL | `team_game` (60 minutos y final, períodos, superioridad e inferioridad, intentos, faceoffs, porteros, tiempo con portero retirado, descanso) y `player_game` (jugadores y porteros) |

La pretemporada y las etapas sin mapear se guardan con `in_model = 0`; los playoffs llevan `is_playoffs`. Un dato
que la API no trae queda vacío, nunca en 0. Los parámetros están en `config/sports/nba*.toml` y `nhl*.toml`.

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
`nba_team`, `nba_availability`, `nba_excluded_value` (igual `nhl_*`), unos pocos MB por temporada. Bronze y Silver (el detalle completo,
cientos de MB) se quedan solo en local. Cada descarga sube al final lo nuevo y todo lo del Gold local que aún no esté
en Neon; si Neon no responde, la app avisa y la próxima descarga lo vuelve a intentar. En la app, los partidos que ya
están en Neon no se vuelven a pedir a la API; la descarga por consola sí los baja para tener el archivo local
completo. Para subir a mano todo el Gold local:

```bash
python tools/sport_backfill.py --sport nba      # 1. que el PC tenga lo último
python -m tools.sport_rebuild --sport nba       # 2. rehacer Silver y Gold con el código actual
python tools/sport_publish.py --sport nba       # 3. subir
```

Los tres pasos van en ese orden: subir desde un PC atrasado reemplaza en Neon filas buenas por otras viejas.

Lo que 365Scores no trae: quintetos NBA, árbitros de NBA y NHL, xG y líneas de NHL, y casi nunca el portero titular antes del
partido.

## Cómo se usa (fútbol)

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
| **Cuotas y valor** | Tabla única con probabilidad del modelo, intervalo, cuota, casa, probabilidad de mercado sin margen, ventaja, EV, EV pesimista, opinión, cuarto de Kelly (una por opinión) y bandera (Valor firme, Valor posible, Sin prueba, Sin intervalo, Revisar, Sin valor); aviso de distancia al mercado; filtros y gráfico modelo vs. mercado; elección manual del partido de la casa |
| **Mercados** | Selector de familia (resultado, goles, hándicap, mitades, córners, tiros a puerta, remates, faltas, tarjetas) y de período (completo, 1T, 2T): gráfico "escalera" de más/menos con banda del modelo y puntos de mercado, más la tabla; matriz de marcadores y Descanso/Final |
| **Jugadores** | Tasas por 90 minutos ponderadas, props (1+, 2+ y 3+ remates; 1+ y 2+ a puerta; gol, falta, tarjeta, 1+ y 2+ faltas recibidas) con minutos esperados y el modelo usado en cada fila, disponibilidad según bajas, mapa de tiros con xG, goles vs xG |
| **Rendimiento** | Timeline de goles y xG por partido con atípicos marcados y media móvil ponderada, distribuciones, radar comparado, lista de atípicos con motivo, splits local/visitante y por mitad |
| **Contexto** | Bajas, dudas y alineación probable (nombres) con su impacto, árbitro y su factor, liga y corrección entre ligas, H2H, rivales y su fuerza, descanso entre partidos |
| **Combinadas** | Dos sugeridas y constructor manual con patas de equipo y de **jugador**; la probabilidad de que se cumplan todas sale de la tabla de marcadores o de 20.000 partidos simulados, no de multiplicar |
| **Historial** | Registro de predicciones (un lado por mercado) y su calibración: "n predicciones en m partidos", esperado vs. observado, Brier, acierto y ROI por familia y bandera; exportar e importar el registro (CSV) |
| **Exportar** | **Archivo para la IA** (Markdown, hasta 72 KB) y `datos_completos.json`; ZIP con los CSV; **archivo de jornada**, que junta las candidatas de los partidos analizados en la sesión y arma dobles entre ellos; calculadora para una cuota de otra casa |

### Archivo para la IA

Los tres deportes usan la misma plantilla (`core/template.py`). El orden es: instrucciones para la IA; 2 partido, horarios y de
dónde sale cada dato; 3 alertas; 4 bajas; 5 selecciones que pasan, candidatas y qué confirmar; 6 las que fallan un solo filtro;
7 comparación de equipos; 8 últimos 10 partidos; 9 jugadores; 10 árbitro y calibración. Lo que no cabe va en
`datos_completos.json`, que conviene subir junto al `.md`.

Las instrucciones piden a la IA buscar noticias, usar solo las probabilidades del archivo y dar un veredicto por selección:
VALE LA PENA, SOLO DIVERSIÓN o NO APOSTAR. Una noticia puede descartar una selección, nunca subirle la probabilidad.

Antes de exportar, `core/quality.py` revisa todo. Un dato dudoso saca solo la fila que toca; un fallo esencial (partido empezado,
cuotas viejas, muestra insuficiente, portero sin confirmar, datos atrasados) deja el archivo en calidad BAJA y sin selecciones.

---

## Selecciones: CON VALOR y CANDIDATA

Las reglas son las mismas en los tres deportes (`core/selection.py`); los umbrales están en `[selection]` de
`config/sports/football.toml`, `nba.toml` y `nhl.toml`.

- **Mezcla** = w × modelo + (1 − w) × mercado sin margen. `w` es el peso que habría acertado más en lo ya liquidado, por deporte y
  familia de mercado (`core/mixing.py`). Con menos de 200 selecciones o 30 partidos, w = 0,15.
- **Valor** = mezcla × cuota − 1. **Costo** = 1 − mercado × cuota.

| | CON VALOR | CANDIDATA |
|---|---|---|
| Qué es | Posible ventaja | Diversión: lo que menos pierde en su tramo |
| Familia de mercado | Debe haber pasado la prueba contra la casa | No se exige |
| Valor | ≥ 3 % | No se exige; se muestra el resultado medio |
| Cuota | 1,50–2,35 (hasta 3,50 en ganador, empate, hándicap y total con valor ≥ 5 %) | 1,30–1,60 o 1,65–2,35, hasta 3 por tramo |
| Costo | ≤ 8 % | ≤ 8 % |
| Diferencia modelo-mercado | ≤ 15 puntos | ≤ 20 puntos |
| Además | El mínimo del intervalo supera al mercado, lo observado supera a 1/cuota y el promedio simple también da valor | Jugadores: titulares con minutos altos |

En las dos se descarta lo que favorezca al lado que el modelo sobreestima en ganador o total (MISMO SESGO, más de 8 puntos).
CON VALOR está apagada por configuración en todo NHL y en los jugadores de NBA.

**La prueba contra la casa** (`core/validation.py`, función `gate`): 200 o más selecciones liquidadas, de 30 o más partidos, en las
que la mezcla se equivoque menos que el mercado por más de lo que explica la suerte. El veredicto solo cambia el **día 1 de cada
mes**, para no acertar por mirar muchas veces. Las filas de un mismo partido se juzgan juntas.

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
- **Valor**: la cuota se limpia de margen cuando la oferta tiene todos sus lados; EV = probabilidad × cuota − 1; EV pesimista usa el P05 del intervalo; cuarto de Kelly sobre la media entre modelo y mercado. *Valor firme* = EV pesimista > 0 y nivel ≠ Baja; *Valor posible* = EV de la media > 2%; *Sin prueba* = las cuentas dan valor, pero esa familia de mercado aún no ha pasado la prueba contra la casa, y no lleva monto; *Sin intervalo* = ventaja aparente en una fila sin intervalo del modelo (hándicap entero, descanso/final, jugadores), sin forma de confirmarla; *Revisar* = modelo y mercado difieren en más de 15 puntos o en más de 0.75 en escala logit (casi siempre falta información al modelo; nunca se muestra como valor). El intervalo del 90% mide solo el ruido de la muestra de partidos, no los errores del modelo ni de sus ajustes: «firme» significa que la apuesta mantiene EV positivo en el extremo bajo de ese intervalo, no es una garantía. Las tarjetas (también las de jugador) son una comparación aproximada (la casa cuenta la roja como 2) y nunca son valor firme.
- **Opiniones y monto**: muchas filas expresan la misma idea (Gana Elche, Elche empate anula, Elche hándicap −0.5, 2T Gana Elche…). Cada fila lleva su *opinión* ("A favor de Elche", "Más goles", "Más córners: Sevilla"…); solo la mejor fila de cada opinión lleva monto (cuarto de Kelly, una por opinión) y el total se acota al 10% de la banca con reparto proporcional. Si el modelo se separa más de 8 puntos del mercado sin margen en el 1X2 o en el más/menos 2.5, se avisa y todas las filas que dependen de esa opinión quedan como mucho en *Valor posible*.
- **Combinadas sugeridas**: salen de su propio grupo de candidatos (un lado por mercado, probabilidad entre 55% y 85%, un mercado por grupo), con patas de familias distintas ordenadas por P05.
- **Probabilidad de una combinada del mismo partido** (`analysis/same_match.py`): las patas de goles del mismo período salen de la tabla de marcadores; las demás se leen todas de las mismas 20.000 vueltas. A cada jugador de la combinada le toca, en cada vuelta, una parte de los remates, tiros a puerta, goles, faltas o tarjetas de su equipo, y la tabla del reparto se ajusta para que su probabilidad suelta siga siendo la publicada. En 302 partidos pasados, multiplicar se quedaba corto en las patas ligadas (`docs/superpowers/reports/2026-12-28-futbol-combinadas-mismo-partido.md`). La casa suele pagar menos que el producto de las cuotas en una combinada del mismo partido: hay que comparar con la cuota que muestre su boleto.
- **Registro y calibración**: cada análisis de un partido programado guarda sus predicciones, un lado por mercado, y sus cuotas (`prediction_log`, `odds_snapshot`); al terminar el partido se liquidan contra el resultado real y la pestaña Historial mide Brier, calibración y ROI. El peso del modelo frente al mercado sale de ese registro por familia; una familia con cálculo nuevo (`evidence_since` en `football.toml`) empieza de cero en esa versión. El mercado suele ser más preciso que este modelo: úsalo como filtro, no como oráculo.

Todo esto vive en `analysis/` y `core/`, sin Streamlit, y tiene pruebas en `tests/`.

Lo que se midió y **no** mejoró (por ejemplo, el estilo de los equipos y las zonas de tiro) está en `docs/superpowers/reports/`.
Conviene mirarlo antes de volver a intentarlo.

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
config/                     # settings, leagues.py (goles típicos y fuerza), w_evidence.csv (evidencia por familia)
  sports/*.toml             # parámetros de cada deporte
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
  match_sim.py              # 20.000 partidos simulados: totales, mitades, «quién tiene más»
  player_shots.py           # remates y tiros a puerta por jugador
  player_scenarios.py       # jugador titular, suplente o sin alineación
  selection_football.py     # CON VALOR y CANDIDATA de fútbol
  export_md.py              # archivo para la IA y datos_completos.json
  jornada.py                # archivo de jornada: varios partidos y dobles
  dossier.py                # secciones de los archivos y ZIP con CSV
core/
  selection.py              # reglas de CON VALOR y CANDIDATA, iguales en los tres deportes
  mixing.py                 # peso w del modelo frente al mercado
  validation.py             # prueba que debe pasar una familia de mercado
  quality.py                # control antes de exportar: ALTA, MEDIA o BAJA
  template.py               # plantilla e instrucciones del archivo para la IA
  confirm.py                # tabla «Qué confirmar»
  names.py, squads.py       # nombres de la casa → jugadores de las dos plantillas
  browser_fetch.py          # cuotas pedidas por el navegador del usuario
  exports.py                # último archivo recalculado de cada partido
  count_regression.py       # regresión de conteos con freno (matriz dispersa y Cholesky), común a los tres deportes
  history_job.py            # completa en segundo plano los 40 partidos oficiales de cada equipo
  market_key.py             # clave de un mercado → periodo, familia, línea y lado
  settle.py                 # liquida partidos terminados y guarda la última cuota previa
sports/                     # NBA y NHL
  service.py                # lo que usa la pantalla: cartelera, partido, exportación
  extract.py, silver.py, gold.py   # descarga y capas
  simple_model.py           # cálculo de equipos
  odds.py, ladders.py       # cuotas de la casa y escalones «N o más»
  dossier.py                # archivo para la IA
  freshness.py              # baja lo que falte antes de exportar
  remote.py                 # Gold en Neon
  basketball/, hockey/      # motores propios de cada deporte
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
tools/                      # tareas y mediciones (ver «Mantenimiento»)
tests/                      # pytest + fixtures reales de la API + humo de Streamlit
```

### Fuente de cuotas y límites

Las cuotas salen del **JSON público del proveedor** que sirve la oferta de Rushbet y BetPlay (mismo proveedor, mismos eventos), sin iniciar sesión
ni raspar páginas. Es una fuente pensada para sus propias webs, no una API contratada:

- Uso personal y de baja frecuencia: una lista y un partido por casa y análisis, caché de 5 minutos, timeout de 10 s.
- El proveedor no atiende a servidores de centros de datos (responde 410 a Streamlit Cloud). Por eso, en la nube, las cuotas las pide
  **el navegador de quien usa la app** (`core/browser_fetch.py`, `ui/browser_odds.py`). No se usan proxies ni se cambia de dirección.
- Rushbet y BetPlay cuentan como **una** opinión. La segunda es bwin, que llega por 365Scores.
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
3. En *Settings → Secrets* define las claves de la tabla.

Cada subida a `main` se publica sola.

| Clave | Para qué | Dónde |
|---|---|---|
| `AUTH_USER`, `AUTH_PASSWORD` | Entrar a la app | Streamlit |
| `DATABASE_URL` | Historial, cuotas guardadas y datos de NBA y NHL (Neon). Sin ella todo queda en el disco local, que la nube borra | Streamlit, GitHub Actions y `.env.local` del PC |
| `FOOTBALL_STORE_URL` | Partidos de fútbol compartidos (opcional, abajo) | Los mismos tres |

El repositorio es público: ninguna de estas claves va en el código. Para trabajar sin tocar la base real, `FOOTBALL_TRACKING_LOCAL=1`
guarda el registro en local y `FOOTBALL_DATA_DIR` cambia la carpeta de datos.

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

## Mantenimiento

### Tareas automáticas (GitHub Actions)

| Tarea | Cuándo (Bogotá) | Qué hace |
|---|---|---|
| `daily-update.yml` | 05:00; GitHub suele retrasarla varias horas | Baja los partidos terminados de NBA y NHL y los sube a Neon |
| `settle.yml` | 05:30 y 17:30 | Marca qué predicciones acertaron y guarda la última cuota previa |
| `closing-odds.yml` | Cada hora | En los partidos ya analizados: rehace el archivo entre 50 y 15 minutos antes del inicio y consulta la cuota cerca del cierre |

`closing-odds.yml` corre en un centro de datos, donde Rushbet y BetPlay pueden no responder. Un archivo recalculado solo puede venir
sin esas cuotas.

### A mano

| Cada cuánto | Qué | Comando |
|---|---|---|
| 2 semanas | Valores típicos de jugadores NBA. El archivo avisa a los 28 días | `python tools/nba_player_check.py --data data/nba --typical --cut <fecha>` y pegar en `config/sports/nba_players.toml` |
| 1 mes | Corrección del hándicap NHL | `python -m tools.nhl_margin_refresh` (con `--write` la guarda) |
| Tras cambiar la lectura de datos NBA o NHL | Rehacer las capas | `python -m tools.sport_rebuild --sport nba nhl` |
| Cuando se quiera | Copia del historial de Neon en el PC | `python -m tools.merge_history --backup` |
| Desde el 2027-01-01, una vez | Unir el historial de la base Neon anterior | `python -m tools.merge_history --source OLD_DATABASE_URL --dry-run`, revisar y repetir sin `--dry-run` |

Otras herramientas de `tools/`: las `*_check.py` miden un motor contra partidos ya jugados, `market_backtest.py` calcula la evidencia
de cada familia, `validation_report.py` hace las tablas de validación y las `*_quality_report.py` revisan los datos guardados. Cada
una explica su uso en las primeras líneas del archivo.

### Para cambiar un modelo

1. Medir la idea en partidos pasados que no se usaron para elegirla. Si no mejora, dejar el informe y no conectarla.
2. Si cambia el cálculo de una familia, anotarlo en `evidence_since` (fútbol) o `evidence_from` (NBA y NHL), para que lo viejo no
   cuente como prueba de lo nuevo.
3. Correr todas las pruebas antes de subir a `main`.

### Limitaciones conocidas

- Ninguna familia de mercado ha pasado aún la prueba contra la casa.
- La app no conoce noticias, descansos anunciados ni motivación: eso lo busca la IA.
- La cuota justa de las combinadas del mismo partido no se ha comparado con la que ofrece Rushbet.
- En NBA y NHL no hay pantalla de combinadas.
- En NHL la app no lee las líneas de tiros a puerta por equipo.

---

## Power BI / SQL Server

`transform/sqlite_to_sqlserver.py` migra todas las tablas de Gold (incluidas `fact_shot`, `fact_event`,
`dim_team_strength` y `meta_info`) a una instancia local de SQL Server. Ver el script para la cadena de conexión.
