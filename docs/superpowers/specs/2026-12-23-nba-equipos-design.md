# NBA, motor de equipos: diseño

Fecha: 2026-12-23. Rama `nba-equipos`. No está conectado a la app y nada llega a `main` sin la aprobación del usuario. Los números están en
`docs/superpowers/reports/2026-12-23-nba-equipos-medicion.md`.

## 1. Pedido

- Del usuario: exprimir los últimos 20 a 40 partidos de los dos equipos, con la matemática que haga falta, y apuntar a los mercados menos
  competidos. La liga solo como el sitio al que se acerca quien tiene pocos datos.
- De su especificación, sección 5: «Equipo: ritmo x eficiencia por posesión. … Incluye días seguidos, bajas, redistribución de uso, y paliza
  probable que recorte minutos. Prioridad: rebotes, asistencias, triples, y mercados por mitad y cuarto». Sección 3: «Totales altos, como
  puntos de NBA: simulación o normal».
- Dos trabajos: (1) mercados de equipo por mitad y por cuarto, y totales por equipo; (2) el partido que le espera a cada jugador (posesiones,
  puntos de cada equipo, margen, paliza, descanso), en un solo objeto, para el motor de jugadores.

## 2. Qué había

- `sports/simple_model.py` (`nba-simple-v3`): lo que anota y recibe cada equipo, acercado a la liga, con una normal para margen y total.
  Cubre solo el partido entero: para mitades y cuartos `market_prob` devuelve vacío. El total por equipo supone que los dos marcadores van
  aparte.
- `sports/basketball/model.py`: un modelo de ritmo y eficiencia anterior, «en prueba». En 161 partidos no superó al simple.
- `core/count_regression.py`: la regresión de conteos con freno de fútbol. Se reutiliza tal cual.
- Datos: `team_game` de Gold, 424 partidos de temporada regular (20 de octubre a 21 de diciembre de 2026), con puntos por cuarto,
  posesiones y minutos. Una sola temporada.

## 3. Alternativas

| Decisión | Opciones medidas en selección | Elegida | Por qué |
|---|---|---|---|
| Qué se modela | Ritmo × eficiencia; puntos directos; cuatro factores recombinados | Ritmo × eficiencia | Empatan. Es la forma de la especificación y da las posesiones que necesita el motor de jugadores. |
| Con qué partidos | Los últimos de los dos equipos; toda la liga a la vez | Los de los dos equipos | Empatan. Es lo que pidió el usuario. |
| Cuántos y con qué peso | 20 o 40; vida media 8, 15, 30 o ninguna | 40 y 15 | Empatan; sin recencia, algo peor. |
| Cuánto frenar | La mitad, lo medido, el doble | Lo medido | Empatan. Así no hay ningún freno elegido a mano. |
| Fuerza que cambia en el tiempo | Recencia por partidos; filtro de Kalman (7 variantes) | Recencia | Kalman empata o pierde y es más complicado. |
| Nivel de la liga | Fijo; por fecha (7, 14, 28 días) | Ritmo por fecha (14 días), eficiencia fija | El ritmo de la liga bajó 4.6 % en un mes y se mide con poco ruido. La eficiencia no derivó. |
| Dispersión | Normal por cuartos con covarianza completa; cuartos independientes; simulación posesión a posesión | Normal con covarianza completa | Se cumple lo que dice. La simulación abre demasiado los márgenes. |
| Total por equipo | Marcadores aparte (como hoy); a partir del total y del margen | Total y margen | Mejor en selección. |
| Reparto por cuartos | De la liga; propio de cada equipo | De la liga | Con 23 partidos por equipo, el reparto propio no se distingue del ruido. |
| Descanso | Ajustar la media; solo informar | Solo informar | El efecto no se distingue de cero con 73 casos. |

Sin hacer: estilo de equipo por componentes (SVD) y bajas. Motivos en el informe.

## 4. El motor

### Medias (`sports/basketball/team_engine.py`, `project`)

Muestra: los últimos 40 partidos de cada uno de los dos equipos, con las dos filas de cada partido (así entran sus rivales, como efectos
débiles). Peso de cada partido: `0.5^(partidos atrás / 15)`; si los dos equipos se enfrentaron, la media de los dos puestos. Solo la temporada
en curso y solo partidos anteriores a la fecha pedida.

Dos regresiones de conteos con `core.count_regression.fit_counts`:

- **Ritmo.** `log(posesiones por 48 min) = nivel de la liga en esa fecha + ritmo del local + ritmo del visitante`.
  El nivel es la media de la liga alrededor de la fecha de cada partido (peso que cae a la mitad cada 14 días); para el partido de hoy, solo
  con partidos anteriores.
- **Eficiencia.** `log(puntos) = log(posesiones) + nivel de la liga + ataque del que anota + defensa del que recibe ± media ventaja de local`.
  El nivel son los puntos por posesión de toda la liga hasta ese día.

Freno de cada efecto: `ruido / separación²`, con la separación entre equipos y el ruido medidos en la liga (apartado «Valores típicos»).
Quien tiene pocos partidos, o partidos muy distintos entre sí, queda cerca del promedio de la liga.

Puntos esperados en 48 minutos = ritmo × puntos por posesión. Cada media lleva su error (el de la regresión).

### Distribución (`TeamProjection`)

- Los **totales de los cuatro cuartos** (local + visitante) son un vector normal, y los **márgenes de los cuatro cuartos** (local − visitante),
  otro. La media de cada cuarto es la parte que le toca en la liga (24.99 %, 25.20 %, 25.50 %, 24.30 %) por lo esperado en 48 minutos. Las dos
  covarianzas (4 × 4) son los fallos del propio motor en partidos que predijo sin haberlos visto.
- De ahí sale todo con sumas: mitad = dos cuartos; 48 minutos = cuatro; puntos de un equipo = (total ± margen) / 2, con varianza
  (varianza del total + varianza del margen) / 4.
- Lo medido: los errores del margen de un cuarto y del siguiente van al revés (correlaciones de −0.04 a −0.15), así que el margen de 48
  minutos varía menos (14.2) que si los cuartos fueran independientes (16.6). Los del total van un poco a la par.
- **Prórroga**, solo en el alcance «partido»: probabilidad de empate a 48 minutos según la normal; si hay prórroga, se suman sus puntos (23.2 de
  media entre los dos equipos) y el margen final sale de quién la gana y por cuánto. Mitades y cuartos, sin prórroga.
- **Paliza**: probabilidad de que algún equipo gane por 15 o más al acabar el tercer cuarto, con el margen de los tres primeros cuartos.
- **Sorteos** (`draw`): partidos enteros con posesiones, puntos por cuarto de cada equipo y marcador final, coherentes con lo anterior.

### Valores típicos (`sports/basketball/team_typical.py`, `config/sports/nba_team.toml`)

- `measure_strength`: cuánto se separan los equipos en ritmo, ataque y defensa, y cuánto ruido tiene un partido. Bayes empírico: se ajusta la
  liga con un freno, se mide la separación descontando el ruido, se recalcula el freno, y así hasta que no cambia. Hoy: ritmo 1.4 %, ataque
  1.7 %, defensa 2.4 %, ventaja de local 1.2 %.
- `measure_distribution`: reparto por cuartos, covarianzas de los errores, error de las posesiones y prórrogas (con menos de 5 empates
  anteriores se dejan valores neutros).
- El archivo de parámetros guarda esos valores con todos los partidos disponibles. En la medición no se usan: cada día se recalculan solo
  con partidos anteriores.

### Lo que devuelve

`project(team_game, home_id, away_id, as_of)` devuelve un `TeamProjection`:

- `market_prob(family, scope, side, line)`: misma firma que el modelo de hoy. Familias: ganador (solo partido), hándicap, total y total de
  cada equipo. Alcances: `game`, `regulation`, `h1`, `h2`, `q1` a `q4`.
- `moments`, `prob_over`, `blowout`, `draw`, `environment`.
- `status`: `ok`, `muestra_insuficiente` (menos de 15 partidos de algún equipo: sin probabilidad), `sin_datos` o `sin_modelo`, siempre con
  `reason` y con el nombre del modelo. Un dato que falta deja fuera esa fila; nunca cuenta como cero.

## 5. Cómo se mide (`tools/nba_team_check.py`)

- Cada partido se predice con lo anterior al primer partido de su día (hora de Colombia): medias, separación entre equipos y dispersión.
- Mismos partidos y mismas líneas para todos: cinco líneas de medio punto alrededor de lo que espera el modelo de hoy.
- Referencias: promedio de la liga, el modelo de hoy con su propio código, las medias de hoy repartidas por cuartos y, donde hay cuota
  guardada, la casa sin margen en sus propias líneas.
- Log loss, Brier, CRPS y error absoluto; diferencias con intervalo del 90 % remuestreando partidos enteros 4 000 veces.
- Todo se eligió con los partidos anteriores al 10 de diciembre. Los 82 posteriores se miraron una vez, con el motor cerrado.
- Regla fijada antes de medir: en el partido entero el motor solo sustituye al modelo de hoy si es mejor con intervalo que no cruza el cero;
  en mitades y cuartos (hoy sin modelo) se propone si se cumple lo que dice y no es peor que la liga.

## 6. Para conectarlo (no hecho; lo decide el usuario)

Cambios que harían falta en archivos existentes, ninguno aplicado:

1. `sports/dossier.py`: llamar a `team_engine.project` junto al modelo de hoy y usar sus probabilidades en mitades, cuartos, total por equipo y
   total del partido. Si el motor no responde `ok`, usar el modelo de hoy y decirlo en el dossier.
2. `sports/simple_model.py` (`market_prob`) no cambia: sigue dando ganador y hándicap.
3. El motor de jugadores recibe `environment()` (o `draw()` si simula).
4. `tools/nba_team_check.py --typical` cada cierto tiempo, para refrescar `config/sports/nba_team.toml`.

## 7. Riesgos

- Una temporada y 82 partidos de prueba: las diferencias pequeñas no están resueltas.
- Mezclar dos modelos en el partido entero (total del motor, hándicap de hoy) puede dar cifras que no cuadran entre sí por un punto. La
  alternativa es usar el motor para todo el partido: en el hándicap empata en la prueba y va por delante en los 191 partidos.
- Segunda mitad y último cuarto se calculan sin prórroga, como los clasifica `sports/odds.py`; no se pudo comprobar en las reglas de la casa.
- La probabilidad de paliza no distingue partidos: sirve como frecuencia general.
