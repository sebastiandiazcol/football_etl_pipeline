# NBA: escaleras de jugador («N o más») — cuánto cobra la casa y qué imprimiría la app

Rama `nba-escaleras` (sobre lo publicado el 23/12/2026, `480b2b1`). Diseño y receta de cableado:
`docs/superpowers/specs/2026-12-23-nba-escaleras-design.md`.

Datos: tres respuestas de Kambi guardadas el 23/12/2026 hacia las 16:36 UTC (hora de los archivos), unas siete horas y
media antes del inicio:
Atlanta Hawks - Detroit Pistons (Rushbet y BetPlay) y Washington Wizards - Cleveland Cavaliers (Rushbet). Son **dos
partidos y 21 jugadores**. Entre corchetes va el intervalo del 90 % remuestreando jugadores enteros (4000 veces): dice
cuánto cambiaría el número con otros jugadores, no con otra noche.

**Ningún escalón se ha liquidado.** Aquí se mide cuánto cobra la casa en estas ofertas y qué imprimiría la app. No se mide
si un modelo acierta más que la casa, y nada de esto dice qué apostar.

«Costo» es el de la app: 1 − probabilidad de mercado × cuota. Es lo que se pierde de media si la casa tiene razón.

## En corto

- **En la línea normal el escalón cuesta lo mismo que la línea de dos lados: 6,9 %** (el más barato 6,5 %, el más caro
  7,3 %). No supone nada: 76 escalones son la misma apuesta que un «más de» de dos lados; 70 llevan el mismo precio, 6 un
  paso menos, ninguno más.
- **Lejos de la línea normal el costo no es parejo: sube con la cuota.** En los escalones de 1,30 a 1,60 cuesta **4,8 %
  [4,6 - 5,0]**; en los de 2,36 a 3,50, 12,0 % [11,5 - 12,4]; por encima de 3,50, 22,2 % [20,8 - 23,5]. Con margen
  parejo serían 6,8 % en todos; con el 10 % que la app supone en fútbol para un solo lado, 9,1 %.
  **Cómo leer ese 4,8 % (revisión independiente, que rehízo el ajuste: nivel 7,45 %, reparto +1,4):** es **alrededor
  de 5 %, estimado con los dos partidos del 23/12** en una sola consulta siete horas antes del inicio, ajustado en
  rebotes, asistencias y triples y supuesto para puntos y sumas; **el intervalo no mide esa duda**, porque 71 de los 76
  escalones que no suponen nada están entre 1,61 y 2,35 y solo 4 entre 1,30 y 1,60, así que el reparto por rangos sale de
  la forma elegida, y formas igual de buenas dan de 4,6 % a 5,1 %. Para ese mismo precio el dossier imprime hoy 6,7 % en
  una línea de dos lados (Okongwu y George, triples más de 1,5): los dos números no se pueden mostrar uno al lado del
  otro tal como están.
- **Dos caminos independientes dan lo mismo.** Ajustando la forma con los precios: 4,8 % en 1,30-1,60. Tomando la anchura
  de los partidos reales, sin ajustar el margen: 4,9 % [4,4 - 5,2].
- **Con el código de hoy no saldría ningún escalón.** Un solo lado no tiene probabilidad de mercado, y sin ella no hay
  fila. Con el margen supuesto de fútbol, los 522 escalones con modelo fallan dos filtros a la vez.
- **Con el margen medido y sin la marca de «supuesto» sí saldrían:** 49 y 74 escalones pasarían todos los filtros de
  CANDIDATA en los dos partidos (11 y 15 de ellos son la misma apuesta que una línea normal que ya se lee hoy); los
  límites de hoy dejarían ver 3 y 4, casi todos entre 1,30 y 1,60. Es una decisión del usuario; no se cambió nada.
- **El modelo pasaría de comparar 60 y 48 mercados por partido a 269 y 309 apuestas distintas.** Las filas que salen
  arriba son aquellas en que el modelo de hoy más se separa de la casa, y ese modelo no se ha medido en escalones.

## 1. Lo que se leyó

| Respuesta | Ofertas | Filas que ya se leían | Escalones | Guardados | Sin modelo (no se guardan) |
|---|---|---|---|---|---|
| Atlanta - Detroit, Rushbet | 631 | 396 | 384 | 326 | 58: robos 25, robos + tapones 22, tapones 11 |
| Atlanta - Detroit, BetPlay | 652 | 424 | 384 | 326 | 58: los mismos |
| Washington - Cleveland, Rushbet | 706 | 415 | 448 | 372 | 76: robos 24, robos + tapones 33, tapones 19 |

Guardados por estadística (primer partido / segundo): puntos 82 / 97, rebotes 64 / 76, asistencias 46 / 48, triples
31 / 33, puntos + rebotes + asistencias 31 / 32, puntos + rebotes 27 / 34, puntos + asistencias 27 / 32, rebotes +
asistencias 18 / 20. Escalones de 10 y 11 jugadores.

Una consulta completa guarda 1 146 filas en vez de 820 con dos casas y 787 en vez de 415 con una. Con dos casas serían
1 472, pero desde la ronda 2 el escalón que las dos traen al mismo precio (326 de 326) se guarda una sola vez, con la
primera casa de la configuración. Ninguna combinación de casa, mercado, línea y jugador se repite. Lo que hoy lee el dossier no cambia: el resumen y `datos_completos.json`
salen idénticos con y sin escaleras (probado en `tests/test_sports_ladders.py`).

Dónde caen los 698 escalones distintos: 126 por debajo de 1,30; **114 entre 1,30 y 1,60**; 13 entre 1,61 y 1,64; 141
entre 1,65 y 2,35; 123 entre 2,36 y 3,50; 181 por encima. De los 156 «más de» de las líneas normales de jugador, solo 4
están entre 1,30 y 1,60.

Rushbet y BetPlay: los 326 escalones que venden las dos llevan el mismo precio. Es una sola medida, no dos.

## 2. Cuánto cobra la casa

### 2.1 Sin suponer nada

De los 1 024 escalones guardados, 938 tienen la línea normal de dos lados del mismo jugador (612 distintos, en 125
escaleras). El nivel del margen de esas líneas normales es 7,3 % (125 líneas, desviación 0,2): cada lado cuesta 6,8 %.

76 escalones caen justo en la línea normal («9+ rebotes» y «más de 8,5 rebotes»). 70 tienen el mismo precio que el «más
de», 6 un paso de precio menos y ninguno más. Su costo con la probabilidad sin margen de la línea normal: **6,9 %** de
media (el más barato 6,5 %, el más caro 7,3 %).

### 2.2 Lejos de la línea normal

A cada escalera se le ajusta una distribución que pasa por su línea normal, junto con el margen: su nivel y su reparto
(0 = parejo en todas las cuotas; 1 = el mismo corte en cada precio, más caro cuanto más larga la cuota). El reparto se
mide en rebotes, asistencias y triples, que se cuentan de a uno: 298 escalones, 57 escaleras, 21 jugadores.

- **Reparto +1,3 [+1,2, +1,4].** El más bajo que salió en un remuestreo: +1,1. Nivel 7,45 % [7,35 - 7,50].
- Error del ajuste: **0,49 pasos de precio** (0,29 es lo que deja el redondeo solo). Con margen parejo: 0,80. Con el
  mismo corte en cada precio: 0,52.

Costo según la cuota:

| Cuota | Parejo | Corte fijo | Medido |
|---|---|---|---|
| 1,15 | 6,8 % | 4,2 % | 3,4 % [3,1 - 3,7] |
| 1,30 | 6,8 % | 4,8 % | 4,2 % [3,9 - 4,4] |
| 1,45 | 6,8 % | 5,3 % | 4,9 % [4,7 - 5,1] |
| 1,60 | 6,8 % | 5,9 % | 5,6 % [5,5 - 5,7] |
| 1,87 | 6,8 % | 6,8 % | 7,0 % [6,9 - 7,0] |
| 2,35 | 6,8 % | 8,6 % | 9,4 % [9,1 - 9,6] |
| 3,50 | 6,8 % | 12,8 % | 15,1 % [14,3 - 15,7] |
| 6,00 | 6,8 % | 22,0 % | 27,4 % [25,5 - 29,2] |

El filtro de costo de la app es 8 %: con la lectura medida lo pasan los escalones hasta cuota 2,07.

En los 612 escalones leídos, por rango. La última columna es cuánto se equivoca de media el ajuste en ese rango, en
pasos de precio (solo rebotes, asistencias y triples): con margen parejo se equivoca siempre hacia el mismo lado en cada
rango; con el medido, no.

| Rango de cuota | Escalones | Parejo | Corte fijo | Medido | Desajuste parejo / medido |
|---|---|---|---|---|---|
| menos de 1,30 | 110 | 6,8 % | 4,3 % | 3,5 % [3,2 - 3,8] | −0,73 / +0,05 |
| 1,30 a 1,60 | 102 | 6,8 % | 5,2 % | **4,8 % [4,6 - 5,0]** | +0,59 / +0,03 |
| 1,61 a 2,35 | 131 | 6,8 % | 7,1 % | 7,3 % [7,2 - 7,4] | +0,18 / −0,04 |
| 2,36 a 3,50 | 105 | 6,8 % | 10,5 % | 12,0 % [11,5 - 12,4] | −0,58 / −0,14 |
| más de 3,50 | 164 | 6,8 % | 18,1 % | 22,2 % [20,8 - 23,5] | +0,13 / +0,04 |

### 2.3 Por estadística y por casa

| Estadística | Escalones | Escaleras | Nivel | Reparto | Escala | Error (pasos) |
|---|---|---|---|---|---|---|
| Asistencias | 94 | 19 | 7,32 % | +1,3 [+1,1, +1,4] | 1 | 0,50 |
| Rebotes | 140 | 21 | 7,37 % | +1,3 [+1,0, +1,4] | 1 | 0,51 |
| Triples | 64 | 17 | 7,32 % | +1,4 [+1,3, +1,5] | 1 | 0,42 |
| Rebotes + asistencias | 18 | 9 | 7,43 % | no se puede medir | 1 | 0,54 |
| Puntos | 179 | 21 | 7,26 % | no se puede medir | 2,5 | 1,03 |
| Puntos + rebotes + asistencias | 63 | 19 | 7,27 % | no se puede medir | 2 | 0,62 |
| Puntos + rebotes | 27 | 10 | 7,37 % | no se puede medir | 2 | 0,47 |
| Puntos + asistencias | 27 | 9 | 7,33 % | no se puede medir | 2 | 0,50 |

El nivel es el mismo en todas (7,3 - 7,4 %). En puntos y sumas el reparto que sale depende de la escala que se elija
para la distribución (los puntos llegan de a 1, 2 y 3), así que no se mide ahí: se les aplica el de rebotes, asistencias y
triples. Los puntos son lo que peor ajusta (1,03 pasos).

Por casa no hay nada que separar: mismos precios.

### 2.4 Segunda medida, con partidos reales

Para que el resultado no dependa de haber dejado libre la anchura de cada escalera, se repite sin ajustar nada a la
escalera: la anchura es la que tienen de verdad los jugadores habituales (162 jugadores, 2 416 partidos, cada partido
contra la media de los anteriores del mismo jugador; varianza / media: asistencias 1,26, rebotes 1,25, triples 1,21) y la
media la fija la línea normal de la casa.

| Rango de cuota | Escalones | Costo |
|---|---|---|
| menos de 1,30 | 53 | 3,8 % [3,4 - 4,2] |
| 1,30 a 1,60 | 50 | **4,9 % [4,4 - 5,2]** |
| 1,61 a 2,35 | 60 | 6,7 % [6,5 - 7,0] |
| 2,36 a 3,50 | 50 | 10,9 % [10,2 - 11,6] |
| más de 3,50 | 85 | 19,9 % [18,2 - 21,6] |

Con la anchura más estrecha posible (alrededor de la media de toda la temporada de cada jugador): 3,4 / 4,5 / 6,7 / 11,8 /
22,0 %. Con esa media, la forma binomial negativa describe bien lo que pasa de verdad: en 4 036 partidos, lo que predice
y lo que ocurre difieren menos de 1 punto en casi todos los tramos de probabilidad (máximo +1,9 y −1,6).

Dicho de otra manera: para que el margen fuera parejo, la casa tendría que creer que los jugadores son mucho más
irregulares de lo que son.

### 2.5 Qué tan firme es el reparto

| Con qué se mide | Reparto | Error medido / parejo |
|---|---|---|
| Todo | +1,3 [+1,2, +1,4] | 0,49 / 0,80 |
| Solo Atlanta - Detroit | +1,3 [+1,1, +1,4] | 0,49 / 0,81 |
| Solo Washington - Cleveland | +1,3 [+1,2, +1,5] | 0,49 / 0,78 |
| Solo cuotas hasta 2,35 | +1,2 [+1,0, +1,3] | 0,37 / 0,67 |
| Solo cuotas desde 1,60 | +1,5 [+1,2, +1,5] | 0,38 / 0,65 |
| Solo cuotas de 1,25 a 3,50 | +1,3 [+0,8, +1,4] | 0,39 / 0,44 |
| Seis mitades de jugadores al azar | de +1,1 a +1,4 | — |

El lado corto, que es el del usuario, rechaza el margen parejo por sí solo.

## 3. Qué imprimiría la app con las reglas y filtros de hoy

Los filtros no se tocaron. Las cuotas pasan por el lector publicado con las respuestas guardadas en vez de la red; el
dossier lo arma `sports.dossier.build_dossier`; cada escalón recibe del modelo de jugadores de hoy su probabilidad de
«más de N − 0,5» y pasa por `selections`, `classify`, `limit_candidates` y el control de calidad de verdad.

**Lo que hubo que suplir.** Los partidos de esta noche no están en la copia de datos: el partido se armó con el evento
de Kambi (equipos, hora), sin sede, sin alineación y sin lista de bajas. Gold llega al 21/12 03:00 UTC: al menos el
partido de Cleveland del 22/12 falta. Hora de las cuotas: la del archivo (16:36 UTC). Sin referencia de bwin. Sobre la
base de la rama (`480b2b1`); lo que entró después a `main` (lectura de totales de bwin y evidencia de hándicap y total)
toca filas de equipo, no de jugador.

Hay 698 escalones; 522 tienen probabilidad del modelo (los otros 176 son de 6 jugadores con menos de 15 partidos jugados
en la muestra del modelo: sin probabilidad, como manda la regla de hoy).

| Qué probabilidad de mercado lleva el escalón | Atlanta - Detroit (326) | Washington - Cleveland (372) |
|---|---|---|
| **Código de hoy**: un solo lado no tiene probabilidad de mercado | 0 filas de escalón | 0 filas |
| **Margen supuesto de fútbol (10 %)**, con su marca | 234 filas; 234 fallan «margen supuesto» y 234 fallan «costo > 8 %»: 0 candidatas | 288; 288 y 288: 0 |
| **Margen medido, con la marca puesta** | 234; 234 fallan la marca (119 además el costo): 0 | 288; 288 la marca (142 el costo): 0 |
| **Margen medido, sin marca** | 234 → 80 en rango de cuota → 62 con costo ≤ 8 % → 61 a ≤ 20 puntos del mercado → 49 titulares con minutos: **49 candidatas** (5 jugadores), **3 a la vista** | 288 → 105 → 90 → 90 → 74: **74 candidatas** (6 jugadores), **4 a la vista** |
| Margen parejo de la línea normal, sin marca | 62 candidatas, 3 a la vista | 83 candidatas, 3 a la vista |

Con el margen medido, 29 y 37 de las candidatas están entre 1,30 y 1,60; en 5 y 27 de ellas el modelo dice 70 % o más.

25 y 27 de los escalones con modelo caen justo en la línea normal del jugador: son la misma apuesta que una fila que ya
se lee hoy, con su mismo precio. De las candidatas, 11 y 15 son de esas; ninguna sale a la vista (queda la fila de hoy o un
escalón mejor del mismo jugador). Escalones candidatos que son apuestas nuevas: 38 y 59.

**Filas a la vista hoy** (4 por partido):

| Partido | Selección | Cuota | Modelo | Mercado | Resultado medio | Costo |
|---|---|---|---|---|---|---|
| ATL - DET | Ganador · Detroit Pistons | 2,23 | 47,8 % | 43,4 % | −1,7 % | 3,2 % |
| ATL - DET | Hándicap · Detroit Pistons 2.5 | 1,90 | 54,9 % | 50,1 % | −3,2 % | 4,8 % |
| ATL - DET | Total · Menos de 218.5 | 1,93 | 53,0 % | 49,3 % | −3,7 % | 4,8 % |
| ATL - DET | Onyeka Okongwu · triples más de 1.5 | 1,57 | 62,5 % | 59,4 % | −6,0 % | 6,7 % |
| WAS - CLE | Anthony Davis · asistencias más de 2.5 | 2,23 | 57,2 % | 41,9 % | −1,4 % | 6,5 % |
| WAS - CLE | AJ Dybantsa · rebotes más de 6.5 | 1,79 | 69,5 % | 52,0 % | −2,2 % | 6,9 % |
| WAS - CLE | Trae Young · triples más de 2.5 | 2,35 | 51,4 % | 39,7 % | −2,5 % | 6,6 % |
| WAS - CLE | Kyshawn George · triples más de 1.5 | 1,56 | 66,7 % | 59,8 % | −5,1 % | 6,7 % |

**Filas a la vista con escalones, margen medido y sin marca** (6 por partido, el máximo que dejan los límites):

| Partido | Selección | Cuota | Modelo | Mercado | Resultado medio | Costo | |
|---|---|---|---|---|---|---|---|
| ATL - DET | Ganador · Detroit Pistons | 2,23 | 47,8 % | 43,4 % | −1,7 % | 3,2 % | de hoy |
| ATL - DET | Hándicap · Detroit Pistons 2.5 | 1,90 | 54,9 % | 50,1 % | −3,2 % | 4,8 % | de hoy |
| ATL - DET | Daniss Jenkins · triples más de 1.5 | 1,42 | 72,9 % | 67,1 % | −3,5 % | 4,7 % | escalón |
| ATL - DET | Dyson Daniels · rebotes más de 6.5 | 1,34 | 75,4 % | 71,4 % | −3,5 % | 4,4 % | escalón |
| ATL - DET | Nickeil Alexander-Walker · rebotes más de 2.5 | 1,49 | 70,4 % | 63,7 % | −3,6 % | 5,1 % | escalón |
| ATL - DET | Total · Menos de 218.5 | 1,93 | 53,0 % | 49,3 % | −3,7 % | 4,8 % | de hoy |
| WAS - CLE | Anthony Davis · asistencias más de 2.5 | 2,23 | 57,2 % | 41,9 % | −1,4 % | 6,5 % | de hoy |
| WAS - CLE | AJ Dybantsa · rebotes más de 5.5 | 1,44 | 81,5 % | 66,1 % | −1,5 % | 4,8 % | escalón |
| WAS - CLE | Trae Young · asistencias más de 6.5 | 1,34 | 81,6 % | 71,4 % | −2,3 % | 4,4 % | escalón |
| WAS - CLE | James Harden · triples más de 1.5 | 1,30 | 80,1 % | 73,7 % | −2,9 % | 4,2 % | escalón |
| WAS - CLE | Total · Más de 227.5 | 1,90 | 51,4 % | 50,1 % | −4,4 % | 4,8 % | de hoy |
| WAS - CLE | Donovan Mitchell · puntos más de 25.5 | 1,73 | 58,7 % | 54,2 % | −5,1 % | 6,3 % | escalón |

Cómo leerlo:
- CANDIDATA es «lo que menos pierde en su tramo de cuota». El resultado medio de todas las filas es negativo, con y sin
  escalones.
- Los escalones entran por arriba porque su costo es menor (4-5 % contra 6-7 % de la línea normal de jugador) y porque,
  habiendo cientos, siempre hay alguno en que el modelo queda muy por encima de la casa. En la fila de Dybantsa el modelo
  dice 81,5 % y la casa 66,1 %: eso no dice que la fila sea buena, dice que el modelo y la casa no ven lo mismo, y nadie
  ha medido quién acierta. Hoy el propio archivo de NBA avisa: «props NBA sin calibración medida (modelo +3 puntos sobre
  el mercado en «más de»)».
- De media, el modelo de hoy y la lectura medida del mercado dicen casi lo mismo en los 522 escalones, y la lectura pareja
  queda lejos en los extremos:

| Rango de cuota | Escalones | Modelo de hoy | Mercado, medido | Mercado, parejo |
|---|---|---|---|---|
| menos de 1,30 | 98 | 82,4 % | 82,6 % | 79,8 % |
| 1,30 a 1,60 | 82 | 67,6 % | 67,0 % | 65,5 % |
| 1,61 a 2,35 | 114 | 49,4 % | 49,0 % | 49,1 % |
| 2,36 a 3,50 | 94 | 29,1 % | 31,3 % | 33,0 % |
| más de 3,50 | 134 | 14,9 % | 16,6 % | 19,6 % |

  Es una descripción, no una prueba: el modelo de hoy no está medido en escalones. Escalón a escalón se separan 5-6 puntos
  de media (Atlanta - Detroit: el modelo 3,3 puntos por debajo; Washington - Cleveland: 1,5 por encima).

## 4. Cuántos mercados ve el modelo

| | Hoy | Con escalones (filas) | Apuestas distintas | Si un modelo diera probabilidad a todos |
|---|---|---|---|---|
| Atlanta - Detroit | 60 | 294 | **269** | 386 |
| Washington - Cleveland | 48 | 336 | **309** | 420 |

«Filas» cuenta dos veces el escalón que cae en la línea normal (25 y 27); «apuestas distintas» no.

Entre más apuestas se comparan, más gana «la mejor» solo por azar. Con la corrección que construyó la rama `validacion`
(`core/validation.py::expected_max`; no se rehízo), lo que gana la mejor solo por azar, en desviaciones típicas:

| | Hoy | Con escalones (filas) | Apuestas distintas | Todos |
|---|---|---|---|---|
| Atlanta - Detroit | 2,32 | 2,87 | 2,84 | 2,96 |
| Washington - Cleveland | 2,23 | 2,91 | 2,89 | 2,98 |

En dinero, para dos filas de ejemplo: la corrección pasa de 4,0 a 5,0 puntos de resultado medio (triples de Jenkins,
N = 60 → 294) y de 3,2 a 4,1 (rebotes de Dybantsa, N = 48 → 336). El número que el lector le daría a `adjusted_value`
como `n_markets` es el de apuestas distintas: 269 y 309 con el modelo de hoy.

## 5. Qué no está probado, y límites

- **No se ha liquidado ningún escalón.** «Costo» es respecto a la probabilidad de la casa. Con el registro de hoy
  tampoco se liquidarían: el de NBA guarda solo mercados de equipo. Saber lo que pagan de verdad con un margen de ±1
  punto (intervalo del 90 %) pide unas 13 000 apuestas independientes a cuota 1,45, y los escalones de un jugador no son
  independientes entre sí: son muchos cientos de partidos capturados.
- **Dos partidos, un día, una casa de origen, siete horas antes del inicio.** El intervalo cubre el cambio de jugadores,
  no el de día ni lo que pase cerca del inicio. Los dos partidos por separado dan el mismo reparto.
- **El reparto depende de la forma de la distribución.** Se apoya en tres cosas que coinciden: el ajuste con los precios,
  la anchura de los partidos reales y que la forma describe bien la realidad. En el escalón que cae en la línea normal no
  depende de nada.
- **Puntos y sumas** llevan el reparto medido en rebotes, asistencias y triples. Su nivel sí es suyo.
- **El modelo de hoy no está medido en escalones.** Las filas que saldrían son las de mayor desacuerdo con la casa.
- **El dossier de la prueba no es el de una noche real**: faltan alineación, bajas y los últimos partidos.

## 6. Decisiones que son del usuario

1. **¿Se muestran los escalones?** Hacen falta dos síes: usar el margen medido como probabilidad de mercado de una oferta
   de un solo lado, y no ponerle la marca «margen supuesto». Con cualquiera en «no», no sale ninguno de los 522. Con los
   dos en «sí»: 49 y 74 candidatas (38 y 59 apuestas nuevas), 3 y 4 a la vista por partido, casi todas entre 1,30 y 1,60.
2. **¿Antes o después de medir el modelo en escalones?** Hoy saldrían las filas donde el modelo más se aparta de la casa.
3. **¿Guardar todos los escalones?** Cada consulta guarda 80-90 % más filas. Alternativa: solo entre 1,20 y 2,50 (la
   mitad), a cambio de medir peor el margen.

## 7. Cómo reproducir

`ENV`, `PY`, `WT` y `A` son los del archivo de misión del agente. Desde `WT`:

- Pruebas: `<ENV> <PY> -m pytest -q -p no:cacheprovider tests/test_sports_ladders.py tests/test_ladder_margin.py tests/test_ladder_check.py`
- Sección 1: `<ENV> <PY> -X utf8 -I A/explore/prove_reader.py` → `A/out/lectura.txt`; conteos por rango de cuota:
  `A/explore/verifica_informe.py A/out/escalones_tabla.csv` y `A/explore/mains.py`
- Sección 2 (menos 2.5): `<ENV> <PY> -X utf8 -I tools/ladder_check.py --sport nba --table A/out/escalones.csv
  --at 2026-12-23T16:36:00Z --raw rsico=A/kambi/nba_event.json betplay=A/kambi/nba_event1_betplay.json
  rsico=A/kambi/nba_event2_rsico.json --gold A/data/nba/gold.db --resamples 4000` → `A/out/medicion.txt`
- 2.4, anchura más estrecha y forma: `A/explore/real_shape.py`. 2.5: `A/explore/robust.py` → `A/out/sensibilidad.txt`
- Secciones 3 y 4: `<ENV> <PY> -X utf8 -I A/paso4_que_veria.py` (3 minutos y medio) → `A/out/paso4.txt`,
  `A/out/paso4_resumen.json`, `A/out/dossier_<partido>_{hoy,B2}.md`
- Tabla por escalón (1 024 filas: partido, casa, jugador, estadística, N, cuota, ancla, probabilidad ajustada, las tres
  lecturas de mercado y costo, probabilidad del modelo de hoy): `A/out/escalones_tabla.csv`

## Ronda 2 (23/12, tras la revisión independiente): qué cambió en el lector

La medida de arriba no cambia: sale de las respuestas guardadas de las dos casas (`tools/ladder_check.py --raw`), y la
tabla por escalón sigue teniendo 1 024 filas. Cambió lo que hace la app al consultar:

- **Un escalón nunca deja al partido sin cuotas.** Antes, una cuota escrita como texto, un resultado vacío o un escalón
  con la id de un mercado normal rompían la consulta entera o le quitaban la probabilidad a ese mercado. Ahora los
  mercados de dos lados se calculan antes y sin los escalones, y salen idénticos a los del lector publicado, fila por
  fila, con 33 ofertas rotas distintas puestas en una casa, en la otra y en las dos (`tests/test_ladders_hostile.py`).
- **El escalón igual en las dos casas se guarda una vez.** Atlanta - Detroit: 1 472 filas antes, 1 146 después (820 sin
  escaleras); un archivo SQLite nuevo con solo esa captura, 282 624 B antes y 217 088 B después (155 648 B sin
  escaleras). Washington - Cleveland (una casa) y NHL no cambian: 787 y 45 filas. Si el precio difiere, se guardan las
  dos filas.
- **La pantalla lo dice.** Las dos leyendas que decían «N cuotas guardadas» dicen ahora, cuando hay escaleras: «1146
  cuotas guardadas (326 son escalones «N+» de jugador; sin guardar 458 ofertas de un solo lado: 326 iguales en las dos
  casas, 132 sin modelo)». Sin escaleras (NHL) el texto es el de antes.
- **Toda oferta de un solo «Sí» se cuenta.** Vistas = guardadas + la suma de los motivos. Vistas por respuesta: 392,
  392 y 457 (las 384, 384 y 448 «N+» y, además, 8, 8 y 9 de doble-doble y triple-doble, que van a «sin modelo»). Motivo
  nuevo «no leído»: el texto es de una escalera de la tabla pero la oferta no es un «Sí» suelto con línea N (N = 0,
  línea como texto, dos lados, número del texto distinto de la línea).
- **Suspendido y sin precio:** igual que el lector publicado con un mercado de dos lados. No mira la suspensión a nivel
  de oferta (se guarda), salta el resultado que no está abierto o no trae cuota, y guarda una cuota de 1,00. Ya era
  así; ahora lo vigila una prueba.

No hecho en esta ronda (recortada por el líder): la prueba del borde de dígitos, remuestrear partidos en vez de
jugadores, rehacer el ajuste, y el texto de `tools/ladder_check.py` (sigue diciendo 4,8 % [4,6 - 5,0] sin la advertencia
de arriba; leído del historial, ya no verá dos casas en los escalones de igual precio).
