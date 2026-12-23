# Motor de equipos de NHL: lo medido

Motor `nhl-equipos-v1`, rama `nhl-equipos`. No está conectado a la app. Todo sale de partidos ya jugados, analizados como
si faltara por jugarlos: cada uno solo con partidos anteriores.

«Error» es el error logarítmico de apostar a más/menos en líneas cercanas a lo esperado: castiga decir 80 % a algo que
no pasa. Menos es mejor; 0.693 es lo que saca quien dice siempre 50 %. Entre corchetes, el intervalo del 90 %
remuestreando partidos enteros: si no cruza el cero, la diferencia no se explica por azar.

## En corto

Partidos no vistos al elegir el modelo: 137 (del 4 al 21 de diciembre de 2026 en hora UTC; en Colombia, las noches del
3 al 20).

| Mercado | Antes (promedio de la liga) | Motor | Diferencia | |
|---|---|---|---|---|
| Tiros a puerta por equipo | 0.7397 | 0.6826 | −0.0570 [−0.0830, −0.0322] | mejora |
| Atajadas del portero titular | 0.7108 | 0.6745 | −0.0363 [−0.0554, −0.0170] | mejora |
| Intentos de tiro por equipo | 0.7032 | 0.6569 | −0.0463 [−0.0741, −0.0177] | mejora |
| Tiros a puerta, 1.er periodo | 0.6581 | 0.6251 | −0.0330 [−0.0446, −0.0218] | mejora |
| Tiros a puerta, 2.º periodo | 0.6545 | 0.6299 | −0.0246 [−0.0373, −0.0122] | mejora |
| Tiros a puerta, 3.er periodo | 0.6286 | 0.6296 | +0.0010 [−0.0108, +0.0125] | empate |
| Quién gana el periodo (los tres periodos) | 0.6329 | 0.6237 | −0.0092 [−0.0154, −0.0028] | mejora |
| Goles de un equipo en el periodo | 0.6194 | 0.6143 | −0.0052 [−0.0105, +0.0002] | empate |
| Total de goles del periodo | 0.5589 | 0.5625 | +0.0036 [−0.0009, +0.0080] | empate |
| Superioridades por equipo | 0.5420 | 0.5341 | −0.0079 [−0.0237, +0.0078] | empate |

- **Tiros a puerta y atajadas (la prioridad): el motor predice mejor que el promedio de la liga**, que es lo único que
  había. Lo esperado se equivoca en 5.14 tiros por equipo en vez de 5.52, y en 5.75 atajadas en vez de 6.00.
- **Atajadas, aviso:** en las tres líneas del centro, un método más simple (el promedio de producción aplicado a las
  atajadas del equipo) empató al elegir y fue algo mejor en los no vistos (+0.0088 [+0.0035, +0.0141]). El motor gana
  en la curva entera, que es lo que pesa en las líneas bajas. No se cambió después de mirar. Detalle abajo.
- **Periodos:** mejora en los tiros del primer y segundo periodo y en quién gana cada periodo. En el total de goles
  del periodo y en los tiros del tercero, el promedio de la liga es igual de bueno.
- **Goles del partido:** el motor devuelve los de producción, sin tocar. Nada de lo probado los mejoró.
- **No está probado que le gane a la casa.** En el ganador del partido, el precio sin margen de la casa predice mejor
  que producción (+0.0217 [+0.0052, +0.0380] en los 137; +0.0196 [+0.0092, +0.0300] en los 333).
- **Aviso sobre los porcentajes:** en las selecciones de 62 % a 77 % de tiros a puerta, en los no vistos el motor dijo
  64.8 % y pasó 59.4 %. Con los 333 partidos: 64.8 % y 63.7 %. Detalle abajo.

## Cómo se midió

- 584 partidos de temporada regular (29 de septiembre a 21 de diciembre de 2026). Cuentan los 333 en que los dos
  equipos tenían 15 o más partidos previos. Las fechas de este informe van en hora UTC: un partido de la noche del 3
  de diciembre en Colombia cuenta como del 4.
- Los primeros 196 (hasta el 3 de diciembre) sirvieron para elegir: qué método, qué valores. Los últimos 137 no se
  miraron hasta tener el motor cerrado. El motor que se entrega es exactamente el que se cerró antes de mirarlos.
- Cada partido se predice con lo jugado antes del primer partido de ese día.
- En atajadas y en goles se usa el portero que de verdad salió de titular. En la app habrá que confirmarlo o tomar el
  escenario del más probable; para las atajadas cambia poco (ver «Atajadas»).
- Líneas: tiros a puerta y atajadas, lo esperado redondeado a x.5 y dos por encima y por debajo; intentos, cuatro por
  encima y por debajo; superioridades 1.5 a 4.5; goles del periodo 0.5, 1.5 y 2.5; por equipo 0.5 y 1.5.
- «Antes» es el promedio de la liga con ventaja de local, porque hoy la app no tiene modelo para estos mercados.
- Se probaron unas 500 variantes. Todas se eligieron o se descartaron con los primeros 196.

## Las tres partes

| Mercado | Selección (196) | No vistos (137) | Todos (333) |
|---|---|---|---|
| Tiros a puerta por equipo | −0.0275 [−0.0430, −0.0131] | −0.0570 [−0.0830, −0.0322] | −0.0396 [−0.0536, −0.0262] |
| Intentos de tiro | −0.0281 [−0.0465, −0.0104] | −0.0463 [−0.0741, −0.0177] | −0.0356 [−0.0515, −0.0202] |
| Atajadas del titular | −0.0108 [−0.0223, +0.0005] | −0.0363 [−0.0554, −0.0170] | −0.0213 [−0.0320, −0.0110] |
| Tiros por periodo (los tres) | −0.0081 [−0.0129, −0.0037] | −0.0189 [−0.0272, −0.0112] | −0.0126 [−0.0169, −0.0083] |
| Tiros, 1.er periodo | −0.0237 [−0.0323, −0.0153] | −0.0330 [−0.0446, −0.0218] | −0.0275 [−0.0344, −0.0207] |
| Tiros, 2.º periodo | −0.0042 [−0.0129, +0.0042] | −0.0246 [−0.0373, −0.0122] | −0.0126 [−0.0200, −0.0054] |
| Tiros, 3.er periodo | +0.0035 [−0.0042, +0.0112] | +0.0010 [−0.0108, +0.0125] | +0.0024 [−0.0041, +0.0090] |
| Goles por periodo (todo junto) | −0.0031 [−0.0066, +0.0004] | −0.0038 [−0.0082, +0.0008] | −0.0034 [−0.0061, −0.0007] |
| Superioridades | −0.0111 [−0.0202, −0.0017] | −0.0079 [−0.0237, +0.0078] | −0.0098 [−0.0178, −0.0015] |

Diferencia motor − promedio de la liga. Filas en los no vistos: 822 por mercado de tiros y atajadas (137 partidos × 2
equipos × 3 líneas), 2466 en tiros por periodo, 4110 en goles por periodo, 1096 en superioridades.

Goles por periodo, uno por uno, en los no vistos:

| | 1.er periodo | 2.º periodo | 3.er periodo |
|---|---|---|---|
| Quién gana el periodo | −0.0079 [−0.0176, +0.0018] | −0.0127 [−0.0228, −0.0022] | −0.0071 [−0.0184, +0.0038] |
| Goles de un equipo | −0.0053 [−0.0141, +0.0036] | −0.0098 [−0.0190, −0.0005] | −0.0004 [−0.0113, +0.0106] |
| Total de goles | +0.0016 [−0.0062, +0.0094] | +0.0034 [−0.0051, +0.0119] | +0.0057 [−0.0021, +0.0133] |

## Cuánto se equivoca lo esperado

Sin líneas: distancia media entre lo esperado y lo que pasó, en los no vistos.

| | Promedio de la liga | Motor | Diferencia |
|---|---|---|---|
| Tiros a puerta por equipo | 5.522 | 5.142 | −0.381 [−0.549, −0.211] |
| Intentos de tiro por equipo | 9.127 | 8.583 | −0.544 [−0.909, −0.170] |
| Atajadas del titular | 6.004 | 5.749 | −0.255 [−0.403, −0.105] |
| Tiros a puerta en un periodo | 2.817 | 2.728 | −0.090 [−0.127, −0.053] |
| Superioridades por equipo | 1.134 | 1.127 | −0.007 [−0.051, +0.037] |

El hockey es ruidoso: aun con el motor, los tiros de un equipo se alejan unos 5 de lo esperado. La mejora es real pero
pequeña frente a ese ruido.

## ¿Se cumplen los porcentajes?

Selecciones del lado más probable entre 62 % y 77 % (cuotas de 1.30 a 1.60).

| Mercado | No vistos: dice | pasa | Selecciones | Todos: dice | pasa | Selecciones |
|---|---|---|---|---|---|---|
| Tiros a puerta | 64.8 % | 59.4 % | 426 | 64.8 % | 63.7 % | 1032 |
| Atajadas | 65.0 % | 62.6 % | 441 | 64.9 % | 62.6 % | 1087 |
| Intentos de tiro | 66.0 % | 66.2 % | 548 | 66.0 % | 65.4 % | 1330 |
| Tiros por periodo | 71.9 % | 71.4 % | 1471 | 71.9 % | 71.9 % | 3575 |
| Goles por periodo | 68.7 % | 69.0 % | 2502 | 68.5 % | 69.0 % | 6266 |
| Superioridades | 70.2 % | 74.2 % | 333 | 69.3 % | 71.3 % | 820 |

- **Tiros a puerta:** en los no vistos el motor se pasó de confiado: 5.4 puntos [2.5, 8.2]. En la primera parte había
  quedado 1.9 puntos corto (64.8 % dicho, 66.7 % pasó), y con todo junto la diferencia es de 1.1 puntos [−0.9, 3.1]. En
  la primera mitad de diciembre los tiros salieron mucho más dispersos que antes (error de lo esperado: 4.08 del 31
  de octubre al 15 de noviembre, 4.64 del 16 de noviembre al 3 de diciembre, 5.37 del 4 al 12 de diciembre y 4.90 del
  13 al 21). Se probó ensanchar la curva con los 333 partidos: no lo arregla (pasaría a decir 64.4 % contra 60.9 %).
  No hay forma de saber con estos datos si diciembre fue una racha o es lo normal.
- **Atajadas:** el motor dice unos 2.3 puntos de más [0.5, 4.0] con los 333, y lo mismo en cada parte. Las noches de
  muchas atajadas pasan algo más de lo que el motor cree.
- **El promedio de la liga está mucho peor** en la misma banda: tiros a puerta dice 68.2 % y pasa 57.4 %; atajadas,
  67.7 % y 58.6 % (los 333).
- Intentos y periodos: lo que dice coincide con lo que pasa. Superioridades: pasa 2 puntos más de lo que dice con los
  333 [−0.3, 4.5], dentro del azar.

Por tramos, en los no vistos (dice → pasa, número de casos; tramos con 90 casos o más):

- Tiros a puerta: 35 % → 41 % (274), 47 % → 51 % (184), 53 % → 55 % (124), 63 % → 60 % (240).
- Atajadas: 37 % → 41 % (258), 47 % → 50 % (108), 52 % → 55 % (182), 65 % → 64 % (274).
- Tiros por periodo: 26 % → 27 % (766), 46 % → 48 % (624), 52 % → 48 % (198), 68 % → 68 % (349), 73 % → 73 % (473).
- Goles por periodo: 18 % → 18 % (98), 26 % → 28 % (997), 34 % → 33 % (1170), 44 % → 48 % (229), 56 % → 59 % (412),
  64 % → 65 % (693), 72 % → 72 % (103), 86 % → 88 % (408).
- Superioridades: 12 % → 14 % (327), 25 % → 21 % (130), 35 % → 33 % (114), 45 % → 52 % (93), 55 % → 54 % (116),
  65 % → 63 % (75), 76 % → 78 % (138), 83 % → 81 % (103).

## Atajadas: lo que hay que saber antes de usarlas

- **Quién sale de portero casi no mueve las atajadas esperadas.** El % de atajadas de cada portero, acercado a la
  liga, queda entre 88.3 % y 89.9 %: unas 0.2 atajadas arriba o abajo en los casos extremos. Usarlo mejora muy poco
  (−0.0032 [−0.0063, −0.0002] en la selección; −0.0043 [−0.0096, +0.0010] en los no vistos). Lo que mueve las atajadas
  es cuánto tira el rival. El escenario por portero existe, como pediste, pero los escenarios salen casi iguales.
- **El riesgo de que cambien al titular sí importa.** Pasa en el 6.2 % de los partidos (72 de 1168) y entonces ataja
  la mitad (12.2 contra 24.4). El motor lo cuenta aparte. Describir así toda la curva es mejor que una sola campana:
  −0.062 [−0.107, −0.021] en la selección y −0.100 [−0.183, −0.027] en los no vistos. Esto pesa en las líneas bajas.
- **En las tres líneas del centro, un método más simple empató o ganó.** El método directo (el promedio de producción
  aplicado a las atajadas del equipo) empató en la selección (−0.0013 [−0.0055, +0.0029] a favor del motor) y ganó en
  los no vistos (+0.0088 [+0.0035, +0.0141] en contra del motor). La causa es de nivel, no de método: el directo
  predice las atajadas del equipo entero, suplente incluido, y por eso apunta 0.6 más alto; en diciembre los titulares
  que jugaron entero atajaron más de lo esperado y ese sesgo le favoreció. Con el mismo nivel los dos empatan
  (+0.0017 [−0.0042, +0.0078]). En diciembre cambiaron al titular el doble que antes (9.1 % contra 4.3 %).
- No hay cuotas guardadas de atajadas ni de tiros de equipo: no se sabe si Kambi las ofrece ni a qué líneas.

## Goles del partido: producción contra la liga y contra la casa

El motor devuelve el modelo de producción (`nhl-simple-v4`). Diferencia producción − promedio de la liga:

| Mercado | No vistos (137) | Todos (333) |
|---|---|---|
| Ganador con prórroga y penales | −0.0346 [−0.0616, −0.0070] | −0.0218 [−0.0381, −0.0049] |
| Tres vías a 60 minutos | −0.0296 [−0.0478, −0.0111] | −0.0222 [−0.0329, −0.0111] |
| Hándicap (±1.5 y ±2.5) | −0.0308 [−0.0509, −0.0103] | −0.0251 [−0.0373, −0.0131] |
| Goles del local (1.5 a 4.5) | +0.0038 [−0.0133, +0.0220] | −0.0126 [−0.0227, −0.0028] |
| Goles del visitante (1.5 a 4.5) | −0.0281 [−0.0461, −0.0095] | −0.0134 [−0.0242, −0.0027] |
| Total a 60 minutos (4.5 a 7.5) | +0.0096 [−0.0067, +0.0265] | +0.0059 [−0.0045, +0.0161] |
| Total con prórroga, en las líneas de la casa (109 partidos, 156 filas) | +0.0356 [+0.0108, +0.0609] | — |

Producción sabe quién es mejor (ganador, hándicap), pero en el total de goles no mejora al promedio de la liga, y en
las líneas que puso la casa fue peor.

Contra el precio sin margen de la casa de referencia (bwin, último precio). Positivo = la casa predice mejor:

| Mercado | Partidos | Casa | Producción | Diferencia |
|---|---|---|---|---|
| Ganador, no vistos | 137 | 0.6361 | 0.6578 | +0.0217 [+0.0052, +0.0380] |
| Ganador, todos | 333 | 0.6543 | 0.6738 | +0.0196 [+0.0092, +0.0300] |
| Hándicap | 121 (359 filas) | 0.5650 | 0.5800 | +0.0150 [−0.0063, +0.0369] |
| Total | 109 (156 filas) | 0.6876 | 0.7122 | +0.0246 [+0.0032, +0.0462] |

La casa predice mejor el ganador y el total. Los totales y hándicaps de la casa solo existen desde el 5 de diciembre.

Kambi: solo hay cuotas guardadas de dos partidos (19 de diciembre). En sus 55 líneas de goles por periodo, el motor
sacó 0.5651 y el precio sin margen de Kambi 0.5683; sus probabilidades difieren 3.3 puntos de media. Dos partidos no
dicen nada: sirve solo para ver que los números del motor están en el mismo rango que los de la casa.

## ¿Sirve el total de la casa como entorno para tiros y atajadas?

No. En los 109 partidos con total de la casa (todos de diciembre; esto describe, no es una prueba limpia):

| | Relación con lo esperado por el motor | Relación con el total de la casa | Lo que añade la casa |
|---|---|---|---|
| Tiros a puerta del partido | +0.36 [+0.21, +0.49] | +0.04 [−0.12, +0.20] | −0.5 tiros [−1.7, +0.6] |
| Atajadas de los dos titulares | +0.23 [+0.09, +0.37] | 0.00 [−0.15, +0.15] | −0.6 atajadas [−2.0, +0.8] |

(«Relación» es la correlación con lo que pasó: 0 = nada, 1 = perfecta. «Lo que añade» es cuánto cambia la predicción
por cada paso típico del total de la casa, una vez puesto lo del motor.) El total de la casa casi no se mueve de un
partido a otro (6.35 ± 0.31 goles) y no dice nada de cuánto se va a tirar.

El precio del ganador tampoco ayuda a repartir los tiros: metido como variable en la primera parte, empeoró
(+0.0072 [−0.0013, +0.0156]); y en los no vistos no añade nada (−0.2 tiros [−2.8, +2.4]). Donde sí sabe más la casa es
en la diferencia de goles: por cada paso típico de su precio, la diferencia real de goles se mueve +0.87 [+0.36,
+1.37] en la primera parte y +1.27 [+0.59, +2.02] en los no vistos por encima de lo que ya decía producción.

## Lo que se probó y no entró

Diferencia contra lo elegido; positivo = peor que lo elegido.

| Idea | En la selección (196) | En los no vistos (137) |
|---|---|---|
| Tiros: regresión con los últimos 40 partidos de los dos equipos | −0.0015 [−0.0055, +0.0024] | +0.0082 [+0.0013, +0.0150] |
| Tiros: regresión con toda la liga | −0.0026 [−0.0067, +0.0016] | +0.0081 [+0.0013, +0.0152] |
| Tiros: cascada intentos → tiros a puerta | −0.0030 [−0.0068, +0.0009] contra la regresión | +0.0083 a +0.0100 contra lo elegido |
| Tiros: igualdad y superioridad por separado (7 variantes) | +0.0004 a +0.0033 | no se miró |
| Tiros: olvido rápido (vida media 8 partidos) | peor; 25, 40 y sin olvido iguales | no se miró |
| Tiros: «jugó ayer» como variable de la regresión | +0.0005 [−0.0021, +0.0031] | no se miró |
| Tiros: precio del ganador de la casa como variable | +0.0072 [−0.0013, +0.0156] | no se miró |
| Intentos: regresión | +0.0003 [−0.0025, +0.0031] | +0.0053 [+0.0002, +0.0105] |
| Goles: sin el factor del portero | +0.0003 [−0.0008, +0.0014] | +0.0014 [−0.0003, +0.0033] |
| Goles: regresión con los últimos 40 partidos | −0.0009 [−0.0045, +0.0025] | +0.0024 [−0.0028, +0.0076] |
| Goles: cascada tiros → goles | −0.0028 [−0.0074, +0.0017] | +0.0019 [−0.0048, +0.0085] |
| Goles: capa de portería vacía según el marcador | hándicap +0.0022 [−0.0077, +0.0121] | no se miró |
| Goles: perfil de márgenes (más goleadas, menos por uno) | hándicap −0.0005 [−0.0082, +0.0074] | −0.0051 [−0.0140, +0.0040] |
| Periodos: historial del equipo en cada periodo | peor que la liga en el 1.º y el 2.º | no se miró |
| Periodos: más 0-0 y más empates que Poisson | +0.0002 [−0.0018, +0.0023] | −0.0007 [−0.0024, +0.0012] |
| Superioridades: sin llevarlas al nivel reciente de la liga | +0.0048 [+0.0015, +0.0082] | +0.0058 [−0.0044, +0.0161] |
| Mismo ajuste de nivel en tiros e intentos | +0.0002 y −0.0005 | no se miró |

- La idea que ganó en fútbol (regresión con los últimos partidos de los dos equipos) aquí empató al elegir y perdió
  en los no vistos. El promedio de producción ya corrige por el rival y acerca a la liga; con 35 partidos por equipo
  la regresión no encuentra nada más.
- «Tiempo en hielo en igualdad y en superioridad por separado» estaba en tu pedido: se probó y no mejora. Las
  superioridades por partido varían poco (media 2.97) y son casi imposibles de anticipar por equipo.
- «Ajuste de portería vacía» también estaba en tu pedido. Los goles a portería vacía son 0.35 por partido, siempre
  del que va ganando: pasan los partidos de un gol de diferencia a dos. Producción dice que el 51.2 % de los partidos
  acaba por dos o más y pasa el 56.6 %. Corregirlo no mejoró el hándicap de forma medible.
- No se construyó un modelo de espacio de estados ni uno de componentes (PCA, NMF) como piezas aparte. Lo primero
  equivale en la práctica a un promedio con olvido, y el olvido se probó con cinco velocidades: seguir de cerca la
  forma reciente no ayuda. Lo segundo se probó en la forma de efectos compartidos entre intentos, tiros y goles (la
  cascada): no ayuda.

## Lo que no está demostrado, y límites

1. Que alguno de estos mercados le gane a la casa. No hay cuotas pasadas de tiros de equipo, atajadas ni periodos.
2. Superioridades: el motor no demuestra ser mejor que el promedio de la liga (−0.0079 [−0.0237, +0.0078] en los no
   vistos). Usar los datos de cada equipo, con la misma curva, da −0.0036 [−0.0148, +0.0073]. Es un dato de entorno,
   no un mercado.
3. Tiros del tercer periodo y total de goles por periodo: el promedio de la liga es igual de bueno.
4. Los porcentajes de tiros a puerta se pasaron de confiados en diciembre (ver arriba).
5. Una sola temporada, 35 partidos por equipo, 137 partidos no vistos. Diferencias menores de 0.01 no se distinguen
   del azar con esta muestra.
6. El motor necesita la jugada a jugada (Silver, leída con `sports/hockey/team_features.py`) para intentos, tiros por
   periodo y goles a portería vacía. Si un partido no la tiene da tiros, superioridades, atajadas y goles por periodo,
   y en cada número que falta dice por qué.
7. Los 137 partidos no vistos se miraron una vez con el motor cerrado. Después se leyeron en ellos las alternativas
   descartadas, solo para informar; nada se eligió con ellos.

## Decisiones tomadas y qué pasa si están mal

1. **Todo lo esperado sale del método de producción aplicado a cada columna**, no de una regresión. Si está mal: en
   tiros a puerta la regresión era 0.0015 a 0.0026 mejor al elegir (dentro del azar) y fue 0.008 peor en los no vistos.
2. **Goles: los de producción, sin tocar.** Si está mal: nada medido; ninguna alternativa ganó.
3. **Atajadas por composición (tiros del rival × % del portero) con mezcla por cambio de portero.** Es lo que pide tu
   especificación y gana en la curva entera. Si está mal: en las tres líneas del centro el método directo fue 0.005 a
   0.009 mejor en los no vistos.
4. **% de atajadas acercado a la liga con 2000 tiros.** Con 800 era nominalmente mejor, sin distinguirse del azar. Si
   está mal: 0.002 de error.
5. **Periodos = partido × la parte de cada periodo en la liga.** El historial de un equipo por periodo es ruido. Si
   está mal: nada medido.
6. **Superioridades llevadas al nivel de la liga de los últimos 30 días.** Elegido en la primera parte (−0.0048
   [−0.0082, −0.0015]); en los no vistos la mejora fue del mismo tamaño sin llegar a la vara (−0.0058 [−0.0161,
   +0.0044]). Se deja porque quita un sesgo medido (el motor esperaba 0.17 superioridades de más por equipo; con el
   ajuste, 0.07 de menos) y con él los porcentajes se cumplen. Si está mal: un 3 % de ruido en el nivel (estimado).
   Se apaga con `level_window_days = 0`.
7. **La forma de cada curva se fijó con la primera parte y no se retocó.** Reajustarla con los 333 no cambia nada
   medible (±0.0005).
8. **Intentos de tiro contados en la jugada a jugada**, no con la columna de Gold. Si está mal: nada; la de Gold cuenta
   dos veces los tiros bloqueados.
9. **«Cambiaron al titular» = otro portero del equipo recibió algún tiro.** Si está mal: cambia en décimas el 6 %.
10. **Un escenario por cada portero titular en los últimos 10 partidos del equipo.** Si está mal: falta el escenario de
    un portero que lleva más de 10 partidos sin salir; quien llama puede pasar el confirmado.

## Errores encontrados en los datos (no se arreglaron: son de archivos que ya existen)

- **`attempts` de Gold cuenta dos veces los tiros bloqueados** (`sports/hockey/gold.py`): suma todos los «Miss» de la
  jugada a jugada, que ya incluyen los bloqueados, y además los bloqueos del rival. Media 70.3 por equipo; lo real es
  unos 56.5.
- Gold no tiene las superioridades del rival (están en la fila del rival), los tiros por periodo ni los goles a
  portería vacía. `sports/hockey/team_features.py` junta lo primero y saca lo demás de la jugada a jugada de Silver.
  Sin ese paso el motor no da superioridades, intentos ni tiros por periodo. Para usarlo en la nube, Gold tendría
  que guardar esas columnas.
- La jugada a jugada coincide con la caja: goles en 1151 de 1168 casos; tiros a puerta dentro de ±1 en 1145 de 1168.
- No hay ningún mercado de tiros de equipo ni de atajadas en `odds.db`: `config/sports/nhl.toml` no tiene sus nombres.

## Dos tropiezos de este trabajo, para que consten

- Después de mirar los partidos no vistos quité el ajuste de nivel de las superioridades creyendo que había fallado.
  Era una lectura equivocada: la tabla que usé ya llevaba el ajuste puesto y lo apliqué dos veces. Al medirlo bien lo
  volví a poner. El motor final es el mismo que se cerró antes de mirar (el historial de la rama lo muestra: commits
  `e2b0364`, `ebda8f7`, `7597c8e`).
- Las pruebas del motor principal las vi fallar después de escribir el módulo, no antes: comprobé que fallan sin él y
  con dos errores puestos a propósito. El resto se hizo con la prueba primero.

## Cómo reproducir cada número

Desde la raíz del repositorio, con una carpeta de datos que tenga `nhl/gold.db` y `nhl/silver.db`:

```
python tools/nhl_team_check.py --data <datos> --part test --jobs 4 --cache <carpeta> --bwin <datos>/bwin_history.db
python tools/nhl_team_check.py --data <datos> --part selection --jobs 4 --cache <carpeta> --bwin <datos>/bwin_history.db
python tools/nhl_team_check.py --data <datos> --part all --jobs 4 --cache <carpeta> --bwin <datos>/bwin_history.db --out predicciones.csv
```

Tarda un minuto la primera vez con `--jobs 4` (minuto y medio con 2) y unos segundos con la caché, que se descarta
sola si cambian los datos, el motor, el modelo de producción o los parámetros. Imprime las tablas de este informe
(por mercado, por periodo, sin líneas, contra la casa, por tramos y la banda de 62 % a 77 %) y, con `--out`, guarda
una fila por partido, mercado y línea con lo que dijo el motor, lo que dijo el promedio de la liga y lo que pasó.

Las comparaciones con las ideas descartadas, las atajadas contra el método directo, el total de la casa como entorno y
los dos partidos de Kambi salen de guiones de trabajo que no están en el repositorio (carpeta de trabajo del agente,
`scripts/`): `test_alt.py`, `eval_goals_mean.py`, `exp_goals_shape.py`, `exp_saves_simple.py`, `why_saves.py`,
`exp_periods.py`, `pp_window.py` y `pp_shape.py` (superioridades con y sin el ajuste de nivel, y la forma de su curva),
`stretch.py` (error por tramo de la temporada), `extra_numbers.py`, `refit_disp.py`, `env_house.py`, `kambi_two.py`.
