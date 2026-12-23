# Faltas y tarjetas en fútbol, equipos y jugadores — diseño

Fecha: 2026-12-23. Rama `futbol-faltas-tarjetas`. Nada de esto está conectado a la app ni publicado: primero los números.
Los resultados completos están en `docs/superpowers/reports/2026-12-23-futbol-faltas-tarjetas-medicion.md`.

## 1. Pedido

- Especificación, sección 4: «Faltas, tarjetas y córners: conteos con rival y marcador. En tarjetas y faltas agrega
  árbitro.» «Prioridad: tiros, tiros a puerta y faltas por jugador; goles, tiros, córners y tarjetas por mitad y por equipo.»
- Sección 3: «Dispersión por posición y mercado con toda la muestra, nunca por jugador … Jugador con pocos minutos: se
  acerca más al promedio de su posición.» Menos de 15 partidos: sin probabilidad. Un dato que falta es vacío, nunca 0.
- Idea de fondo del usuario: exprimir los últimos 20 a 40 partidos de los dos equipos y de sus jugadores, en mercados
  poco competidos (faltas y tarjetas lo son).
- Orden de prioridad: faltas por jugador; faltas y tarjetas por equipo; tarjeta por jugador; mitades.

## 2. Lo que había

- **Equipos** (`analysis/models.py`, `count_markets`): faltas y «tarjetas» (amarilla 1 + roja 2) salen del promedio
  ponderado de lo que hace un equipo y lo que recibe el otro, con sus últimos 20 partidos; binomial negativa si los datos
  varían más de lo que explica Poisson. El árbitro (`analysis/referee.py`) multiplica faltas, tarjetas y la probabilidad
  de roja; con menos de 10 partidos suyos vale 1,00.
- **Jugadores** (`analysis/players.py`, `player_rates`): faltas y tarjeta por 90 minutos, acercadas a la posición, por un
  factor del rival y por los minutos esperados. Menos de 15 apariciones en la lista: sin probabilidad.
- **El precedente**: `analysis/count_engine.py`, la regresión que ya reemplazó ese promedio en remates, tiros a puerta y
  córners. En faltas y tarjetas no se había probado.
- No existía: faltas recibidas por jugador, solo amarillas por equipo.

## 3. Con qué datos

Base guardada el 2026-12-22: 777 partidos, 703 con faltas, 36.653 filas de jugador (22.126 con minutos).

- Un equipo comete 11,6 faltas y recibe 1,8 amarillas y 0,09 rojas por partido. Las amarillas de un equipo varían MENOS
  que Poisson; las faltas, un poco más.
- 168 árbitros con 4 partidos guardados cada uno, en promedio: lo que se sabe de cada árbitro es poco.
- Con los mismos equipos, en copa hay 20 % menos amarillas que en liga, y en amistosos, 63 % menos. En faltas no cambia.
- Un suplente comete 1,58 veces las faltas por minuto de un titular y es amonestado 1,88 veces.
- Las tarjetas suben y bajan por meses (puntos de tarjeta por equipo en los partidos medidos: octubre 2,11; noviembre
  2,32; diciembre 1,94).
- bwin: «total de tarjetas» en 55 partidos de diciembre y «habrá roja» en 48. Nada de faltas ni de jugadores.

## 4. Cómo se decidió, fijado antes de comparar

- Cada partido se calcula solo con lo anterior a su día, incluido el árbitro.
- Los partidos se parten por fecha: el 60 % más antiguo (hasta el 27 de noviembre, 138 partidos) sirvió para ELEGIR
  parámetros y variantes; el 40 % más reciente (104 partidos) es el VEREDICTO y se miró una sola vez, con todo ya fijado.
- «Antes» es el análisis real de producción en los mismos partidos y líneas. «Referencia» es el promedio de la
  competición (equipos) o de la posición (jugadores).
- Error Brier y pérdida logarítmica en líneas cercanas a lo habitual; diferencias con intervalo del 90 % remuestreando
  partidos enteros (4.000 veces).
- Regla: algo entra solo si mejora a producción en el veredicto con un intervalo que no cruza el cero.

## 5. Alternativas

Los números son del periodo de elección. Se probaron unas 520 variantes en total.

**Equipos**

| Opción | Lo medido | Decisión |
|---|---|---|
| A. El promedio de hoy por el factor del árbitro | Es producción | Punto de comparación |
| B. Regresión con los últimos partidos de los dos equipos, árbitro frenado hacia el promedio y nivel por tipo de torneo | Faltas por equipo: −0,018 de puntaje frente a producción [−0,033; −0,003]. Tarjetas: −0,025 [−0,045; −0,007] frente a la regresión sola | **Candidata** |
| C. Regresión con todos los partidos de la liga y un efecto por árbitro | Peor que B en faltas (2,683 a 2,711 contra 2,678) | No |
| D. Árbitro comparado con el promedio de su competición, como hoy | Peor que compararlo con el promedio general: +0,008 [+0,003; +0,014] | No. El veredicto mostró que fue un error: el promedio general cuenta dos veces el nivel de la liga |
| E. Amarillas y rojas por separado y luego sumar | Peor que contar los puntos directamente (1,761 contra 1,755) | No |
| F. Parte del primer tiempo propia de cada equipo | El 1T mejora y el 2T empeora | No: una parte fija |
| G. Binomial negativa | No gana en ninguna casilla. Más estrecha que Poisson gana en tres | Poisson, salvo esas tres |
| H. Tarjetas como fracción de las faltas, con tasa del árbitro | No se probó | Pendiente |
| I. Diferencia de goles esperada dentro del conteo | No se probó | Pendiente |

**Jugadores**

| Opción | Lo medido | Decisión |
|---|---|---|
| A. La fórmula de hoy | Es producción | Punto de comparación |
| B. Tasa propia por 90 minutos frenada hacia la posición, ajustada al equipo y al partido de hoy, con los minutos como abanico de casos | Faltas 1+: −0,012 frente al promedio de la posición [−0,015; −0,009] | **Candidata** |
| C. El jugador como parte de las faltas de su equipo | 1,0924 contra 1,0892 | No |
| D. Posición detallada de la alineación (lateral, extremo, mediocentro) | Mejora de 0,0008 | No: pide otra fuente para casi nada |
| E. Binomial negativa en faltas cometidas | ±0,0001 | Poisson |
| F. Tarjeta: solo su tasa propia de tarjetas | 0,3848 contra 0,3860 del promedio de la posición | Superada por G |
| G. Tarjeta: riesgo de la posición, por sus faltas, por sus tarjetas, por las amarillas que se esperan de su equipo hoy | 0,3814, ajustando con unos partidos y probando en otros | **Candidata** |
| H. Árbitro y local en la tarjeta del jugador | No añaden nada una vez está el equipo | No |

Matemática más pesada (estado oculto en el tiempo, estructura de bajo rango) no se llegó a ajustar: con 20 a 40
partidos por equipo y 4 por árbitro, casi todo lo que distingue a un equipo en tarjetas es azar, y el freno fuerte ya
hace el trabajo. Queda dicho como no probado.

## 6. El candidato

### Equipos: `analysis/discipline_engine.py`

- **Media del partido**: regresión de conteos (`core/count_regression.fit_counts`, la misma de remates y córners) con
  las filas de los últimos 40 partidos de cada equipo: cuánto comete un equipo y cuánto le cometen a su rival. Peso por
  recencia (cada 12 partidos, la mitad) y por tipo de torneo. Freno fuerte: 35 en faltas, 80 en tarjetas.
- **Local**: en faltas no hay ventaja; en tarjetas el local recibe 6 % menos.
- **Tipo de torneo**: las tarjetas de copa y de amistosos se llevan a nivel de liga antes de ajustar (0,77 y 0,36).
- **Árbitro**: factor = (lo que pasó en sus partidos + k) / (lo esperable + k). k vale 17 partidos promedio en faltas
  (casi no mueve) y 8 en tarjetas.
- **Mitades**: media del partido por la parte típica del 1T (faltas 47,5 %, tarjetas 32,9 %, amarillas 34,2 %).
- **Distribución**: Poisson, salvo amarillas de un equipo (partido y 2T) y total de faltas del 1T, que son más estrechas.
- **Roja en el partido**: tasa típica por el factor del árbitro.
- Con menos de 8 partidos con el dato, esa familia no se calcula y se dice por qué.

### Jugadores: `analysis/player_discipline.py`

- **Faltas cometidas**: tasa por 90 minutos «de titular». Sus faltas con peso por recencia, más el promedio de su
  posición contado como 8 partidos completos. Se ajusta a cuánto comete su equipo y a lo que se espera hoy contra este
  rival. Si hoy es suplente, 1,58 veces por minuto.
- **Faltas recibidas**: igual, con freno de 4 partidos y el contexto del rival (cuántas faltas se espera que cometa).
- **Tarjeta**: riesgo por 90 minutos = el de su posición × (sus faltas / las de su posición)^0,46 × (sus tarjetas / las
  de su posición)^0,45 × (amarillas esperadas de su equipo hoy / las típicas)^0,91.
- **Minutos**: no un número, sino un abanico: los que él ha jugado en ese papel (titular o suplente) más los típicos de
  su posición. Las probabilidades son «si juega»: como titular, como suplente, o mezcla si no hay alineación.
- Menos de 15 partidos jugados en la muestra: sin probabilidad. Cada fila dice qué modelo se usó y por qué.

Todos los valores están en `config/sports/football_discipline.toml`, cada uno con cómo se midió.

## 7. Resultado en una línea por pieza

| Pieza | En partidos no vistos | Qué se propone |
|---|---|---|
| Tarjeta por jugador | Mejora a producción | Que entre |
| Faltas recibidas por jugador | Mercado nuevo; mejor que el promedio de la posición | Que entre como mercado nuevo |
| Faltas cometidas por jugador | Empata con producción | Decisión del usuario: una sola fórmula para los tres o dejar la de hoy |
| Faltas y tarjetas por equipo, mitades, quién tiene más | No mejora; en tarjetas tiende a peor | Queda fuera |
| Roja en el partido | Empata | Queda fuera |

## 8. Qué habría que tocar para conectarlo (no se hizo)

1. `analysis/pipeline.py`, donde hoy se llama `player_rates`: construir `discipline_engine.build` con las dos muestras,
   el tipo de torneo, el árbitro y sus partidos anteriores, y pasar `player_context()` a `player_discipline.build`
   junto con las filas de jugador y la alineación. Reemplazar `p_card` y añadir `p_fouled_1` y `p_fouled_2`. El motor de
   equipos se usa solo por dentro, como contexto: así se midió. Sin él (mirado después del veredicto) la tarjeta sigue
   mejorando a producción, con cerca de un tercio menos de ganancia; sería la conexión más simple.
2. Se midió con hasta 40 partidos por equipo. Con los 20 de la app pasan menos jugadores el mínimo de 15 y no está medido.
3. `analysis/players.py` (`player_market_rows`): filas de mercado para faltas recibidas.
4. `analysis/dossier.py` y `analysis/export_md.py`: mostrar el texto de `model` y aclarar que la probabilidad es «si juega».
5. `config/sports/football.toml`: nueva versión del modelo; la cuenta de selecciones de tarjeta por jugador empieza de cero.

## 9. Qué no promete

- No dice nada sobre ganarle a la casa: no hay cuotas pasadas de faltas ni de jugadores.
- El motor de equipos no pasó la prueba. Volver a intentarlo pide más partidos con historia larga y un árbitro comparado
  dentro de su liga, no más ajustes con los datos de hoy: ya no quedan partidos sin mirar para comprobarlos.
