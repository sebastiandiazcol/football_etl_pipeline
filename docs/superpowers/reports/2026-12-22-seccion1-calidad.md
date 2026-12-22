# Sección 1 (fuentes y calidad de datos), fútbol: antes y después

Medido el 22/12/2026 con los 555 partidos guardados (187 equipos). «Antes» es la base tal como estaba ese día. «Después» son los
mismos JSON de Bronze procesados con el código nuevo, sin red. La base real no se tocó: hay copia en
`data/backups/2026-12-22-antes-seccion1/`.

Se repite con:

```text
python -m tools.data_quality_report --data <base nueva> --before data/backups/2026-12-22-antes-seccion1
```

## Resultado

De las 1.110 filas de equipo y partido y las 26.196 de jugador, **ningún dato cambió por otro distinto**: o sigue igual, o pasó a «sin
dato» porque no cuadraba, o ahora existe y antes no. Aparte quedan los promedios móviles, que la app recalcula sola.

| Control | Antes | Después |
|---|---|---|
| Partido y equipo repetidos | 0 | 0 |
| Partido y jugador repetidos | 0 | 0 |
| Tiros | 14.499 | 14.324 |
| Tiros repetidos | 15 | 0 |
| Autogoles guardados como tiro y gol de quien se lo mete | 50 | 0 |
| Tiros en el minuto 0 | 1.335 | 0 |
| Tiros con minutos de adición | no existía | 1.261 |
| 1T + 2T distinto del total: córners | 13 | 0 |
| 1T + 2T distinto del total: amarillas | 10 | 0 |
| 1T + 2T distinto del total: tiros en el área | 6 | 0 |
| 1T + 2T distinto del total: tiros a puerta | 5 | 0 |
| 1T + 2T distinto del total: tiros fuera | 5 | 0 |
| 1T + 2T distinto del total: ocasiones claras | 4 | 0 |
| 1T + 2T distinto del total: tiros bloqueados | 3 | 0 |
| 1T + 2T distinto del total: palos | 1 | 0 |
| 1T + 2T distinto del total: goles, faltas, rojas, remates, pases | 0 | 0 |
| Tiros de los jugadores distintos de los del equipo | 2 | 0 |
| Minutos de un jugador fuera de 0 a 120 | 0 | 0 |
| Partidos sin goles por mitad | 20 | 2 |
| Partidos sin marcador a los 90 | 0 | 3 |
| Filas sin córners | 16 | 29 |
| Filas sin amarillas | 18 | 28 |
| Filas sin tiros a puerta | 80 | 85 |
| Filas sin remates | 76 | 78 |
| Filas sin xG | 92 | 92 |
| Marcas en `data_check` | no existía | 69, en 47 partidos |

## Qué explica cada diferencia

- **Minuto 0**: 365Scores escribe «90 + 2» y se leía como 0. Ahora el tiro es del minuto 90 con 2 de adición.
- **Tiros de menos (175)**: 15 repetidos, 57 de prórrogas, 53 penaltis de tandas y 50 autogoles. Las tandas contaban como tiros del
  partido, y un autogol como tiro a puerta y gol de quien se lo mete. En los partidos con prórroga siguen los 247 tiros de los 90
  minutos.
- **Sin córners, sin amarillas…**: son las filas que no cuadraban. Se saca esa estadística de ese partido, no el partido.
- **Sin marcador**: el 4865446 no trae marcador y estaba guardado como «−1 a −1», un empate. En 4870812 y 4899387 hubo prórroga y los
  goles con minuto no explican el marcador de los 90.
- **Goles por mitad**: 18 partidos los ganan con el marcador al descanso que da la API.
- **Quién marcó primero**: 13 partidos pasan a «sin dato». Un 7 a 0 decía «nadie marcó primero» porque la API no trae sus goles.
- **xG**: los 50 tiros que no lo traían (10 figuraban con 0) eran esos autogoles. Ahora todos los tiros tienen xG.

## Comprobaciones con datos reales (22/12/2026)

- **Tabla antes del partido**: calculada con los resultados bajados y comparada con la oficial de 365Scores. LaLiga, 20 de 20 equipos con
  jugados, ganados, empatados, perdidos, goles y puntos iguales, y la misma posición. Liga BetPlay, cuadrangulares: 8 de 8.
  LaLiga son 382 resultados en 21 peticiones (51 s); Liga BetPlay, 420 en 18 (43 s).
- **Muestra de 40**: con las páginas reales de un equipo guarda 51 partidos, de los que exactamente 40 son oficiales.
- **Una sola descarga**: con la base real, 0 partidos se vuelven a pedir.
- **Base compartida**, en Neon real (Postgres 18, en una rama temporal ya borrada): 554 partidos ocupan 10,4 MB; subirlos otra vez no
  transfiere ninguno. Un equipo vacío preparó 20 partidos en 24 s, solo pidió a la API los 2 jugados después de la copia, y la liga
  completa llegó en 2,5 s con el mismo promedio de goles que el PC.
- **La app completa**, sobre una copia de la base anterior y con la red real: la pasó sola al formato nuevo y analizó Aston Villa – Leeds
  (26/12) sin errores, con 62 peticiones. La segunda apertura no volvió a bajar ningún partido (8 peticiones: calendario, plantillas,
  cuotas y tabla) y un clic no pide nada. El paquete para la IA dice «Control de datos: 5 estadísticas excluidas en 3 partidos de la muestra».
- **Efecto en las probabilidades** (promedio de goles de la liga completa, 158 partidos ya jugados): log loss −0,0009 ± 0,0006 en goles y
  +0,0012 ± 0,0012 en 1X2. Sin diferencia medible.

## Revisión final

Un revisor independiente leyó todos los cambios. No encontró nada crítico: 4 hallazgos importantes y 13 menores. Se corrigieron los
importantes, los menores que tocaban una regla del encargo y tres cosas más vistas al corregir. Cada arreglo tiene una prueba que
fallaba antes. Las medidas de abajo repiten los guiones del propio revisor.

| Qué | Antes | Después |
|---|---|---|
| Rivales con fuerza en el primer análisis de un partido (26 de mediana) | 15 a 18 | todos, en 65 s |
| Cuotas de cierre con 6 partidos a la misma hora, sin base compartida (simulación) | 0 de 6 | 6 de 6 |
| Análisis programados que se registraban con el partido empezado (simulación, 16 horarios) | 8 | 0 |
| Peticiones de quien esperaba turno, después de un 429 a otra sesión | se enviaban | 0 |
| Plantillas de los equipos durante la pausa de 15 minutos | se pedían | no se piden |
| Dos máquinas pasando a la vez la base del registro al formato nuevo (PostgreSQL 16 real, 50 intentos) | 25 fallos | 0 |
| Un 429 al pedir la ficha de un partido por liquidar | gastaba un intento | no cuenta |
| Un corte de red en el único reintento de un partido incompleto | quedaba incompleto | se vuelve a pedir |
| Un partido que falla al construirse | se daba por hecho | queda fuera y se dice |
| Amarillas que un control dejó sin dato (8 de 510 partidos) | seguían en el perfil del árbitro en la nube | se corrigen |
| «Exportar» en la app | esperaba a liquidar partidos viejos, hasta 75 s | sale antes |
| Análisis de un partido ya jugado | la fuerza de los rivales usaba resultados posteriores | solo anteriores |
| Tarea de cuotas de cierre con Neon caído | «0 partidos» y terminaba bien | lo dice y falla |

El primer punto importaba: con la fuerza de solo una parte de los rivales, 17 de 49 partidos cambiaban 3 puntos o más en algún mercado
entre el primer análisis y el siguiente (el máximo, 9,4).

Los arreglos no cambian el modelo: 73.267 probabilidades de 49 partidos ya jugados dan lo mismo antes y después (diferencia máxima
4·10⁻¹⁶). Suite completa: 1.176 pruebas, 0 fallos.

Las decisiones tomadas en el camino y lo que queda aplazado están en `2026-12-22-seccion1-decisiones.md`.

## Lo que sigue faltando

- 365Scores muestra solo un año atrás. De la temporada anterior hay media: sirve para el promedio de goles, no para la tabla.
- 46 partidos no traen xG del equipo. Queda sin dato.
- La API no da el minuto de cada córner.
