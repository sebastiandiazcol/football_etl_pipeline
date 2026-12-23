# NHL, mercados de patinadores: motor de jugadores — diseño

Fecha: 2026-12-23. Rama `nhl-jugadores-conexion`. El motor ya está conectado al dossier de NHL en esta rama; nada está
publicado. Los números están en `docs/superpowers/reports/2026-12-23-nhl-jugadores-medicion.md`. Tercera versión del
mismo día: la segunda (tras una revisión independiente) cambió el párrafo final de la sección 4; esta cambia las
secciones 6 y 7, que ya no son una receta sino lo que se hizo.

## 1. Pedido

- Del usuario: exprimir los últimos 20 a 40 partidos de los dos equipos y de cada jugador, con toda la estadística que
  haya guardada y la matemática que haga falta, en mercados poco competidos (especiales de jugador).
- De su especificación, sección 6: «Tiros a puerta: tiempo en hielo en igualdad y en superioridad por separado. …
  Prioridad: tiros a puerta, atajadas, bloqueos y mercados por periodo». Las atajadas son de otro motor (porteros).
- Reglas que mandan: se decide por log loss en partidos no vistos; si casi empatan, el más simple; menos de 15
  partidos, sin probabilidad; lo que falta es nulo, nunca 0; la dispersión se mide con toda la muestra, nunca por
  jugador; cada número lleva el modelo usado y el porqué.

## 2. Qué hay hoy

- `sports/dossier.py: players()` proyecta cada jugador como tasa por minuto × minutos esperados. La tasa sale de sus
  últimos 15 partidos, acercada a su temporada, y esta a la media de su posición DENTRO de su equipo. Los minutos son
  la media de sus últimos 5 partidos. `player_props()` convierte la media en probabilidad con Poisson.
- Mercados con modelo hoy: tiros a puerta, puntos (1 o más) y «anotará» (oculto). Bloqueos, golpes y asistencias no.
- Datos (584 partidos de temporada regular, 2026-09-29 a 2026-12-21, 21.023 filas de patinador con minutos):
  - La caja no trae el tiempo en hielo en igualdad y en superioridad por jugador: solo el total.
  - El jugada a jugada de Silver sí deja reconstruir, por jugador, los tiros que no fueron a puerta, los que le
    bloquearon, las pérdidas y los intentos en superioridad. Comprobado contra la caja: tiros a puerta iguales en el
    98,8 % de las filas, bloqueos en el 99,4 %, golpes en el 98,6 %.
  - La columna `attempts` de Gold `team_game` cuenta dos veces los tiros bloqueados (media 70,3 contra 56,6 reales).
    No se usa aquí y no se corrigió (es un archivo que ya existía).

## 3. Enfoques considerados

Todo se eligió en la primera parte de la temporada (validación: 196 partidos, unas 5.460 unidades jugador-partido por
mercado). Log loss de pasar líneas cercanas al nivel del jugador; menos es mejor. Entre corchetes, intervalo del 90 %
remuestreando partidos enteros.

| Enfoque | Qué es | Resultado en validación |
|---|---|---|
| A. Contracción simple | cada estadística sola: (conteo + k × tasa de la posición en la liga) / (minutos + k) | tiros a puerta −0,0021 [−0,0037; −0,0005] contra hoy; bloqueos −0,0017; puntos −0,0021 |
| B. Intentos de tiro | tasa de intentos × parte que va a puerta, las dos acercadas a la posición | tiros a puerta −0,0032 [−0,0050; −0,0013] contra A; solo sirve para ese mercado |
| C. Igualdad y superioridad aparte | tasa sin superioridad × minutos + tasa en superioridad × superioridades esperadas | −0,0008 contra A como mucho, y ni con el número REAL de superioridades mejora: no entra |
| D. Regresión jerárquica (`fit_counts`) | efecto de jugador y de rival penalizados, minutos como exposición, ajuste diario con toda la liga | empata con A (tiros a puerta −0,0005, bloqueos −0,0003, sin significación): no entra |
| E. Contracción conjunta | el vector de tasas del jugador se acerca a su posición de una vez, usando cómo se mueven juntas las estadísticas entre jugadores | contra A: tiros a puerta −0,0025, bloqueos −0,0016, puntos −0,0061, asistencias −0,0060, goles −0,0034, golpes −0,0016 |
| F. Entorno del equipo por regresión o por la cuota de la casa | tiros o goles esperados del equipo con ataque, defensa, sede y probabilidad de ganar de bwin | en el jugador no mejora (tiros a puerta +0,0001 a +0,0009; puntos −0,0021 [−0,0046; +0,0005]) |

Otras cosas probadas que no cambiaron nada: vida media de la tasa (5 empeora; 25, 40 y «todo» empatan), 12 maneras de
estimar los minutos (empatan), posición fina (centro, ala, defensa) o por nivel de minutos como punto de partida, y
repartir los minutos del equipo entre los que juegan (empeora). En total, unas 1.080 combinaciones de variante y
mercado, todas en validación.

## 4. El elegido: E, con entorno y dispersión solo donde ayudan

1. **Tasas por minuto contraídas en conjunto.** El vector del jugador (tiros a puerta, tiros fallados, tiros que le
   bloquean, goles, asistencias, bloqueos, golpes, pérdidas, robos, intentos en superioridad y sus minutos por
   partido) se acerca a la media de su posición según `media + S (S + D)^-1 (observado − media)`: `S` es cómo varían
   y se acompañan esas tasas entre los jugadores de la posición (medido con todos, resumido en 2 rasgos más lo propio
   de cada estadística) y `D` el ruido de conteo de ese jugador (más grande cuantos menos minutos tiene). Con una sola
   estadística es exactamente la contracción simple. Lo de la superioridad que pedía la especificación entra así: como
   una coordenada del vector (intentos en superioridad), que es donde mostró servir (puntos y asistencias).
2. **Minutos esperados**: sus partidos anteriores, el último pesa 1 y cada 5 partidos atrás la mitad.
3. **Entorno del partido** (`GameContext`): esperado hoy / habitual del equipo. Por defecto solo mueve lo que la
   validación mostró: goles que recibe el rival (puntos, asistencias, goles) y tiros que le bloquean al rival más la
   sede (bloqueos). En tiros a puerta y golpes vale 1.
4. **Conteo**: Poisson; binomial negativa con un alfa por mercado y posición donde la verosimilitud mejora con claridad.
5. **Modelos de reserva, y se dice cuál se usó**: sin jugada a jugada, el vector con las 6 estadísticas de la caja; con
   menos de 30 jugadores con 100 minutos en la posición, o sin saber cómo es la liga (ni tabla de la liga entera ni
   referencia guardada), la contracción simple. Menos de 15 partidos del jugador o de un equipo: media sí,
   probabilidad no.

Por qué uno solo para todos los mercados y no el mejor de cada mercado: menos decisiones tomadas mirando la validación
y un solo mecanismo que probar y explicar. Cuesta como mucho 0,0007 de log loss en algún mercado.

Comprobado después en los 137 partidos de prueba (informe), con el intervalo fuera del cero:

- mejora al modelo de producción (el `player_props` real) en **tiros a puerta y puntos**;
- mejora a la fórmula de hoy aplicada a una columna que hoy no es mercado en **asistencias y «anotará»**;
- **bloqueos y golpes** no tienen modelo de hoy con que compararse: contra la contracción simple, bloqueos empata y
  golpes gana por muy poco, y los dos prometen de más (de 4 a 6 puntos) cuando dicen entre 55 % y 70 %.

Dos matices más: el vector de la caja sola logra casi lo mismo que con el jugada a jugada (que solo añade algo en
puntos y asistencias), y en tiros a puerta la ventaja del conjunto sobre la contracción simple roza el cero.

## 5. La costura con el motor de equipos

`GameContext` (en `sports/hockey/skater_engine.py`) lleva, para un equipo: lo habitual y lo esperado hoy en tiros a
puerta, intentos, goles, bloqueos, golpes y superioridades; partidos disponibles de cada equipo; descanso y bajas.
`default_context()` lo llena con Gold. El motor de equipos solo tiene que devolver otro `GameContext` con sus valores
esperados y pasarlo en `game_projections(..., contexts={team_id: contexto})`. Cuánto podría aportar, medido con el
total REAL del equipo en lugar del esperado (un techo, no un modelo): tiros a puerta −0,021, bloqueos −0,031, puntos
−0,062 de log loss.

## 6. Cómo quedó conectado (tercera ronda; rama `nhl-jugadores-conexion`, sin publicar)

El motor entra al dossier por el puente común de jugadores de NBA y NHL, `sports/player_bridge.py`. Lo escribió el
autor del motor de NBA; en esta rama están sus dos commits tal cual. Cada deporte declara en su configuración qué
funciones suyas llama el puente. Todo lo de NHL vive en `sports/hockey/skater_bridge.py`. Sin esas líneas de
configuración, el dossier es el de antes.

### 6.1 Lo que decidió el coordinador (2026-12-23)

Tras la segunda ronda:

- Se muestran **tiros a puerta, puntos y asistencias**. «Anotará» sigue oculto. Bloqueos y golpes se calculan pero
  no se muestran. Está escrito en `config/sports/nhl_players.toml`, `[markets]`: `display` y `held_back`; cada
  `Projection` trae `display` (verdadero o falso).
- Un solo modelo conjunto para los tres mercados que se muestran.
- En la nube, **solo Gold**: sin columnas del jugada a jugada. La variante con jugada a jugada queda como
  herramienta de laboratorio.

Para conectarlo (tercera ronda):

- **Quién recibe probabilidad: los mismos que hoy.** La cuenta vuelve a empezar tras una ausencia o un cambio de rol
  y con menos de 15 partidos no hay probabilidad. El motor puede estimar con toda la temporada; solo publica donde el
  dossier ya publicaba. La medición de los demás casos queda en el informe como opción abierta para el usuario.
- **Tabla de jugadores: una fuente por columna, con su nombre.** Tiros a puerta, puntos y asistencias, del motor en
  todo jugador que el motor proyecta; goles, del modelo simple, y lo dice. Nunca dos números de lo mismo.
- **La referencia de la liga**: tabla propia y pequeña en la base externa, refrescada por el trabajo diario y por un
  comando en el PC después de un backfill; nunca dentro de `run_ingest`. Su antigüedad se enseña junto a la fecha de
  los datos. La antigüedad sola nunca apaga el modelo; pasados 7 días el dossier dice cuántos tiene.
- **Jugadores que cambiaron de equipo**: límite aceptado; la fila dice que solo cuentan sus partidos con el equipo de
  ahora.
- **Mínimo de 16 equipos** para calcular la referencia: aceptado.
- **Registro**: las líneas del motor se guardan como las demás selecciones, cada una con el nombre del modelo que la
  hizo, sin cambiar la versión del deporte (`nhl-simple-v4`).
- Los partidos de la prueba son desde ahora una mirada posterior, no un veredicto.

### 6.2 Las llamadas que hace el puente de NHL

Ejecutadas tal cual con los datos reales sobre el último partido guardado (48 jugadores en el dossier de hoy, 43
patinadores, los 43 con proyección del motor).

```python
import json
from sports.hockey import skater_engine as SE, skater_features as SF

params = SE.load_params()                                        # config/sports/nhl_players.toml

# A. Una vez al día, con la liga entera: la referencia de la liga (un JSON de 3,6 kB). `league_store.refresh`
table = SF.skater_table(cfg, player_game_de_toda_la_liga, team_game)     # sin cuarto argumento = solo Gold
payload = json.dumps(SE.league_reference(table, params).to_dict())       # ValueError si la tabla trae menos de 16 equipos

# B. En cada análisis: las filas de los dos equipos (lo que ya se lee hoy) más la referencia guardada. `skater_bridge._game`
league = SE.LeagueReference.from_dict(json.loads(payload)) if payload else None   # None: modelo de reserva, y lo dice
table = SF.skater_table(cfg, pg, tg)            # pg = remote.read_player_games(cfg, [h, a]); tg = team_game de TODOS los equipos
engine = SE.SkaterEngine(table, params, league=league)
game = SE.game_projections(engine, tg, h, a)    # {player_id: {"sog": Projection, "points": ..., "assists": ..., ...}}

x = game[player_id]["sog"]
x.mean                   # proyección (None si no hay datos)
x.prob_over(2.5)         # probabilidad de más de 2,5; None si no se puede publicar
x.prob_interval(2.5)     # (baja, alta): lo que hoy es `ci90`; None si no se puede publicar
x.games_used             # partidos usados: el `n` que se muestra
x.model, x.why           # nombre del modelo y porqué: se muestran
x.publishable            # regla de los 15 partidos (jugador y los dos equipos)
x.display                # el mercado está en la lista de los que se muestran
```

`game_projections` da exactamente los patinadores que lista hoy `sports.dossier.players()` (medido: 13.868 en 333
partidos, ninguno de más ni de menos; los porteros no entran). Cada uno sale con el entorno de SU equipo; el entorno
lleva también la regla de los 15 partidos de cada equipo, que se pierde si se llama a `engine.project()` sin él.

### 6.3 Qué cambió en los archivos que ya existían

| Archivo | Cambio | De quién |
|---|---|---|
| `config/sports/nhl.toml`, líneas 111-117 | 7 líneas en `[dossier]`: un comentario y las claves `player_bridge`, `player_extras`, `player_table` y `player_notes` | esta rama |
| `sports/dossier.py` (+29 −16, sobre `main` ffba6a1) | `build_dossier(..., player_extras=None)`; tres llamadas al puente (líneas 583-587: `apply`, `apply_players`, `notes`); en `selections`, el «Cálculo» de cada fila de jugador lo da `player_bridge.calculation` (líneas 524-525 y 549); `player_id` en cada línea; columna «Modelo usado» en las dos tablas de jugadores; cabecera, fila de fuentes, avisos y párrafo del método que entrega el puente | puente común (autor de NBA) |
| `sports/service.py`, líneas 344 y 353 | pide `player_bridge.load_extras(cfg)` y lo pasa a `build_dossier` | puente común |
| `sports/service.py`, líneas 357-366 | guarda las líneas de jugador en su registro (`player_log.log_safe`) y devuelve `saved_player_predictions` | esta rama, commit aparte |
| `sports/remote.py`, 22 líneas al final | `read_all_player_games`: filas de jugadores de toda la liga, para calcular la referencia | esta rama |
| `tools/daily_update.py`, 6 líneas (103-108) | después de actualizar NHL, refresca la referencia | esta rama |
| `tools/merge_history.py`, 1 línea (35) | clave para copiar el registro de jugadores sin juntar a dos jugadores de la misma línea | esta rama, commit del registro |

Ningún otro archivo que ya existía cambió: ni `sports/prediction_log.py`, ni `core/`, ni `ui/`.

No hubo que cambiar `sports/remote.py: read_player_games`, y no conviene ampliar `pg` con filas de otros equipos:
`match_names` arma con TODOS los equipos que vengan en `pg` la lista de jugadores contra la que resuelve los nombres
de la casa.

### 6.4 El puente de NHL (`sports/hockey/skater_bridge.py`)

- **`with_engine(cfg, props, pg, tg, view, extras)`** (`player_bridge`). Recibe las líneas que arma `player_props`
  (línea de la casa más cercana a la proyección de hoy, cuota, aciertos contra la línea). No añade ni quita filas y no
  toca línea, cuota ni aciertos. Por fila:
  - mercado validado, jugador que el motor proyecta y fila que hoy lleva probabilidad: `model` =
    `x.prob_over(línea)`, `ci90` = `x.prob_interval(línea)`, `proj` = `x.mean`, `n` = `x.games_used`,
    `model_name` = `x.model`, `why` = `x.why` más lo que toque de la referencia y del cambio de equipo;
  - fila que hoy NO lleva probabilidad: sigue sin ella; cambia la proyección, y el porqué dice que el dossier cuenta
    solo los partidos desde su vuelta o su cambio de rol;
  - mercado sin validar, jugador que el motor no proyecta, o fila que hoy lleva probabilidad y a la que el motor no
    puede dársela (su propia regla de los 15 partidos): se queda entera como hoy, a nombre de `nhl-simple-v4`, y dice
    el motivo. Así nadie pierde la probabilidad que ya tenía y nadie gana una. («Anotará» es un mercado sin validar,
    pero además está oculto en `nhl.toml` y no llega al archivo.)
- **`players_table(cfg, plist, props, pg, tg, view, extras)`** (`player_table`). En tiros a puerta, puntos y
  asistencias la proyección pasa a ser la del motor; donde hay línea, la tabla copia la proyección y el modelo de esa
  línea. Goles y los jugadores que el motor no proyecta (porteros) se quedan con el modelo simple. Cada estadística y
  cada jugador salen con `model_name` y `why`. Promedios, minutos esperados, muestras y marcas no cambian.
- **`notes(cfg, plist, props, extras, now)`** (`player_notes`). La fila «Referencia de la liga (motor de
  patinadores)» de «De dónde sale cada dato», con el día del último partido que incluye y cuántos días tiene; el
  aviso de la sección 3 si tiene más de 7 días o si falta; y el párrafo de la sección de jugadores que dice de qué
  modelo sale cada columna.
- **`load_extras(cfg)`** (`player_extras`). Lee la referencia guardada y calcula sus días. Nunca lanza: si no hay o
  la base falla devuelve el motivo, y de un fallo solo cuenta el tipo de error (su texto puede traer la conexión).

Asistencias no tiene fila con probabilidad: la casa no ha ofrecido ese mercado en nada de lo guardado, el puente no
puede añadir filas y no se inventó ninguna etiqueta de Kambi. Sale solo su proyección en la tabla de jugadores.

El motor se arma dos veces por dossier (líneas y tabla), unos 0,13 s cada vez. No se guarda entre las dos llamadas
para no tener estado compartido; si algún día pesa, es el sitio donde ahorrar.

### 6.5 La referencia de la liga: dónde se guarda y cuándo se refresca

- **Qué es**: `SE.LeagueReference`: por posición, la media y la covarianza de las tasas entre jugadores, la tasa por
  minuto de cada estadística y la varianza de los minutos; más de dónde salió (`model`, `vector`, `as_of`, `teams`,
  `games`, `rows`, `last_game`). `to_dict()` da datos planos para `json.dumps`; `from_dict()` los devuelve sin perder
  un decimal. 3,6 kB.
- **Dónde está**: `sports/hockey/league_store.py`, tabla `sport_league_reference` de la base del registro (la externa
  si la hay; si no, la local), con el patrón de `sports/update_log.py`. Columnas con tipo declarado: `sport`
  VARCHAR(16), `model` VARCHAR(64), `saved_at` VARCHAR(32), `last_game` VARCHAR(32), `games`, `teams` y `player_rows`
  INTEGER, `payload` TEXT (el JSON) y `moved` TEXT (quién jugó con más de un equipo y cuántos partidos con cada
  uno). Una fila por deporte y modelo: al guardar se sustituye la anterior.
- **Refresco diario**: `tools/daily_update.py`, después de actualizar NHL, llama a `league_store.daily(cfg)`. Solo
  recalcula si hay un partido contado más nuevo que el último de la referencia guardada. Entonces lee de la base las
  filas de jugadores de toda la liga UNA vez (`remote.read_all_player_games`, hoy 1,9 MB con las 15 columnas que hacen
  falta; unos 3 kB por partido guardado), calcula (0,1 s) y guarda. Si falla, la referencia anterior se sigue usando,
  el trabajo lo dice con el tipo de error (nunca la dirección de la base) y termina con código 1.
- **A mano, desde el PC** (primera vez, o después de un backfill, que puede añadir partidos antiguos):
  `python -m tools.nhl_league_reference` recalcula y guarda; con `--dry-run` calcula y enseña qué guardaría sin
  escribir; con `--show` enseña lo guardado sin calcular. No baja nada de la API, no cambia ninguna otra tabla y
  nunca imprime la dirección de la base.
- **Nunca dentro de un análisis**: ni `run_ingest` ni `export_dossier` la calculan (hay una prueba que lo vigila).
- **Antigüedad**: días enteros desde el último partido que incluye. Cambio de la probabilidad de la línea principal
  con la referencia vieja: 7 días, 0,16 a 0,21 puntos de media y 1,7 como máximo; 14 días, 0,29 a 0,36 de media y 3,3
  como máximo (tabla completa en el informe). Sin referencia, de 2,7 a 3,6 puntos de media: por eso no se descarta
  por antigua.
- **Protecciones que ya trae el motor**: `league_reference` se niega a calcular con menos de 16 equipos en la tabla
  (`[joint] min_teams`); el motor no usa una referencia de otro modelo o medida con otras estadísticas, y lo dice.
- **Pruebas hacia atrás**: nunca con la referencia guardada (lleva partidos posteriores). Para un partido pasado:
  `SE.league_reference(tabla, params, as_of=<inicio del primer partido de ese día>)`.

### 6.6 El registro de las líneas de jugador (`sports/player_log.py`, común a NBA y NHL)

- **Tabla propia**: `player_prediction_log` en local y `<deporte>_player_prediction_log` en la base externa, con los
  tipos declarados. Una fila por línea de jugador con probabilidad en cada exportación: jugador, familia, lado,
  línea, probabilidad, intervalo, proyección, muestra, cuota, probabilidad de la casa, `model_name` (el modelo que
  hizo ESA fila) y `model_version` (la versión del deporte en ese momento).
- **Por qué no en el registro de siempre**: ese registro no tiene columna de jugador. `tools/merge_history.py` (las
  copias de seguridad y la unión de bases prevista para enero) junta las filas que comparten partido, familia, lado
  y línea: en el dossier rehecho de Philadelphia–Detroit, 23 patinadores comparten «puntos, más de 0,5» y se
  quedaría uno. Cambiar esa clave exige una columna nueva en la tabla real del usuario. Con tabla propia, el registro de siempre, sus
  lectores, su clave y la cuenta de 200 partidos por versión no cambian en nada, y hay una prueba que lo compara con
  y sin filas de jugador de dos modelos en el mismo partido.
- **Qué exportación cuenta**: por partido, la última anterior al inicio (la última con cuotas si alguna las tuvo).
  Las marcadas como excluidas (datos desactualizados, muestra incompleta) se guardan y no cuentan.
- **Resultado**: se calcula al leer, con Gold guardado y las reglas del dossier (`fill_omitted_zeros` y
  `player_variance.combined`); la estadística de cada familia sale de `[dossier] prop_stats` de cada deporte. Sin
  fila del jugador, sin minutos, dato vacío o valor igual a la línea: sin resultado.
- **Lo que NO hace todavía**: no alimenta el peso por familia (`core/mixing.py`) ni la cuenta de familias de la regla
  de valor. `player_log.evidence_rows` existe y está probada, pero `sports/service.py` no la usa: leer en cada
  exportación el registro entero y las filas de jugadores de los equipos registrados gasta transferencia de la base
  para un peso que hoy no puede dar ninguna etiqueta. Conectarla es una línea.
- **Nunca frena un dossier**: si la tabla no se puede escribir, la exportación sigue y solo se anota el tipo de error.
- **Vale para los dos deportes desde el primer día**: `export_dossier` es común, así que las exportaciones de NBA
  también guardan sus líneas de jugador, con el nombre que traiga cada fila o el del modelo simple de NBA.
- **Solo líneas de jugador del partido entero**: la tabla no tiene columna de periodo. Una fila de equipo de una
  mitad o un cuarto va al registro de siempre (`sports/prediction_log.py`, sin tocar), que ya guarda el periodo
  (`scope`) pero lleva una sola versión por exportación y solo sabe liquidar el partido entero y los 60 minutos.

### 6.7 Reglas que los módulos ya cumplen solos

- **Pretemporada y temporadas anteriores**: `skater_table` y `default_context` las dejan fuera (`SE.counted_games`:
  `in_model` = 1 y la temporada más reciente, la regla de `sports.dossier._team_rows`). Se les pasa Gold tal cual.
  La regla de los 15 partidos cuenta solo esos partidos.
- **Solo Gold**: `SF.skater_table(cfg, pg, tg)` sin el cuarto argumento, tanto al calcular la referencia como al
  proyectar. El vector es el de la caja (6 estadísticas más los minutos) y el modelo se llama `conjunto-caja`.
- **Ceros que la API calla**: `skater_table` usa `sports.dossier.fill_omitted_zeros`, igual que el dossier.
- **Menos de 15 partidos** (jugador o cualquiera de los dos equipos): hay media, `x.publishable` es falso y
  `prob_over` y `prob_interval` devuelven `None`.
- **Lo que falta es nulo**: sin filas del jugador, `x.mean` es `None` y el modelo se llama `sin-datos`.

### 6.8 Nombre del modelo y textos que verá el usuario

En cada línea y en cada jugador, la columna «Modelo usado» lleva `x.model`, o `nhl-simple-v4` si la fila se quedó con
el modelo simple. El porqué completo va en el JSON (`why`).

| `x.model` | Cuándo | `x.why` (texto exacto, con sus números) |
|---|---|---|
| `nhl-patinadores-v1/conjunto-caja` | lo normal en la app | `tasas acercadas a su posición en conjunto (sin jugada a jugada: 6 estadísticas de la caja), últimos 31 partidos; referencia de la liga guardada, con partidos hasta el 2026-12-20` |
| `nhl-patinadores-v1/simple` | no llegó la referencia | `modelo simple porque falta la referencia de la liga y la tabla solo trae 2 equipos (la media de cada posición sale solo de ellos): cada estadística se acerca sola a la media de su posición, últimos 31 partidos` |
| `nhl-patinadores-v1/simple` | la referencia es de otro modelo | `modelo simple porque la referencia de la liga guardada es de otro modelo (…) y la tabla solo trae 2 equipos (…): cada estadística se acerca sola…` |
| `nhl-patinadores-v1/simple` | la referencia se midió con el jugada a jugada y la tabla no lo trae | `modelo simple porque en la tabla faltan estadísticas con las que se midió la referencia de la liga: cada estadística se acerca sola…` |
| `nhl-patinadores-v1/simple` | principio de temporada: menos de 30 jugadores con 100 minutos en la posición | `pocos jugadores de su posición para medir la relación entre estadísticas: cada estadística se acerca sola…` |
| `nhl-patinadores-v1/sin-datos` | el jugador no tiene filas, o ninguna con esa estadística | `sin partidos anteriores: sin proyección` / `sin datos de esta estadística: sin proyección` |

Al final del porqué se añade, cuando toca: `; entorno del partido x1.09` (puntos y asistencias: goles que recibe el
rival), `; menos de 15 partidos: sin probabilidad` o `; un equipo con menos de 15 partidos: sin probabilidad`. Con un
solo partido dice `su único partido`. `nhl-patinadores-v1/conjunto-jugadas` solo sale si a `skater_table` se le dan
los conteos del jugada a jugada (el PC con Silver): no es la variante de la nube.

Lo que añade el puente de NHL:

- `; la referencia de la liga tiene 9 días` (más de 7);
- `; cambió de equipo: sus 22 partidos con el anterior no cuentan, solo los de su equipo de ahora`;
- `; sin probabilidad: el dossier cuenta solo los partidos desde su vuelta o su cambio de rol y hay 8 con el dato
  (mínimo 15)`;
- en las filas que se quedan con el modelo simple, el texto del puente común: `Se usó el modelo simple
  (nhl-simple-v4): <motivo>.` Motivos de NHL: `el motor de patinadores todavía no tiene validado este mercado`; `el
  motor de patinadores no tiene partidos de este jugador (no es jugador de campo o no jugó los últimos partidos de
  su equipo)`; `el motor de patinadores solo tiene 9 partidos completos de este jugador (mínimo 15)`; `uno de los dos
  equipos tiene menos de 15 partidos y el motor no da probabilidad`.

Cabecera del archivo: «Versión del modelo: nhl-simple-v4; jugadores: nhl-patinadores-v1/conjunto-caja.» El JSON
lleva en `meta.player_models` cuántas filas hizo cada modelo.

### 6.9 Límites que se conocen

- **Jugadores que cambiaron de equipo** (20 de 833 esta temporada). Con las filas por equipo, sus partidos con el
  equipo anterior no se cargan: tienen menos partidos y muchos se quedan sin probabilidad hasta jugar 15 con el
  nuevo, igual que hoy. En los 18 días de prueba: 12 jugadores, 57 de 3.924 líneas principales de tiros a puerta
  (1,5 %). La fila lo dice. Quién cambió de equipo se sabe por la lista guardada con la referencia: un traspaso
  posterior al último refresco no se avisa (ese jugador tiene entonces menos de 15 partidos y no lleva probabilidad).
- **Qué candidatas se enseñan puede cambiar, también las de mercados del partido.** `core/selection.py:
  limit_candidates` ordena juntas las CANDIDATA de jugadores y de equipo (3 por tramo de cuota, 2 por mercado). Al
  cambiar las probabilidades de los jugadores cambia ese orden. Medido en dos partidos guardados (informe).
- **El intervalo del 90 %** (`prob_interval`) es la probabilidad con la media en cada extremo de su intervalo
  aproximado. Su cobertura no se midió; con el motor sale la mitad de ancho que el de hoy.
- **La muestra que se enseña (n)** pasa de 15 como mucho a los partidos que usa el motor (hasta 40). El control
  «probabilidad extrema con poca muestra» (`core/quality.py`, menos de 30 partidos y fuera de 5–95 %) deja entonces
  de sacar esas filas cuando n llega a 30. En los partidos guardados no hubo ninguna fuera de 5–95 %.
- **Sin referencia** el modelo de reserva rinde como el de hoy o un poco mejor (validación: tiros a puerta −0,0014
  [−0,0030; +0,0001], puntos −0,0024 [−0,0042; −0,0005] contra hoy), pero sin la mejora del conjunto.
- **La variante de la nube y la del PC no dan el mismo número** aunque puntúen casi igual: en tiros a puerta su
  probabilidad difiere 2,6 puntos de media. Todo lo que se muestra sale de la misma variante (solo Gold).
- **Calibración de la variante de solo Gold**: medida en validación (cuadra). En la prueba se midió su error, no su
  calibración.
- **Principio de temporada**: no se midió (hay una sola temporada guardada). Nadie tendrá probabilidad hasta los 15
  partidos; la referencia de los primeros días saldrá casi vacía (modelo simple, y lo dice), y hasta que hayan jugado
  16 equipos el refresco diario dirá «no guardada» y el trabajo terminará con código 1.
- **Parones de la liga**: la antigüedad cuenta días desde el último partido de la referencia. En un parón de más de 7
  días el dossier dirá que tiene N días aunque no exista nada más nuevo; el aviso pide compararla con «Datos hasta».
- **No se ha visto un día de partido**: la casa solo ofrece mercados de jugador de NHL cerca del partido. Lo probado
  son dossiers rehechos con las cuotas guardadas de 2 partidos y pruebas con una liga inventada.

### 6.10 Decisiones que faltan

- A quién se le publica probabilidad si algún día se quiere ampliar: hoy, solo a quien ya la llevaba (decisión del
  coordinador). El motor se la daría a cerca de un 18 % más de jugadores-partido, donde la mejora no está demostrada.
- Si las CANDIDATA de jugadores deben competir por los mismos sitios que las del partido (regla común que ya
  existía; aquí solo se midió su efecto).
- Alimentar el peso por familia con el registro de jugadores (una línea; ver 6.6).
- La etiqueta de Kambi para asistencias, cuando se vea una respuesta real.
- La nota `player_disabled_note = "props sin calibración medida"` de `nhl.toml`: con este motor la calibración de
  tiros a puerta y puntos sí está medida. En NHL lo que apaga CON VALOR es `value_enabled = false`, para todo el
  deporte. Qué columna pueden ocupar esas líneas es decisión del usuario; aquí no hay nada medido contra la casa.

## 7. Archivos

Del motor (rondas 1 y 2; todos nuevos):

- `sports/hockey/skater_features.py` — tabla de patinadores (caja + jugada a jugada); deja fuera la pretemporada.
  Pruebas: `tests/test_nhl_skater_features.py` (7).
- `sports/hockey/skater_engine.py` — motor (`SkaterEngine`), entorno (`GameContext`, `default_context`,
  `counted_games`), referencia de la liga (`LeagueReference`, `league_reference`), un partido entero
  (`game_projections`). Pruebas: `tests/test_nhl_skater_engine.py` (36).
- `config/sports/nhl_players.toml` — parámetros, cada uno con cómo se midió; `[markets]` con lo que se muestra.
- `tools/nhl_skater_check.py` — repite la medición; `--staleness` mide cuánto envejece la referencia.
  Pruebas: `tests/test_nhl_skater_check.py` (13).

De la conexión (ronda 3; nuevos):

- `sports/hockey/skater_bridge.py` — lo que NHL declara al puente común (6.4). Pruebas:
  `tests/test_nhl_skater_bridge.py` (27) y, con el dossier entero, `tests/test_nhl_skater_dossier.py` (19).
- `sports/hockey/league_store.py` y `tools/nhl_league_reference.py` — la referencia guardada, su refresco y el comando
  del PC (6.5). Pruebas: `tests/test_nhl_league_store.py` (17).
- `sports/player_log.py` — registro de las líneas de jugador, común a NBA y NHL (6.6). Pruebas:
  `tests/test_player_log.py` (28).
- `tests/nhl_gold_league.py` — liga inventada con la forma de Gold para las pruebas (16 equipos; un jugador que
  vuelve, uno con cambio de rol, uno traspasado).
- `sports/player_bridge.py` y `tests/test_player_bridge.py` (72) — el puente común, del autor del motor de NBA.
  Desde la fase 1 de la sección 10 da también el «Cálculo» de cada selección de jugador (`calculation`): lee de las
  filas del motor `calc_name` y `calc_why`, que `with_engine` deja con una frase por modelo.

Archivos que ya existían y cambiaron: la tabla de 6.3.
