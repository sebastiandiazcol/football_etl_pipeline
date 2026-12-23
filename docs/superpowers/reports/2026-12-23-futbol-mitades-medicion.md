# Sección 4, fútbol: goles por mitad sacados del partido completo

Rama de origen `futbol-mitades` (salía de `480b2b1`); sus commits se reaplicaron sobre `main` (`b5f011e`) y se publicaron el
23/12/2026 como `futbol-v8`. La sección 10 trae lo que añadió la revisión independiente antes de publicar, que corrige o
matiza varias cifras de este informe. Todo sale de partidos ya jugados, analizados
como si faltara por jugarlos: cada uno solo con partidos anteriores. Se midió con la prueba corregida de la rama
`futbol-backtest-rivales` (un rival solo tiene fuerza en la prueba si la base guarda al menos 5 partidos suyos antes de
la fecha; así el factor por rival promedia 1.06, como en la app, y no 1.17). «Error» es el log loss: menos es mejor.
Entre corchetes, el intervalo del 90 % remuestreando partidos enteros: si no cruza el cero, la diferencia no se explica
por azar.

## Lo que salió

1. **Qué cambia.** Antes cada mitad se estimaba con los goles de esa mitad en los últimos partidos y luego se
   reescalaba para que 1T + 2T diera el partido. Ahora cada mitad es lo esperado del partido completo por su parte
   típica: 44 % en el 1T y 56 % en el 2T, la misma para los dos equipos. Es un solo número en
   `config/sports/football.toml` (`[goals] first_half_share`), en lugar de los que convivían en el código de goles
   (0.44 en `analysis/league.py` y 0.45 en dos sitios de `analysis/models.py`; el 0.43 del motor de la rama
   `futbol-goles` no está en esta rama). El 0.455 de `football.toml` mide otra cosa y se queda: sección 1.
2. **De dónde sale el 44 %.** De contar goles, no de buscar el número que mejor predice: en los 492 partidos de liga
   guardados con marcador al descanso, 653 de 1,493 goles cayeron en el 1T: 43.7 % [41.6 %, 45.9 %]. Entre ligas y
   entre equipos no se ve diferencia más allá del azar.
3. **Predice mejor o igual, nunca peor más allá del azar.** En 223 partidos de liga el error de los mercados de mitades
   baja de 0.9440 a 0.9211 (−0.0229 [−0.0334, −0.0125]). La ganancia está donde algún equipo tiene menos de 15 partidos
   anteriores (−0.0290 [−0.0413, −0.0166], 170 partidos). Con 15 o más, que es donde corre la app, empata
   (−0.0033 [−0.0229, +0.0151], 53 partidos). Con 40 partidos por equipo sale lo mismo que con 20.
4. **La banda no se estrecha por haber fijado el reparto.** Con el reparto fijo, la banda de los mercados de mitades
   bajaba de 0.197 a 0.111 de ancho. Se le devolvió lo que no se sabe del reparto: en cada remuestreo la parte del 1T de
   cada equipo se mueve alrededor de 0.44 con desviación 0.037. Así queda en 0.128 y su cobertura en los partidos de
   selección es 0.968, contra 0.951 de la banda de hoy. La regla para elegir se escribió antes de medir.
5. **En la única mirada a los partidos no vistos la cobertura quedó por debajo de la de hoy** (0.86 contra 0.98). Un
   modelo exacto con esas mismas bandas daría 0.88 por puro azar (y 0.78 o menos una de cada veinte veces), así que los
   resultados no contradicen la banda, pero tampoco la confirman. No se retocó después de mirar.
6. **Las etiquetas no prometen de más.** Las selecciones de mitades con etiqueta «Alta» pasan de 17 % a 31 % de las
   filas (27 % a 47 % en los no vistos). Dicen 84.9 % y pasa 85.3 % (selección); dicen 84.7 % y pasa 85.2 % (no
   vistos). No se limitó ninguna etiqueta.
7. **Contra bwin no hay nada que reclamar.** En las 308 selecciones de mitades con cuota de bwin (40 partidos, del 5 al
   18 de diciembre) el modelo queda más cerca del mercado que antes, pero bwin sigue prediciendo mejor que el modelo con
   cualquiera de los dos repartos.

## 1. La parte de los goles que cae en el primer tiempo

Fuente: tabla `fact_team_match` de la base Gold (copia del 22/12/2026), filas con marcador al descanso; en las 1,542
filas las dos mitades suman el marcador final. Solo se cuentan goles: ni modelo ni log loss. Script: `lab2/share.py`.

| Qué | Parte en el 1T |
|---|---|
| Goles, partidos de liga (492 partidos, 1,493 goles) | 0.4374 [0.4163, 0.4585] |
| Goles, con lo guardado antes de cada uno de los 223 partidos de la prueba | de 0.4220 a 0.4410 (media 0.4343) |
| Goles, todos los partidos oficiales (2,243 goles) | 0.4329 [0.4157, 0.4501] |
| Goles del local / del visitante | 0.440 / 0.434 |
| Remates | 0.4557 [0.4487, 0.4631] |
| Tiros a puerta | 0.4490 [0.4367, 0.4615] |
| Córners | 0.4606 [0.4483, 0.4727] |

- **Entre ligas** (LaLiga 0.427, Premier 0.439, Serie A 0.457, Bundesliga 0.380 con 129 goles, Ligue 1 0.465 con 71
  goles): no hay diferencia más allá del azar (chi² = 2.94 con 4 grados de libertad, p = 0.57).
- **Entre equipos**: la diferencia estimada es 0 en los tres cortes (goles marcados, recibidos, todos los de sus
  partidos). Lo más que podrían diferir sin que estos datos lo descarten: 0.025 (marcados), 0.065 (recibidos), 0.035
  (todos los goles). Cuadra con lo que se mide en la sección 2: con 20 partidos, la parte del 1T de un equipo es casi
  todo azar, y estimarla por separado no ayuda.
- **Valor en la configuración: 0.44.** Es 0.4374 con dos decimales; su propia incertidumbre es 0.013, así que un tercer
  decimal sería precisión falsa.
- **No es el mismo número que usa el motor de remates y córners** (`[count_engine] first_half = 0.455`): ese es la
  parte de los remates y córners, se validó con ese valor y la medida de aquí lo confirma (0.456 y 0.461). Los goles
  caen menos en el 1T (0.437). Por eso quedan dos números en la configuración, cada uno con su comentario.

## 2. Qué tanto mejora

Universo: los 223 partidos de liga de la prueba (los 23 de copas y Europa, aparte). Conjunto de mercados de mitades fijado
en la primera ronda: 1X2 del 1T, totales 0.5 y 1.5 del 1T, 1X2 del 2T, totales 0.5 y 1.5 del 2T y descanso/final. Se
compara «mitades nuevas» menos «hoy»; negativo = mejor. La columna de 20 y la de 40 son los dos tamaños de muestra que
usa la app. En la prueba cada partido usó la parte del 1T conocida antes de jugarse (de 0.422 a 0.441); con el 0.44 fijo
de la configuración sale lo mismo (segunda tabla).

Regla escrita antes de correr: **se queda si en ningún grupo es peor más allá del azar.**

| Grupo | Partidos | Error de hoy | Nuevo − hoy, 20 partidos | Nuevo − hoy, 40 partidos |
|---|---|---|---|---|
| Selección (primer 60 %) | 134 | 0.9466 | −0.0243 [−0.0386, −0.0102] | igual: nadie tenía más de 20 partidos anteriores |
| No vistos (último 40 %) | 89 | 0.9400 | −0.0208 [−0.0368, −0.0060] | −0.0202 [−0.0365, −0.0052] |
| Todos | 223 | 0.9440 | −0.0229 [−0.0334, −0.0125] | −0.0227 [−0.0331, −0.0123] |
| Los dos equipos con 15 o más anteriores | 53 | 0.9187 | −0.0033 [−0.0229, +0.0151] | −0.0023 [−0.0223, +0.0161] |
| Alguno con menos de 15 | 170 | 0.9519 | −0.0290 [−0.0413, −0.0166] | −0.0290 [−0.0413, −0.0167] |
| Copas y Europa (aparte) | 23 | 0.9484 | −0.0168 [−0.0392, +0.0055] | −0.0166 [−0.0391, +0.0058] |

Con el 0.44 fijo, que es lo que corre en la app: selección −0.0247 [−0.0388, −0.0108]; no vistos −0.0212 [−0.0373,
−0.0063]; todos −0.0233 [−0.0337, −0.0130]; 15 o más −0.0033 [−0.0228, +0.0149]; menos de 15 −0.0296 [−0.0418, −0.0174].

**Regla aplicada:** en ningún grupo el intervalo queda por encima de cero. Se queda. En el grupo de 15 o más empata.

Por familia, los 223 partidos con 20 por equipo:

| Familia | Nuevo − hoy |
|---|---|
| 1X2 del 1T | −0.0341 [−0.0617, −0.0065] |
| 1X2 del 2T | −0.0421 [−0.0635, −0.0211] |
| Descanso/final | −0.0676 [−0.1009, −0.0347] |
| Goles de cada equipo, 1T / 2T | −0.0146 / −0.0210 (las dos más allá del azar) |
| Totales del 1T / del 2T | −0.0037 / −0.0071 (dentro del azar) |

En el grupo de 15 o más todas las familias quedan dentro del azar; la peor es la de totales del 1T, +0.0117 [−0.0024,
+0.0266].

Nivel de goles (el total del partido es el mismo en las dos versiones: 3.055 esperados contra 2.996 reales):

| Mitad | Reales | Hoy | Nuevo, parte conocida antes de cada partido | Nuevo, 0.44 fijo (lo que corre en la app) |
|---|---|---|---|---|
| 1T | 1.336 | 1.331 | 1.327 | 1.344 |
| 2T | 1.659 | 1.724 | 1.729 | 1.711 |

El exceso del total cae en el 2T con cualquiera de los dos repartos. En la zona de 60 % a 85 % los mercados de mitades
de hoy dicen 72.2 % y pasa 72.0 %; los nuevos dicen 72.4 % y pasa 73.6 % (−0.011 [−0.023, +0.001]).

## 3. La banda

La banda de cada probabilidad sale de recalcular el partido 400 veces con las muestras de los dos equipos sorteadas de
nuevo (percentiles 5 y 95). Antes, en cada sorteo también cambiaba el reparto entre mitades; con el reparto fijo eso
desaparece y la banda de los mercados de mitades se estrecha sola. Eso cambia las etiquetas: «Alta» pide, entre otras
cosas, un ancho de 12 puntos o menos.

### Lo que se fijó antes de medir

- **Cuatro bandas para los mercados de mitades.** T: la de hoy. F: reparto fijo. F1: en cada sorteo la parte del 1T se
  mueve igual para los dos equipos con desviación 0.013 (la incertidumbre de la medida de la liga). F2: se mueve por
  separado para cada equipo con desviación 0.037 = raíz de (0.035² + 0.013²): lo más que los equipos pueden diferir sin
  que los datos lo descarten, junto con la incertidumbre de la medida.
- **Cobertura.** Todas las selecciones de mitades que la app ordena, un lado por mercado (el que el modelo favorece).
  Dentro de cada mitad, diez grupos del mismo tamaño según la probabilidad dicha. El error de un grupo es lo que pasó
  menos lo que se dijo. Una selección está cubierta si su banda alcanza a contener ese error. Al lado, la cobertura que
  daría el puro azar si las probabilidades fueran exactas (marcadores simulados mil veces con el propio modelo).
- **Regla.** En los partidos de selección, con 20 y con 40: la primera de F, F1, F2 cuya cobertura no quede por debajo
  de la de hoy. Si ninguna llega, F2 (no se ensancha más de lo que los datos del reparto permiten) y se dice cuánto
  falta.
- **Etiquetas.** Si las «Alta» de la banda elegida prometen más de lo que pasa, con intervalo que no cruza el cero,
  y las de hoy no, las etiquetas de mitades se limitan a «Media». Si no, quedan como salgan.
- **Una sola mirada a los no vistos**, y dicha como lo que es: partidos ya mirados tres veces (mi veredicto de la
  primera ronda, mis dos arreglos simples y la revisión).
- Variantes que esto permite: 3 bandas × 2 tamaños de muestra. No se tocó nada más después de ver números.

### Partidos de selección (134; con 20 y con 40 es la misma muestra)

| Banda | Ancho medio | Alta / Media / Baja | Cobertura | Por azar si el modelo fuera exacto (media; percentil 5) | Dónde cae lo observado |
|---|---|---|---|---|---|
| T, hoy | 0.197 | 17.3 / 38.6 / 44.1 % | 0.951 | 0.973; 0.938 | percentil 13 |
| F, reparto fijo | 0.111 | 40.4 / 50.5 / 9.1 % | 0.932 | 0.879; 0.789 | percentil 85 |
| F1, común | 0.113 | 39.2 / 51.6 / 9.2 % | 0.944 | 0.894; 0.806 | percentil 84 |
| F2, por equipo | 0.128 | 31.3 / 56.0 / 12.7 % | 0.968 | 0.936; 0.861 | percentil 77 |

**Regla aplicada:** F (0.932) y F1 (0.944) quedan por debajo de la de hoy (0.951); F2 (0.968) no. **Entra F2.**
Lectura de la columna del azar: ninguna banda queda contradicha por los resultados; con estos partidos los resultados no
alcanzan a distinguirlas, así que la elección descansa en la regla y en lo que los datos del reparto permiten.

Dentro de cada familia (vista secundaria, no usada para elegir), cobertura T / F / F2: totales 0.972 / 0.533 / 0.701;
resultado 0.857 / 0.788 / 0.805; hándicap 0.924 / 0.882 / 0.935; goles de un equipo 0.999 / 0.988 / 0.999. El ancho
baja lo mismo en todas las familias de T a F (44 % a 46 %); los totales son los más estrechos en valor absoluto.

### La única mirada a los no vistos (89 partidos ya mirados tres veces)

| Banda | Ancho medio | Alta | Cobertura con 20 / con 40 | Por azar si exacto (media; percentil 5) | Dónde cae lo observado |
|---|---|---|---|---|---|
| T, hoy | 0.190 | 27.5 % | 0.984 / 0.989 | 0.949; 0.890 | percentil 92 / 96 |
| F2 | 0.124 | 47.0 % | 0.858 / 0.845 | 0.880; 0.783 | percentil 31 / 25 |

Aquí F2 queda **por debajo** de la de hoy (en selección quedaba por encima). Lo observado está dentro de lo que el azar
da para un modelo exacto con esas bandas, así que no la contradice ni la confirma. **No se retocó:** una banda más ancha
subiría este número, pero se estaría eligiendo con los partidos que son para el veredicto.

### Etiquetas (un lado por mercado; lo dicho menos lo que pasó)

| Parte | Banda | «Alta»: selecciones | Dice | Pasa | Diferencia | «Alta» entre 60 % y 85 % |
|---|---|---|---|---|---|---|
| Selección | T | 778 | 89.4 % | 88.6 % | +0.008 [−0.013, +0.031] | 99 sel.: 79.6 / 78.8 |
| Selección | F2 | 1,452 | 84.9 % | 85.3 % | −0.004 [−0.022, +0.012] | 438 sel.: 76.9 / 78.1 (−0.012 [−0.042, +0.018]) |
| No vistos | T | 826 | 88.1 % | 87.5 % | +0.006 [−0.014, +0.026] | 139 sel.: 77.8 / 75.5 |
| No vistos | F2 | 1,455 | 84.7 % | 85.2 % | −0.006 [−0.025, +0.015] | 464 sel.: 76.6 / 77.6 (−0.010 [−0.040, +0.021]) |

«Media» y «Baja» con F2: selección 73.1 / 72.3 y 60.7 / 60.7; no vistos 68.7 / 68.9 y 58.3 / 59.6. **Regla aplicada:**
ninguna etiqueta promete más de lo que pasa, en ninguna de las dos partes. No se limita nada. En la zona que le
interesa al usuario (60 % a 85 %) hay entre tres y cuatro veces más selecciones «Alta» que antes (438 contra 99 en
selección; 464 contra 139 en no vistos) y su piso (P05) promedia 72 %.

### Después de decidir: cómo leer ese 0.86 (descripción; no estaba en el plan y no se usó para elegir)

- **La misma cobertura en los mercados del partido completo**, con la banda que la app ya muestra: 0.960 en selección
  (por azar 0.945) y 0.935 en no vistos (por azar 0.911); ancho 0.143 y 0.135. Las mitades con F2 quedan con bandas del
  mismo orden que las del partido completo.
- **bwin como regla**: parte de las selecciones con cuota cuya banda contiene la probabilidad sin margen del cierre de
  bwin. Partido completo, banda de la app: 0.656 (1,725 selecciones, 161 partidos). Mitades: T 0.825; F 0.676; F1 0.708;
  F2 0.802 (469 selecciones, 35 partidos, todos del tramo no visto). Con F2 la banda contiene al mercado casi tantas
  veces como la de hoy siendo un tercio más estrecha, porque la estimación quedó más cerca del mercado (distancia media
  0.051 → 0.037). Con el reparto fijo habría caído a 0.68. Son 35 partidos: sirve de descripción, no de prueba.

## 4. Lo que quedó instalado, y que la app da lo que se midió

- `analysis/models.py`: `HALF_SPLIT = "match"`; `first_half_goal_share()` y `first_half_share_sd()` leen la
  configuración; `draw_first_half_shares(rng)` sortea la parte de cada equipo. El reparto anterior sigue disponible
  (`HALF_SPLIT = "model"`) para poder repetir la comparación.
- `analysis/confidence.py`: las mitades salen del partido completo; el remuestreo usa un generador propio para el
  reparto, así que las bandas del partido completo y de los conteos no cambian ni un decimal (hay prueba).
- `analysis/league.py`: los promedios de liga por mitad leen el mismo número.
- `config/sports/football.toml`: `[goals] first_half_share = 0.44`, `first_half_share_sd = 0.037`, versión `futbol-v8`.
- Textos: la sección de método del paquete (`analysis/dossier.py`) y el `README.md` ya no dicen «reescaladas».

Comprobación (`lab2/prod_check.py`): el análisis real de la rama, con 400 remuestreos, en 3 partidos de liga repartidos
en la muestra, contra las tablas con las que se midió: probabilidades iguales (diferencia 0.0), P05 y P95 iguales hasta
2·10⁻⁸, etiquetas iguales, 1T + 2T = partido exacto.

La banda exactamente como corre en la app (0.44 fijo donde la prueba usó la parte conocida antes de cada partido):
selección 0.992 (aquí el 0.44 ya «vio» estos partidos, porque se midió con todos; el número limpio es el 0.968 de
arriba); no vistos 0.863 con 20 y 0.867 con 40 (por azar 0.881; percentil 5: 0.779). «Alta» en no vistos: 1,453
selecciones, dicen 84.6 % y pasa 85.3 %.

## 5. Qué pasa con la evidencia guardada para el peso w

El peso w de cada familia sale de dos sitios: el archivo `config/w_evidence.csv` (la prueba histórica contra bwin, que
`tools/market_backtest.py` genera con el código del día) y el registro de predicciones ya liquidadas. **Las familias no
separan períodos**: `core.mixing.group` mira el tipo de mercado y deja fuera el período, así que el total de goles del
1T cae en «total» junto al del partido, y el 1X2 del 1T y del 2T caen en «ganador». Por eso `evidence_since` no puede
poner en cero solo la parte de mitades: o se reinicia la familia entera, y se pierde la evidencia del partido completo,
cuyo cálculo no cambió, o se deja. **Se deja.** Cuánto pesa esa parte: en el archivo regenerado, 308 de 1,468 filas son
de mitades (158 de 584 en «ganador», 111 de 708 en «total», 39 de 79 en «ambos marcan»), todas del 5 al 18 de diciembre,
que es desde cuando hay cuotas de bwin para mitades. Con las mitades nuevas esas filas cambian y las del partido
completo no (diferencia máxima 0.0). En el registro, lo anotado con v7 o antes para mercados de 1T y 2T sigue contando
dentro de «ganador», «total» y las demás; cuántas filas son no lo puedo ver, porque el registro vive en la base externa
del usuario, que no toco. **Las tres familias hechas solo de mitades** (descanso/final, gana ambas mitades, gol en ambas
mitades) sí empiezan de cero en v8: va en un commit aparte (`1b532a1` en `main`) que se puede quitar solo.

w por familia como lo calcula `core/mixing.py` (selecciones y partidos entre paréntesis). Regenerado en mi carpeta de
trabajo, **no** en `config/w_evidence.csv`:

| Familia | Archivo guardado | Código de hoy, prueba vieja | Prueba corregida | Prueba corregida + mitades nuevas |
|---|---|---|---|---|
| ganador | 0.126 (449; 155) | 0.130 (584; 199) | 0.117 | 0.132 |
| total | 0.107 (546; 155) | 0.113 (708; 199) | 0.132 | 0.107 |
| ambos marcan | 0.15 por defecto (59) | por defecto (79) | por defecto | por defecto |
| córners | 0.15 por defecto (32) | por defecto (48) | por defecto | por defecto |
| hándicap | 0.15 por defecto (34) | por defecto (49) | por defecto | por defecto |

- **Ningún movimiento sale del azar.** Cada w tiene un intervalo del 90 % de más o menos 0.00 a 0.25 (ganador 0.117
  [0.000, 0.243]; total 0.132 [0.003, 0.265]). Prueba corregida menos prueba vieja: ganador −0.012 [−0.030, +0.005],
  total +0.019 [−0.026, +0.064]. Mitades nuevas menos prueba corregida: ganador +0.014 [−0.011, +0.040], total −0.025
  [−0.055, +0.005].
- **El archivo guardado no se reproduce** con el código y los datos de hoy: tiene 155 partidos y mi copia de los datos
  da 199. En las 63 combinaciones de familia y día con los mismos partidos el lado del mercado es idéntico y el del
  modelo difiere en 60: sus filas de goles se escribieron el 21/12, antes de v6 y v7 y con menos partidos guardados
  (las de córners se rehicieron el 22/12). Al publicar hay que regenerarlo con el código v8 y la prueba corregida.
- **Las 308 filas de mitades contra bwin** (Brier; menos es mejor): antes 0.2142, ahora 0.2120, bwin 0.2047. Nuevo menos
  antes: −0.0022 [−0.0067, +0.0019], empate. Nuevo menos bwin: +0.0073 [+0.0025, +0.0119]; antes menos bwin: +0.0095
  [+0.0030, +0.0162]: bwin predice mejor que el modelo en mitades con cualquiera de los dos repartos. Por grupo, nuevo
  menos antes: ambos marcan del 2T −0.0135 [−0.0234, −0.0039]; ganador del 2T −0.0072 [−0.0153, +0.0012]; ganador del 1T
  −0.0022 [−0.0135, +0.0086]; total del 1T +0.0053 [−0.0024, +0.0134], el único que va para el lado malo, dentro del
  azar.

## 6. Lo que no está probado

- **La banda nueva en partidos no vistos.** Cobertura 0.86 contra 0.98 de la de hoy. Cabe en lo que daría el azar, pero
  89 partidos no alcanzan para decir si la banda es la correcta o si es algo estrecha.
- **La ganancia donde corre la app.** Con 15 o más partidos anteriores por equipo (53 partidos) ni mejora ni empeora
  más allá del azar: el intervalo va de −0.023 a +0.015. Que mejore ahí no está probado; que no empeore algo, tampoco.
- **Las muestras de 40.** La base casi no tiene equipos con más de 20 partidos anteriores (en selección, ninguno), así
  que «40» dio las mismas muestras que «20». Queda sin medir de verdad hasta que haya más historial.
- **Que los equipos no difieran en su reparto.** La diferencia estimada es 0, pero estos datos no descartan hasta 0.035.
  Si fuera mayor, la banda seguiría estrecha y nada de aquí lo mostraría. Conviene repetir la medida de la sección 1
  cuando haya el doble de partidos.
- **Totales del 1T.** Es la única familia que va para el lado malo con 15 o más (+0.0117 [−0.0024, +0.0266]) y contra
  bwin (+0.0053 [−0.0024, +0.0134]). Las dos veces dentro del azar; queda señalada, no ajustada.
- **Copas y Europa**: 23 partidos, empate. Usan el mismo 0.44, medido en partidos de liga.
- **La regla de bwin** tiene 35 a 40 partidos, todos de diciembre.
- **El 2T sigue alto** (1.711 esperados contra 1.659 reales; con el reparto de hoy, 1.724) y el modelo le da de menos
  al local y de más al visitante frente al mercado: son defectos del total del partido que este cambio no toca.
- **Descanso/final** sigue saliendo de dos mitades independientes; no se cambió.

## 7. Decisiones tomadas y qué cuestan si están mal

- **Los dos números de «parte del 1T» no se unieron** (0.44 goles; 0.455 remates y córners): son cantidades distintas y
  medidas distintas. Si está mal: quedan dos números donde se pidió uno; unirlos movería los mercados de remates y
  córners por mitad un 3 % sin medida que lo respalde.
- **Banda F2 (sorteo por equipo, desviación 0.037)**: la eligió la regla escrita antes. Si los equipos de verdad no
  difieren, las bandas de mitades son un 15 % más anchas de lo necesario y «Alta» sale en 31 % de las filas donde 40 %
  habría sido lo justo. Si difieren más de 0.035, la banda sigue estrecha.
- **Etiquetas sin límite**: la regla no lo pidió. Si está mal, «Alta» en mitades valdría menos de lo que dice; lo
  medido (84.7 % dicho, 85.2 % real en no vistos) no lo muestra.
- **Evidencia de las tres familias solo de mitades en cero desde v8**: sigue la regla que ya trae la configuración
  («familias con cálculo nuevo»). Si está mal: esas tres familias vuelven a w = 0.15 y pierden cualquier frase de «le
  gana al mercado» hasta juntar 200 selecciones y 30 partidos con v8. Va en un commit aparte.
- **El reparto anterior queda en el código** (`HALF_SPLIT = "model"` y `"team"`): cuesta unas líneas que la app no
  recorre; a cambio la comparación se puede repetir.

## 8. Archivos cambiados (rama `futbol-mitades` contra `480b2b1`)

`analysis/confidence.py`, `analysis/models.py`, `analysis/league.py`, `analysis/dossier.py`,
`config/sports/football.toml`, `README.md`, `tests/test_half_split.py` (nuevo, 13 pruebas), `tests/test_tracking.py`
(una línea: la lista fijada de familias con evidencia reiniciada) y este informe.

Commits, como quedaron en `main`: `b5cb5fc` (mitades desde el partido completo), `4ae2970` (la banda), `c67cb35` (textos y
versión v8), `1b532a1` (evidencia de las tres familias solo de mitades), `2092743` (si quien llama trae su propia parte del
1T, la banda se mueve alrededor de esa; hoy nadie la trae y los números no cambian). Antes van `dc79677` y `369dd2a` (la
prueba retrospectiva solo da fuerza a un rival con cinco partidos guardados) y después `6e494d0` (las filas de fútbol de
`config/w_evidence.csv` recalculadas con v8 sobre los datos del PC: 155 partidos, 1.120 selecciones; ninguna familia
alcanza al mercado).

## 9. Cómo repetirlo

`A` es la carpeta de trabajo del agente (`.../scratchpad/agentes/futbol-goles`), `WTA` el árbol de la rama
`futbol-backtest-rivales` y `WTB` el de esta rama. `ENV` es el prefijo que aparta el código de la base real del usuario
y apunta `FOOTBALL_DATA_DIR` a la copia de datos de `A/data`.

```
cd WTA && ENV python A/lab2/share.py A                          # sección 1: la parte del 1T, por liga y por equipo
cd WTA && ENV python A/lab2/halves_wf.py A --n 20               # análisis real de cada partido, 400 remuestreos guardados (y 40)
cd WTA && ENV python A/lab2/halves_bands.py A 20                # tablas de puntos y de bandas T, F, F1, F2 (y 40)
cd WTA && ENV python A/lab2/halves_eval.py A points             # sección 2
cd WTA && ENV python A/lab2/halves_eval.py A bands selection    # sección 3, selección
cd WTA && ENV python A/lab2/halves_eval.py A bands unseen T,F2  # sección 3, la única mirada
cd WTA && ENV python A/lab2/band_bench.py A                     # sección 3, descripción posterior
cd WTB && ENV python A/lab2/prod_check.py A 3 20                # sección 4: la app da lo medido
cd WTA && ENV python A/lab2/halves_eval_c.py A bands unseen T,F2,F2c   # sección 4: la banda tal como corre
cd WTA && ENV python A/lab2/w_evidence.py A rows --min-matches 1 --tag before        # sección 5 (y --min-matches 5 --tag after)
cd WTB && ENV python A/lab2/w_evidence.py A rows --min-matches 5 --tag after_halves
cd WTB && ENV python A/lab2/w_evidence.py A sums && ENV python A/lab2/w_noise.py A && ENV python A/lab2/w_halves.py A
cd WTB && ENV python -m pytest -q -p no:cacheprovider tests/test_half_split.py
```

Salidas guardadas en `A/out2/`: `halves_points.txt`, `halves_bands_selection.txt`, `halves_bands_unseen.txt`,
`band_bench.txt`, `halves_bands_c_selection.txt`, `halves_bands_c_unseen.txt`, `w_evidence/`. El cuaderno con cada paso,
cada regla escrita antes de medir y cada decisión: `A/progress.md` (segunda ronda, pasos 22 a 41).

## 10. Revisión independiente antes de publicar (23/12/2026)

Otro agente, solo con permiso de lectura, repitió las cuentas con su propio código sobre los mismos 223 partidos de liga
y sembró fallos en el código para ver si las pruebas los detectan. Confirmó lo medido; lo que sigue lo añade o lo corrige.
Intervalos del 90 % remuestreando partidos enteros.

**Con el código que se publica (parte fija de 0.44).** Error nuevo menos anterior, conjunto principal: −0.0233
[−0.0337, −0.0133] en los 223; selección −0.0247 [−0.0386, −0.0114]; no vistos −0.0212 [−0.0373, −0.0050]. Las cifras de la
sección 2 usan la parte conocida antes de cada partido; fijar 0.44 no filtra información: −0.0004 [−0.0013, +0.0004].
«Anterior» es exactamente el código publicado hasta v7 (10 análisis reales por árbol, diferencia máxima 0).

**Donde la app publica** (los dos equipos con 15 o más partidos oficiales: 53 partidos). No hay mejora medida en el error:

| Qué | Nuevo menos anterior |
|---|---|
| Conjunto principal | −0.0033 [−0.0225, +0.0150] |
| Todas las filas de mitades | −0.0085 [−0.0230, +0.0050] |
| Totales de goles del 1T | +0.0089 [−0.0022, +0.0204] |

Ningún tipo de mercado sale peor más allá del azar con ese corte. Con un corte más amplio (15 o más filas de muestra por
equipo, 90 partidos) todas las filas de mitades mejoran (−0.0183 [−0.0298, −0.0070]), pero los totales de goles del 1T
empeoran (+0.0112 [+0.0018, +0.0203]; línea 2.5: +0.0230 [+0.0080, +0.0394]). Lectura: en mercados de resultado, hándicap
y goles por equipo de cada mitad el reparto nuevo es igual o mejor; en más/menos goles del primer tiempo es probablemente
algo peor cuando los equipos traen muchos partidos. Con menos de 15 partidos oficiales (170 partidos) el conjunto
principal mejora −0.0296.

**Zona de 70 % o más, mismo corte de 53 partidos.** Las probabilidades de mitades se mueven 3.9 puntos de media y el 28 %
de las filas, 5 puntos o más. Qué filas quedan arriba de 70 % cambia a favor:

| Filas | Dicen | Pasó | Dicho menos pasado |
|---|---|---|---|
| Solo el reparto anterior las ponía en 70 % o más (109 filas, 42 partidos) | 74.3 % | 65.1 % | +9.2 [−0.8, +18.9] |
| Solo el nuevo las pone en 70 % o más (90 filas, 41 partidos) | 73.2 % | 77.8 % | −4.6 [−13.0, +4.6] |
| Entre 70 % y 76.9 %, reparto anterior (277 filas) | 73.6 % | 74.7 % | −1.1 [−5.2, +3.0] |
| Entre 70 % y 76.9 %, reparto nuevo (286 filas) | 73.7 % | 79.4 % | −5.7 [−8.9, −2.3] |

En los 223 partidos, las filas que solo el reparto anterior ponía en 70 % o más decían 74.3 % y pasó 61.6 %
(+12.7 [+7.9, +17.5]). En ninguna zona con 15 o más partidos el reparto nuevo promete de más fuera del azar.

**La banda (sección 3).** Las coberturas 0.968 y 0.858 que cita la sección 3 son de la variante con la parte conocida antes
de cada partido. Con el código publicado: selección 0.992, no vistos 0.863 (si el modelo fuera exacto se esperaría 0.881;
percentil 5: 0.779). En los 53 partidos donde la app publica: antes 0.949, ahora 0.797 (esperado 0.792). Esa prueba no
confirma el ancho de la banda: una banda de un cuarto del ancho también la pasa (0.356 contra 0.346 esperado). Los 89
partidos «no vistos» ya se habían mirado tres veces; la banda no se retocó después.

**Etiquetas de confianza.** Con 15 o más partidos, «Alta» pasa de 28.8 % a 48.8 % de las filas de mitades y «Baja» de
42.6 % a 11.1 %; el ancho medio de la banda, de 0.193 a 0.127. Las filas «Alta» se cumplen como dicen: selección, dicen
84.8 % y pasó 85.7 %; no vistos, 84.6 % y 85.3 %. Entre 70 % y 76.9 % con 15 o más partidos, las «Alta» nuevas dicen 73.6 %
y pasó 82.4 % (102 filas); las «Alta» del reparto anterior decían 73.5 % y pasó 55.6 % (27 filas; +17.9 [+4.2, +32.6]).
Por partido quedan 6.0 filas de mitades con probabilidad bajo 76.9 % y mínimo del intervalo de 62.5 % o más (cuota justa
entre 1.30 y 1.60), contra 3.5 antes; dicen 72.8 % y pasó 78.7 %. Entre las filas de mitades con cuota, «Revisar» baja de
19 a 3 y «Valor firme» de 1 a 0.

**Ese salto de etiquetas cuelga de un número que los datos no fijan**: `first_half_share_sd` = 0.037. Lo más que los
equipos pueden diferir en su parte del 1T sin que los datos lo descarten depende de cómo se corten los goles: 0.025 con los
goles a favor, 0.035 con todos, 0.060 con los goles en contra. Con 0.061, en 7 partidos reales, el ancho pasa de 0.127 a
0.153 y «Alta» de 49.2 % a 32.7 % (antes de v8: 33.5 %). Se deja 0.037 porque con él las filas «Alta» se cumplen en las dos
partes de la muestra; el costo si es estrecho: unas 16 de cada 100 filas de mitades llevarían «Alta» sin merecerla. Una
prueba impide que el número salga del rango que los datos dejan abierto (0.013 a 0.062).

**Lo que no es de mitades no se mueve.** 13.353 filas en 10 análisis reales: probabilidad, P05, P95 y etiqueta idénticas.
Sí cambian y no estaba dicho: el «promedio simple» de las 109 claves de mitades (hasta 0.21) y la lista de 15 señales
(cambia en 9 de 10 partidos; las filas de mitades pasan de 1 a 3, a 2 a 5). `analysis/dossier.py` sigue exportando los
promedios de liga por mitad, que el modelo ya no usa.

**Prueba retrospectiva y rivales.** En 56 de los 223 partidos, el factor por rival promedia 1.062 con el mínimo de cinco
partidos y 1.168 con uno. La app en vivo no importa `tools/backtest.py`. Entre un mínimo y otro no cambia ninguna de 5.977
filas de conteos (tiros, tiros a puerta, córners) en 7 partidos, así que la evidencia de conteos de `futbol-v7` sigue
valiendo; sí se mueven las filas de goles y 67 de 603 filas de jugadores.

**Contra bwin** (308 filas de mitades con cuota, 40 partidos; Brier): nuevo menos bwin +0.0073 [+0.0026, +0.0121]; nuevo
menos anterior −0.0022 [−0.0067, +0.0019]. La casa sigue siendo mejor en mitades.

**Pruebas.** De 23 fallos sembrados, las pruebas detectaban 19. Los cuatro que pasaban (el visitante con la parte del local
en el 1T, mínimo de tres partidos del rival, desviación 0.074, parte 0.47) tienen ahora su prueba: cada una se vio fallar
con el fallo sembrado y pasar con el código real.

**En un partido real** (Olympiacos–AEK del 23/12/2026, precios de las 12:09, mismos datos con los dos códigos): 746 de 746
mercados del partido completo idénticos; en las 73 filas de mitades con cuota la distancia media a la casa baja de 6.5 a
3.6 puntos y las que quedan a más de 8 puntos, de 27 a 4. Un partido ilustra el mecanismo, no prueba nada.

**Sin comprobar.** Qué descarta en el registro externo el reinicio de las tres familias solo de mitades, y cuántas filas de
mitades del reparto anterior quedan dentro de familias mixtas («ganador», «total»); el factor por rival en vivo (1.058,
pide red); el punto (f) en los 223 partidos. **Sin juzgar:** una parte del 1T por liga (Bundesliga 0.380 en 129 goles,
p 0.57) y si las filas de mitades merecen más sitio entre las señales mientras bwin acierte más que el modelo ahí.
**Idea pendiente**: acercar la parte del 1T de cada equipo a la típica según cuántos goles suyos se conocen, y medirla solo
con 15 o más partidos, donde hoy no hay mejora.
