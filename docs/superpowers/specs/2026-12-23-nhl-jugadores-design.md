# NHL, mercados de patinadores: motor de jugadores — diseño

Fecha: 2026-12-23. Rama `nhl-jugadores`. Nada de esto está conectado a la app ni publicado: primero se miran los números
(`docs/superpowers/reports/2026-12-23-nhl-jugadores-medicion.md`). Segunda versión del mismo día, tras una revisión
independiente: cambian el párrafo final de la sección 4 y las secciones 6 y 7.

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

## 6. Receta para conectarlo (no hecho aquí: toca archivos que ya existen)

Los números de línea son los del commit `4f3b2e6`, base de esta rama; en `main` pueden haberse movido: buscar por el
nombre de la función.

### 6.1 Lo que ya decidió el coordinador (2026-12-23)

- Se muestran **tiros a puerta, puntos y asistencias**. «Anotará» sigue oculto. Bloqueos y golpes se calculan pero
  no se muestran. Está escrito en `config/sports/nhl_players.toml`, `[markets]`: `display` y `held_back`; cada
  `Projection` trae `display` (verdadero o falso).
- Un solo modelo conjunto para los tres mercados que se muestran.
- En la nube, **solo Gold**: sin columnas del jugada a jugada.

### 6.2 Las llamadas

Ejecutadas tal cual con los datos reales sobre el último partido guardado (48 jugadores en el dossier de hoy, 43
patinadores, los 43 con proyección del motor).

```python
import json
from sports.hockey import skater_engine as SE, skater_features as SF

params = SE.load_params()                                        # config/sports/nhl_players.toml

# A. Una vez cada cierto tiempo, con la liga entera: la referencia de la liga (un JSON de 3,6 kB)
table = SF.skater_table(cfg, player_game_de_toda_la_liga, team_game)     # sin cuarto argumento = solo Gold
payload = json.dumps(SE.league_reference(table, params).to_dict())       # ValueError si la tabla trae menos de 16 equipos

# B. En cada análisis: las filas de los dos equipos (lo que ya se lee hoy) más la referencia guardada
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

### 6.3 Qué cambia en cada archivo que ya existe

1. **`sports/service.py: export_dossier`** (línea 324, donde lee `pg`): leer también la referencia guardada, solo si
   `cfg.key == "nhl"`, y pasarla a `build_dossier` (línea 348) en un argumento nuevo, por ejemplo `league=`. No hay
   que leer más filas de jugadores: `tg` ya trae todos los equipos (línea 320) y `pg` los dos del partido.
2. **`sports/dossier.py: build_dossier`** (línea 531; `plist` se arma en 551-552 y `props` en 554): después de `plist`,
   y solo en NHL, calcular `game` con el bloque B y dárselo a `player_props`. Si `from_dict` lanza `ValueError`
   (formato desconocido), seguir con `league=None`.
3. **`sports/dossier.py: player_props`** (línea 306). Para una familia cuya única estadística (`d["prop_stats"][fam]`)
   está en `params.display` y un jugador que está en `game`, con `x = game[player_id][estadística]`:
   - `proj = x.mean` ANTES de elegir la línea (línea 340: se elige la línea más cercana a `proj`);
   - `n = x.games_used` (no el `n` de hoy, que cuenta como mucho 15: `core/quality.py` oculta la fila si `sample` es
     menor de 15 y descarta probabilidades fuera de 5–95 % con menos de 30);
   - `prob = x.prob_over(line)` y `ci = x.prob_interval(line)` en lugar de las líneas 355-358. Usan la dispersión del
     mercado (binomial negativa en tiros a puerta de delanteros), no Poisson a secas. El intervalo siempre contiene la
     probabilidad, como exige `core/quality.py: row_problem`;
   - `discarded` (línea 344): el motivo de línea incoherente sigue igual; si `x.publishable` es falso, el motivo de
     muestra de hoy (`SAMPLE_REASON`), y `x.why` dice si faltan partidos al jugador o a un equipo. Ojo: la regla de
     hoy es más estricta (15 partidos válidos DESDE un cambio de rol o una vuelta tras 3 partidos del equipo sin
     jugar; el motor cuenta todos los de la temporada). Si solo se mira `x.publishable`, pasan a llevar probabilidad
     cerca del 18 % de los jugadores-partido (días de prueba; tres de cada cuatro, porque volvían de una ausencia), y
     en ellos la mejora no está demostrada (informe). Para publicar a los mismos que hoy: descartar también cuando el
     `n` de `players()` es menor de 15. Decisión pendiente (6.8);
   - dos claves nuevas en la fila: `model_name = x.model` y `why = x.why`. Van solas al JSON del dossier (línea 589).
   Lo demás de la fila (aciertos contra la línea, `p_simple`, cuota, mercado sin margen) no cambia. Para los porteros
   y para las familias que no están en `display` no cambia nada.
4. **`sports/dossier.py: _markdown`** (tabla «Líneas de jugador de hoy», línea 971): añadir el nombre del modelo y,
   cuando no sea el caso normal, el porqué. La tabla de jugadores de la sección 9 (línea 949) imprime la proyección y
   los minutos de `players()`: para que no haya dos proyecciones distintas del mismo jugador hay que poner ahí
   `x.mean` y `x.expected_minutes`, y cambiar el párrafo que explica el método (hoy describe el de `players()`).
   Lo mismo en la lista `players` del JSON (línea 586), que es lo que lee la IA.
5. **`config/sports/nhl.toml`**: asistencias no tiene familia. Hace falta su etiqueta de Kambi en `[kambi_markets]`
   (líneas 54-56; no se conoce: hay que verla en una respuesta real un día de partido) y sus entradas en `prop_stats`
   y `prop_labels` (líneas 108-109). `hidden_props = ["player_goal"]` se queda. `min_games_publish` (línea 97) y
   `[window] min_games` de `nhl_players.toml` son la misma regla de los 15 en dos archivos: tienen que valer lo mismo.
   `model_version = "nhl-simple-v4"` (línea 84) NO se toca: es la versión de los mercados de equipo, que son los
   únicos que se guardan en el registro de predicciones (`sports/service.py:354` pasa solo `markets`).

No hay que cambiar `sports/remote.py: read_player_games`, y no conviene ampliar `pg` con filas de otros equipos:
`match_names` (línea 286) arma con TODOS los equipos que vengan en `pg` la lista de jugadores contra la que resuelve
los nombres de la casa.

### 6.4 La referencia de la liga: dónde se guarda y cuándo se refresca

- **Qué es**: `SE.LeagueReference`: por posición, la media y la covarianza de las tasas entre jugadores, la tasa por
  minuto de cada estadística y la varianza de los minutos; más de dónde salió (`model`, `vector`, `as_of`, `teams`,
  `games`, `rows`, `last_game`). `to_dict()` da datos planos para `json.dumps`; `from_dict()` los devuelve sin perder
  un decimal. 3,6 kB.
- **Dónde guardarla**: una tabla pequeña en la base del registro, con el patrón de `sports/update_log.py` (su `_DDL`
  con `CREATE TABLE IF NOT EXISTS`, su `_engine()`, una función que guarda y otra que lee). Por ejemplo
  `league_reference(sport, model, vector, last_game, games, teams, stored_at, payload TEXT)`, una fila por
  (`sport`, `model`, `vector`): al guardar se borra la anterior. Mejor no leerla con `remote._read_remote`: arma su
  firma de caché con `MAX(game_id)` (línea 250) y esta tabla no tiene `game_id`.
- **Dónde refrescarla**: donde corren la app en la nube y el trabajo diario, el Gold entero solo está en la base
  externa. El trabajo diario de GitHub Actions (`tools/daily_update.py`, línea 87, después de
  `freshness.update_recent`) corre en una máquina que solo tiene los partidos recién bajados. Así que refrescar ahí
  es leer de la base las filas de jugadores de toda la liga UNA vez, calcular (0,1 s) y guardar. Esa lectura pesa hoy
  1,9 MB con las 15 columnas que hacen falta
  (`game_id, start_utc, team_id, player_id, position, is_goalie, toi_s, sog, goals, assists, points, blocks, hits,
  takeaways, in_model`; con ellas sale la misma referencia que con todas) y crecerá con la temporada (unos 3 kB por
  partido). Tienen que venir TODAS las filas de cada equipo en cada partido, porteros incluidos: los ceros que la
  API calla se deducen comparando la suma de los jugadores con el total del equipo. No hacerlo dentro de
  `run_ingest`, que también corre en cada análisis de la app.
- **Cada cuánto** (lo elige el coordinador). Cambio de la probabilidad de la línea principal con la referencia vieja:
  7 días, 0,16 a 0,21 puntos de media y 1,7 como máximo; 14 días, 0,29 a 0,36 de media y 3,3 como máximo (tabla
  completa en el informe). Una referencia vieja es mucho mejor que ninguna (sin ella, de 2,7 a 3,6 puntos de media):
  no hay que descartarla por antigua, sí mostrar su fecha (ya va en `x.why`).
- **Protecciones que ya trae el motor**: `league_reference` se niega a calcular con menos de 16 equipos en la tabla
  (`[joint] min_teams`); el motor no usa una referencia de otro modelo o medida con otras estadísticas, y lo dice.
- **Alternativa sin leer de la base**: calcularla en el PC después de `tools/sport_backfill.py` (que deja el Gold
  local entero) y subir solo el JSON. No lee nada de la nube, pero depende de que alguien lo lance.
- **Pruebas hacia atrás dentro de la app**: nunca con la referencia guardada (lleva partidos posteriores). Para un
  partido pasado: `SE.league_reference(tabla, params, as_of=<inicio del primer partido de ese día>)`.

### 6.5 Reglas que los módulos ya cumplen solos

- **Pretemporada y temporadas anteriores**: `skater_table` y `default_context` las dejan fuera (`SE.counted_games`:
  `in_model` = 1 y la temporada más reciente, la regla de `sports.dossier._team_rows`). Se les pasa Gold tal cual.
  La regla de los 15 partidos cuenta solo esos partidos.
- **Solo Gold**: `SF.skater_table(cfg, pg, tg)` sin el cuarto argumento, tanto al calcular la referencia como al
  proyectar. El vector es el de la caja (6 estadísticas más los minutos) y el modelo se llama `conjunto-caja`.
- **Ceros que la API calla**: `skater_table` usa `sports.dossier.fill_omitted_zeros`, igual que el dossier.
- **Menos de 15 partidos** (jugador o cualquiera de los dos equipos): hay media, `x.publishable` es falso y
  `prob_over` y `prob_interval` devuelven `None`.
- **Lo que falta es nulo**: sin filas del jugador, `x.mean` es `None` y el modelo se llama `sin-datos`.

### 6.6 Nombre del modelo y textos que verá el usuario

Nombre a mostrar en cada línea de jugador: `x.model`.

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

### 6.7 Lo que conviene saber antes de conectarlo

- **Jugadores que cambiaron de equipo** (20 de 833 esta temporada). Con las filas por equipo, sus partidos con el
  equipo anterior no se cargan: tienen menos partidos y muchos se quedan sin probabilidad hasta jugar 15 con el
  nuevo, igual que hoy. En los 18 días de prueba: 12 jugadores, 57 de 3.924 líneas principales de tiros a puerta
  (1,5 %). Leer las filas por jugador no lo arregla (los ceros callados solo se deducen con las filas de todo su
  equipo en ese partido). Arreglarlo del todo sería leer, solo para el motor, las filas completas de sus equipos
  anteriores: no se hizo.
- **Sin referencia** el modelo de reserva rinde como el de hoy o un poco mejor (validación: tiros a puerta −0,0014
  [−0,0030; +0,0001], puntos −0,0024 [−0,0042; −0,0005] contra hoy), pero sin la mejora del conjunto.
- **La variante de la nube y la del PC no dan el mismo número** aunque puntúen casi igual: en tiros a puerta su
  probabilidad difiere 2,6 puntos de media. Lo que se muestre tiene que salir siempre de la misma variante (solo Gold).
- **Calibración de la variante de solo Gold**: medida en validación (cuadra). En la prueba se midió su error, no su
  calibración.
- **Principio de temporada**: no se midió (hay una sola temporada guardada). Nadie tendrá probabilidad hasta los 15
  partidos, y la referencia de los primeros días saldrá casi vacía (modelo simple, y lo dice).
- **Las líneas de jugador no se guardan en el registro de predicciones**: si se quiere seguir su acierto en vivo hay
  que guardarlas, con `x.model`. Mientras tanto la herramienta puede repetir la medición con los partidos nuevos.
- **Pruebas que debería traer la conexión**: el dossier NHL con referencia usa los números del motor en tiros a
  puerta y puntos; sin referencia sale el texto del modelo de reserva; bloqueos, golpes y «anotará» no aparecen; el
  dossier de NBA no cambia; ninguna fila cae en `core/quality.py: row_problem`.

### 6.8 Decisiones que faltan

- Cada cuántos días se refresca la referencia, y si en el trabajo diario o en el PC (6.4).
- A quién se le publica probabilidad: solo a quien hoy la lleva (15 partidos válidos desde un cambio de rol o una
  vuelta) o a todo el que el motor da por publicable (15 partidos en la temporada). Lo primero es donde la mejora
  está medida; lo segundo añade cerca de un 18 % de jugadores-partido donde no está demostrada (6.3, punto 3).
- Columna «Goles» de la tabla de jugadores del dossier: si la proyección sale del motor (así puntos = goles +
  asistencias en la tabla, y el mercado «anotará» sigue oculto) o se queda la de hoy (y entonces no cuadran).
- La etiqueta de Kambi para asistencias, cuando se vea una respuesta real.
- La nota `player_disabled_note = "props sin calibración medida"` de `nhl.toml`: con este motor la calibración de
  tiros a puerta y puntos sí está medida. Qué columna pueden ocupar esas líneas es decisión del usuario; aquí no hay
  nada medido contra la casa.

## 7. Archivos (todos nuevos; ningún archivo que ya existía cambió)

- `sports/hockey/skater_features.py` — tabla de patinadores (caja + jugada a jugada); deja fuera la pretemporada.
  Pruebas: `tests/test_nhl_skater_features.py` (7).
- `sports/hockey/skater_engine.py` — motor (`SkaterEngine`), entorno (`GameContext`, `default_context`,
  `counted_games`), referencia de la liga (`LeagueReference`, `league_reference`), un partido entero
  (`game_projections`). Pruebas: `tests/test_nhl_skater_engine.py` (36).
- `config/sports/nhl_players.toml` — parámetros, cada uno con cómo se midió; `[markets]` con lo que se muestra.
- `tools/nhl_skater_check.py` — repite la medición; `--staleness` mide cuánto envejece la referencia.
  Pruebas: `tests/test_nhl_skater_check.py` (13).
