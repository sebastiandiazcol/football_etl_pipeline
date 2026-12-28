# Jugadores NBA: antes y después

Motor `nba-jugadores-v1` contra el modelo de hoy (`nba-simple-v3`). Las secciones 1 a 14 son la medición (segunda
vuelta, después de la revisión independiente del 2026-12-23). La sección 15 es la tercera vuelta: el motor conectado al
dossier en la rama `nba-jugadores-conexion`, con el antes y después en tres partidos. Nada está publicado.

Cómo se midió. Todo sale de partidos ya jugados, analizados como si faltara jugarlos: cada uno solo con partidos de días
anteriores. El modelo de hoy se llamó de verdad (`sports.dossier.players` y `player_props`), no se reescribió. Los dos
modelos se miden en las mismas líneas: la línea central del modelo de hoy y sus dos vecinas, y aparte los escalones «N o
más» que vende la casa. Cada fila es un jugador que jugó, un mercado y una línea. Log loss y Brier de «más de»: menos es
mejor. Entre corchetes va el intervalo del 90 % remuestreando partidos enteros: si no cruza el cero, la diferencia no se
explica por azar. Hay 113 partidos de selección (antes del 2026-12-11; con ellos se eligió todo) y 78 no vistos (del
2026-12-11 al 2026-12-21; el veredicto).

Esto mide si el motor predice mejor que el modelo de hoy y si sus porcentajes se cumplen. No mide si le gana a la casa:
no hay historia de cuotas de jugador para comprobarlo.

## Lo primero

Tercera vuelta, en corto (detalle en la sección 15):

- El motor ya está conectado al dossier de NBA, pero **con los datos de hoy no cambia ningún número**. Solo lleva a un
  jugador si conoce su posición, y Gold todavía no trae esa columna (`position_role`, de la rama de datos). El dossier
  lo dice en una alerta, y cada fila de jugador dice qué modelo la hizo. Cuando la columna llegue a Gold el motor entra
  solo, sin tocar código.
- Por qué esa regla: sin posición los rebotes del motor salen sesgados. En su «más de», bases y escoltas prometen 5.6
  puntos de más en los no vistos y 8.9 en selección; ala-pívots y pívots, 4.4 y 10.8 de menos. Es una decisión del
  autor de la conexión, no del coordinador.
- Con la posición, en tres partidos guardados: no aparece ni desaparece ninguna línea, nadie gana ni pierde la
  probabilidad y ninguna selección cambia de columna. Las probabilidades se mueven 5.6, 6.5 y 5.7 puntos de media.
- Los valores típicos del archivo de parámetros se volvieron a medir con todos los partidos guardados (hasta el
  2026-12-21). Todas las cifras de acierto de este informe se hicieron con los anteriores (corte 2026-12-11).
- Decisiones del coordinador de esta vuelta (diseño, sección 0): el motor no se toca por lo de triples; la versión del
  deporte no cambia y cada fila lleva el nombre de su modelo; valores típicos al día, con su fecha en el dossier y aviso
  a los 28 días; las cautelas, en un párrafo fijo del dossier.

Decisiones del coordinador después de la revisión (son suyas, no del autor del motor):

1. «El motor sigue adelante para los ocho mercados: en ninguno es peor que el modelo de hoy, en conjunto es mejor, sus
   "más de" están mejor calibrados en conjunto, y trae la costura de escenarios y el simulador que necesitan el dossier
   y la simulación.»
2. «Ajuste por rival: apagado. No pasó la regla del propio motor en los partidos no vistos. Costo si es un error: como
   mucho 0.003 de log loss en puntos.»
3. «La abstención pasa a ser regla del motor, igual a la del modelo de hoy.»

Lo que hay que saber antes de leer el resto:

- **Para titulares habituales (titular con 28 minutos esperados o más, los que la app puede marcar como candidata) el
  motor es tan bueno como la media simple de la temporada del jugador, y no mejor.** En los 78 no vistos: −0.0021 de log
  loss [−0.0078, +0.0036] en los ocho mercados, y empate también en rebotes, asistencias, triples y puntos por separado.
  En sus «más de» de 70 % o más el motor promete 3.4 puntos de más y la media 5.0 (sección 3).
- Contra el modelo de hoy, en los no vistos: mejora en los ocho mercados juntos (−0.0112 [−0.0160, −0.0063]); empata en
  rebotes; puntos y las cuatro combinadas son un solo resultado (comparten los puntos), no cinco.
- «Más de» (lo único que ofrece la app), todos los jugadores, cuando el modelo dice 70 % o más: el de hoy promete 4.0
  puntos de más [+2.2, +5.8]; el motor, 1.3 [−1.0, +3.4]. En titulares habituales los dos prometen de más (hoy 4.0, motor
  3.4 [+0.3, +6.4]).
- Escalones «N o más»: donde el motor dice entre 62 % y 77 % (cuotas 1.30 a 1.60) se cumple lo que dice (dice 69.5 %,
  pasa 70.0 %); el modelo de hoy promete 3 puntos de más. De 80 % para arriba el motor promete unos 2 puntos de más,
  sobre todo en rebotes y en las combinadas que los llevan.
- Punto 4 de la revisión (los «más de» de los habituales): en los partidos de selección, con los mercados agrupados, no
  apareció ninguna causa, así que no se cambió nada en el motor. Mercado por mercado se miró después de la mirada a los
  no vistos y ahí triples de titulares sí prometía de más en selección; no se tocó. Detalle en la sección 5.
- Corrección al informe anterior: la mejora en jugadores de menos de 20 minutos no viene de tratar los minutos como
  distribución. En los no vistos, tres cuartas partes vienen de la fórmula de minutos esperados; los escenarios de minutos
  aportan una cuarta parte en selección y casi nada en los no vistos (sección 6).

## 1. Contra la media simple de la temporada, según los minutos

La media simple es lo que promedia el jugador en la temporada, con la misma forma de distribución que usa el modelo de
hoy. Diferencia de log loss «modelo − media»: negativo es que el modelo predice mejor que la media. «20 o más» y «titular
con 28 o más» usan los minutos que espera el modelo de hoy.

| 78 no vistos | Filas | Motor − media | Modelo de hoy − media |
|---|---|---|---|
| Todos: los ocho mercados | 24.245 | −0.0078 [−0.0124, −0.0033] | +0.0035 [−0.0033, +0.0100] |
| Todos: rebotes, asistencias y triples | 8.653 | −0.0077 [−0.0119, −0.0037] | −0.0014 [−0.0071, +0.0042] |
| Todos: puntos y combinadas | 15.592 | −0.0078 [−0.0134, −0.0024] | +0.0062 [−0.0021, +0.0143] |
| 20 minutos o más: los ocho | 17.175 | −0.0052 [−0.0099, −0.0003] | +0.0019 [−0.0055, +0.0093] |
| 20 minutos o más: rebotes, asistencias y triples | 6.281 | −0.0043 [−0.0088, −0.0002] | −0.0012 [−0.0077, +0.0053] |
| 20 minutos o más: puntos y combinadas | 10.894 | −0.0056 [−0.0115, +0.0005] | +0.0036 [−0.0053, +0.0127] |
| Titulares con 28 o más: los ocho | 9.905 | −0.0021 [−0.0078, +0.0036] | +0.0078 [−0.0005, +0.0160] |
| Titulares con 28 o más: rebotes, asistencias y triples | 3.647 | −0.0005 [−0.0058, +0.0043] | +0.0042 [−0.0026, +0.0114] |
| Titulares con 28 o más: puntos y combinadas | 6.258 | −0.0030 [−0.0101, +0.0043] | +0.0098 [−0.0009, +0.0205] |

Titulares con 28 o más, por mercado (no vistos, motor − media): rebotes +0.0023 [−0.0047, +0.0091], asistencias +0.0028
[−0.0024, +0.0083], triples −0.0071 [−0.0204, +0.0038], puntos −0.0016 [−0.0101, +0.0069]. Empate en los cuatro.

| Los ocho mercados | 113 de selección: motor / hoy | Los 191: motor / hoy |
|---|---|---|
| Todos | −0.0112 [−0.0155, −0.0069] / +0.0044 [−0.0016, +0.0104] | −0.0097 [−0.0129, −0.0067] / +0.0040 [−0.0006, +0.0085] |
| 20 minutos o más | −0.0044 [−0.0083, −0.0005] / +0.0100 [+0.0044, +0.0156] | −0.0047 [−0.0078, −0.0016] / +0.0066 [+0.0020, +0.0112] |
| Titulares con 28 o más | −0.0019 [−0.0062, +0.0026] / +0.0125 [+0.0058, +0.0192] | −0.0020 [−0.0056, +0.0015] / +0.0105 [+0.0054, +0.0158] |

Lectura: cuanto más fijo es el jugador, menos le saca el motor a su media. En titulares habituales empata con ella en las
tres ventanas (los ocho mercados). Solo en rebotes, asistencias y triples le sacó algo en selección (−0.0044
[−0.0074, −0.0014]) y eso no se repitió en los no vistos (−0.0005 [−0.0058, +0.0043]). El modelo de hoy es peor que la
media en jugadores de 20 minutos o más (en selección y en los 191).

## 2. Contra el modelo de hoy

**Tabla con el ajuste por rival apagado. Esa decisión se tomó después de ver los partidos no vistos**, así que esta tabla
ya no es un veredicto limpio para esa pieza: es el motor tal como queda. 78 no vistos, 1.627 jugador-partido, 37.367
filas; los dos modelos dan probabilidad en 24.245 (los dos se abstienen en las mismas filas).

| Mercado | Filas | Log loss hoy | Motor | Diferencia | Brier hoy | Motor | Diferencia | |
|---|---|---|---|---|---|---|---|---|
| Rebotes | 3.085 | 0.6486 | 0.6466 | −0.0021 [−0.0087, +0.0045] | 0.2284 | 0.2273 | −0.0011 [−0.0041, +0.0019] | empate |
| Asistencias | 2.911 | 0.6273 | 0.6183 | −0.0090 [−0.0141, −0.0040] | 0.2179 | 0.2145 | −0.0034 [−0.0056, −0.0013] | mejora |
| Triples | 2.657 | 0.5603 | 0.5522 | −0.0081 [−0.0141, −0.0020] | 0.1914 | 0.1880 | −0.0034 [−0.0058, −0.0010] | mejora |
| Rebotes, asistencias y triples | 8.653 | 0.6143 | 0.6081 | −0.0063 [−0.0098, −0.0027] | 0.2135 | 0.2109 | −0.0026 [−0.0041, −0.0011] | mejora |
| **Puntos y combinadas (un solo resultado)** | 15.592 | 0.6846 | 0.6706 | −0.0140 [−0.0205, −0.0074] | 0.2458 | 0.2389 | −0.0068 [−0.0099, −0.0036] | mejora |
| **Los ocho mercados** | 24.245 | 0.6595 | 0.6483 | −0.0112 [−0.0160, −0.0063] | 0.2343 | 0.2289 | −0.0053 [−0.0076, −0.0030] | mejora |

Puntos y las cuatro combinadas llevan todas los puntos del jugador: suben y bajan juntas. Sus cinco filas, solo como
detalle: puntos −0.0123 [−0.0203, −0.0041]; puntos + rebotes + asistencias −0.0160 [−0.0236, −0.0081]; puntos + rebotes
−0.0149 [−0.0227, −0.0069]; puntos + asistencias −0.0161 [−0.0240, −0.0078]; rebotes + asistencias −0.0108
[−0.0179, −0.0033].

Con el rival encendido (primera vuelta) triples daba 0.5536 y puntos 0.6736: apagarlo mueve las probabilidades 1 punto
de media (menos de 4 en el 95 % de las filas) y no cambia ningún veredicto.

Según los minutos que espera el modelo de hoy (no vistos, diferencia de log loss motor − hoy):

| Grupo | Rebotes, asistencias y triples | Puntos y combinadas | Los ocho |
|---|---|---|---|
| Menos de 20 minutos (7.070 filas) | −0.0145 [−0.0204, −0.0087] | −0.0251 [−0.0342, −0.0156] | −0.0215 [−0.0285, −0.0143] |
| 20 minutos o más (17.175) | −0.0032 [−0.0075, +0.0011] | −0.0092 [−0.0173, −0.0013] | −0.0070 [−0.0131, −0.0011] |
| Titulares con 28 o más (9.905) | −0.0048 [−0.0104, +0.0008] | −0.0128 [−0.0241, −0.0008] | −0.0098 [−0.0181, −0.0012] |

Por mercado en 20 minutos o más: rebotes +0.0035 [−0.0047, +0.0115], asistencias −0.0082 [−0.0140, −0.0024], triples
−0.0050 [−0.0123, +0.0025], puntos −0.0067 [−0.0165, +0.0029]. Ahí solo asistencias mejora con claridad.

Las otras dos ventanas, los ocho mercados: selección 0.6596 → 0.6440, −0.0156 [−0.0198, −0.0114] (rebotes −0.0181,
asistencias −0.0079, triples −0.0117, puntos y combinadas −0.0172); los 191 partidos 0.6596 → 0.6458, −0.0137
[−0.0169, −0.0106]. La mejora de rebotes de la selección no se repitió en los no vistos: por eso rebotes es empate.

## 3. Calibración por lado: primero «más de»

La app solo ofrece «más de». Filas donde el modelo le da a «más de» la probabilidad indicada; «promete de más» es lo que
dice menos lo que pasa, en puntos, con su intervalo. Los ocho mercados.

| 78 no vistos | Modelo de hoy: dice → pasa | Promete de más | Motor: dice → pasa | Promete de más |
|---|---|---|---|---|
| Todos, 62 % a 77 % | 68.3 → 63.9 (2.369 filas) | +4.3 [+2.3, +6.3] | 68.2 → 67.1 (2.371) | +1.1 [−1.2, +3.2] |
| Todos, 70 % o más | 77.3 → 73.3 (1.560) | +4.0 [+2.2, +5.8] | 77.3 → 76.0 (1.472) | +1.3 [−1.0, +3.4] |
| 20 minutos o más, 62 % a 77 % | 68.4 → 64.0 (1.643) | +4.4 [+2.2, +6.6] | 68.3 → 65.2 (1.521) | +3.1 [+0.3, +5.7] |
| 20 minutos o más, 70 % o más | 77.5 → 73.9 (1.128) | +3.6 [+1.5, +5.7] | 77.6 → 75.6 (1.042) | +1.9 [−0.6, +4.4] |
| Titulares con 28 o más, 62 % a 77 % | 68.3 → 62.7 (957) | +5.6 [+2.6, +8.5] | 68.2 → 66.9 (810) | +1.3 [−1.8, +4.2] |
| Titulares con 28 o más, 70 % o más | 77.1 → 73.2 (570) | +4.0 [+0.9, +7.1] | 77.5 → 74.1 (548) | +3.4 [+0.3, +6.4] |

| 70 % o más, las otras ventanas | Modelo de hoy | Motor |
|---|---|---|
| Selección, todos | +3.4 [+1.5, +5.3] | +1.8 [−0.1, +3.9] |
| Selección, 20 minutos o más | +2.2 [+0.3, +4.0] | +0.7 [−1.2, +2.7] |
| Selección, titulares con 28 o más | +0.6 [−1.7, +3.1] | +0.6 [−1.9, +3.2] |
| Los 191, todos | +3.7 [+2.3, +5.0] | +1.6 [+0.1, +3.1] |
| Los 191, 20 minutos o más | +2.8 [+1.4, +4.2] | +1.2 [−0.3, +2.8] |
| Los 191, titulares con 28 o más | +2.0 [+0.1, +4.0] | +1.8 [−0.2, +3.8] |

- En conjunto el motor promete menos de más que el modelo de hoy en los «más de»: 1 a 2 puntos contra 3 a 4.
- En jugadores de 20 minutos o más, en los no vistos, sigue prometiendo de más: 3.1 puntos en la zona de 62 % a 77 %
  (casi todo en puntos y combinadas: +6.7 [+1.0, +12.2] en 401 filas; rebotes, asistencias y triples +1.8 [−0.6, +4.1]).
- En titulares habituales a 70 % o más, en los no vistos, los dos prometen de más (hoy 4.0, motor 3.4). La media simple
  de la temporada promete más todavía: 5.0 [+1.2, +8.7].
- En selección esos mismos cortes estaban bien (motor +0.7 y +0.6): la diferencia entre ventanas es la sección 5.

«Menos de» (referencia; la app no lo ofrece), no vistos, todos, 62 % a 77 %: hoy −0.4 [−2.5, +1.8], motor +1.3
[−0.9, +3.7]. A 70 % o más: hoy +1.8 [+0.2, +3.5], motor +1.7 [−0.2, +3.5]. En titulares con 28 o más a 70 % o más: hoy
−2.2 [−4.6, +0.3], motor +0.3 [−2.8, +3.5]. El modelo de hoy promete de más solo del lado «más de»; el motor promete algo
de más, 1 a 2 puntos, por igual en los dos lados.

## 4. Escalones «N o más» de la casa

La casa vende, además de la línea de cada jugador, escaleras de un solo lado: «10 o más puntos», «12 o más», «14 o
más»… (solo el «Sí»). «N o más» es «más de N − 0.5». Ahí están las cuotas bajas. Niveles medidos: los vistos en las tres
respuestas de la casa guardadas el 2026-12-23 (puntos de 4 a 38 de dos en dos; rebotes 2 a 16; asistencias 2 a 12;
triples 1 a 6; combinadas de cinco en cinco). Entra un escalón cuando los dos modelos dan probabilidad y alguno de los dos
dice entre 55 % y 97 %. No hay cuotas guardadas de estos escalones: se mide si lo que dice el modelo se cumple, no si
gana dinero.

| Escalones, no vistos | Filas | Log loss hoy | Motor | Diferencia |
|---|---|---|---|---|
| Todos | 14.784 | 0.5206 | 0.5098 | −0.0108 [−0.0160, −0.0056] |
| 20 minutos o más | 13.419 | 0.5077 | 0.4990 | −0.0087 [−0.0144, −0.0032] |
| Titulares con 28 o más | 9.513 | 0.4888 | 0.4819 | −0.0069 [−0.0135, −0.0002] |

En selección: −0.0132 [−0.0179, −0.0086], −0.0122 y −0.0125. En los 191: −0.0122 [−0.0157, −0.0088], −0.0108 y −0.0102.

Lo que dice cada modelo contra lo que pasa, por tramo de lo que dice (puntos que promete de más; no vistos):

| | 55 % a 70 % | 70 % a 80 % | 80 % a 90 % | 90 % a 97 % |
|---|---|---|---|---|
| Motor, todos | +0.6 [−1.2, +2.3] | +0.2 [−1.7, +2.1] | +1.7 [+0.1, +3.4] | +2.0 [+0.7, +3.4] |
| Motor, 20 minutos o más | +0.9 [−1.2, +2.8] | +0.1 [−2.1, +2.2] | +1.6 [−0.1, +3.3] | +2.1 [+0.7, +3.5] |
| Motor, titulares con 28 o más | +1.4 [−1.6, +4.4] | −0.6 [−3.6, +2.3] | +2.1 [−0.2, +4.5] | +2.6 [+1.0, +4.2] |
| Hoy, todos | +3.7 [+1.7, +5.6] | +3.2 [+1.4, +4.9] | +3.6 [+2.0, +5.2] | +2.1 [+0.9, +3.4] |
| Hoy, 20 minutos o más | +3.6 [+1.2, +5.8] | +2.9 [+0.9, +4.8] | +3.5 [+1.7, +5.2] | +1.9 [+0.6, +3.2] |
| Hoy, titulares con 28 o más | +3.9 [+0.8, +6.9] | +3.0 [+0.2, +5.8] | +3.0 [+0.7, +5.3] | +2.3 [+0.8, +3.8] |

En selección el motor quedó dentro de 1 punto en los cuatro tramos y las tres poblaciones (entre +0.1 y +0.8, todos los
intervalos cruzan el cero); el modelo de hoy, +4.4 a +4.9, +3.2 a +3.7, +1.7 a +2.2 y +0.7 a +0.9.

- **Zona del usuario (el motor dice 62 % a 77 %, cuotas 1.30 a 1.60), no vistos:** todos, dice 69.5 % y pasa 70.0 %
  (−0.4 [−2.2, +1.2], 4.046 escalones); 20 minutos o más, −0.6 [−2.5, +1.3]; titulares con 28 o más, dice 69.6 % y pasa
  71.1 % (−1.5 [−4.3, +1.4]). El modelo de hoy ahí promete +3.0 [+1.2, +4.8], +2.7 y +3.1 de más. Por mercado no es
  parejo: en rebotes el motor promete +2.8 de más [−0.0, +5.6] (20 minutos o más: +3.1 [+0.1, +6.2]) y en los otros siete
  queda entre −3.5 y 0.0, todos con intervalos que cruzan el cero.
- **De 70 % a 97 % todo junto, no vistos:** motor +1.3 [−0.1, +2.7] (todos), +1.3 [−0.2, +2.8] (20 o más) y +1.6
  [−0.4, +3.5] (titulares); hoy +3.0 [+1.7, +4.3], +2.8 y +2.7.
- **Qué mercado falla arriba (70 % a 97 %, no vistos):** rebotes. Motor +3.1 [+0.9, +5.4] (titulares +4.1 [+0.9, +7.3]);
  el modelo de hoy, +6.6 [+4.1, +9.1]. Las combinadas que llevan rebotes lo arrastran: puntos + rebotes + asistencias
  +2.8 [+0.2, +5.3] y rebotes + asistencias +2.8 [+0.1, +5.5]. El resto, sin exceso claro: puntos + rebotes +1.3, puntos
  +1.0 [−0.5, +2.4], puntos + asistencias −0.1, triples −0.5 y asistencias −1.1 [−3.6, +1.5].
- **En selección el mercado que prometía de más arriba era otro: triples.** De 70 % a 97 %: +2.4 [+0.2, +4.7] (todos),
  +2.6 [+0.3, +5.0] (20 o más) y +3.9 [+1.2, +6.6] (titulares); en asistencias de titulares prometía de menos (−2.8
  [−4.9, −0.6]); rebotes, puntos y combinadas, entre −0.7 y +1.2. En los no vistos triples ya no promete de más (−0.5,
  −0.3 y +1.1 [−2.1, +4.7]). En los 191 partidos juntos: rebotes +1.5 [+0.1, +2.9], triples de titulares +2.8
  [+0.6, +4.9], asistencias de titulares −2.3 [−3.9, −0.6], puntos +1.1 [+0.0, +2.1].
- Un titular habitual tiene de media 5.6 escalones (mediana 6) en que el motor dice entre 62 % y 77 %, sumando sus ocho
  mercados, y 14 entre 70 % y 97 %. Un partido trae cientos de escalones en esa zona: antes de llamar «valor» a alguno hace
  falta la corrección por la cantidad de mercados mirados.

## 5. Los «más de» de los habituales (punto 4 de la revisión)

La revisión encontró que, en los no vistos, los «más de» del motor para jugadores de 20 minutos o más prometían unos 3
puntos de más. El encargo: buscar la causa solo con los partidos de selección; si aparece, corregirla con valores de
selección y mirar los no vistos una sola vez; si no aparece, no cambiar nada y decirlo.

Regla fijada antes de mirar: hay causa solo si en selección un exceso de los «más de» del motor (jugadores de 20 o más o
titulares de 28 o más, en las líneas o en los escalones) tiene un intervalo que no cruza el cero y además se puede
atribuir a una pieza.

Lo que salió en selección (113 partidos):

- Los «más de» del motor están bien: 20 minutos o más a 70 % o más, +0.7 [−1.2, +2.7]; titulares con 28 o más, +0.6
  [−1.9, +3.2]; escalones, entre +0.1 y +0.8 en todos los tramos. Ningún intervalo excluye el cero.
- Minutos: el motor no espera minutos de más a los habituales; juegan 0.35 minutos más de lo que espera [+0.05, +0.65].
  La cola de partidos cortados sí es algo delgada: un jugador de 20 minutos o más juega la mitad o menos de lo esperado
  el 1.7 % de las veces y el motor le da 1.0 % (−0.6 [−1.3, −0.0]); un cuarto o menos, 0.5 % contra 0.0 %.
- Medias: el motor no infla las medias de los jugadores de 20 minutos o más. Lo real menos la media del motor, por
  partido: rebotes +0.01, triples −0.02, puntos +0.11 (ninguno distinto de cero) y asistencias +0.09 [+0.00, +0.19] (se
  queda corto, no largo). En titulares con 28 o más sí hay un sesgo en triples: la media del motor queda 0.10 por encima
  de lo real [0.02, 0.19] (la del modelo de hoy, 0.15), y en asistencias 0.17 por debajo [0.04, 0.30]. Van en sentidos
  contrarios y no se notan en sus «más de».
- Conteos con los minutos reales (20 minutos o más): de 80 % para arriba quedan exactos (−0.1 y +0.1); entre 55 % y
  70 % prometen 2.3 puntos de más [+0.3, +4.2], sobre todo en puntos y combinadas, y los escenarios de minutos lo compensan.
- Escalones que el motor pone entre 80 % y 97 % y fallan (11 %): 1 de cada 10 de esos fallos es de un jugador que jugó
  menos del 60 % de lo esperado (entre los que aciertan, 1 de cada 140).
- Comprobación de que no es un espejismo de medir los escenarios con los mismos partidos: con escenarios y tasas medidos
  solo hasta el 2026-11-30, la segunda mitad de la selección da la misma calibración (20 o más a 70 % o más: +1.5 contra
  +1.2; escalones: +0.3, +0.7, +1.6 y +1.2 contra +0.3, +0.7, +1.4 y +1.1).
- Única variante probada: 100 escenarios por tramo en vez de 20 (cola más fina). Empate: log loss de escalones 0.4905
  → 0.4902, tramo de 90 % a 97 % de +1.2 a +0.9. No se adoptó.

Decisión: **no se cambió nada en el motor.** En selección no hay causa según la regla fijada; el único defecto visto (la
cola de partidos cortados, medio punto delgada) no se nota en ningún tramo y su arreglo empató.

**Límite de este diagnóstico, dicho con todas las letras.** Antes de la mirada se miraron los mercados agrupados
(rebotes, asistencias y triples; puntos y combinadas; los ocho), no uno por uno. Mercado por mercado se miró después.
Ahí, en selección, los escalones de triples que el motor pone entre 70 % y 97 % prometían de más: +2.6 [+0.3, +5.0] en
jugadores de 20 minutos o más y +3.9 [+1.2, +6.6] en titulares, y cuadra con la media de triples 0.10 alta de los
titulares. Mirado así antes, triples en titulares habría sido candidato a causa según la regla. No se miró así, y
después de la mirada ya no se tocó nada: arreglarlo ahora sería decidir con los no vistos a la vista. En contra de que
fuera una causa real: de las 96 casillas del motor en selección (8 mercados, 3 poblaciones, 4 tramos) 11 tienen
intervalo que excluye el cero y por azar se esperan unas 10; y en los no vistos triples no promete de más (−0.3 en 20 o
más, +1.1 [−2.1, +4.7] en titulares). El exceso de los no vistos está en otro mercado, rebotes.

De dónde venía lo de triples (mirado también después, solo con partidos de selección y sin ajustar nada): la media de triples de los
titulares quedó 0.105 alta, y casi todo son intentos: intentaron 5.57 triples cada 36 minutos y el motor esperaba 5.84
(aporta 0.083 [0.031, 0.134] de los 0.105; el acierto, 0.037 sin intervalo claro; los minutos, −0.015). No fue cosa de
esos jugadores sino de toda la liga: en las semanas de selección los equipos intentaron 36.8 triples cada 48 minutos
contra 37.8 en las semanas anteriores (−2.5 % [−4.7 %, −0.3 %]), que es de donde salen las tasas de cada jugador. En las
semanas de los no vistos los intentos ya no bajaron más (37.1; +0.6 % [−2.4 %, +3.7 %]).

Después, una sola mirada a los no vistos con el motor congelado. Antes y después son lo mismo, porque no hubo cambio:

| No vistos | «Más de» a 70 % o más: dice → pasa | Log loss en las líneas (hoy → motor) | Log loss en los escalones (hoy → motor) |
|---|---|---|---|
| 20 minutos o más | 77.6 → 75.6, +1.9 [−0.6, +4.4] | 0.6609 → 0.6539 | 0.5077 → 0.4990 |
| Titulares con 28 o más | 77.5 → 74.1, +3.4 [+0.3, +6.4] | 0.6638 → 0.6540 | 0.4888 → 0.4819 |

Qué pasó en esos 78 partidos (se miró después, sin cambiar nada):

- Hubo el doble de partidos cortados de lo que traen los escenarios: quedaron por debajo de su escenario más bajo el 4.6 %
  de los jugador-partido de 20 minutos o más y el 5.1 % de los titulares (deberían ser 2.5 %; en selección, 2.4 % a 3.0 %).
- La liga rebotó menos: 42.2 rebotes por equipo cada 48 minutos contra 43.2 en las semanas de selección (−2.4 %
  [−4.7 %, −0.2 %]); el acierto de triples subió de 35.5 % a 36.8 %, así que hubo menos tiros fallados. Los rebotes de
  los titulares quedaron 0.27 por debajo de la media del motor [−0.49, −0.04] (0.33 por debajo de la del modelo de hoy).
  Ningún modelo que tome sus tasas de partidos anteriores podía saberlo.
- Con los minutos reales, el tramo de 90 % a 97 % todavía promete 1.1 puntos de más [+0.0, +2.3]: de los 2 puntos de
  exceso, más o menos la mitad son minutos (partidos cortados) y la mitad conteos (rebotes).
- Ni sabiendo exactamente quién jugó desaparece (tramo de 90 % a 97 %: +2.2 [+0.9, +3.5]).

Queda abierto: de 80 % para arriba el motor promete unos 2 puntos de más en los no vistos (el modelo de hoy también, y
3 a 4 en los demás tramos). Puede ser una deriva de la temporada (en la segunda mitad de la selección esos tramos ya iban
en +1.2 a +1.6, sin intervalo claro) o azar de 78 partidos; con estos datos no se distingue. El mercado que falla cambió
de una ventana a la otra y las dos veces coincide con un cambio de toda la liga respecto de las semanas anteriores:
menos intentos de triple en las semanas de selección (−2.5 %), menos rebotes en las de los no vistos (−2.4 %). Apunta
más a que la liga cambia de unas semanas a otras que a una pieza rota del motor: las tasas de cada jugador vienen de
semanas anteriores y nada en el motor sigue el nivel reciente de la liga. Lo honesto es avisarlo en el dossier y volver
a medirlo con más partidos.

## 6. De dónde sale la mejora (corrige el informe anterior)

El informe anterior decía que la mejora en jugadores de menos de 20 minutos venía de tratar los minutos como
distribución. No es así. Se rehízo la cuenta paso a paso, cada paso contra el anterior, en las mismas filas:
modelo de hoy → su misma tasa con los minutos esperados del motor → la media del motor con la forma del modelo de hoy →
el motor con un solo escenario de minutos → el motor completo.

| No vistos, los ocho mercados | Minutos esperados | Tasa por minuto | Forma (conteos en vez de campana) | Escenarios de minutos | Total |
|---|---|---|---|---|---|
| Todos | −0.0086 [−0.0115, −0.0056] | −0.0003 [−0.0034, +0.0028] | −0.0010 [−0.0028, +0.0010] | −0.0014 [−0.0030, +0.0001] | −0.0112 |
| Menos de 20 minutos | −0.0158 [−0.0218, −0.0094] | +0.0005 [−0.0043, +0.0050] | −0.0044 [−0.0075, −0.0011] | −0.0018 [−0.0064, +0.0028] | −0.0215 |
| 20 minutos o más | −0.0056 [−0.0088, −0.0026] | −0.0006 [−0.0042, +0.0029] | +0.0005 [−0.0017, +0.0025] | −0.0012 [−0.0020, −0.0005] | −0.0070 |
| Titulares con 28 o más | −0.0047 [−0.0085, −0.0009] | −0.0044 [−0.0088, +0.0001] | 0.0000 [−0.0028, +0.0028] | −0.0007 [−0.0012, −0.0001] | −0.0098 |

| Selección, los ocho mercados | Minutos esperados | Tasa por minuto | Forma | Escenarios de minutos | Total |
|---|---|---|---|---|---|
| Todos | −0.0083 [−0.0112, −0.0054] | −0.0039 [−0.0062, −0.0015] | −0.0024 [−0.0039, −0.0009] | −0.0011 [−0.0024, +0.0001] | −0.0156 |
| Menos de 20 minutos | −0.0079 [−0.0161, +0.0001] | −0.0017 [−0.0064, +0.0027] | −0.0047 [−0.0079, −0.0015] | −0.0049 [−0.0095, −0.0002] | −0.0193 |
| 20 minutos o más | −0.0084 [−0.0114, −0.0056] | −0.0046 [−0.0070, −0.0021] | −0.0016 [−0.0032, +0.0001] | +0.0001 [−0.0005, +0.0007] | −0.0144 |

- La pieza que manda es la fórmula de minutos esperados (0.7 × lo reciente + 0.3 × la ventana, en vez de la media de los
  últimos 5). En los no vistos explica tres cuartas partes de la mejora (en titulares con 28 o más, la mitad); en
  selección, la mitad. El modelo de hoy se queda corto con los suplentes (en los no vistos juegan 1.2 minutos más de lo
  que espera; el motor, 0.8) y largo con los titulares (0.8 minutos menos de lo que espera; el motor, 0.2).
- En menos de 20 minutos, los escenarios de minutos explican una cuarta parte de la mejora en selección (−0.0049 de
  −0.0193) y menos de una décima en los no vistos (−0.0018 de −0.0215, sin intervalo claro). Ahí, en los no vistos: en
  rebotes, asistencias y triples (−0.0145) los escenarios aportan −0.0045 [−0.0074, −0.0016]; en puntos y combinadas
  (−0.0251) no aportan (−0.0005) y lo que ayuda es contar puntos como conteos en vez de una campana (−0.0066
  [−0.0113, −0.0017]). La lectura no depende de cómo se defina el grupo (con los minutos de hoy, con los del motor o con
  su promedio, los minutos esperados explican −0.0150 a −0.0158 en los no vistos).
- La tasa por minuto encogida hacia la posición ayudó en selección (−0.0039 [−0.0062, −0.0015]) y no en los no vistos
  (−0.0003): no está probada.
- Los escenarios de minutos casi no mueven el log loss. Lo que hacen es bajar el exceso de confianza de los «más de»: a
  70 % o más, todos los jugadores, sin escenarios el motor prometería 3.4 puntos de más en los no vistos (5.0 en
  selección) y con ellos 1.3 (1.8).

## 7. Abstención: igual que el modelo de hoy

El motor ya no da probabilidad con menos de 15 partidos desde que el jugador volvió de una ausencia (3 partidos o más
del equipo sin jugar) o cambió de rol; da la media y dice el motivo en palabras («volvió tras 4 partidos del equipo sin
jugar; lleva 6 partidos desde entonces y hacen falta 15: sin probabilidad»). Comprobado en la tabla guardada: los 266
jugador-partido no vistos (207 por ausencia, 59 por cambio de rol) en que la primera versión daba número y el modelo de
hoy no, ahora tienen 0 probabilidades en sus 6.163 filas y en sus 19.950 escalones, y media en todas; los 195 de
selección, igual. En los 191 partidos no queda ninguna fila en que un modelo dé probabilidad y el otro no. Jugador-partido
con probabilidad: 1.039 de 1.627 en los no vistos (64 %).

## 8. Si los valores típicos del archivo envejecen

Medido sin mirar resultados: las probabilidades de los 78 últimos partidos con valores típicos de distintas fechas,
contra los valores al día (en puntos de probabilidad, línea central):

| Valores medidos hasta | Media | 95 % de las líneas se mueve menos de | Máximo | Se mueven más de 1 punto |
|---|---|---|---|---|
| 2026-12-11 (los de esta medición) | 0.27 | 0.65 | 2.74 | 2.0 % |
| 2 semanas antes | 0.26 | 0.60 | 2.70 | 2.0 % |
| 4 semanas antes | 0.60 | 1.58 | 9.91 | 12.0 % |

En los escalones, parecido: 0.25, 0.30 y 0.54 de media. Las tasas por posición casi no cambian en 4 semanas (0.10 de
media, 0.49 como mucho); lo que se mueve son los escenarios de minutos, y la cifra de 4 semanas es de arranque de
temporada: ese día solo había 200 filas para medirlos. «4 semanas antes del corte del archivo» no se puede calcular (no
había ninguna fila). La regla para rehacerlos está en el diseño, sección 7: cada 2 semanas hasta tener 300 filas por
tramo, después cada mes.

Tercera vuelta: el archivo del repositorio quedó con los valores al día de esta tabla (medidos con los 423 partidos
guardados, el último del 2026-12-21). El dossier muestra esa fecha y avisa cuando pasan más de 28 días. Rehacerlos es
una orden más un commit hecho a mano.

## 9. Minutos, referencias simples y líneas reales

- Error medio de los minutos esperados, todos los que jugaron: 4.66 → 4.48 en los no vistos (4.58 → 4.42 en selección,
  4.61 → 4.44 en los 191). Con los minutos reales el log loss de rebotes bajaría de 0.631 a 0.555 (selección): casi todo
  lo que falta por predecir en estos mercados son los minutos.
- Media de la posición × sus minutos (no vistos, log loss): rebotes 0.7479, asistencias 0.7677, triples 0.6491. Muy por
  detrás de los otros tres (media simple 0.6548, 0.6286 y 0.5562; hoy 0.6486, 0.6273 y 0.5603; motor 0.6466, 0.6183 y 0.5522).
- Líneas reales de la casa: solo hay de 2 partidos del 2026-12-19, 118 filas con los dos modelos: 0.6920 → 0.7025
  (+0.0105 [−0.0102, +0.0286]). Con dos partidos no se puede decir nada.

## 10. Si se confirma quién juega (techos: en estos datos eso se supo después del partido)

Contra el motor sin esa información, 78 no vistos, con el motor de esta vuelta:

| | Error de minutos | Los ocho, líneas | Escalones: log loss | Escalones a 70 % o más: promete de más |
|---|---|---|---|---|
| Sin saber nada (el motor) | 4.48 | — | — | +1.3 |
| Lista de bajas guardada | 4.45 | −0.0004 [−0.0069, +0.0053] | +0.0040 [−0.0009, +0.0088] | +3.7 [+2.2, +5.0] |
| Lista exacta de quién jugó | 4.21 | −0.0101 [−0.0157, −0.0050] | −0.0068 [−0.0122, −0.0015] | +2.2 [+1.0, +3.5] |

- La lista de bajas guardada no mejora las líneas y empeora los escalones (en selección, igual: +3.2 [+2.0, +4.4] contra
  +0.4). Los minutos recientes de los presentes ya traen la ausencia; repartirla otra vez la cuenta doble. **Al conectar
  el motor no hay que pasarle esa lista.**
- Saber la rotación exacta sí ayuda (rebotes −0.0105 [−0.0154, −0.0058], asistencias −0.0057, puntos −0.0093; triples
  empata), pero eso no se conoce antes del partido: es el techo de lo que daría confirmar alineaciones.

Dónde podría sumar un motor de equipos (techos, selección, primera vuelta): el total real del equipo en esa estadística
baja el log loss de rebotes de 0.6306 a 0.6061, asistencias de 0.6135 a 0.5927 y triples de 0.5552 a 0.5265. El ritmo
real no cambia nada.

## 11. Probado y descartado (empate o peor en selección)

Tasas con más peso a lo reciente (vidas medias de 3 a 40 partidos y dos niveles); binomial negativa en rebotes,
asistencias, triples y libres; minutos que rinden más que proporcional; días seguidos y localía; paliza probable (por
diferencia de puntos y por la cuota del ganador de bwin); cuadrar las tasas con el total habitual del equipo; rival en
rebotes y asistencias; total y hándicap de la casa como entorno (solo hay 14 y 19 partidos con ese dato antes del corte);
tope de 20 partidos en vez de 40 (empate; con 40 hay más jugadores con probabilidad); 100 escenarios de minutos en vez de
20 (empate). Apagado después de ver los no vistos, por decisión del coordinador: el ajuste por rival en triples y puntos.

## 12. Lo que no está probado y límites

- Que le gane a la casa. No hay historia de cuotas de jugador; líneas reales, de 2 partidos.
- Que en titulares habituales prediga mejor que la media de la temporada: empata.
- Rebotes contra el modelo de hoy: empate en los no vistos.
- De 80 % para arriba promete unos 2 puntos de más en los no vistos, sobre todo en rebotes y en las combinadas que los
  llevan; y en jugadores de 20 minutos o más, 3 puntos en la zona de 62 % a 77 % de las líneas centrales (en puntos y
  combinadas).
- Triples de titulares: sus escalones de 70 % a 97 % prometieron 3.9 puntos de más en selección y 1.1 en los no vistos
  (2.8 [+0.6, +4.9] en los 191). No se diagnosticó mercado por mercado antes de la mirada (sección 5) y no se tocó.
- La tasa encogida hacia la posición: mejoró en selección y no en los no vistos.
- La tabla de la sección 2 lleva una decisión (rival apagado) tomada después de ver los no vistos. Los no vistos se
  miraron dos veces en total (una por vuelta) y cada vez se describieron después sin cambiar el motor.
- Las poblaciones «20 o más» y «titular con 28 o más» se definieron con los minutos del modelo de hoy. Con los del motor
  cambian de lado 72 de 995 jugador-partido de titulares (7 %).
- Las líneas centrales son las del modelo de hoy y sus vecinas, no las de la casa. Los escalones son los niveles que
  vende la casa, sin sus cuotas.
- El tope de 40 partidos: ningún equipo llevaba más de 30.
- No se midió el error en toda la distribución (CRPS): el modelo de hoy no la entrega.
- No se hizo: rebotes como parte de los rebotes disponibles (habría ayudado a leer la caída de rebotes de la liga solo
  si se supiera antes cuánto se va a fallar), asistencias como parte de los tiros anotados del equipo, la regresión «con
  y sin el compañero», un escenario explícito de partido cortado, mercados por cuarto y mitad, zonas de tiro, y un
  factor de la liga reciente por pieza (lo que la liga rebotea o intenta de tres en las últimas semanas contra las
  anteriores), que es la idea que sale de la sección 5 y no está probada (su prueba ya está escrita: sección 16).
- De la conexión con el dossier: lo que no está probado está en la sección 15.4.
- Variantes probadas: unas 1.100 combinaciones de rejilla para tasas y minutos y unas 50 variantes de modelo en la
  primera vuelta, todas antes del corte; en la segunda, una (100 escenarios).

## 13. Lo que la casa vende y el motor no cubre

Puntos del jugador en el primer cuarto, robos, tapones, robos + tapones y doble-doble. Los escalones «N o más» de los
ocho mercados sí los responde el motor (función `rungs` de la conexión, probada con dos capturas reales de la casa),
pero todavía no salen en el dossier.

## 14. Cómo reproducir

El archivo de parámetros del repositorio ya tiene los valores típicos al día. Las tablas de las secciones 1 a 10 se
hicieron con los del corte 2026-12-11: primero hay que armar una copia del archivo con esos valores (la primera orden los
imprime, idénticos a los de la medición; se pegan en una copia de `config/sports/nba_players.toml`, aquí `medicion.toml`).
`<carpeta>` es la que tiene `gold.db`, `silver.db` y `odds.db` de NBA.

```
python tools/nba_player_check.py --data <carpeta> --typical --cut "2026-12-11 00:30"
python tools/nba_player_check.py --data <carpeta> --params medicion.toml --jobs 2 --cache <carpeta de caché> --out tabla.pkl
python tools/nba_player_check.py --data <carpeta> --params medicion.toml --cache <carpeta de caché> --only-selection     # sin mirar los no vistos
python tools/nba_player_check.py --data <carpeta> --params medicion.toml --cache <carpeta de caché> --scenario lineup    # techo: quién jugó
python tools/nba_player_check.py --data <carpeta> --params medicion.toml --cache <carpeta de caché> --scenario absences  # lista de bajas guardada
python tools/nba_player_check.py --data <carpeta> --typical --cut <fecha>      # valores típicos al día, para pegar en el .toml
python -m pytest -q tests/test_nba_player_engine.py tests/test_nba_player_engine_math.py tests/test_nba_player_engine_rival.py tests/test_nba_player_engine_check.py
python -m pytest -q tests/test_player_bridge.py tests/test_nba_player_bridge.py      # la conexión con el dossier
```

La segunda orden imprime, para selección, no vistos y todo: la tabla por mercado con puntos y combinadas como un solo
resultado, la comparación con la media de la temporada por minutos, los «más de» y los «menos de» por población, los
cortes por minutos y los escalones por tramo. La primera corrida tarda unos 20 minutos con 2 procesos (lo lento es el
modelo de hoy, que ahora también responde cada escalón); con `--cache`, las siguientes tardan unos 2 minutos. Las
secciones 5 (diagnóstico), 6 (de dónde sale la mejora), 8 y 10, los escalones por mercado de la sección 4, la medición
sin posición y el antes y después de la sección 15 salen de guiones de trabajo que leen la tabla guardada o arman el
dossier sin red; no están en el repositorio.

## 15. Conectado al dossier (tercera vuelta)

El motor entra al dossier de NBA por una pieza común con NHL (diseño, sección 9). La versión del deporte sigue siendo
`nba-simple-v3`. Cada línea de jugador y cada jugador de la tabla dicen en la columna «Modelo usado» qué modelo hizo sus
números, y en el JSON por qué (`why`).

### 15.1 Con los datos de hoy no cambia ningún número

El motor solo lleva a un jugador si conoce su posición, y Gold en `main` todavía no trae la columna (`position_role`,
de la rama de datos). Con los datos tal como están guardados hoy, en los tres partidos de la sección 15.2:

- El JSON del dossier es idéntico al de `main` (comparado con el de la mañana del 2026-12-23, antes de la fase 1 de la
  sección 10) salvo los campos nuevos (`player_id`, `model_name`, `why` y
  `meta.player_models`).
- Todas las filas dicen `nba-simple-v3`, y su `why`: «Se usó el modelo simple (nba-simple-v3): el motor de jugadores no
  conoce la posición de este jugador (sin ella sus rebotes salen sesgados: altos en bases y escoltas, bajos en pívots).»
- El resumen gana la columna «Modelo usado» en las dos tablas de jugador y una alerta: «Motor de jugadores
  (nba-jugadores-v1) sin usar en este archivo: estos datos no traen la posición de los jugadores (columna
  `position_role`) y sin ella los rebotes del motor salen sesgados: altos en bases y escoltas, bajos en pívots. Las
  filas de jugador usan el modelo simple (nba-simple-v3).»

- Desde la fase 1 de la sección 10 cada selección tiene una columna «Cálculo». En las de jugador dice «jugador
  (respaldo)» y la leyenda da el motivo: «modelo simple de respaldo: el motor de jugadores no conoce la posición de este
  jugador (…)». Con el motor en marcha dice «jugador (motor)» y la leyenda lo explica una sola vez. Es texto: ningún
  número cambia por eso.

Por qué la regla. Es del autor de la conexión, no del coordinador; la tabla completa está en el diseño, sección 8. Sin
posición el motor acerca a todos a la media de la liga, y en rebotes eso sube a los bases y escoltas y baja a los
pívots:

| «Más de» de rebotes en la línea central: promete de más (puntos) | Motor sin posición | Motor con posición | Modelo de hoy |
|---|---|---|---|
| Bases y escoltas, no vistos | +5.6 [+1.8, +9.5] | +1.0 | +0.9 |
| Bases y escoltas, selección | +8.9 [+5.6, +12.1] | +3.3 | +4.3 |
| Ala-pívots y pívots, no vistos | −4.4 [−8.8, −0.3] | +0.7 | +1.3 |
| Ala-pívots y pívots, selección | −10.8 [−14.7, −6.9] | −4.8 | −3.9 |

El log loss de los ocho mercados juntos no lo delataba (sin posición contra con posición, no vistos: +0.0004
[−0.0006, +0.0015]). Lo destapó una fila del antes y después: Trae Young, más de 2.5 rebotes, pasaba de 39.2 % a 56.2 %
con el motor sin posición (la casa sin margen, 44.3 %; en la temporada lo hizo 11 veces de 27). Con su posición queda
en 51.0 %.

### 15.2 Con la posición: antes y después en tres partidos guardados

«Antes» es el código de `main` de la mañana del 2026-12-23 (antes de la fase 1 de la sección 10, que no cambió ninguna
probabilidad). «Después» es esta rama con la columna `position_role` puesta en las filas de jugador como
la arma la rama de datos (la posición de Silver, por partido y jugador). Mismas cuotas guardadas, mismos datos, misma
hora. Los dos primeros partidos son los únicos con cuotas de jugador guardadas; el tercero usa las cuotas que capturó el
coordinador el 2026-12-23, antes de jugarse. Esto enseña qué cambia, no quién acierta.

| | Wizards – Knicks (19/12) | Hornets – Trail Blazers (19/12) | Hawks – Pistons (cuotas del 23/12) |
|---|---|---|---|
| Líneas de jugador, antes y después | 86 y 86 | 75 y 75 | 74 y 74 |
| Aparecen, desaparecen, ganan o pierden la probabilidad | 0 | 0 | 0 |
| Con línea, cuota, aciertos o motivo distintos | 0 | 0 | 0 |
| Líneas con probabilidad | 78 | 55 | 50 |
| Cambio de la probabilidad: media / mediana / máximo (puntos) | 5.6 / 3.8 / 15.4 | 6.5 / 6.5 / 16.8 | 5.7 / 5.7 / 17.2 |
| Cambian más de 5 puntos / más de 10 | 31 / 16 | 31 / 12 | 26 / 8 |
| Suben / bajan | 23 / 55 | 15 / 40 | 22 / 28 |
| Cruzan el 50 % | 26 | 13 | 9 |
| Líneas a 70 % o más, antes → después | 1 → 0 | 0 → 0 | 1 → 0 |
| Líneas entre 62 % y 77 %, antes → después | 5 → 2 | 3 → 0 | 3 → 0 |
| Partidos en que se apoya cada línea (mediana) | 15 → 26 | 15 → 25 | 15 → 27 |
| Ancho medio del intervalo de la probabilidad (puntos) | 32 → 22 | 33 → 22 | 32 → 21 |
| Selecciones de jugador; con la marca CANDIDATA | 78; 60 → 60 | 55; 39 → 39 | 50; 38 → 38 |
| Selecciones que cambian de columna | 0 | 0 | 0 |
| Candidatas que cambian entre mostrada y oculta | 4 de jugador y 1 de equipo | 2 de jugador | 0 |
| Jugadores que cruzan los 28 minutos de la marca | ninguno | ninguno | John Collins (28.1 → 27.4), hoy sin líneas |
| Tamaño del resumen en bytes (límite 60.000) | 39.917 → 44.456 | 37.036 → 41.207 | 34.313 → 38.454 |
| Tiempo de armar un dossier, 3 corridas (segundos) | 4.4 a 4.8 → 4.6 a 4.7 | 3.8 a 4.0 → 4.4 a 5.0 | 4.0 a 4.3 → 4.4 a 5.1 |
| De ese tiempo, el motor de jugadores | 0.3 | 0.3 | 0.2 a 0.3 |

- Todas las líneas y todos los jugadores de la tabla salen con el motor (posición conocida de los 42, 37 y 39 jugadores
  con filas en cada partido). Ningún número distinto entre la tabla de jugadores y la de líneas. Ninguna probabilidad fuera de
  5 % a 95 %, ni antes ni después.
- Los cambios mayores. Wizards – Knicks: Mikal Bridges puntos + asistencias más de 17.5, 52.6 % → 37.2 %; Landry Shamet
  puntos + rebotes más de 14.5, 60.2 % → 44.9 %; AJ Dybantsa rebotes + asistencias más de 10.5, 58.7 % → 43.4 %. Hornets –
  Trail Blazers: Deni Avdija puntos + rebotes más de 32.5, 61.5 % → 44.6 %; rebotes más de 7.5, 59.7 % → 45.4 %. Hawks –
  Pistons: Corey Kispert rebotes más de 3.5, 65.3 % → 48.1 %; Zuby Ejiofor puntos más de 7.5, 54.8 % → 39.8 %; Daniss
  Jenkins rebotes más de 3.5, 32.6 % → 44.3 %.
- Las dos líneas que estaban en 70 % o más dejan de estarlo: Alex Sarr triples más de 0.5, 72.7 % → 66.6 % (la casa sin
  margen, 62.8 %; cuota 1.48), y Corey Kispert rebotes + asistencias más de 4.5, 70.9 % → 58.3 % (54.8 %; cuota 1.70).
  En las líneas centrales casi nada llega a 70 %: esa zona está en los escalones «N o más», que todavía no salen en el
  dossier.
- Candidatas que cambian entre mostrada y oculta (el tope de candidatas mostradas es uno solo para equipos y jugadores y
  se llena de mejor a peor resultado medio esperado, que depende de la probabilidad). Wizards – Knicks: salen Trae Young
  asistencias más de 8.5 y Kyshawn George puntos más de 14.5; entran Trae Young puntos + rebotes más de 18.5, Kyshawn
  George triples más de 1.5 y el hándicap Wizards +6.5. Hornets – Trail Blazers: sale Deni Avdija rebotes más de 7.5 y
  entra Donovan Clingan puntos más de 10.5.
- La probabilidad del motor queda más cerca de la de la casa sin margen que la del modelo de hoy: distancia media 6.5
  → 4.6, 6.1 → 4.6 y 7.5 → 5.9 puntos. Es solo una descripción: no dice quién acierta ni prueba valor.

### 15.3 Lo que el dossier dice del motor

- Cabecera: «Versión del modelo: nba-simple-v3; jugadores: nba-jugadores-v1».
- «De dónde sale cada dato»: «Valores típicos del motor de jugadores (ritmos por posición y escenarios de minutos)»,
  con la fecha hasta la que se midieron («medidos con partidos hasta el 21/12/2026 (hace 2 días)»). Con más de 28 días,
  una alerta que pide volver a medirlos.
- Sección 9: un párrafo que dice qué modelo hace cada número y cómo, y un párrafo fijo de cautelas: en titulares
  habituales acierta lo mismo que la media de la temporada; de 80 % para arriba promete unos 2 puntos de más, sobre todo
  en rebotes y en las combinadas que los llevan; falta revisar triples de titulares con más partidos; no usa noticias ni
  la lista de bajas; no se ha comparado con las cuotas de la casa y nada de esto prueba valor.
- Si el motor falla entero, el dossier sale con los números de hoy y un aviso con el motivo.

### 15.4 Lo que no está probado de la conexión

- Con los valores típicos al día no hay medición de acierto: los 78 partidos no vistos ya están dentro de esos valores.
  Lo medido, sin mirar resultados, es cuánto mueven las probabilidades: 0.27 puntos de media, menos de 0.65 en el 95 % de
  las líneas (sección 8).
- El motor conectado se vio en tres partidos. Eso enseña qué cambia en el dossier; el acierto es el de las secciones 1
  a 6, medido con el motor suelto en las mismas líneas. En los dos partidos del 19/12 los valores típicos al día ya
  incluyen esos mismos partidos.
- Que la columna `position_role` llegue a Gold y a la base externa como la arma la rama de datos. Las pruebas usan datos
  de mentira con esa columna y sin ella; el antes y después la tomó de Silver, igual que esa rama.
- Que el intervalo de la probabilidad cubra lo que dice. Se estrecha (de 32 a 22 puntos de ancho) porque el motor se
  apoya en más partidos; no se midió cuántas veces el resultado cae dentro.
- Los escalones «N o más» no salen en el dossier. La función que los responde está probada con dos capturas reales, sin
  resultados: su calibración es la de la sección 4.
- La marca CANDIDATA con los minutos del motor: en el recorrido cambia de lado a 72 de 995 jugador-partido de titulares
  (7 %); en los tres partidos, a un jugador sin líneas.
- Que le gane a la casa: sigue sin poder comprobarse.

## 16. Pendiente: factor de la liga reciente, con su prueba escrita antes de construirlo

La idea (sección 5): las dos veces que un mercado prometió de más en los escalones altos coincidió con un cambio de toda
la liga respecto de las semanas de donde salen las tasas de cada jugador (menos intentos de triple en las semanas de
selección, menos rebotes en las de los no vistos). Un factor por pieza que siga el nivel reciente de la liga podría
corregirlo. No está construido ni probado.

La prueba que decidirá si entra la fijó el coordinador el 2026-12-23, antes de construir nada:

- Qué se mira: los escalones «N o más» de triples y de rebotes en que el motor dice entre 70 % y 97 %.
- De quién: titulares habituales (titular con 28 minutos esperados o más, como en todo este informe).
- Con qué partidos: solo los jugados después del 2026-12-23. Los 191 de este informe ya no sirven: se miraron.
- Cuántas veces: una sola mirada.

Lo que añade el autor para que se pueda ejecutar sin decidir nada después, con las reglas de siempre: el factor y sus
valores se eligen solo con partidos hasta el 2026-12-23; se comparan el motor de hoy y el motor con el factor en los
mismos escalones, con lo que dice menos lo que pasa y con el log loss, e intervalo del 90 % remuestreando partidos
enteros; entra solo si mejora con un intervalo que excluye el cero, y si empata se queda el motor de hoy, que es más
simple. Con 78 partidos el intervalo de esos escalones fue de unos ±3 puntos: conviene no mirar con menos de 80 partidos
nuevos.

## Añadido del 2026-12-28: el «menos de», mercado por mercado

Mismas predicciones guardadas del motor, jugadores de 20 minutos o más; «promete de más» en puntos, intervalo del 90 % por partidos.

| El motor da al «menos de» | Mercados | Selección: dice → pasa | Promete de más | 78 no vistos: dice → pasa | Promete de más |
|---|---|---|---|---|---|
| 50 % a 62 % | Asistencias, rebotes y su suma | 56,1 → 54,1 (2.262) | +2,0 [−0,2; +4,4] | 56,1 → 58,1 (1.659) | −2,1 [−4,4; +0,5] |
| 62 % a 77 % | Asistencias, rebotes y su suma | 68,5 → 69,3 (2.542) | −0,7 [−2,6; +1,4] | 68,3 → 68,6 (1.706) | −0,3 [−2,6; +2,2] |
| 50 % a 62 % | Puntos y sus combinadas | 55,9 → 54,3 (6.428) | +1,7 [−0,7; +4,0] | 55,9 → 54,7 (4.464) | +1,2 [−1,6; +4,2] |
| 62 % a 77 % | Puntos y sus combinadas | 66,1 → 67,1 (2.539) | −1,0 [−4,5; +2,7] | 66,3 → 62,9 (1.889) | +3,5 [−0,8; +7,9] |
| 62 % a 77 % | Triples | 69,9 → 71,1 (640) | −1,2 [−4,0; +1,4] | 69,7 → 64,1 (440) | +5,6 [+2,0; +9,6] |

Con esa tabla la app empezó por asistencias, rebotes y rebotes + asistencias. El mismo día se midieron 41 partidos más
nuevos (del 22 al 27 de diciembre, que no se habían usado para nada) y el fallo de los otros no se repitió: puntos y
combinadas 65,5 → 65,7 (1.220 filas), triples 69,6 → 71,4 (231). Las tres ventanas juntas, 232 partidos, 20 minutos o más:

| Mercados | 50 % a 62 %: dice → pasa | Promete de más | 62 % a 77 %: dice → pasa | Promete de más |
|---|---|---|---|---|
| Asistencias, rebotes y su suma | 56,1 → 56,3 (4.759) | −0,1 [−1,7; +1,4] | 68,5 → 69,5 (5.271) | −1,0 [−2,4; +0,4] |
| Puntos y sus combinadas | 55,7 → 54,3 (12.568) | +1,4 [−0,3; +3,1] | 66,1 → 65,4 (5.648) | +0,7 [−1,6; +3,0] |
| Triples | 56,2 → 58,0 (774) | −1,8 [−4,3; +0,8] | 69,8 → 68,8 (1.311) | +1,0 [−1,1; +3,1] |

Por eso ahora se evalúan los ocho (`both_sides` en `config/sports/nba.toml`). La primera tanda de 113 partidos es la misma con
la que se eligió el motor; las otras dos, no.

Margen de la casa en los dos partidos con cuotas guardadas: 6,8 % a 6,9 %, por debajo del tope de CANDIDATA (8 %). En el partido
de referencia (4812569) entran 29 filas nuevas, 28 de ellas con cuota entre 1,65 y 2,35 y ninguna entre 1,30 y 1,60; las 104
anteriores conservan sus números. Es una medida de calibración, no de ganancia contra la casa.

## Añadido del 2026-12-28: titular o suplente inesperado (probado, sin conectar)

Regla probada: cuando el jugador sale en un papel distinto al de sus últimos 5 partidos (diferencia de 0,6 o más), sumar o
quitar minutos según lo que pasó antes del 11 de diciembre (8,0 minutos al subir a titular, 3,5 al bajar a suplente).

| Cambio | Ventana | Casos | Log loss contra hoy | Hoy dice | Con la regla | Pasa |
|---|---|---|---|---|---|---|
| Sube a titular | selección | 81 | −0,1381 [−0,1923; −0,0839] | 42,9 | 63,2 | 65,6 |
| Sube a titular | posteriores | 93 | +0,0040 [−0,0545; +0,0641] | 43,2 | 62,9 | 53,2 |
| Baja a suplente | selección | 44 | −0,0217 [−0,0478; +0,0044] | 43,6 | 36,0 | 32,8 |
| Baja a suplente | posteriores | 34 | −0,0304 [−0,0609; +0,0014] | 43,3 | 35,6 | 31,7 |

La mejora al subir a titular no se repitió: la dirección es buena (hoy la app se queda corta), pero el tamaño salió la mitad.
No se eligió otro tamaño mirando los posteriores. Queda para repetir con partidos nuevos; hoy la app no muestra este escenario.
