# Sección 10 (dossier), fase 1: qué dice cada selección, «Qué confirmar» y reglas de la IA lectora — diseño

Fecha: 2026-12-23. Rama `dossier-fase1`, creada desde lo publicado esa mañana (480b2b1) y llevada después sobre `main` en
ce890dd (`futbol-v8`). Nada llega a `main` sin la aprobación explícita del usuario. Los números medidos están en
`docs/superpowers/reports/2026-12-23-dossier-fase1-antes-despues.md`.

## 1. Pedido

Texto del usuario: «10. DOSSIER: Conserva plantilla y filtros actuales; sube la versión del modelo. Por selección: modelo
usado y por qué, probabilidad, intervalo, mercado, mezcla, cuota, casa, hora, cuota mínima, valor, costo y muestra.
Escenarios: titular, suplente, falta un compañero, cada portero. Lista "Qué confirmar" y a qué selección afecta. Para la
IA lectora: busca noticias de 48 horas con fuente y hora. Un hecho cambia de escenario o descarta; una opinión solo baja
la confianza. No inventa probabilidades. Compara la cuota actual con la mínima. Si no hay valor: "no apostar".»

Esta fase es solo de presentación: no cambia ninguna probabilidad, ningún filtro ni la columna de ninguna fila. Sube la
versión de la plantilla (`plantilla-7`), no la de los modelos. La segunda parte añade las tablas de escenarios que los
modelos de hoy ya saben calcular.

## 2. Qué faltaba (inventario de la mañana, partes A2 a A5)

- CON VALOR y «fallan un solo filtro» no traían la cuota mínima; las candidatas no traían el intervalo.
- Ninguna fila decía con qué cálculo salió su probabilidad ni por qué, ni la hora de su cuota, ni su muestra.
- Las candidatas no mostraban el peso de su familia de mercado: una fila de primera mitad con el modelo 12 puntos por
  encima de la casa se veía igual que una de un mercado medido (dossier real de Olympiacos–AEK).
- No había lista «Qué confirmar», y nada estaba atado a las selecciones que afecta.
- El prompt contradecía la especificación en «si no hay valor: no apostar», pedía «fuente y fecha» (no hora), decía «puede
  descartar», no mandaba comparar con la cuota mínima de cada fila y traía contexto de fútbol en los archivos de NBA y NHL.

## 3. Cómo poner doce cosas en cada fila: tres caminos

| Camino | A favor | En contra |
|---|---|---|
| A. Una tabla ancha con todo escrito en cada celda (nombre del cálculo y motivo completos) | Todo a la vista en la fila | Cada fila repite 150–200 bytes de texto; fútbol tiene un tope de 60 KB y ya iba a 1–2 KB de él |
| B. Una ficha por selección (bloque de 12 renglones) | Se lee muy bien | Unos 250 bytes por selección y 26 selecciones impresas: 6,5 KB; rompe «conserva plantilla» (las tablas desaparecen) |
| C. Columnas cortas más una leyenda | Las tablas siguen siendo las mismas, con columnas nuevas de pocos caracteres; lo largo se escribe una sola vez | Para leer «por qué» hay que mirar la leyenda, que está sobre la tabla |

Elegido: **C**. Es lo que cabe y lo que conserva la plantilla.

- Columna «N.º»: cada fila impresa tiene un nombre corto (V1, C2, F3: CON VALOR, candidata, sección 6). Con él la citan
  la leyenda y «Qué confirmar».
- Columna «Cálculo»: una etiqueta corta («goles+xG», «goles 1T», «regresión», «promedio (respaldo)», «equipo+portero»,
  «jugador»…). La leyenda dice, solo para las etiquetas de las filas impresas ese día, qué cálculo es y por qué se usó
  (partido de liga con datos suficientes; cada mitad es lo esperado del partido por su parte típica; no se usó la
  regresión por tal motivo; falta confirmar el portero). El texto de las mitades se lee del reparto que usa el modelo
  (`analysis.models.HALF_SPLIT`), para que no describa un cálculo que no se hizo. La columna «Modelo» sigue siendo la
  probabilidad del modelo: cambiarle el nombre rompería la plantilla.
- Columna «Hora»: la de la cuota de esa fila, en hora de Colombia. Con cuotas guardadas cada fila lleva la suya.
- Columna «Muestra (partidos)»: los partidos detrás de esa probabilidad.
- Columna «Familia: w (muestra)»: la familia de mercado de la fila, su peso, sus selecciones y partidos medidos y el
  veredicto («por defecto», «mercado mejor», «modelo igual o mejor»). Una línea de la leyenda nombra las filas de hoy
  cuya familia no está medida.
- «Cuota mínima»: un significado por tabla, escrito en el encabezado. En CON VALOR y sección 6, la más baja con la que
  el valor llega a su umbral; en candidatas, 1 ÷ mezcla, como hasta ahora.

Todo esto son campos nuevos en cada selección (también en `datos_completos.json`); la función que clasifica
(`core.selection.classify`) no se toca.

## 4. «Qué confirmar»

Una tabla dentro de la sección 5, después de las candidatas (no se añade ninguna sección): qué debe cumplirse fuera del
archivo, dónde se comprueba, a qué filas afecta (por su «N.º»; con tres o menos, también su nombre) y qué les pasa si no se
cumple. Sale de lo que cada fila y el partido ya traen (`core/confirm.py`): cuota de ahora contra la mínima, porteros de
NHL, alineación oficial, titulares y minutos, jugadores en duda, liquidación de tarjetas, modelo a más de 8 puntos del
mercado y un solo proveedor de cuotas. Un punto que no toca ninguna fila impresa no se escribe.

Las filas que se pueden elegir son las de CON VALOR y las candidatas. Las de la sección 6 solo entran cuando lo que
hay que confirmar es justo el filtro que les falla (portero de NHL sin confirmar).

## 5. Reglas de la IA lectora

El prompt conserva estructura y pasos (CONTEXTO, PASOS 1 a 9). Cambia lo necesario para que las cinco frases de la
especificación estén y ninguna se contradiga, con la decisión ya tomada sobre las candidatas: si CON VALOR está vacía, la
primera frase sobre apuestas es «Hoy no hay apuesta con valor: no apostar», y las candidatas se ofrecen como lo que son,
sin valor, solo entretenimiento. Hay un prompt por deporte (mismas reglas; cambian las líneas que describen el modelo), y
el número de candidatas por tramo se lee de la configuración.

## 6. Segunda parte: escenarios que ya se pueden calcular

Números nuevos; ninguno de los que había cambia.

**NHL, «cada portero»** (`sports/dossier.py`: `goalie_scenarios`). Tabla «Escenarios por portero» en la sección 5, después
de «Qué confirmar».

- Qué porteros: el de hoy y el de más titularidades de cada equipo, dos por equipo: cuatro parejas caben en una tabla. Un
  tercero no está; si sale, la fila se descarta y la tabla lo dice.
- Qué filas: las de equipo ya impresas (CON VALOR y candidatas; con un portero sin confirmar, las de la sección 6 que solo
  falla ese filtro). Las de jugadores no entran: su cálculo no usa el portero.
- Cómo se calcula: el camino del archivo, entero, con esa pareja como confirmada (proyección, mercados, clasificación y
  revisión de calidad). No hay una fórmula aparte, así que la columna de hoy repite la fila impresa y cualquier otra dice
  lo que diría el archivo exportado con esa pareja.
- Qué dice cada celda: modelo → mezcla · cuota mínima · columna que tendría la fila. La columna hace falta: un portero
  puede sacar una fila de los filtros. La cuota mínima es la de esa columna (en CON VALOR, la del umbral de valor; en
  las demás, 1 ÷ mezcla) y la leyenda de la tabla lo dice.
- Un portero sin confirmar sigue bloqueando las selecciones: la tabla dice cómo quedarían, no las habilita.

**Fútbol, «titular, suplente»** (`analysis/players.py`: `scenario_probs`; `analysis/player_scenarios.py`). Cada jugador
lleva sus tres bases de minutos (titular, suplente, sin alineación) y la probabilidad de cada mercado con cada una: las
mismas tasas, el mismo ajuste por rival y la misma cuenta; solo cambian los minutos.

- La tabla «Escenarios por jugador» va en la sección 9 y solo mientras la alineación no es oficial: con alineación
  oficial, quién sale ya es un hecho y el archivo usa esa base. Así los archivos con alineación oficial no crecen.
- Jugadores: los que tienen cuota hoy, primero los que estén detrás de una selección impresa, hasta cinco (la tabla ocupa
  1,4 KB y el resumen tiene un tope de 60 KB). Todos están en `datos_completos.json` (`scenarios.players`).
- El prompt de fútbol no menciona la tabla: no hay sitio y la tabla se explica sola.

**«Falta un compañero» y NBA.** Hoy no hay modelo que lo calcule (el ajuste por bajas está apagado en los tres deportes).
No se imprime nada inventado: «Qué confirmar» dice que el archivo no trae ese escenario y que el hecho descarta; el
prompt de NBA dice que el archivo no trae escenarios. Queda el sitio para engancharlo: `core/confirm.py` (`Facts`) y la
clave `scenarios` del JSON.

## 7. Cómo se prueba que nada se movió

- `tests/test_dossier_scope.py`: un archivo guardado con el código publicado (fútbol, NBA, NHL sin y con portero
  confirmado); cada número y cada clasificación deben seguir idénticos; solo se admiten campos nuevos.
- `tools/dossier_compare.py` sobre los seis archivos de referencia, antes y después.
- Escenarios: la columna de hoy contra la fila impresa, y cada otra pareja o base de minutos contra el archivo que sale
  al exportar con ella (`tests/test_goalie_scenarios.py`, `tests/test_player_scenarios.py`).
