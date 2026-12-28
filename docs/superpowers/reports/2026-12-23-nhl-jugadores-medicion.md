# NHL, patinadores: antes y después

Rama `nhl-jugadores-conexion`, modelo `nhl-patinadores-v1`. En esta rama el motor ya está conectado al dossier de NHL
(sección «Conectado al dossier»); no está publicado. Las mediciones salen de partidos ya jugados, analizados como si
faltara por jugarlos: cada uno solo con los partidos que empezaron antes del primer partido
de su día. «Log loss» y «Brier» miden el error de la probabilidad de pasar una línea: menos es mejor. Entre corchetes,
el intervalo del 90 % remuestreando partidos enteros: si no cruza el cero, la diferencia no se explica por azar.

Segunda versión, del mismo 23 de diciembre, después de una revisión independiente. La revisión reprodujo los números
de tiros a puerta, puntos, asistencias y «anotará» y no encontró fugas de información, pero señaló dos frases que
decían más de lo medido (el resumen y la calibración de golpes). Aquí están corregidas. Ningún número medido cambió:
las 129.055 predicciones guardadas salen idénticas con el código de ahora.

Tercera versión, del mismo día: el motor quedó conectado al dossier. Ninguna medición anterior cambió. Lo nuevo está
en «Conectado al dossier (tercera ronda)», en las decisiones del coordinador y en los límites.

**Lo que esto NO dice:** que el modelo le gane a la casa. No hay historial de cuotas de jugadores (solo 2 partidos
guardados). Lo que sí dice: en tiros a puerta y en puntos predice partidos no vistos mejor que el modelo que hoy usa
la app, y en esos dos mercados lo que anuncia se cumple.

## Resumen

En los 137 partidos que no se miraron al elegir nada (del 4 al 21 de diciembre):

- **Mejoran al modelo de producción** (el `player_props` real, el que hoy publica la app): **tiros a puerta**, −0,0058
  [−0,0091; −0,0025], y **puntos (1 o más)**, −0,0108 [−0,0157; −0,0060].
- **Mejoran a la misma fórmula de hoy aplicada a una columna que hoy no es mercado**: **asistencias (1 o más)**,
  −0,0096 [−0,0142; −0,0051] (el dossier las proyecta pero no las ofrece), y **«anotará»**, −0,0087
  [−0,0125; −0,0052] (mercado oculto en la app).
- **Bloqueos y golpes no tienen modelo de producción con que compararse.** Contra lo más sencillo bien hecho (cada
  estadística sola, acercada a su posición): bloqueos empata, −0,0021 [−0,0043; +0,0000], y golpes gana por muy poco,
  −0,0021 [−0,0031; −0,0012]. Además **prometen de más**: cuando el modelo dice entre 55 % y 70 %, en bloqueos pasa 6
  puntos menos y en golpes 4 puntos menos.
- La mejora es pequeña: 1 % del error en tiros a puerta, 1,7 % en puntos y en asistencias.
- Casi toda se consigue solo con lo que ya está en Gold (la caja): tiros a puerta −0,0056 [−0,0083; −0,0028], puntos
  −0,0092 [−0,0139; −0,0046], asistencias −0,0086 [−0,0131; −0,0043]. El jugada a jugada añade poco.
- **Ya conectado al dossier en la rama, sin publicar.** No aparece ni desaparece ninguna línea y nadie gana ni pierde
  la probabilidad. Cambian los números: en los dos partidos guardados con cuotas, de 4 a 5 puntos de media.

## Decisiones del coordinador (2026-12-23, tras la revisión)

Son decisiones del coordinador del proyecto, no del autor de este informe. Están escritas en
`config/sports/nhl_players.toml`, sección `[markets]`.

- **Se muestran: tiros a puerta, puntos y asistencias.** «Anotará» sigue oculto, como hoy.
- **Bloqueos y golpes no se muestran todavía.** No hay modelo de hoy con que compararlos, bloqueos empata con lo
  sencillo y los dos prometen de 4 a 6 puntos de más justo donde apuesta el usuario. Su dispersión no se retoca ahora:
  todos los partidos guardados ya se miraron. Esperan partidos nuevos. El motor los sigue calculando.
- **Un solo modelo conjunto para los mercados que se muestran**, también en tiros a puerta, donde el conjunto contra lo
  sencillo roza el cero (−0,0022 [−0,0044; +0,0002]). Motivo: un solo camino de código y números coherentes entre
  mercados, y no es peor. Coste si es un error: complejidad sin ganancia en ese mercado.
- **En la nube, solo Gold** (el vector de la caja). El jugada a jugada añade unos 0,0016 en puntos y 0,0010 en
  asistencias: no compensa cambiar el esquema ahora.

Para conectarlo (tercera ronda):

- **Quién recibe probabilidad: los mismos que hoy.** La cuenta de partidos vuelve a empezar tras una ausencia o un
  cambio de rol, y con menos de 15 no hay probabilidad. El motor puede estimar con toda la temporada, pero solo
  publica donde el dossier ya publicaba. Lo medido sobre los demás casos queda más abajo, como opción abierta para el
  usuario.
- **Tabla de jugadores: una fuente por columna, con su nombre.** Tiros a puerta, puntos y asistencias, del motor;
  goles, del modelo simple. El mismo jugador nunca enseña dos números de lo mismo.
- **La referencia de la liga se guarda en la base externa** y la refresca el trabajo diario. Su antigüedad se enseña
  junto a la fecha de los datos y nunca apaga el modelo; pasados 7 días, el dossier dice cuántos tiene.
- **Jugadores que cambiaron de equipo**: límite aceptado; la fila lo dice.
- **Las líneas de jugador se registran** con el nombre del modelo que hizo cada una, sin cambiar la versión del
  deporte (`nhl-simple-v4`).
- **Los partidos de la prueba son, desde ahora, una mirada posterior, no un veredicto.**

## Qué se propone

Para cada patinador: tasa por minuto × minutos esperados × entorno del partido.

- **Tasa por minuto.** Hoy cada estadística se mira sola. El modelo nuevo mira juntas todas las del jugador (con Gold:
  tiros a puerta, goles, asistencias, bloqueos, golpes, robos y sus minutos; con el jugada a jugada, además, tiros
  fallados, tiros que le bloquean, pérdidas e intentos en superioridad) y las acerca a la media de su posición de una
  vez: quien juega muchos minutos o produce en varias estadísticas suele producir más aunque en pocos partidos todavía
  no se vea. Cuánto se fía de cada número depende de los minutos que lleva jugados.
- **Minutos esperados.** Sus partidos anteriores, pesando más los últimos.
- **Entorno.** En puntos, asistencias y goles: cuántos goles recibe el rival de hoy. En bloqueos: cuánto le bloquean
  al rival, y si juega en casa. En tiros a puerta y golpes no se mueve nada, porque no mejoraba.
- **Probabilidad.** Poisson, y una distribución algo más ancha en tiros a puerta de delanteros, bloqueos y golpes.
- Con menos de 15 partidos del jugador o de un equipo hay media pero no probabilidad. La pretemporada no cuenta.

## Resultado en partidos no vistos (prueba)

137 partidos, 605 jugadores, 4.192 unidades jugador-partido por mercado (4.186 en tiros a puerta). Líneas: tiros a
puerta 1,5 / 2,5 / 3,5; bloqueos 0,5 / 1,5 / 2,5; golpes 0,5 a 3,5; puntos, asistencias y gol 0,5; solo las cercanas
al nivel de cada jugador. Quedan fuera 191 unidades para las que el dossier de hoy no da proyección.

### Mercados con algo de hoy con que comparar

«Nuevo» es el modelo con el jugada a jugada; «solo Gold» es el mismo modelo con la caja, que es el que usará la nube.

| Mercado | Se compara con | Filas | Hoy | Nuevo | Diferencia | Brier hoy → nuevo | Solo Gold | Diferencia solo Gold |
|---|---|---|---|---|---|---|---|---|
| Tiros a puerta | el modelo de producción | 7.214 | 0,6193 | 0,6135 | −0,0058 [−0,0091; −0,0025] | 0,2146 → 0,2121 | 0,6137 | −0,0056 [−0,0083; −0,0028] |
| Puntos, 1 o más | el modelo de producción | 3.765 | 0,6299 | 0,6190 | −0,0108 [−0,0157; −0,0060] | 0,2195 → 0,2149 | 0,6207 | −0,0092 [−0,0139; −0,0046] |
| Asistencias, 1 o más | la fórmula de hoy; hoy no es mercado | 3.176 | 0,5758 | 0,5662 | −0,0096 [−0,0142; −0,0051] | 0,1942 → 0,1906 | 0,5672 | −0,0086 [−0,0131; −0,0043] |
| Anotará | la fórmula de hoy; mercado oculto | 1.941 | 0,5405 | 0,5318 | −0,0087 [−0,0125; −0,0052] | 0,1783 → 0,1752 | 0,5330 | −0,0076 [−0,0113; −0,0039] |

«El modelo de producción» es la probabilidad que publica `player_props`: la herramienta lo comprueba antes de medir
(90 probabilidades iguales) y la revisión lo comprobó aparte en 496.

### Mercados sin modelo de hoy (no se mostrarán por ahora)

| Mercado | Filas | Lo sencillo (cada estadística sola) | Nuevo | Nuevo contra lo sencillo | Brier |
|---|---|---|---|---|---|
| Bloqueos | 6.593 | 0,6095 | 0,6074 | −0,0021 [−0,0043; +0,0000]: empate | 0,2105 → 0,2096 |
| Golpes | 8.146 | 0,6145 | 0,6124 | −0,0021 [−0,0031; −0,0012] | 0,2125 → 0,2116 |

Hoy el dossier no proyecta bloqueos ni golpes. Si se le añade la columna a su método sale 0,6106 en bloqueos (nuevo
contra eso: −0,0032 [−0,0058; −0,0006], pero remuestreando partidos y jugadores a la vez el intervalo cruza el cero:
[−0,0077; +0,0012]) y 0,6738 en golpes (usaría un parámetro pensado para goles: no es una comparación justa). Ninguna
de las dos cosas es un modelo de producción.

### Otros cortes del mismo tramo

Nuevo contra hoy, en los mercados con comparación:

- Solo la línea más cercana al 50 % de cada jugador (la casa da una por jugador): tiros a puerta −0,0064
  [−0,0098; −0,0032]; puntos −0,0108; asistencias −0,0096 (en estos dos solo hay una línea).
- Solo los jugadores a los que hoy se les publicaría probabilidad: tiros a puerta −0,0056 [−0,0089; −0,0023]; puntos
  −0,0098 [−0,0148; −0,0050]; asistencias −0,0080 [−0,0126; −0,0036].
- Error medio de la media (conteo): tiros a puerta 1,042 → 1,028; puntos 0,558 → 0,543; asistencias 0,426 → 0,417.

Cortes que hizo la revisión independiente, repetidos aquí con las funciones de la herramienta sobre las mismas
predicciones guardadas (coinciden con los suyos salvo el último decimal de algún intervalo):

- **Todas las líneas usuales, no solo las cercanas:** tiros a puerta (12.558 filas) −0,0046 [−0,0070; −0,0023];
  puntos (4.192) −0,0114 [−0,0158; −0,0069]; asistencias (4.192) −0,0115 [−0,0156; −0,0076]; anotará (4.192) −0,0082
  [−0,0111; −0,0054].
- **Solo los 10 patinadores de cada equipo con más media propia en esa estadística** (a quienes la casa suele dar
  línea): tiros a puerta, línea principal (2.740 filas) −0,0062 [−0,0103; −0,0021] contra hoy y −0,0012
  [−0,0041; +0,0016] contra lo sencillo; tiros a puerta, líneas cercanas (5.939) −0,0056 [−0,0094; −0,0017]; puntos
  (2.728) −0,0081 [−0,0138; −0,0025] contra hoy y −0,0056 [−0,0093; −0,0016] contra lo sencillo; asistencias (2.688)
  −0,0097 [−0,0145; −0,0050]; anotará (1.937) −0,0087 [−0,0124; −0,0051]. Bloqueos, línea principal (2.740) −0,0026
  [−0,0061; +0,0008] contra el método del dossier con la columna añadida: no se distingue de cero.
- **Solo los 6 primeros de cada equipo:** tiros a puerta, línea principal (1.644 filas) −0,0070 [−0,0123; −0,0016];
  puntos (1.635) −0,0065 [−0,0132; −0,0001], que apenas deja fuera el cero; asistencias (1.639) −0,0083
  [−0,0138; −0,0028]; anotará (1.606) −0,0067 [−0,0108; −0,0026]; bloqueos (1.644) −0,0025 [−0,0069; +0,0017].
- **Intervalo más exigente, remuestreando partidos y jugadores a la vez:** tiros a puerta [−0,0111; −0,0004]; puntos
  [−0,0180; −0,0042]; asistencias [−0,0164; −0,0029]; anotará [−0,0153; −0,0024]. Los cuatro siguen sin cruzar el cero.

## La misma cuenta en los otros tramos

| Mercado | Validación (196 partidos, donde se eligió todo) | Todo el recorrido (333 partidos) |
|---|---|---|
| Tiros a puerta | 0,6129 → 0,6079, −0,0050 [−0,0077; −0,0025]; solo Gold −0,0026 [−0,0047; −0,0006] | 0,6156 → 0,6103, −0,0054 [−0,0074; −0,0033]; solo Gold −0,0039 [−0,0055; −0,0022] |
| Puntos, 1 o más | 0,6404 → 0,6303, −0,0101 [−0,0137; −0,0064]; solo Gold −0,0086 [−0,0120; −0,0050] | 0,6358 → 0,6254, −0,0104 [−0,0133; −0,0075]; solo Gold −0,0089 [−0,0117; −0,0061] |
| Asistencias, 1 o más | 0,5931 → 0,5850, −0,0081 [−0,0119; −0,0042]; solo Gold −0,0068 [−0,0105; −0,0030] | 0,5855 → 0,5768, −0,0088 [−0,0118; −0,0058]; solo Gold −0,0076 [−0,0105; −0,0047] |
| Anotará | 0,5306 → 0,5256, −0,0050 [−0,0084; −0,0016] | 0,5348 → 0,5282, −0,0066 [−0,0091; −0,0041] |
| Bloqueos (contra el método del dossier con la columna añadida) | 0,6168 → 0,6110, −0,0057 [−0,0080; −0,0034] | 0,6140 → 0,6094, −0,0046 [−0,0063; −0,0028] |
| Golpes (contra lo sencillo) | 0,6170 → 0,6148, −0,0022 [−0,0032; −0,0012] | 0,6159 → 0,6137, −0,0022 [−0,0029; −0,0015] |

La validación va del 31 de octubre al 3 de diciembre; la prueba, del 4 al 21 de diciembre. Los primeros 15 partidos
de cada equipo no se evalúan (regla de los 15).

## De dónde sale la mejora (prueba, diferencia de log loss contra hoy)

En bloqueos «hoy» es el método del dossier con la columna añadida, que no es un modelo de producción.

| Paso | Tiros a puerta | Bloqueos | Puntos | Asistencias | Anotará |
|---|---|---|---|---|---|
| Media de su posición (referencia) | +0,0686 | +0,0133 | +0,0335 | +0,0252 | +0,0209 |
| Cada estadística sola, bien ajustada («simple») | −0,0036 [−0,0059; −0,0015] | −0,0010 [−0,0027; +0,0006] | −0,0038 [−0,0064; −0,0013] | −0,0041 [−0,0066; −0,0018] | −0,0010 [−0,0032; +0,0012] |
| Todas juntas («conjunto») | −0,0056 [−0,0091; −0,0022] | −0,0010 [−0,0031; +0,0011] | −0,0092 [−0,0136; −0,0048] | −0,0077 [−0,0121; −0,0034] | −0,0077 [−0,0112; −0,0044] |
| + entorno del partido | −0,0056 (no aplica) | −0,0017 [−0,0044; +0,0009] | −0,0108 [−0,0157; −0,0060] | −0,0096 [−0,0142; −0,0051] | −0,0087 [−0,0125; −0,0052] |
| + distribución más ancha («completo», el medido como «nuevo») | −0,0058 [−0,0091; −0,0025] | −0,0032 [−0,0058; −0,0006] | igual | igual | igual |
| Lo mismo solo con la caja de Gold («caja», lo que usará la nube) | −0,0056 [−0,0083; −0,0028] | −0,0029 [−0,0057; −0,0002] | −0,0092 [−0,0139; −0,0046] | −0,0086 [−0,0131; −0,0043] | −0,0076 [−0,0113; −0,0039] |

Lectura honesta de la tabla:

- **«Completo» contra «simple»** (¿hace falta mirar las estadísticas juntas?): puntos −0,0070 [−0,0103; −0,0036],
  asistencias −0,0054 [−0,0087; −0,0022], anotará −0,0078 [−0,0108; −0,0047] y golpes −0,0021 [−0,0031; −0,0012]: sí.
  Tiros a puerta −0,0022 [−0,0044; +0,0002] y bloqueos −0,0021 [−0,0043; +0,0000]: roza el cero. En validación sí lo
  superaba (tiros a puerta −0,0029 [−0,0053; −0,0006], bloqueos −0,0040 [−0,0057; −0,0023]); en la prueba no se
  repitió con claridad. En tiros a puerta lo seguro es que el modelo de hoy se mejora; que el conjunto supere a lo
  sencillo no quedó demostrado (el coordinador decidió usar el conjunto igualmente: ver arriba).
- **Solo con Gold, en validación** (se puede mirar sin tocar la prueba): «caja» contra «simple», tiros a puerta
  −0,0005 [−0,0021; +0,0010] (empate), puntos −0,0065 [−0,0093; −0,0034], asistencias −0,0061 [−0,0091; −0,0031].
- **Bloqueos**: lo poco que mejora viene del entorno y de la distribución más ancha, no de las tasas.
- **Jugada a jugada** («completo» contra «caja»): tiros a puerta −0,0002 [−0,0018; +0,0015], bloqueos −0,0003
  [−0,0008; +0,0002], golpes −0,0001: nada. Puntos −0,0016 [−0,0027; −0,0005] y asistencias −0,0010
  [−0,0018; −0,0001]: algo. En validación el jugada a jugada sí había ayudado en tiros a puerta (−0,0025
  [−0,0042; −0,0007]); en la prueba no se repitió.
- **Las dos variantes puntúan casi igual pero no dan los mismos números.** En la línea principal, la probabilidad de
  «caja» y la de «completo» difieren de media 2,6 puntos en tiros a puerta (hasta 13,9; en un tercio de los casos más
  de 3 puntos), 1,5 en puntos (hasta 8,4) y 1,2 en asistencias (hasta 6,7). La nube usará «caja».

## Calibración (prueba): lo que el modelo dice y lo que pasa

| Mercado | dice → pasa (número de filas) |
|---|---|
| Tiros a puerta | 17 % → 19 % (965); 25 % → 26 % (1.909); 35 % → 37 % (1.500); 45 % → 44 % (1.080); 55 % → 54 % (853); 65 % → 67 % (596); 74 % → 76 % (276) |
| Puntos | 17 % → 16 % (282); 25 % → 25 % (892); 35 % → 35 % (875); 45 % → 42 % (745); 54 % → 55 % (615); 64 % → 64 % (269); 73 % → 82 % (66) |
| Asistencias | 8 % → 12 % (33); 17 % → 16 % (568); 25 % → 23 % (1.170); 35 % → 31 % (841); 44 % → 46 % (427); 54 % → 59 % (121) |
| Bloqueos | 16 % → 16 % (799); 26 % → 23 % (1.083); 35 % → 35 % (1.752); 44 % → 42 % (1.274); 54 % → 50 % (523); 66 % → 59 % (512); 75 % → 73 % (590); 82 % → 87 % (53) |
| Golpes | 18 % → 18 % (805); 25 % → 23 % (1.610); 35 % → 33 % (1.466); 45 % → 42 % (1.086); 55 % → 54 % (1.074); 65 % → 60 % (1.142); 74 % → 71 % (798); 81 % → 80 % (164) |

La zona donde apuesta el usuario, cuando el modelo dice entre 55 % y 70 % (lo que dice menos lo que pasa, con su
intervalo del 90 %):

| Mercado | Validación | Prueba |
|---|---|---|
| Tiros a puerta | dice 61,9 %, pasa 61,0 %: +0,9 [−1,5; +3,4] (1.325 filas) | dice 61,8 %, pasa 63,6 %: −1,9 [−4,6; +0,9] (987) |
| Puntos | dice 61,0 %, pasa 59,6 %: +1,4 [−1,8; +4,7] (779) | dice 61,0 %, pasa 61,5 %: −0,5 [−4,4; +3,5] (524) |
| Asistencias | dice 58,8 %, pasa 55,4 %: +3,4 [−4,9; +11,6] (101) | dice 59,2 %, pasa 75,5 %: −16,3 [−25,9; −5,7] (49) |
| Bloqueos | dice 63,0 %, pasa 59,2 %: **+3,7 [+0,9; +6,5]** (861) | dice 63,3 %, pasa 57,1 %: **+6,2 [+3,1; +9,3]** (713) |
| Golpes | dice 62,7 %, pasa 63,8 %: −1,2 [−2,9; +0,5] (2.124) | dice 62,7 %, pasa 58,6 %: **+4,1 [+1,9; +6,4]** (1.663) |

- **Tiros a puerta y puntos cuadran** en los dos tramos.
- **Bloqueos promete de más, y ya se veía en validación** (3,7 puntos; en la tabla por tramos, 54 % → 50 % y
  65 % → 62 %). Se dejó pasar entonces y no se corrigió después de abrir la prueba, para no ajustar mirando el resultado.
- **Golpes promete de más en la prueba y en validación NO se veía** (allí salía bien, −1,2 [−2,9; +0,5]). La primera
  versión de este informe decía que sí se veía: era falso para golpes. La causa, según la revisión: la dispersión
  elegida en validación se queda corta para la prueba (el alfa que mejor ajusta en la prueba es mayor que el de
  validación: golpes de defensas 0,19 contra 0,11 y de delanteros 0,09 contra 0,07; bloqueos de delanteros 0,19 contra
  0,13 y de defensas 0,14 contra 0,10).
- Tal como está, una apuesta de bloqueos o de golpes mostrada al 65 % se cumpliría el 59–60 % de las veces. Por eso
  estos dos mercados no se muestran.
- Asistencias casi nunca pasa del 55 % (49 filas en la prueba) y ahí el modelo se quedó corto: pasó más de lo que
  decía. Con 49 filas no da para concluir. Lo mismo en puntos por encima del 70 %: 72 filas, dice 73,7 % y pasó
  83,3 % (en validación, 127 filas, 74,0 % → 74,0 %).

**Esta tabla es de la variante con jugada a jugada.** De la variante de solo Gold, que es la que usará la nube, la
calibración se miró en validación y cuadra: tiros a puerta 55 % → 54 % (1.076 filas), 65 % → 65 % (887), 74 % → 74 %
(374); puntos 55 % → 53 % (837), 64 % → 65 % (412), 73 % → 75 % (114); asistencias 54 % → 51 % (177). En la prueba no
se calculó: sería mirar de nuevo los resultados de la prueba, y eso quedó prohibido en esta ronda.

El intervalo de conteos del 90 % contiene el conteo real en el 96,7 % a 98,0 % de las unidades (cubre de más porque los
conteos son enteros). El intervalo de la media que da el motor es aproximado y no se pudo comprobar: la media
verdadera de un jugador no se observa.

## Lo medido para poder conectarlo (segunda ronda; nada de esto mira resultados de la prueba)

### La pretemporada se queda fuera sola

La revisión vio que, si a los módulos se les pasaba Gold tal cual, entraban 937 filas de pretemporada y el 1 de
noviembre 28 de los 32 equipos pasaban la regla de los 15 partidos, en vez de 9. Ahora `skater_table` y
`default_context` dejan fuera por sí mismos la pretemporada y las temporadas anteriores, con la misma regla que el
dossier de hoy (`in_model` = 1 y la temporada más reciente). Con los datos reales: Gold tal cual (1.224 filas de
equipo, 23.257 de jugador) da la misma tabla que la medición (21.023 filas, las 20 columnas iguales) y el mismo
entorno en 666 de 666 equipos-partido; el 1 de noviembre pasan la regla 9 de 32 equipos.

### La referencia de la liga, guardada en pequeño

El motor necesita saber cómo son las posiciones en toda la liga. Cargar las filas de todos los patinadores en cada
análisis pesa 16 veces más que cargar las de los dos equipos (18.394 filas contra 1.141 por partido; 2,6 MB contra
164 kB). Por eso eso mismo se calcula aparte y se guarda como un objeto de **3,6 kB** (`LeagueReference`; 0,1 s de
cálculo). Con él y las filas de los dos equipos:

- En los 18 días de prueba, 34.284 proyecciones (jugador × mercado): **diferencia máxima 0** frente al motor con la
  liga entera, pasando el objeto por JSON como se guardaría.
- Por el camino exacto de la app (Gold tal cual → filas de los dos equipos → tabla → motor con la referencia →
  entorno): 4.116 de 4.186 proyecciones de tiros a puerta iguales a las medidas. Las 70 restantes (12 jugadores) son
  todas de **jugadores que cambiaron de equipo esta temporada** (20 de 833 patinadores): sus partidos con el equipo
  anterior no se cargan. De esas 70, 41 se quedan sin probabilidad (menos de 15 partidos con el equipo nuevo, igual
  que le pasa al modelo de hoy); en las demás, la probabilidad de la línea principal cambia 2,8 puntos de media
  (máximo 10,9). Tocan a 57 de las 3.924 unidades con línea principal (1,5 %). En puntos son 66 unidades (1,5 puntos de
  media, máximo 6,9) y en asistencias 40 (1,3; máximo 5,5). En validación, quitando las 50 unidades que se quedan sin
  probabilidad, el error es el mismo hasta el cuarto decimal (y sigue mejorando al de hoy: tiros a puerta −0,0025
  [−0,0046; −0,0005], puntos −0,0084 [−0,0119; −0,0049], asistencias −0,0067 [−0,0105; −0,0030]).
- Pedir las filas por jugador en vez de por equipo **no lo arregla**: los ceros que la API calla solo se deducen si
  están las filas de todo su equipo en ese partido (salen 7.965 valores nulos en vez de 267).
- Los patinadores que devuelve la llamada única del motor (`game_projections`) son exactamente los que lista el
  dossier de hoy: 13.868 en los 333 partidos, ninguno de más ni de menos.

### Cuánto envejece la referencia

Cuánto cambia la probabilidad de la línea principal si la referencia guardada tiene N días (las filas de los dos
equipos al día). 18 días de prueba, solo Gold, sin mirar resultados. En puntos de probabilidad:

| Mercado | Unidades | 1 día: medio / máximo | 3 días | 7 días | 14 días |
|---|---|---|---|---|---|
| Tiros a puerta | 3.924 | 0,05 / 0,50 | 0,10 / 0,69 | 0,16 / 0,94 | 0,29 / 1,97 |
| Puntos, 1 o más | 3.765 | 0,07 / 0,46 | 0,12 / 0,78 | 0,19 / 1,15 | 0,31 / 2,33 |
| Asistencias, 1 o más | 3.176 | 0,06 / 0,50 | 0,12 / 1,02 | 0,21 / 1,66 | 0,36 / 3,27 |

Unidades que se mueven más de 1 punto. Con 1 y con 3 días: ninguna, salvo una de asistencias a los 3 días. Con 7
días: ninguna de tiros a puerta, una de puntos y el 0,5 % de las de asistencias. Con 14 días: el 2,2 %, el 1,8 % y el
5,3 %. Con la referencia del mismo día el cambio es 0.

Para comparar: sin referencia ninguna (el apartado siguiente) la probabilidad se mueve de 2,7 a 3,6 puntos de media.
Una referencia vieja es mucho mejor que no tener referencia.

Lo que cuesta refrescarla desde la base externa: una lectura de las filas de jugadores de toda la liga, hoy 1,9 MB con
las 15 columnas que hacen falta (unos 3 kB por partido guardado; con esas columnas sale la misma referencia que con
todas). Calcularla tarda 0,1 s y guardarla son 3,6 kB.

### Si la referencia falta

El motor no falla: usa el modelo sencillo y cada proyección lo dice («modelo simple porque falta la referencia de la
liga y la tabla solo trae 2 equipos…»). Con dos equipos solos ya no se intenta medir «la liga» (antes, en 14 de 333
partidos los delanteros de dos equipos bastaban para pasar el mínimo de 30 jugadores). Qué supone:

- La probabilidad de la línea principal se aparta de la medida 2,7 puntos de media en tiros a puerta (máximo 15,0),
  3,6 en puntos (19,0) y 3,4 en asistencias (16,9).
- En validación ese modelo de reserva queda como el de hoy o un poco mejor: tiros a puerta −0,0014 [−0,0030; +0,0001],
  puntos −0,0024 [−0,0042; −0,0005], asistencias −0,0006 [−0,0024; +0,0012]. Pero pierde la mejora: contra el
  conjunto de solo Gold, puntos +0,0062 [+0,0033; +0,0091] y asistencias +0,0062 [+0,0030; +0,0092] (tiros a puerta
  +0,0011 [−0,0006; +0,0029]).

### A quién le daría probabilidad el motor y hoy no

El dossier de hoy cuenta los partidos del jugador DESDE su última vuelta (el equipo jugó 3 o más partidos sin él) o
desde un «cambio de rol», y con menos de 15 no publica probabilidad. El motor cuenta todos sus partidos de la
temporada (hasta 40), así que a esos jugadores sí se la daría.

Cuántos son, sin mirar resultados: en los 18 días de prueba, 792 de 4.186 unidades de tiros a puerta (18,9 %; 200 de
586 jugadores). En validación, 487 de 5.461 (8,9 %): al principio de la temporada casi nadie había faltado todavía.
De cada 100 de esas unidades de prueba:

- 77 volvían de una ausencia (mediana: 8 partidos desde la vuelta, 22 con el equipo en la temporada);
- 11 tenían la marca de «cambio de rol» (en NHL se dispara con quién sale en la alineación inicial; la cuenta vuelve
  a empezar en 5 partidos);
- 7 tenían un dato vacío en uno de sus últimos 15 partidos (un cero que la API calló y no se pudo deducir);
- 5 llevaban menos de 15 partidos con su equipo de ahora (en la app tampoco tendrían probabilidad con el motor: es el
  caso de los que cambiaron de equipo, más arriba).

Solo en validación, en esas unidades (variante de solo Gold, líneas cercanas):

| Mercado | Filas | Motor contra hoy | Motor contra lo sencillo | Lo que dice menos lo que pasa |
|---|---|---|---|---|
| Tiros a puerta | 794 | −0,0029 [−0,0112; +0,0052] | +0,0007 [−0,0053; +0,0067] | −3,2 puntos [−6,6; +0,1] |
| Puntos | 383 | −0,0076 [−0,0222; +0,0072] | −0,0049 [−0,0173; +0,0080] | −3,3 puntos [−7,0; +0,5] |
| Asistencias | 312 | +0,0050 [−0,0102; +0,0212] | −0,0025 [−0,0145; +0,0111] | −1,5 puntos [−5,4; +2,4] |

Con tan pocas filas no se distingue de cero: ahí la mejora **no está demostrada**, y tampoco se ve que prometa de más.
En las unidades que hoy sí se publican la mejora se mantiene (validación: tiros a puerta −0,0026 [−0,0047; −0,0004],
puntos −0,0087 [−0,0122; −0,0050], asistencias −0,0078 [−0,0117; −0,0039]; prueba, con el jugada a jugada, en «Otros
cortes»). Al conectar había dos caminos: mantener además la regla de hoy (se publica a los mismos jugadores que hoy,
con mejor número) o aceptar la del motor (casi una quinta parte más de jugadores-partido con probabilidad, sin mejora
demostrada en ellos). **El coordinador decidió mantener la regla de hoy.** La otra queda como opción abierta para el
usuario.

## Conectado al dossier (tercera ronda)

Hecho en la rama `nhl-jugadores-conexion`, sin publicar. El motor entra por el puente común de jugadores de NBA y NHL
(`sports/player_bridge.py`, del autor del motor de NBA). NHL solo declara cuatro líneas en `config/sports/nhl.toml`;
quitándolas, el dossier vuelve a ser el de antes.

### Qué cambia en el archivo de un partido de NHL

- **«Líneas de jugador de hoy»** (tiros a puerta y puntos, los mercados que la casa ofrece): la probabilidad, su
  intervalo, la proyección y la muestra (n) pasan a ser las del motor, y hay una columna nueva, «Modelo usado». Las
  filas, la línea, la cuota, la probabilidad de la casa y los aciertos contra la línea no cambian.
- **Quién lleva probabilidad no cambia.** Si hoy la fila dice «muestra menor de 15 partidos», lo sigue diciendo; ahí
  solo cambia la proyección.
- **Tabla de jugadores**: tiros a puerta, puntos y asistencias salen del motor; goles sigue con el modelo simple. Lo
  dicen la columna «Modelo usado» y un párrafo nuevo. Un jugador nunca enseña dos números distintos de lo mismo:
  donde hay línea, la tabla lleva la proyección de esa línea. Promedios, minutos esperados y marcas no cambian. Los
  porteros siguen con el modelo simple.
- **Asistencias**: solo la proyección de la tabla. No hay fila con probabilidad porque la casa no ha ofrecido ese
  mercado en nada de lo guardado, y no se añadió ninguna etiqueta de Kambi que no se haya visto.
- **Cabecera**: «Versión del modelo: nhl-simple-v4; jugadores: nhl-patinadores-v1/conjunto-caja.» La versión del
  deporte no cambia: los mercados del partido se calculan igual.
- **Columna «Cálculo» de las secciones 5 y 6** (la app la trae desde el 23 de diciembre, con la fase 1 de la sección
  10): las filas que hizo el motor dicen «jugador (motor)» y la leyenda nombra el modelo
  (`nhl-patinadores-v1/conjunto-caja`), qué calcula y por qué se usó. Las que se quedan con el modelo simple dicen
  «jugador (respaldo)» con el motivo de la fila. El texto lo arma el puente común; el motor solo deja en sus filas una
  frase por modelo, igual para todos los jugadores.
- **«De dónde sale cada dato»**: una fila nueva con la referencia de la liga, hasta qué día llega y cuántos días
  tiene. Con más de 7 días hay además un aviso en «Alertas», y se sigue usando. Si falta, el motor usa su modelo
  simple y lo dicen la fila, un aviso y cada línea.
- **Bloqueos, golpes y «anotará»** no aparecen.
- **En pantalla**, la página de NHL no enseña números de jugadores: salen solo en el dossier, de una sola llamada. Una
  prueba lo vigila.

### Tres partidos guardados, antes y después

Se rehízo el dossier de tres partidos con lo guardado antes de su día (Gold, la última captura de cuotas y la
referencia de la liga de ese día), con el motor y sin él. No se miró ningún resultado.

| Partido | Líneas (aparecen / desaparecen) | Con probabilidad (la pierden / la ganan) | Probabilidades que cambian | Cambio medio / mediana / máximo | Ancho medio del intervalo del 90 % | Muestra, mediana |
|---|---|---|---|---|---|---|
| Philadelphia–Detroit, 19 dic | 48 → 48 (0 / 0) | 42 → 42 (0 / 0) | 41 de 42 | 4,0 / 3,6 / 14,4 puntos | 34,7 → 16,7 puntos | 15 → 34 |
| New Jersey–Boston, 19 dic | 40 → 40 (0 / 0) | 30 → 30 (0 / 0) | 30 de 30 | 4,9 / 4,4 / 10,9 puntos | 33,5 → 15,0 puntos | 15 → 34 |
| Colorado–Seattle, 21 dic (sin cuotas guardadas) | 0 → 0 | — | — | — | — | — |

- Los cambios más grandes, los tres en puntos (más de 0,5): Trevor Zegras 29,3 % → 43,7 % y Alex DeBrincat 46,1 % →
  60,5 % en Philadelphia–Detroit; Nico Hischier 68,6 % → 57,7 % en New Jersey–Boston. 27 de las 72 filas con
  probabilidad cambian más de 5 puntos.
- Todas las filas conservan su cuota: 48 de 48 y 40 de 40. De las 90 líneas de jugador de las dos capturas, 88 llegan
  al dossier; las 2 que faltan son de un mismo jugador («John-Jason Peterka» en la casa, «JJ Peterka» en los datos),
  igual antes que después: es el cruce de nombres, no el motor.
- Ninguna probabilidad queda fuera de 5–95 %, ni antes ni después.
- Tabla de jugadores: los mismos jugadores en el mismo orden (44, 48 y 48). El motor proyecta a 40, 45 y 43; los
  demás (4, 3 y 5) son porteros. Goles no cambia en ninguno. Tiros a puerta, puntos y asistencias cambian en casi
  todos, poco: de 0,05 a 0,16 de media y 0,39 como máximo. Ninguna línea tiene una proyección distinta de la de la
  tabla.
- El archivo crece de 1,7 a 2,6 kB (el mayor queda en 43,6 kB; el límite es 60 kB y no se recorta).
- Hacer un dossier tarda lo mismo: 7,2 s antes y 6,4 s después; 7,1 y 7,4; 3,2 y 3,3 (mediana de 5, con el PC
  ocupado). Lo que añade el motor, medido aparte, es de 0,2 a 0,4 s por dossier.
- Esas cifras son de la rama sobre el `main` de la mañana (ce890dd). Después `main` recibió la fase 1 de la sección 10
  (ffba6a1) y la rama se puso encima. Philadelphia–Detroit se rehízo sobre esa base: las mismas líneas y las mismas
  probabilidades, intervalos y muestras de la tabla. Lo que cambia es del archivo nuevo, no del motor: pesa 47,6 kB
  sin el motor y 50,5 kB con él (límite 60 kB) y tardó más en hacerse (18 s sin el motor y 20 s con él, una sola vuelta
  con el PC ocupado y otras pruebas corriendo a la vez; no se midió cuánto de eso es del archivo nuevo). Los otros dos
  partidos no se rehicieron sobre la base nueva.

**Las candidatas que se enseñan pueden cambiar, también las de mercados del partido.** No aparece ni desaparece
ninguna línea. Pero el dossier enseña como mucho 3 CANDIDATA por tramo de cuota y 2 por mercado, y las elige
ordenando juntas las de jugadores y las del partido. Al cambiar las probabilidades de los jugadores cambia ese orden.
En estos tres archivos no se ve, porque salen «sin selecciones» antes y después: al rehacerlos no había portero
confirmado. Quitando ese bloqueo:

- Philadelphia–Detroit: filas de jugador con etiqueta, 26 → 27. Se enseñan 2 antes y 2 después, pero otras: salen los
  tiros a puerta de Justin Faulk y Moritz Seider, entran los puntos de Andrew Copp y Lucas Raymond. Las 3 del
  partido son las mismas.
- New Jersey–Boston: de jugador se enseñan 3 → 2; del partido, 2 → 4. Entran «1X2 New Jersey (60 minutos)» y «Total
  más de 6,5 (con prórroga)», cuyas probabilidades no cambiaron: quedaron sitios libres en su tramo de cuota.

**Distancia a la casa.** En las 72 filas con probabilidad y cuota de los dos partidos, la diferencia media entre el
modelo y la casa baja de 5,2 a 3,4 puntos (más cerca en 48 de 72). No dice quién acierta más: solo que el motor
discrepa menos de la casa que el modelo simple.

### La referencia de la liga, guardada

- Tabla propia y pequeña en la base externa (`sport_league_reference`): una fila por deporte y modelo, con la
  referencia (3,6 kB) y la lista de quién jugó con más de un equipo. Tipos de columna declarados.
- La refresca el trabajo diario después de actualizar NHL, y solo si hay un partido más nuevo que los que ya incluye.
  Si falla, la anterior se sigue usando y el trabajo lo dice, sin la dirección de la base.
- A mano, desde el PC, después de un backfill: `python -m tools.nhl_league_reference`. Con `--dry-run` calcula y no
  escribe; con `--show` enseña lo guardado. Nunca imprime la dirección de la base.
- Nunca se calcula dentro de un análisis.

### El registro de las líneas de jugador

- Cada exportación guarda sus líneas de jugador con probabilidad en una tabla propia (`nhl_player_prediction_log`; el
  mismo módulo sirve para NBA), cada fila con el nombre del modelo que la hizo. En los dos partidos con cuotas serían
  42 y 30 filas.
- El registro de los mercados del partido, su versión (`nhl-simple-v4`) y su cuenta de 200 partidos no cambian en
  nada. Una prueba compara ese registro con y sin filas de jugador de dos modelos en el mismo partido: idéntico.
- El resultado se calcula al leer, con los datos guardados y las reglas del dossier. Si el jugador no jugó, falta el
  dato o el valor es igual a la línea, no hay resultado.
- **Todavía no alimenta** el peso por familia ni la cuenta de familias de la regla de valor: ahí no se cuenta nada
  nuevo. Conectarlo es una línea, cuando se decida.

### Qué mercados de jugador ha ofrecido la casa en lo guardado

5.158 filas de cuotas de 2 partidos (11 capturas del 18 y 19 de diciembre). Mercados de jugador vistos: tiros a
puerta (más y menos de 1,5, 2,5 y 3,5; 40 jugadores), puntos «al menos 1» (53 jugadores) y «anotará» (73 jugadores;
oculto en la app). Asistencias, bloqueos y golpes: ninguna vez.

## Lo que se probó y no entró (todo en validación)

| Idea | Resultado | Decisión |
|---|---|---|
| Igualdad y superioridad por separado (sección 6 de la especificación) | La caja no trae minutos en superioridad por jugador. Reconstruyendo los tiros en superioridad con el jugada a jugada: −0,0008 como mucho, sin significación, y ni dando el número REAL de superioridades del partido mejora | No entra como proyección aparte. Los intentos en superioridad sí entran como una estadística más del conjunto (variante con jugada a jugada) |
| Regresión jerárquica con el motor de conteos compartido (`fit_counts`): efecto de jugador y de rival, minutos como exposición | Tiros a puerta −0,0005 y bloqueos −0,0003 contra la contracción simple, sin significación (8 variantes) | No entra: empata con lo simple y pierde contra el conjunto |
| Tiros del equipo esperados con regresión de ataque, defensa y sede | Predice algo mejor el total del equipo (correlación 0,32 contra 0,26 de su media), pero en el jugador nada: +0,0001 a +0,0009 | No entra |
| Probabilidad de ganar de la casa (bwin, 610 partidos) como parte del entorno | Tiros a puerta +0,0003; puntos −0,0021 [−0,0046; +0,0005] | No entra |
| Línea de total de goles de la casa (bwin) | Solo hay 109 partidos y todos son del tramo de prueba: no se puede elegir sin mirar la prueba | No se usó |
| Rival en tiros a puerta (lo que concede) y sede | −0,0008 [−0,0018; +0,0002] | No entra |
| Tasa con más peso a lo reciente | Vida media 5 partidos empeora; 25, 40 y «todo» empatan | Sin peso por recencia en la tasa |
| 12 maneras de estimar los minutos (mezclas, descanso, repartir los minutos del equipo) | Todas empatan en probabilidad; repartir los minutos del equipo empeora (+0,0005) | La más simple |
| Posición fina (centro, ala, defensa) o por nivel de minutos | Sin diferencia | No entra |
| Intentos de tiro × parte que va a puerta (solo tiros a puerta) | −0,0032 [−0,0050; −0,0013] contra la simple: parecido al conjunto | Queda dentro del conjunto, que sirve a todos los mercados |
| Formas del conjunto: 3 juegos de estadísticas × con y sin minutos × 3 resúmenes | Diferencias de 0,0001 a 0,0007 entre las buenas | Una sola para todos los mercados |

En total se compararon unas 1.080 combinaciones de variante y mercado, todas en validación. La prueba se abrió una
vez, con el modelo ya fijado en el repositorio (commit `51ecb17`), y se informan los cinco modelos de las tablas. En
la segunda ronda no se cambió ningún número elegido en validación ni se puntuó nada nuevo contra la prueba: lo
añadido son otros cortes de las mismas predicciones (los de la revisión), cuentas que no miran resultados y cuentas
de validación.

## Cuánto podría aportar un buen motor de equipos (techo, no modelo)

En validación, dándole al modelo lo que pasó de verdad en el partido: el total real de tiros a puerta del equipo,
−0,021 [−0,024; −0,017]; los minutos reales del jugador, −0,010; el total real de bloqueos del equipo, −0,031; los
goles reales del equipo en puntos, −0,062. Casi todo el error que queda es lo que pasa en el partido, no el jugador.
El motor de equipos se conecta por `GameContext` (lo esperado hoy / lo habitual del equipo).

## Las únicas cuotas de jugadores guardadas (2 partidos del 19 de diciembre): anécdota

| Mercado | Líneas | Pasó | Casa sin margen (log loss) | Hoy | Nuevo | Distancia media a la casa: hoy → nuevo |
|---|---|---|---|---|---|---|
| Tiros a puerta | 35 | 51 % | 0,6815 | 0,6845 | 0,6587 | 4,6 → 3,5 puntos |
| Puntos, 1 o más | 45 | 38 % | 0,6152 | 0,6315 | 0,6436 | 5,4 → 3,6 puntos |

Con 2 partidos esto no demuestra nada, ni a favor ni en contra. Lo único que se ve es que el modelo nuevo queda más
cerca de la probabilidad de la casa que el de hoy.

## Lo que no está demostrado, y límites

- Nada sobre ganarle a la casa.
- Bloqueos y golpes: sin modelo de hoy con que comparar, y prometen de más entre 55 % y 70 %. No se muestran.
- La variante de solo Gold, que es la que se usará: el error en la prueba está medido (tablas de arriba); su
  calibración solo se miró en validación.
- Asistencias: la casa no las ofrece en lo guardado. Si las ofrece y con qué etiqueta solo se sabrá con una respuesta
  real de Kambi un día de partido.
- Una sola temporada, de octubre a diciembre. No se sabe cómo se porta al empezar una temporada (los primeros 15
  partidos de cada equipo quedan fuera; con la temporada nueva nadie tendrá probabilidad hasta los 15).
- Jugadores que cambian de equipo: con las filas de los dos equipos solo cuentan sus partidos con el equipo de ahora.
- Jugadores que vuelven de una ausencia o cambian de rol: siguen sin probabilidad, como hoy. El motor se la daría, y
  ahí la mejora no está demostrada (pocas filas).
- La conexión no se ha visto en un día de partido: la casa solo ofrece mercados de jugador de NHL cerca del partido y
  no hay partidos hasta el 26 de diciembre. Lo comprobado son tres dossiers rehechos con lo guardado y pruebas con una
  liga inventada. Tampoco se ha ensayado contra la base externa real (solo contra una de prueba).
- Qué candidatas se enseñan puede cambiar, también las de mercados del partido (más arriba). No se midió si eso es
  mejor o peor.
- El intervalo del 90 % que acompaña a cada probabilidad es aproximado (la probabilidad con la media en cada extremo
  de su propio intervalo) y su cobertura no se midió: lo medido es la calibración de la probabilidad. Con el motor
  sale la mitad de ancho que el de hoy (de 34 a 16 puntos en los dos partidos con cuotas).
- La muestra que se enseña (n) pasa de 15 como mucho a los partidos que usa el motor (hasta 40). El control que quita
  las probabilidades fuera de 5–95 % con menos de 30 partidos dejará pasar las que lleguen a 30. En los partidos
  guardados no hubo ninguna.
- El registro de líneas de jugador no alimenta todavía el peso por familia, y su resultado solo se calcula al leerlo.
  Es común a NBA y NHL: cuando se publique, las exportaciones de NBA también guardarán sus líneas de jugador.
- En un parón de la liga de más de 7 días el dossier dirá que la referencia tiene N días aunque no haya nada más
  nuevo. Los primeros días de una temporada, hasta que jueguen 16 equipos, la referencia no se guarda y el trabajo
  diario lo marca como fallo.
- Un traspaso posterior al último refresco de la referencia no se avisa en la fila (ese jugador tiene entonces menos
  de 15 partidos con su equipo y no lleva probabilidad).
- La ventana de 40 partidos no se pudo medir: nadie tiene más de 36 partidos guardados.
- Las líneas «cercanas al nivel del jugador» son una regla propia; las de la casa solo están para 2 partidos.
- Bajas y lesiones: la tabla guardada se descargó después de los partidos, así que no se puede comprobar qué se sabía
  antes. No se usan.
- Error encontrado en datos que ya existían, sin tocar: `attempts` de Gold `team_game` cuenta dos veces los tiros
  bloqueados (media 70,3 contra 56,6 reales). Este motor no usa esa columna.
- Otro, visto al probar el registro, también sin tocar: `core/settle.py: closing_us` arma la clave de cierre de los
  mercados de equipo con «.nan» al final cuando la captura trae mercados de jugador (el participante vacío se lee
  como NaN). Hoy nada lee esas claves en NBA ni en NHL, y esa función no tiene pruebas.

## Cómo repetirlo

```
python tools/nhl_skater_check.py --data <carpeta de datos> --fold validacion prueba todo --dispersion --staleness 1 3 7 14 --jobs 2 --out predicciones.csv
```

Lee `<carpeta>/nhl/gold.db` y `silver.db` en solo lectura y no llama a ninguna API. Sin `--staleness` tardó 4 min 29 s
la primera vez con 2 procesos (lo lento es llamar al dossier de hoy para cada partido) y 46 s con todo guardado en
`--cache`. Con el modelo de hoy ya guardado, recalcular el motor entero y la tabla de antigüedad con cuatro edades
tardó 1 min 43 s. Antes de medir comprueba que la probabilidad «de hoy» es la que publica `player_props`. La tabla de
predicciones trae, por jugador, partido, mercado y línea: la media y la probabilidad de hoy y del modelo nuevo, y lo
que pasó. `--staleness` imprime la tabla de antigüedad de la referencia y no usa resultados. Las pruebas (56):
`python -m pytest tests/test_nhl_skater_features.py tests/test_nhl_skater_engine.py tests/test_nhl_skater_check.py`.

La conexión (tercera ronda):

```
python -m pytest tests/test_nhl_skater_bridge.py tests/test_nhl_skater_dossier.py tests/test_nhl_league_store.py tests/test_player_log.py tests/test_player_bridge.py
python -m tools.nhl_league_reference --dry-run     # calcula la referencia y enseña qué guardaría, sin escribir
python -m tools.nhl_league_reference               # la guarda
python -m tools.nhl_league_reference --show        # enseña lo guardado
```

Son 166 pruebas (29, 20, 17, 28 y 72). El antes y después de los tres partidos se hizo con un guion de trabajo que no
está en el repositorio: llama a `build_dossier` con Gold cortado antes del día del partido, la última captura
guardada y la referencia de ese día, una vez con las cuatro claves de `nhl.toml` y otra sin ellas.

## Añadido del 2026-12-28: asistencias con cuota

Los días de partido Rushbet sí vende «Player to record at least 1 assists - Including Overtime», con «sí» y «no» (12, 12 y 13
jugadores en los tres partidos mirados ese día). Desde hoy la app lo lee, le pone la probabilidad del motor ya medida
arriba (−0,0086 [−0,0131; −0,0043] en la prueba contra la fórmula simple), lo registra y lo liquida. El modelo no cambió.

Con esas cuotas y los datos guardados hasta el 23 de diciembre: los 37 jugadores se reconocen por su nombre, 30 llevan
probabilidad y el modelo queda a 3,8–4,0 puntos de la casa sin margen (dice 36–38 %; la casa, 39–42 %). No dice nada
sobre ganarle a la casa: todavía no hay resultados con cuota.

En esos tres partidos la casa no vendía atajadas, bloqueos ni golpes, así que siguen sin conectarse. Sí vendía tiros a
puerta por equipo y del partido (una línea cada uno); su porcentaje sigue oculto por lo que se midió en diciembre
(`2026-12-23-nhl-equipos-medicion.md`).

### El lado «no» de las asistencias

La casa vende también el «no», y desde este cambio es una selección más (`both_sides` en `config/sports/nhl.toml`): la misma
probabilidad al revés, con la cuota propia de ese lado. Los demás mercados de jugador siguen solo con «más de».

Medido con las predicciones guardadas del motor, línea 0,5; «promete de más» en puntos, intervalo del 90 % por partidos:

| El motor da al «no» | Ventana | Filas | Dice | Pasa | Promete de más |
|---|---|---|---|---|---|
| 62 % a 77 % | validación | 2.096 | 70,4 | 70,8 | −0,4 [−2,4; +1,4] |
| 62 % a 77 % | prueba | 1.559 | 70,3 | 72,2 | −1,9 [−4,1; +0,3] |
| 70 % a 85 % | validación | 2.707 | 77,8 | 78,8 | −1,0 [−2,5; +0,6] |
| 70 % a 85 % | prueba | 2.099 | 78,0 | 79,1 | −1,1 [−2,8; +0,5] |

El margen de la casa en estas líneas fue de 7,9 % a 8,7 % en los tres partidos del 28 de diciembre, junto al tope de costo de
CANDIDATA (8 %). De 30 «no» con probabilidad, 4 pasarían los demás filtros con los porteros confirmados, con valor esperado de
−7,5 % a −8,4 %. Es una medida de calibración, no de ganancia contra la casa.
