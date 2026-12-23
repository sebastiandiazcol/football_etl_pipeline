# NBA, motor de equipos: lo medido (segunda ronda)

Rama `nba-equipos`. Nada de esto está conectado a la app. Este informe sustituye al de la primera ronda: una revisión
independiente encontró que varias de sus conclusiones dependían de cómo se habían puesto las líneas, y aquí están corregidas.

Todo sale de partidos ya jugados, analizados como si faltara por jugarlos: cada uno solo con lo que se sabía antes del primer
partido de su día. «Error» es el log loss de «más de / menos de»: menos es mejor y 0,693 es lo que saca una moneda. Una
diferencia «A − B» negativa dice que A predijo mejor. Entre corchetes, el intervalo del 90 % remuestreando partidos enteros
20 000 veces; «fuera de 0» quiere decir que el intervalo no toca el cero ni por tres veces el error del propio remuestreo.

**Aviso que vale para todo el informe:** los 191 partidos evaluados ya los han mirado tres veces (quien hizo el motor, la
revisión y la coordinación). Ningún número de aquí es un veredicto limpio. El siguiente sale de partidos jugados después del
21 de diciembre de 2026; la herramienta ya los separa sola (`--seen-until`).

## Lo que salió, en corto

**Paso 1: los mercados que hoy no existen.** Con las dos medias del modelo publicado (`nba-simple-v3`, el que ya da ganador,
hándicap y total) y la dispersión medida en partidos anteriores salen la 1.ª mitad, el 1.er cuarto y el total de cada equipo.
No cambia ningún número que la app ya enseña.

- **Se cumple lo que dice donde apuesta el usuario** (lados con 70 % o más), en los 191 partidos: 1.ª mitad dice 79,4 % y pasa
  80,1 %; 1.er cuarto dice 78,6 % y pasa 77,2 %; total de cada equipo dice 81,0 % y pasa 81,6 %. Ninguna diferencia se
  distingue de cero.
- **No es peor que decir siempre el promedio de la liga**: mitades y cuartos juntos, −0,0014 [−0,0072, +0,0044].
- **En las líneas del centro no es mejor que lo más simple**, que es cortar los números de hoy a partes iguales (la mitad
  para una mitad, un cuarto para un cuarto): +0,0006 [−0,0012, +0,0024]. En la 1.ª mitad sale algo peor (+0,0033 [+0,0012,
  +0,0055], fuera de 0) y en el hándicap del 1.er cuarto algo mejor (−0,0053 [−0,0101, −0,0005]).
- **Donde apuesta el usuario sí se separan, en un mercado**: en el hándicap del 1.er cuarto las partes iguales dicen 80,7 % y
  pasa 74,2 % (se pasan 6,6 puntos; fuera de 0 en selección, en prueba y en todo); el paso 1 dice 77,7 % y pasa 77,7 %.
- **En los totales de la 1.ª mitad y del 1.er cuarto no se ve ventaja sobre el promedio de la liga** (+0,0020 [−0,0195,
  +0,0236] y +0,0003 [−0,0175, +0,0181]). En los 82 partidos de prueba el total del 1.er cuarto salió peor que la liga:
  +0,0271 [+0,0026, +0,0526].
- **Total de cada equipo, partido entero**: en las líneas del centro queda igual que hoy (+0,0017 [−0,0007, +0,0041]). Lo que
  arregla es la anchura: hoy se queda corto donde apuesta el usuario (dice 79,7 % y pasa 82,8 %; +0,031 [+0,007, +0,055]) y
  el paso 1 no (81,0 % y 81,6 %).

**Paso 2: el freno del modelo publicado.** El modelo publicado acerca a cada equipo al promedio de la liga con un freno
`k = 5`. Con los 109 partidos de selección el mejor de siete candidatos fue `k = 15`. Mirado una vez en los 82 de prueba:
−0,0025 [−0,0114, +0,0060]. **No se muestra que sea mejor.** Si se adoptara, el usuario vería moverse el total esperado 1,6
puntos de media por partido y tendría menos de la mitad de ganadores «de 70 %» (25 en lugar de 56).

**Lo que el informe anterior decía y no se sostiene:**

- «El total de cada equipo mejora mucho»: el tamaño estaba inflado más de tres veces, porque las líneas se centraban en lo que
  esperaba el propio modelo de hoy. En líneas justas, en la prueba: −0,0052 [−0,0133, +0,0026].
- «El total del partido es mejor que hoy»: no. En la prueba, −0,0090 [−0,0222, +0,0039]; el resultado anterior dependía de la
  semilla del remuestreo.
- «La ganancia viene de separar ritmo y eficiencia»: casi toda viene de frenar más a los equipos. El modelo publicado con
  `k = 15`, dentro de la misma distribución, empata con el motor en la prueba (+0,0004 [−0,0013, +0,0022]); en los 191 el
  motor conserva una ventaja pequeña (+0,0013 [+0,0003, +0,0023]).
- «El modelo de hoy es peor que la liga en el total»: no está demostrado (+0,0022 [−0,0313, +0,0356]). Tampoco se ve que sea
  mejor.

**Contra la casa no se afirma nada.**

## Qué se comparó

| Nombre | Qué es |
|---|---|
| Liga | Lo que anotan de media el local y el visitante de toda la liga. No mira qué equipos juegan. |
| Hoy | El modelo publicado (`nba-simple-v3`), llamado con su propio código y como lo llama el dossier. Solo tiene partido entero. |
| Hoy a partes iguales | Los números de hoy cortados: la mitad de la media para una mitad y un cuarto para un cuarto; la dispersión, por la raíz de esa parte. Es el modelo de mitades y cuartos más simple posible. No existe en la app: se construyó para comparar. |
| Paso 1 | Las dos medias de hoy; reparto por cuartos de la liga y dispersión medida con lo que el modelo de hoy falló en los partidos anteriores. En el partido entero solo cambia el total de cada equipo. |
| Motor | El motor de equipos con sus propias medias (los últimos 40 partidos de cada equipo). |
| Casa | bwin, última cuota, sin su margen. Solo partido entero y solo donde hay cuota guardada. |

Partidos: 424 de temporada regular, del 20 de octubre al 21 de diciembre de 2026. Se evalúan 191: los dos equipos con 15
partidos anteriores o más (la regla del proyecto).

- **Selección**: 109 partidos, del 19 de noviembre al 9 de diciembre. Con ellos se eligió todo.
- **Prueba**: 82 partidos, del 11 al 21 de diciembre.
- **Todo**: los 191.

**Líneas.** Dos escaleras, las mismas para todos los modelos y que no dependen de ninguno de ellos:

- *Cuantiles*: medios puntos en los cuantiles 30, 40, 50, 60 y 70 % de lo que pasó en los partidos anteriores a ese día.
- *Liga*: cinco medios puntos alrededor de lo que espera el promedio de la liga ese día.

En las tablas va primero la de cuantiles y, donde cabe, la de la liga después de una barra. Además hay dos medidas que no usan
líneas: el CRPS (qué tan bien cae la distribución entera sobre lo que pasó) y el error absoluto de la media.

**Donde apuesta el usuario.** Líneas en los cuantiles 20 a 80 % de los partidos anteriores; de cada una, el lado al que el
modelo da 70 % o más. Se compara lo que dice de media con lo que pasó.

## Paso 1: 1.ª mitad y 1.er cuarto

Mitades y cuartos cuentan solo los 48 minutos, sin prórroga.

**Prueba (82 partidos ya mirados). Log loss, cuantiles / liga**

| Mercados | Liga | Hoy a partes iguales | Paso 1 | Motor | Paso 1 − liga | Paso 1 − hoy a partes iguales |
|---|---|---|---|---|---|---|
| 1.ª mitad | 0,6443 | 0,6347 | 0,6365 | 0,6353 | −0,0078 [−0,0294, +0,0142] / −0,0070 [−0,0289, +0,0153] | +0,0018 [−0,0011, +0,0048] / +0,0015 [−0,0016, +0,0045] |
| 1.er cuarto | 0,6647 | 0,6707 | 0,6720 | 0,6669 | +0,0074 [−0,0080, +0,0228] / +0,0085 [−0,0069, +0,0240] | +0,0013 [−0,0015, +0,0042] / +0,0015 [−0,0009, +0,0039] |
| Los dos | 0,6545 | 0,6527 | 0,6543 | 0,6511 | −0,0002 [−0,0169, +0,0168] / +0,0007 [−0,0160, +0,0179] | +0,0016 [−0,0007, +0,0039] / +0,0015 [−0,0007, +0,0037] |
| Todas las mitades y cuartos | 0,6438 | 0,6425 | 0,6419 | 0,6389 | −0,0019 [−0,0090, +0,0053] / −0,0016 [−0,0086, +0,0055] | −0,0006 [−0,0029, +0,0016] / −0,0005 [−0,0027, +0,0018] |

**Todo (191 partidos)**

| Mercados | Liga | Hoy a partes iguales | Paso 1 | Motor | Paso 1 − liga | Paso 1 − hoy a partes iguales |
|---|---|---|---|---|---|---|
| 1.ª mitad | 0,6422 | 0,6309 | 0,6342 | 0,6310 | −0,0080 [−0,0220, +0,0062] / −0,0063 [−0,0206, +0,0081] | +0,0033 [+0,0012, +0,0055] / +0,0035 [+0,0012, +0,0058], fuera de 0 |
| 1.er cuarto | 0,6538 | 0,6532 | 0,6527 | 0,6502 | −0,0011 [−0,0109, +0,0086] / +0,0002 [−0,0097, +0,0101] | −0,0006 [−0,0025, +0,0015] / −0,0006 [−0,0024, +0,0013] |
| Los dos | 0,6480 | 0,6421 | 0,6435 | 0,6406 | −0,0045 [−0,0150, +0,0061] / −0,0031 [−0,0136, +0,0076] | +0,0014 [−0,0002, +0,0030] / +0,0015 [−0,0001, +0,0031] |
| Todas las mitades y cuartos | 0,6449 | 0,6429 | 0,6435 | 0,6392 | −0,0014 [−0,0072, +0,0044] / −0,0014 [−0,0073, +0,0044] | +0,0006 [−0,0012, +0,0024] / +0,0009 [−0,0009, +0,0027] |

Cómo leerlo:

- Contra la liga, nada se distingue de cero en ninguna de las dos escaleras. La regla que se fijó para proponer mitades y
  cuartos era «calibrado y no peor que la liga», y se cumple.
- Contra cortar los números de hoy a partes iguales, empate en conjunto. En la 1.ª mitad el paso 1 sale peor en los 191
  (en la prueba sola no se distingue). Dentro de la 1.ª mitad lo que falla es el total (+0,0058 [+0,0016, +0,0101]) y, con
  él, el total por equipo (+0,0033 [+0,0006, +0,0060]); el hándicap queda igual (+0,0010 [−0,0027, +0,0045]).
- Por qué: en la selección el modelo de hoy esperó de media 3,6 puntos de más en el total del partido (la anotación de la liga
  bajó y su promedio de liga es el de toda la temporada). Una dispersión bien medida alrededor de una media que se pasa da
  probabilidades demasiado seguras en las líneas del centro; las partes iguales lo disimulan con una dispersión más ancha de
  la cuenta. En la prueba, donde el modelo se quedó 2,0 puntos corto, la diferencia desaparece.
- En lo que sí gana el paso 1 a las partes iguales es en la forma de la distribución completa (CRPS, mitades y cuartos):
  prueba −0,0284 [−0,0456, −0,0114], fuera de 0; todo −0,0148 [−0,0291, −0,0002], al filo.
- En el conjunto de mitades y cuartos, el motor con sus propias medias es el mejor de los cuatro: paso 1 − motor +0,0043
  [+0,0022, +0,0065] en los 191 (prueba: +0,0029 [−0,0000, +0,0061], al filo). La sección del paso 2 explica de dónde sale
  esa ventaja.

**Donde apuesta el usuario (70 % o más a un lado)**

| | Prueba: dice → pasa | Apuestas | Todo: dice → pasa | Apuestas |
|---|---|---|---|---|
| 1.ª mitad, paso 1 | 79,1 % → 80,4 % (+0,013 [−0,023, +0,048]) | 1 022 | 79,4 % → 80,1 % (+0,007 [−0,016, +0,029]) | 2 452 |
| 1.ª mitad, hoy a partes iguales | 78,7 % → 80,3 % (+0,016 [−0,020, +0,050]) | 952 | 78,9 % → 80,3 % (+0,013 [−0,010, +0,035]) | 2 280 |
| 1.er cuarto, paso 1 | 78,4 % → 75,6 % (−0,029 [−0,061, +0,004]) | 970 | 78,6 % → 77,2 % (−0,014 [−0,035, +0,007]) | 2 294 |
| 1.er cuarto, hoy a partes iguales | 78,4 % → 75,3 % (−0,031 [−0,064, +0,002]) | 919 | 78,2 % → 76,9 % (−0,013 [−0,034, +0,008]) | 2 133 |
| 1.er cuarto, liga | 77,1 % → 75,8 % (−0,013 [−0,043, +0,016]) | 984 | 77,2 % → 77,1 % (−0,001 [−0,020, +0,019]) | 2 257 |

En el 1.er cuarto de la prueba todos los modelos, también la liga, dijeron más de lo que pasó; el intervalo roza el cero sin
excluirlo. Es lo primero que hay que volver a mirar con partidos nuevos.

Calibración del paso 1 en 1.ª mitad y 1.er cuarto, por tramos (191 partidos): dice 15,3 % y pasa 16,2 %; 25,0 % y 24,9 %;
35,0 % y 35,5 %; 45,0 % y 45,4 %; 55,0 % y 54,6 %; 65,0 % y 64,5 %; 75,0 % y 75,1 %; 84,7 % y 83,8 %.

**Mercado a mercado** (los seis que la casa vende por periodo, además del ganador). Log loss en la escalera de cuantiles; a la
derecha, donde apuesta el usuario en los 191 partidos (dice → pasa). Esta tabla se miró después de las de arriba.

| Mercado | Paso 1 − liga, todo | Paso 1 − liga, prueba | Paso 1 − hoy a partes iguales, todo | Paso 1, 70 % o más | Hoy a partes iguales, 70 % o más |
|---|---|---|---|---|---|
| 1.ª mitad: total | +0,0020 [−0,0195, +0,0236] | +0,0136 [−0,0186, +0,0460] | +0,0058 [+0,0016, +0,0101], fuera de 0 | 79,7 % → 79,2 % (−0,005 [−0,039, +0,027]) | 78,1 % → 80,8 % (+0,026 [−0,010, +0,060]) |
| 1.ª mitad: hándicap | −0,0200 [−0,0407, +0,0007] | −0,0277 [−0,0588, +0,0039] | +0,0010 [−0,0027, +0,0045] | 79,4 % → 82,6 % (+0,032 [+0,000, +0,063]), al filo | 81,1 % → 80,2 % (−0,009 [−0,039, +0,021]) |
| 1.ª mitad: total por equipo | −0,0069 [−0,0219, +0,0082] | −0,0085 [−0,0326, +0,0158] | +0,0033 [+0,0006, +0,0060], fuera de 0 | 79,2 % → 79,2 % (+0,000 [−0,025, +0,025]) | 77,8 % → 80,1 % (+0,022 [−0,004, +0,047]) |
| 1.er cuarto: total | +0,0003 [−0,0175, +0,0181] | +0,0271 [+0,0026, +0,0526], fuera de 0 | +0,0027 [−0,0019, +0,0075] | 79,4 % → 77,2 % (−0,022 [−0,055, +0,010]) | 76,8 % → 79,7 % (+0,030 [−0,003, +0,062]) |
| 1.er cuarto: hándicap | +0,0033 [−0,0110, +0,0177] | −0,0060 [−0,0274, +0,0156] | −0,0053 [−0,0101, −0,0005], fuera de 0 | 77,7 % → 77,7 % (+0,000 [−0,033, +0,033]) | 80,7 % → 74,2 % (−0,066 [−0,096, −0,036]), fuera de 0 |
| 1.er cuarto: total por equipo | −0,0040 [−0,0140, +0,0059] | +0,0042 [−0,0122, +0,0205] | +0,0002 [−0,0015, +0,0019] | 78,6 % → 76,9 % (−0,017 [−0,041, +0,006]) | 77,1 % → 77,4 % (+0,003 [−0,022, +0,028]) |

- Contra la liga, en los 191 partidos ninguno de los seis se distingue. El que más cerca queda es el hándicap de la 1.ª mitad.
  En los dos totales el paso 1 no aporta nada sobre decir el promedio de la liga.
- En los 82 de prueba el total del 1.er cuarto salió peor que la liga, fuera de 0 en las dos escaleras. Les pasó también a
  los números de hoy a partes iguales (+0,0194 [−0,0006, +0,0402]) y, menos, al motor (+0,0142 [−0,0025, +0,0317]). En la
  selección había sido al revés (−0,0199 [−0,0440, +0,0045]). Son seis mercados, tres tramos y dos escaleras mirados después:
  que un intervalo salga fuera de 0 es lo que da el azar. Lo que queda claro es que en el total del 1.er cuarto no hay
  ventaja demostrada sobre la liga.
- Donde el paso 1 se separa de las partes iguales es en el hándicap del 1.er cuarto, donde apuesta el usuario: las partes
  iguales se pasan 6,6 puntos (en selección −0,060 [−0,103, −0,018], en prueba −0,074 [−0,118, −0,030]) y el paso 1 dice lo
  que pasa. Motivo: el margen de un cuarto y el del siguiente se compensan en parte, así que el margen de un cuarto varía más
  que «la cuarta parte del partido». El paso 1 lo mide; las partes iguales no.
- Por eso, juntando mercados, las partes iguales parecían calibradas (78,6 % → 78,6 %): los totales, donde se quedan cortas,
  tapaban al hándicap del 1.er cuarto, donde se pasan.

**Ganador de la 1.ª mitad y del 1.er cuarto** (la casa los vende con empate y como «empate no apuesta»). Log loss, 191
partidos:

| | Liga | Hoy a partes iguales | Paso 1 | Paso 1 − liga |
|---|---|---|---|---|
| 1.ª mitad, con empate | 0,8508 | 0,8297 | 0,8303 | −0,0206 [−0,0468, +0,0060] |
| 1.ª mitad, empate no apuesta | 0,6904 | 0,6719 | 0,6700 | −0,0204 [−0,0479, +0,0073] |
| 1.er cuarto, con empate | 0,8747 | 0,8857 | 0,8819 | +0,0072 [−0,0107, +0,0255] |
| 1.er cuarto, empate no apuesta | 0,6921 | 0,7054 | 0,6993 | +0,0072 [−0,0118, +0,0264] |

Nada se distingue de la liga. El paso 1 casi nunca llega a 70 % en estos mercados (33 veces en 21 partidos). **Los empates
salen cortos**: en la 1.ª mitad hubo 4,7 % y el paso 1 dice 3,2 %; en el 1.er cuarto, 5,8 % contra 4,3 %. No se corrigió:
con 424 partidos no se distingue un periodo de otro.

## Paso 1: total de cada equipo en el partido entero

El modelo publicado reparte la dispersión del total entre los dos equipos a partes iguales y le salen 13,4 puntos por
equipo; lo que de verdad falló fueron 11,1 en los 191 partidos evaluados (11,4 en los 300 con los que se midió el valor del
archivo). El paso 1 usa lo medido.

| | Prueba (82) | Todo (191) |
|---|---|---|
| Log loss, paso 1 − hoy (cuantiles / liga) | +0,0003 [−0,0029, +0,0035] / +0,0002 [−0,0031, +0,0035] | +0,0017 [−0,0007, +0,0041] / +0,0021 [−0,0003, +0,0045] |
| CRPS, paso 1 − hoy | −0,058 [−0,098, −0,016], fuera de 0 | −0,050 [−0,078, −0,021], fuera de 0 |
| Log loss, paso 1 − liga (cuantiles) | −0,0132 [−0,0385, +0,0123] | −0,0137 [−0,0315, +0,0043] |
| Donde apuesta el usuario, hoy | 79,5 % → 83,1 % (+0,036 [−0,001, +0,072]) | 79,7 % → 82,8 % (+0,031 [+0,007, +0,055]), fuera de 0 |
| Donde apuesta el usuario, paso 1 | 80,8 % → 81,7 % (+0,009 [−0,025, +0,042]) | 81,0 % → 81,6 % (+0,006 [−0,017, +0,028]) |

En las líneas del centro no hay ganancia. Lo que cambia está en las líneas lejanas, que es donde están las cuotas de 1,30 a
1,60: hoy el modelo dice 80 % a cosas que pasan el 83 % (se queda corto, con el intervalo fuera de 0 en los 191), y el paso 1
dice 81 % y pasa el 82 %. La prueba directa de que la anchura medida es mejor es el CRPS, fuera de 0 en la prueba y en todo.

## Paso 2: el freno del modelo publicado

El modelo publicado calcula, para cada equipo, (n × su promedio + k × el promedio de la liga) / (n + k), con `k = 5`
(`config/sports/nba.toml`). La revisión vio que el motor ganaba sobre todo por frenar más, y probó `k = 20` mirando los
partidos de prueba. Aquí se hizo en orden: la comparación se escribió antes de correr nada, `k` se eligió solo con la
selección, y la prueba se miró una vez.

**Elección (109 partidos de selección).** Una sola cuenta: la media del log loss de las cuatro familias del partido entero
(total, hándicap, total de cada equipo y ganador; cada una pesa lo mismo), en la escalera de cuantiles.

| Freno | Cuenta | Total | Hándicap | Total por equipo | Ganador |
|---|---|---|---|---|---|
| Liga (referencia) | 0,6508 | 0,6416 | 0,6347 | 0,6354 | 0,6915 |
| k = 5 (hoy) | 0,6289 | 0,6531 | 0,5998 | 0,6186 | 0,6440 |
| k = 10 | 0,6252 | 0,6448 | 0,5971 | 0,6162 | 0,6429 |
| **k = 15** | **0,6248** | 0,6407 | 0,5977 | 0,6160 | 0,6449 |
| k = 20 | 0,6256 | 0,6385 | 0,5995 | 0,6167 | 0,6478 |
| k = 30 | 0,6281 | 0,6367 | 0,6036 | 0,6187 | 0,6536 |
| k = 40 | 0,6307 | 0,6363 | 0,6073 | 0,6206 | 0,6584 |
| k = 60 | 0,6346 | 0,6364 | 0,6129 | 0,6236 | 0,6655 |

Sale `k = 15`, por poco: de 10 a 20 la cuenta casi no cambia. Más freno ayuda al total y perjudica al hándicap y al ganador.
Ya en la propia selección, 15 contra 5 no se distingue: −0,0040 [−0,0132, +0,0048].

**La única mirada a la prueba (82 partidos ya mirados). k = 15 − k = 5**

| | Log loss, cuantiles | Log loss, liga | CRPS | Error absoluto de la media |
|---|---|---|---|---|
| Las cuatro familias | −0,0025 [−0,0114, +0,0060] | −0,0016 [−0,0108, +0,0072] | | |
| Total | −0,0065 [−0,0163, +0,0032] | −0,0053 [−0,0150, +0,0041] | −0,159 [−0,313, −0,002], al filo | −0,331 [−0,635, −0,030], fuera de 0 |
| Hándicap | +0,0002 [−0,0131, +0,0129] | +0,0022 [−0,0123, +0,0159] | −0,133 [−0,303, +0,030] | −0,043 [−0,376, +0,284] |
| Total por equipo | −0,0026 [−0,0091, +0,0037] | −0,0021 [−0,0089, +0,0044] | −0,095 [−0,164, −0,027], fuera de 0 | −0,251 [−0,387, −0,117], fuera de 0 |
| Ganador | −0,0010 [−0,0198, +0,0165] | | | |

La regla escrita antes de mirar: «se sostiene» solo si las cuatro familias juntas mejoran con el intervalo fuera de 0 en las
dos escaleras y ninguna empeora. **Resultado: no se muestra.** Las medias de `k = 15` quedan más cerca de lo que pasó (0,33
puntos en el total, 0,25 en los puntos de un equipo), pero eso no llega a ser una ganancia medible en las líneas. En los 191
partidos (los de selección eligieron el freno, así que no vale como prueba): las cuatro familias −0,0034 [−0,0098, +0,0028];
el total −0,0098 [−0,0187, −0,0015].

**Lo que vería cambiar el usuario al pasar de k = 5 a k = 15** (191 partidos):

- Total esperado: 1,58 puntos de media (en 9 de cada 10 partidos, menos de 3,40; máximo 5,8).
- Margen esperado: 1,67 puntos de media (3,48; máximo 6,0).
- Puntos esperados de un equipo: 1,18 de media (2,32; máximo 4,4).
- Probabilidad del ganador: 3,9 puntos de probabilidad de media (7,5; máximo 11).
- El favorito cambia en 7 de 191 partidos.
- Ganadores con 70 % o más: `k = 5` dio 56 y acertó 44 (79 %); `k = 15` dio 25 y acertó 21 (84 %).

**El paso 1 alrededor de las medias de k = 15** (se decidió mirarlo después de ver el paso 1 de hoy: exploratorio). En mitades
y cuartos mejora al paso 1 de hoy: prueba −0,0026 [−0,0047, −0,0005], todo −0,0030 [−0,0049, −0,0012], fuera de 0 en las dos
escaleras. Y empata con el motor en la prueba: +0,0004 [−0,0013, +0,0022]; en los 191 el motor conserva +0,0013 [+0,0003,
+0,0023], de los +0,0043 que le sacaba al paso 1 de hoy. Es decir: casi toda la ventaja del motor sobre el paso 1 es el freno.
Dos cosas no mejoran con `k = 15`: en la 1.ª mitad las partes iguales siguen delante (+0,0025 [+0,0006, +0,0045] en los 191),
y en el total por equipo, donde apuesta el usuario, el paso 1 vuelve a quedarse corto (dice 80,0 % y pasa 82,7 %; +0,028
[+0,007, +0,048]).

Qué hacer con esto: nada todavía. El paso 2 necesita partidos nuevos. Lo que sí deja claro es que el paso 1 y el paso 2 van
juntos: el paso 1 rinde más con medias más frenadas.

## El motor con sus propias medias, en líneas justas

Es lo que proponía la primera ronda. Se deja como referencia; el dossier tiene una sola fuente de medias y es el modelo
publicado.

| Motor − hoy, log loss (cuantiles / liga) | Prueba (82) | Todo (191) |
|---|---|---|
| Total del partido | −0,0090 [−0,0222, +0,0039] / −0,0077 [−0,0210, +0,0052] | −0,0149 [−0,0251, −0,0051] / −0,0152 [−0,0254, −0,0054] |
| Hándicap | +0,0036 [−0,0173, +0,0235] / +0,0068 [−0,0158, +0,0283] | +0,0016 [−0,0104, +0,0134] / +0,0046 [−0,0085, +0,0173] |
| Total de cada equipo | −0,0052 [−0,0133, +0,0026] / −0,0048 [−0,0130, +0,0030] | −0,0073 [−0,0126, −0,0021] / −0,0066 [−0,0119, −0,0013] |
| Ganador | +0,0031 [−0,0252, +0,0296] | +0,0043 [−0,0127, +0,0205] |
| Mitades y cuartos (contra hoy a partes iguales) | −0,0036 [−0,0074, +0,0002] / −0,0035 [−0,0075, +0,0003] | −0,0037 [−0,0064, −0,0011] / −0,0034 [−0,0061, −0,0008] |

En la prueba nada excluye el cero. En los 191 sí, en el total y en el total por equipo, pero ahí están los partidos con los
que se eligió el motor. Sin líneas (CRPS), el total por equipo sí mejora en la prueba: −0,175 [−0,285, −0,065].

Otros hallazgos de la revisión, recalculados aquí con la tabla de predicciones de esta ronda (columnas `mean_liga`, `mean_hoy`,
`mean_motor` e `y` del archivo de `--out`):

- Lo que el motor y el modelo de hoy se apartan de la liga va casi a la par (correlación 0,98 en el total y 0,99 en el
  margen): son las mismas opiniones, con distinto freno. La realidad siguió 0,43 ± 0,19 de lo que hoy se aparta en el total
  y 0,64 ± 0,14 en el margen (la revisión, con su cuenta: 0,41 y 0,62).
- En el partido entero el motor y el modelo de hoy discrepan más de lo que decía el primer informe: 2,06 puntos de media en
  el margen (el 10 % de los partidos, más de 4,3; máximo 6,6) y otro favorito en 10 de 191. Por eso no pueden salir los dos
  en el mismo dossier.
- El modelo de hoy sí sabe de márgenes: hándicap, hoy − liga, −0,0392 [−0,0687, −0,0095] en los 191. En el total no se le ve
  ventaja sobre la liga (+0,0075 [−0,0186, +0,0342]), ni desventaja.

## El partido que le espera a cada jugador

Error absoluto medio en 48 minutos:

| | Liga | Hoy | Motor | Motor − hoy | Motor − liga |
|---|---|---|---|---|---|
| Posesiones, prueba | 3,37 | — | 2,90 | — | −0,47 [−0,73, −0,21], fuera de 0 |
| Posesiones, todo | 3,29 | — | 2,98 | — | −0,30 [−0,48, −0,13], fuera de 0 |
| Puntos de un equipo, prueba | 8,80 | 8,69 | 8,48 | −0,21 [−0,41, −0,01], fuera de 0 | −0,32 [−0,65, +0,01], al filo |
| Puntos de un equipo, todo | 8,96 | 8,91 | 8,68 | −0,23 [−0,36, −0,10], fuera de 0 | −0,28 [−0,51, −0,05], fuera de 0 |
| Margen, prueba | 11,32 | 10,60 | 10,58 | −0,02 [−0,51, +0,47] | −0,74 [−1,41, −0,05], fuera de 0 |

El modelo publicado no tiene posesiones; el paso 1 entrega las del motor (su regresión de ritmo) junto a las medias
publicadas. Es lo único del motor propio que el paso 1 usa.

**Paliza** (ventaja de 15 o más tras tres cuartos; pasó en el 26 % de los 191). El paso 1 y el motor dan una probabilidad,
pero no separan los partidos que acaban en paliza de los que no: decir siempre el promedio acierta casi lo mismo (Brier:
liga 0,1986, paso 1 0,1968, motor 0,1949).

## Anchura de los intervalos del paso 1

Si la dispersión está bien medida, dentro de su intervalo del 50 % cae el 50 % de los partidos, y dentro del 80 %, el 80 %.
En los 191 partidos:

| | Dentro del 50 % | Dentro del 80 % |
|---|---|---|
| Total, 48 minutos | 51,8 % | 79,6 % |
| Margen, 48 minutos | 57,6 % | 86,9 % |
| Puntos de un equipo, 48 minutos | 54,5 % | 82,7 % |
| Total de una mitad | 50,3 % | 81,4 % |
| Margen de una mitad | 52,9 % | 78,3 % |
| Total de un cuarto | 50,7 % | 78,5 % |
| Margen de un cuarto | 51,0 % | 80,6 % |
| Puntos de un equipo en un cuarto | 50,1 % | 81,0 % |

El intervalo del margen del partido es algo ancho; lo demás cuadra.

## La casa

Hay cuotas de bwin guardadas del partido entero (ganador en los 191; hándicap en 97; total en 65). Se compara en sus líneas,
quitando su margen. Log loss:

| Mercado (todo) | Partidos | Casa | Hoy | Motor | Liga | Hoy − casa |
|---|---|---|---|---|---|---|
| Ganador | 191 | 0,6584 | 0,6481 | 0,6524 | 0,6940 | −0,0103 [−0,0370, +0,0167] |
| Hándicap | 97 | 0,6936 | 0,7074 | 0,6958 | 0,7130 | +0,0138 [−0,0231, +0,0517] |
| Total | 65 | 0,6967 | 0,6957 | 0,6914 | 0,6878 | −0,0010 [−0,0363, +0,0356] |

Ningún intervalo excluye el cero. En hándicap y total todos rondan 0,69, lo que saca una moneda. **No se puede decir que
ningún modelo le gane a la casa**, ni que pierda. No hay cuotas guardadas de mitades, cuartos ni totales por equipo, que es
donde importaría. Tomando la línea principal de la casa como lo que espera del partido, acierta igual que los modelos (error
del total 13,5 contra 13,5 y 13,4; del margen 10,7 contra 11,0 y 11,0, en 65 y 97 partidos).

## Lo que se probó y no quedó

En la primera ronda, todo en los partidos de selección. No mejoró, o empató siendo más complicado. Los errores de la tabla son
el error absoluto medio de los puntos de un equipo en los 109 partidos de selección (el motor: 8,83).

| Idea | Resultado |
|---|---|
| Los cuatro factores (tiro, pérdidas, rebote ofensivo, tiros libres) por separado y recombinados | 8,90; error del margen 10,42 contra 10,16. Empate o peor. |
| Puntos directos, sin separar ritmo y eficiencia | 8,92. Empate. |
| Ajustar toda la liga a la vez en lugar de los dos equipos | 8,94. Empate; va contra la idea del usuario. |
| Vida media de 8, 30 y sin recencia | 8,84, 8,94 y 8,99. Empatan; sin recencia, algo peor. |
| Freno del motor la mitad o el doble del medido | 9,01 y 8,85. Empate. |
| Últimos 20 en lugar de 40 | 8,91. Empate. |
| Nivel de la liga que da más peso a lo reciente (4 variantes) | 8,90 a 8,92. Sin ganancia. |
| Fuerza de cada equipo que evoluciona partido a partido (Kalman, 7 variantes) | 9,02 a 9,14. Empate o peor. |
| Descanso (jugó ayer) | Efecto propio −0,3 ± 1,5 puntos; del rival +1,5 ± 1,5. No se distingue de cero con 73 casos. Se devuelve el dato, no se ajusta. |
| Cuartos independientes entre sí | Empate. |
| Simular posesión a posesión (4 000 partidos por partido) | Empate en mitades y cuartos; márgenes demasiado abiertos (su 80 % cubre el 91,7 %). Fuera. |
| Reparto por cuartos propio de cada equipo | Con 23 partidos por equipo no se distingue del ruido. |
| Nivel de ritmo de la liga fijo en lugar de por fecha | En selección peor (error del total 14,64 contra 14,44); en la prueba, igual (13,01 contra 13,12). Se queda por fecha. |
| Inflar los empates a 48 minutos | En la primera ronda quitarlo mejoraba un pelo (−0,0007 [−0,0012, −0,0002], con las líneas antiguas) y se quitó. En la segunda vuelve, medido de los datos, por indicación de la revisión (ver abajo); mueve las probabilidades 0,3 puntos como mucho. |

Variantes probadas: 70 de las medias y 7 de la distribución en la primera ronda (en la prueba solo se miraron la propuesta y
la de ritmo fijo, anunciada antes). En la segunda: una del paso 1 (sin ajustar nada) y siete frenos, con una sola elección.

Cambios de la segunda ronda en el motor, pedidos por la revisión, cada uno con su prueba:

- La temporada en curso se elige antes de filtrar por fecha, como hace el modelo publicado: con solo la temporada pasada antes
  de la fecha ya no contesta.
- La probabilidad de prórroga sale de los datos: 17 empates en 424 partidos (4,0 %), cuando la curva del margen daba 11,4. Con
  10 empates «de liga» a cada lado para no fiarse de tan poco, el motor multiplica su probabilidad de empate por 1,26 (queda
  en torno al 3,3 %) y los saca de los finales por 1 o 2 puntos, que es donde faltan (hubo 25 y la curva daba 47).
- El sorteo de partidos (`draw`) y las fórmulas dan lo mismo en la prórroga (antes 0,78 contra 0,85 en «diferencia final de
  más de 1,5»).

No se hizo: estilo de equipo por componentes (SVD), ni bajas (la lista guardada se descargó después de los partidos: usarla
sería hacer trampa), ni un freno distinto para el total y para el margen (los datos lo sugieren, pero se vio después de mirar
la selección por familia: queda para partidos nuevos).

## Límites

- **Todos los partidos están ya mirados.** Lo dicho arriba.
- **Una sola temporada, dos meses.** Diferencias de 0,003 en log loss están al borde de lo que esta muestra distingue.
- **La anotación de la liga se movió**: los modelos esperaron 3,6 puntos de más en el total durante la selección y 2,0 de
  menos durante la prueba. Ninguno lo anticipa, y es lo que más pesa en los totales.
- **Totales por periodo**: en el total de la 1.ª mitad y en el del 1.er cuarto no hay ventaja demostrada sobre el promedio
  de la liga, y en la prueba el del 1.er cuarto salió peor.
- **Empates de un periodo**, cortos (ver arriba).
- **Ganador con empate y «empate no apuesta» por periodo**: no hay cuotas guardadas de esos mercados, así que no se pudo
  comprobar cómo los nombra ni cómo los liquida la casa.
- **Segunda mitad y cuartos 2 a 4** se calculan y no se publican (la casa no los vende antes del partido).
- **No ajusta por bajas ni por descanso.**
- **Principio de temporada**: hasta que los dos equipos lleven 15 partidos no hay números.
- **Contra la casa no hay nada probado.**

## Cómo repetir cada número

Desde la raíz del repositorio, con la carpeta de datos que tenga `nba/gold.db` (y `bwin_history.db` para la parte de la casa):

```
python tools/nba_team_check.py --data CARPETA --cut 2026-12-10 --jobs 2 --out predicciones.csv --typical
python tools/nba_shrink_check.py --data CARPETA --cut 2026-12-10 --jobs 2            # elige el freno; no abre la prueba
python tools/nba_shrink_check.py --data CARPETA --cut 2026-12-10 --jobs 2 --look     # y la mira (ya está mirada)
python -m pytest -q tests/test_nba_team_engine.py tests/test_nba_team_engine_typical.py tests/test_nba_team_engine_check.py tests/test_nba_team_markets.py tests/test_nba_shrink_check.py
```

La primera imprime todas las tablas del paso 1 (selección, prueba, todo y, cuando haya partidos posteriores al 22 de
diciembre, una parte «nuevos» solo con ellos), la calibración, la casa y los valores de `config/sports/nba_team.toml`. La
segunda y la tercera, las del freno. Guardan lo lento para la siguiente vez.

Cómo se conectaría el paso 1 al dossier y a la tarjeta: `docs/superpowers/plans/2026-12-23-nba-equipos-paso1-cableado.md`.
