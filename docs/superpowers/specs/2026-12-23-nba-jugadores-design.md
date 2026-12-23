# Motor de jugadores NBA — diseño

Fecha: 2026-12-23, segunda vuelta (después de la revisión independiente). Rama `nba-jugadores`. Nada está conectado a la
app ni llega a `main`. Los números están en `docs/superpowers/reports/2026-12-23-nba-jugadores-medicion.md`.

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

Sin posición conocida: se encoge hacia la media de la liga y se dice. Un dato que falta deja ese mercado sin número, nunca
en 0. Las explicaciones usan nombres en español (rebotes, triples intentados, base, pívot), no nombres de columnas.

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
- `config/sports/nba_players.toml`: parámetros, cada uno con cómo se midió; escalones de la casa; columna de la posición.
- `tools/nba_player_check.py`: recorrido del modelo de hoy y del motor en las mismas líneas y en los escalones «N o más»,
  tablas del informe y valores típicos.
- Pruebas: `tests/test_nba_player_engine*.py` (76).

## 7. Valores típicos del archivo de parámetros: cómo y cada cuánto rehacerlos

Tres cosas del archivo salen de toda la liga y envejecen: las tasas por minuto de cada posición, el acierto de triples de
la liga y los escenarios de minutos (seis tramos de 20 valores).

Cómo: `python tools/nba_player_check.py --data <carpeta> --typical --cut <fecha>` imprime los tres, medidos solo con
partidos anteriores a esa fecha. Se copian a mano a `[prior.*]` y a `[minutes] nodes` de
`config/sports/nba_players.toml`. La herramienta no escribe el archivo.

Cuánto cambian las probabilidades si no se rehacen (medido sin mirar resultados: los mismos 78 últimos partidos con
valores de distintas fechas, contra los valores al día, que son los medidos hasta el 2026-12-22 con 2.952 filas de
minutos; en puntos de probabilidad):

| Valores medidos | Filas de minutos con que se midieron | Línea central: media / 95 % / máximo | Escalones 55-97 %: media / 95 % / máximo |
|---|---|---|---|
| El archivo de hoy (corte 2026-12-11) | 1.633 | 0.27 / 0.65 / 2.74 | 0.25 / 0.64 / 3.83 |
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
- Al conectar el motor conviene rehacerlos con la fecha del día. Desde ese momento el bloque «no vistos» de la herramienta
  deja de ser limpio para esos valores (quedarían medidos con esos mismos partidos); para repetir el veredicto hay que
  usar el archivo de este commit.

## 8. Posición del jugador: de qué columna y con qué valores

El motor recibe la posición de una de dos maneras: un diccionario `positions` (jugador → posición) pasado a
`project_game`, o una columna de `player_game` cuyo nombre está en el archivo de parámetros (`position_column`, hoy
`"position_role"`). Si se pasan las dos, manda el diccionario. De la columna toma el último valor no vacío de cada jugador.

| Columna que añade la rama de datos a Gold | Sale de Silver `player_stat` | Valores | ¿Sirve? |
|---|---|---|---|
| `position_role` | `formation` | PG, SG, SF, PF, C | Sí: las tasas del archivo están medidas por estos cinco |
| `position_group` | `position` | Base (casi siempre PG o SG), Atacante (SF o PF), Pivot (C) | No tal cual: ninguno de esos valores está en el archivo, así que todos quedarían como «posición desconocida» y se encogerían hacia la media de la liga (la explicación lo dice). Para usarla habría que volver a medir las tasas por esos tres grupos con `--typical` y comprobar que no predice peor |

En los datos de hoy los 500 jugadores con minutos tienen `formation`, uno solo por jugador. Hasta que la rama de datos
llegue, la conexión puede pasar `positions` leído de Silver, como hace `tools/nba_player_check.py::load_tables`.

## 9. Receta para conectarlo (no se hizo; la ejecuta otro agente cuando el usuario lo apruebe)

Lo que el motor necesita ya lo carga la app: `sports/service.py:320-324` lee `tg` (`team_game` de toda la liga) y `pg`
(`player_game` solo de los dos equipos). Una prueba confirma que con las filas de los dos equipos el motor da lo mismo
que con las de toda la liga. Tiempo por partido: 0.2 s el motor, 0.6 s con el intervalo de todos los escalones de todos
los jugadores.

1. `sports/dossier.py::player_props()` (línea 367, el `dict` de cada fila): añadir `player_id=int(p["player_id"])`. Hoy la
   fila solo lleva nombre y equipo, y hace falta para buscar al jugador en el motor sin volver a casar nombres.
2. Función nueva, con sus pruebas, por ejemplo `sports/basketball/player_bridge.py::with_engine(cfg, props, pg, tg, view)`:
   - `par = load_params()`; `ctx = default_context(tg, h, a, view["start_utc"], game_id=view.get("game_id"), max_games=par.max_games)`
     (`h` y `a` son los identificadores de local y visitante, como en `build_dossier`);
     `jugadores = {p.player_id: p for p in project_game(pg, tg, ctx, par)}`. Sin `absent` ni `playing` (ver punto 7).
     Para cada fila, `jugador = jugadores.get(fila["player_id"])` y `s = jugador.stats[mercado]`.
   - Mercado de cada fila: `player_points` → `pts`, `player_rebounds` → `reb`, `player_assists` → `ast`, `player_threes` →
     `fg3m`, `player_pra` → `pra`, `player_pr` → `pr`, `player_pa` → `pa`, `player_ra` → `ra`.
   - Si la fila viene descartada porque la línea no cuadra con las otras del jugador (`sports.line_check.REASON`), no
     se toca: ahí no hay probabilidad con ningún modelo.
   - Si el motor tiene al jugador y da probabilidad (`s.pmf is not None`): `model = s.prob_over(fila["line"])` (la línea ya
     viene convertida por `_threshold`: en ofertas «sí» con línea entera N es N − 0.5, lo mismo que `s.at_least(N)`),
     `ci90 = jugador.prob_interval(mercado, fila["line"])`, `proj = s.mean`, `n = s.games`,
     `exp_minutes = jugador.minutes`, y dos campos nuevos: `model_name = s.model` y `why = s.why`. `sd` describe la
     campana del modelo de hoy: en estas filas se deja vacía.
   - Lo que el puente no toca: la línea (la sigue eligiendo `player_props`: la principal de la casa y, si hay varias, la
     más cercana a la proyección del modelo de hoy), `fair`, `best_odds`, `best_house`, `p_simple` (la media de la
     temporada, que sigue sirviendo de referencia) y los aciertos contra la línea.
   - Si el motor tiene al jugador y se abstiene (`s.pmf is None` y `s.mean` con valor: menos de 15 partidos, vuelta de
     ausencia, cambio de rol): sin probabilidad (`model = None`), `proj = s.mean`, `discarded = s.why` (ya está en
     palabras: «volvió tras 4 partidos del equipo sin jugar; lleva 6 partidos desde entonces y hacen falta 15: sin
     probabilidad; …»). El modelo de hoy se abstiene en las mismas filas.
   - Respaldo, «el siguiente modelo más simple, y se dice»: si el motor no tiene al jugador, o le falta un dato de ese
     mercado (`s.mean is None`), o falla entero, la fila se queda con los números del modelo de hoy y lleva
     `model_name = "nba-simple-v3"` y `why = "el motor de jugadores no dio número (<motivo del motor>); se usa el modelo simple"`.
     Si tampoco el modelo de hoy da número, queda sin probabilidad con su motivo, como hoy.
3. `sports/dossier.py::build_dossier()` (línea 554): después de `props = player_props(...)`, solo para NBA,
   `props = with_engine(cfg, props, pg, tg, view)`. `selections()` y lo demás leen las mismas claves de siempre.
4. Tabla «Líneas de jugador de hoy» (`sports/dossier.py:971-984`): una columna corta «Modelo» (`jugadores-v1` o
   `simple-v3`); la explicación completa (`why`) va al JSON de detalle, no al resumen (límite de 60.000 bytes), con un
   párrafo fijo que explique el motor una vez. Donde no hay probabilidad se muestra `discarded`, como hoy.
5. Versión: `config/sports/nba.toml:100` `model_version = "nba-simple-v3"` pasa a un nombre nuevo que diga las dos partes,
   por ejemplo `"nba-simple-v3+jugadores-v1"`. Ese texto es el que sale en la cabecera (`sports/dossier.py:863`) y el que
   se guarda con cada predicción (`sports/prediction_log.py:41`): así el historial separa lo predicho antes y después, y
   la cuenta de 200 partidos por versión empieza de nuevo.
6. Marca de candidata (`core/selection.py:112-116`: titular con 28 minutos esperados o más): pasará a usar los minutos del
   motor en las filas del motor. En el recorrido eso cambia de lado a 72 de 995 jugador-partido (7 %). `starter` sigue
   saliendo del modelo de hoy. `player_value_enabled = false` no se toca: nada de esto prueba valor contra la casa.
7. Bajas: no pasar al motor la lista de bajas guardada. Medido: en las líneas no mejora y con ella los escalones de 70 %
   o más prometen 3.2 a 3.7 puntos de más (sin ella, 0.4 a 1.3): los minutos recientes de los presentes ya traen esa
   ausencia y repartirla otra vez la cuenta doble. `playing` (lista exacta de quién juega) sí mejora, pero solo se sabe
   cerca del inicio: queda para cuando el usuario la confirme a mano.
8. Escaleras «N o más» (hoy la app no las lee; el lector es trabajo de la rama de cuotas): por cada oferta (jugador,
   mercado, N) el motor entrega la probabilidad `s.at_least(N)`, su intervalo `jugador.prob_interval(mercado, N − 0.5)`,
   los partidos usados `s.games`, el modelo y la explicación. Son ofertas de un solo lado: quitar el margen de la casa es
   asunto de `core/devig.one_sided` (rama `cuotas`), como ya hace fútbol en `analysis/value.py`; el motor no opina del
   margen. Un partido trae cientos de escalones en la zona del usuario (un titular tiene unos 6 entre 62 % y 77 %): antes
   de llamar «valor» a alguno hace falta la corrección por la cantidad de mercados mirados (sección 9 de la especificación).
9. Avisos que el dossier debería llevar mientras no haya más partidos medidos: de 80 % para arriba el motor prometió unos
   2 puntos de más en los partidos no vistos (sobre todo en rebotes y en las combinadas que los llevan); en titulares
   habituales no predice mejor que la media de la temporada. Pendiente de mirar con más partidos: los escalones altos de
   triples de titulares prometieron 3.9 puntos de más en selección y 1.1 en los no vistos (informe, sección 5).
10. Antes de publicar: rehacer los valores típicos (sección 7) y correr `tests/test_nba_player_engine*.py` y las pruebas
    de `sports/`.

Fechas: el motor compara `start_utc` de las tablas con el del partido igual que `sports/service.py:140`
(`pd.to_datetime(...) < pd.Timestamp(...)`); si un lado trae zona horaria y el otro no, falla igual que fallaría ese código.

## 10. Lo que no cubre

La casa también vende, por jugador, y el motor no los tiene: puntos en el primer cuarto, robos, tapones, robos + tapones
y doble-doble. No hay modelo para ellos en esta rama.
