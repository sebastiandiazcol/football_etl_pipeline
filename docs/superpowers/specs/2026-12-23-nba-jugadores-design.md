# Motor de jugadores NBA — diseño

Fecha: 2026-12-23, tercera vuelta: el motor queda conectado al dossier en la rama `nba-jugadores-conexion` (sale de
`main`). Nada está publicado: publicar lo aprueba el usuario. Los números están en
`docs/superpowers/reports/2026-12-23-nba-jugadores-medicion.md`.

## 0. Decisiones del coordinador (2026-12-23, después de la revisión)

Son del coordinador, no del autor del motor:

1. El motor sigue adelante para los ocho mercados: en ninguno es peor que el modelo de hoy, en conjunto es mejor, sus «más
   de» están mejor calibrados en conjunto y trae la costura de escenarios y el simulador que necesitan el dossier y la
   simulación. El informe dice arriba, sin rodeos, que para titulares habituales es tan bueno como la media de la temporada
   y no mejor.
2. Ajuste por rival: apagado. No pasó la regla del propio motor en los partidos no vistos. Costo si es un error: como
   mucho 0.003 de log loss en puntos.
3. La abstención (sin probabilidad para quien acaba de volver o de cambiar de rol) pasa a ser regla del motor, igual a la
   del modelo de hoy.

Tercera vuelta (2026-12-23, al aceptar la segunda y ordenar la conexión; también del coordinador):

4. Los escalones altos de triples que prometían de más en selección (vistos mercado por mercado después de la mirada a
   los no vistos): el motor se queda como está. 11 de 96 casillas con intervalo que excluye el cero es lo que da el azar,
   los partidos no vistos no lo repiten, y cambiar algo ahora sería elegir con esos partidos a la vista. La idea de un
   factor de la liga reciente por pieza queda pendiente, con su prueba escrita desde ya (sección 11).
5. Ajuste por rival apagado, abstención igual a la del modelo de hoy, posición desde `position_role` y no usar la lista
   de bajas guardada: aceptado.
6. Versión: la del deporte (`model_version`) sigue siendo `nba-simple-v3`. Subirla reiniciaría la cuenta de partidos por
   versión de los mercados principales, cuyo cálculo no cambia. Cada fila de jugador lleva su propio `model_name`
   (`nba-jugadores-v1`, o `nba-simple-v3` cuando se cae al modelo simple) y su `why`; la cabecera dice los dos nombres.
7. Valores típicos: se publica con ellos medidos al día, su fecha de corte sale en «De dónde sale cada dato» y hay un
   aviso en palabras llanas cuando tienen más de 28 días. Rehacerlos es una orden más un commit hecho a mano; no hay
   tarea programada.
8. Las cautelas del motor van en el dossier como un párrafo fijo, en español llano.

Del autor de la conexión, no del coordinador (queda para su revisión): **el motor solo lleva a un jugador si conoce su
posición.** Sin ella los rebotes salen sesgados según la posición (medido: sección 8). Gold en `main` todavía no trae la
columna `position_role`, así que con los datos de hoy la conexión no cambia ningún número y el dossier lo avisa; el
motor entra solo, sin tocar código, cuando esa columna llegue a Gold.

## 1. Pedido

- Especificación, sección 5: «Jugador: minutos x tasa. Puntos = triples, dobles y libres por separado, intentos x acierto.
  Rebotes y asistencias según oportunidades y rival. Incluye días seguidos, bajas, redistribución de uso, y paliza probable
  que recorte minutos. Prioridad: rebotes, asistencias, triples, y mercados por mitad y cuarto.»
- Mensaje del 2026-12-23: exprimir los últimos 20 a 40 partidos de un equipo y del otro, con la matemática más fuerte que
  ayude, en mercados poco competidos (especiales de jugador).
- Reglas: menos de 15 partidos, sin probabilidad; dispersión por posición y mercado con toda la muestra; el jugador con
  pocos minutos se acerca a su posición; cada número lleva el modelo usado y por qué; una pieza entra solo si predice mejor
  partidos no vistos; si casi empatan, la más simple.
- Lo que vende la casa (mirada del coordinador del 2026-12-23): además de una línea «más de / menos de» por jugador y
  mercado, escaleras de un solo lado «N o más» (solo el «Sí»): 476 ofertas en un partido. Ahí están las cuotas bajas
  (1.30 a 1.60) en las que apuesta el usuario. La app todavía no las lee.

## 2. Lo que había

`nba-simple-v3` (`sports/dossier.py`, `players()` y `player_props()`): minutos = media de los últimos 5; tasa por minuto de
los últimos 15 partidos encogida hacia la temporada y esta hacia el grupo titular/suplente; rebotes, asistencias y triples
con Poisson sobre un solo valor de minutos; puntos y combinadas con una campana (normal). Sin probabilidad con menos de 15
partidos, contados desde que el jugador volvió de una ausencia de 3 partidos o más o cambió de titular a suplente.
Medido: promete de más en los «más de» (3 a 4 puntos) y, en jugadores de 20 minutos o más, en los 191 partidos predice
peor que la media simple de la temporada del propio jugador (+0.0066 de log loss [+0.0020, +0.0112]).

## 3. Enfoques probados y qué quedó

Todo se eligió con los 113 partidos anteriores al 2026-12-11 (selección). Los 78 posteriores (no vistos) se miraron dos
veces: una al cerrar la primera versión y otra, única, al final de la segunda vuelta. «Desviación» es la de Poisson con
los minutos reales (mide solo la tasa); «log loss» es el de las probabilidades de «más de». Menos es mejor en los dos.

| Pieza | Variantes | Resultado en selección | Decisión |
|---|---|---|---|
| Minutos esperados | media de 1, 2, 5, 10 y todos; medias con vida media 2, 4, 8 y 16; mezclas; 6 regresiones con descanso, local, titularidad y regreso de lesión | error medio 4.30 (hoy) → 4.14 (0.7 × reciente + 0.3 × ventana) en jugadores con 15 partidos o más; las regresiones no pasan de 4.16 | la mezcla. Es la pieza que más aporta: sola explica −0.0086 de los −0.0112 de mejora en los no vistos y −0.0083 de los −0.0156 en selección |
| Minutos como distribución | un valor contra 20 escenarios por tramo de minutos; 100 escenarios (segunda vuelta) | en log loss casi no se nota (rebotes 0.6313 → 0.6306); lo que hace es quitar el exceso de confianza: «más de» a 70 % o más, sin escenarios promete 5.0 puntos de más y con ellos 1.8. Con 100 escenarios, empate | 20 escenarios |
| Tasa por minuto | dos niveles (reciente → temporada → posición) contra uno (ventana → posición); vida media 3, 5, 10, 15, 25, 40 y sin ella; forma de espacio de estados; posición contra titular/suplente | uno y dos niveles empatan (rebotes 1.1263 y 1.1253); lo reciente no aporta; la posición sí (1.1163 contra 1.1789 con titular/suplente). En probabilidades: −0.0039 en selección, que no se repitió en los no vistos (−0.0003) | un nivel, sin recencia, hacia la posición |
| Triples | conteo directo contra intentos × acierto encogido | desviación 1.0881 → 1.0702 | intentos × acierto |
| Puntos | campana (hoy), binomial negativa directa, 3 × triples + 2 × dobles + libres | log loss 0.6862 (hoy), 0.6731 (directa), 0.6712 (compuesta) | compuesta |
| Dispersión | Poisson contra binomial negativa, por posición y mercado | sabidos los minutos, rebotes 1.04, asistencias 0.98, triples 0.96 (1 es Poisson exacto) | Poisson dentro de cada escenario |
| Combinadas | sumar dentro de cada escenario contra sumar distribuciones sueltas | empate (0.6703 y 0.6699) | dentro del escenario: mismo costo y el simulador queda coherente |
| Rival | cociente bruto con cuatro exponentes, regresión de toda la liga y regresión con los partidos de los dos equipos, cuatro frenos cada una | selección: triples −0.0017 [−0.0030, −0.0003], puntos −0.0025 [−0.0044, −0.0006]. No vistos: triples +0.0014 [+0.0001, +0.0029] (peor), puntos −0.0003 [−0.0024, +0.0019] (empate) | APAGADO por decisión del coordinador, tomada después de ver los no vistos. El código queda (`enabled = true` en el archivo de parámetros lo enciende) |
| Abstención tras ausencia o cambio de rol | dar número con 15 partidos en la ventana (primera versión) contra exigir 15 desde el cambio (regla de hoy) | la primera versión daba número a 266 jugador-partido no vistos más que el modelo de hoy y ahí, en la zona de 62 % a 77 %, prometió 4.7 puntos de más [+1.7, +7.9] | regla de hoy, por decisión del coordinador; con sus mismos cuatro valores, sin probar otros |
| Ritmo | posesiones esperadas y, como techo, las reales del partido | ni con las reales mejora | fuera |
| Minutos y estadísticas más que proporcionales | exponente por estadística | empate en probabilidades (0.5552 y 0.5555) | fuera |
| Días seguidos, local | en minutos y en tasas | no significativos | fuera |
| Paliza probable | margen esperado por diferencia de puntos y por la cuota del ganador (bwin) | con lo que se sabe antes del partido, nada medible | fuera; los escenarios traen esa cola |
| Bajas | lista de bajas guardada (repartir lo que venían jugando) y lista exacta de quién jugó (llenar los 240 minutos); son techos: en los datos se supieron después | lista de bajas: sin mejora en las líneas y PEOR en los escalones (a 70 % o más promete 3.2 puntos de más contra 0.4 sin ella). Lista exacta: minutos 4.42 → 4.18 y log loss −0.0119 | las dos quedan como dato opcional del contexto; la comparación principal no las usa y la receta de conexión dice no pasar la lista guardada |
| Redistribución de uso | cuadrar las tasas con el total habitual del equipo | sin mejora | fuera |

No se hicieron: mercados por cuarto y por mitad (no hay estadísticas de jugador por cuarto en Silver; habría que armarlas
del jugada a jugada), la factorización de zonas de tiro (NMF), rebotes como parte de los rebotes disponibles y asistencias
como parte de los tiros anotados del equipo.

## 4. El motor elegido (`nba-jugadores-v1`)

Para cada jugador que jugó alguno de los últimos 5 partidos de su equipo, con los últimos 40 partidos del equipo como tope:

1. `minutos = 0.7 × media reciente (vida media 2 partidos) + 0.3 × media de la ventana`, en escala de 48 minutos.
2. Escenarios: `minutos × q`, con 20 valores de `q` (media 1) del tramo de minutos esperados, medidos de la historia.
3. Tasa de cada pieza (rebotes, asistencias, triples intentados, dobles, libres):
   `(conteo + k × tasa de la posición) / (minutos + k)`. Acierto de triples: `(triples + 200 × 0.353) / (intentos + 200)`.
4. En cada escenario cada pieza es Poisson de media `tasa × minutos del escenario`. Puntos y combinadas se suman dentro
   del escenario (convolución) y luego se promedian los escenarios.
5. Sin probabilidad (queda la media, con el motivo en palabras): menos de 15 partidos con minutos en la ventana, o menos
   de 15 desde que el jugador volvió de una ausencia (el equipo jugó 3 partidos o más sin él) o desde que cambió de rol
   (titularidades de sus últimos 5 partidos contra las anteriores, diferencia de 0.6 o más, con 10 partidos o más). Es
   la regla del modelo de hoy; `player_math.since_change` la repite y una prueba la compara con la función de hoy en 300
   historias al azar. En los 191 partidos del recorrido los dos modelos dan o niegan probabilidad en las mismas filas.
6. Rival: apagado (ver sección 0). Encendido, multiplica triples por lo que el rival concede en triples intentados y
   dobles y libres por lo que concede en puntos, con una regresión de conteos sobre los partidos de los dos equipos.

Qué entrega por jugador y mercado (`StatProjection`): media; probabilidad de cada conteo; `prob_over(línea)`;
`at_least(N)` para las ofertas «N o más» (es `prob_over(N − 0.5)`: «10 o más» es «más de 9.5», no «más de 10» ni «más de
10.5»); entre qué conteos cae 9 de cada 10 veces; margen de error de la media; modelo, explicación en palabras y partidos
usados. `PlayerProjection.prob_interval(mercado, línea)` da entre qué valores queda la probabilidad si la media está en
un extremo u otro de su margen (lo que el dossier muestra hoy como «IC 90 %»). `PlayerProjection.sample()` devuelve
partidos simulados completos del jugador, para cualquier otra combinación.

Sin posición conocida el motor, llamado suelto, encoge hacia la media de la liga y lo dice; conectado al dossier, a ese
jugador no lo lleva el motor (secciones 8 y 9). Un dato que falta deja ese mercado sin número, nunca en 0. Las explicaciones usan nombres en español (rebotes, triples intentados, base, pívot), no nombres de columnas.

La versión `nba-jugadores-v1` es esta configuración (rival apagado, abstención). Con el rival encendido nunca se publicó
ni se guardó nada.

## 5. Costura con el motor de equipos

`GameContext` (en `sports/basketball/player_engine.py`) lleva todo lo que el motor de jugadores sabe del partido: equipos,
hora, posesiones esperadas, puntos esperados de cada equipo, ventaja del local, probabilidad de paliza, descanso, bajas
confirmadas, lista de disponibles y `team_factors`: un multiplicador por (equipo, pieza) que, si viene, se aplica a la
tasa de esa pieza. `default_context()` lo llena con los datos guardados. Lo que hoy usa el motor: bajas, disponibles y
`team_factors`. El techo medido dice dónde invertir: conocer el total del equipo en la misma estadística bajaría el log
loss de rebotes de 0.6306 a 0.6061; conocer el ritmo, nada.

## 6. Archivos

- `sports/basketball/player_math.py`: cuentas (minutos, tasas encogidas, distribuciones, regla de ausencia y cambio de rol).
- `sports/basketball/rival.py`: ajuste por rival con `fit_counts` (apagado).
- `sports/basketball/player_engine.py`: contexto, parámetros y proyección.
- `config/sports/nba_players.toml`: parámetros, cada uno con cómo se midió; escalones de la casa; columna de la posición;
  fecha de los valores típicos (`typical_cut`).
- `tools/nba_player_check.py`: recorrido del modelo de hoy y del motor en las mismas líneas y en los escalones «N o más»,
  tablas del informe y valores típicos (`--typical`); `--params` mide con otro archivo de parámetros.
- `sports/player_bridge.py` (pieza común con NHL): por dónde entra al dossier el motor de jugadores de un deporte y qué
  no puede tocar.
- `sports/basketball/player_bridge.py`: la conexión de NBA (líneas, tabla de jugadores, notas del dossier y escalones).
- Archivos que ya existían y cambian: `sports/dossier.py` (cada línea de jugador lleva `player_id`; las llamadas al
  puente; columna «Modelo usado» en las dos tablas de jugador; cabecera, frescura, alertas y método),
  `sports/service.py` (una llamada) y `config/sports/nba.toml` (tres líneas en `[dossier]`).
- Pruebas: `tests/test_nba_player_engine*.py` (79), `tests/test_player_bridge.py` (72) y
  `tests/test_nba_player_bridge.py` (37).

## 7. Valores típicos del archivo de parámetros: cómo y cada cuánto rehacerlos

Tres cosas del archivo salen de toda la liga y envejecen: las tasas por minuto de cada posición, el acierto de triples de
la liga y los escenarios de minutos (seis tramos de 20 valores).

Cómo: `python tools/nba_player_check.py --data <carpeta> --typical --cut <fecha>` imprime los tres, medidos solo con
partidos anteriores a esa fecha, y la línea `typical_cut = "<día del último partido medido>"`. Se copian a mano a
`[prior.*]`, a `[minutes] nodes` y a `typical_cut` de `config/sports/nba_players.toml`. La herramienta no escribe el
archivo: rehacerlos es esa orden más un commit hecho a mano (decisión 7); no hay tarea programada. El dossier muestra
`typical_cut` en «De dónde sale cada dato» y pone una alerta cuando tiene más de 28 días.

Estado: el archivo del repositorio está medido con todos los partidos guardados el 2026-12-23 (9.310 filas de jugador de
423 partidos, el último del 2026-12-21; 2.952 filas de minutos: 153, 509, 630, 767, 626 y 267 por tramo; acierto de
triples de la liga 35.6 %). Son los «valores al día» de la tabla de abajo. La medición del informe se hizo con los del
corte 2026-12-11.

Cuánto cambian las probabilidades si no se rehacen (medido sin mirar resultados: los mismos 78 últimos partidos con
valores de distintas fechas, contra los valores al día, que son los medidos hasta el 2026-12-22 con 2.952 filas de
minutos; en puntos de probabilidad):

| Valores medidos | Filas de minutos con que se midieron | Línea central: media / 95 % / máximo | Escalones 55-97 %: media / 95 % / máximo |
|---|---|---|---|
| Los de la medición del informe (corte 2026-12-11) | 1.633 | 0.27 / 0.65 / 2.74 | 0.25 / 0.64 / 3.83 |
| 2 semanas antes (2026-12-08) | 1.468 | 0.26 / 0.60 / 2.70 | 0.30 / 0.74 / 3.73 |
| 4 semanas antes (2026-11-24) | 200 | 0.60 / 1.58 / 9.91 | 0.54 / 1.30 / 11.52 |
| 4 semanas antes, solo las tasas de posición | — | 0.10 / 0.24 / 0.49 | 0.06 / 0.18 / 0.46 |
| 4 semanas antes, solo los escenarios de minutos | 200 | 0.58 / 1.61 / 9.91 | 0.53 / 1.31 / 11.52 |

- Las tasas por posición casi no envejecen: con 4 semanas, una décima de punto.
- Lo sensible son los escenarios de minutos, y la cifra de 4 semanas no es la de una temporada en marcha: el 2026-11-24
  solo había 200 filas para medirlos (el primer jugador llegó a 15 partidos el 2026-11-19), entre 6 y 58 por tramo. Con
  1.468 filas (2 semanas) el movimiento es de un cuarto de punto. «4 semanas antes del corte del archivo» (2026-11-13) no
  se puede calcular: no había ninguna fila.
- Regla: rehacerlos cada 2 semanas mientras algún tramo de minutos tenga menos de 300 filas; después, una vez al mes.
  Nunca reemplazar un tramo medido con menos de 100 filas: se deja el valor anterior de ese tramo. Al empezar una temporada
  se usa el archivo de la anterior (de todos modos nadie tiene probabilidad hasta su partido 15).
- Al conectar el motor se rehicieron con la fecha del día (decisión 7). Desde entonces el bloque «no vistos» de la
  herramienta ya no es limpio con el archivo del repositorio: sus valores típicos están medidos con esos mismos
  partidos. Para repetir el veredicto del informe hay que medir con los del corte 2026-12-11:
  `--typical --cut "2026-12-11 00:30"` los imprime (comprobado: salen idénticos a los de la medición), se pegan en una
  copia del archivo y se corre la herramienta con `--params <la copia>`. Con los valores al día las probabilidades de
  los 78 últimos partidos se mueven 0.27 puntos de media respecto de las del informe (primera fila de la tabla).

## 8. Posición del jugador: de qué columna y con qué valores

El motor recibe la posición de una de dos maneras: un diccionario `positions` (jugador → posición) pasado a
`project_game`, o una columna de `player_game` cuyo nombre está en el archivo de parámetros (`position_column`, hoy
`"position_role"`). Si se pasan las dos, manda el diccionario. De la columna toma el último valor no vacío de cada jugador.

| Columna que añade la rama de datos a Gold | Sale de Silver `player_stat` | Valores | ¿Sirve? |
|---|---|---|---|
| `position_role` | `formation` | PG, SG, SF, PF, C | Sí: las tasas del archivo están medidas por estos cinco |
| `position_group` | `position` | Base (casi siempre PG o SG), Atacante (SF o PF), Pivot (C) | No tal cual: ninguno de esos valores está en el archivo, así que todos quedarían como «posición desconocida» y se encogerían hacia la media de la liga (la explicación lo dice). Para usarla habría que volver a medir las tasas por esos tres grupos con `--typical` y comprobar que no predice peor |

En los datos de hoy los 500 jugadores con minutos tienen `formation`, uno solo por jugador.

**Gold en `main` todavía no trae ninguna de las dos columnas** (las añade la rama de datos), y la app solo lee Gold: en
la nube, la base externa no guarda Silver. Qué le pasa al motor sin posición (todos los jugadores encogidos hacia la
media de la liga), medido con las tablas guardadas del recorrido y los valores típicos de la medición:

- En los ocho mercados juntos casi no se nota (no vistos: +0.0004 de log loss [−0.0006, +0.0015] contra el motor con
  posición; selección: +0.0032 [+0.0020, +0.0043]), y por eso pasó inadvertido en la primera cuenta.
- En rebotes sí, y con signo contrario según la posición. Lo que promete de más el «más de» de la línea central (lo que
  dice menos lo que pasa, en puntos; jugador-partido en que los dos modelos dan probabilidad):

| Rebotes, línea central | Motor sin posición | Motor con posición | Modelo de hoy |
|---|---|---|---|
| Bases y escoltas, 78 no vistos (429 jugador-partido) | +5.6 [+1.8, +9.5] | +1.0 [−2.7, +4.8] | +0.9 [−2.9, +4.3] |
| Bases y escoltas, selección (597) | +8.9 [+5.6, +12.1] | +3.3 [+0.2, +6.5] | +4.3 [+1.2, +7.4] |
| Ala-pívots y pívots, 78 no vistos (351) | −4.4 [−8.8, −0.3] | +0.7 [−4.0, +5.1] | +1.3 [−3.4, +5.5] |
| Ala-pívots y pívots, selección (468) | −10.8 [−14.7, −6.9] | −4.8 [−8.6, −0.9] | −3.9 [−7.9, +0.1] |

  La media de rebotes de bases y escoltas sale 0.27 alta en los no vistos [+0.13, +0.41] y 0.42 en selección
  [+0.28, +0.56]; la de ala-pívots y pívots, 0.21 baja [−0.49, +0.06] y 0.66 baja [−0.89, −0.42]. En aleros, y en
  asistencias, triples y puntos de todas las posiciones, sin posición y con posición dan lo mismo.
- Rebotes de titulares habituales, motor sin posición contra la media de la temporada: +0.0103 de log loss
  [+0.0020, +0.0186] en selección (peor) y +0.0072 [−0.0019, +0.0159] en los no vistos.

Por eso la conexión no deja que el motor lleve a un jugador cuya posición no conoce (sección 9). Y no lee la posición de
Silver por su cuenta: daría números distintos en el PC (que tiene Silver) y en la nube (que no). Alternativa no hecha,
por si se quiere encender el motor antes de que llegue la rama de datos: un archivo de posiciones en el repositorio,
escrito desde Silver por la herramienta y rehecho a mano como los valores típicos.

## 9. Cómo quedó conectado (tercera vuelta)

Lo que el motor necesita ya lo carga la app: `sports/service.py` lee `tg` (`team_game` de toda la liga) y `pg`
(`player_game` solo de los dos equipos). Una prueba confirma que con las filas de los dos equipos el motor da lo mismo
que con las de toda la liga.

**Pieza común con NHL, `sports/player_bridge.py`.** Cada deporte declara su motor de jugadores en su propio archivo de
configuración, en `[dossier]`, como `"paquete.módulo:función"`. Sin declaración el dossier sale con los números de
siempre.

| Clave | Qué hace la función | Qué no puede tocar (lo comprueba la pieza común) |
|---|---|---|
| `player_bridge` | recibe las filas de «Líneas de jugador de hoy» y las devuelve con sus números | añadir, quitar o reordenar filas; jugador, equipo, mercado, línea, cuotas, mercado sin margen y aciertos |
| `player_table` | lo mismo con la tabla de jugadores de la sección 9 del dossier | jugadores, marca, titularidad, partidos del modelo simple y las medias de últimos 5, últimos 10 y temporada |
| `player_notes` | filas para «De dónde sale cada dato», alertas y párrafos del método | — |
| `player_extras` | carga lo que el motor necesite de fuera (NBA no lo usa; NHL, su referencia de liga) | — |

Pase lo que pase, cada fila sale con `model_name` y `why`. Si no hay motor declarado, si la función falla o si rompe una
de esas reglas, las filas se quedan con los números de hoy a nombre del modelo simple, y `why` dice el motivo («Se usó el
modelo simple (nba-simple-v3): …»): «si falta un dato, usa el siguiente modelo más simple y dilo en el dossier».

**La conexión de NBA, `sports/basketball/player_bridge.py`**, declarada en `config/sports/nba.toml`:

1. Corre el motor una vez por partido (0.2 a 0.3 s) con los datos guardados; las líneas, la tabla y los escalones usan esa
   misma corrida. No le pasa la lista de bajas guardada (medido: con ella los escalones de 70 % o más prometen 3.2 a 3.7
   puntos de más, contra 0.4 a 1.3 sin ella).
2. Líneas: la probabilidad del motor en la línea de la fila, su intervalo, la proyección, los partidos usados y los
   minutos esperados. Mercados: puntos, rebotes, asistencias, triples y las cuatro combinadas. La línea la sigue
   eligiendo el modelo de hoy.
3. Quién tiene probabilidad es exactamente quien la tiene hoy. Donde hoy no la hay (menos de 15 partidos desde una
   ausencia larga o un cambio de rol, o una línea que no cuadra con las otras del jugador) tampoco la da el motor: la
   fila conserva su motivo y lleva la proyección del motor.
4. Un jugador sale entero con un solo modelo. El motor lo lleva solo si lo proyecta, conoce su posición, tiene todas las
   columnas de la tabla de jugadores y da probabilidad en cada línea en que el modelo de hoy la da. Si no, todas sus
   filas y su fila de la tabla se quedan con los números de hoy, a nombre de `nba-simple-v3`, con el motivo en `why`.
   Un mercado que el motor no cubre se queda con el número de hoy y lo dice, sin arrastrar a los demás.
5. Tabla de jugadores: minutos esperados, proyección y partidos usados del motor en puntos, rebotes, asistencias y
   triples. Así la tabla de jugadores y la de líneas nunca muestran dos números distintos para el mismo jugador y la
   misma estadística; la columna «Modelo usado» de cada tabla dice de dónde sale la fila. Las medias de últimos 5,
   últimos 10 y temporada son datos, no modelo, y no cambian.
6. Lo que el dossier dice del motor: la cabecera («Versión del modelo: nba-simple-v3; jugadores: nba-jugadores-v1»); en
   «De dónde sale cada dato», hasta qué fecha se midieron los valores típicos; una alerta si tienen más de 28 días; en
   la sección 9, un párrafo que dice qué modelo hace cada número y otro, fijo, con las cautelas medidas. En el JSON,
   `model_name` y `why` en cada línea y en cada jugador, y `meta.player_models` con cuántas filas hizo cada modelo.
7. Con los datos de hoy (Gold sin `position_role`) ningún jugador tiene posición: todas las filas quedan con el modelo
   simple, ningún número cambia y el dossier lleva una sola alerta que lo dice. Con la columna en Gold el motor entra
   solo, sin tocar código (hay prueba con la columna y sin ella).
8. Marca de candidata (`core/selection.py`: titular con 28 minutos esperados o más): en las filas del motor lee los
   minutos del motor, que son los que muestra la tabla. `starter` sigue saliendo del modelo de hoy.
   `player_value_enabled = false` no se toca: nada de esto prueba valor contra la casa.
9. Versión: `model_version` no cambia (decisión 6). Guardar las filas de jugador en el historial de predicciones no es
   parte de esta rama (lo hace un solo mecanismo para NBA y NHL, en la rama de NHL); cada fila ya lleva el `model_name`
   que ese mecanismo necesita.
10. La pantalla NBA de la app no calcula jugadores por su cuenta: sus números de jugador solo existen dentro del dossier,
    que arma una única llamada (`service.export_dossier`). Una prueba vigila que siga así. Los números de equipo de esa
    pantalla son asunto de otra rama.
11. Escalones «N o más»: `rungs(cfg, ofertas, pg, tg, view)` devuelve, por cada oferta guardada (jugador, mercado, N,
    cuota, casa, hora), la probabilidad de llegar a N (`at_least(N)`), su intervalo, los partidos usados, el modelo y el
    porqué; sin número y con el motivo cuando no se puede (jugador sin identificar o sin posición, mercado que el motor
    no cubre, oferta de un cuarto, oferta sin N, jugador sin probabilidad por la regla de los 15 partidos). Probada con
    las dos capturas reales del lector de escaleras. **No sale en el dossier en esta vuelta**: son ofertas de un solo
    lado (quitarles el margen es asunto de `core/devig`) y un partido trae cientos; cómo entran en la lista de candidatas
    se decide aparte, con la corrección por la cantidad de mercados mirados.

Para apagar el motor basta quitar las tres líneas de `config/sports/nba.toml`: el dossier vuelve a los números de antes
(comprobado en tres partidos: el JSON queda idéntico al de `main` salvo los campos nuevos).

Al juntar esta rama con las vecinas:

- Cada selección de jugador dice en «Cálculo» (secciones 5 y 6 del dossier, columna y leyenda) qué modelo la hizo:
  «jugador (motor)», con un texto igual para todas las filas del motor; «jugador (respaldo)», con el motivo, cuando se
  queda con el modelo simple; y «jugador», como hasta ahora, en un deporte sin motor declarado. Lo arma
  `sports.player_bridge.calculation` para NBA y NHL (una línea dentro de `selections`). El motor de otro deporte no
  tiene que hacer nada; si quiere su propio texto deja `calc_name` y `calc_why` en sus filas. El `why` de cada fila no
  va a la leyenda: cuenta lo de ese jugador y saldría una entrada por fila.
- Los dos archivos `tests/fixtures/sports/kambi_nba_ladders_*.json` son copias idénticas de los de la rama del lector de
  escaleras.
- La columna se llama «Modelo usado» y no «Modelo» porque la misma tabla ya tiene «Modelo más de (IC 90 %)», que es una
  probabilidad.

Fechas y tipos: la conexión pasa las fechas a UTC sin zona y los números a números antes de llamar al motor (la app trae
la hora del partido con zona y la base externa puede devolver texto).

## 10. Lo que no cubre

La casa también vende, por jugador, y el motor no los tiene: puntos en el primer cuarto, robos, tapones, robos + tapones
y doble-doble. No hay modelo para ellos en esta rama. Los escalones «N o más» los responde `rungs` pero no salen en el
dossier (sección 9, punto 11).

## 11. Pendiente, con su prueba escrita de antemano

Idea sin probar: un factor de la liga reciente por pieza (lo que la liga rebotea o intenta de tres en las últimas
semanas contra las semanas de donde salen las tasas de cada jugador). Sale de la sección 5 del informe. La prueba que
decidirá si entra la fijó el coordinador el 2026-12-23, antes de construir nada, y está escrita en la sección 16 del
informe: escalones de triples y de rebotes en que el motor dice de 70 % a 97 %, titulares habituales, solo partidos
jugados después del 2026-12-23, una sola mirada.
