# NHL, patinadores: antes y después

Rama `nhl-jugadores`, modelo `nhl-patinadores-v1`. No está conectado a la app ni publicado. Todo sale de partidos ya
jugados, analizados como si faltara por jugarlos: cada uno solo con los partidos que empezaron antes del primer partido
de su día. «Log loss» y «Brier» miden el error de la probabilidad de pasar una línea: menos es mejor. Entre corchetes,
el intervalo del 90 % remuestreando partidos enteros: si no cruza el cero, la diferencia no se explica por azar.

**Lo que esto NO dice:** que el modelo le gane a la casa. No hay historial de cuotas de jugadores (solo 2 partidos
guardados). Lo que sí dice: predice partidos no vistos mejor que el modelo de hoy, y lo que anuncia se cumple.

## Resumen

- En los 137 partidos que no se miraron al elegir nada (del 4 al 21 de diciembre), el modelo nuevo mejora al de hoy en
  los seis mercados medidos, y en los seis el intervalo excluye el cero.
- La mejora es pequeña: 1 % del error en tiros a puerta, 0,5 % en bloqueos, 1,7 % en puntos y en asistencias.
- Casi toda la mejora se consigue solo con lo que ya está en Gold (la caja). El jugada a jugada añade poco.
- Límite que hay que saber: en bloqueos y golpes, cuando el modelo dice entre 55 % y 70 %, pasa unos 5 puntos menos.

## Qué se propone

Para cada patinador: tasa por minuto × minutos esperados × entorno del partido.

- **Tasa por minuto.** Hoy cada estadística se mira sola. El modelo nuevo mira juntas todas las del jugador (tiros a
  puerta, tiros fallados, tiros que le bloquean, goles, asistencias, bloqueos, golpes, pérdidas, robos, intentos en
  superioridad y sus minutos) y las acerca a la media de su posición de una vez: quien intenta muchos tiros o juega
  muchos minutos suele producir más aunque en pocos partidos todavía no se vea. Cuánto se fía de cada número depende
  de los minutos que lleva jugados.
- **Minutos esperados.** Sus partidos anteriores, pesando más los últimos.
- **Entorno.** En puntos, asistencias y goles: cuántos goles recibe el rival de hoy. En bloqueos: cuánto le bloquean
  al rival, y si juega en casa. En tiros a puerta y golpes no se mueve nada, porque no mejoraba.
- **Probabilidad.** Poisson, y una distribución algo más ancha en tiros a puerta de delanteros, bloqueos y golpes.
- Con menos de 15 partidos del jugador o de un equipo hay media pero no probabilidad.

## Resultado en partidos no vistos (prueba)

137 partidos, 605 jugadores, unas 4.190 unidades jugador-partido por mercado. Líneas: tiros a puerta 1,5 / 2,5 / 3,5;
bloqueos 0,5 / 1,5 / 2,5; golpes 0,5 a 3,5; puntos, asistencias y gol 0,5; solo las cercanas al nivel de cada jugador.

| Mercado | Filas | Hoy (log loss) | Nuevo | Diferencia de log loss | Brier hoy → nuevo | |
|---|---|---|---|---|---|---|
| Tiros a puerta | 7.214 | 0,6193 | 0,6135 | −0,0058 [−0,0091; −0,0025] | 0,2146 → 0,2121 | mejora |
| Bloqueos (1) | 6.593 | 0,6106 | 0,6074 | −0,0032 [−0,0058; −0,0006] | 0,2110 → 0,2096 | mejora |
| Puntos, 1 o más | 3.765 | 0,6299 | 0,6190 | −0,0108 [−0,0157; −0,0060] | 0,2195 → 0,2149 | mejora |
| Asistencias, 1 o más (2) | 3.176 | 0,5758 | 0,5662 | −0,0096 [−0,0142; −0,0051] | 0,1942 → 0,1906 | mejora |
| Golpes (3) | 8.146 | 0,6145 | 0,6124 | −0,0021 [−0,0031; −0,0012] | 0,2125 → 0,2116 | mejora |
| Anotará (oculto en la app) | 1.941 | 0,5405 | 0,5318 | −0,0087 [−0,0125; −0,0052] | 0,1783 → 0,1752 | mejora |

(1) Hoy no hay mercado de bloqueos en el dossier: «hoy» es el mismo método del dossier con la columna añadida.
(2) El dossier proyecta asistencias pero no las ofrece como mercado.
(3) Hoy no hay modelo de golpes. El método del dossier con la columna añadida da 0,6738 porque usaría un parámetro
pensado para goles; no es una comparación justa. La de la tabla es contra la contracción simple bien ajustada.

Otros cortes del mismo tramo, nuevo contra hoy:

- Solo la línea más cercana al 50 % de cada jugador (la casa da una por jugador): tiros a puerta −0,0064
  [−0,0098; −0,0032]; bloqueos −0,0034 [−0,0061; −0,0008]; puntos −0,0108; asistencias −0,0096.
- Solo los jugadores a los que hoy se les publicaría probabilidad: tiros a puerta −0,0056 [−0,0089; −0,0023];
  bloqueos −0,0036 [−0,0064; −0,0008]; puntos −0,0098 [−0,0148; −0,0050]; asistencias −0,0080 [−0,0126; −0,0036].
- Error medio de la media (conteo): tiros a puerta 1,042 → 1,028; bloqueos 0,728 → 0,725; puntos 0,558 → 0,543.

## La misma cuenta en los otros tramos

| Mercado | Validación (196 partidos, donde se eligió todo) | Todo el recorrido (333 partidos) |
|---|---|---|
| Tiros a puerta | 0,6129 → 0,6079, −0,0050 [−0,0077; −0,0025] | 0,6156 → 0,6103, −0,0054 [−0,0074; −0,0033] |
| Bloqueos | 0,6168 → 0,6110, −0,0057 [−0,0080; −0,0034] | 0,6140 → 0,6094, −0,0046 [−0,0063; −0,0028] |
| Puntos, 1 o más | 0,6404 → 0,6303, −0,0101 [−0,0137; −0,0064] | 0,6358 → 0,6254, −0,0104 [−0,0133; −0,0075] |
| Asistencias, 1 o más | 0,5931 → 0,5850, −0,0081 [−0,0119; −0,0042] | 0,5855 → 0,5768, −0,0088 [−0,0118; −0,0058] |
| Golpes (contra la simple) | 0,6170 → 0,6148, −0,0022 [−0,0032; −0,0012] | 0,6159 → 0,6137, −0,0022 [−0,0029; −0,0015] |
| Anotará | 0,5306 → 0,5256, −0,0050 [−0,0084; −0,0016] | 0,5348 → 0,5282, −0,0066 [−0,0091; −0,0041] |

La validación va del 31 de octubre al 3 de diciembre; la prueba, del 4 al 21 de diciembre. Los primeros 15 partidos
de cada equipo no se evalúan (regla de los 15).

## De dónde sale la mejora (prueba, diferencia de log loss contra hoy)

| Paso | Tiros a puerta | Bloqueos | Puntos | Asistencias | Anotará |
|---|---|---|---|---|---|
| Media de su posición (referencia) | +0,0686 | +0,0133 | +0,0335 | +0,0252 | +0,0209 |
| Cada estadística sola, bien ajustada («simple») | −0,0036 [−0,0059; −0,0015] | −0,0010 [−0,0027; +0,0006] | −0,0038 [−0,0064; −0,0013] | −0,0041 [−0,0066; −0,0018] | −0,0010 [−0,0032; +0,0012] |
| Todas juntas («conjunto») | −0,0056 [−0,0091; −0,0022] | −0,0010 [−0,0031; +0,0011] | −0,0092 [−0,0136; −0,0048] | −0,0077 [−0,0121; −0,0034] | −0,0077 [−0,0112; −0,0044] |
| + entorno del partido | −0,0056 (no aplica) | −0,0017 [−0,0044; +0,0009] | −0,0108 [−0,0157; −0,0060] | −0,0096 [−0,0142; −0,0051] | −0,0087 [−0,0125; −0,0052] |
| + distribución más ancha («completo», el propuesto) | −0,0058 [−0,0091; −0,0025] | −0,0032 [−0,0058; −0,0006] | igual | igual | igual |
| El propuesto solo con la caja de Gold («caja») | −0,0056 [−0,0083; −0,0028] | −0,0029 [−0,0057; −0,0002] | −0,0092 [−0,0139; −0,0046] | −0,0086 [−0,0131; −0,0043] | −0,0076 [−0,0113; −0,0039] |

Lectura honesta de la tabla:

- **Propuesto contra «simple»** (¿hace falta mirar las estadísticas juntas?): puntos −0,0070 [−0,0103; −0,0036],
  asistencias −0,0054 [−0,0087; −0,0022], anotará −0,0078 [−0,0108; −0,0047] y golpes −0,0021 [−0,0031; −0,0012]: sí.
  Tiros a puerta −0,0022 [−0,0044; +0,0002] y bloqueos −0,0021 [−0,0043; +0,0000]: roza el cero. En tiros a puerta lo
  seguro es que el modelo de hoy se mejora; que el conjunto supere a la contracción simple no quedó demostrado.
- **Bloqueos**: la mejora viene sobre todo del entorno y de la distribución más ancha, no de las tasas.
- **Jugada a jugada** (propuesto contra «caja»): tiros a puerta −0,0002 [−0,0018; +0,0015], bloqueos −0,0003
  [−0,0008; +0,0002], golpes −0,0001: nada. Puntos −0,0016 [−0,0027; −0,0005] y asistencias −0,0010
  [−0,0018; −0,0001]: algo. En validación el jugada a jugada sí había ayudado en tiros a puerta (−0,0024); en la
  prueba no se repitió. Conclusión: se puede empezar solo con Gold y se pierde muy poco.

## Calibración (prueba): lo que el modelo dice y lo que pasa

| Mercado | dice → pasa (número de filas) |
|---|---|
| Tiros a puerta | 17 % → 19 % (965); 25 % → 26 % (1.909); 35 % → 37 % (1.500); 45 % → 44 % (1.080); 55 % → 54 % (853); 65 % → 67 % (596); 74 % → 76 % (276) |
| Bloqueos | 16 % → 16 % (799); 26 % → 23 % (1.083); 35 % → 35 % (1.752); 44 % → 42 % (1.274); 54 % → 50 % (523); 66 % → 59 % (512); 75 % → 73 % (590) |
| Puntos | 17 % → 16 % (282); 25 % → 25 % (892); 35 % → 35 % (875); 45 % → 42 % (745); 54 % → 55 % (615); 64 % → 64 % (269); 73 % → 82 % (66) |
| Asistencias | 17 % → 16 % (568); 25 % → 23 % (1.170); 35 % → 31 % (841); 44 % → 46 % (427); 54 % → 59 % (121) |
| Golpes | 18 % → 18 % (805); 25 % → 23 % (1.610); 35 % → 33 % (1.466); 45 % → 42 % (1.086); 55 % → 54 % (1.074); 65 % → 60 % (1.142); 74 % → 71 % (798) |

Tiros a puerta y puntos cuadran. **Bloqueos entre 54 % y 66 % y golpes en 65 %: el modelo dice de 4 a 7 puntos de más.**
Ya se veía en validación (bloqueos 54 % → 50 %, 65 % → 60 %) y no se corrigió después de abrir la prueba, para no
ajustar mirando el resultado. Queda como siguiente mejora (una corrección de la probabilidad medida en validación).

El intervalo de conteos del 90 % contiene el conteo real en el 96,7 % a 98,0 % de las unidades (cubre de más porque los
conteos son enteros). El intervalo de la media que da el motor es aproximado y no se pudo comprobar: la media
verdadera de un jugador no se observa.

## Lo que se probó y no entró (todo en validación)

| Idea | Resultado | Decisión |
|---|---|---|
| Igualdad y superioridad por separado (sección 6 de la especificación) | La caja no trae minutos en superioridad por jugador. Reconstruyendo los tiros en superioridad con el jugada a jugada: −0,0008 como mucho, sin significación, y ni dando el número REAL de superioridades del partido mejora | No entra como proyección aparte. Los intentos en superioridad sí entran como una estadística más del conjunto |
| Regresión jerárquica con el motor de conteos compartido (`fit_counts`): efecto de jugador y de rival, minutos como exposición | Tiros a puerta −0,0005 y bloqueos −0,0003 contra la contracción simple, sin significación (8 variantes) | No entra: empata con lo simple y pierde contra el conjunto |
| Tiros del equipo esperados con regresión de ataque, defensa y sede | Predice algo mejor el total del equipo (correlación 0,32 contra 0,26 de su media), pero en el jugador nada: +0,0001 a +0,0009 | No entra |
| Probabilidad de ganar de la casa (bwin, 610 partidos) como parte del entorno | Tiros a puerta +0,0003; puntos −0,0021 [−0,0046; +0,0005] | No entra |
| Línea de total de goles de la casa (bwin) | Solo hay 109 partidos y todos son del tramo de prueba: no se puede elegir sin mirar la prueba | No se usó |
| Rival en tiros a puerta (lo que concede) y sede | −0,0008 [−0,0018; +0,0002] | No entra |
| Tasa con más peso a lo reciente | Vida media 5 partidos empeora; 25, 40 y «todo» empatan | Sin peso por recencia en la tasa |
| 12 maneras de estimar los minutos (mezclas, descanso, repartir los minutos del equipo) | Todas empatan en probabilidad; repartir los minutos del equipo empeora (+0,0005) | La más simple |
| Posición fina (centro, ala, defensa) o por nivel de minutos | Sin diferencia | No entra |
| Intentos de tiro × parte que va a puerta (solo tiros a puerta) | −0,0032 [−0,0050; −0,0013] contra la simple: parecido al conjunto | Queda dentro del conjunto, que sirve a todos los mercados |
| Formas del conjunto: 3 juegos de estadísticas × con y sin minutos × 3 resúmenes | Diferencias de 0,0001 a 0,0007 entre las buenas | Una sola para todos los mercados |

En total se compararon unas 1.080 combinaciones de variante y mercado, todas en validación. La prueba se abrió una
vez, con el modelo ya fijado en el repositorio (commit `51ecb17`), y se informan los cinco modelos de las tablas.

## Cuánto podría aportar un buen motor de equipos (techo, no modelo)

En validación, dándole al modelo lo que pasó de verdad en el partido: el total real de tiros a puerta del equipo,
−0,021 [−0,024; −0,017]; los minutos reales del jugador, −0,010; el total real de bloqueos del equipo, −0,031; los
goles reales del equipo en puntos, −0,062. Casi todo el error que queda es lo que pasa en el partido, no el jugador.
El motor de equipos se conecta por `GameContext` (lo esperado hoy / lo habitual del equipo).

## Las únicas cuotas de jugadores guardadas (2 partidos del 19 de diciembre): anécdota

| Mercado | Líneas | Pasó | Casa sin margen (log loss) | Hoy | Nuevo | Distancia media a la casa: hoy → nuevo |
|---|---|---|---|---|---|---|
| Tiros a puerta | 35 | 51 % | 0,6815 | 0,6845 | 0,6587 | 4,6 → 3,5 puntos |
| Puntos, 1 o más | 45 | 38 % | 0,6152 | 0,6315 | 0,6436 | 5,4 → 3,6 puntos |

Con 2 partidos esto no demuestra nada, ni a favor ni en contra. Lo único que se ve es que el modelo nuevo queda más
cerca de la probabilidad de la casa que el de hoy.

## Lo que no está demostrado, y límites

- Nada sobre ganarle a la casa.
- Una sola temporada, de octubre a diciembre. No se sabe cómo se porta al empezar una temporada (los primeros 15
  partidos de cada equipo quedan fuera) ni con jugadores que cambian de equipo en gran número.
- La ventana de 40 partidos no se pudo medir: nadie tiene más de 36 partidos guardados.
- Las líneas «cercanas al nivel del jugador» son una regla propia; las de la casa solo están para 2 partidos.
- Bajas y lesiones: la tabla guardada se descargó después de los partidos, así que no se puede comprobar qué se sabía
  antes. No se usan.
- Mercados que la casa ofrece: con lo guardado solo se ven tiros a puerta, puntos y «anotará». Si ofrece bloqueos,
  asistencias o golpes solo se sabrá con una respuesta real de Kambi.
- Bloqueos y golpes: la probabilidad entre 55 % y 70 % sale alta (ver calibración).
- Error encontrado en datos que ya existían, sin tocar: `attempts` de Gold `team_game` cuenta dos veces los tiros
  bloqueados (media 70,3 contra 56,6 reales). Este motor no usa esa columna.

## Cómo repetirlo

```
python tools/nhl_skater_check.py --data <carpeta de datos> --fold validacion prueba todo --dispersion --jobs 2 --out predicciones.csv
```

Lee `<carpeta>/nhl/gold.db` y `silver.db` en solo lectura y no llama a ninguna API. Tarda 4 min 29 s la primera vez
con 2 procesos (lo lento es llamar al dossier de hoy para cada partido) y 46 s las siguientes, porque guarda lo lento
en `--cache`. Antes de medir comprueba que la probabilidad «de hoy» es la que publica `player_props` (90
probabilidades comparadas, iguales). La tabla de predicciones trae, por jugador, partido, mercado y línea: la media y
la probabilidad de hoy y del modelo nuevo, y lo que pasó. Las pruebas:
`python -m pytest tests/test_nhl_skater_features.py tests/test_nhl_skater_engine.py tests/test_nhl_skater_check.py`.
