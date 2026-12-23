# Sección 9: validación por familia de mercado — medición

Fecha: 2026-12-23. Rama `validacion-conexion`, sobre `main` f30f5cd (futbol-v8 y la fase 1 del dossier; las mediciones
y el antes y después se hicieron sobre ce890dd y, rehechos sobre ffba6a1, los dossiers dan las mismas cuentas). La
regla está construida y conectada en la rama; la medición de la primera ronda tuvo revisión independiente y la conexión
de la segunda no la ha tenido. Diseño: `docs/superpowers/specs/2026-12-23-validacion-design.md`. Las tablas de los
apartados 4 a 14 salen de `tools/validation_report.py`, `tools/validation_season.py` y `tools/validation_study.py`
(comandos al final); las del apartado 2, de rehacer sin red los dossiers guardados con el código de antes y con el de
la rama.

Cómo leer los números: el Brier mide cuánto se equivoca una probabilidad (menos es mejor). «Mezcla» = lo que la app usa
para calcular el valor: w × modelo + (1 − w) × mercado sin margen. Una diferencia **negativa quiere decir que se
equivoca menos que la casa**. Entre corchetes va el intervalo del 90 %, que sale de repetir la cuenta 10 000 veces
sorteando partidos enteros. Si el intervalo incluye el cero, la diferencia puede ser azar.

## 1. En corto

- **Hoy ninguna familia de ningún deporte ha demostrado superar a la casa**, ni con la regla anterior ni con esta. Por
  eso **en CON VALOR no cambia nada hoy**: no había ninguna selección con esa etiqueta y sigue sin haberla.
- **Lo que sí cambia.** En fútbol, «Valor firme», «Valor posible» y el monto sugerido ya solo salen en familias que
  hayan pasado la prueba; si no, la fila queda como «Sin prueba», sin monto. Con el código de hoy el partido guardado
  que se pudo rehacer no tenía ninguna; las 12 «Valor posible» que hay en el registro (19/12) pasarían las 12 a «Sin
  prueba». Los dossiers de los tres deportes imprimen la regla en una frase. La calculadora de «comparar con una
  cuota» deja de sugerir monto.
- **La regla.** Una familia puede llevar etiqueta de valor si tiene 200 o más selecciones de 30 o más partidos y en
  ellas la mezcla de modelo y mercado se equivocó menos que el mercado solo, por más de lo que explica la suerte. Se
  comprueba el día 1 de cada mes. Varias líneas de un partido cuentan como un solo resultado.
- **Riesgo de todo un año** de dar por buena alguna familia sin ventaja, entre los tres deportes: 2.05 % con familias
  inventadas en el caso más difícil y 3.33 % con las filas reales barajadas; el límite es 5 %. Gastando el 5 % en cada
  revisión sería del 44 al 50 %. Con la regla anterior, una familia sin ventaja tenía la etiqueta la mitad de los días.
- **Lo que tardaría en verse una ventaja de verdad** (0.010 de Brier del modelo solo, que es mucho): con la muestra
  de hoy pasaría el 75 % de las veces en ganador de NHL, el 40 % en total de fútbol y menos del 20 % en las demás. A los
  6 meses, 9 de las 11 familias tendrían la etiqueta más del 80 % de las veces; ganador y hándicap de fútbol son las
  lentas (34 % y 24 % a los 6 meses; 86 % y 62 % al año).
- **El caso que importaba: ganador de NBA.** Le faltan 9 selecciones para llegar a 200 y su modelo va por delante de
  bwin por muy poco (−0.0039 [−0.0160, +0.0079]; una diferencia así sale 30 de cada 100 veces por suerte). La regla
  anterior le habría abierto la puerta al llegar a 200 (con probabilidad 0.99, según la revisión independiente). Con
  esta sigue cerrada; si esa ventaja fuera real, tendría la etiqueta el 53 % de las veces a los 6 meses y el 94 % al
  año.
- **Dónde está cada familia hoy**: de las 7 que tienen muestra, ninguna se acerca. Las diferencias entre mezcla y
  mercado caben todas en el ruido menos una, que va en contra: ganador de NHL (+0.00074 [+0.00011, +0.00138]).
- Dinero: de 11 familias, solo en ganador de NBA el retorno de las apuestas del modelo tiene el intervalo entero por
  encima de cero (+22.5 % [+3.1 %, +42.1 %] en 161 apuestas). Mirando 11 familias, que una salga así por suerte pasa
  unas 4 de cada 10 veces. Ninguna familia mejoró el precio de cierre.
- **Corregido respecto a la primera ronda**: la potencia (era la de la mejor familia, no la media), el problema de
  mirar muchas veces y su remedio, el artefacto de las aperturas del total de NHL (−0.3 % era falso: −4.6 %
  [−5.7 %, −3.4 %]), las filas de fútbol (ahora de futbol-v8 y de la prueba retrospectiva corregida) y la segunda
  etiqueta de fútbol, que no se nombraba.

## 2. Qué ve distinto el usuario: antes y después

«Antes» = `main` ce890dd con su archivo de evidencia (`config/w_evidence.csv` publicado, 265 filas por día).
«Después» = la rama con el suyo (las mismas sumas por día; NBA y NHL con una fila por partido: 1076 filas). En los dos
casos el registro de la app es la exportación `historial.db` (118 filas de fútbol que cuentan con futbol-v8; ninguna de
NBA ni NHL liquidada) y no hay red: cuotas de Kambi guardadas y datos cortados antes del partido.

| Dossier guardado | Mercados con cuota | CANDIDATA: antes → después | CON VALOR: antes → después | Fútbol: filas con bandera de valor y con monto |
|---|---|---|---|---|
| NBA: Washington Wizards – New York Knicks (19/12, 00:00 UTC) | 88 | 69 → 69 | 0 → 0 | — |
| NHL: Philadelphia Flyers – Detroit Red Wings (19/12, 00:00 UTC) | 63 | 36 → 36 | 0 → 0 | — |
| Fútbol: AC Milan – Como (19/12, 17:00 UTC) | 490 | 27 → 27 | 0 → 0 | 0 y 0 → 0 y 0 (378 «Sin valor» y 112 «Revisar» en los dos) |

- **Las selecciones son las mismas.** En el archivo `.md` de los tres deportes el texto cambia en dos sitios: la
  condición de familia de la frase de CON VALOR («familia con error (Brier) igual o menor que el mercado en 200+
  selecciones con cuota» pasa a «familia con la prueba frente al mercado superada») y, debajo, la frase de la regla
  (apartado 3).
- Sobre la fase 1 del dossier (`main` ffba6a1) hay tres textos más con las mismas palabras: la columna «Familia: w
  (muestra)» termina en «prueba superada» o «sin prueba» (antes «modelo igual o mejor» o «mercado mejor»); la celda
  «Cuota mínima» de CON VALOR y de la sección 6 dice «sin prueba» cuando la familia no la ha pasado, porque ahí ninguna
  cuota da etiqueta de valor; y el prompt (`plantilla-8`) explica que CON VALOR solo sale en familias que han pasado la
  prueba.
- De los tres dossiers de fútbol que hay guardados solo este se puede rehacer sin red: los otros dos partidos son
  posteriores a mi copia de los datos.

**Las 12 filas «Valor posible» del registro.** Son todas de AC Milan – Como, guardadas el 19/12 a las 16:13, antes de
que la mezcla con el mercado entrara en esa tabla (sin peso y sin versión de modelo). Desde futbol-v5 el registro no
tiene ninguna bandera de valor en 546 filas con cuota de los 3 partidos siguientes.

| Mercado (clave) | Cuota | Familia | Selecciones de la familia hoy | Antes | Después | Resultado |
|---|---|---|---|---|---|---|
| `ft.btts.no` | 2.28 | ambos marcan | 65 | Valor posible | Sin prueba, sin monto | perdió |
| `ft.ou.0.5.under` | 12.00 | total | 569 | Valor posible | Sin prueba, sin monto | perdió |
| `ft.ou.1.5.under` | 4.10 | total | 569 | Valor posible | Sin prueba, sin monto | perdió |
| `ft.ou.2.5.under` | 2.05 | total | 569 | Valor posible | Sin prueba, sin monto | ganó |
| `count.corners_total.5.5.under` | 5.20 | córners | 32 | Valor posible | Sin prueba, sin monto | perdió |
| `player.card.assane diao.1` | 4.40 | jugadores | 0 | Valor posible | Sin prueba, sin monto | perdió |
| `player.sot.lucas da cunha.2` | 9.50 | jugadores | 0 | Valor posible | Sin prueba, sin monto | ganó |
| `player.sot.trevoh chalobah.1` | 4.80 | jugadores | 0 | Valor posible | Sin prueba, sin monto | perdió |
| `player.sot.maximo perrone.1` | 4.00 | jugadores | 0 | Valor posible | Sin prueba, sin monto | perdió |
| `player.sot.marc oliver kempf.1` | 4.60 | jugadores | 0 | Valor posible | Sin prueba, sin monto | perdió |
| `player.card.luka modric.1` | 4.50 | jugadores | 0 | Valor posible | Sin prueba, sin monto | perdió |
| `player.fouls.maxence caqueret.2` | 2.90 | jugadores | 0 | Valor posible | Sin prueba, sin monto | ganó |

Las 12 pasan a «Sin prueba». Ganaron 3 de 12 (+2.45 unidades a esas cuotas): doce filas de un solo partido no dicen
nada. La bandera «Sin prueba» se sigue guardando en el registro, así que más adelante se podrá medir qué devuelven.

**Dos casos construidos, para ver la puerta trabajar** (hoy la regla anterior tampoco abría ninguna):

- **NBA, cuando ganador llegue a 200 selecciones.** Al registro se le añaden 9 partidos inventados de ganador
  (copias de partidos reales) y se calcula el mismo dossier con fecha 2 de enero. Antes: la puerta de ganador se abre
  (peso 0.23, Brier 0.2270 contra 0.2303, con 200 selecciones). Después: sigue cerrada. En ese partido ninguna selección
  cambia de columna ni con la puerta abierta (Knicks a 1.37, valor −4.2 %; Wizards a 3.35, valor +0.7 % y cuota fuera de
  rango), pero cualquier selección de ganador que cumpliera los demás filtros habría salido como CON VALOR.
- **Fútbol, si el modelo pesara más.** El mismo AC Milan – Como con el peso del modelo forzado a 0.5 en todas las
  familias. Antes: 3 filas «Valor posible» con monto (tarjeta de Assane Diao a 4.40, 1.17 % de la banca; gol de Jacobo
  Ramón a 9.50, 0.29 %; tarjeta de Luka Modric a 4.50, 0.17 %). Después: las mismas 3 quedan «Sin prueba» y ninguna
  fila lleva monto. Las otras 487 filas, idénticas.

## 3. La regla, en palabras llanas

Esta es la frase que imprimen los dossiers de los tres deportes (sale de una sola función, `core.validation.rule_text`):

> Qué debe demostrar una familia de mercados para que sus selecciones puedan llevar etiqueta de valor: tener 200 o más
> selecciones ya liquidadas con cuota, de 30 o más partidos distintos, y que en ellas la mezcla de modelo y mercado se
> haya equivocado menos que el mercado solo, por más de lo que explica la suerte. Varias líneas de un mismo partido
> cuentan como un solo resultado cuando se juzga esa ventaja: lo que la demuestra son partidos, no líneas. Se comprueba
> el día 1 de cada mes con lo jugado hasta entonces y el veredicto vale todo el mes. La prueba es más exigente cuantas
> más familias se examinan en el deporte, para que en un año entero el riesgo de dar por buena alguna familia que no lo
> es, entre fútbol, NBA y NHL, no pase del 5 %. Sin esa prueba no hay etiqueta de valor ni monto sugerido. Hoy no la
> cumple ninguna familia: ninguna selección puede llevar etiqueta de valor.

Qué hay detrás de cada parte:

- **«La mezcla de modelo y mercado».** El valor que enseña la app es mezcla × cuota − 1, con mezcla = w × modelo +
  (1 − w) × mercado sin margen. Se juzga esa mezcla con el peso w que la app tenía cada día, que solo usa partidos de
  días anteriores. La mezcla gana al mercado cuando el modelo, al apartarse de la cuota, acierta al menos la mitad de
  lo que la app le cree.
- **«Por más de lo que explica la suerte».** Se sortean partidos enteros 10 000 veces para saber cuánto baila la
  diferencia y se pide que una diferencia así no salga por azar más de 0.139 veces de cada 100 (5 % / 12 revisiones /
  3 deportes), repartido además entre las familias examinadas del deporte. Un empate no pasa.
- **«El día 1 de cada mes».** Mirar el veredicto todos los días da muchas ocasiones de acertar por suerte (apartado 5).
  Con 12 revisiones al año, cada una con su parte del 5 %, el riesgo de todo el año queda acotado.
- **«200 selecciones y 30 partidos».** Son los suelos que escribió el usuario; no se han tocado.
- **Las dos etiquetas obedecen.** «CON VALOR» en los tres deportes y, en fútbol, «Valor firme» y «Valor posible» con su
  monto. La fila de fútbol que habría llevado valor en una familia sin aprobar sale como «Sin prueba», sin monto.

## 4. Dónde está hoy cada familia

Diferencia = error de la mezcla − error del mercado (Brier): negativa quiere decir que la mezcla se equivocó menos.
«Vigente» es la revisión del 1 de diciembre, la que vale para un partido de hoy. «Siguiente» es la del 1 de enero,
calculada con lo guardado hasta hoy: es información; el veredicto no cambia antes de ese día.

**Con lo que la app lee de verdad** (su archivo de evidencia, `config/w_evidence.csv`, más su registro):

| Deporte | Familia | Vigente (01/12/2026): selecciones, veredicto | Partidos | Selecciones | Muestra | Brier mezcla | Brier mercado | Diferencia [90 %] | p | p corregido (Holm en su deporte) | Siguiente (01/01/2027), con lo guardado |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Fútbol | ambos marcan | 0, no se examina | 32 | 65 | faltan 135 selecciones y 18 días con partidos (evidencia guardada por día) | 0.2221 | 0.2219 | +0.00026 sin intervalo | — | — | no se examina |
| Fútbol | córners | 0, no se examina | 30 | 32 | faltan 168 selecciones y 20 días con partidos (evidencia guardada por día) | 0.2389 | 0.2423 | −0.00344 sin intervalo | — | — | no se examina |
| Fútbol | ganador | 224, no pasa | 157 | 462 | llega | 0.2015 | 0.2017 | −0.00022 [−0.00183, +0.00132] | 0.410 | 0.819 | no pasa |
| Fútbol | hándicap | 0, no se examina | 31 | 52 | faltan 148 selecciones y 18 días con partidos (evidencia guardada por día) | 0.2156 | 0.2190 | −0.00345 sin intervalo | — | — | no se examina |
| Fútbol | total | 336, no pasa | 157 | 569 | llega | 0.1985 | 0.1984 | +0.00015 [−0.00055, +0.00083] | 0.637 | 0.819 | no pasa |
| NBA | ganador | 63, no se examina | 191 | 191 | faltan 9 selecciones | 0.2304 | 0.2324 | −0.00203 sin intervalo | — | — | no se examina |
| NBA | hándicap | 0, no se examina | 97 | 279 | llega | 0.2499 | 0.2502 | −0.00035 [−0.00300, +0.00226] | 0.413 | 0.615 | no pasa |
| NBA | total | 0, no se examina | 96 | 211 | llega | 0.2513 | 0.2520 | −0.00072 [−0.00304, +0.00162] | 0.308 | 0.615 | no pasa |
| NHL | ganador | 179, no se examina | 333 | 333 | llega | 0.2318 | 0.2310 | +0.00074 [+0.00011, +0.00138] | 0.972 | 1.000 | no pasa |
| NHL | hándicap | 0, no se examina | 121 | 362 | llega | 0.1890 | 0.1887 | +0.00032 [−0.00074, +0.00136] | 0.689 | 1.000 | no pasa |
| NHL | total | 0, no se examina | 118 | 204 | llega | 0.2361 | 0.2350 | +0.00107 [−0.00047, +0.00263] | 0.871 | 1.000 | no pasa |

- **Revisión vigente (1 de diciembre): no pasa ninguna familia.** Solo se examinan ganador y total de fútbol, que
  ya tenían 224 y 336 selecciones antes de ese día: ganador −0.00104 [−0.00221, +0.00013] (p 0.081, corregido 0.162) y
  total +0.00034 [−0.00071, +0.00138] (p 0.700). Para pasar, el p corregido tiene que bajar de 0.00139. NBA y NHL no
  tenían ninguna familia con 200 selecciones antes del 1 de diciembre (ganador de NHL, 179; ganador de NBA, 63).
- **Con lo guardado hasta hoy tampoco pasaría ninguna el 1 de enero.** Se examinarían 7: ninguna tiene un p por debajo
  de 0.30, y el corregido tendría que bajar de 0.00139.
- Las más cercanas, a favor de la mezcla pero dentro del ruido: total de NBA −0.00072 [−0.00304, +0.00162] y hándicap
  de NBA −0.00035 [−0.00300, +0.00226]. En ganador de NHL la mezcla es peor que el mercado, con intervalo que excluye
  el cero: +0.00074 [+0.00011, +0.00138].
- Ganador de NBA tiene 191 selecciones: le faltan 9 para que la regla lo examine.
- En el archivo, las filas de fútbol van por día (las regenera el líder; hoy son de futbol-v8) y por eso fútbol se
  juzga por días con partidos; las de NBA y NHL van por partido.

**Con las filas regeneradas en esta carpeta** (mismo código, mi copia de los datos: 199 partidos de fútbol en vez de
los 155 del archivo; NBA y NHL son las mismas filas):

| Deporte | Familia | Vigente (01/12/2026): selecciones, veredicto | Partidos | Selecciones | Muestra | Brier mezcla | Brier mercado | Diferencia [90 %] | p | p corregido (Holm en su deporte) | Siguiente (01/01/2027), con lo guardado |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Fútbol | ambos marcan | 0, no se examina | 42 | 85 | faltan 115 selecciones | 0.2216 | 0.2210 | +0.00064 sin intervalo | — | — | no se examina |
| Fútbol | córners | 0, no se examina | 40 | 48 | faltan 152 selecciones | 0.2407 | 0.2422 | −0.00148 sin intervalo | — | — | no se examina |
| Fútbol | ganador | 290, no pasa | 201 | 597 | llega | 0.1962 | 0.1964 | −0.00017 [−0.00120, +0.00086] | 0.395 | 0.789 | no pasa |
| Fútbol | hándicap | 0, no se examina | 41 | 67 | faltan 133 selecciones | 0.2214 | 0.2266 | −0.00525 sin intervalo | — | — | no se examina |
| Fútbol | total | 435, no pasa | 201 | 731 | llega | 0.2005 | 0.2004 | +0.00014 [−0.00058, +0.00085] | 0.626 | 0.789 | no pasa |
| NBA | ganador | 63, no se examina | 191 | 191 | faltan 9 selecciones | 0.2304 | 0.2324 | −0.00203 sin intervalo | — | — | no se examina |
| NBA | hándicap | 0, no se examina | 97 | 279 | llega | 0.2499 | 0.2502 | −0.00035 [−0.00300, +0.00226] | 0.413 | 0.615 | no pasa |
| NBA | total | 0, no se examina | 96 | 211 | llega | 0.2513 | 0.2520 | −0.00072 [−0.00304, +0.00162] | 0.308 | 0.615 | no pasa |
| NHL | ganador | 179, no se examina | 333 | 333 | llega | 0.2318 | 0.2310 | +0.00074 [+0.00011, +0.00138] | 0.972 | 1.000 | no pasa |
| NHL | hándicap | 0, no se examina | 121 | 362 | llega | 0.1890 | 0.1887 | +0.00032 [−0.00074, +0.00136] | 0.689 | 1.000 | no pasa |
| NHL | total | 0, no se examina | 118 | 204 | llega | 0.2361 | 0.2350 | +0.00107 [−0.00047, +0.00263] | 0.871 | 1.000 | no pasa |

El veredicto es el mismo con las dos fuentes: ninguna familia pasa.

**Cuánto le falta a cada una.** «Haría falta» = la diferencia que la familia tendría que enseñar, con el error típico
de hoy, para pasar siendo la mejor de su deporte.

| Deporte | Familia | Partidos | Selecciones | Muestra | Familias examinadas en su deporte | Diferencia medida | Error típico | Haría falta |
|---|---|---|---|---|---|---|---|---|
| Fútbol | ambos marcan | 32 | 65 | faltan 135 selecciones y 18 días con partidos (evidencia guardada por día) | 2 | +0.00026 | — | — |
| Fútbol | córners | 30 | 32 | faltan 168 selecciones y 20 días con partidos (evidencia guardada por día) | 2 | −0.00344 | — | — |
| Fútbol | ganador | 157 | 462 | llega | 2 | −0.00022 | 0.00097 | −0.00331 |
| Fútbol | hándicap | 31 | 52 | faltan 148 selecciones y 18 días con partidos (evidencia guardada por día) | 2 | −0.00345 | — | — |
| Fútbol | total | 157 | 569 | llega | 2 | +0.00015 | 0.00043 | −0.00145 |
| NBA | ganador | 191 | 191 | faltan 9 selecciones | 2 | −0.00203 | — | — |
| NBA | hándicap | 97 | 279 | llega | 2 | −0.00035 | 0.00159 | −0.00524 |
| NBA | total | 96 | 211 | llega | 2 | −0.00072 | 0.00143 | −0.00470 |
| NHL | ganador | 333 | 333 | llega | 3 | +0.00074 | 0.00039 | −0.00129 |
| NHL | hándicap | 121 | 362 | llega | 3 | +0.00032 | 0.00065 | −0.00220 |
| NHL | total | 118 | 204 | llega | 3 | +0.00107 | 0.00094 | −0.00318 |

- Lo medido está entre 6 y 15 veces por debajo de lo que haría falta en las familias que van a favor (total de NBA:
  −0.00072 medido, −0.00470 necesario).
- Entrar en el examen no es pasar: a ganador de NBA le faltan 9 selecciones para que lo examinen, y su −0.00203 tendría
  que sostenerse con muchos más partidos (apartado 6).

## 5. El riesgo de un año entero

**El problema.** La cuenta del 5 % vale para una sola mirada. La revisión independiente lo midió con la regla de la
primera ronda (Holm al 5 % en cada mirada): seis familias sin ventaja, juzgadas otra vez cada vez que llega un partido
(del 67 al 400), acaban con alguna etiqueta algún día el 29.6 % de las veces.

**El remedio.** El veredicto solo cambia el día 1 de cada mes, y el 5 % se reparte: una doceava parte por revisión y,
dentro de ella, un tercio por deporte (0.139 %), que Holm reparte entre las familias examinadas de ese deporte. La suma
de todas las partes no puede pasar del 5 %.

**La comprobación, con familias inventadas** (11 familias en tres deportes, con el ritmo de partidos, las líneas por
partido y el tamaño del desvío del modelo medidos en las de verdad; 4000 años simulados; el peso w se ajusta cada día
como en la app). Dos situaciones sin ventaja: «el modelo no añade nada» (la mezcla es algo peor que el mercado) y «la
frontera» (el modelo acierta justo la mitad de lo que la app le cree en cada momento: la mezcla vale exactamente lo
mismo que el mercado, que es el caso más difícil para la regla).

| Situación | Esquema | Años simulados | Alguna familia con etiqueta algún mes | La familia que más | Meses con etiqueta por familia y año | Diferencia media mezcla − mercado |
|---|---|---|---|---|---|---|
| el modelo no añade nada | la regla: día 1 de cada mes, 5 %/12 por revisión y un tercio por deporte | 4000 | 0.43 % | 0.15 % | 0.0004 | +0.00011 |
| el modelo no añade nada | cada 3 meses, 5 %/4 por revisión y un tercio por deporte | 4000 | 0.35 % | 0.10 % | 0.0009 | +0.00011 |
| el modelo no añade nada | sin repartir: 5 % en cada revisión mensual y en cada deporte | 4000 | 18.88 % | 5.50 % | 0.0243 | +0.00011 |

| Situación | Esquema | Años simulados | Alguna familia con etiqueta algún mes | La familia que más | Meses con etiqueta por familia y año | Diferencia media mezcla − mercado |
|---|---|---|---|---|---|---|
| frontera: la mezcla vale lo mismo que el mercado | la regla: día 1 de cada mes, 5 %/12 por revisión y un tercio por deporte | 4000 | 2.05 % | 0.33 % | 0.0025 | −0.00000 |
| frontera: la mezcla vale lo mismo que el mercado | cada 3 meses, 5 %/4 por revisión y un tercio por deporte | 4000 | 2.38 % | 0.35 % | 0.0064 | −0.00000 |
| frontera: la mezcla vale lo mismo que el mercado | sin repartir: 5 % en cada revisión mensual y en cada deporte | 4000 | 44.15 % | 8.43 % | 0.0990 | −0.00000 |

- **Con la regla, alguna familia sin ventaja luce la etiqueta algún mes del año el 2.05 % de las veces** en el caso más
  difícil, y el 0.43 % si el modelo no añade nada. El límite es 5 %.
- Si cada revisión mensual gastara el 5 % entero en cada deporte, sería el 44.15 %.
- Revisar cada tres meses no es más seguro (2.38 %) y la etiqueta llegaría más tarde: se queda la revisión mensual.

**La comprobación, con las filas reales.** Se toma la evidencia de verdad y se le quita toda ventaja posible: a cada
partido se le cambia al azar el signo de su diferencia (mezcla − mercado), 4000 veces. «Calendario real» = los partidos
en sus fechas; «un año al ritmo de hoy» = las mismas familias jugando doce meses al ritmo que llevan.

| Calendario | Esquema | Revisiones | Familias examinadas al final | Alguna familia con etiqueta alguna vez | La familia que más |
|---|---|---|---|---|---|
| calendario real | la regla: día 1 de cada mes, 5 %/12 por revisión y un tercio por deporte | 4 | 7 | 0.57 % | 0.15 % |
| calendario real | sin repartir: 5 % en cada revisión mensual y en cada deporte | 4 | 7 | 17.77 % | 5.62 % |
| un año al ritmo de hoy | la regla: día 1 de cada mes, 5 %/12 por revisión y un tercio por deporte | 12 | 11 | 3.33 % | 0.70 % |
| un año al ritmo de hoy | sin repartir: 5 % en cada revisión mensual y en cada deporte | 12 | 11 | 50.28 % | 8.48 % |

- Con los partidos en sus fechas reales (4 revisiones hasta hoy, 7 familias examinadas al final) alguna familia habría
  lucido la etiqueta el 0.57 % de las veces; gastando el 5 % en cada revisión, el 17.77 %.
- **En un año entero al ritmo de hoy (12 revisiones, 11 familias): 3.33 %**, por debajo del 5 % (el error de la
  simulación es de ±0.28). Gastando el 5 % en cada revisión, el 50.28 %. La familia que más veces la luce, el 0.70 %.

Lo que esto no cubre está en el apartado 15: el 5 % es de un año, la prueba sortea partidos y no meses, y regenerar el
archivo de evidencia con otro modelo es otra mirada que no está en la cuenta.

## 6. Potencia: qué ventaja se encontraría y cuándo

Una regla que casi nunca da etiquetas falsas tampoco sirve si no encuentra las ventajas de verdad. Aquí se planta una
ventaja conocida en las filas reales de cada familia y se cuenta cuántas veces pasa. «Ventaja del modelo solo de 0.010
de Brier» quiere decir que el modelo, sin mezclar, acertaría más que la casa por 0.010: es mucho (hoy los modelos
están entre 0.002 y 0.011 por detrás en las familias con muestra). «w*» = la parte del desvío del modelo respecto a la
cuota que tendría que ser cierta para eso.

**Con la muestra de hoy** (2000 repeticiones por familia):

| Deporte | Familia | Partidos (o días) hoy | Selecciones | Llega a los suelos | Familias que cuentan en su deporte | Parte del desvío que debe ser cierta (w*) | Ventaja del modelo solo | Pasaría una revisión con lo de hoy |
|---|---|---|---|---|---|---|---|---|
| Fútbol | ambos marcan | 10 | 59 | no | 2 | 2.80 | 0.0100 | no se examina |
| Fútbol | córners | 10 | 32 | no | 2 | 1.54 | 0.0100 | no se examina |
| Fútbol | ganador | 45 | 449 | sí | 2 | 1.24 | 0.0100 | 13.0 % |
| Fútbol | hándicap | 10 | 34 | no | 2 | 0.77 | 0.0100 | no se examina |
| Fútbol | total | 45 | 546 | sí | 2 | 1.73 | 0.0100 | 40.0 % |
| NBA | ganador | 191 | 191 | no | 2 | 0.94 | 0.0100 | no se examina |
| NBA | hándicap | 97 | 279 | sí | 2 | 0.92 | 0.0100 | 1.6 % |
| NBA | total | 96 | 211 | sí | 2 | 1.10 | 0.0100 | 5.5 % |
| NHL | ganador | 333 | 333 | sí | 3 | 1.98 | 0.0100 | 75.2 % |
| NHL | hándicap | 121 | 362 | sí | 3 | 1.22 | 0.0100 | 19.3 % |
| NHL | total | 118 | 204 | sí | 3 | 1.64 | 0.0100 | 2.8 % |

- Aunque la ventaja fuera de 0.010, con lo guardado hoy pasaría una revisión el 75.2 % de las veces en ganador de NHL,
  el 40.0 % en total de fútbol, el 19.3 % en hándicap de NHL, el 13.0 % en ganador de fútbol y menos del 6 % en las
  otras tres que se examinan. Cuatro familias ni siquiera llegan a los suelos.

**A lo largo de un año, al ritmo de partidos de hoy** (2000 años por familia; el peso w va subiendo solo, como en la
app, a medida que la evidencia le da la razón al modelo):

| Deporte | Familia | Partidos (o días con partidos) al mes | Parte del desvío que debe ser cierta (w*) | Ventaja del modelo solo | Ventaja de la mezcla al final | Peso w al final | Familias que cuentan en su deporte | Con etiqueta al mes 3 | Al mes 6 | Al mes 12 | Algún mes | Mes típico de la primera |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Fútbol | ambos marcan | 22 | 2.80 | 0.0100 | 0.0079 | 0.76 | 5 | 57.7 % | 96.2 % | 100.0 % | 100.0 % | 2 |
| Fútbol | córners | 22 | 1.54 | 0.0100 | 0.0061 | 0.52 | 5 | 33.8 % | 89.9 % | 99.8 % | 99.9 % | 4 |
| Fútbol | ganador | 14 | 1.24 | 0.0100 | 0.0083 | 0.71 | 5 | 6.6 % | 33.6 % | 86.2 % | 93.3 % | 7 |
| Fútbol | hándicap | 22 | 0.77 | 0.0100 | 0.0099 | 0.52 | 5 | 8.3 % | 23.5 % | 61.6 % | 76.5 % | 7 |
| Fútbol | total | 14 | 1.73 | 0.0100 | 0.0088 | 0.83 | 5 | 19.8 % | 92.4 % | 100.0 % | 100.0 % | 5 |
| NBA | ganador | 176 | 0.94 | 0.0100 | 0.0093 | 0.69 | 3 | 65.6 % | 97.1 % | 100.0 % | 100.0 % | 3 |
| NBA | hándicap | 185 | 0.92 | 0.0100 | 0.0100 | 0.82 | 3 | 33.0 % | 81.7 % | 99.8 % | 99.9 % | 4 |
| NBA | total | 183 | 1.10 | 0.0100 | 0.0095 | 0.89 | 3 | 48.7 % | 91.2 % | 100.0 % | 100.0 % | 3 |
| NHL | ganador | 195 | 1.98 | 0.0100 | 0.0092 | 0.90 | 3 | 98.6 % | 100.0 % | 100.0 % | 100.0 % | 2 |
| NHL | hándicap | 217 | 1.22 | 0.0100 | 0.0100 | 0.99 | 3 | 99.1 % | 100.0 % | 100.0 % | 100.0 % | 1 |
| NHL | total | 211 | 1.64 | 0.0100 | 0.0099 | 0.99 | 3 | 77.1 % | 99.4 % | 100.0 % | 100.0 % | 3 |

- **A los 6 meses, 9 de las 11 familias tendrían la etiqueta más del 80 % de las veces** (entre 81.7 % y 100 %). Las
  lentas son ganador de fútbol (33.6 % a los 6 meses, 86.2 % a los 12) y hándicap de fútbol (23.5 % y 61.6 %).
- A los 12 meses todas están en 99.8 % o más menos esas dos.
- A los 3 meses el rango va de 6.6 % a 99.1 %: NHL y ganador de NBA juegan muchos partidos y llegan pronto.
- Fútbol va más lento también porque su evidencia está guardada por día y se juzga por días con partidos (14 a 22 al
  mes), no por partidos.

**Si además cuentan dos familias más en cada deporte** (las de jugadores o el total por equipo, cuando lleguen a los
suelos; el listón sube para todas):

| Deporte | Familia | Partidos (o días con partidos) al mes | Parte del desvío que debe ser cierta (w*) | Ventaja del modelo solo | Ventaja de la mezcla al final | Peso w al final | Familias que cuentan en su deporte | Con etiqueta al mes 3 | Al mes 6 | Al mes 12 | Algún mes | Mes típico de la primera |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Fútbol | ambos marcan | 22 | 2.80 | 0.0100 | 0.0079 | 0.76 | 7 | 53.2 % | 95.5 % | 100.0 % | 100.0 % | 3 |
| Fútbol | córners | 22 | 1.54 | 0.0100 | 0.0061 | 0.52 | 7 | 31.5 % | 87.2 % | 99.8 % | 99.9 % | 4 |
| Fútbol | ganador | 14 | 1.24 | 0.0100 | 0.0083 | 0.71 | 7 | 5.1 % | 28.6 % | 83.2 % | 91.3 % | 7 |
| Fútbol | hándicap | 22 | 0.77 | 0.0100 | 0.0099 | 0.52 | 7 | 7.0 % | 20.9 % | 57.5 % | 73.5 % | 7 |
| Fútbol | total | 14 | 1.73 | 0.0100 | 0.0088 | 0.83 | 7 | 15.8 % | 89.7 % | 100.0 % | 100.0 % | 5 |
| NBA | ganador | 176 | 0.94 | 0.0100 | 0.0093 | 0.69 | 5 | 58.4 % | 96.1 % | 100.0 % | 100.0 % | 3 |
| NBA | hándicap | 185 | 0.92 | 0.0100 | 0.0100 | 0.82 | 5 | 26.2 % | 76.2 % | 99.7 % | 99.9 % | 4 |
| NBA | total | 183 | 1.10 | 0.0100 | 0.0095 | 0.89 | 5 | 40.6 % | 87.9 % | 100.0 % | 100.0 % | 4 |
| NHL | ganador | 195 | 1.98 | 0.0100 | 0.0092 | 0.90 | 5 | 98.0 % | 100.0 % | 100.0 % | 100.0 % | 2 |
| NHL | hándicap | 217 | 1.22 | 0.0100 | 0.0100 | 0.99 | 5 | 98.4 % | 100.0 % | 100.0 % | 100.0 % | 2 |
| NHL | total | 211 | 1.64 | 0.0100 | 0.0099 | 0.99 | 5 | 71.9 % | 99.1 % | 100.0 % | 100.0 % | 3 |

- Cuesta hasta 8 puntos a los 3 meses (total de NBA: de 48.7 % a 40.6 %) y hasta 5.5 a los 6 (hándicap de NBA: de
  81.7 % a 76.2 %); a los 12 meses solo se nota en ganador y hándicap de fútbol (3 y 4 puntos).

**Si lo que hoy se mide fuera la verdad** (solo las familias en las que el desvío del modelo acierta en algo):

| Deporte | Familia | Partidos (o días) hoy | Selecciones | Llega a los suelos | Familias que cuentan en su deporte | Parte del desvío que debe ser cierta (w*) | Ventaja del modelo solo | Pasaría una revisión con lo de hoy |
|---|---|---|---|---|---|---|---|---|
| Fútbol | córners | 10 | 32 | no | 2 | 2.45 | 0.0188 | no se examina |
| Fútbol | ganador | 45 | 449 | sí | 2 | 0.12 | −0.0051 | 0.2 % |
| NBA | ganador | 191 | 191 | no | 2 | 0.67 | 0.0039 | no se examina |
| NBA | hándicap | 97 | 279 | sí | 2 | 0.23 | −0.0065 | 0.1 % |
| NBA | total | 96 | 211 | sí | 2 | 0.36 | −0.0023 | 0.2 % |
| NHL | hándicap | 121 | 362 | sí | 3 | 0.05 | −0.0062 | 0.0 % |

| Deporte | Familia | Partidos (o días con partidos) al mes | Parte del desvío que debe ser cierta (w*) | Ventaja del modelo solo | Ventaja de la mezcla al final | Peso w al final | Familias que cuentan en su deporte | Con etiqueta al mes 3 | Al mes 6 | Al mes 12 | Algún mes | Mes típico de la primera |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Fútbol | córners | 22 | 2.45 | 0.0188 | 0.0146 | 0.76 | 5 | 55.2 % | 99.8 % | 100.0 % | 100.0 % | 3 |
| Fútbol | ganador | 14 | 0.12 | −0.0051 | 0.0001 | 0.14 | 5 | 0.1 % | 0.1 % | 0.1 % | 0.7 % | 5 |
| NBA | ganador | 176 | 0.67 | 0.0039 | 0.0048 | 0.51 | 3 | 17.7 % | 53.2 % | 94.4 % | 98.1 % | 5 |
| NBA | hándicap | 185 | 0.23 | −0.0065 | 0.0006 | 0.22 | 3 | 0.1 % | 0.1 % | 0.1 % | 0.6 % | 8 |
| NBA | total | 183 | 0.36 | −0.0023 | 0.0010 | 0.32 | 3 | 0.1 % | 0.4 % | 1.7 % | 4.7 % | 8 |
| NHL | hándicap | 217 | 0.05 | −0.0062 | 0.0000 | 0.07 | 3 | 0.0 % | 0.0 % | 0.0 % | 0.1 % | 1 |

- **Ganador de NBA** es la única familia con muestra en la que lo medido daría una etiqueta con el tiempo: si su
  ventaja de hoy (0.0039 del modelo solo) fuera real, tendría la etiqueta el 17.7 % de las veces a los 3 meses, el
  53.2 % a los 6 y el 94.4 % a los 12; lo típico sería verla por primera vez al quinto mes. Hoy no se examina (191
  selecciones) y su diferencia de hoy sale 30 de cada 100 veces por suerte.
- Córners de fútbol saldría casi seguro (99.8 % a los 6 meses), pero lo medido ahí son 32 selecciones de 30 partidos:
  es más probable que sea suerte que una ventaja de ese tamaño.
- En las demás la mezcla apenas mejora al mercado con lo medido y no pasarían casi nunca (menos del 5 % en todo el
  año), que es lo que debe pasar.

## 7. Varias líneas de un mismo partido

En la historia de bwin de NBA las «selecciones» de hándicap y total son dos o tres líneas vecinas del mismo partido
(total: 211 filas en 96 partidos; hándicap: 279 en 97; a un punto de distancia). Así se llega a 200 selecciones con
unos 97 resultados de verdad.

- **La prueba cuenta partidos, no líneas.** Todas las filas de un partido se suman en una sola antes de juzgar
  (`core.mixing.daily_sums`) y lo que se sortea son partidos enteros. Prueba
  (`tests/test_validation_gate.py`): 240 partidos con una línea y los mismos 240 con tres líneas idénticas dan la misma
  diferencia, el mismo error típico y el mismo p; si esas filas se contaran como 720 partidos, el error típico bajaría
  a 1/√3 y el p a menos de la octava parte. Al romper a propósito el agrupado por partido, fallan dos pruebas.
- **¿Hacen pasar mal a una familia?** No. Familia sin ventaja (en la frontera), sola en su deporte, 40 000
  repeticiones de la primera revisión en la que llega a los suelos y 8000 años:

| Caso | Partidos en la primera revisión | Selecciones | Con etiqueta en esa revisión | Lo que admite la regla ahí | Con etiqueta algún mes del año | Lo que puede gastar el deporte en un año | Repeticiones (primera / año) |
|---|---|---|---|---|---|---|---|
| 1 línea por partido, 200 partidos al mes | 200 | 200 | 0.112 % | 0.139 % | 0.69 % | 1.67 % | 40000 / 8000 |
| 3 líneas vecinas por partido, 67 partidos al mes | 67 | 201 | 0.145 % | 0.139 % | 0.56 % | 1.67 % | 40000 / 8000 |
| 3 líneas vecinas por partido, 97 partidos al mes (como NBA en diciembre) | 97 | 291 | 0.115 % | 0.139 % | 0.44 % | 1.67 % | 40000 / 8000 |
| 7 líneas vecinas por partido, 30 partidos al mes (lo mínimo que admiten los suelos) | 30 | 210 | 0.137 % | 0.139 % | 0.54 % | 1.67 % | 40000 / 8000 |

  En la primera revisión la regla admite 0.139 % de etiquetas falsas; el caso más extremo que dejan los suelos (7
  líneas vecinas en 30 partidos) da 0.137 % y el de 3 líneas en 67 partidos, 0.145 %, dentro del error de la simulación
  (±0.019). En un año, entre 0.44 % y 0.69 %, cuando el deporte puede gastar 1.67 %.
- **Los suelos quedan como los escribió el usuario** (200 selecciones, 30 partidos). Las líneas casi repetidas adelantan
  el día en que la familia se examina; no la hacen pasar.
- Límite que sí existe: toda la historia de hándicap y total de NBA es de diciembre. La prueba sortea partidos, no
  meses (apartado 15).

## 8. Prueba histórica contra bwin (el modelo solo)

Cada partido ya jugado se volvió a calcular con el código de la rama (futbol-v8 y los modelos actuales de NBA y NHL)
usando solo lo anterior a su inicio, y se comparó con la última cuota de bwin sin margen. Una selección por mercado.
Aquí «diferencia» = modelo − mercado: es el modelo sin mezclar, que es información; lo que decide es la mezcla
(apartado 4). Las filas de fútbol salen de la prueba retrospectiva ya corregida (un rival solo recibe fuerza propia
con cinco partidos guardados): ya no dependen de la versión que otra revisión encontró defectuosa.

### Fútbol: 199 partidos del 15/09/2026 al 18/12/2026, 1468 selecciones

| Familia | Partidos | Selecciones | Brier modelo | Brier mercado | Diferencia [90 %] | Log loss modelo | Log loss mercado | Diferencia [90 %] | Favorito del modelo: dice → pasa (diferencia [90 %]) |
|---|---|---|---|---|---|---|---|---|---|
| ambos marcan | 40 | 79 | 0.2331 | 0.2257 | +0.0074 [−0.0022, +0.0173] | 0.6587 | 0.6435 | +0.0153 [−0.0053, +0.0363] | 64.2 % → 62.0 % (−2.2 % [−7.8 %, +3.8 %]) |
| córners | 40 | 48 | 0.2357 | 0.2422 | −0.0065 [−0.0216, +0.0079] | 0.6641 | 0.6775 | −0.0134 [−0.0441, +0.0158] | 55.8 % → 62.5 % (+6.7 % [−4.1 %, +17.7 %]) |
| ganador | 199 | 584 | 0.2011 | 0.1958 | +0.0054 [−0.0012, +0.0118] | 0.5891 | 0.5768 | +0.0123 [−0.0032, +0.0271] | 68.2 % → 70.7 % (+2.6 % [−0.0 %, +5.2 %]) |
| hándicap | 39 | 49 | 0.2413 | 0.2480 | −0.0067 [−0.0410, +0.0289] | 0.6779 | 0.6893 | −0.0114 [−0.0855, +0.0653] | 63.5 % → 57.1 % (−6.3 % [−19.9 %, +6.7 %]) |
| total | 199 | 708 | 0.2085 | 0.2040 | +0.0045 [−0.0010, +0.0102] | 0.6070 | 0.5960 | +0.0110 [−0.0020, +0.0244] | 67.8 % → 67.5 % (−0.3 % [−3.1 %, +2.5 %]) |

Dinero: apuestas que haría el modelo solo (su probabilidad × cuota > 1), una unidad cada una.

| Familia | Al último precio: apuestas y retorno [90 %] | A la apertura: apuestas y retorno [90 %] | Apertura contra el cierre [90 %] |
|---|---|---|---|
| ambos marcan | 32: −23.5 % [−64.6 %, +21.5 %] | 24: −27.8 % [−62.3 %, +5.7 %] | 24: −3.3 % [−5.9 %, −0.8 %] |
| córners | 30: −0.9 % [−30.5 %, +31.4 %] | 26: +5.8 % [−24.6 %, +36.5 %] | 26: −7.1 % [−8.4 %, −5.9 %] |
| ganador | 355: +6.6 % [−13.8 %, +27.6 %] | 341: +0.5 % [−20.9 %, +23.0 %] | 341: −4.9 % [−6.4 %, −3.3 %] |
| hándicap | 45: +15.7 % [−10.9 %, +41.8 %] | 37: +12.7 % [−16.8 %, +40.6 %] | 37: −5.8 % [−7.5 %, −4.1 %] |
| total | 368: −13.9 % [−25.9 %, −1.3 %] | 415: −5.9 % [−18.5 %, +6.7 %] | 415: −0.8 % [−2.2 %, +0.6 %] |

### NBA: 191 partidos del 19/11/2026 al 21/12/2026, 681 selecciones

| Familia | Partidos | Selecciones | Brier modelo | Brier mercado | Diferencia [90 %] | Log loss modelo | Log loss mercado | Diferencia [90 %] | Favorito del modelo: dice → pasa (diferencia [90 %]) |
|---|---|---|---|---|---|---|---|---|---|
| ganador | 191 | 191 | 0.2285 | 0.2324 | −0.0039 [−0.0160, +0.0079] | 0.6480 | 0.6584 | −0.0104 [−0.0369, +0.0159] | 64.5 % → 62.8 % (−1.6 % [−7.4 %, +4.1 %]) |
| hándicap | 97 | 279 | 0.2567 | 0.2502 | +0.0065 [−0.0116, +0.0247] | 0.7078 | 0.6936 | +0.0142 [−0.0238, +0.0525] | 58.8 % → 58.8 % (+0.0 % [−8.2 %, +8.1 %]) |
| total | 96 | 211 | 0.2543 | 0.2520 | +0.0023 [−0.0132, +0.0184] | 0.7027 | 0.6972 | +0.0055 [−0.0263, +0.0385] | 57.4 % → 54.0 % (−3.4 % [−11.5 %, +4.8 %]) |

Dinero: apuestas que haría el modelo solo (su probabilidad × cuota > 1), una unidad cada una.

| Familia | Al último precio: apuestas y retorno [90 %] | A la apertura: apuestas y retorno [90 %] | Apertura contra el cierre [90 %] |
|---|---|---|---|
| ganador | 161: +22.5 % [+3.1 %, +42.1 %] | 163: +26.1 % [+6.2 %, +46.9 %] | 163: −0.6 % [−2.6 %, +1.7 %] |
| hándicap | 210: +8.2 % [−9.8 %, +25.7 %] | 103: +10.8 % [−13.8 %, +34.3 %] | 103: −6.1 % [−6.8 %, −5.5 %] |
| total | 163: +3.7 % [−14.3 %, +22.0 %] | 70: +7.1 % [−14.8 %, +28.6 %] | 70: −6.6 % [−7.2 %, −5.9 %] |

### NHL: 333 partidos del 31/10/2026 al 21/12/2026, 899 selecciones

| Familia | Partidos | Selecciones | Brier modelo | Brier mercado | Diferencia [90 %] | Log loss modelo | Log loss mercado | Diferencia [90 %] | Favorito del modelo: dice → pasa (diferencia [90 %]) |
|---|---|---|---|---|---|---|---|---|---|
| ganador | 333 | 333 | 0.2404 | 0.2310 | +0.0094 [+0.0043, +0.0144] | 0.6737 | 0.6543 | +0.0194 [+0.0088, +0.0298] | 57.9 % → 57.1 % (−0.9 % [−5.3 %, +3.6 %]) |
| hándicap | 121 | 362 | 0.1949 | 0.1887 | +0.0062 [−0.0020, +0.0143] | 0.5790 | 0.5628 | +0.0162 [−0.0057, +0.0380] | 76.3 % → 72.4 % (−3.9 % [−8.2 %, +0.3 %]) |
| total | 118 | 204 | 0.2459 | 0.2350 | +0.0108 [+0.0008, +0.0213] | 0.6848 | 0.6626 | +0.0222 [+0.0011, +0.0441] | 58.7 % → 53.9 % (−4.8 % [−10.4 %, +0.9 %]) |

Dinero: apuestas que haría el modelo solo (su probabilidad × cuota > 1), una unidad cada una.

| Familia | Al último precio: apuestas y retorno [90 %] | A la apertura: apuestas y retorno [90 %] | Apertura contra el cierre [90 %] |
|---|---|---|---|
| ganador | 238: −19.5 % [−31.3 %, −7.9 %] | 195: −17.2 % [−30.0 %, −4.5 %] | 195: −5.5 % [−6.3 %, −4.6 %] |
| hándicap | 258: −8.8 % [−17.8 %, −0.1 %] | 248: −6.7 % [−15.5 %, +1.6 %] | 248: −5.7 % [−6.2 %, −5.3 %] |
| total | 118: −26.8 % [−45.9 %, −7.9 %] | 70: −24.7 % [−47.3 %, −2.7 %] | 70: −4.6 % [−5.7 %, −3.4 %] |

Aperturas descartadas. Defecto conocido de las aperturas que guarda 365Scores: en mercados con línea (sobre todo el
total de NHL) a veces la apertura queda pegada al lado contrario, y el modelo «apuesta» justo a esos precios
imposibles. Por eso, en los mercados con línea, no se usa la apertura (1) de un mercado cuyas aperturas van al revés
que las últimas cuotas entre dos líneas del mismo partido, ni (2) de una línea cuya apertura da por favorito al lado
contrario que su última cuota. Partidos a los que se les quitó alguna, por mercado (nombre interno): Fútbol: ft.ou en
24, ft.ah en 14, count.corners_total en 6, ht.ou en 2 (de 199 partidos); NBA: spread en 63, total en 34 (de 191
partidos); NHL: total en 38, spread en 1 (de 333 partidos). Coste: (2) también quita movimientos reales que cruzan el
50 %; en las familias sin el defecto «apertura contra el cierre» se mueve unas décimas, y más donde hay pocas
apuestas. Aun así, la apertura de un total de NHL sigue siendo el dato menos fiable de este informe.

Lectura:

- Ninguna familia con 200+ selecciones tiene la diferencia a favor del modelo solo.
- Con poca muestra la tienen a favor córners (−0.0065) y hándicap (−0.0067) de fútbol y ganador de NBA (−0.0039); en
  las tres el intervalo incluye el cero: puede ser azar.
- En contra, con intervalo que excluye el cero: ganador (+0.0094 [+0.0043, +0.0144]) y total (+0.0108 [+0.0008,
  +0.0213]) de NHL.
- Dinero al último precio: solo ganador de NBA tiene el intervalo entero por encima de cero (+22.5 % [+3.1 %,
  +42.1 %] en 161 apuestas). Mirando 11 familias, que alguna salga así por suerte pasa unas 4 de cada 10 veces. Quedan
  con el intervalo entero por debajo de cero total de fútbol y las tres de NHL.
- Contra el cierre ninguna es positiva. Las más cercanas a cero son ganador de NBA (−0.6 % [−2.6 %, +1.7 %]) y total
  de fútbol (−0.8 % [−2.2 %, +0.6 %]); el resto está entre −3 % y −7 %, que es el margen de la casa.
- **El artefacto de las aperturas de NHL.** En la primera ronda «apertura contra el cierre» del total de NHL salía
  −0.3 %, casi cero. No era mérito del modelo: en parte de los partidos 365Scores guarda la apertura pegada al lado
  contrario (ejemplo real: total 5.5 con última cuota 1.67 / 2.10 y apertura 2.19 / 1.59, mientras la línea 6.5 no se
  movió), y el modelo «apostaba» justo a esos precios imposibles. Con la lectura de totales de hoy y sin limpiar
  saldría +4.3 % [+1.7 %, +7.1 %]. Con las dos comprobaciones de arriba queda en −4.6 % [−5.7 %, −3.4 %] (70 apuestas),
  como las otras dos familias de NHL (−5.5 % y −5.7 %). Es un defecto conocido de las aperturas guardadas: esa
  columna es la menos fiable del informe y no decide nada.
- Lo que la limpieza cambia en las demás familias con línea: total de fútbol de −0.6 % a −0.8 % (431 → 415 apuestas),
  hándicap de fútbol de −6.1 % a −5.8 % (45 → 37), total de NBA de −6.4 % a −6.6 % (106 → 70), hándicap de NBA igual en
  −6.1 % (190 → 103) y córners de fútbol de −5.1 % a −7.1 % (30 → 26: con tan pocas apuestas, cuatro mueven dos
  puntos). Ninguna cambia de signo.

## 9. El modelo solo contra el mercado, con la regla anterior

Información: no decide. «Regla anterior» = la que mandaba antes de esta rama (200+ selecciones, 30+ partidos y Brier
del modelo igual o menor que el del mercado, por poco que fuera). «Modelo solo con Holm» = lo que se propuso en la
primera ronda (que el modelo, sin mezclar, gane al mercado más allá del azar).

| Deporte | Familia | Partidos | Selecciones | Muestra | Diferencia de Brier [90 %] | Regla anterior | p | p corregido (Holm) | Benjamini-Hochberg | Contracción: P(ventaja > 0) | Modelo solo con Holm |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Fútbol | ambos marcan | 42 | 85 | faltan 115 selecciones | +0.0063 [−0.0026, +0.0155] | no pasa | 0.869 | — | — | — | no pasa |
| Fútbol | córners | 40 | 48 | faltan 152 selecciones | −0.0065 [−0.0216, +0.0079] | no pasa | 0.241 | — | — | — | no pasa |
| Fútbol | ganador | 201 | 597 | llega | +0.0036 [−0.0031, +0.0103] | no pasa | 0.811 | 1.000 | 0.999 | 43 % | no pasa |
| Fútbol | hándicap | 41 | 67 | faltan 133 selecciones | −0.0220 [−0.0489, +0.0122] | no pasa | 0.124 | — | — | — | no pasa |
| Fútbol | total | 201 | 731 | llega | +0.0041 [−0.0012, +0.0096] | no pasa | 0.892 | 1.000 | 0.999 | 38 % | no pasa |
| NBA | ganador | 191 | 191 | faltan 9 selecciones | −0.0039 [−0.0160, +0.0079] | no pasa | 0.297 | — | — | — | no pasa |
| NBA | hándicap | 97 | 279 | llega | +0.0065 [−0.0116, +0.0247] | no pasa | 0.721 | 1.000 | 0.999 | 48 % | no pasa |
| NBA | total | 96 | 211 | llega | +0.0023 [−0.0132, +0.0184] | no pasa | 0.592 | 1.000 | 0.999 | 49 % | no pasa |
| NHL | ganador | 333 | 333 | llega | +0.0094 [+0.0043, +0.0144] | no pasa | 0.999 | 1.000 | 0.999 | 21 % | no pasa |
| NHL | hándicap | 121 | 362 | llega | +0.0062 [−0.0020, +0.0143] | no pasa | 0.894 | 1.000 | 0.999 | 42 % | no pasa |
| NHL | total | 118 | 204 | llega | +0.0108 [+0.0008, +0.0213] | no pasa | 0.956 | 1.000 | 0.999 | 41 % | no pasa |

p = probabilidad de ver una diferencia así o mejor si el modelo no fuera mejor que el mercado. Otras cinco familias de
fútbol solo existen en el registro, con 1 o 2 partidos (tarjetas, faltas, tarjeta roja, total por equipo y gana sin
recibir gol): no admiten intervalo.

**Con la regla anterior no pasaría hoy ninguna familia, y con el modelo solo tampoco.** El caso que importaba era
ganador de NBA: su Brier es menor que el de bwin por muy poco (−0.0039 [−0.0160, +0.0079]; una diferencia así o mejor
saldría 30 de cada 100 veces sin ventaja ninguna) y le faltan 9 selecciones para llegar a 200. Según la revisión
independiente, la regla anterior habría abierto esa puerta con probabilidad 0.99 en cuanto llegara. Con la regla
conectada sigue cerrada hasta que lo demuestre.

## 10. Calibración por tramos

Lo que el modelo dice del lado que ve más probable contra lo que pasó, con toda la evidencia del deporte. Diferencia
= pasa − dice: negativa quiere decir que promete de más.

| Fútbol | Partidos | Selecciones | Dice | Pasa | Diferencia [90 %] |
|---|---|---|---|---|---|
| 50–60 % | 195 | 460 | 55.4 % | 57.0 % | +1.6 % [−2.3 %, +5.4 %] |
| 60–70 % | 175 | 426 | 65.0 % | 69.0 % | +4.0 % [+0.4 %, +7.7 %] |
| 70–85 % | 201 | 645 | 76.4 % | 77.1 % | +0.7 % [−2.4 %, +3.5 %] |
| 85–100 % | 26 | 55 | 88.2 % | 90.9 % | +2.7 % [−10.0 %, +8.6 %] |

| NBA | Partidos | Selecciones | Dice | Pasa | Diferencia [90 %] |
|---|---|---|---|---|---|
| 50–60 % | 132 | 412 | 55.0 % | 60.9 % | +5.9 % [+0.2 %, +11.6 %] |
| 60–70 % | 95 | 194 | 64.1 % | 49.5 % | −14.6 % [−23.3 %, −5.9 %] |
| 70–85 % | 57 | 69 | 75.7 % | 68.1 % | −7.6 % [−19.4 %, +4.5 %] |
| 85–100 % | 6 | 6 | 86.2 % | 66.7 % | −19.6 % sin intervalo |

| NHL | Partidos | Selecciones | Dice | Pasa | Diferencia [90 %] |
|---|---|---|---|---|---|
| 50–60 % | 268 | 380 | 54.9 % | 52.1 % | −2.8 % [−6.8 %, +1.2 %] |
| 60–70 % | 152 | 212 | 64.7 % | 62.7 % | −2.0 % [−6.8 %, +2.8 %] |
| 70–85 % | 130 | 259 | 77.7 % | 74.1 % | −3.5 % [−7.9 %, +0.8 %] |
| 85–100 % | 48 | 48 | 87.4 % | 81.2 % | −6.2 % [−16.3 %, +2.4 %] |

- Fútbol: en el tramo de 70–85 %, donde más apuesta el usuario, dice 76.4 % y pasa 77.1 %. En 60–70 % se queda corto
  (dice 65.0 % y pasa 69.0 %).
- NBA: en 60–70 % promete de más: dice 64.1 % y pasa 49.5 % (194 selecciones de 95 partidos).
- NHL: promete de más en los cuatro tramos, entre 2 y 6 puntos; cada intervalo por separado incluye el cero.

## 11. Otras miradas

Informativas: no deciden, y son muchas miradas sin corregir. «Peso» = la parte del modelo que, mezclada con la cuota,
habría acertado más: 0 quiere decir que el modelo no añade nada a la cuota; 0.5 o más, que el modelo solo ya iguala o
gana al mercado. La mezcla que usa la app gana al mercado cuando ese peso pasa de la mitad del que la app usa (0.075
con el 0.15 por defecto).

| Deporte | Familia | Contra la última cuota | Contra la apertura (partidos: diferencia) | Últimos partidos (partidos: diferencia) | Peso del modelo que habría acertado más [90 %] |
|---|---|---|---|---|---|
| Fútbol | ambos marcan | +0.0074 [−0.0022, +0.0173] | 40: +0.0064 [−0.0021, +0.0155] | 16: +0.0165 [+0.0004, +0.0331] | −1.13 [−3.09, 1.05] |
| Fútbol | córners | −0.0065 [−0.0216, +0.0079] | 35: −0.0080 [−0.0249, +0.0084] | 16: +0.0001 [−0.0237, +0.0218] | 1.31 [−0.65, 3.01] |
| Fútbol | ganador | +0.0054 [−0.0012, +0.0118] | 199: +0.0063 [−0.0001, +0.0125] | 80: +0.0061 [−0.0034, +0.0156] | 0.08 [−0.42, 0.60] |
| Fútbol | hándicap | −0.0067 [−0.0410, +0.0289] | 34: −0.0080 [−0.0415, +0.0268] | 16: +0.0136 [−0.0303, +0.0608] | 0.71 [−0.38, 1.87] |
| Fútbol | total | +0.0045 [−0.0010, +0.0102] | 199: +0.0033 [−0.0019, +0.0085] | 80: +0.0026 [−0.0038, +0.0088] | −0.06 [−0.69, 0.63] |
| NBA | ganador | −0.0039 [−0.0160, +0.0079] | 191: −0.0062 [−0.0179, +0.0054] | 77: +0.0078 [−0.0116, +0.0272] | 0.67 [0.16, 1.23] |
| NBA | hándicap | +0.0065 [−0.0116, +0.0247] | 59: +0.0022 [−0.0218, +0.0271] | 39: −0.0106 [−0.0369, +0.0165] | 0.23 [−0.55, 0.98] |
| NBA | total | +0.0023 [−0.0132, +0.0184] | 75: −0.0001 [−0.0182, +0.0181] | 39: +0.0079 [−0.0137, +0.0288] | 0.36 [−0.57, 1.34] |
| NHL | ganador | +0.0094 [+0.0043, +0.0144] | 333: +0.0067 [+0.0020, +0.0112] | 134: +0.0095 [+0.0017, +0.0174] | −0.88 [−1.61, −0.15] |
| NHL | hándicap | +0.0062 [−0.0020, +0.0143] | 121: +0.0059 [−0.0021, +0.0140] | 49: −0.0086 [−0.0189, +0.0017] | 0.05 [−0.56, 0.64] |
| NHL | total | +0.0108 [+0.0008, +0.0213] | 93: +0.0092 [−0.0002, +0.0188] | 48: +0.0245 [+0.0080, +0.0416] | −0.74 [−1.97, 0.41] |

- Contra la apertura de bwin el dibujo no cambia.
- En el último 40 % de los partidos tampoco aparece una ventaja clara en ninguna familia; total de NHL empeora
  (+0.0245 [+0.0080, +0.0416]).
- Peso: solo en ganador de NBA el intervalo queda entero por encima de cero (0.67 [0.16, 1.23]). Es una mirada de
  once sin corregir: no es una prueba. En ganador de NHL el peso es negativo (−0.88 [−1.61, −0.15]): donde el modelo se
  aparta de la cuota, se aparta hacia el lado equivocado.

## 12. El mejor de N mercados (información: no decide)

En cada partido de la prueba histórica se miran k lados al azar (20 sorteos por partido) y se elige el de más valor
declarado. «Promete» = valor declarado medio del elegido; «devolvió» = su retorno real a la última cuota de bwin;
«corregido» = lo que promete tras restar la suerte esperada del mejor de k (solo donde el modelo trae intervalo: NBA
y NHL). Aquí van 1 lado y todos; la herramienta da también 2, 5 y 10.

| Fútbol, modelo solo: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 199 | −4.9 % | −6.6 % [−10.6 %, −2.4 %] | +1.7 % [−2.5 %, +5.7 %] | — |
| todos (13.4 de media) | 199 | +32.7 % | −7.8 % [−26.3 %, +12.2 %] | +40.5 % [+19.8 %, +59.7 %] | — |

| Fútbol, mezcla con w = 0.15: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 199 | −6.4 % | −6.6 % [−10.6 %, −2.4 %] | +0.1 % [−4.0 %, +4.1 %] | — |
| todos (13.4 de media) | 199 | +0.2 % | −11.6 % [−30.1 %, +8.3 %] | +11.8 % [−8.2 %, +30.3 %] | — |

| NBA, modelo solo: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 191 | −2.7 % | +0.1 % [−4.8 %, +5.1 %] | −2.8 % [−7.8 %, +2.1 %] | −2.7 % |
| todos (7.1 de media) | 191 | +22.7 % | +12.0 % [−4.1 %, +28.5 %] | +10.8 % [−5.9 %, +27.1 %] | −10.9 % |

| NBA, mezcla con w = 0.15: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 191 | −5.0 % | +0.1 % [−4.8 %, +5.1 %] | −5.1 % [−10.1 %, −0.2 %] | −5.0 % |
| todos (7.1 de media) | 191 | −0.7 % | +8.9 % [−7.2 %, +25.7 %] | −9.6 % [−26.4 %, +6.5 %] | −5.9 % |

| NHL, modelo solo: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 333 | −5.4 % | −8.2 % [−10.8 %, −5.6 %] | +2.8 % [+0.2 %, +5.4 %] | −5.4 % |
| todos (5.4 de media) | 333 | +8.6 % | −20.8 % [−29.7 %, −11.7 %] | +29.4 % [+20.2 %, +38.5 %] | −5.7 % |

| NHL, mezcla con w = 0.15: lados mirados | Partidos | Promete | Devolvió [90 %] | Promete − devolvió [90 %] | Corregido |
|---|---|---|---|---|---|
| 1 | 333 | −5.1 % | −8.2 % [−10.8 %, −5.6 %] | +3.1 % [+0.5 %, +5.7 %] | −5.1 % |
| todos (5.4 de media) | 333 | −2.7 % | −22.6 % [−31.9 %, −13.1 %] | +19.9 % [+10.4 %, +29.2 %] | −4.9 % |

Lo que gana por puro azar el mejor de N mercados sin ningún valor, en puntos de valor (cuota 1.80, intervalo del
modelo de ±5 puntos):

| Mercados revisados (N) | Suerte esperada, en desviaciones | w = 0.15 | w = 0.50 | w = 1.00 |
|---|---|---|---|---|
| 1 | 0.00 | 0.0 % | 0.0 % | 0.0 % |
| 10 | 1.54 | 1.3 % | 4.2 % | 8.4 % |
| 30 | 2.04 | 1.7 % | 5.6 % | 11.2 % |
| 100 | 2.51 | 2.1 % | 6.9 % | 13.7 % |
| 300 | 2.88 | 2.4 % | 7.9 % | 15.7 % |
| 1000 | 3.24 | 2.7 % | 8.9 % | 17.7 % |

- Cuantos más lados se miran, más promete el elegido y no por eso devuelve más. En fútbol, con el modelo solo, la
  promesa pasa de −4.9 % (un lado) a +32.7 % (todos) y lo devuelto sigue en negativo (−6.6 % y −7.8 %).
- La mezcla con la cuota es la protección principal: con w = 0.15 la promesa de fútbol baja a +0.2 %.
- En NHL el elegido devolvió 19.9 puntos menos de lo prometido incluso con la mezcla ([+10.4 %, +29.2 %]).
- **La corrección no decide nada.** En NBA quita de más: con la mezcla le resta 5.2 puntos al elegido (de −0.7 % a
  −5.9 %) donde no se midió ningún exceso (el elegido devolvió más de lo prometido, dentro del ruido). La revisión
  independiente lo cifró en 6.3 puntos con el modelo solo, entre un 30 y un 36 % de más frente al valor de mercado del
  elegido. En fútbol, en 80 partidos en los que la revisión calculó el intervalo del modelo, quedó más o menos bien (a
  1.5 puntos del valor de mercado); en las tablas de arriba fútbol no lleva corrección porque sus filas no guardan ese
  intervalo. La función (`core.validation.adjusted_value`) y sus pruebas se conservan.
- **Límite**: aquí hay de 5 a 13 lados por partido. Los dossiers guardados del apartado 2 comparan con cuota 88
  mercados en NBA, 63 en NHL y 490 filas en fútbol (dos casas). El tamaño real del efecto con tantos mercados no se
  puede medir todavía.

## 13. Registro de la app

Lo que hay en la copia del registro (`historial.db`, del 19 al 23 de diciembre). El detalle por familia lo imprime
`tools/validation_report.py`.

| Deporte | Partidos guardados | Con cuota | Selecciones con cuota por partido | Liquidados que cuentan | Selecciones |
|---|---|---|---|---|---|
| Fútbol | 4 | 4 | 194 | 2 | 118 |
| NBA | 4 | 4 | 28 | 0 | 0 |
| NHL | 5 | 5 | 46 | 0 | 0 |

- Con 2 partidos no se calcula ningún intervalo: no se puede concluir nada.
- Con futbol-v8 tres familias hechas solo de mitades empiezan su evidencia de cero (descanso/final, las dos mitades y
  gol en ambas mitades): 4 filas del registro dejaron de contar (de 122 a 118).
- En mi copia los resultados de NBA y NHL acaban el 21/12 y los partidos del registro son posteriores.
- Un partido que esté en el archivo de la prueba histórica y en el registro cuenta una sola vez, con la fila del
  registro (hoy no hay ninguno repetido).

## 14. Tamaño de la prueba y correcciones, con datos inventados (una sola mirada)

Son los estudios de la primera ronda (`tools/validation_study.py`); la revisión independiente los repitió por su
cuenta (Holm igual a una referencia en 2000 vectores al azar; cuatro formas de sacar el p coinciden a 0.013; tamaño
cerca del 5 %).

Veces que cada forma de sacar el p da por bueno un modelo que no es mejor que el mercado, en el peor de seis casos
(20 000 repeticiones). Deberían ser 5 %, 1 % y 0.5 %:

| Partidos | Variante | Al 5 % | Al 1 % | Al 0.5 % |
|---|---|---|---|---|
| 30 | percentil | 6.39 % | 1.85 % | 1.10 % |
| 30 | bootstrap-t | 6.42 % | 1.64 % | 0.94 % |
| 30 | t de Student con el error del remuestreo | 5.41 % | 1.08 % | 0.50 % |
| 60 | percentil | 5.93 % | 1.46 % | 0.83 % |
| 60 | bootstrap-t | 6.09 % | 1.57 % | 0.87 % |
| 60 | t de Student con el error del remuestreo | 5.33 % | 1.08 % | 0.57 % |
| 150 | percentil | 5.54 % | 1.24 % | 0.62 % |
| 150 | bootstrap-t | 5.53 % | 1.29 % | 0.66 % |
| 150 | t de Student con el error del remuestreo | 5.42 % | 1.08 % | 0.53 % |
| 300 | percentil | 5.45 % | 1.13 % | 0.60 % |
| 300 | bootstrap-t | 5.54 % | 1.20 % | 0.66 % |
| 300 | t de Student con el error del remuestreo | 5.23 % | 1.05 % | 0.55 % |

Se usa la t de Student con el error del remuestreo: es la única que cumple con 30 partidos. Al nivel que la regla usa
de verdad (0.139 % o menos) la comprobación es la del apartado 7: 0.112 % con una línea por partido.

Cómo corregir por las familias examinadas (8 familias, 2000 repeticiones, una sola mirada, el modelo solo contra el
mercado):

| Escenario | Regla | Alguna etiqueta falsa | Etiquetas falsas de media | Ventajas reales encontradas |
|---|---|---|---|---|
| ninguna familia con ventaja | regla anterior | 99.4 % | 4.01 | — |
| ninguna familia con ventaja | prueba sin corregir | 32.6 % | 0.40 | — |
| ninguna familia con ventaja | Holm | 4.7 % | 0.05 | — |
| ninguna familia con ventaja | Benjamini-Hochberg | 5.0 % | 0.06 | — |
| ninguna familia con ventaja | contracción | 5.1 % | 0.06 | — |
| una con ventaja real de 0.010 | regla anterior | 98.6 % | 3.54 | 100.0 % |
| una con ventaja real de 0.010 | prueba sin corregir | 28.7 % | 0.35 | 94.2 % |
| una con ventaja real de 0.010 | Holm | 4.6 % | 0.05 | 76.8 % |
| una con ventaja real de 0.010 | Benjamini-Hochberg | 7.5 % | 0.09 | 77.5 % |
| una con ventaja real de 0.010 | contracción | 6.6 % | 0.08 | 46.9 % |
| tres con ventaja real de 0.010 | regla anterior | 95.9 % | 2.53 | 99.2 % |
| tres con ventaja real de 0.010 | prueba sin corregir | 22.1 % | 0.25 | 83.8 % |
| tres con ventaja real de 0.010 | Holm | 3.9 % | 0.04 | 60.4 % |
| tres con ventaja real de 0.010 | Benjamini-Hochberg | 9.4 % | 0.11 | 69.4 % |
| tres con ventaja real de 0.010 | contracción | 6.7 % | 0.07 | 63.3 % |
| todas peores que el mercado por 0.005 | regla anterior | 78.0 % | 1.49 | — |
| todas peores que el mercado por 0.005 | prueba sin corregir | 6.9 % | 0.07 | — |
| todas peores que el mercado por 0.005 | Holm | 0.5 % | 0.01 | — |
| todas peores que el mercado por 0.005 | Benjamini-Hochberg | 0.5 % | 0.01 | — |
| todas peores que el mercado por 0.005 | contracción | 1.3 % | 0.01 | — |

- La regla anterior daba de media 4 etiquetas falsas de 8 sin ninguna ventaja real: una moneda al aire por familia.
- **Corrección a lo dicho en la primera ronda**: «encuentra una ventaja de 0.010 el 76.8 % de las veces» era la mejor de
  las ocho familias, no la media. Por familia el rango iba de 5.8 % a 76.8 % (una familia como ganador de NBA, 13.0 %;
  con su ventaja medida de 0.0039, 2.9 %). La potencia de la regla conectada, familia a familia, está en el apartado 6.

Una familia sin ventaja, mirada cada vez que llega un partido (del partido 67 al 400; 10 000 repeticiones):

| Regla | Con etiqueta en una sola mirada | Parte de los días con etiqueta | Con etiqueta algún día |
|---|---|---|---|
| regla anterior | 50.4 % | 50.1 % | 86.4 % |
| prueba al 5 % | 5.0 % | 5.0 % | 22.1 % |
| prueba al 0.83 % (6 familias) | 0.9 % | 0.9 % | 5.6 % |
| prueba al 0.5 % | 0.6 % | 0.5 % | 3.6 % |

Esto es lo que arregla la revisión mensual con el riesgo repartido (apartado 5).

## 15. Qué no está demostrado y límites

- **Que algún modelo supere a la casa**: no está demostrado en ninguna familia de ningún deporte, ni solo ni mezclado
  con la cuota.
- **El 5 % es de un año de revisiones** (12) y de los tres deportes juntos. Cada año nuevo vuelve a gastar otro 5 %.
- **La prueba sortea partidos, no meses.** Si toda la evidencia de una familia es de un mes raro, ese «clima» mueve
  todas las filas a la vez y la prueba no lo ve como una sola observación. Medido en el total de NBA (todo diciembre):
  el modelo se inclina 1.5 puntos porcentuales hacia el «más de» y en esas 211 filas el «más de» salió 9.8 puntos
  porcentuales más de lo que decía la cuota; eso solo explica −0.0004 de los −0.0007 que hoy se le miden a la mezcla,
  unas 0.3 veces su error típico, cuando el listón pide unas 3.3. Hoy no cambia nada; con una familia que pasara por
  poco y con pocos meses habría que mirarlo.
- **Regenerar el archivo de evidencia con otro modelo es volver a mirar** los mismos partidos, y esas miradas no están
  en la cuenta de 12 (hoy mismo se regeneraron las filas de fútbol con futbol-v8). No se debe elegir la versión de un
  modelo por su veredicto aquí.
- **El peso w se sigue ajustando por selecciones**, no por partidos (no se tocó: el encargo era conservar la
  estimación de hoy). Tres líneas vecinas pesan como tres en ese ajuste, que se enciende a las 200 selecciones. Hoy
  apenas influye porque el freno del ajuste domina.
- La prueba histórica no es una prueba limpia: los ajustes de los modelos se eligieron mirando esta misma temporada,
  y eso favorece al modelo, no al mercado.
- La prueba histórica compara con bwin; el usuario apuesta en Rushbet o BetPlay. No hay historia de esas cuotas. Pasar
  la prueba no es ganar dinero: el margen de la casa sigue ahí.
- El registro de la app es demasiado corto (2 partidos de fútbol liquidados que cuentan; ninguno de NBA ni NHL en mi
  copia). Todo lo medido viene de la prueba histórica.
- **Fútbol.** Las filas de fútbol del archivo de la app las regeneró hoy el líder con futbol-v8 y la prueba
  retrospectiva corregida (155 partidos, 1120 selecciones, guardadas por día). Mi copia de los datos da 199 partidos
  con el mismo código y sumas algo distintas en los días comunes; no pude comprobar la causa porque no tengo las filas
  del líder. El veredicto es el mismo con las dos. Mientras las filas de fútbol vayan por día, fútbol se juzga por días
  con partidos y, si un partido del registro cae en un día del archivo, el registro sustituye ese día entero.
- **Las aperturas de bwin** que guarda 365Scores tienen el defecto del apartado 8. Solo afectan a la columna «apertura
  contra el cierre», que es información. Aun limpiada, la del total de NHL es el dato menos fiable del informe.
- La corrección del mejor de N no decide nada y no se pudo comprobar con el número real de mercados de un dossier
  (decenas en NBA y NHL, cientos en fútbol).
- No se pudo medir qué devolvieron las selecciones que la app enseñó como CON VALOR o CANDIDATA: el registro copiado
  no trae esa tabla.
- De los tres dossiers guardados de fútbol que pedía el antes y después solo se puede rehacer uno sin red (AC
  Milan–Como); los otros dos partidos son posteriores a mi copia de los datos.
- Con unos 30 partidos los intervalos del 90 % cubren algo menos (87–88 %).

## 16. Decisiones tomadas y qué pasa si están mal

1. **Se juzga la mezcla, no el modelo solo** (fallo del líder). Si está mal: una familia cuyo modelo solo no gana a la
   casa puede llevar la etiqueta; es lo que la etiqueta afirma (que mezcla × cuota − 1 es real), y el riesgo de
   etiqueta falsa es el mismo.
2. **Revisión el día 1 de cada mes, 5 % al año repartido entre 12 revisiones y 3 deportes.** Si es estricto: una
   ventaja real tarda más en verse (apartado 6). Si es laxo: 1 de cada 20 años daría alguna etiqueta a una familia sin
   ventaja.
3. **Un tercio del riesgo por deporte y Holm dentro del deporte**, en vez de un solo Holm entre los tres deportes (me
   aparto de la letra del fallo). Motivo: la app de un deporte no lee el registro de los otros dos y contaría familias
   de menos. Si está mal: un deporte con pocas familias examinadas tiene el listón algo más bajo que con el Holm global
   y uno con muchas, algo más alto; el tercio de un deporte que no puede dar etiquetas (NHL hoy) no se aprovecha.
4. **Las familias con la etiqueta apagada por configuración cuentan entre las examinadas** (me aparto del valor por
   defecto del líder). Motivo: si no contaran, encender el interruptor cuando su prueba ya se ve bien sería elegir
   después de mirar. Si está mal: suben el listón de las demás de su deporte (apartado 6: con dos familias más,
   hasta 8 puntos menos de potencia a los tres meses y hasta 5.5 a los seis).
5. **30 grupos independientes para examinar** (partidos; días en la evidencia guardada por día). Si está mal: una
   familia de fútbol con 200 selecciones en menos de 30 días con partidos espera a tener 30.
6. **Bandera nueva «Sin prueba»** en fútbol en vez de convertir esas filas en «Sin valor». Así el registro sigue
   guardando qué filas habrían sido valor y se podrá medir qué devuelven. Si está mal: una palabra más en dossier,
   tablas y prompt.
7. **El monto sugerido queda en cero en toda fila de una familia sin aprobar**, también la columna interna del cuarto
   de Kelly. Si está mal: quien exportaba esa columna para mirar la fórmula ya no la ve en esas familias.
8. **Evidencia: gana la fila del registro** y el cruce es por deporte, familia y partido (no por mercado: bwin y Kambi
   no cotizan las mismas líneas). Si está mal: se pierden los mercados del archivo de ese partido que el registro no
   tenga; nunca se cuenta dos veces.
9. **El archivo de evidencia de la rama**: fútbol tal como lo publicó el líder (por día) y NBA y NHL por partido, con
   las mismas sumas por día que lo publicado (265 días comparados, mayor diferencia 3e-8). Si está mal: nada cambia en
   los pesos; solo cambia cómo se agrupa para la prueba.
10. **Aperturas**: fuera las que contradicen a las últimas cuotas entre líneas o dan por favorito al otro lado. Si
    está mal: se pierden movimientos reales que cruzan el 50 %; en las familias sin el defecto la cifra se mueve entre
    −0.2 y +0.3 puntos, y 2 puntos en córners de fútbol, que solo tiene 30 apuestas (apartado 8).
11. **Decide el Brier; el log loss y la calibración se enseñan.** Si está mal: una familia demasiado segura en los
    extremos podría pasar.
12. **Los suelos no se tocan** (200 selecciones, 30 partidos), tampoco por las líneas repetidas: no se encontró ningún
    caso en que hagan pasar mal a una familia (apartado 7).

## 17. Vecinos conocidos y preguntas

Trabajo de otras ramas que toca esta regla (no se diseñó para ellos, pero la regla ya dice qué pasa):

- **Filas de jugadores en NBA y NHL.** Cuando se registren y liquiden llegarán a 200 selecciones en días. Su etiqueta
  está apagada por configuración; contarán entre las examinadas de su deporte y subirán el listón de las demás.
- **Primera mitad y primer cuarto de NBA.** Tendrán probabilidad solo como información y grupo propio en
  `core.mixing.group`. Cuando lleguen a los suelos serán familias examinadas de más en NBA.
- **`README.md`** (lo edita el líder) lista las banderas de fútbol en dos sitios (pestaña «Cuotas y valor» y «Valor») y
  le falta «Sin prueba».

Preguntas que solo el usuario puede contestar:

1. Con esta regla CON VALOR tardará meses en encenderse incluso donde haya ventaja de verdad (apartado 6). ¿Está bien
   un riesgo del 5 % al año, o prefiere aceptar más riesgo para verla antes?
2. ¿Quiere que los suelos cuenten partidos en vez de selecciones cuando una casa da varias líneas del mismo partido?
   No hace falta para que la regla sea segura; solo cambiaría cuándo empieza a examinarse una familia.

## 18. Cómo repetirlo

```
python -m tools.validation_report DATOS --rebuild FILAS --evidence config/w_evidence.csv --out informe.md --tables TABLAS
python -m tools.validation_report DATOS --rows FILAS --evidence config/w_evidence.csv --today 2026-12-23 --out informe.md
python -m tools.validation_season
python -m tools.validation_season risk lines
python -m tools.validation_study
python -m pytest -q tests/test_validation.py tests/test_validation_gate.py tests/test_validation_season.py tests/test_validation_report.py tests/test_validation_study.py tests/test_value.py tests/test_sports_selection.py tests/test_core_quality.py
```

- La primera regenera las filas con el modelo de la rama (fútbol, unos 5 minutos; DATOS debe ser la carpeta `data` de
  `FOOTBALL_DATA_DIR`) y escribe las tablas de los apartados 4 y 8 a 13. La segunda reutiliza filas ya regeneradas.
- La tercera da los apartados 5, 6 y 7 (entre 5 y 10 minutos); la cuarta, solo el riesgo con familias inventadas y las
  líneas repetidas (unos 4 minutos). La quinta, las tablas del apartado 14 (unos 5 minutos).
- No descargan nada y no escriben en la carpeta de datos. Semilla fija: dos corridas dan el mismo resultado.
- El antes y después del apartado 2 se hizo con dos guiones que no están en el repositorio (rehacen un dossier guardado
  sin red, con el árbol de `main` y con el de la rama); sus rutas y salidas van en la entrega al líder.
