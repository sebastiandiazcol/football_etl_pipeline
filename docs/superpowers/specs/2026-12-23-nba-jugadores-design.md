# Motor de jugadores NBA — diseño

Fecha: 2026-12-23. Rama `nba-jugadores`. Nada está conectado a la app ni llega a `main`: primero se ven los números
(`docs/superpowers/reports/2026-12-23-nba-jugadores-medicion.md`).

## 1. Pedido

- Especificación, sección 5: «Jugador: minutos x tasa. Puntos = triples, dobles y libres por separado, intentos x acierto.
  Rebotes y asistencias según oportunidades y rival. Incluye días seguidos, bajas, redistribución de uso, y paliza probable
  que recorte minutos. Prioridad: rebotes, asistencias, triples, y mercados por mitad y cuarto.»
- Mensaje del 2026-12-23: exprimir los últimos 20 a 40 partidos de un equipo y del otro, con la matemática más fuerte que
  ayude, en mercados poco competidos (especiales de jugador).
- Reglas: menos de 15 partidos, sin probabilidad; dispersión por posición y mercado con toda la muestra; el jugador con
  pocos minutos se acerca a su posición; cada número lleva el modelo usado y por qué; una pieza entra solo si predice mejor
  partidos no vistos; si casi empatan, la más simple.

## 2. Lo que había

`nba-simple-v3` (`sports/dossier.py`, `players()` y `player_props()`): minutos = media de los últimos 5; tasa por minuto de
los últimos 15 partidos encogida hacia la temporada y esta hacia el grupo titular/suplente (Gold no trae la posición);
rebotes, asistencias y triples con Poisson sobre un solo valor de minutos; puntos y combinadas con una normal. Medido en
113 partidos: demasiado seguro de sí mismo (cuando dice 65 % pasa 60 %; cuando dice 84 % pasa 78 %) y cargado hacia «más
de». La media simple de la temporada lo iguala o lo supera en rebotes, puntos y combinadas.

## 3. Enfoques probados y qué quedó

Todo se eligió con los 113 partidos anteriores al 2026-12-11 (selección). Los 78 posteriores se abrieron una sola vez, con
el motor ya cerrado. «Desviación» es la de Poisson con los minutos reales (mide solo la tasa); «log loss» es el de las
probabilidades de «más de» en las líneas. Menos es mejor en los dos.

| Pieza | Variantes | Resultado en selección | Decisión |
|---|---|---|---|
| Minutos esperados | media de 1, 2, 5, 10 y todos; medias con vida media 2, 4, 8 y 16; mezclas; 6 regresiones con descanso, local, titularidad y regreso de lesión | error medio 4.30 (hoy) → 4.14 (0.7 × reciente + 0.3 × ventana) en jugadores con 15 partidos o más; las regresiones no pasan de 4.16. En todos los que jugaron: 4.58 → 4.42 | la mezcla |
| Minutos como distribución | un valor contra 20 escenarios por tramo de minutos | rebotes 0.6313 → 0.6306; en selección dice 0.65 y pasa 0.65 (en los no vistos dice 0.65 y pasa 0.61; el modelo de hoy, 0.60) | escenarios |
| Tasa por minuto | dos niveles (reciente → temporada → posición) contra uno (ventana → posición); vida media 3, 5, 10, 15, 25, 40 y sin ella; forma de espacio de estados; posición contra titular/suplente | uno y dos niveles empatan (rebotes 1.1263 y 1.1253); lo reciente no aporta (vida media 10, 25 y sin ella: 1.1288, 1.1263 y 1.1277); la posición sí (1.1163 contra 1.1789 con titular/suplente). Contra la tasa de hoy, en las mismas filas: rebotes 1.151 → 1.118 | un nivel, sin recencia, hacia la posición |
| Triples | conteo directo contra intentos × acierto encogido | desviación 1.0881 → 1.0702 | intentos × acierto |
| Puntos | normal (hoy), binomial negativa directa, 3 × triples + 2 × dobles + libres | log loss 0.6862 (hoy), 0.6731 (directa), 0.6712 (compuesta); la compuesta explica sola la dispersión (0.976; 1 es exacto) | compuesta |
| Dispersión | Poisson contra binomial negativa, por posición y mercado | sabidos los minutos, rebotes 1.04, asistencias 0.98, triples 0.96: Poisson. Lo que sobra viene de los minutos | Poisson dentro de cada escenario |
| Combinadas | sumar dentro de cada escenario contra sumar distribuciones sueltas | empate (0.6703 y 0.6699); la correlación entre estadísticas, sabidos los minutos, es casi cero (≤ 0.085) | dentro del escenario: mismo costo y el simulador queda coherente |
| Rival | cociente bruto con cuatro exponentes, regresión de toda la liga y regresión con los partidos de los dos equipos, cuatro frenos cada una | triples −0.0017 [−0.0030, −0.0003]; puntos −0.0025 [−0.0044, −0.0006]; rebotes −0.0003 y asistencias −0.0010, con intervalos que cruzan el cero | regresión de los dos equipos; solo triples y puntos |
| Ritmo | posesiones esperadas y, como techo, las reales del partido | ni con las reales mejora (rebotes 0.6306 → 0.6306) | fuera |
| Minutos y estadísticas más que proporcionales | exponente por estadística | triples 1.41 y puntos 1.30, pero en probabilidades empata (0.5552 y 0.5555) | fuera |
| Días seguidos, local | en minutos y en tasas | no significativos | fuera |
| Paliza probable | margen esperado por diferencia de puntos y por la cuota del ganador (bwin) | por resultado final los titulares pierden 3 minutos en palizas; con lo que se sabe antes, nada medible | fuera; los escenarios ya traen esa cola |
| Bajas | lista de bajas guardada (repartir lo que venían jugando) y lista exacta de quién jugó (llenar los 240 minutos); son techos: en los datos se supieron después | lista de bajas: sin mejora (minutos 4.42 → 4.40); lista exacta: minutos 4.42 → 4.18 y rebotes 0.6307 → 0.6242 | las dos entran como dato opcional del contexto; la comparación principal no las usa |
| Redistribución de uso | cuadrar las tasas con el total habitual del equipo | sin mejora | fuera |

No se hicieron, por tiempo y prioridad: mercados por cuarto y por mitad (no hay estadísticas de jugador por cuarto en
Silver; habría que armarlas del jugada a jugada) y la factorización de zonas de tiro (NMF).

Lo que pasó en los 78 partidos no vistos (detalle en el informe): mejora en asistencias, triples (por poco), puntos y
combinadas; rebotes empata, y su tasa por minuto también (1.1554 hoy, 1.1556 el motor). La mejora se concentra en
jugadores de menos de 20 minutos, es decir, en los escenarios de minutos. Dar peso a lo reciente siguió sin ayudar. En la
zona de 62 % a 77 % el motor promete 2 puntos de más, igual que el modelo de hoy.

## 4. El motor elegido (`nba-jugadores-v1`)

Para cada jugador que jugó alguno de los últimos 5 partidos de su equipo, con los últimos 40 partidos del equipo como tope:

1. `minutos = 0.7 × media reciente (vida media 2 partidos) + 0.3 × media de la ventana`, en escala de 48 minutos.
2. Escenarios: `minutos × q`, con 20 valores de `q` (media 1) del tramo de minutos esperados, medidos de la historia.
3. Tasa de cada pieza (rebotes, asistencias, triples intentados, dobles, libres):
   `(conteo + k × tasa de la posición) / (minutos + k)`. Acierto de triples: `(triples + 200 × 0.353) / (intentos + 200)`.
4. Rival: multiplicador `exp(efecto de defensa del rival)` de una regresión de conteos con freno
   (`core.count_regression.fit_counts`) sobre los partidos de los dos equipos, dos filas por partido. Triples intentados
   concedidos para los triples; puntos concedidos para dobles y libres.
5. En cada escenario cada pieza es Poisson de media `tasa × minutos del escenario × rival`. Puntos y combinadas se suman
   dentro del escenario (convolución) y luego se promedian los escenarios.
6. Salida por mercado: media, probabilidad de cada conteo, probabilidad de cualquier línea, intervalo del 90 % del conteo,
   margen de error de la media (por la incertidumbre de la tasa), modelo, explicación y partidos usados. Un simulador
   devuelve partidos completos del jugador para cualquier otra combinación.

Con menos de 15 partidos: media sin probabilidad. Sin posición: se encoge hacia la media de la liga y se dice. Un dato que
falta deja ese mercado vacío. Rival con menos de 15 partidos: sin ajuste de rival, y se dice.

## 5. Costura con el motor de equipos

`GameContext` (en `sports/basketball/player_engine.py`) lleva todo lo que el motor de jugadores sabe del partido: equipos,
hora, posesiones esperadas, puntos esperados de cada equipo, ventaja del local, probabilidad de paliza, descanso, bajas
confirmadas, lista de disponibles y `team_factors`: un multiplicador por (equipo, pieza) que, si viene, reemplaza al ajuste
por rival propio. `default_context()` lo llena con los datos guardados. Lo que hoy usa el motor: bajas, disponibles y
`team_factors`. El techo medido dice dónde invertir: conocer el total del equipo en la misma estadística bajaría el log
loss de rebotes de 0.6306 a 0.6061; conocer el ritmo, nada.

## 6. Archivos

- `sports/basketball/player_math.py`: cuentas (minutos, tasas encogidas, distribuciones).
- `sports/basketball/rival.py`: ajuste por rival con `fit_counts`.
- `sports/basketball/player_engine.py`: contexto, parámetros y proyección.
- `config/sports/nba_players.toml`: parámetros, cada uno con cómo se midió.
- `tools/nba_player_check.py`: recorrido de producción y motor en las mismas líneas, tabla antes/después y valores típicos.
- Pruebas: `tests/test_nba_player_engine*.py`.

## 7. Para conectarlo (no se hizo; lo decide el usuario)

- `sports/basketball/gold.py`: añadir la posición del jugador (PG/SG/SF/PF/C, hoy solo en Silver) a `player_game`, o
  pasarla desde `sports/service.py`.
- `sports/dossier.py`: que `player_props()` pida las probabilidades al motor y muestre modelo, explicación e intervalos; el
  modelo de hoy queda como respaldo cuando el motor no da número.
- `sports/service.py`: construir el `GameContext` con las bajas que ya se muestran en el dossier.
- Mantener la regla de hoy de no dar probabilidad al jugador con menos de 15 partidos desde que volvió de una ausencia o
  cambió de rol (`_since_change` en `sports/dossier.py`): el motor no la tiene, y en los partidos no vistos esas filas
  prometieron 4.7 puntos de más [+1.7, +7.9] en la zona de 62 % a 77 %.
