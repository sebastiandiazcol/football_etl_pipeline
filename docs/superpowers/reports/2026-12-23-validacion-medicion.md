# Sección 9: validación por familia de mercado — medición

Fecha: 2026-12-23. Rama `validacion`. Nada de esto está conectado a la app ni publicado. Diseño:
`docs/superpowers/specs/2026-12-23-validacion-design.md`. Todas las tablas salen de `tools/validation_report.py` y de
`tools/validation_study.py` (comandos al final).

Cómo leer los números: el Brier mide cuánto se equivoca una probabilidad (menos es mejor). «Diferencia» = modelo −
mercado: **negativa quiere decir que el modelo se equivoca menos que la casa**. Entre corchetes va el intervalo del
90 %, que sale de repetir la cuenta 10 000 veces sorteando partidos enteros. Si el intervalo incluye el cero, la
diferencia puede ser azar.

## 1. En corto

- **Hoy ninguna familia de ningún deporte ha demostrado superar a la casa.** Con muestra suficiente (200+ selecciones
  y 30+ partidos) hay 6 familias: ninguna pasa la regla de hoy y ninguna pasa la propuesta.
- En esas 6 el modelo se equivoca más que bwin, no menos. En fútbol la diferencia es pequeña y puede ser azar: ganador
  +0.0043 [−0.0026, +0.0111] en 201 partidos y total +0.0042 [−0.0010, +0.0096]. En NHL no es azar: ganador +0.0094
  [+0.0043, +0.0144] en 333 partidos y total +0.0178 [+0.0063, +0.0294] en 109.
- **La regla de hoy no distingue ventaja de suerte.** Pide que el Brier del modelo sea igual o menor que el del
  mercado, por la diferencia que sea. Con datos inventados donde ninguna familia tiene ventaja, cada familia luce la
  etiqueta la mitad de los días y, de 8 familias, alguna la luce el 99.4 % de las veces. Con la regla propuesta, el
  4.7 %.
- **El caso que importa ya: ganador de NBA.** Le faltan 9 selecciones para llegar a 200. Su Brier es menor que el de
  bwin por muy poco (diferencia −0.0039 [−0.0160, +0.0079], 191 partidos) y el intervalo incluye el cero: una
  diferencia así o mejor saldría 30 de cada 100 veces con un modelo que no fuera mejor. Con la regla de hoy la familia
  pasaría el filtro en cuanto llegue a 200 si su Brier sigue por debajo, por poco que sea, y sus selecciones podrían
  salir como CON VALOR. Con la propuesta, no.
- Dinero: de 11 familias, solo en ganador de NBA las apuestas del modelo quedaron por encima de cero (+22.5 %
  [+3.1 %, +42.1 %] en 161 apuestas). Mirando 11 familias, que una salga así por suerte pasa 4 de cada 10 veces.
  Ninguna familia mejoró el precio de cierre.
- **El mejor de N mercados promete de más.** Eligiendo en cada partido el lado con más valor según el modelo solo, en
  fútbol prometía +35.8 % y devolvió −2.0 % [−22.6 %, +20.0 %]. Con la mezcla por defecto de la app (15 % modelo, 85 %
  cuota) la promesa baja a +0.5 % y ya no se distingue de lo que devolvió. En NHL ni la mezcla lo arregla: el lado que
  más le gusta al modelo devolvió −20.5 % [−29.8 %, −11.2 %], peor que un lado al azar (−8.2 %).
- El registro de la app tiene 2 partidos de fútbol liquidados que cuentan y ninguno de NBA o NHL en mi copia: no
  permite concluir nada todavía.
- Lo que falta es muestra, y mucha: para demostrar una ventaja pequeña (0.005 de Brier) harían falta entre 700 y 5900
  partidos según la familia; para una grande (0.010), entre 180 y 1500.

## 2. Cómo se midió

- **Prueba histórica.** Cada partido ya jugado se volvió a calcular con el código de hoy (futbol-v7 y los modelos
  actuales de NBA y NHL) usando solo lo anterior a su inicio, y se comparó con la última cuota de bwin sin margen. Una
  selección por mercado. Fútbol: 199 partidos y 1468 selecciones; NBA: 191 y 649; NHL: 333 y 990.
- **Registro de la app**: lo que la app guardó de verdad desde el 19/12 (apartado 9).
- **Evidencia para el veredicto** = prueba histórica + registro, las dos fuentes que suma la app, con cada partido una
  sola vez.
- **Familias**: las mismas de la app (`core.mixing.group`): ganador, hándicap, total, ambos marcan, córners…
- **Dinero**: la prueba histórica no guarda qué habría enseñado la app, así que las apuestas son las que haría el
  modelo solo (su probabilidad × cuota > 1), una unidad cada una, al último precio de bwin y a la apertura. «Contra el
  cierre» = cuota de apertura × probabilidad del cierre sin margen − 1: positiva querría decir que se apostó a mejor
  precio que el final.
- Las filas guardadas el 21/12, de las que sale el archivo que lee hoy la app (`config/w_evidence.csv`), dan el mismo
  veredicto: 6 familias examinadas y ninguna pasa. En fútbol son de un modelo anterior: 155 partidos en vez de 199.

## 3. Prueba histórica contra bwin

### Fútbol: 199 partidos del 15/09/2026 al 18/12/2026, 1468 selecciones

| Familia | Partidos | Selecciones | Brier modelo | Brier mercado | Diferencia [90 %] | Log loss modelo | Log loss mercado | Diferencia [90 %] | Favorito del modelo: dice → pasa (diferencia [90 %]) |
|---|---|---|---|---|---|---|---|---|---|
| ambos marcan | 40 | 79 | 0.2416 | 0.2257 | +0.0159 [+0.0048, +0.0275] | 0.6783 | 0.6435 | +0.0348 [+0.0113, +0.0595] | 64.6 % → 62.0 % (−2.6 % [−8.2 %, +3.4 %]) |
| córners | 40 | 48 | 0.2357 | 0.2422 | −0.0065 [−0.0216, +0.0079] | 0.6641 | 0.6775 | −0.0134 [−0.0441, +0.0158] | 55.8 % → 62.5 % (+6.7 % [−4.1 %, +17.7 %]) |
| ganador | 199 | 584 | 0.2018 | 0.1958 | +0.0061 [−0.0007, +0.0127] | 0.5913 | 0.5768 | +0.0145 [−0.0014, +0.0300] | 68.4 % → 71.1 % (+2.6 % [−0.0 %, +5.3 %]) |
| hándicap | 39 | 49 | 0.2391 | 0.2480 | −0.0089 [−0.0428, +0.0264] | 0.6732 | 0.6893 | −0.0161 [−0.0892, +0.0602] | 63.6 % → 59.2 % (−4.4 % [−17.7 %, +8.7 %]) |
| total | 199 | 708 | 0.2087 | 0.2040 | +0.0047 [−0.0007, +0.0102] | 0.6067 | 0.5960 | +0.0107 [−0.0018, +0.0237] | 67.8 % → 67.1 % (−0.7 % [−3.3 %, +1.9 %]) |

Dinero: apuestas que haría el modelo solo (su probabilidad × cuota > 1), una unidad cada una.

| Familia | Al último precio: apuestas y retorno [90 %] | A la apertura: apuestas y retorno [90 %] | Apertura contra el cierre [90 %] |
|---|---|---|---|
| ambos marcan | 40: −45.9 % [−64.8 %, −24.7 %] | 43: −27.6 % [−52.5 %, −1.7 %] | 43: −5.1 % [−7.1 %, −3.2 %] |
| córners | 30: −0.9 % [−30.5 %, +31.4 %] | 30: −1.9 % [−30.5 %, +26.9 %] | 30: −5.1 % [−7.0 %, −3.2 %] |
| ganador | 359: +4.5 % [−13.2 %, +22.8 %] | 332: +3.0 % [−18.4 %, +25.4 %] | 332: −5.0 % [−6.4 %, −3.5 %] |
| hándicap | 45: +15.6 % [−11.4 %, +41.7 %] | 44: +7.9 % [−20.6 %, +34.4 %] | 44: −5.9 % [−8.3 %, −3.3 %] |
| total | 414: −13.6 % [−24.2 %, −2.7 %] | 480: −7.4 % [−18.7 %, +4.1 %] | 480: −1.0 % [−2.4 %, +0.5 %] |

### NBA: 191 partidos del 19/11/2026 al 21/12/2026, 649 selecciones

| Familia | Partidos | Selecciones | Brier modelo | Brier mercado | Diferencia [90 %] | Log loss modelo | Log loss mercado | Diferencia [90 %] | Favorito del modelo: dice → pasa (diferencia [90 %]) |
|---|---|---|---|---|---|---|---|---|---|
| ganador | 191 | 191 | 0.2285 | 0.2324 | −0.0039 [−0.0160, +0.0079] | 0.6480 | 0.6584 | −0.0104 [−0.0369, +0.0159] | 64.5 % → 62.8 % (−1.6 % [−7.4 %, +4.1 %]) |
| hándicap | 97 | 279 | 0.2565 | 0.2502 | +0.0063 [−0.0115, +0.0243] | 0.7073 | 0.6936 | +0.0137 [−0.0236, +0.0514] | 58.6 % → 58.8 % (+0.1 % [−8.1 %, +8.2 %]) |
| total | 65 | 179 | 0.2508 | 0.2518 | −0.0010 [−0.0182, +0.0168] | 0.6957 | 0.6967 | −0.0010 [−0.0365, +0.0353] | 57.0 % → 57.0 % (−0.0 % [−9.9 %, +9.7 %]) |

Dinero: apuestas que haría el modelo solo (su probabilidad × cuota > 1), una unidad cada una.

| Familia | Al último precio: apuestas y retorno [90 %] | A la apertura: apuestas y retorno [90 %] | Apertura contra el cierre [90 %] |
|---|---|---|---|
| ganador | 161: +22.5 % [+3.1 %, +42.1 %] | 163: +26.1 % [+6.2 %, +46.9 %] | 163: −0.6 % [−2.6 %, +1.7 %] |
| hándicap | 210: +8.2 % [−9.8 %, +25.7 %] | 190: +8.3 % [−10.7 %, +27.4 %] | 190: −6.1 % [−6.9 %, −5.3 %] |
| total | 137: +6.5 % [−15.1 %, +28.0 %] | 127: +9.5 % [−12.6 %, +32.1 %] | 127: −5.4 % [−6.5 %, −4.4 %] |

### NHL: 333 partidos del 31/10/2026 al 21/12/2026, 990 selecciones

| Familia | Partidos | Selecciones | Brier modelo | Brier mercado | Diferencia [90 %] | Log loss modelo | Log loss mercado | Diferencia [90 %] | Favorito del modelo: dice → pasa (diferencia [90 %]) |
|---|---|---|---|---|---|---|---|---|---|
| ganador | 333 | 333 | 0.2404 | 0.2310 | +0.0094 [+0.0043, +0.0144] | 0.6737 | 0.6543 | +0.0194 [+0.0088, +0.0298] | 57.9 % → 57.1 % (−0.9 % [−5.3 %, +3.6 %]) |
| hándicap | 121 | 362 | 0.1949 | 0.1887 | +0.0062 [−0.0020, +0.0143] | 0.5790 | 0.5628 | +0.0162 [−0.0057, +0.0380] | 76.3 % → 72.4 % (−3.9 % [−8.2 %, +0.3 %]) |
| total | 109 | 295 | 0.2589 | 0.2410 | +0.0178 [+0.0063, +0.0294] | 0.7111 | 0.6749 | +0.0362 [+0.0122, +0.0604] | 58.3 % → 48.8 % (−9.5 % [−15.6 %, −3.3 %]) |

Dinero: apuestas que haría el modelo solo (su probabilidad × cuota > 1), una unidad cada una.

| Familia | Al último precio: apuestas y retorno [90 %] | A la apertura: apuestas y retorno [90 %] | Apertura contra el cierre [90 %] |
|---|---|---|---|
| ganador | 238: −19.5 % [−31.3 %, −7.9 %] | 195: −17.2 % [−30.0 %, −4.5 %] | 195: −5.5 % [−6.3 %, −4.6 %] |
| hándicap | 258: −8.8 % [−17.8 %, −0.1 %] | 248: −6.7 % [−15.5 %, +1.6 %] | 248: −5.7 % [−6.2 %, −5.3 %] |
| total | 216: −20.0 % [−33.8 %, −5.6 %] | 217: −9.6 % [−23.0 %, +4.0 %] | 217: −0.3 % [−1.9 %, +1.2 %] |

Lectura:

- Ninguna familia con 200+ selecciones tiene la diferencia a favor del modelo.
- Con poca muestra tienen la diferencia a favor córners y hándicap de fútbol y ganador y total de NBA, pero en las
  cuatro el intervalo incluye el cero: puede ser azar.
- Tienen la diferencia en contra, con intervalo que excluye el cero, ambos marcan de fútbol y ganador y total de NHL.
- Dinero al último precio: solo ganador de NBA queda por encima de cero. Cinco quedan claramente por debajo: ambos
  marcan y total de fútbol y las tres de NHL.
- Contra el cierre ninguna es positiva. Las más cercanas a cero son total de fútbol (−1.0 % [−2.4 %, +0.5 %]),
  ganador de NBA (−0.6 % [−2.6 %, +1.7 %]) y total de NHL (−0.3 % [−1.9 %, +1.2 %]); el resto está entre −5 % y −6 %,
  que es el margen de la casa.

## 4. Qué familias pasan

Regla de hoy: 200+ selecciones, 30+ partidos y Brier del modelo igual o menor que el del mercado. Regla propuesta:
además, que esa diferencia no se explique por azar al 5 %, repartido entre las familias examinadas (Holm).

| Deporte | Familia | Partidos | Selecciones | Muestra | Diferencia de Brier [90 %] | Regla de hoy | p | p corregido (Holm) | Benjamini-Hochberg | Contracción: P(ventaja > 0) | Regla propuesta |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Fútbol | ambos marcan | 42 | 85 | faltan 115 selecciones | +0.0142 [+0.0038, +0.0249] | no pasa | 0.984 | — | — | — | no pasa |
| Fútbol | córners | 40 | 48 | faltan 152 selecciones | −0.0065 [−0.0216, +0.0079] | no pasa | 0.241 | — | — | — | no pasa |
| Fútbol | ganador | 201 | 597 | llega | +0.0043 [−0.0026, +0.0111] | no pasa | 0.846 | 1.000 | 0.999 | 19 % | no pasa |
| Fútbol | hándicap | 41 | 67 | faltan 133 selecciones | −0.0236 [−0.0502, +0.0098] | no pasa | 0.105 | — | — | — | no pasa |
| Fútbol | total | 201 | 731 | llega | +0.0042 [−0.0010, +0.0096] | no pasa | 0.903 | 1.000 | 0.999 | 12 % | no pasa |
| NBA | ganador | 191 | 191 | faltan 9 selecciones | −0.0039 [−0.0160, +0.0079] | no pasa | 0.297 | — | — | — | no pasa |
| NBA | hándicap | 97 | 279 | llega | +0.0063 [−0.0115, +0.0243] | no pasa | 0.718 | 1.000 | 0.999 | 38 % | no pasa |
| NBA | total | 65 | 179 | faltan 21 selecciones | −0.0010 [−0.0182, +0.0168] | no pasa | 0.464 | — | — | — | no pasa |
| NHL | ganador | 333 | 333 | llega | +0.0094 [+0.0043, +0.0144] | no pasa | 0.999 | 1.000 | 0.999 | 0 % | no pasa |
| NHL | hándicap | 121 | 362 | llega | +0.0062 [−0.0020, +0.0143] | no pasa | 0.894 | 1.000 | 0.999 | 15 % | no pasa |
| NHL | total | 109 | 295 | llega | +0.0178 [+0.0063, +0.0294] | no pasa | 0.994 | 1.000 | 0.999 | 4 % | no pasa |

p = probabilidad de ver una diferencia así o mejor si el modelo no fuera mejor que el mercado. «p corregido» reparte
el 5 % entre las 6 familias examinadas. Las familias sin muestra no se examinan: su p es solo informativo. Otras siete
familias de fútbol solo existen en el registro, con 1 o 2 partidos (tarjetas, faltas, tarjeta roja, total por equipo,
descanso/final, gol en ambas mitades y gana sin recibir gol): no admiten intervalo.

**Con la regla de hoy pasan 0 familias; con la propuesta, 0; con las otras dos correcciones comparadas, 0.**

## 5. Calibración por tramos

Lo que el modelo dice del lado que ve más probable contra lo que pasó, con toda la evidencia del deporte. Diferencia
= pasa − dice: negativa quiere decir que promete de más.

| Fútbol | Partidos | Selecciones | Dice | Pasa | Diferencia [90 %] |
|---|---|---|---|---|---|
| 50–60 % | 192 | 461 | 55.3 % | 59.9 % | +4.6 % [+0.8 %, +8.2 %] |
| 60–70 % | 181 | 434 | 65.2 % | 67.5 % | +2.3 % [−1.3 %, +5.8 %] |
| 70–85 % | 201 | 629 | 76.5 % | 75.8 % | −0.7 % [−3.8 %, +2.3 %] |
| 85–100 % | 33 | 66 | 88.1 % | 89.4 % | +1.3 % [−9.4 %, +7.3 %] |

| NBA | Partidos | Selecciones | Dice | Pasa | Diferencia [90 %] |
|---|---|---|---|---|---|
| 50–60 % | 130 | 398 | 55.0 % | 62.6 % | +7.6 % [+1.4 %, +13.6 %] |
| 60–70 % | 90 | 177 | 64.0 % | 49.2 % | −14.8 % [−24.5 %, −5.6 %] |
| 70–85 % | 56 | 68 | 75.7 % | 67.6 % | −8.1 % [−19.9 %, +3.9 %] |
| 85–100 % | 6 | 6 | 86.2 % | 66.7 % | −19.6 % sin intervalo |

| NHL | Partidos | Selecciones | Dice | Pasa | Diferencia [90 %] |
|---|---|---|---|---|---|
| 50–60 % | 266 | 453 | 54.7 % | 51.0 % | −3.7 % [−7.9 %, +0.5 %] |
| 60–70 % | 144 | 218 | 64.8 % | 57.3 % | −7.5 % [−13.1 %, −1.9 %] |
| 70–85 % | 130 | 271 | 77.5 % | 74.2 % | −3.3 % [−7.7 %, +1.1 %] |
| 85–100 % | 48 | 48 | 87.4 % | 81.2 % | −6.2 % [−16.3 %, +2.4 %] |

- Fútbol: en el tramo de 70–85 %, donde más apuesta el usuario, dice 76.5 % y pasa 75.8 %. En 50–60 % se queda corto.
- NBA: en 60–70 % promete de más: dice 64.0 % y pasa 49.2 % (177 selecciones de 90 partidos).
- NHL: promete de más en los cuatro tramos; en 60–70 % el intervalo excluye el cero.

## 6. Otras miradas

Informativas: no deciden, y son muchas miradas sin corregir. «Peso» = la parte del modelo que, mezclada con la cuota,
habría acertado más: 0 quiere decir que el modelo no añade nada a la cuota; la regla de hoy (que el modelo solo iguale
o gane al mercado) equivale a un peso de 0.5 o más.

| Deporte | Familia | Contra la última cuota | Contra la apertura (partidos: diferencia) | Últimos partidos (partidos: diferencia) | Peso del modelo que habría acertado más [90 %] |
|---|---|---|---|---|---|
| Fútbol | ambos marcan | +0.0159 [+0.0048, +0.0275] | 40: +0.0149 [+0.0032, +0.0272] | 16: +0.0351 [+0.0176, +0.0538] | −1.55 [−2.69, −0.22] |
| Fútbol | córners | −0.0065 [−0.0216, +0.0079] | 40: −0.0019 [−0.0187, +0.0141] | 16: +0.0001 [−0.0237, +0.0218] | 1.31 [−0.65, 3.01] |
| Fútbol | ganador | +0.0061 [−0.0007, +0.0127] | 199: +0.0070 [+0.0004, +0.0134] | 80: +0.0084 [−0.0014, +0.0182] | 0.08 [−0.36, 0.55] |
| Fútbol | hándicap | −0.0089 [−0.0428, +0.0264] | 39: −0.0055 [−0.0380, +0.0277] | 16: +0.0130 [−0.0353, +0.0643] | 0.78 [−0.31, 1.89] |
| Fútbol | total | +0.0047 [−0.0007, +0.0102] | 199: +0.0035 [−0.0020, +0.0090] | 80: +0.0023 [−0.0042, +0.0087] | −0.01 [−0.58, 0.58] |
| NBA | ganador | −0.0039 [−0.0160, +0.0079] | 191: −0.0062 [−0.0179, +0.0054] | 77: +0.0078 [−0.0116, +0.0272] | 0.67 [0.16, 1.23] |
| NBA | hándicap | +0.0063 [−0.0115, +0.0243] | 97: +0.0045 [−0.0127, +0.0223] | 39: −0.0105 [−0.0365, +0.0163] | 0.23 [−0.56, 1.00] |
| NBA | total | −0.0010 [−0.0182, +0.0168] | 65: −0.0011 [−0.0179, +0.0159] | 26: −0.0154 [−0.0388, +0.0084] | 0.57 [−0.58, 1.87] |
| NHL | ganador | +0.0094 [+0.0043, +0.0144] | 333: +0.0067 [+0.0020, +0.0112] | 134: +0.0095 [+0.0017, +0.0174] | −0.88 [−1.61, −0.15] |
| NHL | hándicap | +0.0062 [−0.0020, +0.0143] | 121: +0.0060 [−0.0020, +0.0140] | 49: −0.0086 [−0.0189, +0.0017] | 0.05 [−0.56, 0.64] |
| NHL | total | +0.0178 [+0.0063, +0.0294] | 109: +0.0128 [+0.0006, +0.0250] | 44: +0.0286 [+0.0108, +0.0465] | −0.71 [−1.51, 0.06] |

- Contra la apertura de bwin el dibujo no cambia.
- En el último 40 % de los partidos tampoco aparece una ventaja clara en ninguna familia.
- Peso: solo en ganador de NBA el intervalo queda entero por encima de cero (0.67 [0.16, 1.23]). Es una mirada de
  once sin corregir y el intervalo no deja claro que llegue a 0.5: no es una prueba. En ganador de NHL y en ambos
  marcan de fútbol el peso es negativo: donde el modelo se aparta de la cuota, se aparta hacia el lado equivocado.

## 7. Cuánto falta

Partidos que harían falta para que una ventaja real de Brier de 0.005 o de 0.010 pasara la prueba 8 de cada 10 veces,
sola (al 5 %) y con la corrección por 6 familias (al 0.83 %), con la variación por partido medida en cada familia.
«Mínima hoy» = la ventaja más pequeña que la muestra de hoy detectaría con la corrección.

| Deporte | Familia | Partidos hoy | Desviación por partido | Mínima hoy | Ventaja 0.005, sola | Ventaja 0.005, con corrección | Ventaja 0.01, sola | Ventaja 0.01, con corrección |
|---|---|---|---|---|---|---|---|---|
| Fútbol | ambos marcan | 42 | 0.042 | 0.0207 | 427 | 723 | 107 | 181 |
| Fútbol | córners | 40 | 0.057 | 0.0294 | 817 | 1383 | 205 | 346 |
| Fútbol | ganador | 201 | 0.059 | 0.0135 | 872 | 1476 | 218 | 369 |
| Fútbol | hándicap | 41 | 0.119 | 0.0599 | 3478 | 5888 | 870 | 1472 |
| Fútbol | total | 201 | 0.046 | 0.0105 | 527 | 892 | 132 | 223 |
| NBA | ganador | 191 | 0.101 | 0.0236 | 2522 | 4271 | 631 | 1068 |
| NBA | hándicap | 97 | 0.107 | 0.0352 | 2844 | 4816 | 711 | 1204 |
| NBA | total | 65 | 0.086 | 0.0347 | 1845 | 3124 | 462 | 781 |
| NHL | ganador | 333 | 0.056 | 0.0099 | 772 | 1308 | 193 | 327 |
| NHL | hándicap | 121 | 0.055 | 0.0161 | 739 | 1251 | 185 | 313 |
| NHL | total | 109 | 0.073 | 0.0227 | 1332 | 2255 | 333 | 564 |

- Faltan selecciones para entrar en el examen: ganador de NBA 9, total de NBA 21, ambos marcan 115, hándicap de
  fútbol 133 y córners 152.
- Entrar en el examen no es pasar: con la muestra de hoy solo se vería una ventaja de 0.010 a 0.060 de Brier. Las
  diferencias medidas a favor del modelo van de 0.001 a 0.024 y todas quedan por debajo de la mínima de su familia.

## 8. El mejor de N mercados

En cada partido de la prueba histórica se miran k lados al azar (20 sorteos por partido) y se elige el de más valor
declarado. «Promete» = valor declarado medio del elegido; «devolvió» = su retorno real a la última cuota de bwin;
«corregido» = lo que promete tras restar la suerte esperada del mejor de k (solo donde el modelo trae intervalo: NBA
y NHL). Aquí van 1 lado y todos; la herramienta da también 2, 5 y 10.

| Fútbol, modelo solo: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 199 | −4.8 % | −6.6 % [−10.6 %, −2.4 %] | +1.8 % [−2.4 %, +5.8 %] | — |
| todos (13.4 de media) | 199 | +35.8 % | −2.0 % [−22.6 %, +20.0 %] | +37.8 % [+15.1 %, +58.9 %] | — |

| Fútbol, mezcla con w = 0.15: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 199 | −6.4 % | −6.6 % [−10.6 %, −2.4 %] | +0.2 % [−4.0 %, +4.1 %] | — |
| todos (13.4 de media) | 199 | +0.5 % | −2.1 % [−22.3 %, +20.0 %] | +2.5 % [−19.6 %, +22.8 %] | — |

| NBA, modelo solo: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 191 | −2.8 % | −2.6 % [−7.5 %, +2.5 %] | −0.2 % [−5.3 %, +4.7 %] | −2.8 % |
| todos (6.8 de media) | 191 | +21.9 % | +14.8 % [−1.4 %, +31.4 %] | +7.2 % [−9.7 %, +23.5 %] | −11.4 % |

| NBA, mezcla con w = 0.15: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 191 | −4.9 % | −2.6 % [−7.5 %, +2.5 %] | −2.3 % [−7.4 %, +2.6 %] | −4.9 % |
| todos (6.8 de media) | 191 | −0.8 % | +12.8 % [−3.4 %, +29.4 %] | −13.6 % [−30.2 %, +2.6 %] | −5.9 % |

| NHL, modelo solo: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 333 | −5.3 % | −8.2 % [−10.8 %, −5.6 %] | +2.9 % [+0.3 %, +5.5 %] | −5.3 % |
| todos (5.9 de media) | 333 | +10.2 % | −21.1 % [−30.3 %, −11.7 %] | +31.3 % [+21.7 %, +40.6 %] | −5.2 % |

| NHL, mezcla con w = 0.15: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 333 | −5.1 % | −8.2 % [−10.8 %, −5.6 %] | +3.2 % [+0.5 %, +5.8 %] | −5.1 % |
| todos (5.9 de media) | 333 | −2.5 % | −20.5 % [−29.8 %, −11.2 %] | +18.0 % [+8.7 %, +27.4 %] | −4.8 % |

Lo que gana por puro azar el mejor de N mercados sin ningún valor, en puntos de valor (cuota 1.80, intervalo del modelo de ±5 puntos):

| Mercados revisados (N) | Suerte esperada, en desviaciones | w = 0.15 | w = 0.50 | w = 1.00 |
|---|---|---|---|---|
| 1 | 0.00 | 0.0 % | 0.0 % | 0.0 % |
| 10 | 1.54 | 1.3 % | 4.2 % | 8.4 % |
| 30 | 2.04 | 1.7 % | 5.6 % | 11.2 % |
| 100 | 2.51 | 2.1 % | 6.9 % | 13.7 % |
| 300 | 2.88 | 2.4 % | 7.9 % | 15.7 % |
| 1000 | 3.24 | 2.7 % | 8.9 % | 17.7 % |

- Cuantos más lados se miran, más promete el elegido y no por eso devuelve más. En fútbol, con el modelo solo, la
  promesa pasa de −4.8 % (un lado) a +35.8 % (todos) y lo devuelto sigue en negativo (−6.6 % y −2.0 %).
- La mezcla con la cuota es la protección principal: con w = 0.15 la promesa de fútbol baja a +0.5 %. 0.15 es el peso
  por defecto de las familias sin muestra; en las que tienen muestra la app calcula el suyo (con estas filas: ganador
  de fútbol 0.17, total 0.12; hándicap de NBA 0.17; NHL ganador 0.06, hándicap 0.13 y total 0.01).
- En NHL el elegido devolvió 18 puntos menos de lo prometido incluso con la mezcla (+18.0 % [+8.7 %, +27.4 %]).
- La corrección propuesta resta poco cuando el peso del modelo es pequeño (2.4 puntos con 300 mercados y w = 0.15) y
  mucho cuando es grande (15.7 puntos con w = 1). En NBA y NHL deja el valor del elegido en negativo.
- **Límite**: aquí hay de 6 a 13 lados por partido; un dossier de fútbol revisa unos 194 mercados con cuota, uno de
  NBA 28 y uno de NHL 46. El tamaño real del efecto con cientos de mercados no se puede medir todavía.

## 9. Registro de la app

| Deporte | Partidos guardados | Con cuota | Selecciones con cuota por partido | Liquidados que cuentan | Selecciones |
|---|---|---|---|---|---|
| Fútbol | 4 | 4 | 194 | 2 | 122 |
| NBA | 4 | 4 | 28 | 0 | 0 |
| NHL | 5 | 5 | 46 | 0 | 0 |

- Con 2 partidos no se calcula ningún intervalo: no se puede concluir nada. La herramienta imprime los números por
  familia, pero no dicen nada todavía.
- Un tercer partido de fútbol liquidado no tiene fecha guardada y la propia regla de la app lo deja fuera.
- En mi copia los resultados de NBA y NHL acaban el 21/12 y los partidos del registro son posteriores.

## 10. La regla de hoy contra la propuesta, con datos inventados

Aquí se sabe la verdad porque los datos se fabrican: 8 familias del tamaño de las de hoy, 2000 repeticiones.

| Escenario | Regla | Alguna etiqueta falsa | Etiquetas falsas de media | Ventajas reales encontradas |
|---|---|---|---|---|
| ninguna familia con ventaja | hoy | 99.4 % | 4.01 | — |
| ninguna familia con ventaja | prueba sin corregir | 32.6 % | 0.40 | — |
| ninguna familia con ventaja | Holm | 4.7 % | 0.05 | — |
| ninguna familia con ventaja | Benjamini-Hochberg | 5.0 % | 0.06 | — |
| ninguna familia con ventaja | contracción | 5.1 % | 0.06 | — |
| una con ventaja real de 0.010 | hoy | 98.6 % | 3.54 | 100.0 % |
| una con ventaja real de 0.010 | prueba sin corregir | 28.7 % | 0.35 | 94.2 % |
| una con ventaja real de 0.010 | Holm | 4.6 % | 0.05 | 76.8 % |
| una con ventaja real de 0.010 | Benjamini-Hochberg | 7.5 % | 0.09 | 77.5 % |
| una con ventaja real de 0.010 | contracción | 6.6 % | 0.08 | 46.9 % |
| tres con ventaja real de 0.010 | hoy | 95.9 % | 2.53 | 99.2 % |
| tres con ventaja real de 0.010 | prueba sin corregir | 22.1 % | 0.25 | 83.8 % |
| tres con ventaja real de 0.010 | Holm | 3.9 % | 0.04 | 60.4 % |
| tres con ventaja real de 0.010 | Benjamini-Hochberg | 9.4 % | 0.11 | 69.4 % |
| tres con ventaja real de 0.010 | contracción | 6.7 % | 0.07 | 63.3 % |
| todas peores que el mercado por 0.005 | hoy | 78.0 % | 1.49 | — |
| todas peores que el mercado por 0.005 | prueba sin corregir | 6.9 % | 0.07 | — |
| todas peores que el mercado por 0.005 | Holm | 0.5 % | 0.01 | — |
| todas peores que el mercado por 0.005 | Benjamini-Hochberg | 0.5 % | 0.01 | — |
| todas peores que el mercado por 0.005 | contracción | 1.3 % | 0.01 | — |

- Sin ninguna ventaja real, la regla de hoy da de media 4 etiquetas falsas de 8: es una moneda al aire por familia.
- Aunque todas las familias sean algo peores que el mercado (0.005 de Brier, parecido a lo medido hoy en fútbol), la
  regla de hoy da alguna etiqueta el 78 % de las veces. La propuesta, el 0.5 %.
- El precio: una ventaja real de 0.010 la encuentra el 77 % de las veces en vez del 100 %. Pero lo que la regla de hoy
  encuentra no sirve de prueba, porque encuentra igual lo que no existe.

Una familia sin ventaja, mirada cada vez que llega un partido (del partido 67 al 400; 10 000 repeticiones):

| Regla | Con etiqueta en una sola mirada | Parte de los días con etiqueta | Con etiqueta algún día |
|---|---|---|---|
| hoy | 50.4 % | 50.1 % | 86.4 % |
| prueba al 5 % | 5.0 % | 5.0 % | 22.1 % |
| prueba al 0.83 % (6 familias) | 0.9 % | 0.9 % | 5.6 % |
| prueba al 0.5 % | 0.6 % | 0.5 % | 3.6 % |

Con 6 familias examinadas la prueba deja la etiqueta falsa en el 0.9 % de los días. Que una familia sin ventaja la
luzca algún día de la temporada pasa el 5.6 % de las veces; eso no se corrige (decisión 6).

## 11. Qué vería distinto el usuario si se conecta

- **Hoy, nada.** Ninguna familia pasa ninguna de las dos reglas, así que la app no marca CON VALOR por familia ni
  antes ni después. En NHL la etiqueta ya está apagada en la configuración.
- **En unos 9 partidos de NBA.** Con la regla de hoy, ganador de NBA podría empezar a marcar CON VALOR si su Brier
  sigue por debajo del de bwin, aunque sea por poco. Con la propuesta seguiría apagado hasta que la diferencia no se
  explique por azar: con la muestra de hoy tendría que ser de 0.024 de Brier, seis veces la medida. Ojo con el
  orden: esos 9 partidos llegan de golpe si se regenera el archivo de la prueba histórica (la NBA juega unos 6 al día),
  así que la regla nueva debería conectarse antes de regenerarlo, o a la vez.
- En el dossier, la tabla de familias tendría dos columnas más («p corregido» y «¿demostrada?») y el motivo del
  filtro diría «familia sin ventaja demostrada sobre el mercado (200+ selecciones, 30+ partidos)».
- Junto a «Mercados revisados: N» aparecería cuánto se le resta al valor por haber elegido entre N. Con w = 0.15,
  cuota 1.80 e intervalo del modelo de ±5 puntos: 1.7 puntos con 28 mercados (NBA), 1.8 con 46 (NHL) y 2.3 con 194
  (fútbol). Para conservar el 3 % que pide CON VALOR, una selección de fútbol tendría que enseñar algo más del 5 %.
- La etiqueta solo puede hacerse más difícil de ganar, nunca más fácil.

Los cambios exactos de cada archivo están en el diseño, apartado 5.

## 12. Qué no está demostrado y límites

- **Que algún modelo supere a la casa**: no está demostrado en ninguna familia de ningún deporte.
- El registro de la app es demasiado corto. Todo lo medido viene de la prueba histórica.
- La prueba histórica compara con bwin; el usuario apuesta en Rushbet o BetPlay. No hay historia de esas cuotas.
- Los ajustes de los modelos se eligieron mirando esta misma temporada: eso favorece al modelo, no al mercado.
- La prueba usa los partidos anteriores como están guardados hoy. Con el código de hoy salen 199 partidos de fútbol
  con cuota de bwin; el archivo que lee la app tiene 155, de un modelo anterior. En córners, en los mismos días, hoy
  salen 48 selecciones y el archivo tiene 32 (Brier del modelo 0.2357 contra 0.2235). No verifiqué la causa.
- De 777 partidos de fútbol guardados, 222 no tienen el detalle crudo en mi copia; no audité qué cambia eso.
- La corrección del mejor de N no se pudo comprobar con el número real de mercados. En fútbol tampoco se pudo
  aplicar, porque las filas de su prueba histórica no guardan el intervalo del modelo.
- No se pudo medir qué devolvieron las selecciones que la app enseñó como CON VALOR o CANDIDATA: el registro copiado
  no trae esa tabla.
- La prueba elegida da por bueno un modelo sin ventaja entre el 5.2 % y el 5.4 % de las veces en el peor caso
  inventado, algo más del 5 % que promete. Al nivel que se usa tras la corrección (0.5 %), entre 0.50 % y 0.57 %.
- Con unos 30 partidos los intervalos del 90 % cubren algo menos (87–88 %).

## 13. Decisiones tomadas y qué pasa si están mal

1. **Decide el Brier; el log loss se enseña.** Es la medida de la regla de hoy y está acotado. Si está mal: una
   familia demasiado segura en los extremos podría pasar; por eso van al lado el log loss y la calibración.
2. **Riesgo total del 5 %, de un solo lado.** Si es laxo: uno de cada 20 conjuntos de familias sin ventaja daría
   alguna etiqueta falsa. Si es estricto: una ventaja real tarda más en demostrarse.
3. **p con la t de Student y el error del remuestreo**, no con el percentil. Si está mal: con resultados muy extremos
   podría quedarse corta; el Brier está acotado, riesgo bajo.
4. **Corrección de Holm.** Si está mal: se pierde potencia; con tres ventajas reales encuentra el 60 % frente al 69 %
   de Benjamini-Hochberg.
5. **Se examinan las familias que llegan a 200 y 30, de los tres deportes juntos.** Cuando entra una familia nueva el
   listón sube para todas (de 0.83 % a 0.71 % con siete): una familia que pasaba por poco puede dejar de pasar.
6. **Mirar todos los días no se corrige.** Si está mal: una familia sin ventaja luce la etiqueta algún día con un
   5.6 % de probabilidad en la temporada. Remedio: revisar el veredicto cada cierto número de partidos nuevos.
7. **Regla nueva = la de hoy y además la prueba.** Si está mal: una ventaja real pero pequeña no recibiría la
   etiqueta en años, y CON VALOR casi no se encendería en ganador, hándicap y total.
8. **La corrección del dossier supone mercados independientes.** Como se mueven juntos, resta de más: puede esconder
   algún valor real. No se pudo comprobar con el número real de mercados.
9. **La medición principal usa filas regeneradas hoy**, no el archivo que lee la app. Si está mal: los números de
   fútbol difieren de los del archivo; el veredicto es el mismo con los dos.
10. **El retorno es el de las apuestas del modelo solo**, no el de las selecciones con los filtros de la app, porque
    la prueba histórica no los guarda. Si está mal: el retorno de CON VALOR podría ser otro; no hay con qué medirlo.

## 14. Preguntas que solo el usuario puede contestar

1. Con la regla propuesta, CON VALOR casi no se encenderá en ganador, hándicap y total hasta juntar cientos o miles de
   partidos. ¿Lo prefiere así, o prefiere la regla de hoy sabiendo que es una moneda al aire?
2. «Superar al mercado», ¿es que el modelo solo acierte más que la casa (regla de hoy), o basta con que mejore a la
   casa al mezclarse con ella (peso mayor que cero)? Lo segundo es más fácil; no lo he cambiado.
3. ¿Se aplica el recorte por el mejor de N al 3 % de valor que pide CON VALOR?
4. ¿Está bien un riesgo total del 5 % de dar alguna etiqueta falsa?

## 15. Cómo repetirlo

```
python -m tools.validation_report DATOS --rebuild FILAS --out informe.md --tables TABLAS
python -m tools.validation_report DATOS --rows FILAS --out informe.md --tables TABLAS
python -m tools.validation_report DATOS --out informe.md
python -m tools.validation_study
python -m pytest -q tests/test_validation.py tests/test_validation_report.py tests/test_validation_study.py
```

- La primera regenera las filas con el modelo de hoy (fútbol, unos 5 minutos; DATOS debe ser la carpeta `data` de
  `FOOTBALL_DATA_DIR`) y escribe las tablas de los apartados 3 a 9. La segunda reutiliza filas ya regeneradas. La
  tercera usa las filas guardadas en `DATOS/market_backtest` (las del 21/12).
- La cuarta da las tablas del apartado 10 y la de tamaño del diseño (unos 5 minutos).
- No descargan nada y no escriben en la carpeta de datos. Semilla fija: dos corridas dan el mismo archivo.
