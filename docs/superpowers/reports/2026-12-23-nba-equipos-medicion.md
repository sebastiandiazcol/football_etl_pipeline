# NBA, motor de equipos: lo medido

Versión `nba-equipos-v1`, rama `nba-equipos`. No está conectado a la app: es un módulo probado, una herramienta que lo mide y este informe.
Todo sale de partidos ya jugados, analizados como si faltara por jugarlos: cada uno solo con lo que se sabía antes del primer partido de su
día. «Error» es el log loss de «más de / menos de» en líneas de medio punto alrededor de lo que espera el modelo de hoy: menos es mejor, y
0.693 es lo que saca una moneda. Entre corchetes, el intervalo del 90 % remuestreando partidos enteros: si no cruza el cero, la diferencia no
se explica por azar.

## Lo que salió, en corto

- **Mitades y cuartos** (hoy la app no tiene modelo para ellos). El motor da probabilidades que se cumplen: cuando dice 35 % pasa 34 %, cuando
  dice 65 % pasa 66 %. Predice mejor que repartir por cuartos los números del modelo de hoy. Frente a decir siempre el promedio de la liga, la
  ventaja es pequeña: empate en los 82 partidos de prueba, y apenas a favor en los 191.
- **Total de cada equipo y total del partido.** Mejor que el modelo de hoy, con intervalo que no cruza el cero, en la prueba y en la selección.
- **Hándicap y ganador.** Empate con el modelo de hoy. Se queda el de hoy.
- **El partido que le espera a cada jugador.** Posesiones: error de 2.98 contra 3.29 del promedio de liga. Puntos de cada equipo: 8.68 contra
  8.91 del modelo de hoy. Margen: igual que hoy.
- **Paliza.** El motor da una probabilidad, pero no distingue qué partidos acaban en paliza: decir siempre 30 % acierta lo mismo.
- **Contra la casa** no se afirma nada. En las líneas de hándicap y total de la casa, ella misma, el modelo de hoy y el motor quedan en 0.69:
  una moneda. En el ganador los tres empatan (0.65). Con 55 a 97 partidos con cuota guardada no se distingue a nadie.

## Qué se comparó

| Nombre | Qué es |
|---|---|
| Liga | Lo que anotan de media el local y el visitante de toda la liga. No mira qué equipos juegan. |
| Hoy | El modelo de producción (`nba-simple-v3`), llamado con su propio código. Solo cubre el partido entero. |
| Hoy repartido | Las medias de hoy repartidas por cuartos con la parte que le toca a cada cuarto en la liga. El modelo más simple posible de mitades y cuartos. |
| Motor | El motor nuevo: los últimos 40 partidos de cada uno de los dos equipos. |
| Casa | bwin, última cuota, sin su margen. Solo partido entero y solo donde hay cuota guardada. |

Partidos: 424 de temporada regular, del 20 de octubre al 21 de diciembre de 2026. El motor predijo 300 (los dos equipos con 8 partidos
anteriores o más) y de sus fallos sale la dispersión. Se evalúan 191: los dos equipos con 15 anteriores o más, la regla del proyecto.

- **Selección**: 109 partidos, del 19 de noviembre al 9 de diciembre. Con ellos se eligió todo.
- **Prueba**: 82 partidos, del 11 al 21 de diciembre. Se miraron una sola vez, con el motor ya cerrado.
- **Todo**: los 191.

Las líneas son las mismas para todos los modelos: cinco de medio punto alrededor de lo que espera el modelo de hoy (por ejemplo, total del
partido: la del centro, ±5 y ±10; total de un cuarto: ±2 y ±4). En total 26 740 filas (partido, mercado y línea).

## Mitades y cuartos

Mitades y cuartos cuentan solo los 48 minutos, sin prórroga. «Total» es local más visitante; «margen», local menos visitante (el hándicap).

**Prueba (82 partidos)**

| Mercado | Liga | Hoy repartido | Motor | Motor − liga | | Motor − hoy repartido | |
|---|---|---|---|---|---|---|---|
| Mitades: total | 0.6497 | 0.6549 | 0.6484 | −0.0013 [−0.0150, +0.0130] | empate | −0.0065 [−0.0151, +0.0018] | empate |
| Mitades: margen | 0.6548 | 0.6655 | 0.6542 | −0.0006 [−0.0140, +0.0122] | empate | −0.0113 [−0.0214, −0.0018] | mejor |
| Mitades: total por equipo | 0.6490 | 0.6515 | 0.6450 | −0.0040 [−0.0122, +0.0044] | empate | −0.0065 [−0.0123, −0.0007] | mejor |
| Cuartos: total | 0.6451 | 0.6502 | 0.6449 | −0.0002 [−0.0064, +0.0064] | empate | −0.0053 [−0.0098, −0.0011] | mejor |
| Cuartos: margen | 0.6744 | 0.6687 | 0.6685 | −0.0059 [−0.0119, −0.0004] | mejor | −0.0003 [−0.0041, +0.0035] | empate |
| Cuartos: total por equipo | 0.6508 | 0.6482 | 0.6467 | −0.0041 [−0.0081, −0.0002] | mejor | −0.0014 [−0.0042, +0.0011] | empate |
| 1.ª mitad (los tres mercados) | 0.6615 | 0.6550 | 0.6531 | −0.0084 [−0.0228, +0.0057] | empate | −0.0020 [−0.0115, +0.0075] | empate |
| 1.er cuarto (los tres mercados) | 0.6589 | 0.6650 | 0.6601 | +0.0013 [−0.0083, +0.0108] | empate | −0.0049 [−0.0110, +0.0013] | empate |
| **Mitades y cuartos, todo junto** | 0.6537 | 0.6545 | 0.6505 | −0.0032 [−0.0081, +0.0018] | empate | −0.0040 [−0.0073, −0.0007] | mejor |

**Todo (191 partidos)**

| Mercado | Liga | Hoy repartido | Motor | Motor − liga | | Motor − hoy repartido | |
|---|---|---|---|---|---|---|---|
| Mitades: total | 0.6462 | 0.6585 | 0.6466 | +0.0005 [−0.0101, +0.0116] | empate | −0.0118 [−0.0180, −0.0058] | mejor |
| Mitades: margen | 0.6677 | 0.6703 | 0.6622 | −0.0055 [−0.0150, +0.0040] | empate | −0.0081 [−0.0136, −0.0023] | mejor |
| Mitades: total por equipo | 0.6557 | 0.6563 | 0.6490 | −0.0068 [−0.0133, −0.0004] | mejor | −0.0074 [−0.0113, −0.0036] | mejor |
| Cuartos: total | 0.6521 | 0.6561 | 0.6501 | −0.0020 [−0.0074, +0.0036] | empate | −0.0060 [−0.0092, −0.0030] | mejor |
| Cuartos: margen | 0.6724 | 0.6683 | 0.6675 | −0.0049 [−0.0084, −0.0014] | mejor | −0.0008 [−0.0029, +0.0014] | empate |
| Cuartos: total por equipo | 0.6529 | 0.6515 | 0.6486 | −0.0043 [−0.0073, −0.0011] | mejor | −0.0029 [−0.0048, −0.0011] | mejor |
| 1.ª mitad (los tres mercados) | 0.6635 | 0.6607 | 0.6552 | −0.0083 [−0.0186, +0.0018] | empate | −0.0054 [−0.0114, +0.0004] | empate |
| 1.er cuarto (los tres mercados) | 0.6556 | 0.6568 | 0.6534 | −0.0022 [−0.0087, +0.0039] | empate | −0.0033 [−0.0070, +0.0004] | empate |
| **Mitades y cuartos, todo junto** | 0.6571 | 0.6580 | 0.6530 | −0.0041 [−0.0081, −0.0001] | mejor | −0.0050 [−0.0072, −0.0027] | mejor |

En la selección (109 partidos) el conjunto dio 0.6597, 0.6607 y 0.6549: −0.0048 [−0.0104, +0.0010] contra la liga y −0.0057 [−0.0089, −0.0028]
contra hoy repartido.

Cómo leerlo:

- La ganancia es pequeña, y es lo esperable: un cuarto es casi todo azar. El total de un cuarto se desvía unos 8 puntos de lo esperado, y lo
  que el motor espera de un cuarto cambia solo 1 punto de un partido a otro.
- Donde el motor gana con más claridad a la liga es en lo que depende de **quién es mejor**: margen y total por equipo de cada cuarto. En el
  total (cuántos puntos habrá) empata con la liga.
- Repartir los números de hoy sale peor que la liga en los totales de mitad (0.6585 contra 0.6462): hereda que los totales de hoy se
  mueven demasiado de un partido a otro (ver abajo).

## Partido entero

Con prórroga, como lo paga la casa.

**Prueba (82 partidos)**

| Mercado | Liga | Hoy | Motor | Motor − hoy | | Motor − liga | |
|---|---|---|---|---|---|---|---|
| Total del partido | 0.6169 | 0.6370 | 0.6218 | −0.0152 [−0.0304, −0.0006] | mejor | +0.0049 [−0.0194, +0.0293] | empate |
| Margen (hándicap) | 0.6497 | 0.6530 | 0.6353 | −0.0176 [−0.0376, +0.0028] | empate | −0.0143 [−0.0428, +0.0123] | empate |
| Total de cada equipo | 0.6307 | 0.6441 | 0.6272 | −0.0169 [−0.0280, −0.0059] | mejor | −0.0035 [−0.0190, +0.0123] | empate |
| Ganador | 0.6972 | 0.6536 | 0.6567 | +0.0031 [−0.0244, +0.0300] | empate | −0.0406 [−0.0779, −0.0039] | mejor |

**Todo (191 partidos)**

| Mercado | Liga | Hoy | Motor | Motor − hoy | | Motor − liga | |
|---|---|---|---|---|---|---|---|
| Total del partido | 0.6311 | 0.6446 | 0.6264 | −0.0182 [−0.0284, −0.0079] | mejor | −0.0047 [−0.0226, +0.0138] | empate |
| Margen (hándicap) | 0.6562 | 0.6590 | 0.6441 | −0.0149 [−0.0269, −0.0025] | mejor | −0.0121 [−0.0339, +0.0081] | empate |
| Total de cada equipo | 0.6476 | 0.6522 | 0.6366 | −0.0156 [−0.0228, −0.0085] | mejor | −0.0110 [−0.0235, +0.0016] | empate |
| Ganador | 0.6940 | 0.6481 | 0.6524 | +0.0043 [−0.0130, +0.0204] | empate | −0.0416 [−0.0672, −0.0156] | mejor |

Acierto del ganador en la prueba: hoy 62.2 %, motor 62.2 %, liga 48.8 %. En los 191: 62.3 %, 60.7 % y 51.8 %.

Cómo leerlo:

- **Total de cada equipo y total del partido**: el motor mejora al modelo de hoy en la prueba y en la selección (−0.0146 [−0.0244, −0.0055] y
  −0.0204 [−0.0346, −0.0066]). En el total del partido la prueba pasa por poco (el intervalo llega a −0.0006).
- **Hándicap**: empate en la prueba; a favor del motor en los 191. La regla fijada de antemano manda por la prueba: se queda el modelo de hoy.
- **Ganador**: empate. Se queda el modelo de hoy.
- El motor **no supera al promedio de la liga en el total del partido**, y el modelo de hoy tampoco: hoy queda por detrás de la liga, sin que
  la diferencia se distinga del azar (+0.0135 [−0.0126, +0.0402] en los 191). Con estos datos nadie adivina cuántos puntos habrá mejor que
  el promedio de la liga: el total real se mueve 17 puntos de un partido a otro; lo que espera el modelo de hoy, 6.6; lo que espera el
  motor, 4.4. El motor iguala a la liga en totales y al modelo de hoy en márgenes: lo mejor de cada uno, en un solo modelo.

## El partido que le espera a cada jugador

Error absoluto medio en los 48 minutos.

**Prueba (82 partidos)**

| Dato | Liga | Hoy | Motor | Motor − hoy | | Motor − liga | |
|---|---|---|---|---|---|---|---|
| Posesiones | 3.37 | — | 2.90 | — | | −0.47 [−0.73, −0.20] | mejor |
| Puntos de cada equipo | 8.80 | 8.69 | 8.48 | −0.21 [−0.41, −0.01] | mejor | −0.32 [−0.65, +0.01] | empate |
| Total | 13.13 | 13.31 | 13.12 | −0.19 [−0.63, +0.23] | empate | −0.01 [−0.66, +0.65] | empate |
| Margen | 11.32 | 10.60 | 10.58 | −0.02 [−0.51, +0.49] | empate | −0.73 [−1.41, −0.09] | mejor |

**Todo (191 partidos)**

| Dato | Liga | Hoy | Motor | Motor − hoy | | Motor − liga | |
|---|---|---|---|---|---|---|---|
| Posesiones | 3.29 | — | 2.98 | — | | −0.30 [−0.47, −0.13] | mejor |
| Puntos de cada equipo | 8.96 | 8.91 | 8.68 | −0.23 [−0.36, −0.10] | mejor | −0.28 [−0.51, −0.05] | mejor |
| Total | 13.89 | 14.25 | 13.87 | −0.38 [−0.66, −0.09] | mejor | −0.02 [−0.50, +0.48] | empate |
| Margen | 10.98 | 10.40 | 10.34 | −0.07 [−0.35, +0.24] | empate | −0.64 [−1.13, −0.17] | mejor |

El motor se equivocó hacia arriba en la selección (esperaba 2.9 puntos más de total de los que hubo) y hacia abajo en la prueba (2.4 menos):
la anotación de la liga se movió de un tramo al otro y ningún modelo lo vio venir (la liga: +4.6 y −1.1; hoy: +3.6 y −2.0).

Lo que entrega `TeamProjection.environment()` en un solo objeto:

- posesiones esperadas por equipo en 48 minutos, lo que varían en un partido (3.9) y el error de esa media;
- puntos esperados de cada equipo y lo que varían (11.2);
- total y margen de los 48 minutos con su desviación (17.4 y 14.2);
- probabilidad de que gane el local, de prórroga y de paliza;
- descanso de cada equipo: días sin jugar, si jugó ayer y si es su tercer partido en cuatro noches;
- el modelo usado y por qué; con menos de 15 partidos de algún equipo, sin números y con el motivo.

`TeamProjection.draw(n)` sortea partidos enteros (posesiones, puntos de cada equipo por cuarto y marcador final con prórroga) coherentes con
esas mismas cifras, para un motor de jugadores que quiera simular.

### Paliza

Paliza = ventaja de 15 o más al acabar el tercer cuarto. Se eligió ahí porque desde esa ventaja los titulares pierden minutos: los cinco
juntos jugaron 154 minutos en partidos igualados, 151 con ventajas de 10 a 15, 145 con 15 a 20, 138 con 20 a 25 y 127 con más de 25.
Pasa en el 30 % de los partidos.

| | Pasó | El motor decía | Error del motor (Brier) | Diciendo siempre 30 % |
|---|---|---|---|---|
| Prueba (82) | 29.3 % | 30.0 % | 0.2057 | 0.2071 |
| Todo (191) | 26.2 % | 31.3 % | 0.1949 | 0.1947 |

El motor **no distingue** qué partidos acaban en paliza. Partiendo los 191 en tres grupos según su probabilidad: decía 29.0 %, 30.6 % y
34.4 %, y pasó 26.6 %, 22.2 % y 29.7 %. Para el motor de jugadores: usar la probabilidad como una frecuencia general de alrededor del 30 %,
no como una señal de este partido.

## ¿Se cumple lo que dice?

Juntando «más de» y «menos de» de todas las líneas. Mitades y cuartos:

| El motor dice | Prueba: pasa | Todo: pasa | Líneas (prueba / todo) |
|---|---|---|---|
| 27.6 % | 25.5 % | 26.3 % | 1 307 / 2 940 |
| 35.2 % | 33.8 % | 34.5 % | 4 145 / 9 729 |
| 45.0 % | 45.1 % | 44.8 % | 4 388 / 10 251 |
| 55.0 % | 54.9 % | 55.2 % | 4 388 / 10 251 |
| 64.8 % | 66.2 % | 65.5 % | 4 145 / 9 729 |
| 72.4 % | 74.5 % | 73.7 % | 1 307 / 2 940 |

Partido entero, prueba: el motor dice 26.1 %, 35.1 %, 45.0 % y pasa 21.8 %, 32.5 %, 43.8 %. El modelo de hoy dice 29.4 %, 34.2 %, 44.5 % y
pasa 22.2 %, 31.4 %, 41.0 %. Los dos son algo tímidos en las líneas lejanas; el motor, menos.

Cobertura de los intervalos del motor en los 191 partidos (lo ideal: 50 % y 80 % dentro):

| | Dentro del 50 % | Dentro del 80 % |
|---|---|---|
| Total, 48 minutos | 51.3 % | 80.6 % |
| Margen, 48 minutos | 61.8 % | 86.9 % |
| Puntos de un equipo, 48 minutos | 53.9 % | 82.5 % |
| Total de una mitad | 51.3 % | 82.2 % |
| Margen de una mitad | 53.9 % | 78.3 % |
| Total de un cuarto | 50.0 % | 79.1 % |
| Margen de un cuarto | 51.6 % | 80.5 % |
| Puntos de un equipo en un cuarto | 50.1 % | 81.2 % |

El intervalo del margen del partido es algo ancho: en estos 191 partidos los márgenes fueron más cortos que en los anteriores.

## La casa

Hay cuotas de bwin guardadas del partido entero (ganador en los 191; hándicap en 97; total en 65). Se compara en **sus** líneas, quitando su
margen. Log loss:

| Mercado (prueba) | Partidos | Mercados | Casa | Hoy | Motor | Liga | Motor − casa |
|---|---|---|---|---|---|---|---|
| Ganador | 82 | 82 | 0.6538 | 0.6536 | 0.6567 | 0.6972 | +0.0029 [−0.0422, +0.0466] |
| Hándicap | 82 | 237 | 0.6933 | 0.6956 | 0.6819 | 0.7034 | −0.0114 [−0.0482, +0.0254] |
| Total | 55 | 153 | 0.6958 | 0.6991 | 0.6951 | 0.6870 | −0.0007 [−0.0445, +0.0438] |

En los 191 (hándicap 97, total 65): ganador −0.0060 [−0.0367, +0.0231]; hándicap +0.0025 [−0.0333, +0.0389]; total −0.0040 [−0.0442, +0.0380].

Ningún intervalo excluye el cero. En hándicap y total todos rondan 0.69, lo que saca una moneda: en las líneas de la casa nadie muestra
ventaja, tampoco la casa con sus propias cuotas. **No se puede decir que el motor le gane a la casa**, ni que pierda. Además no hay cuotas guardadas de mitades,
cuartos ni totales por equipo, que es donde importaría.

**La línea de la casa como entorno.** Tomando su línea principal (la que deja los dos lados más parejos) como lo que la casa espera:

| Error absoluto medio (prueba) | Partidos | Casa | Hoy | Motor | Motor − casa |
|---|---|---|---|---|---|
| Total del partido | 55 | 13.45 | 13.47 | 13.45 | +0.00 [−0.92, +0.95] |
| Margen | 82 | 10.65 | 10.66 | 10.66 | +0.01 [−0.64, +0.65] |
| Puntos del local | 55 | 8.84 | 8.79 | 8.71 | −0.12 [−0.71, +0.45] |
| Puntos del visitante | 55 | 8.47 | 8.81 | 8.80 | +0.33 [−0.31, +0.99] |

En los 15 partidos de selección con hándicap guardado la casa acertó mejor el margen (10.93 contra 12.82 del motor, +1.89 [+0.43, +3.38]); en
los 97 juntos, +0.30 [−0.30, +0.92]. Con esta muestra la línea de la casa no es un entorno claramente mejor que el motor, ni peor. El motor y
la casa van de la mano: correlación 0.80 en el margen y 0.87 en el total.

**Kambi, 2 partidos** (los únicos con cuotas de mitad y cuarto guardadas, 19 de diciembre). Línea principal de la casa y lo que espera el motor:
total del partido 219.5 y 220.3, 211.5 y 217.2; total de la 1.ª mitad 112.5 y 110.3, 109.5 y 108.6; total del 1.er cuarto 56.5 y 55.0, 54.5 y
54.1; margen del partido −6.5 y −3.0, −4.5 y −0.5. La casa pone la 1.ª mitad en el 51.3 % a 51.8 % de su total; esta temporada la 1.ª mitad
lleva el 50.2 % de los puntos. Son dos partidos: una anécdota, no una medida.

## Lo que se probó y no quedó

Todo esto se probó en los partidos de selección. No mejoró, o empató siendo más complicado. Los errores de la tabla son el error absoluto
medio de los puntos de un equipo en los 109 partidos de selección: el motor sin el nivel de ritmo por fecha daba 8.90 (con él, 8.83).

| Idea | Resultado |
|---|---|
| Los cuatro factores (tiro, pérdidas, rebote ofensivo, tiros libres) por separado y recombinados | 8.90; error del margen 10.42 contra 10.16. Empate o peor. |
| Puntos directos, sin separar ritmo y eficiencia | 8.92. Empate. |
| Ajustar toda la liga a la vez en lugar de los dos equipos | 8.94. Empate; va contra la idea del usuario. |
| Vida media de 8, 30 y sin recencia | 8.84, 8.94 y 8.99. Empatan; sin recencia, algo peor. |
| Freno la mitad o el doble del medido | 9.01 y 8.85. Empate. |
| Últimos 20 en lugar de 40 | 8.91. Empate. |
| Nivel de la liga que da más peso a lo reciente (4 variantes) | 8.90 a 8.92. Sin ganancia. |
| Fuerza de cada equipo que evoluciona partido a partido (Kalman, 7 variantes) | 9.02 a 9.14. Empate o peor. |
| Descanso (jugó ayer) | Efecto propio −0.3 ± 1.5 puntos; del rival +1.5 ± 1.5. No se distingue de cero con 73 casos. El motor devuelve el dato, no ajusta. |
| Cuartos independientes entre sí | Empate (total del partido −0.0019 [−0.0037, 0.0000]; margen +0.0018 [0.0000, +0.0036]). |
| Dispersión del total por equipo como hoy (los dos marcadores aparte) | Peor: +0.0010 [+0.0001, +0.0020]. |
| Inflar los empates a 48 minutos (hay 4.1 % y la normal da 2.8 %) | Quitarlo mejora −0.0007 [−0.0012, −0.0002]. Fuera. |
| Simular posesión a posesión (4 000 partidos por partido) | Mitades y cuartos +0.0003 [−0.0005, +0.0010]; da márgenes demasiado abiertos (su 80 % cubre el 91.7 %). Fuera. |
| Reparto por cuartos propio de cada equipo | +0.0004 [−0.0028, +0.0037] y −0.0004 [−0.0017, +0.0010]. Con 23 partidos por equipo no se distingue del ruido. |
| Nivel de ritmo de la liga fijo en lugar de por fecha | En selección peor (total 14.64 contra 14.44); en la prueba igual (13.01 contra 13.12). Se queda por fecha. |

Variantes probadas: 70 de las medias y 7 de la distribución en selección; en la prueba, solo la propuesta y la variante de ritmo fijo,
anunciada antes de mirarla.

No se hizo: el estilo de equipo por componentes (SVD). Los cuatro factores por separado ya empataban y el tiempo se fue a mitades y cuartos.
Las bajas tampoco: la lista guardada se descargó después de los partidos, y usarla sería hacer trampa.

## Límites

- **Una sola temporada, dos meses.** 191 partidos evaluados y 82 de prueba. Diferencias de 0.003 en log loss no se distinguen con esta muestra.
- **La anotación de la liga se movió** entre la selección y la prueba, y el motor no lo anticipa.
- **Segunda mitad y último cuarto** se calculan sin prórroga, como los clasifica la app (`sports/odds.py`). No se pudo comprobar en las reglas
  de la casa: no hay cuotas guardadas de esos dos mercados.
- **No ajusta por bajas ni por descanso.** Devuelve el descanso para quien lo quiera usar.
- **Principio de temporada**: hasta que los dos equipos lleven 15 partidos, el motor no da números. No usa la temporada anterior (no hay datos).
- **Contra la casa no hay nada probado.** Faltan cuotas pasadas de mitades, cuartos y totales por equipo.
- Solo usa la tabla de equipos de Gold. Las estadísticas por cuarto de Silver (tiros, pérdidas, rebotes de cada cuarto) no se usaron.

## Cómo repetir cada número

Desde la raíz del repositorio, con la carpeta de datos que tenga `nba/gold.db` (y `bwin_history.db` para la parte de la casa):

```
python tools/nba_team_check.py --data CARPETA --cut 2026-12-10 --jobs 2 --out predicciones.csv --typical
python tools/nba_team_check.py --data CARPETA --cut 2026-12-10 --jobs 2 --pace-level-days 0        # ritmo de liga fijo
python tools/nba_team_check.py --data CARPETA --until 2026-12-10 --jobs 2                          # solo selección, sin tocar la prueba
python -m pytest -q tests/test_nba_team_engine.py tests/test_nba_team_engine_typical.py tests/test_nba_team_engine_check.py
```

La primera tarda de uno a tres minutos (medido: 75 s y 139 s con el PC ocupado) y guarda lo lento para la siguiente vez. Imprime todas las
tablas de este informe (selección, prueba y todo), la calibración, la cobertura, la casa y los valores de `config/sports/nba_team.toml`.

Pruebas: 37 propias (20 del motor, 6 de los valores típicos, 11 de la herramienta). La suite completa dio 1 269 pasadas y 1 fallo,
`tests/test_confidence.py::test_bootstrap_time_budget`: una prueba de tiempo de fútbol (tardó 4.4 s con tope de 4.0 s, con el PC compartido)
que no toca nada de este trabajo.
