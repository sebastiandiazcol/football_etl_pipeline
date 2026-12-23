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

- En 78 partidos que no se usaron para elegir nada, el motor predice mejor en asistencias, triples, puntos y las cuatro
  combinadas. En rebotes empata.
- La mejora se concentra en jugadores de pocos minutos. En jugadores de 20 minutos o más (los que suelen tener línea), en
  esos 78 partidos solo asistencias mejora con claridad; rebotes, triples y puntos empatan.
- El motor da probabilidad a más jugadores: 1.305 de 1.627 jugador-partido, contra 1.039 del modelo de hoy.
- Los minutos son la gran incógnita. Saber exactamente quién juega mejora todo; la lista de bajas guardada, no.
- Ninguno de los dos modelos está del todo calibrado en los partidos no vistos: en la zona de 62 % a 77 % los dos dicen
  hasta 3 puntos más de lo que pasa.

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

### Solo jugadores de 20 minutos o más según el modelo de hoy (los que suelen tener línea)

| Mercado | Filas | Antes | Ahora | Diferencia de log loss | |
|---|---|---|---|---|---|
| Rebotes | 2.175 | 0.6508 | 0.6543 | +0.0035 [−0.0047, +0.0115] | empate |
| Asistencias | 2.134 | 0.6253 | 0.6171 | −0.0082 [−0.0140, −0.0024] | mejora |
| Triples | 1.972 | 0.5651 | 0.5616 | −0.0034 [−0.0109, +0.0043] | empate |
| Puntos | 2.181 | 0.6872 | 0.6814 | −0.0058 [−0.0153, +0.0038] | empate |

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

En los 113 partidos de selección la mejora de rebotes fue −0.0181 [−0.0235, −0.0125]; en los 78 no vistos, −0.0021. Esa
parte no se repitió y por eso el veredicto de rebotes es empate.

## Calibración: lo que dice contra lo que pasa

Lado que el modelo ve favorito con probabilidad entre 62 % y 77 % (cuotas 1.30 a 1.60):

| | Antes dice | Pasa | Ahora dice | Pasa |
|---|---|---|---|---|
| Rebotes, 78 no vistos | 68.9 % | 65.6 % (1.458 filas) | 68.7 % | 67.3 % (1.409) |
| Asistencias, 78 no vistos | 69.4 % | 67.6 % (1.281) | 69.1 % | 66.5 % (1.243) |
| Triples, 78 no vistos | 70.0 % | 69.7 % (970) | 69.8 % | 67.2 % (942) |
| Puntos, 78 no vistos | 64.2 % | 61.9 % (147) | 66.7 % | 64.4 % (837) |
| Rebotes, los 191 | 68.8 % | 66.7 % | 68.7 % | 69.0 % |
| Asistencias, los 191 | 69.3 % | 67.3 % | 69.1 % | 67.0 % |
| Triples, los 191 | 69.8 % | 68.5 % | 69.8 % | 68.8 % |
| Puntos, los 191 | 64.0 % | 62.6 % (318) | 66.5 % | 66.3 % (1.873) |

Por tramos, rebotes + asistencias + triples en los 78 no vistos: cuando el modelo de hoy dice 65 % pasa 60 %, y cuando
dice 84 % pasa 80 %; el motor dice 65 % y pasa 61 %, dice 84 % y pasa 82 %. En puntos y combinadas el modelo de hoy casi
nunca se aleja del 50 % y aun así se pasa (dice 63 %, pasa 57 %); el motor dice 64 % y pasa 65 %, dice 73 % y pasa 76 %.
En los partidos de selección el motor quedó casi exacto (dice 69.1 %, pasa 69.1 %), pero ahí los escenarios de minutos se
midieron con esos mismos partidos: la cifra honesta es la de los no vistos.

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

## Cobertura y líneas reales de la casa

- Jugador-partido con probabilidad: modelo de hoy 1.039, motor 1.305, de 1.627 (no vistos). El motor exige 15 partidos con
  minutos en la ventana; el de hoy, que los últimos 15 sean todos válidos. En esos 266 de más no hay con qué comparar.
- Líneas reales guardadas: 2 partidos del 2026-12-19, 118 filas con los dos modelos. Log loss 0.6920 → 0.7016
  (+0.0096 [−0.0040, +0.0215]). Con dos partidos no se puede decir nada.

## Qué aporta cada pieza (113 partidos de selección)

| Pieza | Efecto |
|---|---|
| Tasa encogida hacia la posición, en vez de últimos 15 → temporada → titular/suplente | desviación de rebotes 1.151 → 1.126; asistencias 1.166 → 1.150 |
| Triples como intentos × acierto encogido | desviación 1.088 → 1.070 |
| Minutos como 20 escenarios en vez de un valor | log loss de rebotes 0.6313 → 0.6306; arregla el exceso de confianza |
| Puntos = 3 × triples + 2 × dobles + libres | log loss 0.6731 (conteo directo) → 0.6712; hoy 0.6862 |
| Rival (triples intentados y puntos concedidos) | triples −0.0017 [−0.0030, −0.0003]; puntos −0.0025 [−0.0044, −0.0006] |
| Tope de 20 partidos en vez de 40 | empate (rebotes 0.6306 y 0.6307; asistencias 0.6145 y 0.6134); con 40 hay más jugadores con probabilidad |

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
- En jugadores de 20 minutos o más, en los 78 no vistos solo asistencias mejora con claridad.
- El tope de 40 partidos: ningún equipo llevaba más de 30.
- Las líneas son las centrales del modelo de hoy y sus vecinas, no las de la casa.
- No se midió el error en toda la distribución (CRPS): el modelo de hoy no la entrega. El Brier de las tres líneas hace
  de sustituto.
- Las posiciones salen de Silver y son una por jugador; Gold no las tiene.
- Variantes probadas: unas 1.100 combinaciones de rejilla para tasas y minutos y unas 50 variantes de modelo, todas antes
  del corte. Los partidos no vistos se abrieron una sola vez, con el motor ya cerrado (commit 9e620e0).

## Cómo reproducir

```
python tools/nba_player_check.py --data <carpeta con gold.db, silver.db y odds.db de NBA> --jobs 4 --cache <carpeta> --out tabla.csv
python tools/nba_player_check.py --data <carpeta> --cache <carpeta> --scenario lineup      # techo: quién jugó
python tools/nba_player_check.py --data <carpeta> --cache <carpeta> --scenario absences    # lista de bajas guardada
python tools/nba_player_check.py --data <carpeta> --cache <carpeta> --max-games 20
python tools/nba_player_check.py --data <carpeta> --typical                                # valores del .toml
python -m pytest -q tests/test_nba_player_engine.py tests/test_nba_player_engine_math.py tests/test_nba_player_engine_rival.py tests/test_nba_player_engine_check.py
```

La primera corrida tarda unos 6 minutos con 2 procesos (lo lento es el modelo de hoy, unos 3 segundos por partido); con
`--cache`, las siguientes tardan unos 25 segundos.
