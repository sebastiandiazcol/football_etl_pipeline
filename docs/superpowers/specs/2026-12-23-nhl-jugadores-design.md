# NHL, mercados de patinadores: motor de jugadores — diseño

Fecha: 2026-12-23. Rama `nhl-jugadores`. Nada de esto está conectado a la app ni publicado: primero se miran los números
(`docs/superpowers/reports/2026-12-23-nhl-jugadores-medicion.md`).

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
   menos de 30 jugadores con 100 minutos en la posición, la contracción simple. Menos de 15 partidos del jugador o de
   un equipo: media sí, probabilidad no.

Por qué uno solo para todos los mercados y no el mejor de cada mercado: menos decisiones tomadas mirando la validación
y un solo mecanismo que probar y explicar. Cuesta como mucho 0,0007 de log loss en algún mercado.

Comprobado después en los 137 partidos de prueba (informe): mejora al modelo de hoy en los seis mercados con el
intervalo fuera del cero. Dos matices que salieron ahí: el vector de la caja sola logra casi lo mismo que con el
jugada a jugada (que solo añade algo en puntos y asistencias), y en tiros a puerta y bloqueos la ventaja del conjunto
sobre la contracción simple roza el cero.

## 5. La costura con el motor de equipos

`GameContext` (en `sports/hockey/skater_engine.py`) lleva, para un equipo: lo habitual y lo esperado hoy en tiros a
puerta, intentos, goles, bloqueos, golpes y superioridades; partidos disponibles de cada equipo; descanso y bajas.
`default_context()` lo llena con Gold. El motor de equipos solo tiene que devolver otro `GameContext` con sus valores
esperados. Cuánto podría aportar, medido con el total REAL del equipo en lugar del esperado (un techo, no un modelo):
tiros a puerta −0,021, bloqueos −0,031, puntos −0,062 de log loss.

## 6. Para conectarlo después (no hecho aquí: son archivos que ya existen)

Uso del motor para un partido (todo con filas anteriores al partido):

```python
from sports.hockey import skater_engine as SE, skater_features as SF

params = SE.load_params()
table = SF.skater_table(cfg, player_game, team_game, SF.pbp_counts(pbp, player_game, team_game, goals))  # o sin conteos
engine = SE.SkaterEngine(table, params)
context = SE.default_context(team_game, team_id, rival_id, is_home, params)     # o el del motor de equipos
for player_id in engine.roster(team_id):
    p = engine.project(player_id, context)["sog"]
    p.mean, p.prob_over(2.5), p.count_interval(), p.games_used, p.model, p.why
```

- `sports/hockey/gold.py`: guardar en `player_game` las cuatro columnas del jugada a jugada (`pbp_counts`). La app en
  la nube solo lee Gold; sin ellas usa el vector de la caja, que en la prueba rindió casi igual. Es opcional.
- `sports/remote.py` / `sports/service.py`: el motor necesita las filas de TODOS los patinadores (para medir las
  posiciones), no solo las de los dos equipos.
- `sports/dossier.py: player_props()`: tomar la probabilidad del motor y abrir bloqueos, golpes y asistencias si la
  casa los ofrece (hay que ver sus etiquetas en una respuesta real de Kambi para `[kambi_markets]`).
- `sports/hockey/gold.py`: corregir `attempts`.

## 7. Archivos

- `sports/hockey/skater_features.py` — tabla de patinadores (caja + jugada a jugada). Pruebas: `tests/test_nhl_skater_features.py`.
- `sports/hockey/skater_engine.py` — motor, `GameContext`, `default_context`. Pruebas: `tests/test_nhl_skater_engine.py`.
- `config/sports/nhl_players.toml` — parámetros, cada uno con cómo se midió.
- `tools/nhl_skater_check.py` — repite la medición. Pruebas: `tests/test_nhl_skater_check.py`.
