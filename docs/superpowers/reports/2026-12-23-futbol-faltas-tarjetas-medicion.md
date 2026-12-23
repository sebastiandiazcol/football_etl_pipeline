# Faltas y tarjetas en fútbol: lo medido

Rama `futbol-faltas-tarjetas`, base guardada el 2026-12-22. Nada está conectado a la app ni publicado.

Todo sale de partidos ya jugados, calculados como si faltara por jugarlos: cada uno solo con lo anterior a su día, árbitro
incluido. «Antes» es el análisis real de producción en esos mismos partidos y líneas. «Error» es el Brier: menos es mejor.
Entre corchetes, el intervalo del 90 % remuestreando partidos enteros: si no cruza el cero, la diferencia no se explica
por azar.

Los parámetros se eligieron con los partidos anteriores al 28 de noviembre (138 partidos). Las tablas de **partidos no
vistos** son los jugados desde esa fecha: se miraron una sola vez, con todo ya fijado, y después no se cambió nada.

## En corto

1. **Tarjeta a un jugador: mejora.** Error 0.1052 → 0.1010 en 998 casos de 108 partidos, [−0.0068; −0.0015].
2. **Faltas recibidas por jugador: mercado nuevo.** Hoy no existe. Predice mejor que el promedio de la posición:
   0.2238 → 0.2123, [−0.0171; −0.0063].
3. **Faltas cometidas por jugador: empate con lo de hoy** en titulares (0.2069 → 0.2064).
4. **Faltas y tarjetas por equipo: no mejora.** Faltas empata (0.2104 → 0.2114). Tarjetas tiende a peor (0.1957 → 0.2024)
   y, frente a bwin, queda claramente peor. Se queda fuera.
5. **Roja en el partido: empate.**
6. **Árbitro:** con 4 a 6 partidos guardados por árbitro, su efecto todavía no se puede medir. Lo que parecía efecto del
   árbitro era el nivel de su liga, y sumarlo perjudicó.

## Qué se propone

1. Conectar la tarjeta por jugador y las faltas recibidas (mercado nuevo). Los cambios necesarios están descritos en
   `docs/superpowers/specs/2026-12-23-futbol-faltas-tarjetas-design.md`, sección 8. No se hicieron.
2. Dejar como hoy las faltas y tarjetas por equipo, las mitades, «quién tiene más» y la roja.
3. Faltas cometidas por jugador: empatan. Queda a tu elección usar una sola fórmula para los tres mercados de jugador o
   dejar la de hoy.
4. Repetir la prueba de equipos cuando haya más partidos con historia larga, con el árbitro comparado dentro de su liga.

## Jugadores

### Contra lo de hoy, partidos no vistos

Jugadores con 15 o más partidos jugados a los que producción también da probabilidad: 998 casos de 401 jugadores en 108
partidos. La probabilidad es «si juega»; por eso van aparte los titulares, que se conocen una hora antes.

| Mercado | Quiénes | Casos | Pasó | Antes | Ahora | Diferencia | |
|---|---|---|---|---|---|---|---|
| Tarjeta | todos | 998 | 11.8 % | 0.1052 | 0.1010 | −0.0042 [−0.0068; −0.0015] | mejora |
| Tarjeta | titulares | 809 | 12.6 % | 0.1112 | 0.1070 | −0.0043 [−0.0075; −0.0011] | mejora |
| Tarjeta | suplentes que entran | 189 | 8.5 % | 0.0794 | 0.0755 | −0.0038 [−0.0082; +0.0002] | empate |
| 1 o más faltas | todos | 998 | 48.3 % | 0.2015 | 0.2010 | −0.0005 [−0.0047; +0.0034] | empate |
| 1 o más faltas | titulares | 809 | 54.8 % | 0.2069 | 0.2064 | −0.0005 [−0.0041; +0.0030] | empate |
| 1 o más faltas | suplentes que entran | 189 | 20.6 % | 0.1787 | 0.1783 | −0.0003 [−0.0162; +0.0142] | empate |
| 2 o más faltas | todos | 998 | 19.3 % | 0.1412 | 0.1406 | −0.0006 [−0.0034; +0.0020] | empate |
| 2 o más faltas | titulares | 809 | 23.0 % | 0.1656 | 0.1646 | −0.0011 [−0.0045; +0.0024] | empate |

Con la pérdida logarítmica la tarjeta dice lo mismo: 0.3847 → 0.3481, [−0.0655; −0.0130].

### Todas las filas donde producción da número hoy

Producción cuenta apariciones en la lista del partido, aunque el jugador no pise la cancha. Por eso hoy da probabilidad a
jugadores con pocos partidos jugados: de estos 2.081 casos (110 partidos), el 52 % tiene menos de 15 jugados.

| Mercado | Quiénes | Casos | Antes | Ahora | Diferencia | |
|---|---|---|---|---|---|---|
| Tarjeta | titulares | 1554 | 0.1232 | 0.1195 | −0.0037 [−0.0058; −0.0016] | mejora |
| 1 o más faltas | titulares | 1554 | 0.2098 | 0.2099 | +0.0001 [−0.0024; +0.0026] | empate |
| 2 o más faltas | titulares | 1554 | 0.1675 | 0.1649 | −0.0026 [−0.0051; −0.0002] | mejora, por poco |
| Tarjeta | suplentes que entran | 527 | 0.0926 | 0.0866 | −0.0059 [−0.0086; −0.0034] | ver nota |
| 1 o más faltas | suplentes que entran | 527 | 0.2292 | 0.2047 | −0.0245 [−0.0374; −0.0116] | ver nota |

Nota sobre suplentes: no es una comparación pareja. El motor nuevo responde «si entra»; producción no sabe si entrará.
De los suplentes que entraron cometió falta el 29 %: producción decía 17 % y el motor nuevo 32 %.

### Contra el promedio de la posición, partidos no vistos

Es la referencia más simple: cada jugador vale lo que su posición, con los mismos minutos. 998 casos.

| Mercado | Promedio de la posición | Motor nuevo | Diferencia |
|---|---|---|---|
| 1 o más faltas | 0.2092 | 0.2010 | −0.0082 [−0.0120; −0.0045] |
| 2 o más faltas | 0.1457 | 0.1406 | −0.0051 [−0.0081; −0.0020] |
| Tarjeta | 0.1030 | 0.1010 | −0.0020 [−0.0037; −0.0004] |
| 1 o más faltas recibidas | 0.2238 | 0.2123 | −0.0116 [−0.0171; −0.0063] |
| 2 o más faltas recibidas | 0.1457 | 0.1343 | −0.0114 [−0.0166; −0.0064] |

Con jugadores de 5 o más partidos (3.490 casos, 132 partidos) las cinco diferencias siguen a favor y ninguna cruza el cero.

### ¿Se cumplen los porcentajes?

Partidos no vistos, jugadores con 15 o más partidos. «Dice» es el promedio de lo que dio el modelo; «pasó», lo que ocurrió.

| Mercado y zona | Motor nuevo dice | pasó | Casos | Producción dice | pasó | Casos |
|---|---|---|---|---|---|---|
| 1 o más faltas, entre 62 % y 77 % | 67.6 % | 68.5 % | 292 | 68.8 % | 67.0 % | 288 |
| 1 o más faltas, 70 % o más | 73.3 % | 73.0 % | 89 | 76.8 % | 71.4 % | 192 |
| 1 o más faltas recibidas, entre 62 % y 77 % | 68.5 % | 71.7 % | 226 | no existe | | |
| 1 o más faltas recibidas, 70 % o más | 76.2 % | 77.2 % | 127 | no existe | | |

Tarjeta, por tramos (dice / pasó / casos). Motor nuevo: 7 % / 5 % / 301; 14 % / 13 % / 584; 23 % / 20 % / 109.
Producción: 4 % / 9 % / 540; 15 % / 14 % / 279; 24 % / 17 % / 145; 33 % / 28 % / 29.

### Dónde falla el motor de jugadores

- **Habituales que hoy son suplentes** (189 casos): dice 33 % de cometer falta y pasó 21 %. Producción ahí acierta el
  nivel (22 %). En el periodo de elección no se veía: había 94 casos.
- **Tarjeta de titulares**: dice 14.3 % y pasó 12.6 %. Diciembre tuvo menos tarjetas que los meses con los que se ajustó.

## Equipos

### Contra lo de hoy, partidos no vistos

104 partidos (tarjetas: 99) en que los dos equipos tenían 8 o más partidos oficiales antes. «Tarjetas» = amarilla 1 +
roja 2, como producción y como liquida bwin. «Quién tiene más» usa el error de tres resultados: su escala es otra.

| Mercado | Antes | Ahora | Diferencia | |
|---|---|---|---|---|
| Faltas, partido, por equipo | 0.2104 | 0.2114 | +0.0010 [−0.0043; +0.0064] | empate |
| Faltas, partido, total de los dos | 0.2024 | 0.1981 | −0.0043 [−0.0118; +0.0031] | empate |
| Faltas, partido, quién comete más | 0.5225 | 0.5271 | +0.0046 [−0.0151; +0.0251] | empate |
| Faltas, 1T, por equipo | 0.2080 | 0.2049 | −0.0031 [−0.0088; +0.0025] | empate |
| Faltas, 1T, total de los dos | 0.2192 | 0.2220 | +0.0028 [−0.0066; +0.0128] | empate |
| Faltas, 1T, quién comete más | 0.6469 | 0.6463 | −0.0007 [−0.0197; +0.0192] | empate |
| Faltas, 2T, por equipo | 0.2228 | 0.2216 | −0.0012 [−0.0076; +0.0053] | empate |
| Faltas, 2T, total de los dos | 0.2066 | 0.2037 | −0.0028 [−0.0109; +0.0050] | empate |
| Faltas, 2T, quién comete más | 0.5675 | 0.5512 | −0.0163 [−0.0350; +0.0028] | empate |
| Tarjetas, partido, por equipo | 0.1957 | 0.2024 | +0.0067 [−0.0013; +0.0148] | empate, tirando a peor |
| Tarjetas, partido, total de los dos | 0.2161 | 0.2309 | +0.0148 [−0.0004; +0.0303] | peor |
| Tarjetas, partido, quién recibe más | 0.6050 | 0.6071 | +0.0021 [−0.0147; +0.0193] | empate |
| Tarjetas, 1T, por equipo | 0.1963 | 0.1928 | −0.0035 [−0.0116; +0.0045] | empate |
| Tarjetas, 1T, total de los dos | 0.2087 | 0.2093 | +0.0006 [−0.0105; +0.0114] | empate |
| Tarjetas, 1T, quién recibe más | 0.6301 | 0.6255 | −0.0046 [−0.0241; +0.0143] | empate |
| Tarjetas, 2T, por equipo | 0.1820 | 0.1841 | +0.0020 [−0.0051; +0.0096] | empate |
| Tarjetas, 2T, total de los dos | 0.2260 | 0.2344 | +0.0085 [−0.0059; +0.0230] | empate |
| Tarjetas, 2T, quién recibe más | 0.6606 | 0.6451 | −0.0154 [−0.0338; +0.0030] | empate |

El total de tarjetas del partido es «peor» por la pérdida logarítmica: 0.6224 → 0.6584, [+0.0003; +0.0739].

Cortes del partido completo:

| Corte | Partidos | Faltas por equipo | Faltas, total | Tarjetas por equipo | Tarjetas, total |
|---|---|---|---|---|---|
| Solo liga | 96 | −0.0007 [−0.0060; +0.0049] | −0.0075 [−0.0148; −0.0003] | +0.0079 [−0.0002; +0.0163] | +0.0165 [+0.0010; +0.0334] |
| Los dos equipos con 15 o más partidos antes | 53 | +0.0097 [+0.0024; +0.0170] | +0.0075 [−0.0022; +0.0174] | +0.0007 [−0.0092; +0.0110] | +0.0019 [−0.0148; +0.0192] |

Copas y Europa: 8 partidos en el periodo no visto, muy pocos para una tabla. Entre tantas casillas, alguna diferencia
«segura» sale por azar (como el total de faltas en liga): una casilla suelta no se toma como prueba.

Frente al promedio de la competición, el motor gana claro en faltas (por equipo 0.2271 → 0.2114, [−0.0262; −0.0044]) y
nada en tarjetas (0.2042 → 0.2024, [−0.0081; +0.0049]) ni en solo amarillas (0.2204 → 0.2184, [−0.0098; +0.0060]).

### Lo mismo con los 242 partidos, incluidos los que sirvieron para elegir

No es prueba, porque 138 de ellos se usaron para fijar parámetros. Faltas por equipo −0.0025 [−0.0060; +0.0010];
tarjetas por equipo −0.0013 [−0.0062; +0.0035]. En el periodo de elección el motor ganaba (faltas −0.0053
[−0.0100; −0.0008]; tarjetas −0.0071 [−0.0131; −0.0012]): esa ventaja no se repitió después.

### ¿Se cumplen los porcentajes?

Partidos no vistos, líneas del partido completo (por equipo y total) con probabilidad entre 62 % y 77 %. Vale cualquiera
de los dos lados de la línea.

| Mercado | Motor nuevo dice | pasó | Selecciones | Producción dice | pasó | Selecciones |
|---|---|---|---|---|---|---|
| Faltas, partido | 69.5 % | 68.4 % | 348 | 69.2 % | 70.2 % | 386 |
| Tarjetas, partido | 69.6 % | 65.3 % | 308 | 69.3 % | 66.3 % | 326 |

### Por qué no pasó

Esto se miró después del veredicto. Explica; no cambia la decisión ni se usó para ajustar nada.

1. **El nivel.** Tarjetas por equipo antes del 28 de noviembre: pasaron 2.21; el motor decía 2.13 y producción 2.03.
   Después: pasaron 2.05; el motor siguió en 2.13 y producción en 2.03. Diciembre trajo menos tarjetas (1.94 por equipo
   contra 2.32 en noviembre). El motor acertaba el nivel de otoño y producción el de diciembre.
2. **El árbitro.** Se comparó cada árbitro con el promedio de todos los partidos guardados. Así, en LaLiga el factor
   medio fue 1.10 (por encima de 1 en el 78 % de los partidos) y en Serie A 0.93 (por debajo de 1 en el 84 %). Eso no es
   el árbitro: es la liga, que ya está en los partidos de los dos equipos. Se contó dos veces. El mismo motor sin
   árbitro, en los partidos no vistos, tiene menos error: tarjetas por equipo 0.1970 contra 0.2024 (diferencia
   [−0.0007; +0.0116]) y solo amarillas 0.2120 contra 0.2184 ([+0.0004; +0.0123]). En el periodo de elección era al
   revés: con árbitro el error bajaba ([−0.0082; −0.0009]), y por eso se eligió.
3. **Historias largas.** Con 15 o más partidos por equipo, el promedio de hoy ya es bueno en faltas, y la regresión, con
   su freno fuerte, queda peor. El freno se eligió con historias de 8 a 14 partidos.

## Roja en el partido

104 partidos no vistos: hubo roja en el 16.3 %. Producción decía 14.9 % y el motor nuevo 16.2 %. Pérdida logarítmica
0.4669 → 0.4462, [−0.0518; +0.0084]: empate.

## Contra bwin

bwin solo tiene precios pasados de dos de estos mercados, y solo de diciembre. No hay cuotas de faltas ni de jugadores.

| Mercado | Líneas | Partidos | bwin al cierre | bwin en la apertura | Producción | Motor nuevo |
|---|---|---|---|---|---|---|
| Total de tarjetas (pérdida logarítmica) | 56 | 37 | 0.6866 | 0.6908 | 0.6883 | 0.7802 |
| Habrá roja (pérdida logarítmica) | 47 | 47 | 0.4735 | 0.4763 | 0.5166 | 0.4991 |

- Total de tarjetas: el motor nuevo queda peor que bwin, +0.0936 [+0.0196; +0.1689]. Producción queda a la par:
  +0.0018 [−0.0519; +0.0537]. El «más de» se dio en el 39 % de las líneas; bwin decía 49 %, producción 47 % y el motor 55 %.
- Habrá roja: ninguno se distingue de bwin (motor +0.0257 [−0.0098; +0.0652]; producción +0.0432 [−0.0072; +0.1030]).
- Son menos de las 200 selecciones que pide la especificación. Esto no dice nada sobre ganarle a la casa.

## Lo que se probó y se dejó fuera

Unas 520 variantes, todas con los partidos del periodo de elección. Después del veredicto, solo las dos de «Por qué no
pasó» (sin árbitro, y jugadores sin el contexto del equipo), como explicación.

- Regresión con todos los partidos de la liga y un efecto por árbitro: peor que con los dos equipos.
- Árbitro comparado con el promedio de su competición: en la elección salía peor que compararlo con el promedio general.
  Visto el veredicto, probablemente era la opción correcta. No quedó medido en partidos no vistos.
- Amarillas y rojas por separado y luego sumar: peor que contar los puntos de tarjeta directamente.
- Parte del primer tiempo propia de cada equipo: gana en el 1T lo que pierde en el 2T.
- Binomial negativa: no gana en ninguna casilla. Más estrecha que Poisson solo gana en tres (amarillas de un equipo en
  partido y 2T; total de faltas del 1T).
- 20 contra 40 partidos, y vida media de 6 a 24: da casi lo mismo.
- Jugador como parte de las faltas de su equipo: no mejora a la tasa por 90 minutos.
- Posición detallada de la alineación: mejora de 0.0008, no compensa otra fuente de datos.
- Binomial negativa en faltas cometidas por jugador: ±0.0001. En faltas recibidas sí corrige el nivel, y se usa.
- Árbitro y local en la tarjeta del jugador: nada.
- El contexto del equipo en jugadores pesa poco: sin él, la tarjeta sigue mejorando a producción (0.1052 → 0.1023,
  [−0.0056; −0.0002]) y las faltas quedan igual.
- No se probó: tarjetas como fracción de las faltas con tasa del árbitro; el marcador esperado dentro del conteo; modelos
  con estado oculto o de bajo rango.

## Decisiones tomadas y qué pasa si están mal

1. **El veredicto se leyó en partidos con 8 o más partidos antes por equipo**, no 15. Con 15 solo quedaban 53. Si
   debía ser 15: la fila «15 o más» de arriba es esa lectura, y dice lo mismo o peor.
2. **Producción se corrió con el árbitro limitado a sus partidos anteriores.** Tal como está, al analizar un partido
   pasado usa también ese partido y los siguientes, que en la vida real no tendría. Si está mal: el «antes» saldría algo
   mejor de lo medido, y las mejoras, algo menores.
3. **Árbitro comparado con el promedio general.** Estaba mal: contó dos veces el nivel de la liga. Costó el resultado de
   tarjetas por equipo.
4. **Tarjetas de torneos europeos al mismo nivel que la liga.** Con los mismos equipos dan 0.94. Si está mal: 6 % de más
   en esos partidos.
5. **Jugadores: la probabilidad es «si juega».** Si la casa da por perdida la apuesta de un suplente que no entra, las
   probabilidades de suplentes están infladas. En titulares no cambia nada.
6. **Mínimo de 15 partidos JUGADOS para dar probabilidad a un jugador.** Producción cuenta apariciones en la lista. Si
   se prefiere lo de hoy: salen más jugadores, y ahí el motor nuevo también predice mejor.
7. **La tarjeta del jugador usa lo que el motor de equipos espera hoy**, aunque ese motor no pasó. Así se midió. Sin
   ese dato se pierde cerca de un tercio de la mejora.
8. **Se midió con hasta 40 partidos por equipo.** La app usa 20. En la elección daba casi lo mismo; no está medido en
   partidos no vistos.
9. **Poisson salvo donde otra forma ganó por 0.005 o más.** Si está mal: extremos algo cortos o largos en las casillas
   que empataban.

## Qué no está probado

- Que algo de esto le gane a la casa.
- El efecto del árbitro: ni el de este motor ni el de producción quedan probados.
- La tarjeta por jugador con 20 partidos en vez de 40, y con alineación probable en vez de la real.
- Suplentes: su nivel está mal en los habituales (33 % dicho, 21 % ocurrido).
- El periodo no visto son cuatro semanas, casi todo liga: 96 de 104 partidos.

## Cómo repetirlo

Con la carpeta de datos en `FOOTBALL_DATA_DIR`:

- `python -m tools.discipline_check --cache CARPETA --jobs 2 --out CARPETA_SALIDA` hace todas las tablas. La primera vez
  corre producción en unos 300 partidos; después tarda unos 2 minutos.
- `--selection-only` muestra solo el periodo de elección. `--typical` vuelve a medir los valores típicos del archivo
  `config/sports/football_discipline.toml`. `--set teams.cards.referee_matches=1e9` cambia un parámetro para probar.
- En `CARPETA_SALIDA` quedan `discipline_teams.csv` y `discipline_players.csv`: cada predicción con lo que pasó.
