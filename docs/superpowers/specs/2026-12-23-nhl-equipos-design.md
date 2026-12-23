# Motor de equipos de NHL: tiros a puerta, atajadas, periodos y entorno — diseño

Rama `nhl-equipos`. Motor `nhl-equipos-v1`. No está conectado a la app: es un módulo probado, una herramienta de
medición y un informe (`docs/superpowers/reports/2026-12-23-nhl-equipos-medicion.md`).

## 1. Pedido

Sección 6 del pedido del usuario: «Goles: Poisson con ajuste de marcador bajo y portería vacía. Tiros a puerta: tiempo
en hielo en igualdad y en superioridad por separado. Atajadas: tiros esperados del rival x % de atajadas acercado a la
liga. Un escenario por portero posible. Prioridad: tiros a puerta, atajadas, bloqueos y mercados por periodo.»

Y su idea de fondo (2026-12-23): exprimir los últimos 20 a 40 partidos de los dos equipos, con la matemática que haga
falta, sobre todo en los mercados menos competidos. El ganador y el total del partido son las líneas más afinadas de
la casa; los tiros, las atajadas y los periodos, las menos.

Orden de prioridad de este trabajo: 1) tiros a puerta del equipo y atajadas del portero; 2) mercados por periodo;
3) goles; 4) el entorno que necesita el motor de jugadores (tiros e intentos esperados, superioridades, descanso).

## 2. Qué existía

- Goles: `sports/simple_model.py` (`project`, `market_prob`), modelo `nhl-simple-v4`: promedio reciente de cada equipo
  (vida media de 20 partidos), corregido por el rival y acercado a la liga (k = 20), con corrección de empates a 60
  minutos y de «jugó ayer». Mercados: ganador, tres vías, hándicap, total y total por equipo, del partido y de los 60
  minutos.
- Periodos: sin modelo (`market_prob` devuelve vacío en `p1`, `p2`, `p3`).
- Tiros a puerta, atajadas, superioridades: sin modelo. El dossier solo enseña promedios de los últimos 5 y 10 partidos.
- Porteros: `sports/hockey/goalies.py` da un factor sobre los goles recibidos (medido neutro el 2026-12-18).
- Datos: 584 partidos de temporada regular (2026-09-29 a 2026-12-21), 32 equipos. La caja del partido trae tiros a
  puerta, superioridades, atajadas y goles por periodo. Los tiros por periodo, los intentos de tiro y los goles a
  portería vacía solo salen de la jugada a jugada (Silver).

## 3. Lo medido para elegir (196 partidos de selección, cada uno solo con partidos anteriores)

Error logarítmico de las líneas alrededor de lo esperado; menos es mejor; entre corchetes el intervalo del 90 %
remuestreando partidos enteros.

| Qué se comparó | Resultado |
|---|---|
| Tiros a puerta: método de producción aplicado a los tiros, contra el promedio de la liga | −0.0275 [−0.0430, −0.0131]: mejora |
| Regresión de conteos con los últimos 40 partidos de los dos equipos, contra el método de producción | −0.0015 [−0.0055, +0.0024]: empate |
| Regresión con toda la liga, contra el método de producción | −0.0026 [−0.0067, +0.0016]: empate |
| Cascada intentos → tiros a puerta (efectos compartidos), contra la regresión | −0.0030 [−0.0068, +0.0009]: empate |
| Tiros en igualdad y en superioridad por separado | +0.0004 a +0.0033: no mejora |
| Olvido más rápido (vida media de 8 partidos) | peor; 25, 40 y sin olvido, iguales |
| «Jugó ayer» y precio del ganador de la casa como variables | +0.0005 y +0.0072: no mejoran |
| Goles: regresión y cascada tiros → goles, contra producción | −0.0009 y −0.0028, intervalos con el cero: empate |
| Goles: capa de portería vacía y perfil de márgenes sobre producción | hándicap +0.0022 y −0.0005: empate |
| Atajadas: mezcla «juega entero / lo cambian» contra una sola curva (curva entera) | −0.062 [−0.107, −0.021]: mejora |
| Goles por periodo: gol esperado del partido × parte del periodo en la liga, contra el promedio de la liga | tres vías −0.0048 [−0.0092, −0.0003]; por equipo −0.0048 [−0.0088, −0.0008]; total +0.0009 |
| Goles por periodo con el historial del equipo en ese periodo | peor que el promedio de la liga en el 1.º y el 2.º |
| Tiros por periodo: tiros esperados × parte del periodo, contra la liga | 1.º −0.0237 [−0.0323, −0.0153]; 2.º −0.0042; 3.º +0.0035 |

En total, unas 500 variantes.

## 4. Alternativas

1. **Regresión de conteos penalizada con los últimos 40 partidos de los dos equipos** (lo que ganó en fútbol,
   `core/count_regression.py`). En hockey empató con el método de producción en la selección y fue peor en los partidos
   no vistos (+0.0082 [+0.0013, +0.0150]). Con 35 partidos por equipo y rivales repartidos, el promedio corregido por
   el rival ya recoge lo que la regresión estima.
2. **Regresión con toda la liga y cascada intentos → tiros → goles.** Nominalmente lo mejor en la selección, sin
   llegar a distinguirse del azar; más piezas y más parámetros. Peor en los no vistos.
3. **El método de producción aplicado a cada columna** (elegido). Una sola forma de calcular lo esperado para goles,
   tiros, intentos y superioridades, ya probada y ya en producción; lo nuevo es a qué columnas se aplica, la forma de
   cada curva y cómo se componen las atajadas y los periodos.

Regla seguida: un modelo nuevo entra solo si gana en partidos no vistos con un intervalo que no cruza el cero; si
empata, se queda el más simple.

## 5. Decisiones

- **Goles del partido.** Los de producción, sin tocar. El motor los devuelve tal cual.
- **Tiros a puerta e intentos de tiro por equipo.** `simple_model.project` sobre esas columnas (vida media 20, k = 20,
  «jugó ayer»). Curva: binomial negativa con una dispersión por mercado (0.0059 y 0.0117), nunca por equipo.
  Intentos = tiros a puerta + desviados + los que bloquea el rival, contados en la jugada a jugada (la columna
  `attempts` de Gold cuenta dos veces los bloqueados; ver informe).
- **Superioridades.** El mismo promedio, llevado al nivel de la liga de los últimos 30 días (la liga pita menos según
  avanza la temporada). Curva: binomial con 12 ocasiones (salen más parejas que con Poisson).
- **Atajadas.** Tiros esperados del rival, menos los goles a portería vacía de la liga, por el % de atajadas del
  portero acercado a la liga con 2000 tiros. Un escenario por cada portero titular en los últimos 10 partidos del
  equipo, o solo el confirmado si quien llama lo dice. Cada escenario es una mezcla: juega entero, o lo cambian (6 %
  de las veces, y entonces ataja la mitad).
- **Periodos.** Goles: gol esperado del partido × la parte de ese periodo en la liga; mercados con Poisson
  independiente (tres vías, hándicap, total, total por equipo). Tiros: tiros esperados × la parte del periodo, con una
  dispersión por periodo.
- **Entorno para el motor de jugadores.** `TeamEngineResult.environment()`: tiros e intentos esperados por equipo con
  su desviación, superioridades esperadas, goles esperados y si cada equipo jugó ayer.
- **Reglas del usuario.** Menos de 15 partidos de alguno de los dos equipos: sin probabilidad. Dato que falta: vacío,
  nunca 0, con el motivo en `note`. Cada número lleva el nombre del modelo.

## 6. Cómo se usa

```python
from sports.config import load_sport
from sports.hockey import team_engine as te
from sports.hockey.team_features import add_team_features, pbp_team_features

# sin este paso el motor no da superioridades, intentos ni tiros por periodo
tg = add_team_features(team_game, pbp_team_features(pbp_event))
res = te.predict(load_sport("nhl"), te.load_params(), tg, player_game, home_id, away_id, as_of,
                 start=hora_del_partido, starters=(portero_local, portero_visitante))
res.shots["home"].over(29.5)            # P(más de 29.5 tiros a puerta del local)
res.saves["away"][0].over(26.5)         # atajadas del portero visitante más probable
te.goal_prob(res, "match_3way", "p1", "draw")
res.environment()                        # lo que consume el motor de jugadores
```

Parámetros en `config/sports/nhl_team.toml`, cada uno con cómo se midió. Medición reproducible con
`tools/nhl_team_check.py`.

## 7. Fuera de alcance

- Conectar el motor a la app, al dossier o a las cuotas de Kambi. Haría falta: que `sports/dossier.py` llame a
  `team_engine.predict`; que `simple_model.market_prob` delegue los periodos en `team_engine.goal_prob`; que Gold
  guarde las columnas de la jugada a jugada (hoy solo están en Silver, que no sube a la nube); y nombres de mercado de
  Kambi para tiros de equipo y atajadas en `config/sports/nhl.toml` (no hay ninguno guardado: no se sabe si los ofrece).
- Bloqueos, tiros y puntos de jugadores: motor de jugadores.
- Arreglar la columna `attempts` de Gold.

## 8. Qué no promete

- No dice que gane a la casa. En el ganador del partido, el precio sin margen de la casa predice mejor que producción.
- En superioridades, tiros del tercer periodo y totales de gol por periodo no demuestra ser mejor que el promedio de
  la liga.
- Quién sale de portero casi no mueve las atajadas esperadas (menos de media atajada): lo que las mueve es cuánto
  tira el rival y el riesgo de que lo cambien.
