# NBA, paso 1: receta para conectarlo al dossier y a la tarjeta

> **Estado al 23/12/2026 (rama `nba-equipos-conexion`): aplicado en parte, con lo que decidió el coordinador.**
> Se publica solo hándicap, total y total de cada equipo de la 1.ª mitad y del 1.er cuarto, y como filas que solo informan
> (`[selection] period_selection_enabled = false` en `config/sports/nba.toml`): ni CON VALOR ni CANDIDATA, en un bloque
> propio de la sección 7 del resumen. No se aplicó: el total de cada equipo del partido (se queda la cuenta publicada, que
> empata en log loss), el ganador con empate y el «empate no apuesta» por periodo (falta leer cómo los rotula y liquida la
> casa), la tarjeta en pantalla y el registro de estas filas (el registro pone una sola versión de modelo por llamada y solo
> liquida el partido entero). Donde este documento diga otra cosa, manda el código: `sports/basketball/team_markets.py` y,
> en `sports/dossier.py`, `period_step`, `period_info` y `_period_block`. Los textos del dossier van con punto decimal.

No está aplicado. La rama `nba-equipos` solo añade archivos nuevos; esta receta dice qué habría que tocar en los que ya
existen, en qué orden y con qué pruebas. Los números que lo justifican están en
`docs/superpowers/reports/2026-12-23-nba-equipos-medicion.md`.

## Qué es el paso 1

El dossier tiene una sola fuente de medias del partido: el modelo publicado (`sports.simple_model.project`,
`nba-simple-v3`). El paso 1 no las cambia. Con esas dos medias y la dispersión medida en partidos ya jugados saca:

| Mercado | Alcance | Quién da el número | Nombre del modelo en la fila |
|---|---|---|---|
| Ganador, hándicap, total | partido | `sports.simple_model.market_prob` (igual que hoy) | `nba-simple-v3` |
| Total de cada equipo | partido | `team_markets.market_prob` | `nba-simple-v3+nba-equipos-v1` |
| Hándicap, total, total de cada equipo, ganador con empate, empate no apuesta | 1.ª mitad y 1.er cuarto | `team_markets.market_prob` | `nba-simple-v3+nba-equipos-v1` |
| Lo mismo en 2.ª mitad y cuartos 2 a 4 | — | se calcula (`TeamProjection.market_prob`) y no se publica | — |

Qué alcances se publican lo dice `shown_scopes` en `[published]` de `config/sports/nba_team.toml` (hoy `game`, `h1`, `q1`:
lo que la casa vende antes del partido).

Ejemplo con un partido real (4812595, 21/12/2026; el modelo publicado esperaba 108,0 – 113,9):

| Mercado | Hoy | Con el paso 1 |
|---|---|---|
| Gana el local | 33,8 % | 33,8 % (no cambia) |
| Total del partido, más de 221,5 | 51,9 % | 51,9 % (no cambia) |
| Puntos del local, más de 107,5 | 52,3 % | 52,6 % |
| Puntos del local, más de 115,5 | 29,0 % | 27,0 % |
| 1.ª mitad: total, más de 110,5 | sin modelo | 53,1 % (espera 111,4 ± 11,3) |
| 1.ª mitad: gana el local / empate / empate no apuesta (local) | sin modelo | 38,0 % / 3,4 % / 39,3 % |
| 1.er cuarto: total, más de 55,5 | sin modelo | 49,8 % (espera 55,5 ± 8,0) |

## Las funciones (todas en `sports/basketball/team_markets.py`, ya probadas)

- `published_projection(team_game, home_id, away_id, as_of, cfg=None, walk=None) -> (proyección, versión)`: llama a
  `sports.simple_model.project` con `[dossier]` de `config/sports/nba.toml`, igual que `build_dossier` (misma vida media,
  mismo freno, mismas `features`, mismo mínimo de partidos, mismo aviso de descanso).
- `around(published, team_game, home_id, away_id, as_of, version=...) -> TeamProjection`: el paso 1 alrededor de esas
  medias. No da probabilidad (y dice por qué en `.reason`) si el modelo publicado no la da, si a un equipo le faltan
  partidos con datos (15), o si la versión, el freno o la vida media del modelo publicado no son los que se usaron para
  medir la dispersión.
- `covers(family, scope) -> bool`: ¿este mercado es del paso 1?
- `market_prob(step, family, scope, side, line)` y `market_interval(step, family, scope, side, line)`: misma firma y misma
  idea que las de `sports.simple_model` (el intervalo mueve las dos medias ±1,645 errores estándar).
- `source(step, family, scope) -> str`: la frase que dice de dónde sale el número.

Textos que ya devuelve el código:

- Total de cada equipo, partido: «Media: la del modelo publicado (nba-simple-v3), la misma del total y del hándicap.
  Dispersión: lo que ese modelo falló por equipo en 300 partidos ya jugados (± 11,4 puntos en 48 minutos), no la del total
  repartida a partes iguales. Modelo: nba-simple-v3+nba-equipos-v1.»
- 1.ª mitad: «Media: la del modelo publicado (nba-simple-v3) × la parte de los puntos que cae en la 1.ª mitad en la liga
  (50,2 %). Dispersión: lo que ese modelo falló en esa parte del partido en 300 partidos ya jugados. Modelo:
  nba-simple-v3+nba-equipos-v1.» (1.er cuarto: igual, con 25,0 %).
- Sin probabilidad: «el modelo publicado no da medias para este partido (muestra insuficiente)»; «la dispersión se midió
  con las medias de nba-simple-v3 y el modelo publicado es …: hay que medirla otra vez (tools/nba_team_check.py
  --typical)»; «la dispersión se midió con el modelo publicado de k = 5 y vida media 10 partidos, y este partido viene con
  k = …».

## Cambios en archivos que ya existen, en orden

Cada uno con su prueba antes (la que falla primero).

1. **`sports/dossier.py:545-555`, `build_dossier`.** Después de `proj = project(...)`:
   ```python
   step = None
   if cfg.key == "nba":
       from sports.basketball import team_markets as TM
       step = TM.around(proj, tg, h, a, view["start_utc"], version=str(d["model_version"]))
   mkts = market_rows(cfg, proj, odds, home, away, weights, step=step)
   ```
   Es el mismo `proj` que ya usa el dossier: no hay segunda fuente de medias.
2. **`sports/dossier.py:412`, `market_rows(..., step=None)`.** En el bucle:
   ```python
   name, source = str(cfg.raw["dossier"]["model_version"]), None
   if step is not None and TM.covers(r.family, r.scope):
       name = step.model
       model = TM.market_prob(step, r.family, r.scope, r.side, line)
       if model is not None:
           ci, source = TM.market_interval(step, r.family, r.scope, r.side, line), TM.source(step, r.family, r.scope)
   elif proj.status == "ok":
       ...                                   # lo de hoy, sin tocar
   rows.append(dict(..., model_name=name, source=source))
   ```
   Prueba: con y sin `step`, las filas de ganador, hándicap y total del partido son idénticas hasta el último decimal; la
   de «Total {home}» del partido es `TM.market_prob`; una fila de 1.ª mitad deja de salir «sin modelo».
3. **`sports/service.py:202`, `ODDS_MARKETS`.** Añadir `"draw_no_bet": "Empate no apuesta"` (`match_3way` ya está, como
   «1X2»). **`config/sports/nba.toml [kambi_markets]`**: faltan las etiquetas en inglés de Kambi del ganador con empate y
   del empate no apuesta de la 1.ª mitad y del 1.er cuarto. No están en las cuotas guardadas y no se pueden adivinar: hay
   que leerlas de una respuesta real. Hándicap, total y total por equipo de mitad y cuarto ya llegan hoy con su alcance
   (`sports/odds.py:35 scope_of`), solo que sin modelo.
4. **`core/selection.py:242`, `observed_team`.** Hoy, para cualquier alcance que no sea el partido usa el marcador de los
   48 minutos (`score_reg`). Nunca se notó porque ninguna fila de mitad o cuarto tenía modelo. Con el paso 1, «más de
   110,5 en la 1.ª mitad» saldría con un observado del 100 %. Para `h1`, `h2`, `q1`…`q4` tiene que sumar las columnas
   `q1`…`q4` y `opp_q1`…`opp_q4` de `team_game`; para un alcance que no conozca, devolver «sin dato». `_outcome`
   (`:227`) necesita además `draw_no_bet` (como `moneyline`, pero el empate no cuenta).
5. **`core/selection.py:196`, `bias_sides`.** La fila que fija el lado sobreestimado en el total no mira el alcance; con
   filas de mitad o cuarto con modelo, una de ellas podría fijarlo. Añadir `r.get("scope") == "game"`.
6. **`core/mixing.py:51`, `group`.** El peso `w` del modelo se calcula por familia, sin alcance: las filas de mitad y
   cuarto usarían el `w` del partido entero y, ya liquidadas, lo moverían. Darles grupo propio (por ejemplo «mitad y
   cuarto») con un argumento `scope`; sin historial quedan con el peso por defecto y fuera de «CON VALOR», que es lo que
   corresponde: nada de lo medido dice que ganen a la casa.
7. **`sports/prediction_log.py:41`, `log_predictions`.** Hoy pone una sola versión a todas las filas. Que cada fila guarde
   su `model_name` cuando lo traiga: así las filas del paso 1 quedan como `nba-simple-v3+nba-equipos-v1` y su cuenta de
   200 partidos va aparte de la del modelo publicado.
8. **`sports/dossier.py`, el Markdown.** Hoy el resumen no tiene tabla de mercados de equipo: las filas salen en las
   secciones 5 y 6 si pasan filtros y todas en `datos_completos.json`. Añadir en la sección 7 una línea por alcance
   publicado («1.ª mitad: total esperado 111,4 ± 11,3; local 54,2, visitante 57,2») seguida de `TM.source(...)`, y en la
   tabla de fuentes de la sección 2 (`_source_rows`, `:836`) la fila «Mitad, cuarto y total por equipo · cálculo propio:
   medias del modelo publicado y dispersión medida en 300 partidos · EN PRUEBA».
   `selections` (`:494`): `p_simple` sale vacío en mitad y cuarto (el promedio simple no tiene modelo por periodo), así
   que esas filas no pueden ser «CON VALOR»; pueden ser «CANDIDATA». Si eso no se quiere, se decide ahí.

Lo que NO hay que tocar: `sports/simple_model.py` (ni `project` ni `market_prob`).

## La tarjeta en pantalla (`sports/service.py:149-197`, `project_game`)

Por qué hoy no coincide con el dossier: la tarjeta usa otro modelo, el construido (`sports.basketball.model`:
`fit_ratings`, `expected_points`, `simulate`, con `[model]` de `nba.toml`), y el dossier usa el publicado
(`sports.simple_model.project`, con `[dossier]`). Dos modelos, dos números para el mismo partido (40,8 % contra 33,4 %).

Qué debería usar: la misma proyección que el dossier, hecha por la misma función, y los mismos lectores de mercado.

```python
from sports.basketball import team_markets as TM
from sports.simple_model import market_prob

proj, version = TM.published_projection(tg, h, a, as_of, cfg)        # lo mismo que build_dossier
step = TM.around(proj, tg, h, a, as_of, version=version)
```

| Clave que lee `ui/page_sport.py` | De dónde debe salir |
|---|---|
| `status` | `proj.status`: `ok`; `sin_datos`; `muestra_insuficiente` pasa a `pocos_datos` con `min_prior=proj.min_prior`, `n_home=proj.n_h`, `n_away=proj.n_a` |
| `p_home`, `p_away` | `market_prob(proj, "moneyline", "game", "home", None)` y su complemento |
| `exp_home`, `exp_away`, `exp_total` | `proj.mu_h`, `proj.mu_a` y su suma, rotulados «en 48 minutos», como la sección 7 del dossier |
| `spread_line`, `p_cover` | línea = −(⌊`mu_h − mu_a`⌋ + 0,5); `market_prob(proj, "spread", "game", "home", línea)` |
| `total_line`, `p_over` | ⌊`mu_h + mu_a`⌋ + 0,5; `market_prob(proj, "total", "game", "over", línea)` |
| `home_total_line`, `p_home_over` (y visitante) | ⌊`mu_h`⌋ + 0,5; `TM.market_prob(step, "team_total_home", "game", "over", línea)` |
| `p_overtime` | `step.environment()["overtime"]` (sale de 17 empates en 424 partidos) |
| `home_b2b`, `away_b2b` | `proj.b2b_h`, `proj.b2b_a` |
| `simulations`, `half_life` (días), `n_games` | dejan de existir: el pie pasa a decir la versión (`version`), «vida media `proj.half_life` partidos» y `proj.n_h` y `proj.n_a` partidos |

Cuando hay cuotas consultadas, mejor todavía: enseñar las mismas líneas de la casa que el dossier. Y si se quiere, dos
filas nuevas con la 1.ª mitad y el 1.er cuarto (`TM.market_prob(step, "total", "h1", "over", línea)`).

Textos que cambian en `ui/page_sport.py:65-66` (ayuda: ya no es «posesiones × eficiencia… con 20.000 simulaciones») y
`:99-104` (pie). Pruebas que cambian: `tests/test_sports_projection_nba.py` (las cuatro) y `tests/test_app_sports.py:91-130`
(`PROJECTION` y los textos «20.000 simulaciones», «14 días»). Prueba nueva que fija el arreglo: para un mismo partido,
`project_game(...)["p_home"]` es igual a `market_prob(proj, "moneyline", "game", "home", None)` del dossier. El modelo
construido queda sin uso en la app (lo siguen usando `tools/sport_backtest.py` y `tools/sport_compare.py`); no se borra.

## Cuando cambie el modelo publicado

La dispersión de `[published]` se midió con `nba-simple-v3`, k = 5 y vida media 10. Si cambia cualquiera de los tres
(por ejemplo, si se adopta otro freno), el paso 1 deja de dar probabilidades y lo dice; además falla la prueba
`tests/test_nba_team_markets.py::test_file_has_the_block_measured_around_the_published_means`. Se arregla así:

```
python tools/nba_team_check.py --typical        # imprime los bloques; pegar [published] en config/sports/nba_team.toml
```

## Lo que hay que comprobar con una respuesta real de la casa (sin red no se pudo)

- Las etiquetas de Kambi del ganador con empate y del empate no apuesta por mitad y por cuarto (punto 3).
- Cómo liquida la casa esos dos mercados cuando el periodo acaba empatado (el motor: 1X2 con empate; en «empate no
  apuesta» se devuelve).
- Que el total de cada equipo de la 1.ª mitad y del 1.er cuarto venga para todos los partidos (en las cuotas guardadas
  de dos partidos, sí).

## Límites que la receta no arregla

- Los totales de la 1.ª mitad y del 1.er cuarto no muestran ventaja sobre el promedio de la liga, y en los 82 partidos de
  prueba el del 1.er cuarto salió peor (+0,0271 [+0,0026, +0,0526]). Hay que decidir si se enseñan con ese aviso o si por
  periodo se enseñan solo hándicap, ganador y total por equipo. Hoy `shown_scopes` elige alcances enteros; para quitar un
  mercado suelto haría falta una lista de familias al lado (cambio pequeño en `team_markets.covers`, con su prueba).
- Los empates de un periodo salen cortos: en la 1.ª mitad hubo 4,7 % y el paso 1 dice 3,2 %; en el 1.er cuarto, 5,8 %
  contra 4,3 %. Con 424 partidos no se distingue por periodo y no se corrigió.
- Con solo los partidos de los dos equipos en la base (caso de la nube), el modelo publicado mide «la liga» con esos
  partidos; el paso 1 hereda esas medias tal cual.
- Nada de esto dice que se gane a la casa: lo medido es contra el promedio de la liga y contra los números de hoy.
