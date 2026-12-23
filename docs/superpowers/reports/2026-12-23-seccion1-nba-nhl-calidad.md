# Sección 1 (fuentes y calidad de datos), NBA y NHL: antes y después

Medido el 23/12/2026 sobre una copia de la base real, con datos hasta el 21/12/2026: NBA 491 partidos (424 oficiales
y 67 de pretemporada, 30 equipos) y NHL 612 (584 oficiales y 28 de pretemporada, 32 equipos). «Antes» es Silver y Gold
tal como estaban. «Después» son los mismos JSON de Bronze procesados con el código de la rama
`deportes-seccion1-datos`, sin red. La base real no se tocó y no se publicó nada.

Se repite con:

```text
python -m tools.sport_quality_report --data <carpeta nueva> --before <carpeta anterior>
```

## Resultado

Ningún marcador cambia y ningún partido sale de la muestra. De las 2.206 filas de equipo y partido y las 34.559 de
jugador, lo que cambia es:

- **NBA**: la duración y el ritmo de 2 partidos (4 filas de equipo, y el uso de sus 40 jugadores), y 214 casillas de
  jugador que pasan a «sin dato» en 5 equipos y partido oficiales porque sus jugadores no sumaban el total del equipo.
- **NHL**: `attempts` (intentos de tiro) en todas las filas, que estaba un 24 % inflado, y 8 casillas de bloqueos
  que pasan a «sin dato» en 1 equipo y partido oficial.
- En pretemporada, que no entra en los modelos: 308 casillas de jugador de NBA y 64 de NHL pasan a «sin dato», y las
  hojas vacías de los dos equipos de un partido de NHL dejan de estar guardadas como ceros.
- Los días de descanso de los últimos partidos, que en la base real estaban atrasados. No es por el código nuevo: está
  explicado más abajo.
- Lo demás son columnas y una tabla nuevas.

### NBA, partidos oficiales

| Control | Antes | Después |
|---|---|---|
| Partidos | 424 | 424 |
| Partido y equipo repetidos; partido y jugador repetidos | 0 | 0 |
| Cuartos + prórroga distinto del marcador final (partidos) | 0 | 0 |
| Prórroga marcada sin empate a los 48 minutos (partidos) | 1 | 0 |
| Prórrogas guardadas distintas de las jugadas (partidos) | 2 | 0 |
| Minutos de los jugadores distintos de 5 × la duración del partido (equipos y partido) | 6 | 2 |
| Jugadores distintos del equipo: puntos | 3 | 0 |
| Jugadores distintos del equipo: tiros de campo anotados; intentados | 2; 2 | 0 |
| Jugadores distintos del equipo: triples anotados; intentados | 1; 1 | 0 |
| Jugadores distintos del equipo: libres anotados; intentados | 0; 1 | 0 |
| Jugadores distintos del equipo: rebotes ofensivos; defensivos | 1; 2 | 0 |
| Jugadores distintos del equipo: asistencias; robos | 2; 2 | 0 |
| Jugadores distintos del equipo: tapones; faltas | 0; 0 | 0 |
| Puntos de un jugador distintos de lo que dan sus tiros | 1 | 0 |
| Partidos sin filas de jugador | 1 | 1 |
| Partidos sin jugada a jugada | 1 | 1 |
| Marcas en `data_check` | no existía | 22, de ellas 18 excluyen |
| Equipos y partido con alguna estadística de jugadores excluida | no existía | 5 de 848 |

Los descuadres se cuentan sobre lo que un modelo puede leer: una estadística ya excluida deja de contar como
descuadre y pasa a contar como marca. En pretemporada (67 partidos, no entran en los modelos) hay otras 28 marcas en 5
equipos y partido.

### NHL, partidos oficiales

| Control | Antes | Después |
|---|---|---|
| Partidos | 584 | 584 |
| Partido y equipo repetidos; partido y jugador repetidos | 0 | 0 |
| Períodos + prórroga + tanda distinto del marcador final (partidos) | 0 | 0 |
| Intentos de tiro (`attempts`): media por equipo y partido | 70,3 | 56,5 |
| Jugadores sin el portero distintos del equipo: pérdidas | 450 | 450 |
| Jugadores sin el portero distintos del equipo: asistencias | 25 (*) | 25 |
| Jugadores sin el portero distintos del equipo: tiros a puerta | 5 | 5 |
| Jugadores sin el portero distintos del equipo: goles | 2 | 2 |
| Jugadores + portero distintos del equipo: pérdidas, asistencias, tiros a puerta, goles | no existía | 0, 0, 0, 0 |
| Jugadores distintos del equipo: bloqueos | 1 | 0 |
| Jugadores distintos del equipo: golpes; robos | 0; 0 | 0 |
| Minutos de penalización: los jugadores suman más que el equipo | 0 | 0 |
| Tiempo en hielo de un jugador mayor que el partido | 0 | 0 |
| Paradas + goles en contra distinto de tiros en contra | 10 | 10, marcados |
| Equipos con un número de patinadores distinto de 18 | 1 | 1, marcado |
| Jugador repetido en un equipo (mismo nombre, dos filas) | 1 | 1, marcado |
| Hoja de equipo vacía guardada como ceros (en pretemporada) | 2 | 0 |
| Marcas en `data_check` | no existía | 14, de ellas 1 excluye |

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
- **Minutos de NBA.** De los 6 equipos y partido que no daban 5 × la duración, 4 eran esas dos prórrogas. Quedan 2
  (4812278 y 4812417): a cada uno le falta la fila de un jugador. Marcados.
- **Jugadores que no suman, NBA.** Cinco equipos y partido oficiales: 4811280/1307 (un jugador con 19 puntos cuando
  sus tiros dan 17; el equipo, 111 contra 113), 4812278/1326 y 4812417/1315 (falta un jugador: no suman puntos, tiros,
  rebotes ni asistencias), 4811315/1315 y 4812590/1314 (un robo de diferencia). En cada uno, la estadística que no
  suma queda sin dato para todos los jugadores de ese equipo en ese partido. El equipo conserva su total.
- **Pérdidas de NBA.** El equipo supera a sus jugadores en 534 de 980 equipos y partido (de 1 a 5): son las «pérdidas
  de equipo» (24 segundos, 5 segundos). No es un error y no se marca.
- **`attempts` de NHL.** Sumaba tiros a puerta + tiros fallados + bloqueos del rival, pero los «fallados» del jugada a
  jugada ya traen los bloqueados. Ahora: tiros a puerta (27,4) + fuera (15,5) + bloqueados (13,7) = 56,5. Los
  bloqueados así contados coinciden con los bloqueos que el acta le da al rival en el 90,6 % de los casos y a 1 o
  menos en el 98,9 %. Ningún modelo usa hoy esta columna.
- **El portero de NHL.** Su hoja solo trae paradas, tiros en contra y tiempo, pero el total del equipo cuenta también
  sus pérdidas (570 en 450 equipos y partido), asistencias (25), tiros a puerta (5) y goles (2, los dos a puerta
  vacía). Por eso los jugadores «no sumaban». Lo que hizo el portero sale del jugada a jugada y va en cuatro columnas
  nuevas del equipo (`goalie_goals`, `goalie_assists`, `goalie_sog`, `goalie_giveaways`); su fila queda como la mandó
  la fuente. Con eso suman los 1.168 equipos y partido en las cuatro estadísticas.
- **El único descuadre real de NHL oficial**: 4774621, equipo 6391, 11 bloqueos del equipo contra 10 de sus
  jugadores. Los bloqueos de esos jugadores quedan sin dato.
- **Avisos que no quitan nada.** Paradas que no cuadran con los tiros en contra (10 equipos y partido, siempre por 1),
  un equipo con 17 patinadores (4774445) y «Denver Barkey» dos veces en el 4774385: la segunda fila lleva otro
  identificador y los números de otro patinador.
- **Hoja vacía.** En el 4862916 (pretemporada) la fuente mandó todas las estadísticas en 0 con marcador 4–2. Se
  guardaban como ceros; ahora quedan sin dato, con aviso.
- **Ceros de NHL.** La fuente no manda los ceros de los patinadores y Gold guarda «sin dato». No se rellena nada: la
  regla que deduce el 0 sigue en el dossier, solo para quien jugó y solo donde los jugadores suman el total.

## Qué cambia en lo que la app calcula hoy

Se pasó el código actual del dossier y de los modelos, sin tocarlo, por el Gold de antes y por el de después.

| Qué | NBA | NHL |
|---|---|---|
| Partidos de la muestra de cada equipo (lo que vigila el aviso de «muestra incompleta») | 424 y 424, los mismos | 584 y 584, los mismos |
| Modelo de equipo del dossier, últimos 60 partidos: mayor diferencia en la media esperada | 0,000000 | 0,000000 |
| Promedios de equipo del dossier (últimos 5, últimos 10, temporada) que cambian | 4 de 720 | 0 de 1.056 |
| Proyecciones de jugador que cambian | 87 de 1.708, en 33 de 427 jugadores | 0 de 2.916 |
| Mayor cambio en una proyección de jugador | 0,27 puntos (de 18,03 a 17,76) | — |
| Modelo de valoraciones de NBA: mayor cambio en puntos esperados, 100 cruces | 0,064 | — |
| Dossier completo de los 2 partidos con cuotas guardadas: líneas que cambian | 2 de 413 y 0 de 393 | 0 de 416 y 0 de 406 |

Los 4 promedios de NBA son el ritmo de temporada de los 4 equipos de las dos prórrogas. Las proyecciones que cambian
son de 33 jugadores de tres equipos (1307, 1315 y 1326), los de los tres equipos y partido en que no sumaban puntos,
rebotes o asistencias: pierden ese partido de su muestra. En los otros dos solo se excluyen los robos, que el dossier
no proyecta. En el dossier de Wizards–Knicks las dos líneas son el ritmo de temporada de Washington (de 100,6 a 100,2)
y dos jugadores empatados en minutos que intercambian su puesto en la lista.

En el modelo de valoraciones de NBA cambian 4 de las 848 filas con las que aprende, las de las dos prórrogas: en el
4812297 la eficiencia estaba inflada (un equipo figuraba con 139,9 y es 126,7) y en el 4812414 rebajada (114,2 por
125,0). En ese modelo influyen también las 4 filas que pasan a «jugó el día anterior» (siguiente apartado).

## Días de descanso: un atraso que ya estaba

Al reconstruir Gold cambian también `rest_days`, `b2b` y `three_in_four` de los partidos más recientes. No es por el
código de la rama: la función que los calcula no se tocó y el calendario guardado es idéntico antes y después.

Gold solo da el descanso de un partido cuando sabe que conoce el calendario completo del equipo entre ese partido y el
anterior; si no, lo deja sin dato. Y solo se reconstruye cuando se descarga un partido. De ahí salen dos atrasos:

- La actualización diaria guarda el calendario de cada día por separado, y un día suelto nunca une un partido con el
  anterior. Los partidos posteriores a la carga inicial (18/12) quedan sin descanso hasta que se exporta un dossier de
  ese equipo o de un rival reciente, que es cuando se guarda su calendario.
- En la copia, el último partido se descargó el 21/12 a las 14:03 (NBA) y a las 14:04 (NHL), y los calendarios de
  equipo de ese día se guardaron desde las 14:06 y las 14:07 (35 filas en NBA, 34 en NHL). Gold no los había visto.

| Filas de equipo, partidos oficiales | NBA | NHL |
|---|---|---|
| Sin días de descanso en la base real | 45 de 848 | 53 de 1.168 |
| Sin días de descanso después de reconstruir | 18 | 20 |
| Pasan a tener dato (de ellas, jugó el día anterior) | 27 (4) | 33 (9) |
| Tenían un dato y era otro | 3 | 1 |

Casi todas son de los partidos del 18 al 21 de diciembre. Comprobado: calculado con el calendario tal como estaba en
la última descarga sale exactamente el Gold de la base real, y con el calendario de hoy sale exactamente el Gold
nuevo. Las 4 filas con un dato distinto dependen de un partido que entró después al calendario:

- NBA: la final de la Copa NBA (4911601, noche del 11 de diciembre). Es una competición aparte, no se descarga y no
  sale en el listado de la liga. El siguiente partido de cada finalista figuraba con 4 días de descanso y fue 1.
- NHL: un partido de pretemporada sin descargar (4762902), la misma noche que otro del mismo equipo.

De las tres columnas, los modelos de NBA y NHL solo leen `b2b`:

- El modelo de equipo del dossier rellena el que falta con las fechas de los partidos guardados
  (`sports/compare.py:65`). Por eso da lo mismo antes y después.
- El modelo de valoraciones de NBA lee «sin dato» como «no jugó ayer» (`sports/basketball/model.py:52`). Son 4 de
  848 equipos y partido.
- El descanso del partido que se analiza lo calcula el dossier por su cuenta (`sports/dossier.py:461`).

En la base externa el atraso puede durar más, porque solo se publican los partidos nuevos (`sports/extract.py:232`).
No se comprobó. Esto no se corrigió en la rama; la propuesta está al final.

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

Cada cuota lleva lo que pide el encargo, y `odds_store.last_before_start` devuelve la última previa de cada precio.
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

## Qué habría que volver a publicar

Las cuatro tablas de la base externa, enteras: `nba_team_game`, `nba_player_game`, `nhl_team_game` y
`nhl_player_game`, después de reconstruir Silver y Gold desde Bronze (sin red; unos 50 segundos por deporte). La
tabla `data_check` es local y no se publica. Todo lo nuevo son columnas que admiten «sin dato», así que la nube puede
recibir el código antes que los datos.

## Lo que no se comprobó

- La base externa: ni sus cuotas ni su Gold. No se usó la red.
- Cómo se ve en la nube el Gold nuevo. Se probó el código actual con el Gold nuevo en el PC, no en Streamlit Cloud.
- Si la API ofrece estadísticas de NHL por período: haría falta una petición.
- La cuenta de prórrogas en eliminatorias de NHL: solo hay temporada regular para probarla.
- Las 28 pretemporadas de NHL sin descargar y la final de la Copa NBA (competición 8036, 1 partido) no están en la
  base. No cuentan para los modelos.

## Lo que queda para otros archivos

No se tocaron el dossier, los modelos, la app ni la publicación. Para que esto llegue al usuario hace falta:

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
6. Añadir las columnas y la tabla nuevas a `DATA_DICTIONARY.md` y `README.md`.
7. Que los días de descanso no se queden atrás. Son tres cambios: que la actualización diaria guarde el calendario
   de forma que una un día con el siguiente (esto es de los archivos de datos; no se hizo porque cambia cómo se
   guarda el calendario y conviene probarlo con la fuente delante), que Gold se reconstruya cuando cambia el
   calendario, y que esas filas se vuelvan a publicar, no solo los partidos nuevos.
