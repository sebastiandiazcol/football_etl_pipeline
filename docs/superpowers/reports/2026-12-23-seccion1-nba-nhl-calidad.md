# Sección 1 (fuentes y calidad de datos), NBA y NHL: antes y después

Medido el 23/12/2026 sobre una copia de la base real, con datos hasta el 21/12/2026: NBA 491 partidos (424 oficiales
y 67 de pretemporada, 30 equipos) y NHL 612 (584 oficiales y 28 de pretemporada, 32 equipos). «Antes» es Silver y Gold
tal como estaban. «Después» son los mismos JSON de Bronze procesados con el código de la rama
`deportes-seccion1-datos`, sin red. La base real no se tocó y no se publicó nada.

Esta es la segunda versión del informe. La primera pasó por una revisión independiente, que encontró seis problemas;
la rama los corrige y el último apartado dice cuáles eran.

Se repite con:

```text
python -m tools.sport_quality_report --data <carpeta nueva> --before <carpeta anterior>
```

## Resultado

Ningún marcador cambia y ningún partido sale de la muestra. De las 2.206 filas de equipo y partido y las 34.559 de
jugador, lo que cambia es:

- **NBA**: la duración y el ritmo de 2 partidos (4 filas de equipo, y el uso de sus 40 jugadores), y 37 casillas de
  jugador que pasan a «sin dato» en 4 equipos y partido oficiales. En la primera versión eran 214 casillas en 5.
- **NHL**: una columna nueva, `shot_attempts`, con los intentos de tiro bien contados (56,5 de media). La columna
  vieja `attempts` (70,3, un 24 % inflada) no se toca. Y 8 casillas de bloqueos que pasan a «sin dato» en 1 equipo y
  partido oficial.
- **Nada de lo que se quita se pierde**: cada casilla excluida queda con su valor original y el motivo en una tabla
  nueva, `excluded_value`, que se publica con lo demás.
- **Días de descanso**: ahora salen también del partido anterior guardado en la base externa. En el ensayo, las filas
  oficiales sin días de descanso pasan de 45 a 0 en NBA y de 53 a 0 en NHL.
- En pretemporada, que no entra en los modelos: 293 casillas de jugador de NBA y 64 de NHL pasan a «sin dato», y las
  hojas vacías de los dos equipos de un partido de NHL dejan de estar guardadas como ceros.
- Lo demás son columnas nuevas y dos tablas nuevas.

### NBA, partidos oficiales

| Control | Antes | Después |
|---|---|---|
| Partidos | 424 | 424 |
| Partido y equipo repetidos; partido y jugador repetidos | 0 | 0 |
| Cuartos + prórroga distinto del marcador final (partidos) | 0 | 0 |
| Prórroga marcada sin empate a los 48 minutos (partidos) | 1 | 0 |
| Prórrogas guardadas distintas de las jugadas (partidos) | 2 | 0 |
| Minutos de los jugadores distintos de 5 × la duración del partido (equipos y partido) | 6 | 2, marcados |
| Jugadores distintos del equipo, sin marca: puntos | 3 | 0 |
| Jugadores distintos del equipo, sin marca: tiros de campo anotados; intentados | 2; 2 | 0 |
| Jugadores distintos del equipo, sin marca: triples anotados; intentados | 1; 1 | 0 |
| Jugadores distintos del equipo, sin marca: libres anotados; intentados | 0; 1 | 0 |
| Jugadores distintos del equipo, sin marca: rebotes ofensivos; defensivos | 1; 2 | 0 |
| Jugadores distintos del equipo, sin marca: asistencias; robos | 2; 2 | 0 |
| Jugadores distintos del equipo, sin marca: tapones; faltas | 0; 0 | 0 |
| Puntos de un jugador distintos de lo que dan sus tiros, sin marca | 1 | 0 |
| Partidos sin filas de jugador | 1 | 1, marcado |
| Partidos sin jugada a jugada | 1 | 1 |
| Marcas en `data_check` | no existía | 24, de ellas 4 excluyen algo |
| Descuadres con el culpable señalado (a los demás jugadores no se les quita nada) | no existía | 15 |
| Equipos y partido con alguna casilla de jugador excluida | no existía | 4 de 848 |
| Casillas de jugador excluidas (el valor original queda en `excluded_value`) | no existía | 37, en 20 filas de jugador |
| Filas de equipo sin días de descanso | 45 | 0 |

Un descuadre «sin marca» es uno que un modelo podría leer sin aviso. Los que quedan explicados (con el culpable
señalado o con la estadística excluida) dejan de contar ahí y pasan a contar como marca. En pretemporada (67
partidos, no entran en los modelos) hay otras 28 marcas, 19 de ellas excluyen.

### NHL, partidos oficiales

| Control | Antes | Después |
|---|---|---|
| Partidos | 584 | 584 |
| Partido y equipo repetidos; partido y jugador repetidos | 0 | 0 |
| Períodos + prórroga + tanda distinto del marcador final (partidos) | 0 | 0 |
| Intentos de tiro, columna nueva `shot_attempts`: media por equipo y partido | no existía | 56,5 |
| Columna vieja `attempts` (cuenta dos veces los bloqueados): media | 70,3 | 70,3 |
| Jugadores sin el portero distintos del equipo: pérdidas | 450 | 450 |
| Jugadores sin el portero distintos del equipo: asistencias | 25 (*) | 25 |
| Jugadores sin el portero distintos del equipo: tiros a puerta | 5 | 5 |
| Jugadores sin el portero distintos del equipo: goles | 2 | 2 |
| Jugadores + portero distintos del equipo: pérdidas, asistencias, tiros a puerta, goles | no existía | 0, 0, 0, 0 |
| Jugadores distintos del equipo, sin marca: bloqueos | 1 | 0 |
| Jugadores distintos del equipo: golpes; robos | 0; 0 | 0 |
| Minutos de penalización: los jugadores suman más que el equipo | 0 | 0 |
| Tiempo en hielo de un jugador mayor que el partido | 0 | 0 |
| Paradas + goles en contra distinto de tiros en contra | 10 | 10, marcados |
| Equipos con un número de patinadores distinto de 18 | 1 | 1, marcado |
| Jugador repetido en un equipo (mismo nombre, dos filas) | 1 | 1, marcado |
| Hoja de equipo vacía guardada como ceros (en pretemporada) | 2 | 0 |
| Marcas en `data_check` | no existía | 14, de ellas 1 excluye algo |
| Casillas de jugador excluidas (el valor original queda en `excluded_value`) | no existía | 8 |
| Filas de equipo sin días de descanso | 53 | 0 |

(*) Gold no tenía las asistencias del equipo; el 25 de «antes» se contó aparte, desde Silver.

### Descargas y calendario

| Control | NBA | NHL |
|---|---|---|
| Partidos descargados | 491 | 612 |
| Partidos terminados descargados más de una vez | 0 | 0 |
| Partidos oficiales terminados del calendario que no están guardados | 0 | 0 |
| Partidos de pretemporada terminados que no están guardados | 0 | 28 |

## Qué explica cada diferencia

- **Prórrogas de NBA.** La fuente manda a veces una prórroga 0–0 que no existió, y junta dos prórrogas en una. El
  4812297 (Suns–Warriors, 25/10) figuraba con 265 minutos y fueron 240; el 4812414 (Wizards–Pistons, 13/11), con 265
  y fueron 290. El ritmo pasa de 93,6 a 103,4 en el primero y de 105,9 a 96,8 en el segundo. Ahora hay prórroga solo si
  los 48 minutos acabaron empatados, y se cuentan las del jugada a jugada. Los minutos de los jugadores lo confirman.
- **Minutos de NBA.** De los 6 equipos y partido que no daban 5 × la duración, 4 eran esas dos prórrogas. Quedan 2:
  en el 4812278 falta la fila de un jugador y en el 4812417 una fila está incompleta. Marcados.
- **Jugadores que no suman, NBA.** La regla es excluir lo que se demuestra que está mal, no lo de al lado. Son cinco
  equipos y partido oficiales, y el mapa de tiros permite señalar al culpable en tres:
  - 4812278, equipo 1326: el jugador 64573539 tiene 2 tiros en el mapa de tiros y ninguna fila en el acta. El total
    del equipo y las 12 filas que sí están son correctos. Se marca el equipo y no se quita nada (antes, 96 casillas).
  - 4812417, equipo 1315: la fila de 56845316 trae 5 tiros (1 anotado) y su mapa de tiros 8 (3 anotados); lo que le
    falta a él es exactamente lo que le falta al equipo. Se excluye su fila entera (18 casillas) y los otros 8
    jugadores no se tocan (antes, 90 casillas de 9 jugadores).
  - 4811280, equipo 1307: 39521838 figura con 19 puntos y sus tiros dan 17; el equipo tiene 111 y los jugadores suman
    113. Esa casilla explica la diferencia entera: se excluye ella y los puntos de los otros 9 se quedan (antes, 10).
  - 4811315, equipo 1315, y 4812590, equipo 1314: un robo de diferencia y nada que diga de quién. Los robos quedan
    sin dato en los 9 jugadores de cada equipo (18 casillas), como antes.

  Total: 18 + 1 + 18 = 37 casillas. De las 214 de la primera versión, 185 tenían valores buenos. De las 37 de ahora,
  8 son casillas de la fila incompleta que la revisión no contaba como malas (minutos, robos, faltas y otras): la
  fila se excluye entera porque se capturó antes de que acabara el partido y ninguno de sus números es el final.
- **Nada se pierde.** Cada casilla excluida se guarda en `excluded_value` con partido, equipo, jugador, estadística,
  valor original, regla y los números del descuadre. Con la base real son 330 filas en NBA (37 de partidos oficiales)
  y 72 en NHL (8). Comprobado: los 330 y los 72 valores guardados son iguales a los de la base de antes, y no hay
  casilla quitada que falte en la tabla.
- **Pérdidas de NBA.** El equipo supera a sus jugadores en 534 de 980 equipos y partido (de 1 a 5): son las «pérdidas
  de equipo» (24 segundos, 5 segundos). No es un error y no se marca.
- **Intentos de tiro de NHL.** `attempts` sumaba tiros a puerta + tiros fallados + bloqueos del rival, pero los
  «fallados» del jugada a jugada ya traen los bloqueados. Una columna no cambia de significado en su sitio: `attempts`
  se queda como estaba (de las 1.222 filas que tenían número, 1.220 conservan el mismo y 2 pasan a «sin dato»: las de
  la hoja vacía) y queda documentada como superada. La cuenta buena va en `shot_attempts`: tiros a puerta (27,4) +
  fuera (15,5) + bloqueados (13,7) = 56,5. Los bloqueados así contados coinciden con los bloqueos que el acta le da al
  rival en el 90,6 % de los casos y a 1 o menos en el 98,9 %. Ningún modelo usa hoy ninguna de las dos columnas.
- **El portero de NHL.** Su hoja solo trae paradas, tiros en contra y tiempo, pero el total del equipo cuenta también
  sus pérdidas (570 en 450 equipos y partido), asistencias (25), tiros a puerta (5) y goles (2, los dos a puerta
  vacía). Por eso los jugadores «no sumaban». Lo que hizo el portero sale del jugada a jugada y va en cuatro columnas
  nuevas del equipo (`goalie_goals`, `goalie_assists`, `goalie_sog`, `goalie_giveaways`); su fila queda como la mandó
  la fuente. Con eso suman los 1.168 equipos y partido en las cuatro estadísticas.
- **El único descuadre real de NHL oficial**: 4774621, equipo 6391, 11 bloqueos del equipo contra 10 de sus
  jugadores. No hay con qué señalar a uno: los bloqueos de esos 8 jugadores quedan sin dato (y guardados).
- **Avisos que no quitan nada.** Paradas que no cuadran con los tiros en contra (10 equipos y partido, siempre por 1),
  un equipo con 17 patinadores (4774445) y «Denver Barkey» dos veces en el 4774385: la segunda fila lleva otro
  identificador y los números de otro patinador.
- **Hoja vacía.** En el 4862916 (pretemporada) la fuente mandó todas las estadísticas en 0 con marcador 4–2. Se
  guardaban como ceros; ahora quedan sin dato, con aviso.
- **Ceros de NHL.** La fuente no manda los ceros de los patinadores y Gold guarda «sin dato». No se rellena nada: la
  regla que deduce el 0 sigue en el dossier, solo para quien jugó y solo donde los jugadores suman el total.

## Qué cambia en lo que la app calcula hoy

Se pasó el código actual del dossier y del modelo de equipo, sin tocarlo, por el Gold de antes y por el de después.

| Qué | NBA | NHL |
|---|---|---|
| Partidos de la muestra de cada equipo (lo que vigila el aviso de «muestra incompleta») | 424 y 424, los mismos | 584 y 584, los mismos |
| Modelo de equipo del dossier, últimos 60 partidos: mayor diferencia en la media esperada | 0,000000 | 0,000000 |
| Promedios de equipo del dossier (últimos 5, últimos 10, temporada) que cambian | 4 de 720 | 0 de 1.056 |
| Proyecciones de jugador que cambian | 29 de 1.708, en 11 de 427 jugadores | 0 de 2.916 |
| Mayor cambio en una proyección de jugador | 0,08 puntos (de 21,17 a 21,26) | — |
| Dossier completo de los 2 partidos con cuotas guardadas: líneas que cambian | 2 de 413 y 0 de 393 | 0 de 416 y 0 de 406 |

Los 4 promedios de NBA son el ritmo de temporada de los 4 equipos de las dos prórrogas. Las proyecciones que cambian
son de dos equipos: el jugador de la casilla de puntos mala (0,08 puntos) y el de la fila incompleta (0,02), que
pierden ese partido de su muestra, y compañeros suyos por milésimas. En la primera versión cambiaban 87 proyecciones
de 33 jugadores, casi todas por valores buenos que se habían quitado. En el dossier de Wizards–Knicks las dos líneas
son el ritmo de temporada de Washington (de 100,6 a 100,2) y dos jugadores empatados en minutos que intercambian su
puesto en la lista.

### El modelo de NBA que se ve en pantalla

La primera versión decía que este modelo cambiaba como mucho 0,064 puntos. Estaba mal medido: se probó con cruces en
los que ningún equipo venía de jugar la noche anterior, que es justo donde cambia. Medido ahora con lo que la app
muestra (`service.project_game`) en los últimos 12 partidos de la base, leyendo la base como la lee la nube:

| Comparación | Partidos que se mueven | Mayor cambio en los puntos de un equipo | En el total | En la probabilidad de ganar |
|---|---|---|---|---|
| De hoy (código y base de hoy, 45 filas oficiales sin descanso) a la rama con la base migrada (0 filas sin descanso) | 12 de 12 | 0,59 | 0,21 | 2,91 puntos |
| Solo el dato: código de hoy con la base migrada | 12 de 12 | 0,59 | 0,21 | 2,91 puntos |
| Solo el código: base de hoy, «sin dato» deja de leerse como «descansado» | 12 de 12 | 0,20 | 0,24 | 0,50 puntos |

Los tres partidos con un equipo en segunda noche seguida son los que más se mueven: 4812584 (+0,13 puntos el local,
−0,24 la visita, +1,01 puntos de probabilidad), 4812588 (+0,52, −0,46, +2,90) y 4812591 (−0,59, +0,38, −2,91). Los
otros nueve se mueven 0,10 puntos o menos y 0,46 puntos de probabilidad o menos.

Por qué: el modelo da más peso a los partidos recientes (la mitad del peso en 14 días), y justo las filas más
recientes (entre 21 y 43, según el partido) venían sin el dato de descanso y se leían como «descansado». Con eso el
efecto de jugar dos noches seguidas salía, en el último de los 12 partidos, en −0,10 puntos por cada 100 posesiones;
con el dato en todas las filas sale en −0,66 (entre −0,84 y −0,55 en los 12). El cambio viene del dato, no del
código del modelo: con la base migrada el código de hoy y el de la rama dan lo mismo en todos los dígitos.

La revisión midió 0,26 puntos y 1,07 puntos de probabilidad. Su base de «después» todavía tenía 18 filas oficiales
sin descanso (comprobado con sus propios archivos); sin ninguna son 0,59 y 2,91.

Esto mide cuánto se mueve el número, no que acierte más: no se validó contra resultados.

## Días de descanso

Gold solo da el descanso de un partido (`rest_days`, `b2b`, `three_in_four`) cuando sabe que conoce el calendario
completo del equipo entre ese partido y el anterior; si no, lo deja sin dato. Había dos fallos:

- La actualización diaria de GitHub arranca con la carpeta vacía y lista 2 o 3 días, y guardaba el calendario de cada
  día por separado. Un día suelto nunca une un partido con el de la noche anterior, así que **todas** las filas que
  publicaba iban sin descanso: 20 de 20 en NBA y 18 de 18 en NHL en la simulación de la revisión, y 45 de 848 y 53 de
  1.168 en la base publicada.
- El modelo de valoraciones de NBA leía «sin dato» como «no jugó ayer» (`sports/basketball/model.py`).

Qué cambió:

1. Gold cuenta también con los partidos que ya están en la base externa. Para cada equipo, desde su primer partido
   guardado allí hasta el último día guardado, la base vale como calendario completo: el partido anterior está ahí
   aunque esta máquina no lo tenga.
2. La actualización diaria guarda los días que lista seguidos como un solo tramo. Un día cuyo listado falla corta el
   tramo.
3. Donde el partido anterior de verdad no se conoce (el primer partido guardado de un equipo, o un hueco), el dato
   sigue vacío y el modelo de NBA ya no lo lee como «descansado»: usa el valor neutro (la parte de filas en segunda
   noche entre las que sí tienen el dato, cerca de 0,13) al entrenar y al predecir, y cuenta cuántas filas iban sin
   dato (`Ratings.b2b_unknown`).

Medido en el ensayo sobre una copia de la base publicada (apartado «Cómo se publica»):

| Filas de equipo | NBA | NHL |
|---|---|---|
| Publicadas por la actualización diaria ensayada, con días de descanso | 28 de 28 | 36 de 36 |
| Oficiales sin días de descanso, antes | 45 de 848 | 53 de 1.168 |
| Oficiales sin días de descanso, después de publicar todo | 0 de 848 | 0 de 1.168 |
| Con días de descanso, todas las filas: antes y después | 918 y 970 | 1.140 y 1.208 |
| Tenían el dato y lo perdieron | 0 | 0 |

Comprobación aparte, sin usar el código de la rama: en la base ya migrada, `rest_days` es igual a los días entre un
partido y el anterior del mismo equipo en 949 de 951 filas de NBA y en 1.192 de 1.192 de NHL, y `b2b` coincide con
«0 días» en todas. Las 2 de NBA son el partido siguiente de cada finalista de la Copa NBA (4911601, noche del 11 de
diciembre): la final no está en la base, pero sí en el calendario listado del PC, y el descanso correcto es 1 día y
no 4, que es lo que dice hoy la base. Las filas que siguen sin dato son el primer partido guardado de 12 equipos de
NBA y de 16 de NHL, todos de pretemporada.

Límites:

- **Un hueco en la base** (un partido que nunca se bajó) hace que el siguiente partido de ese equipo cuente su
  descanso desde uno más viejo. Puede pasar si la actualización diaria falla un día entero y una sesión de la app
  publica antes un partido posterior, porque la actualización empieza en el último día guardado. La app vuelve a
  revisar los últimos 10 partidos de los dos equipos antes de exportar un dossier.
- **La final de la Copa NBA** es otra competición y la actualización de GitHub no la lista: allí el siguiente partido
  de cada finalista sale con 4 días. En el PC, que sí la tiene en su calendario, sale bien.
- **Un Gold rehecho sin ver la base externa** (configurada pero sin responder) saca el descanso solo de los listados
  del PC. Publicarlo entero borraría días de descanso que la base ya tiene. El comando que rehace Gold lo avisa y no
  termina en 0, y la comprobación final falla si alguna fila perdió el dato.
- El modelo de equipo del dossier rellena el descanso por su cuenta con las fechas guardadas
  (`sports/compare.py:65`) y el dossier calcula aparte el del partido que analiza (`sports/dossier.py:461`). No se
  tocaron.

## Tabla de posiciones, promedios y últimos 40

Nada los calculaba para NBA ni NHL. `sports/standings.py` los saca de Gold con los partidos empezados al menos 4 horas
antes del partido que se analiza, y nunca con ese partido. Comprobado con la base real:

- Ganados y perdidos calculados contra el balance que traía la fuente al descargar cada partido: NBA 848 de 848 filas
  iguales; NHL 1.157 de 1.168. Las 11 son de dos equipos con un partido en juego en el momento de la descarga.
- El número de partidos previos coincide con el orden del partido en la temporada del equipo en 300 de 300 filas
  tomadas al azar.
- La tabla cierra: NBA 424 ganados y 424 perdidos; NHL 584 y 584.
- La tabla es de toda la liga, ordenada por porcentaje y diferencia de puntos o goles. La fuente no da conferencia ni
  división y no se aplican los desempates oficiales: el puesto puede diferir del oficial en un empate.

## Cuotas

En la copia local hay 9.373 filas de NBA y 5.158 de NHL, de 2 partidos por deporte y 11 consultas (del 18 al 19 de
diciembre). La app guarda las cuotas en la base externa cuando existe; esa no se revisó, porque no se usó la red.

| Control | NBA | NHL |
|---|---|---|
| Filas sin casa, mercado, período, lado u hora | 0 | 0 |
| Filas sin línea en un mercado que la lleva | 0 | 0 |
| Cuotas de 1 o menos | 0 | 0 |
| Cuotas tomadas con el partido ya empezado | 0 | 0 |
| Filas iguales a la consulta anterior | 7.636 (81,5 %) | 3.551 (68,8 %) |
| Partidos oficiales terminados con alguna cuota previa guardada | 2 de 424 | 2 de 584 |
| De ellos, con cuota a 15 minutos o menos del inicio (cierre) | 0 | 0 |
| Minutos entre la última consulta y el inicio | 176 y 442 | 82 y 176 |

La rama no cambió cómo se guardan las cuotas: cada consulta ya se guardaba entera, con casa, mercado, período, línea
y hora. La primera versión lo contaba como una decisión de la rama y no lo era. Lo que la rama añade es una lectura,
`odds_store.last_before_start`: la última cuota de cada precio antes del inicio, con los minutos que faltaban.

Corregido en la segunda vuelta: con cada consulta se guarda también la cuota de apertura de la casa de referencia
(casa terminada en `:apertura`), que lleva la hora de la consulta y no la del precio. `last_before_start` la devolvía
como «última previa», y hasta como cuota de cierre. Ahora la deja fuera. En la copia local no hay ninguna fila así
(0 de 9.373 y 0 de 5.158).

Lo que falta son cuotas guardadas: con 2 partidos por deporte no se puede comparar ningún modelo con la casa.

## Muestra: cuántos partidos tiene cada equipo

| | NBA | NHL |
|---|---|---|
| Partidos oficiales por equipo (mínimo, mediana, máximo) | 26, 28, 30 | 33, 36, 39 |
| Equipos con 15 o más; con 20 o más; con 30 o más; con 40 | 30; 30; 5; 0 | 32; 32; 32; 0 |
| Partidos jugados en los que los dos equipos traían 15 o más previos | 191 de 424 (45,0 %) | 333 de 584 (57,0 %) |
| Ídem con 20 o más previos | 116 (27,4 %) | 254 (43,5 %) |
| Ídem con 30 o más previos | 0 | 91 (15,6 %) |
| Fecha en que los equipos llegaron a 15 partidos | del 17 al 23 de noviembre | del 28 de octubre al 8 de noviembre |
| Fecha en que llegaron a 20 | del 28 de noviembre al 3 de diciembre | del 10 al 22 de noviembre |
| Fecha estimada en que llegan a 40 con esta temporada, al ritmo actual | del 12 al 20 de enero | del 23 de diciembre al 6 de enero |
| Partidos que le faltan a cada equipo para 40 | de 10 a 14 | de 1 a 7 |
| Partidos de la temporada pasada que habría que bajar para tener 40 ya | entre 176 y 352 | entre 56 y 112 |
| Peticiones aproximadas (7 por partido en NBA, 3 en NHL) | de 1.250 a 2.500 | de 170 a 340 |

El 18/12/2026 se decidió «solo temporada actual» y aquí no se bajó nada. Con la regla de «menos de 15 partidos: sin
probabilidad», hoy los 62 equipos tienen muestra. El número de partidos es configurable (`[data] last_games = 40`).

## Estadísticas guardadas que Gold no usa

El inventario completo, con cobertura y una comprobación contra el acta por cada una, quedó en
`agentes/deportes-datos/out/estadisticas-disponibles.md` (carpeta de trabajo, fuera del repositorio). Lo principal:

| Qué | Cobertura | Fiabilidad contra el acta |
|---|---|---|
| NBA: estadísticas de equipo por cuarto | 491 de 491 | Tiros, triples, libres, asistencias, faltas y pérdidas: entre el 97 % y el 99,9 % iguales al total. Tapones 79,7 %, robos 89,3 %, rebotes ofensivos 91,2 %. |
| NBA: jugada a jugada | 490 de 491 | Por jugador: puntos iguales 97,4 %, tiros 96,9 %, triples anotados 98,4 %, rebotes 97,1 %. Es la única fuente de estadísticas de jugador por cuarto y por mitad. Sin sustituciones. |
| NBA: mapa de tiros (posición y tipo de cada tiro) | 491 de 491 | Por jugador: intentos iguales 99,0 %, anotados 99,6 %. Quién asistió cada canasta (solo en Bronze): 99,6 %. |
| NHL: jugada a jugada | 611 de 612 | Por patinador: goles 98,9 %, asistencias 98,9 %, tiros a puerta 97,7 %, golpes 98,6 %, bloqueos 99,3 %. Da todo por período, saques por jugador e intentos de tiro por jugador. |
| NHL: mapa de tiros (tiros a puerta y tiros fuera) | 610 de 612 | Por patinador, iguales 96,3 %. El porcentaje de gol baja con la distancia, de 10,8 % a 0,8 %. |
| NHL: goles y penalizaciones con minuto | 610 de 612 | Goles en superioridad 99,8 %, en inferioridad 99,9 %, penalizaciones 95,0 %. |
| Bajas y dudas | 436 de 491; 610 de 612 | Se guarda lo que la página decía al descargar. En el histórico eso fue después del partido: no vale como dato previo. |

Dos avisos para quien las use. En el jugada a jugada de NHL el autor de una jugada es el jugador cuyo equipo coincide
con el de la jugada; tomar «el primero de la lista» acierta solo el 47,8 % en tiros a puerta. Y no hay sustituciones en
NBA ni tiempo en hielo por situación en NHL: la fuente no los da.

## Cómo se publica

Unir la rama ya no deja ninguna columna con dos significados: todo lo nuevo son columnas y tablas que se añaden, y
`attempts` vale lo mismo en las filas viejas y en las nuevas. La nube y la actualización de GitHub pueden recibir el
código antes que los datos. Las filas viejas se ponen al día cuando el PC publica todo.

La herramienta de comprobación lee la dirección de la base solo de la variable de entorno
`SPORT_CHECK_DATABASE_URL` y nunca la imprime. En el paso 2 esa variable lleva la dirección de la copia; en los pasos
3 y 8, la de la base de verdad.

Antes de unir la rama (no cambia nada para nadie):

1. Que el PC tenga todos los partidos de la base, también los que publicó la actualización de GitHub (usa la red):

   ```text
   python tools/sport_backfill.py --sport nba --seasons 1
   python tools/sport_backfill.py --sport nhl --seasons 1
   ```

2. Ensayo en una copia desechable de la base de verdad, con el código de la rama. `--real-root` le dice dónde está
   la configuración del proyecto cuando la herramienta corre en otra carpeta (un worktree de la rama); la usa solo
   para negarse si la dirección que le dieron es la de verdad, y sin ella no ensaya:

   ```text
   python -m tools.sport_migration_check --rehearse --data <proyecto>/data --real-root <proyecto>
   ```

   En la copia quita los partidos de los 2 últimos días, corre la actualización diaria como en GitHub (carpeta
   vacía; las respuestas de 365Scores salen de Bronze, sin red), rehace Silver y Gold de una copia de la carpeta de
   datos y lo publica todo. Tiene que terminar en 0 con todas las líneas en OK: el PC tiene todos los partidos; la
   actualización diaria vuelve a traer los quitados, con días de descanso, y crea la tabla de valores excluidos;
   ninguna tabla queda con menos filas; las dos prórrogas quedan corregidas; ningún partido queda sin las columnas
   nuevas; cada valor excluido tiene su casilla en nulo; `attempts` no cambió en ninguna fila; ninguna fila perdió
   sus días de descanso. No modifica la carpeta de datos; necesita unos 600 MB de disco temporal.

3. Foto de la base de verdad. Solo lee:

   ```text
   python -m tools.sport_migration_check --save-counts antes.json
   ```

   Guarda cuántas filas tiene cada tabla y cuáles tienen días de descanso. Es normal que termine en 1: dice FALLA en
   lo que todavía no está migrado.

Unir la rama:

4. La nube y la actualización de GitHub reciben el código. Desde ahí los partidos nuevos se publican con las columnas
   nuevas y con días de descanso. Hasta el paso 7, las filas viejas tienen las columnas nuevas vacías y el modelo de
   NBA en pantalla lee «sin dato» donde falta el descanso (en los últimos 12 partidos se mueve 0,20 puntos por
   equipo como mucho).

Después de unir, en el PC:

5. Repetir el paso 1, por si la actualización de GitHub publicó algún partido entre el paso 1 y el 4.

6. Rehacer Silver y Gold desde Bronze (sin red; de 1 a 3 minutos por deporte):

   ```text
   python -m tools.sport_rebuild --sport nba nhl
   ```

   Tiene que decir «días de descanso con el partido anterior de cada equipo en la base externa» y terminar en 0. Si
   termina en 2, la base no respondió: se repite, y no se publica ese Gold. Reescribe Silver y Gold del PC: conviene
   copiar antes `data/nba` y `data/nhl`.

7. Publicar todo. Reemplaza cada partido que el PC tiene, con sus valores excluidos, en una sola operación por
   deporte:

   ```text
   python tools/sport_publish.py --sport nba
   python tools/sport_publish.py --sport nhl
   ```

8. Comprobar la base de verdad. Solo lee:

   ```text
   python -m tools.sport_migration_check --counts antes.json
   ```

   Tiene que terminar en 0: ninguna tabla con menos filas que en el paso 3, las dos prórrogas corregidas, ningún
   partido sin las columnas nuevas, la tabla de valores excluidos presente y coherente, y ninguna fila que tuviera
   días de descanso los perdió. Si nombra partidos sin las columnas nuevas, son partidos que el PC no tiene: se
   repiten los pasos 5 a 7.

9. La nube guarda lo leído hasta 1 hora: reiniciar la app o esperar.

Resultado del ensayo sobre el doble de la base publicada que usó la revisión (SQLite, con el esquema de hoy), con la
copia de la carpeta de datos del 21/12:

| | NBA | NHL |
|---|---|---|
| Partidos de la base que el PC tiene | 491 de 491 | 612 de 612 |
| Partidos quitados y vueltos a traer por la actualización diaria | 14 de 14 | 18 de 18 |
| Filas publicadas por ella con días de descanso | 28 de 28 | 36 de 36 |
| Filas después de publicar todo: equipo y partido; jugador | 982 y 11.302, las mismas | 1.224 y 23.257, las mismas |
| Valores excluidos guardados, cada uno con su casilla en nulo | 330 | 72 |
| Filas donde `attempts` cambió de número | no aplica | 0 de 1.220 |
| Filas que perdieron sus días de descanso | 0 | 0 |
| Comprobaciones | 9 de 9 bien | 9 de 9 bien |

La foto de antes (paso 3) falla en ese doble 3 de 3 comprobaciones en NBA y 2 de 2 en NHL, y la comprobación de
después (paso 8) pasa 5 de 5 y 4 de 4.

## Lo que no se comprobó

- **Postgres de verdad.** Todo se probó con SQLite. Ni la herramienta ni la publicación se corrieron desde esta rama
  contra la base real ni contra una copia suya: para eso es el paso 2.
- Los tipos de las columnas en la base de verdad. Gold declara ahora el tipo de cada columna, así que no depende de
  quién publique primero; comprobado en SQLite (ninguna columna con dos tipos), no en Postgres.
- La red: `tools/sport_backfill.py` y `tools/sport_publish.py` no se corrieron. Las cuotas y el Gold de la base
  externa no se revisaron.
- Cómo se ve en la nube. Se leyó la base como la lee la nube, en el PC, no en Streamlit Cloud.
- Que el efecto de las dos noches seguidas que ahora estima el modelo de NBA prediga mejor. Solo se midió cuánto se
  mueve el número.
- Si la API ofrece estadísticas de NHL por período: haría falta una petición.
- La cuenta de prórrogas en eliminatorias de NHL: solo hay temporada regular para probarla.
- Las 28 pretemporadas de NHL sin descargar y la final de la Copa NBA (competición 8036, 1 partido) no están en la
  base. No cuentan para los modelos.

## Lo que queda para otros archivos

No se tocaron el dossier, la app ni el modelo de equipo. Para que esto llegue al usuario hace falta:

1. Que los clientes de NBA y NHL usen la pausa común (`shared_pacer`) en seis sitios. Hoy cada cliente se detiene en su
   429, pero el siguiente clic vuelve a preguntar.
2. Que la regla que deduce los ceros de NHL (`sports/dossier.py:136`) reste `goalie_<estadística>` del total del
   equipo. Con eso los tiros a puerta cuadran en 1.168 de 1.168 equipos y partido (hoy 1.163) y las pérdidas en 1.168
   (hoy 718).
3. Que el dossier diga cuántas estadísticas se excluyeron (`quality_flags`) y use la tabla, los promedios y los
   últimos 40 de `sports/standings.py`.
4. Decidir si en NBA se compara a cada jugador con los de su posición (`position_group`). Es un cambio de modelo: hay
   que validarlo antes.
5. Guardar cuotas cerca del inicio de cada partido.
6. Añadir a `DATA_DICTIONARY.md` y `README.md` las columnas nuevas, la tabla `excluded_value`, y que `attempts` de
   NHL está superada por `shot_attempts`.
7. Que la pantalla diga cuándo falta el descanso: que `sports/service.project_game` devuelva `b2b_unknown` (ya lo
   calcula el modelo) y que `ui/page_sport.py` añada «descanso sin dato en N filas de entrenamiento» cuando N sea
   mayor que 0, y «descanso sin dato: <equipo>» cuando falte el del partido.
8. Que la actualización diaria no deje huecos: hoy empieza en el último día guardado, así que un día que falló entero
   no se vuelve a listar si después se publicó un partido posterior. Y que liste también la Copa NBA.

Dos archivos de fuera del encargo inicial sí se tocaron, porque la segunda vuelta lo pedía:
`sports/remote.py` (15 líneas: publica `excluded_value` con sus partidos, en la misma operación) y
`sports/basketball/model.py` (21 líneas: el descanso sin dato).

## Qué corrigió la segunda vuelta

| Qué encontró la revisión | Qué se hizo |
|---|---|
| Unir la rama dejaba `attempts` de NHL con dos significados (69,9 de media en las filas viejas y 59,2 en las nuevas) y no había comando para volver a publicar | `attempts` no se toca y la cuenta buena va en `shot_attempts`. Hay comando para rehacer (`tools/sport_rebuild.py`) y herramienta para ensayar y comprobar (`tools/sport_migration_check.py`) |
| La exclusión borraba el valor original y quitaba mucho más de lo que estaba mal: 185 de las 214 casillas oficiales de NBA eran buenas | Se excluye solo lo que se demuestra mal (37 casillas) y cada valor quitado se guarda y se publica |
| Las filas que publica la actualización de GitHub iban sin días de descanso, y el modelo de NBA lo leía como «descansado» | El descanso sale del partido anterior guardado en la base (28 de 28 y 36 de 36 en el ensayo) y el modelo no lee «descansado» donde falta |
| El cambio del modelo de NBA en pantalla era 0,26 puntos y no 0,064 | Medido de nuevo con todas las filas con su dato: 0,59 puntos y 2,91 puntos de probabilidad |
| `last_before_start` devolvía la cuota de apertura como última previa | La deja fuera; una prueba falla si alguien lo deshace |
| El tipo de `shots_missed` y `shots_blocked` en la base dependía de quién publicara primero | Gold declara el tipo de cada columna |
| El informe decía que la rama guardaba cada consulta de cuotas entera | No era un cambio de la rama: ya se guardaban así. Corregido arriba |
