# Sección 2 y 3 (fútbol), versión corta: motor de conteos — diseño

Fecha: 2026-12-22. El usuario aprobó la versión corta («ok») y después pidió simplificarla: usar al máximo los últimos
partidos de cada equipo, sin tener mucho en cuenta las ligas. Rama `seccion2-motor-conteos`; nada llega a `main` sin su
aprobación explícita.

## 1. Pedido

- Secciones 2 y 3 de su especificación: regresión de conteos regularizada `log(mu) = log(exposición) + X*beta + Z*u` por
  mínimos cuadrados ponderados iterados, matrices dispersas y Cholesky (sin invertir), número de condición revisado,
  recencia `0.5^(partidos atrás / vida media)`; Poisson o binomial negativa según el log loss en datos no vistos, con la
  dispersión de toda la muestra; si casi empatan, el más simple; si falta un dato, el modelo más simple, y se dice en el
  dossier; menos de 15 partidos, sin probabilidad (jugadores).
- Versión corta: solo las familias que mejoran. Tiros, tiros a puerta y córners por equipo; tiros y tiros a puerta por
  jugador. Goles, ganador, faltas y tarjetas quedan como están. PCA y NMF, para después.

## 2. Lo medido con el prototipo (158 partidos ya jugados, cada uno solo con datos anteriores)

Los números del código final están en `docs/superpowers/reports/2026-12-22-seccion2-antes-despues.md`.

Error Brier en líneas, menos es mejor. Entre corchetes, intervalo 90 % por remuestreo de partidos.

| Mercado | Hoy | Solo los últimos 20 de los dos equipos | Con todos los partidos guardados |
|---|---|---|---|
| Tiros por equipo | 0.2082 | 0.1959, −0.0123 [−0.0184, −0.0063] | 0.1964 |
| Tiros a puerta por equipo | 0.2211 | 0.2163, −0.0048 [−0.0090, −0.0006] | 0.2149 |
| Córners por equipo | 0.2291 | 0.2222, −0.0069 [−0.0117, −0.0023] | 0.2193 |
| Tiros 1T / 2T | 0.2148 / 0.2320 | 0.2040 / 0.2202 | — |
| A puerta 1T / 2T | 0.2259 / 0.2421 | 0.2168 / 0.2297 | — |
| Córners 1T / 2T | 0.2247 / 0.2334 | 0.2256 / 0.2232 | — |
| Jugador, 1+ a puerta | 0.1509 | 0.1490, −0.0019 [−0.0028, −0.0011] | 0.1486 |

- Vida media 6, 8, 12, 20 y 24, freno 8, 15, 25 y 40, y 20 o 40 partidos: diferencias mínimas. Se quedan 12, 25 y lo que el
  usuario elija en «Últimos N partidos».
- Totales del partido: local y visitante se mueven al revés (correlación de residuos −0.35 en tiros). Sumarlos como
  independientes empeora el total de tiros (0.1944 a 0.1998); con Poisson para el total empata.
- Mitades: total del motor por la parte típica del 1T gana a ajustar cada mitad por separado, y 1T + 2T suma el total.
- Jugadores: la fórmula de hoy (tasa acercada a su posición × factor del rival) con vida media 12 y peso por minutos
  ponderados empata con la regresión por jugador. Binomial negativa por posición empata con Poisson en 1+, 2+ y 3+.
- Fuera de liga solo hay 17 partidos: tiros y córners bajan, a puerta sube +0.0141 [+0.0024, +0.0250]. Sin prueba.

## 3. Alternativas

| Opción | Costo | Decisión |
|---|---|---|
| A. Motor con todos los partidos guardados | Mejor en córners; exige compartir datos de toda la liga con la nube y una tabla nueva | No: complejidad que el usuario no quiere, para una mejora pequeña |
| B. Regresión con los últimos partidos de los dos equipos y tres valores típicos por mercado | Sin datos nuevos: usa la muestra que el análisis ya carga | **Elegida** |
| C. Ajustar los promedios de hoy (vida media, freno) sin regresión | La más simple; sin efecto de rivales pierde una tercera parte de la mejora en tiros | No para equipos; sí para jugadores, donde empata |

## 4. Decisiones

- **Filas**: cada partido de las dos muestras da dos filas (quién ataca, contra quién, sede, dato). Un partido entre los
  dos equipos cuenta una vez. Efectos de ataque y defensa para cada equipo que aparece, con el mismo freno.
- **Valores típicos** en `config/sports/football.toml`, medidos con los partidos de liga guardados: una ventaja de local
  (0.21) y una parte del 1T (0.455) para las tres familias, y la dispersión por equipo en partido completo, 1T y 2T. La
  ventaja de local entra fija, como exposición: con tan pocos partidos no se puede estimar en cada análisis.
- **Distribución**: Poisson o binomial negativa según el log loss de predicciones hechas solo con datos anteriores
  (`tools/count_engine_check.py`); la negativa solo si gana por más de un error estándar. El total
  del partido es siempre Poisson.
- **Intervalo P05–P95**: el mismo remuestreo de partidos de la app, en su forma lineal (cuánto mueve cada partido la
  estimación, con el factor de Cholesky). La incertidumbre completa de la regresión daba bandas 2,4 veces más anchas y
  cambiaba el significado de los filtros. Las demás familias conservan su intervalo, número por número.
- **Cuándo se usa**: partidos de liga nacional, con 8 o más partidos con el dato por equipo. Si no, el promedio ponderado
  de hoy, y el paquete dice cuál se usó y por qué.
- **Jugadores**: tiros y tiros a puerta con vida media 12 y freno de 270 minutos sobre minutos ponderados; factor del rival
  = lo que el motor espera hoy / media propia. Mercados nuevos: 1+, 2+ y 3+ remates. Mínimo 15 partidos, como hoy.
- **«Promedio simple»** (segunda opinión de los filtros) sigue sin motor, para que sea una opinión distinta.
- **Versión** `futbol-v7`: cambian probabilidades, y el conteo de 200 partidos empieza de nuevo. Lo registrado con versiones
  anteriores no cuenta para decir que córners, remates, tiros a puerta o jugadores superan al mercado (`evidence_since`).

## 5. Fuera de alcance

Estilo de equipo (PCA), zonas de tiro (NMF), binomial de tiros a puerta sobre tiros, marcador al descanso (sección 4), NBA y
NHL. La regresión queda en `core/` para que NBA y NHL la usen después.

## 6. Qué no promete

No está probado que gane a la casa: no hay cuotas pasadas de tiros ni de jugadores, y de córners solo 30 partidos.
