# Sección 10 (dossier), fase 1: qué dice cada selección, «Qué confirmar» y reglas de la IA lectora — diseño

Fecha: 2026-12-23. Rama `dossier-fase1`, creada desde lo publicado (480b2b1). Nada llega a `main` sin la aprobación
explícita del usuario. Los números medidos están en `docs/superpowers/reports/2026-12-23-dossier-fase1-antes-despues.md`.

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
  (partido de liga con datos suficientes; no hay xG por mitad; no se usó la regresión por tal motivo; falta confirmar el
  portero). La columna «Modelo» sigue siendo la probabilidad del modelo: cambiarle el nombre rompería la plantilla.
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

- NHL: probabilidad del modelo de cada fila impresa según qué portero salga en cada equipo (el efecto del portero ya
  existe; hoy solo se aplica al confirmado).
- Fútbol: jugadores con cuota hoy, con sus minutos y probabilidades como titular, como suplente y sin alineación
  publicada (las tres bases de minutos ya existen).
- «Falta un compañero» y NBA: hoy no hay modelo que lo calcule. No se imprime nada inventado.

## 7. Cómo se prueba que nada se movió

- `tests/test_dossier_scope.py`: un archivo guardado con el código publicado (fútbol, NBA, NHL sin y con portero
  confirmado); cada número y cada clasificación deben seguir idénticos; solo se admiten campos nuevos.
- `tools/dossier_compare.py` sobre los seis archivos de referencia, antes y después.
