# Motor de equipos de NHL: márgenes, tiros a puerta, periodos y entorno — diseño

Motor `nhl-equipos-v2` (segunda ronda, tras una revisión independiente). En la tercera ronda (rama
`nhl-equipos-conexion`) se conectó al dossier lo que el coordinador aprobó: el hándicap con los márgenes corregidos y
los conteos esperados (sección 9). No está publicado. Todos los números están en el informe
(`docs/superpowers/reports/2026-12-23-nhl-equipos-medicion.md`).

## 1. Pedido

Sección 6 del pedido del usuario: «Goles: Poisson con ajuste de marcador bajo y portería vacía. Tiros a puerta: tiempo
en hielo en igualdad y en superioridad por separado. Atajadas: tiros esperados del rival x % de atajadas acercado a la
liga. Un escenario por portero posible. Prioridad: tiros a puerta, atajadas, bloqueos y mercados por periodo.»

Y su idea de fondo (2026-12-23): exprimir los últimos 20 a 40 partidos de los dos equipos, con la matemática que haga
falta, sobre todo en los mercados menos competidos.

Después de la revisión, el coordinador fijó qué puede llegar al usuario: conteos esperados de tiros a puerta, de
intentos (donde haya jugada a jugada) y de tiros del primer periodo, sin porcentaje; no las atajadas, ni el total de
goles por periodo, ni las superioridades, ni los tiros a puerta como porcentaje. Y dos encargos nuevos: los márgenes
del partido para el hándicap (el mercado que la casa sí vende) y servir de entorno al motor de patinadores.

## 2. Qué existía

- Goles: `sports/simple_model.py` (`project`, `market_prob`), modelo `nhl-simple-v4`: promedio reciente de cada equipo
  (vida media de 20 partidos), corregido por el rival y acercado a la liga (k = 20), con corrección de empates a 60
  minutos y de «jugó ayer». Su tabla de marcadores es de goles independientes: no cuenta los goles a portería vacía y
  por eso dice que acaban por un gol más partidos de los que acaban (48.7 % contra 43.4 %).
- Periodos, tiros a puerta, intentos, superioridades: sin modelo. El dossier solo enseña promedios.
- Datos: 584 partidos de temporada regular (2026-09-29 a 2026-12-21), 32 equipos. La caja trae tiros a puerta,
  superioridades y goles por periodo. Los tiros por periodo y los intentos solo salen de la jugada a jugada (Silver),
  que no sube a la nube.

## 3. Alternativas y lo elegido

Regla seguida: algo nuevo entra si gana con un intervalo que no cruza el cero o si empata y es más simple. Todo se
elige con los 196 partidos anteriores al 2026-12-04.

**Lo esperado de cada conteo.**
1. Regresión de conteos penalizada con los últimos 40 partidos de los dos equipos (lo que ganó en fútbol,
   `core/count_regression.py`), con toda la liga o en cascada intentos → tiros → goles. Empató en la selección.
2. **El método de producción aplicado a cada columna** (elegido): `simple_model.project` sobre tiros a puerta,
   intentos y superioridades. Una sola forma de calcular lo esperado, ya en producción.

**Por cuántos goles se gana.**
1. Capa de portería vacía según el marcador (primera ronda): se pasa de largo.
2. Desplazamiento y pendiente, o corregir también «por tres o más»: igual o peor que lo siguiente.
3. **Un solo desplazamiento de la liga** (elegido): de las victorias en 60 minutos, la parte «por dos o más» se mueve
   lo que se equivocó la tabla publicada en los partidos anteriores de la temporada. No toca quién gana ni el empate.
   Empata en error con la tabla publicada y dice lo que pasa (41.7 % de partidos de un gol contra 43.4 % real).

**La curva de los tiros.** Binomial negativa con dos partes: lo que se abren los resultados de un partido a otro
(una dispersión por mercado, ajustada con los 362 partidos anteriores al corte) y lo que puede estar equivocada la
propia media (su error estándar, el del método de producción). Aun así prometió de más en diciembre: el porcentaje
no se enseña.

**Atajadas.** Quitadas: el modelo propio perdía contra el método directo y nada las consume.

## 4. Decisiones

- **Goles del partido.** Los del modelo publicado, sin tocar.
- **Márgenes** (`sports/hockey/team_margins.py`, `TeamEngineResult.margins`): distribución del margen a 60 minutos y
  final. La prórroga y los penaltis se ganan por uno, como lo paga la casa. `cover(lado, línea)` para el hándicap,
  `by_exactly(lado)` para «gana por uno exacto», `one_goal_game()`. Con menos de 60 partidos decididos en la temporada
  no corrige y la nota lo dice. `goal_prob(..., "spread", ...)` del partido sale de aquí.
- **Tiros a puerta, intentos, superioridades.** `simple_model.project` sobre esas columnas (vida media 20, k = 20,
  «jugó ayer»). Intentos = tiros a puerta + desviados + los que bloquea el rival, contados en la jugada a jugada (la
  columna `attempts` de Gold cuenta dos veces los bloqueados). Superioridades: llevadas al nivel de la liga de los
  últimos 30 días, binomial con 12 ocasiones.
- **Periodos.** Goles: gol esperado del partido × la parte de ese periodo en la liga; Poisson independiente. Tiros:
  tiros esperados × la parte del periodo, con una dispersión por periodo.
- **Solo la temporada actual** en las partes y niveles de la liga, como producción (`sports.compare.season_games`).
- **Si falta la jugada a jugada.** Regla del usuario: «Si falta un dato, usa el siguiente modelo más simple y dilo en
  el dossier». Si a un equipo le falta en más de 2 de sus últimos 10 partidos, o tiene menos de 15 con ella: intentos
  = tiros a puerta esperados × intentos por tiro a puerta de la liga, con otro nombre de modelo y una nota. Si falta en
  1 o 2, modelo normal y nota. Si la liga no llega a 60 filas con jugada a jugada (es el caso de la nube, que solo
  tiene Gold), no hay relación de la que fiarse y los intentos quedan vacíos, con el motivo. Sin ella no hay tiros por
  periodo.
- **Reglas del usuario.** Menos de 15 partidos de alguno de los dos equipos: sin probabilidad. Dato que falta: vacío,
  nunca 0, con el motivo en `note`. Cada número lleva el nombre del modelo.

## 5. La costura con el motor de patinadores

`TeamEngineResult.environment()` devuelve `{id del equipo: campos}`; con cada valor se construye un `GameContext` de
`sports/hockey/skater_engine.py` (rama `nhl-jugadores`): `GameContext(**campos)`.

| Campo | Qué lleva |
|---|---|
| `team_id`, `opponent_id`, `is_home` | el equipo, su rival y si juega en casa |
| `team_games`, `opponent_games` | partidos que cuentan de cada uno (para la regla de los 15) |
| `usual` | lo que el equipo suele hacer: media simple de sus últimos 40 partidos (`[environment] usual_window_games`) |
| `expected` | lo que este motor espera hoy, con las mismas claves |
| `rest_days`, `back_to_back` | días desde su partido anterior; si jugó ayer |
| `absent_player_ids` | vacío: este motor no sabe de bajas |
| `source` | nombre del modelo y sus avisos (portero raro, jugada a jugada que falta) |

Claves de `usual` y `expected`: **`sog`** (tiros a puerta), **`attempts`** (intentos de tiro), **`goals`** (goles a 60
minutos, en los dos) y **`pp_chances`** (superioridades). Una clave solo viaja si existe en los dos. Este motor no da
`blocks` ni `hits`. Sin muestra suficiente, `usual` y `expected` van vacíos.

Lo medido (selección, 196 partidos): el contrato se cumple (una copia de la clase lo consume en las pruebas; la clase
real, en un guion de trabajo) y, por equipo, lo esperado se acerca más a lo que pasó que lo habitual. **Pero usado como
multiplicador de las medias de los jugadores no mejora al motor de patinadores, y en goles, puntos y asistencias es
peor que su entorno por defecto.** Recomendación: no sustituir aquel entorno por este; usar de aquí los partidos por
equipo, el descanso y los conteos esperados para enseñarlos. Quien quiera mezclarlos debe hacerlo clave a clave
(`blocks` y `hits` solo existen en el suyo).

## 6. Cómo se usa

```python
from sports.config import load_sport
from sports.hockey import team_engine as te
from sports.hockey.team_features import add_team_features, pbp_team_features

# sin este paso (jugada a jugada de Silver) no hay intentos propios ni tiros por periodo, y el resultado lo dice
tg = add_team_features(team_game, pbp_team_features(pbp_event))
res = te.predict(load_sport("nhl"), te.load_params(), tg, player_game, home_id, away_id, as_of,
                 start=hora_del_partido, starters=(portero_local, portero_visitante))
res.shots["home"].summary()             # conteo esperado, modelo y nota: esto es lo que se enseña
res.attempts["away"].model              # dice si salió del modelo de intentos o del respaldo
res.margins.cover("home", -1.5)         # hándicap con los márgenes corregidos
res.margins.by_exactly("away")          # el visitante gana por uno exacto
te.goal_prob(res, "match_3way", "p1", "draw")
res.environment()                       # {id del equipo: campos del GameContext del motor de patinadores}
```

`res.shots["home"].over(29.5)` existe, pero ese porcentaje no se enseña (prometió de más en diciembre).
Parámetros en `config/sports/nhl_team.toml`, cada uno con cómo se midió. Medición reproducible con
`tools/nhl_team_check.py`.

## 7. Fuera de alcance

- Conectar al dossier lo que el coordinador no aprobó: porcentajes de tiros a puerta, superioridades, totales de
  goles por periodo, «gana por uno exacto» y el entorno para el motor de patinadores. Lo aprobado está en la
  sección 9.
- Que Gold guarde las columnas de la jugada a jugada (hoy solo están en Silver, que no sube a la nube): sin eso la
  nube no tiene intentos ni tiros del primer periodo.
- Leer en Kambi mercados de tiros de equipo: `config/sports/nhl.toml` no tiene sus nombres.
- Un cociente de entorno que lleve solo rival y sede (lo que probablemente sí serviría al motor de patinadores).
- Bloqueos, tiros y puntos de jugadores: motor de patinadores. Atajadas: nadie.
- Arreglar la columna `attempts` de Gold.

## 8. Qué no promete

- No dice que gane a la casa. En el ganador, el total y el hándicap, el precio sin margen de la casa predice mejor.
- Los márgenes corrigen «por cuántos», no «quién gana»: cuadran juntando los dos lados; por lado heredan lo que el
  modelo publicado cree del local, que en lo medido ganó menos de lo esperado (48.3 % contra 53.8 %).
- Los porcentajes de tiros a puerta no están validados; solo el conteo esperado mejora al promedio de la liga.
- El entorno no mejora las predicciones del motor de patinadores en lo medido.
- Los partidos del 4 al 21 de diciembre ya se miraron varias veces: lo que se diga con ellos no es veredicto. El
  próximo sale de partidos nuevos (`tools/nhl_team_check.py --part new`).

## 9. Tercera ronda: la conexión con el dossier

Decidido por el coordinador: los márgenes corregidos pasan al hándicap, sin corrección por lado; los conteos
esperados se enseñan como información; la versión del modelo de NHL no cambia y la evidencia del hándicap empieza de
nuevo. Lo que se midió al conectarlo está en la sección 17 del informe.

### Las piezas

| Pieza | Dónde | Qué hace |
|---|---|---|
| Valor de liga | `config/sports/nhl.toml`, `[dossier] handicap_margins` | El desplazamiento, el día hasta el que se aprendió y con cuántos partidos |
| Lectura del valor | `sports/simple_model.py::league_margins` | Lo pasa a la proyección (`margin_shift`, `margin_games`, `margin_until`). Si falta o está mal escrito, la proyección queda sin valor |
| Hándicap | `sports/simple_model.py::market_prob` | Una condición en la rama del hándicap de hockey: con valor, corrige la tabla de marcadores antes de sumar. Lo demás del cálculo no se toca |
| La corrección | `sports/hockey/team_margins.py::shift_grid` | La misma del motor, aplicada a la tabla de marcadores a 60 minutos |
| Actualizar el valor | `tools/nhl_margin_refresh.py` | Enseña, guarda (`--write`) y mide cuánto envejece (`--age-days`). A mano |
| Conteos | `sports/hockey/team_block.py` | `fill` corre el motor de equipos una vez al exportar; `lines` escribe la nota y la tabla; `source_rows`, la fila de frescura; `row_calc`, el «Cálculo» de las filas de hándicap |
| Evidencia | `sports/prediction_log.py::evidence_rows` y `[dossier] evidence_from` | Las filas de una familia anteriores a su fecha no cuentan para su peso ni su filtro |
| Prueba histórica | `tools/market_backtest.py` y `tools/nhl_margin_refresh.py::as_learned_before` | Cada partido se puntúa con el valor aprendido solo con los anteriores |

### Alternativas y lo elegido

1. **Dónde vive la corrección.** Dentro de `market_prob`, como pidió el coordinador: el hándicap del dossier, el de
   la mezcla con el mercado y el de la prueba histórica salen del mismo sitio y se componen con las reglas que ya
   había (línea entera con devolución, ±0.5 con prórroga igual al ganador). La alternativa, que el dossier
   sustituyera sus filas por las del motor de equipos, dejaba dos cálculos del mismo mercado.
2. **De dónde sale el valor.** Guardado en la configuración, con su fecha y sus partidos, y actualizado con un
   comando. Aprenderlo en cada exportación no envejece, pero el número cambiaría solo de un día a otro y no sería el
   mismo en el computador y en la nube.
3. **Cómo empieza de nuevo la evidencia.** Una fecha por familia en la configuración (unas 10 líneas, vale para NBA y
   NHL). `evidence_since` de fútbol compara versiones del modelo y aquí la versión no cambia. Marcar cada fila con el
   cálculo que la hizo no depende de acertar la fecha, pero cambia la tabla del registro en la base real.
4. **Dónde se calculan los conteos.** En `sports/service.py`, al armar la vista, como los porteros; `sports/dossier.py`
   solo llama a `team_block` (una importación y tres llamadas). El motor se corre sin el recorrido de la temporada
   (`walk` vacío): los conteos no lo usan, y así no se repite ese cálculo.

### Qué no hace

- No corrige por lado (decisión del coordinador). La nota del dossier lo dice con su número.
- No enseña porcentajes de tiros ni mete los conteos en las selecciones ni en el JSON.
- No actualiza el valor solo: no hay tarea programada. El dossier enseña su edad y pide actualizarlo a los 30 días.
- No sube la versión del modelo: ganador y total siguen contando sus partidos.
