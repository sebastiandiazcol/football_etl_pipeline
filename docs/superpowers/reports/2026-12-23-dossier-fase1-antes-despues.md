# Sección 10 (dossier), fase 1: antes y después

Fecha: 2026-12-23. Rama `dossier-fase1`, sobre `main` en `ce890dd` (ya con `futbol-v8`); último commit de código `960d76d`. Nada está publicado: lo publica el usuario cuando lo apruebe. «Antes» es el código de `main` sin esta rama; «después», con ella. Los seis archivos de referencia se generaron dos veces, con los mismos datos guardados y sin red.

## 1. Lo primero: no se movió ningún número

La fase es solo de presentación. Se comparó, dato por dato, el `datos_completos.json` de antes con el de después: todo lo que había debe seguir idéntico (tolerancia cero) y solo pueden aparecer campos nuevos. También la columna de cada fila (CON VALOR, CANDIDATA o ninguna), los filtros que falla, si se muestra y por qué no.

| Archivo | Datos comparados | Idénticos | Cambiados | Faltan | Campos nuevos | Filas | Columna y filtros de cada fila |
|---|---|---|---|---|---|---|---|
| Fútbol · AC Milan–Como, alineación oficial | 104.120 | 104.120 | 0 | 0 | 6.107 | 490 | idénticos |
| Fútbol · AC Milan–Como, sin alineación publicada | 104.482 | 104.482 | 0 | 0 | 6.107 | 490 | idénticos |
| Fútbol · Inter–Lazio (copa) | 106.919 | 106.919 | 0 | 0 | 6.254 | 503 | idénticos |
| NBA · Wizards–Knicks | 20.107 | 20.107 | 0 | 0 | 1.058 | 88 | idénticos |
| NHL · Flyers–Red Wings, porteros sin confirmar | 14.090 | 14.090 | 0 | 0 | 758 | 63 | idénticos |
| NHL · Flyers–Red Wings, porteros confirmados | 14.000 | 14.000 | 0 | 0 | 758 | 63 | idénticos |

**Resultado: en los seis, cero datos cambiados y cero que falten; cada fila conserva su columna y sus filtros.**

- No se comparan: la versión de la plantilla (pasa de `plantilla-6` a `plantilla-7`, a propósito) y, en fútbol, tres horas de reloj (`generated_at`, `_meta.generated_at` y la hora en que se consultó la fuerza de cada rival), que cambian cada vez que se genera.
- Campos nuevos: `confirm`, `players[].minutes_history`, `players[].minutes_starter`, `players[].minutes_sub`, `scenarios`, `selections[].calc`, `selections[].calc_name`, `selections[].calc_why`, `selections[].min_odds_even`, `selections[].min_odds_value`, `selections[].odds_at`, `selections[].player`, `selections[].ref`, `selections[].team`, `selections[].w_brier_market`, `selections[].w_brier_model`, `selections[].w_family`.
- La misma comparación sobre la base anterior (`480b2b1`, `futbol-v7`), hecha al terminar la primera parte, dio lo mismo: cero cambiados y cero que falten en los seis (`comparacion_fase1.txt`).
- Queda fijado en una prueba: `tests/test_dossier_scope.py` guarda lo que escribe el código de `main` con datos de prueba (fútbol con filas de las tres clases, NBA, NHL sin y con portero confirmado) y falla si un número o una clasificación cambia. Solo admite campos nuevos.

## 2. Lo que ahora dice cada selección

Las doce cosas de la especificación, en cada fila que se puede elegir (CON VALOR, candidatas) y en las de la sección 6:

| Lo pedido | Dónde está en la fila |
|---|---|
| Modelo usado y por qué | columna «Cálculo» (nombre corto) y, sobre la tabla, una línea que dice qué cálculo es y por qué se usó ese |
| Probabilidad | «Modelo» (la del modelo) y «Mezcla» o «Probabilidad (mezcla)» (la que se usa para decidir) |
| Intervalo | «Intervalo 90 %» (antes faltaba en las candidatas) |
| Mercado | «Mercado» (probabilidad de la casa sin su margen) |
| Mezcla | «Mezcla», y «Familia: w (muestra)»: el peso del modelo en esa familia y con cuántas selecciones se midió |
| Cuota y casa | «Cuota» y «Casa» |
| Hora | «Hora»: la de esa cuota, en hora de Colombia (con cuotas guardadas, cada fila la suya) |
| Cuota mínima | CON VALOR y sección 6: la más baja con la que el valor llega a su umbral. Candidatas: 1 ÷ mezcla. El encabezado dice cuál |
| Valor | «Valor»; en candidatas, «Resultado medio por 100» |
| Costo | «Costo» |
| Muestra | «Muestra (partidos)»: los partidos detrás de la probabilidad del modelo |
| (pedido del coordinador) cómo le ha ido a esa familia | «Familia: w (muestra)» dice «por defecto» (sin medir) o «mercado mejor»; una línea nombra las filas de hoy cuya familia no está medida |

Cada fila impresa tiene además un nombre corto en «N.º» (V1, C2, F3: CON VALOR, candidata, sección 6). Con él la citan «Qué confirmar» y los escenarios.

**Candidata, fútbol (AC Milan–Como)** — fila «No hay empate»

| Columna | Antes | Después |
|---|---|---|
| N.º | no estaba | C1 |
| Tramo | 1.30–1.60 | 1.30–1.60 |
| Selección | No hay empate | No hay empate |
| Cuota | 1.30 | 1.30 |
| Casa | BetPlay | BetPlay |
| Hora | no estaba | 19/12 11:13 |
| Probabilidad (mezcla) | 72.6 % | 72.6 % |
| Debe acertar (1 ÷ cuota) | 76.9 % | 76.9 % |
| Resultado medio por 100 | -5.6 | -5.6 |
| Cuota mínima (1 ÷ mezcla) | 1.38 | 1.38 |
| Cálculo | no estaba | goles+xG |
| Modelo | 73.0 % | 73.0 % |
| Intervalo 90 % | no estaba | 71–76 % |
| Muestra (partidos) | no estaba | 20 |
| Mercado | 72.5 % | 72.5 % |
| Familia: w (muestra) | no estaba | ganador: 0.14 (n=449, 155 partidos; mercado mejor) |
| Costo | +5.7 % | +5.7 % |
| Observado total (n) | 85.0 % (40) | 85.0 % (40) |
| Observado sede (n) | 94.7 % (19) | 94.7 % (19) |

**Sección 6, fútbol (AC Milan–Como)** — fila «Gana AC Milan»

| Columna | Antes | Después |
|---|---|---|
| N.º | no estaba | F1 |
| Selección | Gana AC Milan | Gana AC Milan |
| Cuota | 2.55 | 2.55 |
| Casa | BetPlay | BetPlay |
| Hora | no estaba | 19/12 10:13 |
| Columna | ninguna | ninguna |
| Cálculo | no estaba | goles+xG |
| Modelo | 39.9 % | 39.9 % |
| Intervalo 90 % | 26–56 % | 26–56 % |
| Muestra (partidos) | no estaba | 20 |
| Mercado | 37.3 % | 37.3 % |
| Familia: w (muestra) | 0.14 (n=449, 155 partidos) (columna «w (muestra)») | ganador: 0.14 (n=449, 155 partidos; mercado mejor) |
| Mezcla | 37.7 % | 37.7 % |
| Cuota mínima (valor ≥ umbral) | no estaba | 2.79 |
| Observado total (n) | 42.5 % (40) | 42.5 % (40) |
| Observado sede (n) | 57.9 % (19) | 57.9 % (19) |
| Valor | -3.9 % | -3.9 % |
| Valor prom. simple | -7.9 % | -7.9 % |
| Costo | +4.8 % | +4.8 % |
| Resuelto con Opta | sin dato | sin dato |
| Filtro que falla | cuota fuera de rango | cuota fuera de rango |

**Candidata, NBA (Wizards–Knicks), fila de jugador** — fila «Kyshawn George (Washington Wizards) · puntos más de 14.5»

| Columna | Antes | Después |
|---|---|---|
| N.º | no estaba | C4 |
| Tramo | 1.65–2.35 | 1.65–2.35 |
| Selección | Kyshawn George (Washington Wizards) · puntos más de 14.5 | Kyshawn George (Washington Wizards) · puntos más de 14.5 |
| Cuota | 1.90 | 1.90 |
| Casa | Rushbet | Rushbet |
| Hora | no estaba | 18/12 16:04 |
| Probabilidad (mezcla) | 50.6 % | 50.6 % |
| Debe acertar (1 ÷ cuota) | 52.6 % | 52.6 % |
| Resultado medio por 100 | -3.8 | -3.8 |
| Cuota mínima (1 ÷ mezcla) | 1.97 | 1.97 |
| Cálculo | no estaba | jugador |
| Modelo | 59.6 % | 59.6 % |
| Intervalo 90 % | no estaba | 43–75 % |
| Muestra (partidos) | no estaba | 15 |
| Mercado | 49.1 % | 49.1 % |
| Familia: w (muestra) | no estaba | jugadores: 0.15 (n=0, 0 partidos, por defecto) |
| Costo | +6.8 % | +6.8 % |
| Observado total (n) | 51.9 % (27) | 51.9 % (27) |
| Observado sede (n) | 50.0 % (12) | 50.0 % (12) |

**Candidata, NHL (Flyers–Red Wings, porteros confirmados)** — fila «Ganador · Philadelphia Flyers (Con prórroga y penaltis)»

| Columna | Antes | Después |
|---|---|---|
| N.º | no estaba | C1 |
| Tramo | 1.30–1.60 | 1.30–1.60 |
| Selección | Ganador · Philadelphia Flyers (Con prórroga y penaltis) | Ganador · Philadelphia Flyers (Con prórroga y penaltis) |
| Cuota | 1.60 | 1.60 |
| Casa | BetPlay | BetPlay |
| Hora | no estaba | 18/12 16:04 |
| Probabilidad (mezcla) | 60.4 % | 60.4 % |
| Debe acertar (1 ÷ cuota) | 62.5 % | 62.5 % |
| Resultado medio por 100 | -3.3 | -3.3 |
| Cuota mínima (1 ÷ mezcla) | 1.65 | 1.65 |
| Cálculo | no estaba | equipo+portero |
| Modelo | 61.2 % | 61.2 % |
| Intervalo 90 % | no estaba | 49–73 % |
| Muestra (partidos) | no estaba | 34 |
| Mercado | 60.4 % | 60.4 % |
| Familia: w (muestra) | no estaba | ganador: 0.05 (n=308, 308 partidos; mercado mejor) |
| Costo | +3.4 % | +3.4 % |
| Observado total (n) | 50.0 % (70) | 50.0 % (70) |
| Observado sede (n) | 51.5 % (33) | 51.5 % (33) |

**CON VALOR.** Ninguno de los seis archivos reales tiene filas CON VALOR, así que no hay fila real que enseñar. Esta es la de los datos inventados de la prueba (`tests/test_dossier_scope.py`), con las columnas que tendría:

| Columna | Valor (datos de prueba) |
|---|---|
| N.º | V1 |
| Selección | Gana Sur |
| Cuota | 2.80 |
| Casa | BetPlay |
| Hora | 06/12 09:30 |
| Columna | CON VALOR |
| Cálculo | goles+xG |
| Modelo | 40.0 % |
| Intervalo 90 % | 37–45 % |
| Muestra (partidos) | 20 |
| Mercado | 35.5 % |
| Familia: w (muestra) | ganador: 0.50 (n=260, 40 partidos; modelo igual o mejor) |
| Mezcla | 37.8 % |
| Cuota mínima (valor ≥ umbral) | 2.79 |
| Observado total (n) | 60.0 % (20) |
| Observado sede (n) | 60.0 % (10) |
| Valor | +5.7 % |
| Valor prom. simple | +4.3 % |
| Costo | +0.6 % |
| Resuelto con Opta | sin dato |
| Por qué no CON VALOR | — |

Líneas nuevas sobre las tablas (reales, AC Milan–Como):

> «Hora» = la de esa cuota (Colombia) · «Cálculo» = con qué se calculó «Modelo» (abajo, cuál es y por qué) · «Muestra» = partidos detrás de «Modelo» · «Familia: w (muestra)» = historial de esa familia de mercado contra la casa, sin separar periodos («por defecto» = sin medir o con pocas selecciones; «mercado mejor» = la casa acertó más) · Cuota mínima: en CON VALOR y sección 6, la más baja con la que el valor llega a su umbral (3 %; 5 % si paga más de 2.35 en ganador, empate, hándicap o total), sin contar otros filtros; en candidatas, 1 ÷ mezcla · en candidatas, valor = «Resultado medio por 100».

> Cálculos de las filas de hoy: **goles+xG** = goles esperados de cada equipo con sus goles y su xG recientes (hay xG suficiente) · **goles 1T**, **goles 2T** = los goles esperados del partido por la parte típica de cada mitad (1T 44 %, 2T 56 %), la misma para los dos equipos (entre equipos esa parte no se distingue del azar) · **regresión** = regresión con los partidos de los dos equipos (partido de liga con datos suficientes).

> Familias sin medir en las filas de hoy (w por defecto): hándicap (n=34): C3, F2, F8, F19 y F20; córners (n=32): C6, F11, F12, F14, F15 y F17; total por equipo (n=0): F18.

## 3. «Qué confirmar»: un partido real por deporte

Va dentro de la sección 5, después de las candidatas. Cada punto dice qué debe cumplirse, dónde se comprueba, a qué filas afecta y qué les pasa si no se cumple. Un punto que no toca ninguna fila impresa no se escribe.

**Fútbol — AC Milan–Como, sin alineación publicada**

| Qué confirmar | Dónde | Selecciones que afecta | Si no se cumple |
|---|---|---|---|
| Que la casa siga pagando al menos la «Cuota mínima» de la fila (cuotas del archivo: entre 19/12 10:13 y 19/12 11:13) | en la casa de la fila (BetPlay), justo antes de apostar | C1–C6 | Candidata: pierde de media, y más cuanto más baje (ya pasa en las de «Resultado medio» negativo) |
| Que la alineación oficial no deje fuera a un titular habitual (hoy: sin publicar) | 365Scores o las cuentas oficiales de los equipos, poco antes del inicio; después vuelve a exportar | C1–C6 | si falta uno que no estaba de baja: se descartan las selecciones a las que la ausencia perjudica; a las demás no les sube la probabilidad |
| Que otra casa con precios propios no dé bastante menos probabilidad (el archivo solo trae un proveedor: Rushbet y BetPlay son Kambi) | cualquier casa que no use Kambi | C1–C6 | baja la confianza |

**NBA — Wizards–Knicks**

| Qué confirmar | Dónde | Selecciones que afecta | Si no se cumple |
|---|---|---|---|
| Que la casa siga pagando al menos la «Cuota mínima» de la fila (cuotas del archivo: 18/12 16:04) | en la casa de la fila (BetPlay o Rushbet), justo antes de apostar | C1–C4 | Candidata: pierde de media, y más cuanto más baje (ya pasa en las de «Resultado medio» negativo) |
| Que la alineación oficial no deje fuera a un titular habitual (hoy: sin publicar; bajas ya informadas: 3 de Washington Wizards, 2 de New York Knicks, sección 4) | 365Scores o las cuentas oficiales de los equipos, poco antes del inicio; después vuelve a exportar | C1–C4 | si falta uno que no estaba de baja: se descartan las selecciones de jugadores de su equipo (el archivo no trae el escenario «falta un compañero») y las de equipo a las que la ausencia perjudica; a las demás no les sube la probabilidad |
| Que sea titular y juegue los minutos que espera el archivo: Trae Young (Washington Wizards, 34 min), Kyshawn George (Washington Wizards, 33 min) | alineación oficial y parte de lesiones de su equipo | C3 (Trae Young (Washington Wizards) · asistencias más de 8.5) y C4 (Kyshawn George (Washington Wizards) · puntos más de 14.5) | si no es titular o tiene los minutos limitados, su selección se descarta |
| Que jueguen los que están en duda: Anthony Davis (Washington Wizards); Miles McBride (New York Knicks) | parte médico del equipo o prensa del día | C1–C4 | si uno no juega: se descartan las selecciones de jugadores de su equipo (el archivo no trae el escenario «falta un compañero») y las de equipo a las que la ausencia perjudica; a las demás no les sube la probabilidad |
| Que ninguna noticia explique por qué el modelo está a más de 8 puntos del mercado | noticias de los dos equipos de las últimas 48 horas | C3 (Trae Young (Washington Wizards) · asistencias más de 8.5) y C4 (Kyshawn George (Washington Wizards) · puntos más de 14.5) | si una noticia lo explica, la casa ya la tiene en el precio y el modelo no: se descarta. Sin noticia, lo más probable es un error del modelo: confianza baja |

**NHL — Flyers–Red Wings, porteros confirmados**

| Qué confirmar | Dónde | Selecciones que afecta | Si no se cumple |
|---|---|---|---|
| Que la casa siga pagando al menos la «Cuota mínima» de la fila (cuotas del archivo: 18/12 16:04) | en la casa de la fila (BetPlay o Rushbet), justo antes de apostar | C1–C5 | Candidata: pierde de media, y más cuanto más baje (ya pasa en las de «Resultado medio» negativo) |
| Que sigan de titulares Joseph Woll (Philadelphia Flyers) y John Gibson (Detroit Red Wings) | alineación oficial o calentamiento, poco antes del inicio | C1–C5 | si cambia un portero: C1–C3 pasan a la columna de esa pareja en «Escenarios por portero» (si la pareja no está en la tabla, se descartan); el resto no cambia: el cálculo de jugadores no usa el portero |
| Que la alineación oficial no deje fuera a un titular habitual (hoy: sin publicar; bajas ya informadas: 2 de Philadelphia Flyers, 3 de Detroit Red Wings, sección 4) | 365Scores o las cuentas oficiales de los equipos, poco antes del inicio; después vuelve a exportar | C1–C5 | si falta uno que no estaba de baja: se descartan las selecciones de jugadores de su equipo (el archivo no trae el escenario «falta un compañero») y las de equipo a las que la ausencia perjudica; a las demás no les sube la probabilidad |
| Que sea titular y juegue los minutos que espera el archivo: Justin Faulk (Detroit Red Wings, 22 min), Moritz Seider (Detroit Red Wings, 26 min) | alineación oficial y parte de lesiones de su equipo | C4 (Justin Faulk (Detroit Red Wings) · tiros a puerta más de 1.5) y C5 (Moritz Seider (Detroit Red Wings) · tiros a puerta más de 1.5) | si no es titular o tiene los minutos limitados, su selección se descarta |
| Que ninguna noticia explique por qué el modelo está a más de 8 puntos del mercado | noticias de los dos equipos de las últimas 48 horas | C4 (Justin Faulk (Detroit Red Wings) · tiros a puerta más de 1.5) y C5 (Moritz Seider (Detroit Red Wings) · tiros a puerta más de 1.5) | si una noticia lo explica, la casa ya la tiene en el precio y el modelo no: se descarta. Sin noticia, lo más probable es un error del modelo: confianza baja |

**NHL — el mismo partido con los porteros sin confirmar**

| Qué confirmar | Dónde | Selecciones que afecta | Si no se cumple |
|---|---|---|---|
| Que se confirme el portero titular de Philadelphia Flyers y de Detroit Red Wings | Daily Faceoff o la alineación de 365Scores, el día del partido; después vuelve a exportar | F1–F20 | sin portero confirmado no hay selección; confirmado, estas filas se evalúan con su efecto. «Escenarios por portero» dice cómo quedaría F1–F3 y F6 con cada pareja; cuando se confirme, vuelve a exportar |

## 4. Escenarios que ya se pueden calcular (segunda parte)

Números nuevos; ninguno de los que había cambia (está dentro de la comparación de la sección 1).

**NHL, «cada portero».** Las filas de equipo impresas se calculan otra vez con cada pareja de porteros que puede salir (el de hoy y el de más titularidades de cada equipo). Es el mismo cálculo y los mismos filtros del archivo, con el portero cambiado: la columna de hoy repite la fila impresa (diferencia 0 en el archivo real) y cualquier otra dice lo que diría el archivo exportado con esa pareja confirmada (probado en `tests/test_goalie_scenarios.py`). Con un portero sin confirmar el archivo sigue sin selecciones.

### Escenarios por portero

Las filas de equipo de arriba, calculadas otra vez con cada pareja de porteros que puede salir (el de hoy y el de más titularidades de cada equipo): mismo cálculo y mismos filtros, solo cambia el portero. Si el titular cambia, vale la columna de esa pareja; si la pareja no está, la fila se descarta. Las filas de jugadores no cambian: su cálculo no usa el portero.

| Escenario | Portero de Philadelphia Flyers (factor de goles en contra) | Portero de Detroit Red Wings (factor) | Goles esperados de Philadelphia Flyers | Goles esperados de Detroit Red Wings |
|---|---|---|---|---|
| P1 (hoy) | Joseph Woll (0.992) | John Gibson (1.022) | 3.00 | 2.35 |
| P2 | Joseph Woll (0.992) | Daniil Tarasov (0.984) | 2.89 | 2.35 |
| P3 | Dan Vladar (1.012) | John Gibson (1.022) | 3.00 | 2.39 |
| P4 | Dan Vladar (1.012) | Daniil Tarasov (0.984) | 2.89 | 2.39 |

Celda: modelo → mezcla · cuota mínima · columna que tendría la fila con esa pareja. Cuota mínima: en CON VALOR, la más baja con la que el valor llega a su umbral; en las demás, 1 ÷ mezcla. «ninguna» = no pasaría, con el filtro que falla.

| N.º | Selección | Cuota | P1 (hoy) | P2 | P3 | P4 |
|---|---|---|---|---|---|---|
| C1 | Ganador · Philadelphia Flyers (Con prórroga y penaltis) | 1.60 | 61.2 % → 60.4 % · 1.65 · CANDIDATA | 59.6 % → 60.3 % · 1.66 · CANDIDATA | 60.5 % → 60.4 % · 1.66 · CANDIDATA | 58.8 % → 60.3 % · 1.66 · CANDIDATA |
| C2 | Hándicap · Detroit Red Wings 1.5 (Con prórroga y penaltis) | 1.54 | 67.4 % → 62.2 % · 1.61 · CANDIDATA | 69.3 % → 62.4 % · 1.60 · CANDIDATA | 68.0 % → 62.3 % · 1.61 · CANDIDATA | 69.9 % → 62.5 % · 1.60 · CANDIDATA |
| C3 | 1X2 · Philadelphia Flyers (60 minutos (sin prórroga)) | 1.95 | 48.8 % → 49.0 % · 2.04 · CANDIDATA | 46.9 % → 48.9 % · 2.05 · CANDIDATA | 48.0 % → 48.9 % · 2.04 · CANDIDATA | 46.1 % → 48.8 % · 2.05 · CANDIDATA |

**Fútbol, «titular, suplente».** Cada jugador lleva sus tres bases de minutos y sus probabilidades con cada una, con las tasas, el ajuste por rival y la cuenta de siempre. La tabla sale en la sección 9 solo mientras la alineación no es oficial (con alineación oficial, quién sale ya es un hecho y el archivo usa esa base) y para cinco jugadores con cuota; los demás están en `datos_completos.json`.

### Escenarios por jugador: titular / suplente / sin alineación publicada

Jugadores con cuota hoy (hasta 5) sin alineación oficial. Celdas: titular/suplente/sin alineación (minutos esperados; lo demás, probabilidad en %). Mismas tasas y ajuste por rival de la tabla de arriba: solo cambian los minutos. «Hoy» = la base que usa el archivo. Con la alineación oficial vale la que corresponda; si no es convocado, se descarta.

| Jugador | Hoy | Minutos | Marca | 1+ remates | 2+ remates | 3+ remates | 1+ tiros a puerta | 2+ tiros a puerta | 1+ faltas | 2+ faltas | Recibe tarjeta |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Koni De Winter (AC Milan) | sin alineación | 84/35/84 | 1/0/1 | — | — | — | 3/1/3 | — | 68/38/68 | 31/8/31 | 25/11/25 |
| Gonçalo Ramos (AC Milan) | sin alineación | 78/14/78 | 18/4/18 | — | 57/5/57 | 30/1/30 | 45/10/45 | 12/1/12 | 81/25/81 | 49/3/49 | 17/3/17 |
| Jacobo Ramón (Como) | sin alineación | 90/29/76 | 14/5/12 | 66/30/60 | 29/5/23 | 10/1/6 | 28/10/24 | — | 63/28/57 | 27/4/21 | 10/3/8 |
| Diego Moreira (AC Milan) | sin alineación | 90/22/75 | 15/4/12 | 89/41/84 | 65/10/56 | 38/2/29 | 57/18/51 | 21/2/16 | 48/14/42 | 14/1/10 | 19/5/16 |
| Lucas Da Cunha (Como) | sin alineación | 86/24/75 | 12/4/11 | 75/32/70 | 40/6/34 | 16/1/12 | 42/14/38 | 11/1/8 | 60/23/55 | 24/3/19 | 15/4/13 |

**Lo que no se imprime, porque hoy no hay modelo que lo calcule:**

- «Falta un compañero», en los tres deportes: el ajuste por bajas está apagado. «Qué confirmar» lo dice en la fila («el archivo no trae el escenario “falta un compañero”») y por eso una ausencia descarta. El sitio para engancharlo ya existe (`core/confirm.py`, `Facts` y `_without`; clave `scenarios` del JSON).
- NBA: ningún escenario (ni titular o suplente, ni compañero ausente). El prompt de NBA lo dice.
- Lo que permitiría cada motor nuevo de las otras ramas (leído en el inventario, no conectado aquí): el de jugadores de NBA reparte los minutos de los ausentes entre los presentes (un escenario por ausencia); el de patinadores de NHL acepta otros goles esperados (un escenario por portero también para jugadores); el de equipos de NHL da las atajadas con cada portero; el de faltas y tarjetas de fútbol distingue titular, suplente y sin alineación.

## 5. El prompt nuevo

Mismo orden y mismos pasos (CONTEXTO, PASOS 1 a 9). Las cinco frases de la especificación y dónde quedaron:

| Especificación | En el prompt |
|---|---|
| «Busca noticias de 48 horas con fuente y hora» | paso 3: «Busca noticias de las últimas 48 horas en fuentes oficiales y prensa, cada una con su fuente y su hora» |
| «Un hecho cambia de escenario o descarta; una opinión solo baja la confianza» | paso 3: un hecho confirmado que va contra una selección «la pasa al escenario que el archivo dé para ese hecho; si no lo trae, la descarta»; una opinión «solo baja la confianza» |
| «No inventa probabilidades» | paso 4: «Usa solo las probabilidades del archivo: no calcules ni estimes otras y no corrijas las que trae»; y la última línea |
| «Compara la cuota actual con la mínima» | paso 2: «Abre la casa y compara la cuota de ahora de cada fila con su “Cuota mínima”» |
| «Si no hay valor: “no apostar”» | paso 6: si CON VALOR está vacía, la primera frase sobre apuestas es «Hoy no hay apuesta con valor: no apostar»; las candidatas se ofrecen después como lo que son, sin valor, solo entretenimiento |

También se corrigió: «máximo 2 por tramo» (se imprimían 3; ahora se lee de la configuración), el contexto de fútbol que salía en los archivos de NBA y NHL (ahora hay un prompt por deporte) y la orden de no mirar la sección 6 (ahora: «no es para elegir»).

**Prompt de fútbol, completo** (6.283 bytes; el publicado tenía 4.659):

```text
Actúa como analista de apuestas escéptico. Analiza solo este partido.

CONTEXTO
- Reparto del trabajo: el archivo pone la estadística; tú pones lo que pasa
  fuera de ella (noticias, clima, contexto) y das un veredicto. No rediseñes el modelo.
- De dónde sale cada dato y de cuándo es: tabla al final de la sección 2.
- Las probabilidades salen de los partidos recientes de cada equipo: lo más
  nuevo pesa más. Pesan menos los partidos con roja temprana, tiempo extra o de
  competición menor.
- Los remates, tiros a puerta y córners de equipo en partidos de liga
  salen de una regresión con los partidos de los dos equipos: ahí la roja
  temprana y el tiempo extra cuentan completos y la recencia es fija. La tabla
  al final de la sección 2 dice qué cálculo se usó hoy y por qué.
- Cada fila de la sección 5 dice con qué se calculó ("Cálculo", explicado bajo
  las reglas), con cuántos partidos ("Muestra") y cómo le ha ido a su familia
  de mercado contra la casa ("Familia: w (muestra)"): "por defecto" = sin
  medir; "mercado mejor" = la casa acertó más. En esas filas el número del
  modelo es el menos probado: dilo como riesgo.
- El archivo NO sabe: noticias de última hora, clima, estado de la cancha,
  rotaciones anunciadas, motivación, problemas internos ni cambio de técnico.
- CON VALOR = posible ventaja. Que salga vacía es normal y correcto: ese día no
  hay apuesta con valor.
- CANDIDATA = solo diversión, sin valor: lo que menos pierde en cada tramo de
  cuota. A la larga deja lo que dice "Resultado medio por 100". Que sea
  probable no la hace rentable. Dos candidatas pueden ir en sentidos
  contrarios: no elijas ambas.
- La sección 6 no es para elegir: muestra qué quedó a un filtro y cuál. No
  busques alternativas ahí ni entre las que fallan filtros.
- "Qué confirmar" (sección 5): lo que debe cumplirse fuera del archivo, a qué
  filas afecta (V = CON VALOR, C = candidata, F = sección 6) y qué les pasa si
  no se cumple.
- mezcla = w × modelo + (1 − w) × mercado. valor = mezcla × cuota − 1.
- "Cuota mínima" de una fila: en CON VALOR, la más baja con la que conserva su
  valor; en candidatas, 1 ÷ mezcla (por debajo pierde de media).
- La tabla de w y Brier de la sección 5 sale de una prueba histórica con el
  modelo actual, más lo ya liquidado. Si el Brier del modelo es mayor que el
  del mercado, en esa familia el mercado acierta más. El historial por versión
  solo cuenta lo publicado por la app.
- Peso de un partido = fecha × sede × competición × atípico (en la regresión:
  fecha × competición, y la sede entra como ventaja de local). El descuento
  por rival de división inferior ya está incluido.
- Reglas fijadas a propósito: las goleadas se marcan pero cuentan completas
  (restarles peso empeoró el pronóstico en 69 455 partidos); árbitro con menos
  de 10 partidos = 1.00; menos de 15 partidos de muestra = sin probabilidad;
  la sección 4 dice si las bajas entran al modelo.
- "Informativo" = no entra al modelo. "Sin dato" no es 0.
- Rushbet y BetPlay son un solo proveedor. bwin es otro.
- Las tablas están recortadas; lo demás está en datos_completos.json. Si no lo
  tienes, dilo; no supongas que falta el dato.

PASOS
1. Si la calidad es BAJA o el partido empezó: NO APOSTAR.
2. Abre la casa y compara la cuota de ahora de cada fila con su "Cuota
   mínima". Las del archivo llevan su hora (columna "Hora", Colombia): si son
   viejas o la consulta falló, vale la de ahora. Si no puedes verla, pídela o
   condiciona el veredicto ("solo si paga X o más").
3. Busca noticias de las últimas 48 horas en fuentes oficiales y prensa, cada
   una con su fuente y su hora. Empieza por "Qué confirmar" y sigue con lo que
   el archivo no sabe: bajas y alineación, rotación por calendario, técnico,
   motivación y, si es al aire libre, lluvia y viento.
   Para cada hallazgo di a qué selección afecta, en qué sentido, y si es
   anterior a la hora de su cuota (entonces es probable que el precio ya lo
   incluya). Si no encuentras nada, dilo.
   Hecho confirmado (baja, titular, sede, aplazamiento): si va contra una
   selección o cambia lo que supone, la pasa al escenario que el archivo dé
   para ese hecho; si no lo trae, la descarta. Si la favorece, no cambia nada.
   Opinión o declaración (estado del césped, ánimo, motivación) solo baja la
   confianza: no la descarta ni favorece a la contraria.
4. Usa solo las probabilidades del archivo: no calcules ni estimes otras y no
   corrijas las que trae. Parte solo de CON VALOR y CANDIDATA. Las noticias
   cambian de escenario, descartan o bajan la confianza;
   nunca suben una probabilidad.
5. Comprueba mezcla, valor y costo. Un costo muy negativo (el mercado supera
   por más de 3 % a 1/cuota) es un error de datos: descarta esa fila.
6. Si CON VALOR está vacía o ninguna de sus filas queda en pie, tu primera
   frase sobre apuestas es "Hoy no hay apuesta con valor: no apostar". Luego,
   un veredicto por selección:
   VALE LA PENA = está en CON VALOR, sin hechos en contra, y la casa paga ahora
   al menos su cuota mínima.
   NO APOSTAR = CON VALOR que ahora paga menos que su cuota mínima; un hecho
   confirmado en contra; datos que faltan o cuotas viejas sin confirmar.
   SOLO DIVERSIÓN = CANDIDATA sin hechos en contra. Es una apuesta sin valor,
   solo de entretenimiento: la que menos pierde de su tramo de cuota.
   Si falta la alineación oficial, dilo y qué cambiaría.
7. Ordena las que queden: primero las VALE LA PENA; de las candidatas, di cuál
   es la que menos pierde de cada tramo de cuota y por qué: probabilidad,
   cuota, cuánto debe acertar, resultado medio, cálculo y familia (riesgo),
   cuota mínima y qué la anularía. Máximo 3 por tramo.
   Combinadas: solo si te las piden, máximo 2 selecciones, de partidos
   distintos y del tramo más bajo. Da la probabilidad conjunta (producto de
   las mezclas) y el resultado medio (esa probabilidad × cuota total − 1).
8. REGISTRO: fecha | partido | selección | cuota | mezcla | veredicto.
9. Al final, "Posibles errores del archivo", máximo 3. Separa lo comprobado de
   lo que es hipótesis.
No inventes datos ni probabilidades, no propongas montos y no fuerces una apuesta.
```

**NBA** (5.995 bytes): las mismas reglas; estas son las líneas que no están en el de fútbol (el texto completo lo imprime `python -c "from core import template; print(template.prompt('nba'))"`):

```text
...
  fuera de ella (noticias y contexto) y das un veredicto. No rediseñes el modelo.
...
- Las probabilidades de equipo salen de los partidos de esta temporada de cada
  equipo, acercados al promedio de la liga: lo más nuevo pesa más. Las de
  jugador, de lo que produce por minuto en sus últimos partidos por los
  minutos que se esperan hoy (sección 9).
- EN PRUEBA: el método aún no se ha medido contra la casa (sección 3).
...
- El archivo NO sabe: noticias de última hora, descansos y minutos limitados
  anunciados, traspasos, motivación, problemas internos ni cambio de
  entrenador.
...
- Este archivo no trae escenarios (qué pasa si un jugador no sale o falta un
  compañero): un hecho así descarta la selección.
...
- Reglas fijadas a propósito: menos de 15 partidos de muestra = sin
  probabilidad; los partidos atípicos se marcan y cuentan completos; un jugador
  en duda no cuenta como ausencia; la sección 4 dice si las bajas entran al
  modelo.
...
   el archivo no sabe: bajas y quinteto titular, descansos y minutos
   limitados, traspasos y entrenador.
...
   Hecho confirmado (baja, titular, descanso, aplazamiento): si va contra una
...
   Opinión o declaración (ánimo, motivación, pronósticos de prensa) solo baja la
```

**NHL** (6.266 bytes): las mismas reglas; estas son las líneas que no están en el de fútbol (el texto completo lo imprime `python -c "from core import template; print(template.prompt('nhl'))"`):

```text
...
  fuera de ella (noticias y contexto) y das un veredicto. No rediseñes el modelo.
...
- Las probabilidades de equipo salen de los partidos de esta temporada de cada
  equipo, acercados al promedio de la liga: lo más nuevo pesa más. Las de
  jugador, de lo que produce por minuto en sus últimos partidos por los
  minutos que se esperan hoy (sección 9).
- EN PRUEBA: el método aún no se ha medido contra la casa (sección 3).
- Los goles en contra se ajustan con el portero titular solo si está
  confirmado; sin portero titular confirmado no hay selecciones (sección 4).
...
- El archivo NO sabe: noticias de última hora, descansos y minutos limitados
  anunciados, traspasos, motivación, problemas internos ni cambio de
  entrenador.
...
- "Escenarios por portero" (sección 5): cada fila de equipo con cada pareja de
  porteros que puede salir. Si cambia el titular, vale la columna de esa
  pareja. No hay escenarios de jugadores (no sale, falta un compañero): esos
  hechos descartan.
...
- Reglas fijadas a propósito: menos de 15 partidos de muestra = sin
  probabilidad; los partidos atípicos se marcan y cuentan completos; un jugador
  en duda no cuenta como ausencia; la sección 4 dice si las bajas entran al
  modelo.
...
   el archivo no sabe: bajas y líneas, descansos, traspasos y
   entrenador. Confirma los porteros titulares.
...
   Hecho confirmado (baja, titular, portero, aplazamiento): si va contra una
...
   Opinión o declaración (ánimo, motivación, pronósticos de prensa) solo baja la
```

## 6. Lo que cuesta

| Archivo | Bytes antes | Bytes después | Jugadores en la sección 9, antes | Después |
|---|---|---|---|---|
| Fútbol · AC Milan–Como, alineación oficial | 59.104 | 59.255 | 40 de 55 | 20 de 55 |
| Fútbol · AC Milan–Como, sin alineación publicada | 57.577 | 59.494 | 40 de 67 | 20 de 67 |
| Fútbol · Inter–Lazio (copa) | 58.298 | 59.963 | 25 de 55 | 10 de 55 |
| NBA · Wizards–Knicks | 39.917 | 44.750 | todos | todos |
| NHL · Flyers–Red Wings, porteros sin confirmar | 39.998 | 46.670 | todos | todos |
| NHL · Flyers–Red Wings, porteros confirmados | 42.223 | 49.913 | todos | todos |

- **Fútbol.** Lo añadido (columnas, leyenda, «Qué confirmar» y prompt, que pasa de 4.659 a 6.283 bytes) ocupa unos 5,5 KB: AC Milan–Como
  con sus 40 jugadores pasa de 59.104 a 64.615 bytes. El resumen de fútbol tiene un tope de 60 KB al que ya llegaba, así que lo que
  entra sale de la tabla de jugadores de la sección 9 (unos 270 bytes por jugador): de 40 a 20 jugadores en AC Milan–Como y de 25 a 10
  en Inter–Lazio. Los que salen son los de menos minutos esperados y siguen en `datos_completos.json`. Para perder los menos posibles,
  el recorte ahora baja de cinco en cinco (antes saltaba 40 → 25 → 15 → 8; con esos saltos habrían quedado 15 y 8). Para conservar los
  jugadores de antes harían falta 64,6 KB en AC Milan–Como, 64,8 KB sin alineación y 64,1 KB en Inter–Lazio.
- **Tabla de escenarios de fútbol.** Solo sale sin alineación oficial y ocupa 1,4 KB: cinco jugadores menos en la sección 9 (25 → 20 en
  el archivo de referencia). Con ocho jugadores en la tabla ocupaba 1,9 KB y dejaba 15 en la sección 9; por eso son cinco.
- **NBA y NHL.** Crecen entre 4,8 y 7,7 KB y quedan lejos de su tope de 60 KB. No pierden nada.
- **Tiempo.** Exportar fútbol: 1,2–1,6 s antes y 2,7–3,8 s después (prueba más tamaños de tabla hasta que cabe). NHL: 8,3 y 10,7 s antes;
  13,9 y 11,6 s después (cada pareja de porteros repite el cálculo de equipo). Una sola medida de cada uno, con la máquina compartida
  con otros procesos: sirven de orden de magnitud, no de comparación fina.

## 7. Límites: lo que no se pudo cumplir o no está probado

1. **«Sube la versión del modelo».** En esta fase solo sube la plantilla, a `plantilla-7` (decisión del coordinador): no cambia ningún
   número, así que no hay motivo para partir el historial por versión. `futbol-v8` viene de otra rama.
2. **«Falta un compañero» y escenarios de NBA.** No hay modelo que los calcule (sección 4). No se imprime nada inventado.
3. **Jugadores de fútbol con cuota: siguen fuera de las tablas de selección** (decisión del coordinador). En AC Milan–Como hay 195 filas
   de jugador con cuota y ninguna se imprime: las 195 fallan a la vez «margen de la casa supuesto (un solo lado)» y «costo > 8 %», así
   que ni siquiera quedan a un solo filtro. La casa solo ofrece un lado de esas apuestas, el margen no se puede medir y se supone un
   10 %; con ese supuesto el costo sale 9,1 % en las 195 y pasa siempre del tope de 8 %. Para imprimirlas hacen falta dos cosas, y
   ninguna está en el dossier: el margen real de esos mercados (lo mide otra rama) en lugar del supuesto, y que con él el costo no
   pase del 8 % (si pasa, seguirán fuera mientras el usuario no decida otro tope para jugadores). El dossier ya está listo: la fila
   lleva jugador, equipo, cálculo y base de minutos, y «Qué confirmar» tiene su punto («Que sea titular…»), enlazado con «Escenarios
   por jugador». Cada fila impresa ocupa unos 270 bytes del tope de 60 KB.
4. **«Cuota mínima» en CON VALOR.** Es la más baja con la que el valor llega a su umbral, con la mezcla del archivo. No mira los otros
   filtros que dependen de la cuota: con mercado 50 % y mezcla 60 % la mínima es 1,72, pero por debajo de 1,84 el costo ya pasa del
   8 %. Además, si la cuota bajó es porque el mercado se movió, y entonces la mezcla tampoco es la del archivo. Propuesta: que sea «la
   más baja con la que la fila sigue siendo CON VALOR», o volver a exportar. No se ha visto en un caso real: ninguno de los seis
   archivos tiene filas CON VALOR.
5. **La tabla CON VALOR solo está probada con datos de prueba**, por lo mismo.
6. **«Familia: w (muestra)» no separa las mitades.** Una fila de primer tiempo comparte familia con las del partido completo (por
   ejemplo «ganador»): su historial es casi todo de partido completo. `core/mixing` no lo calcula por periodo; la propuesta es que lo
   haga. Con `futbol-v7`, la prueba histórica daba en 1X2 de primer tiempo 60 selecciones, error del modelo 0,2324 contra 0,2057 de la
   casa; con `futbol-v8` hay que volver a medirlo.
7. **El orden de las candidatas no se tocó** (mezcla × cuota − 1): sigue subiendo a la fila en la que el modelo más se aleja de la
   casa. Ahora se ve en la fila («Cálculo», «Familia») y hay un punto en «Qué confirmar» para las que están a más de 8 puntos.
8. **Las filas de jugadores de NHL no cambian con el portero**: su cálculo no lo usa. Es un límite del modelo, y la tabla lo dice.
9. **«Qué confirmar» no repite** lo que ya está en alertas y calidad: datos viejos, muestras pequeñas, filas resueltas con Opta.
10. **Hora de la cuota.** En NBA y NHL es la de la consulta (la misma para todas las filas); en fútbol, con cuotas guardadas, la de
    cada precio.
11. **El archivo real de hoy (Olympiacos–AEK) no se pudo regenerar**: esta rama trabajó sin red.

## 8. Decisiones tomadas, y qué cuesta cada una si está mal

| Decisión | Por qué | Si está mal |
|---|---|---|
| Columnas cortas y una leyenda, en vez de una ficha por selección | Es lo que cabe en 60 KB y conserva la plantilla | Para leer el «por qué» hay que mirar la línea de arriba de la tabla |
| Filas con nombre corto (V1, C2, F3) | «Qué confirmar» y los escenarios necesitan citarlas | 3–4 bytes por fila |
| Las candidatas siguen; con CON VALOR vacía la primera frase es «no apostar» | Decisión del coordinador | El lector puede seguir ofreciendo candidatas con demasiado peso |
| Una ausencia es un hecho: descarta las filas a las que perjudica y nunca sube una probabilidad; las de jugadores de ese equipo se descartan | No hay escenario «falta un compañero»; es lo que ya decía la sección 4 | Se descartan más filas de las necesarias |
| «Baja la confianza» queda para opiniones, modelo lejos del mercado sin noticia y un solo proveedor de cuotas | Es la frase de la especificación | Una señal que debería descartar solo resta confianza |
| Las filas de la sección 6 entran en «Qué confirmar» solo cuando lo que falta es su único filtro (portero de NHL) | No se pueden elegir | La lista nombra menos filas |
| Las filas de mitad dicen el reparto que usa hoy el modelo (se lee del modelo: 1T 44 %, 2T 56 %) | El texto anterior describía el reparto de `futbol-v7` | Si el modelo cambia el reparto por otra vía, el texto quedaría viejo |
| El umbral de 8 puntos de «modelo lejos del mercado» es el de MISMO SESGO, usado solo para avisar | No se inventa un umbral nuevo | Avisa de más o de menos; no cambia ninguna columna |
| Un prompt por deporte; `PROMPT` sigue siendo el de fútbol | Los archivos de NBA y NHL traían contexto de fútbol | Tres textos que mantener (salen de una sola plantilla) |
| El recorte de jugadores baja de cinco en cinco; el tope de 60 KB no se toca | Perder los menos posibles sin cambiar un límite publicado | Hasta cinco armados más del resumen (medido: +1,5 a +2,2 s al exportar) |
| NHL: dos porteros por equipo en los escenarios (el de hoy y el de más titularidades) | Cuatro parejas caben en una tabla | Si sale el tercero, la fila se descarta (lo dice la tabla) |
| NHL: cada celda dice también la columna que tendría la fila | Sin eso se podría conservar una fila que el otro portero saca de los filtros | Celdas más largas |
| NHL: en la celda, la cuota mínima es la de su columna (CON VALOR: umbral; el resto: 1 ÷ mezcla) | Una fila puede cambiar de columna con el portero | Dos significados en una tabla, avisados en su leyenda |
| Fútbol: la tabla de jugadores solo sin alineación oficial, cinco jugadores con cuota | Con alineación oficial quién sale ya es un hecho; el archivo no tiene sitio | Quien quiera el escenario con alineación oficial solo lo tiene en el JSON |
| El prompt de fútbol no menciona la tabla de escenarios | 230 bytes más quitaban dos jugadores a Inter–Lazio; la tabla se explica sola | El lector la encuentra al leer la sección 9, no antes |
| El archivo de referencia de la prueba se volvió a escribir con el código de `main` (ce890dd) | La base cambió | Ninguno: contra el anterior solo cambia el último decimal de 99 números de NHL (2,2e-16) |

## 9. Preguntas que solo puede responder el usuario

1. **Tamaño del resumen de fútbol.** ¿Se sube el tope de 60 KB (a unos 66 KB) para conservar los jugadores que la sección 9 mostraba
   antes (40, o 25 en partidos con muchas tablas), o se queda en 60 KB con 20 (10 en esos partidos)?
2. **Cuando falta un titular habitual.** ¿Se descartan solo las selecciones a las que la baja perjudica (como está ahora) o todas las
   del partido?
3. **Escenarios de jugadores de fútbol.** ¿Bastan cinco jugadores y solo mientras la alineación no es oficial?

## 10. Cómo reproducir cada número

Desde la carpeta de la rama, con el prefijo de entorno de la misión (sin red y sin las bases del usuario):

- Archivos de antes: el árbol de `main` se arma aparte con `make_main_tree.py ce890dd <carpeta>` y desde esa carpeta se corre
  `make_dossier_football.py <partido> <stored|no_lineup> <salida> <datos>` (4732585 y 4869616) y
  `make_dossier_us.py <nba|nhl> <partido> <app|goalies_confirmed> <salida> <datos>` (4812569 y 4774905).
- Archivos de después: los mismos dos guiones desde la carpeta de la rama.
- Comparación de la sección 1: `compare_six.py <antes> <después> <salida.txt>` (usa `tools/dossier_compare.py`; sale con error si algo
  cambia o falta). Para un par suelto: `python tools/dossier_compare.py <antes.json> <después.json>`.
- Este informe: `make_report.py`, que lee las tablas de los archivos generados.
- Pruebas: `python -m pytest tests/test_dossier_scope.py tests/test_dossier_rows.py tests/test_confirm.py
  tests/test_template_reader_rules.py tests/test_goalie_scenarios.py tests/test_player_scenarios.py -q`.

Los guiones y los archivos generados están en la carpeta de trabajo de la rama (`out/` y `out/scripts/`), no en el repositorio.
