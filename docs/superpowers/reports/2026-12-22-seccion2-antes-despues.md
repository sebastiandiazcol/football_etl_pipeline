# Sección 2 corta, fútbol: antes y después

Versión `futbol-v7`, rama `seccion2-motor-conteos`. Todo sale de partidos ya jugados, analizados como si faltara por jugarlos: cada uno solo con
partidos anteriores. «Error» es el Brier de las líneas cercanas a lo habitual: menos es mejor. Entre corchetes, el intervalo del 90 %
remuestreando partidos: si no cruza el cero, la diferencia no se explica por azar.

## Qué cambió

- **Remates, tiros a puerta y córners por equipo, en partidos de liga.** Antes: promedio ponderado de lo que hace un equipo y lo que recibe el
  otro. Ahora: una regresión con los últimos partidos de los dos equipos, y nada más. Descuenta la fuerza de cada rival que enfrentaron y acerca
  al promedio al que tiene pocos datos.
- **Jugadores.** Mercados nuevos: 1, 2 y 3 o más remates. Los tiros a puerta usan una tasa más estable (vida media de 12 partidos).
- **Lo demás no cambia ni un decimal**: goles, resultado, hándicap, faltas, tarjetas y sus intervalos.
- **Copas y torneos europeos** siguen con el promedio de antes en remates, a puerta y córners, y el paquete lo dice.

## Partidos de liga

241 partidos de LaLiga, Premier, Serie A y 2 de Bundesliga.

| Mercado | Antes | Ahora | Diferencia | |
|---|---|---|---|---|
| Remates, partido, por equipo | 0.2029 | 0.1853 | −0.0176 [−0.0247, −0.0107] | mejora |
| Remates, partido, quién tiene más | 0.1435 | 0.1240 | −0.0195 [−0.0278, −0.0111] | mejora |
| Remates, partido, total de los dos | 0.2159 | 0.2155 | −0.0004 [−0.0054, +0.0048] | empate |
| Remates, 1T, por equipo | 0.2117 | 0.1981 | −0.0136 [−0.0205, −0.0068] | mejora |
| Remates, 1T, quién tiene más | 0.1724 | 0.1531 | −0.0193 [−0.0282, −0.0103] | mejora |
| Remates, 1T, total de los dos | 0.2145 | 0.2162 | +0.0017 [−0.0037, +0.0073] | empate |
| Remates, 2T, por equipo | 0.2194 | 0.2048 | −0.0147 [−0.0216, −0.0075] | mejora |
| Remates, 2T, quién tiene más | 0.1718 | 0.1638 | −0.0080 [−0.0174, +0.0016] | empate |
| Remates, 2T, total de los dos | 0.2224 | 0.2166 | −0.0058 [−0.0115, +0.0000] | empate |
| Tiros a puerta, partido, por equipo | 0.2104 | 0.1998 | −0.0106 [−0.0156, −0.0055] | mejora |
| Tiros a puerta, partido, quién tiene más | 0.1790 | 0.1635 | −0.0155 [−0.0227, −0.0082] | mejora |
| Tiros a puerta, partido, total de los dos | 0.2143 | 0.2142 | −0.0000 [−0.0035, +0.0034] | empate |
| Tiros a puerta, 1T, por equipo | 0.1952 | 0.1880 | −0.0072 [−0.0118, −0.0027] | mejora |
| Tiros a puerta, 1T, quién tiene más | 0.2027 | 0.1918 | −0.0109 [−0.0179, −0.0040] | mejora |
| Tiros a puerta, 1T, total de los dos | 0.2260 | 0.2218 | −0.0041 [−0.0097, +0.0015] | empate |
| Tiros a puerta, 2T, por equipo | 0.2240 | 0.2081 | −0.0160 [−0.0215, −0.0105] | mejora |
| Tiros a puerta, 2T, quién tiene más | 0.2052 | 0.1904 | −0.0148 [−0.0218, −0.0078] | mejora |
| Tiros a puerta, 2T, total de los dos | 0.2241 | 0.2185 | −0.0057 [−0.0108, −0.0005] | mejora |
| Córners, partido, por equipo | 0.2163 | 0.2072 | −0.0091 [−0.0140, −0.0044] | mejora |
| Córners, partido, quién tiene más | 0.1905 | 0.1800 | −0.0105 [−0.0173, −0.0040] | mejora |
| Córners, partido, total de los dos | 0.2126 | 0.2107 | −0.0019 [−0.0053, +0.0015] | empate |
| Córners, 1T, por equipo | 0.2043 | 0.2008 | −0.0035 [−0.0084, +0.0012] | empate |
| Córners, 1T, quién tiene más | 0.1921 | 0.1857 | −0.0064 [−0.0126, +0.0001] | empate |
| Córners, 1T, total de los dos | 0.2063 | 0.2094 | +0.0032 [−0.0018, +0.0078] | empate |
| Córners, 2T, por equipo | 0.2098 | 0.2000 | −0.0098 [−0.0149, −0.0050] | mejora |
| Córners, 2T, quién tiene más | 0.2059 | 0.1957 | −0.0101 [−0.0173, −0.0033] | mejora |
| Córners, 2T, total de los dos | 0.2346 | 0.2295 | −0.0050 [−0.0105, +0.0003] | empate |

«Quién tiene más» deja fuera los partidos donde falta el dato de uno de los dos equipos (10 de los 241): no se sabe quién tuvo
más. La primera versión de este informe los contaba como empate; al corregirlo, córners del 1T pasó de mejora a empate y lo
demás se movió en el tercer decimal.

## Por torneo

Error por equipo, partido completo, antes y ahora.

| Torneo | Partidos | Remates | Tiros a puerta | Córners |
|---|---|---|---|---|
| LaLiga | 74 | 0.1924 a 0.1665, −0.0259 [−0.0367, −0.0151] | 0.1989 a 0.1868, −0.0121 [−0.0216, −0.0025] | 0.2107 a 0.1952, −0.0155 [−0.0228, −0.0081] |
| Premier League | 67 | 0.2048 a 0.1853, −0.0195 [−0.0329, −0.0067] | 0.2174 a 0.2046, −0.0128 [−0.0223, −0.0036] | 0.2266 a 0.2147, −0.0119 [−0.0219, −0.0019] |
| Serie A | 98 | 0.2019 a 0.1923, −0.0096 [−0.0209, +0.0018] | 0.1954 a 0.1873, −0.0082 [−0.0153, −0.0008] | 0.2191 a 0.2170, −0.0021 [−0.0101, +0.0057] |
| Copas y Europa (sigue lo de antes) | 24 | 0.1985 a 0.2085, +0.0099 [−0.0145, +0.0356] | 0.2141 a 0.2303, +0.0162 [−0.0008, +0.0328] | 0.2281 a 0.2172, −0.0109 [−0.0284, +0.0070] |

Los valores típicos del motor se ajustaron con LaLiga y Premier. Serie A es la prueba limpia: casi no estaba en esos datos. Allí también gana, pero
menos: la mitad en remates y casi nada en córners. En copas y Europa no mejora de forma fiable y a puerta tiende a empeorar.

## ¿Se cumplen los porcentajes?

Selecciones con probabilidad entre 62 % y 77 % (cuotas de 1.30 a 1.60) en partidos de liga: lo que dice el modelo y lo que pasó.

| Mercado | Antes decía | pasó | Selecciones | Ahora dice | pasa | Selecciones |
|---|---|---|---|---|---|---|
| Remates, partido | 69.8 % | 71.5 % | 3362 | 69.7 % | 68.5 % | 2937 |
| Remates, 1T | 69.8 % | 68.3 % | 1946 | 69.9 % | 66.9 % | 1796 |
| Remates, 2T | 69.8 % | 72.0 % | 2412 | 69.8 % | 70.0 % | 2102 |
| Tiros a puerta, partido | 69.7 % | 69.2 % | 1535 | 69.9 % | 68.0 % | 1416 |
| Tiros a puerta, 1T | 69.9 % | 71.1 % | 989 | 69.5 % | 70.1 % | 895 |
| Tiros a puerta, 2T | 69.6 % | 69.4 % | 1140 | 69.6 % | 69.7 % | 1114 |
| Córners, partido | 69.7 % | 67.5 % | 1738 | 70.0 % | 68.4 % | 1712 |
| Córners, 1T | 69.6 % | 69.8 % | 1072 | 69.7 % | 70.0 % | 1032 |
| Córners, 2T | 69.7 % | 70.4 % | 1278 | 69.8 % | 68.1 % | 1219 |

## Jugadores

Con 15 o más partidos. 63 partidos de liga y 1057 jugadores.

| Mercado | Antes | Ahora | Diferencia |
|---|---|---|---|
| 1+ a puerta | 0.1587 | 0.1558 | −0.0029 [−0.0041, −0.0018] |
| 2+ a puerta | 0.0594 | 0.0582 | −0.0012 [−0.0021, −0.0003] |
| 1+ remates | no había | 0.1732 | dice 49 %, pasa 51 % |
| 2+ remates | no había | 0.1408 | dice 24 %, pasa 26 % |
| 3+ remates | no había | 0.0899 | dice 12 %, pasa 14 % |

## Intervalos más estrechos en las mitades

En remates, a puerta y córners, el intervalo del partido completo queda casi igual. El de cada mitad se estrecha (remates del local en el 2T: de 29
a 19 puntos), porque la mitad ya no sale de sus pocos datos propios sino del total del partido por la parte típica. Se midió si hay equipos que
reparten distinto entre mitades: no más de lo que explica el azar.

Efecto: entre las selecciones de 55 % a 85 %, las que tienen intervalo de 20 puntos o menos pasan de un tercio a dos tercios. Verás más líneas en
nivel Media y algunas en Alta. Ninguna de estas familias puede salir CON VALOR todavía: su cuenta de 200 selecciones empieza de cero con el
cálculo nuevo.

## Contra la casa

No está probado que le gane. No hay cuotas pasadas de remates ni de jugadores. De córners solo hay 32 selecciones de 30 partidos: error 0.2235 el
motor, 0.2276 el promedio de antes y 0.2423 bwin. Alienta, pero son muy pocas.

## Decisiones tomadas y qué pasa si están mal

1. El motor usa solo los partidos de los dos equipos, como pediste. Con todos los partidos guardados de la liga, córners bajaba 0.003 más: es lo
   que se deja de ganar.
2. Tres valores típicos fijos, medidos en partidos de liga: ventaja de local (23 % más que el visitante), parte del primer tiempo (45,5 %) y cuánto
   varían los datos. Si una liga es distinta, sus partidos salen un poco corridos. Midiendo la ventaja solo con fechas anteriores, la mejora sigue.
3. El total del partido se calcula con Poisson: nada predijo mejor. Si está mal: totales con extremos algo cortos.
4. Las goleadas y demás atípicos cuentan completos en estas familias; el control «Partidos atípicos» no las mueve. Restarles peso no predijo mejor.
5. El intervalo mide lo mismo que en el resto de la app: cuánto cambia el resultado si cambian los partidos de la muestra. No mide si el modelo está
   bien. La versión completa daba intervalos 2,4 veces más anchos y cambiaba el significado de los filtros.
6. Con menos de 8 partidos con el dato, o si el cálculo falla, se usa el promedio de antes y se dice.
7. Sin torneo conocido (partido elegido a mano), el motor entra si los dos equipos juegan en la misma liga. Si está mal: un partido de copa entre
   equipos de la misma liga lo usaría.
8. La fórmula de jugadores se usa en todos los torneos: en copas empata, y una sola es más simple.
9. Lo registrado con versiones anteriores no cuenta para decir que córners, remates, a puerta o jugadores le ganan al mercado. Si está mal: esas
   familias tardan más en llegar a 200 selecciones.
10. El motor entra en todas las ligas nacionales. Probado en tres. Si en otra no funciona igual: la mejora puede ser nula, y lo medido en Serie A dice que
    no empeora.

## Cómo repetirlo

`python tools/count_engine_check.py` hace la comparación con lo que haya guardado, sin pedir nada a la red (unos 45 segundos con 150 partidos).
