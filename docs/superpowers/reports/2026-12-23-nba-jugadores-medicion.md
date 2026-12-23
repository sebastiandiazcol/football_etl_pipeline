# Jugadores NBA: antes y después

Motor `nba-jugadores-v1` contra el modelo de hoy (`nba-simple-v3`), rama `nba-jugadores`. No está conectado a la app.
Todo sale de partidos ya jugados, analizados como si faltara jugarlos: cada uno solo con partidos de días anteriores. El
modelo de hoy se llamó de verdad (`sports.dossier.players` y `player_props`), no se reescribió. Los dos modelos se miden en
las mismas líneas: la línea central del modelo de hoy y sus dos vecinas (un punto arriba y uno abajo). Cada fila es un
jugador que jugó, un mercado y una línea. Se usa log loss y Brier de «más de»: menos es mejor. Entre corchetes va el
intervalo del 90 % remuestreando partidos enteros: si no cruza el cero, la diferencia no se explica por azar.

Esto mide si el motor predice mejor que el modelo de hoy y si dice la verdad con sus porcentajes. No mide si le gana a la
casa: no hay historia de cuotas de jugador para comprobarlo.

## Resumen

- En 78 partidos que no se usaron para elegir nada, el motor predice mejor en asistencias, triples (por poco), puntos y
  las cuatro combinadas. En rebotes empata.
- La mejora está sobre todo en jugadores de menos de 20 minutos. En los de 20 o más (los que suelen tener línea), rebotes,
  asistencias y triples juntos empatan; puntos y combinadas mejoran poco. Por mercado, ahí solo asistencias mejora claro.
- Calibración donde se apuesta (62 % a 77 %): en los partidos no vistos los dos modelos prometen 2 puntos de más. El motor
  no es mejor que el de hoy en eso.
- El motor da probabilidad a 266 jugador-partido en los que el modelo de hoy se abstiene (jugadores que volvieron de una
  ausencia o cambiaron de rol). Ahí se pasó de confiado: dijo 68 % y pasó 63 %. Esa cobertura extra no está probada.
- Los minutos son la gran incógnita. Saber exactamente quién juega mejora todo; la lista de bajas guardada, no.

## Veredicto: 78 partidos no vistos (del 2026-12-11 al 2026-12-21)

1.627 jugador-partido y 37.367 filas; los dos modelos dan probabilidad en 24.245.

| Mercado | Filas | Log loss antes | Ahora | Diferencia | Brier antes | Ahora | Diferencia | |
|---|---|---|---|---|---|---|---|---|
| Rebotes | 3.085 | 0.6486 | 0.6466 | −0.0021 [−0.0087, +0.0045] | 0.2284 | 0.2273 | −0.0011 [−0.0041, +0.0019] | empate |
| Asistencias | 2.911 | 0.6273 | 0.6183 | −0.0090 [−0.0141, −0.0040] | 0.2179 | 0.2145 | −0.0034 [−0.0056, −0.0013] | mejora |
| Triples | 2.657 | 0.5603 | 0.5536 | −0.0067 [−0.0127, −0.0004] | 0.1914 | 0.1886 | −0.0029 [−0.0053, −0.0003] | mejora, justa |
| Puntos | 3.120 | 0.6862 | 0.6736 | −0.0126 [−0.0204, −0.0049] | 0.2466 | 0.2404 | −0.0062 [−0.0099, −0.0025] | mejora |
| Puntos + rebotes + asistencias | 3.122 | 0.6894 | 0.6728 | −0.0166 [−0.0241, −0.0089] | 0.2481 | 0.2400 | −0.0081 [−0.0118, −0.0044] | mejora |
| Puntos + rebotes | 3.121 | 0.6873 | 0.6713 | −0.0160 [−0.0235, −0.0080] | 0.2471 | 0.2393 | −0.0078 [−0.0115, −0.0040] | mejora |
| Puntos + asistencias | 3.119 | 0.6889 | 0.6727 | −0.0162 [−0.0238, −0.0082] | 0.2479 | 0.2399 | −0.0080 [−0.0116, −0.0041] | mejora |
| Rebotes + asistencias | 3.110 | 0.6713 | 0.6605 | −0.0108 [−0.0179, −0.0033] | 0.2392 | 0.2341 | −0.0051 [−0.0084, −0.0017] | mejora |
| Los ocho juntos | 24.245 | 0.6595 | 0.6482 | −0.0114 [−0.0161, −0.0066] | 0.2343 | 0.2289 | −0.0054 [−0.0076, −0.0031] | mejora |

### Según los minutos que espera el modelo de hoy (78 no vistos)

Con 20 minutos o más el jugador suele tener línea en la casa. Este corte no se usó para elegir nada.

| Grupo | Filas | Antes | Ahora | Diferencia de log loss | |
|---|---|---|---|---|---|
| 20 o más: rebotes | 2.175 | 0.6508 | 0.6543 | +0.0035 [−0.0047, +0.0115] | empate |
| 20 o más: asistencias | 2.134 | 0.6253 | 0.6171 | −0.0082 [−0.0140, −0.0024] | mejora |
| 20 o más: triples | 1.972 | 0.5651 | 0.5616 | −0.0034 [−0.0109, +0.0043] | empate |
| 20 o más: puntos | 2.181 | 0.6872 | 0.6814 | −0.0058 [−0.0153, +0.0038] | empate |
| 20 o más: rebotes + asistencias + triples | 6.281 | 0.6152 | 0.6126 | −0.0026 [−0.0070, +0.0016] | empate |
| 20 o más: puntos y combinadas | 10.894 | 0.6872 | 0.6784 | −0.0088 [−0.0169, −0.0009] | mejora, justa |
| 20 o más: los ocho | 17.175 | 0.6609 | 0.6543 | −0.0066 [−0.0126, −0.0007] | mejora, justa |
| Menos de 20: rebotes + asistencias + triples | 2.372 | 0.6120 | 0.5978 | −0.0142 [−0.0202, −0.0084] | mejora |
| Menos de 20: puntos y combinadas | 4.698 | 0.6786 | 0.6511 | −0.0274 [−0.0364, −0.0178] | mejora |
| Menos de 20: los ocho | 7.070 | 0.6562 | 0.6332 | −0.0230 [−0.0299, −0.0157] | mejora |

## Los 191 partidos (recorrido completo; incluye los 113 con los que se eligió el motor)

3.974 jugador-partido, 91.441 filas, los dos modelos en 56.378. No es un veredicto: sirve para ver el tamaño con más datos.

| Mercado | Antes | Ahora | Diferencia de log loss | Con 20 minutos o más |
|---|---|---|---|---|
| Rebotes | 0.6488 | 0.6375 | −0.0112 [−0.0156, −0.0070] | −0.0062 [−0.0112, −0.0017] |
| Asistencias | 0.6239 | 0.6155 | −0.0084 [−0.0116, −0.0050] | −0.0075 [−0.0112, −0.0038] |
| Triples | 0.5642 | 0.5537 | −0.0106 [−0.0145, −0.0065] | −0.0094 [−0.0142, −0.0047] |
| Puntos | 0.6862 | 0.6709 | −0.0153 [−0.0201, −0.0105] | −0.0123 [−0.0185, −0.0064] |
| Puntos + rebotes + asistencias | 0.6900 | 0.6701 | −0.0199 [−0.0252, −0.0146] | |
| Puntos + rebotes | 0.6879 | 0.6691 | −0.0188 [−0.0241, −0.0137] | |
| Puntos + asistencias | 0.6889 | 0.6714 | −0.0176 [−0.0226, −0.0126] | |
| Rebotes + asistencias | 0.6705 | 0.6562 | −0.0143 [−0.0191, −0.0095] | |
| Los ocho juntos | 0.6596 | 0.6449 | −0.0146 [−0.0178, −0.0115] | −0.0121 [−0.0161, −0.0082] |

En los 113 partidos de selección la mejora de rebotes fue −0.0181 [−0.0235, −0.0125]; en los 78 no vistos, −0.0021. Esa
parte no se repitió y por eso el veredicto de rebotes es empate.

## Calibración: lo que dice contra lo que pasa

Lado que el modelo ve favorito con probabilidad entre 62 % y 77 % (cuotas 1.30 a 1.60), en las filas donde los dos modelos
dan número. «Promete de más» es lo que dice menos lo que pasa, con su intervalo del 90 %.

| | Modelo | Filas | Dice | Pasa | Promete de más |
|---|---|---|---|---|---|
| 78 no vistos, rebotes + asistencias + triples | hoy | 3.709 | 69.4 % | 67.3 % | +2.0 [+0.8, +3.2] |
| | motor | 3.594 | 69.1 % | 67.0 % | +2.1 [+0.9, +3.4] |
| 78 no vistos, puntos y combinadas | hoy | 1.358 | 65.9 % | 64.7 % | +1.3 [−0.5, +3.0] |
| | motor | 4.418 | 66.9 % | 65.9 % | +1.0 [−1.3, +3.3] |
| Los 191, rebotes + asistencias + triples | hoy | 8.791 | 69.2 % | 67.4 % | +1.8 [+1.1, +2.5] |
| | motor | 8.554 | 69.1 % | 68.2 % | +0.9 [+0.1, +1.6] |
| Los 191, puntos y combinadas | hoy | 3.057 | 65.8 % | 64.5 % | +1.4 [+0.1, +2.7] |
| | motor | 10.019 | 66.7 % | 67.3 % | −0.6 [−2.1, +1.0] |
| 113 de selección, rebotes + asistencias + triples | hoy | 5.082 | 69.1 % | 67.5 % | +1.7 [+0.9, +2.6] |
| | motor | 4.960 | 69.1 % | 69.1 % | −0.1 [−0.9, +0.7] |

- En selección el motor quedó exacto, pero ahí sus escenarios de minutos se midieron con esos mismos partidos. La cifra
  honesta es la de los no vistos: los dos modelos prometen 2 puntos de más en rebotes, asistencias y triples.
- Por mercado en los no vistos (dice → pasa): rebotes, hoy 68.9 → 65.6 y motor 68.7 → 67.3; asistencias, hoy 69.4 → 67.6 y
  motor 69.1 → 66.5; triples, hoy 70.0 → 69.7 y motor 69.8 → 67.2; puntos, hoy 64.2 → 61.9 (147 filas) y motor 66.7 → 64.4
  (837 filas).
- En puntos y combinadas el modelo de hoy casi nunca se aleja del 50 %; el motor da tres veces más filas en la zona con un
  desvío parecido.
- En los extremos el motor sí es más fiel (no vistos, rebotes + asistencias + triples): cuando el modelo de hoy dice 84 %
  pasa 80 %; cuando el motor dice 84 % pasa 82 %. Cuando dicen 16 %: hoy pasa 23 %, motor 18 %.

## Minutos

Error medio de los minutos esperados, todos los jugadores que jugaron: 4.66 → 4.48 en los 78 no vistos (4.61 → 4.44 en los
191). Con los minutos reales (imposible de saber antes) el log loss de rebotes bajaría de 0.631 a 0.555 en selección: casi
todo lo que falta por predecir en estos mercados son los minutos.

## Referencias simples (78 no vistos, log loss)

| Mercado | Media de la posición × sus minutos | Media simple de la temporada | Modelo de hoy | Motor |
|---|---|---|---|---|
| Rebotes | 0.7479 | 0.6548 | 0.6486 | 0.6466 |
| Asistencias | 0.7677 | 0.6286 | 0.6273 | 0.6183 |
| Triples | 0.6491 | 0.5562 | 0.5603 | 0.5536 |
| Puntos | | 0.6821 | 0.6862 | 0.6736 |

El motor supera a la media simple en rebotes (−0.0083 [−0.0158, −0.0008]), asistencias (−0.0103 [−0.0158, −0.0048]) y
puntos (−0.0085 [−0.0148, −0.0022]); en triples empata con ella (−0.0026 [−0.0094, +0.0038]).

## Cobertura: donde solo el motor da número

- Jugador-partido con probabilidad en los no vistos: modelo de hoy 1.039, motor 1.305, de 1.627.
- Los 266 de más son jugadores con menos de 15 partidos desde que volvieron de una ausencia (3 o más partidos del equipo
  sin jugar; 207 casos) o desde que cambiaron de titular a suplente o al revés (59 casos). El modelo de hoy ahí reinicia
  la cuenta y no da probabilidad; el motor cuenta todos sus partidos de la ventana (mediana 19).
- En esas filas no hay modelo de hoy con qué comparar. Contra la media de la posición el motor es mucho mejor (rebotes
  −0.0372 [−0.0706, −0.0025]; asistencias −0.0744 [−0.1063, −0.0434]; triples −0.1308 [−0.1589, −0.1040]).
- Pero promete de más: en la zona de 62 % a 77 % dijo 68.2 % y pasó 63.4 %: +4.7 puntos [+1.7, +7.9] (2.175 filas). En
  selección no se veía (dijo 68.2 %, pasó 69.1 %: −0.9 [−3.9, +2.2]); en los 191 queda en +2.3 [0.0, +4.5].
- Conclusión: esa cobertura extra no está probada. Al conectar el motor conviene mantener la regla de hoy (sin
  probabilidad para quien acaba de volver o de cambiar de rol) hasta medirlo con más partidos.

## Líneas reales de la casa

Solo hay líneas guardadas de 2 partidos del 2026-12-19: 118 filas con los dos modelos. Log loss 0.6920 → 0.7016
(+0.0096 [−0.0040, +0.0215]). Con dos partidos no se puede decir nada.

## Qué aporta cada pieza (113 partidos de selección)

| Pieza | Efecto |
|---|---|
| Tasa encogida hacia la posición, en vez de últimos 15 → temporada → titular/suplente | desviación de rebotes 1.151 → 1.118; asistencias 1.166 → 1.150 (1.557 filas con tasa de los dos) |
| Triples como intentos × acierto encogido | desviación 1.088 → 1.070 |
| Minutos como 20 escenarios en vez de un valor | log loss de rebotes 0.6313 → 0.6306; en selección arregla el exceso de confianza |
| Puntos = 3 × triples + 2 × dobles + libres | log loss 0.6731 (conteo directo) → 0.6712; hoy 0.6862 |
| Rival (triples intentados y puntos concedidos) | triples −0.0017 [−0.0030, −0.0003]; puntos −0.0025 [−0.0044, −0.0006] |
| Tope de 20 partidos en vez de 40 | empate (rebotes 0.6306 y 0.6307; asistencias 0.6145 y 0.6134); con 40 hay más jugadores con probabilidad |

«Desviación» es la de Poisson usando los minutos reales: mide solo la tasa por minuto.

### La misma cuenta en los 78 no vistos (hecha después de abrirlos, sin cambiar el motor)

Tasa por minuto del motor contra la de hoy, con los minutos reales, en 1.259 filas:

| Estadística | Hoy | Motor | Diferencia | Solo 20 minutos o más |
|---|---|---|---|---|
| Rebotes | 1.1554 | 1.1556 | +0.0002 [−0.0163, +0.0162] | −0.0060 [−0.0270, +0.0135] |
| Asistencias | 1.1674 | 1.1613 | −0.0061 [−0.0173, +0.0056] | −0.0175 [−0.0313, −0.0039] |
| Triples (conteo directo) | 1.0573 | 1.0357 | −0.0216 [−0.0358, −0.0074] | −0.0260 [−0.0445, −0.0075] |
| Puntos (conteo directo) | 2.4768 | 2.4514 | −0.0254 [−0.0490, −0.0020] | −0.0218 [−0.0520, +0.0070] |

- La ventaja de la tasa de rebotes vista en selección no se repitió: empata con la de hoy.
- Dar más peso a lo reciente sigue sin ayudar en los no vistos: con vida media de 10 partidos empeoran rebotes
  (+0.0100 [+0.0014, +0.0189]) y triples (+0.0139 [+0.0055, +0.0224]).
- En jugadores de menos de 20 minutos la tasa del motor no es mejor que la de hoy (rebotes +0.0142 [−0.0150, +0.0440];
  asistencias +0.0195 [−0.0021, +0.0407]). Ahí la mejora viene de tratar los minutos como distribución.

Esta cuenta sale de las tablas de investigación (tasas con las medias de posición al día), no de la herramienta del repo.

## Si se confirma quién juega (techos: en estos datos eso se supo después del partido)

Diferencia de log loss contra el motor sin esa información, 78 no vistos:

| | Error de minutos | Rebotes | Asistencias | Triples | Puntos |
|---|---|---|---|---|---|
| Lista de bajas guardada (`availability`) | 4.48 → 4.45 | +0.0038 [−0.0019, +0.0093] | +0.0014 [−0.0038, +0.0061] | −0.0007 [−0.0058, +0.0039] | −0.0014 [−0.0099, +0.0065] |
| Lista exacta de quién jugó | 4.48 → 4.21 | −0.0105 [−0.0154, −0.0058] | −0.0057 [−0.0098, −0.0018] | −0.0018 [−0.0059, +0.0022] | −0.0092 [−0.0166, −0.0021] |

La lista de bajas, tal como está guardada, no ayuda. Saber la rotación exacta sí, pero eso no se conoce antes del partido:
es el techo de lo que daría confirmar alineaciones.

## Dónde podría sumar un motor de equipos (techos, selección)

Dándole al motor números reales del mismo partido: el total del equipo en esa estadística baja el log loss de rebotes de
0.6306 a 0.6061, asistencias de 0.6135 a 0.5927 y triples de 0.5552 a 0.5265. El ritmo real (posesiones) no cambia nada.
Los puntos reales del equipo ayudan en asistencias (0.6069) y triples (0.5489). Un motor de equipos solo aportará la parte
de eso que logre predecir.

## Probado y descartado (empate o peor en selección)

Tasas con más peso a lo reciente (vidas medias de 3 a 40 partidos y dos niveles); binomial negativa en rebotes,
asistencias, triples y libres; minutos que rinden más que proporcional; días seguidos y localía; paliza probable (por
diferencia de puntos y por la cuota del ganador de bwin: con cuota de favorito de 80 % o más los titulares juegan 1.1
minutos menos, sin intervalo claro); cuadrar las tasas con el total habitual del equipo; rival en rebotes y asistencias;
total y hándicap de la casa como entorno (solo hay 14 y 19 partidos con ese dato antes del corte: no se pudo elegir nada con
ellos). No se hicieron: mercados por cuarto y mitad, y zonas de tiro (NMF).

## Lo que no está probado

- Que le gane a la casa. Solo hay líneas reales de 2 partidos.
- Rebotes: empate en partidos no vistos. Triples: el intervalo roza el cero.
- En jugadores de 20 minutos o más, en los 78 no vistos solo asistencias mejora con claridad; rebotes, asistencias y
  triples juntos empatan.
- Que sus porcentajes sean fieles donde se apuesta: en los no vistos promete 2 puntos de más, igual que el modelo de hoy.
- La cobertura extra (jugadores que vuelven o cambian de rol): ahí prometió 4.7 puntos de más.
- El tope de 40 partidos: ningún equipo llevaba más de 30.
- Las líneas son las centrales del modelo de hoy y sus vecinas, no las de la casa.
- No se midió el error en toda la distribución (CRPS): el modelo de hoy no la entrega. El Brier de las tres líneas hace
  de sustituto.
- Las posiciones salen de Silver y son una por jugador; Gold no las tiene.
- Redistribución de uso cuando falta un compañero: solo se probó cuadrar las tasas con el total habitual del equipo.
  En rebotes y triples empeora; en puntos, sabiendo quién juega, hay un indicio (desviación 2.508 → 2.493) que no se
  llevó a probabilidades. No se hizo la regresión «con y sin el compañero», ni rebotes como parte de los rebotes
  disponibles, ni asistencias como parte de los tiros anotados del equipo.
- Variantes probadas: unas 1.100 combinaciones de rejilla para tasas y minutos y unas 50 variantes de modelo, todas antes
  del corte. Los partidos no vistos se abrieron una sola vez, con el motor ya cerrado (commit 9e620e0). Lo que se miró
  después (cortes por minutos, cobertura, tasas) no cambió el motor.

## Cómo reproducir

```
python tools/nba_player_check.py --data <carpeta con gold.db, silver.db y odds.db de NBA> --jobs 4 --cache <carpeta> --out tabla.csv
python tools/nba_player_check.py --data <carpeta> --cache <carpeta> --scenario lineup      # techo: quién jugó
python tools/nba_player_check.py --data <carpeta> --cache <carpeta> --scenario absences    # lista de bajas guardada
python tools/nba_player_check.py --data <carpeta> --cache <carpeta> --max-games 20
python tools/nba_player_check.py --data <carpeta> --typical                                # valores del .toml
python -m pytest -q tests/test_nba_player_engine.py tests/test_nba_player_engine_math.py tests/test_nba_player_engine_rival.py tests/test_nba_player_engine_check.py
```

La primera orden imprime, para selección, no vistos y todo: la tabla por mercado, la calibración por tramos, la zona de
62 % a 77 % con su intervalo, los cortes por minutos esperados y las filas que solo cubre el motor. La primera corrida
tarda unos 6 minutos con 2 procesos (lo lento es el modelo de hoy, unos 3 segundos por partido); con `--cache`, las
siguientes tardan unos 25 segundos.
