# Sección 9: cuándo una familia de mercados se gana «CON VALOR» — diseño

Fecha: 2026-12-23. Rama `validacion`. Son módulos nuevos, una herramienta y un informe; nada está conectado a la app y
nada llega a `main` sin la aprobación del usuario. Las mediciones están en
`docs/superpowers/reports/2026-12-23-validacion-medicion.md`.

## 1. Pedido

Sección 9 de la especificación del usuario:

- «Cronológica, sin datos posteriores al inicio de cada partido.»
- «Por familia: partidos, Brier, log loss, calibración, retorno y diferencia contra el cierre, con intervalos por
  bootstrap de partidos completos.»
- «CON VALOR solo en familias que superen al mercado con 200+ selecciones y 30+ partidos. No cambies filtros para
  obtener más apuestas.»
- «Corrige por la cantidad de mercados revisados.»

## 2. Lo que había (código publicado, 480b2b1)

- La regla vive en `core/mixing.py:36-39` (`Weight.beats_market`): la familia pasa si tiene 200+ selecciones, 30+
  partidos y el Brier del modelo es **igual o menor** que el del mercado sobre las mismas filas. No hay intervalo ni
  prueba: un empate pasa y una diferencia de 0.0001 a favor también.
- Los 30 partidos sí cuentan para la etiqueta (entran por `estimated`, `core/mixing.py:96`), aunque el texto del filtro
  solo dice «200+ selecciones» (`core/selection.py:22`).
- Los partidos se suman por día y por fuente (`core/mixing.py:80` y `:91`): un partido que estuviera en la prueba
  histórica y en el registro contaría dos veces. Hoy no hay ninguno repetido.
- La evidencia son dos fuentes sumadas: `config/w_evidence.csv` (prueba histórica contra la última cuota de bwin,
  `tools/market_backtest.py`) y el registro de la app. El archivo guarda sumas por día, no por partido.
- Brier por familia sin intervalo (`analysis/tracking.py:645-659`); log loss y calibración solo globales
  (`analysis/tracking.py:631-640`); retorno sin intervalo (`analysis/tracking.py:595`); diferencia contra el cierre sin
  intervalo (`core/settle.py:240-254`). El único remuestreo de partidos enteros compara dos modelos entre sí, no con el
  mercado (`tools/count_engine_check.py:57-64`).
- Nada corrige por la cantidad de mercados revisados. `sports/dossier.py:785` solo escribe «Mercados revisados: N».
- Cronología: `core/mixing.py:101-111` solo usa evidencia de días anteriores al partido y la prueba histórica calcula
  cada partido con lo anterior (`tools/market_backtest.py:40-120`). Dos reservas: los ajustes del modelo se eligieron
  mirando esta misma temporada, y la prueba usa los partidos anteriores tal como están guardados hoy.

## 3. Alternativas

Los estudios con datos inventados (donde se sabe la verdad) están en `tools/validation_study.py`.

**Cómo decidir si la diferencia con el mercado es azar.** Veces que cada variante da por bueno un modelo que no es
mejor que el mercado, en el peor de seis casos (20 000 repeticiones); debería ser 5 % y 0.5 %:

| Variante | 30 partidos | 60 partidos | 300 partidos | Decisión |
|---|---|---|---|---|
| Percentil del remuestreo (la más simple) | 6.39 % y 1.10 % | 5.93 % y 0.83 % | 5.45 % y 0.60 % | No: con pocos partidos se equivoca el doble de lo que dice |
| Remuestreo «studentizado» | 6.42 % y 0.94 % | 6.09 % y 0.87 % | 5.54 % y 0.66 % | No: más complicada y no lo arregla |
| t de Student con el error del remuestreo | 5.41 % y 0.50 % | 5.33 % y 0.57 % | 5.23 % y 0.55 % | **Sí** |

**Cómo corregir por las familias examinadas.** Ocho familias del tamaño de las de hoy, 2000 repeticiones:

| Regla | Ninguna tiene ventaja: alguna etiqueta falsa | Todas algo peores que el mercado: alguna etiqueta falsa | Una tiene ventaja real de 0.010: la encuentra / alguna falsa | Decisión |
|---|---|---|---|---|
| Regla de hoy | 99.4 % (4 familias de media) | 78.0 % | 100 % / 98.6 % | Es una moneda al aire por familia |
| Prueba sin corregir | 32.6 % | 6.9 % | 94.2 % / 28.7 % | No: una de cada tres veces regala una etiqueta |
| Holm | 4.7 % | 0.5 % | 76.8 % / 4.6 % | **Sí** |
| Benjamini-Hochberg | 5.0 % | 0.5 % | 77.5 % / 7.5 % | No: no gana casi nada y deja pasar más falsas (hasta 9.4 %) |
| Contracción de las ventajas hacia cero | 5.1 % | 1.3 % | 46.9 % / 6.6 % | No: encuentra menos y es la más difícil de explicar |

Otras opciones descartadas:

- Exigir a la vez Brier y log loss: más duro sin que la especificación lo pida, y en el log loss una sola fila extrema
  decide. El log loss se enseña al lado, con su intervalo.
- Probar la mezcla en vez del modelo (¿el modelo añade algo a la cuota?): es una regla más fácil que la de hoy, que
  pide que el modelo solo iguale o gane al mercado. «No cambies filtros» lo impide. Se enseña como información
  («peso», informe §6).
- Dividir el 5 % entre todas las familias que la app conoce (unas 20), tengan muestra o no: más simple de conectar,
  porque no necesita la evidencia de los otros deportes, pero más dura (0.25 % en vez de 0.83 %). Queda como salida
  si leer los tres deportes a la vez resulta incómodo.

**Dentro de un dossier (el mejor de N mercados).**

| Opción | Costo | Decisión |
|---|---|---|
| No corregir | El valor del elegido está inflado; medido en el informe §8 | No |
| Restar la suerte esperada del mejor de N, con el intervalo que el modelo ya calcula | Supone mercados independientes: como se mueven juntos, corrige de más (lado prudente) | **Sí** |
| Ajustar el valor con lo que devolvieron de verdad las selecciones mostradas | Hacen falta cientos de dossiers liquidados; hay 2 | Cuando haya registro |
| Pedir el intervalo del modelo a un nivel más alto según N | Con 200 mercados casi nada pasaría; no medido | No |

## 4. Decisiones

1. **Tabla por familia** (`core.validation.family_table`): partidos distintos, selecciones, Brier y log loss de modelo
   y mercado sobre las mismas filas (un lado por mercado), calibración (lo que el modelo dice de su favorito contra lo
   que pasa), retorno y diferencia contra el cierre. Todos los intervalos son del 90 % y salen de remuestrear partidos
   enteros (10 000 veces, semilla fija). Con menos de 10 partidos no se da intervalo.
2. **Prueba de la familia**: pregunta de un solo lado, «¿el Brier del modelo es menor que el del mercado más allá del
   azar?». p = t de Student (partidos − 1 grados de libertad) de la diferencia entre su error típico; el error típico
   sale del mismo remuestreo. Decide el Brier, que es la medida de la regla de hoy y está acotado.
3. **Corrección entre familias**: se examinan juntas todas las familias de los tres deportes con 200+ selecciones y 30+
   partidos (hoy 6), y se aplica Holm al 5 %: riesgo total de dar alguna etiqueta a una familia sin ventaja.
4. **Regla propuesta** (`core.validation.family_tests`, columna `passes`) = la regla de hoy **y** p corregido ≤ 5 %.
   Nunca es más fácil que la de hoy. Los umbrales 200 y 30 y los demás filtros no se tocan.
5. **Dentro del dossier** (`core.validation.adjusted_value`): valor corregido = valor − cuota × w × desviación del
   modelo × suerte esperada del mejor de N. La desviación sale del intervalo del 90 % que el modelo ya da
   ((p95 − p05) / 3.29); N son los lados con cuota revisados en ese dossier; la suerte esperada es la media del mayor
   de N ruidos (10 → 1.54; 100 → 2.51; 300 → 2.88). La etiqueta pediría el umbral de valor sobre el valor corregido.
6. **Mirar todos los días** no se corrige. La parte de los días con etiqueta falsa se mantiene en su nivel; lo que sube
   es la probabilidad de lucirla algún día de la temporada (medido: 5.6 % por familia sin ventaja). Si llega a
   importar, el remedio es revisar el veredicto solo cada cierto número de partidos nuevos.
7. La evidencia de la app puede seguir guardada como sumas: `core.validation.evidence_table` da el mismo veredicto con
   una fila por familia y partido (selecciones y los dos errores sumados). Probado: mismos números que con las filas.

Lo que se fijó antes de mirar los resultados por familia: filas, medida que decide, nivel, familias examinadas, las
tres correcciones a comparar y la prueba del mejor de N. Un solo cambio después, decidido solo con datos inventados:
el p por percentil (primera opción) se cambió por la t de Student, porque el percentil regalaba etiquetas con pocos
partidos.

## 5. Cambios que harían falta para que la app use la regla (no hechos)

| Archivo, función | Comportamiento nuevo | Pruebas que cambian |
|---|---|---|
| `core/mixing.py`: `SUM_COLUMNS`, `daily_sums` | Una fila por familia, día **y partido** (columna `match_id`); `matches` deja de sumarse por día | `tests/test_core_quality.py` (`_hist` y las que leen las sumas) |
| `core/mixing.py`: `_fit` | Partidos = `match_id` distintos (arregla el doble conteo entre fuentes) | `tests/test_core_quality.py`, caso nuevo con un partido en las dos fuentes |
| `core/mixing.py`: `Weight`, `weights` | `Weight` gana `p_holm`; `weights` arma `evidence_table` + `family_tests` con las sumas de los **tres** deportes anteriores al día del partido; `beats_market` añade `p_holm ≤ 0.05` | `tests/test_core_quality.py::test_family_needs_sample_and_error_not_above_market`: la familia «buena» debe además ganar con claridad; caso nuevo: gana por poco y no pasa |
| `tools/market_backtest.py`: escritura de `config/w_evidence.csv` | Regenerar el archivo con el modelo de hoy y el formato nuevo (el de fútbol es del modelo del 21/12) | Las del archivo de evidencia, si las hay |
| `core/selection.py`: `FAMILY_NOTE` | «familia sin ventaja demostrada sobre el mercado (200+ selecciones, 30+ partidos)» | `tests/test_sports_selection.py:31` (texto) |
| `core/selection.py`: `classify` | Recibe `n_markets`; devuelve `value_adjusted`; nuevo motivo de fallo «valor corregido por N mercados < 3 %» | `tests/test_sports_selection.py`, `tests/test_selection_football.py`: caso nuevo con N grande |
| `sports/dossier.py:512`, `:524` y `analysis/selection_football.py:197` | Clasificar en dos pasadas: primero contar los lados con cuota (N), luego `classify` con ese N | `tests/test_sports_selection.py`, `tests/test_selection_football.py` |
| `sports/dossier.py:768-785` (`selection_block`) y los textos equivalentes de fútbol | Explicar la regla nueva; la tabla de familias gana «p corregido» y «¿demostrada?»; «Mercados revisados: N» dice cuánto se resta | Las pruebas de texto del dossier |

Notas para conectar:

- **Orden.** Regenerar `config/w_evidence.csv` hará que ganador de NBA pase de 200 selecciones de golpe (tiene 191 y
  se juegan unos 6 partidos al día). Con la regla de hoy la familia pasaría el filtro si su Brier sigue por debajo del
  de bwin, por poco que sea. La regla nueva debería conectarse antes de regenerar el archivo, o a la vez.
- `core/validation.py` importa los umbrales de `core/mixing.py`; si `mixing` lo llama, la importación va dentro de la
  función (o los dos umbrales se mudan) para no hacer un círculo.
- El veredicto necesita la evidencia de los tres deportes a la vez. El archivo ya trae los tres; el registro de los
  otros dos deportes no llega hoy a `weights`. Mientras no llegue, una familia de otro deporte que solo alcance la
  muestra gracias a su registro no contaría como examinada: la corrección sería algo menor de lo debido durante ese
  tiempo.
- Costo medido: el veredicto de todas las familias tarda 1.1 s con 10 000 remuestreos y 0.3 s con 2000 (1433 filas de
  sumas). Conviene calcularlo una vez por día.
- Sin cambiar el formato del archivo también funciona: remuestreando días en vez de partidos el p sale casi igual en
  las seis familias examinadas (0.857 contra 0.846; 0.903 y 0.903; 0.764 y 0.718; 0.999 y 0.999; 0.890 y 0.894; 0.990 y
  0.994). Es válido, pero la especificación pide partidos y el formato por partido además arregla el doble conteo.

## 6. Fuera de alcance

- No se toca ningún modelo ni ningún umbral de `config/sports/*.toml`.
- No se corrige por mirar el veredicto todos los días (decisión 6).
- La corrección del dossier no se pudo comprobar en el tamaño real (200–300 mercados): la prueba histórica trae entre
  6 y 13 lados por partido y el registro, 2 partidos liquidados.

## 7. Qué no promete

- Pasar la prueba no es ganar dinero. La prueba compara el acierto del modelo con el de bwin sin margen; el usuario
  apuesta en Rushbet o BetPlay, con su margen. Por eso la tabla enseña también retorno y diferencia contra el cierre.
- La prueba histórica no es una prueba limpia: los ajustes del modelo se eligieron con esta misma temporada.
- Con las muestras de hoy la prueba solo vería ventajas grandes (0.010 a 0.060 de Brier según la familia). Una ventaja
  pequeña, de 0.005, necesitaría entre 700 y 5900 partidos (informe §7).
