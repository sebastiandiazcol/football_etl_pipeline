# Faltas y tarjetas en fútbol: lo medido

Rama `futbol-faltas-tarjetas`, montada sobre `main` (`f30f5cd`, que ya lleva `futbol-v8` y la primera fase de la
sección 10 del dossier). Segunda versión de este informe (23 de diciembre de 2026): corrige la primera con lo que
encontró una revisión independiente. La tarjeta y las faltas recibidas por jugador quedan conectadas al análisis, al
dossier y a la pantalla de jugadores **en esta rama**. Nada de esta rama está publicado.

Cómo leerlo:

- Todo sale de partidos ya jugados, calculados como si faltara por jugarlos: cada uno solo con lo anterior a su día,
  árbitro incluido.
- «Antes» es la fórmula publicada hoy, en las mismas filas. «Error» es el Brier: menos es mejor. Entre corchetes, el
  intervalo del 90 % remuestreando partidos enteros: si no cruza el cero, la diferencia no se explica por azar.
- **Elección**: partidos anteriores al 28 de noviembre. Con ellos se eligió todo.
- **Mirada posterior**: partidos desde el 28 de noviembre. Fueron el veredicto de la primera ronda, pero ya los leyeron
  tres partes (quien hizo el modelo, el revisor y el coordinador): **dejaron de ser un veredicto**. Aquí son una mirada
  más, y ninguna elección de la segunda ronda los usó.
- Las tablas de jugadores salen del análisis real, tal como queda conectado, con los 20 partidos por equipo que usa la
  app, y solo en las filas a las que el análisis les pone número.
- Todo está medido sobre `main` en `ce890dd`. Ahí las herramientas de medición solo dan fuerza a un rival que tenga
  cinco partidos guardados antes de la fecha. Eso mueve los goles ajustados por rival, no las faltas ni las tarjetas: la
  fórmula publicada da los mismos números de falta y tarjeta, fila por fila (2.897 filas), que antes de ese cambio, y la
  herramienta, corrida entera otra vez sobre esa base, da las mismas tablas.
- Después la rama se montó sobre `ffba6a1` y `f30f5cd` (dossier, sección 10), que no cambian ninguna probabilidad. Con
  el código final se repitieron los últimos 50 partidos de la herramienta y el partido de ejemplo: las 7.805 filas de
  jugador salen iguales, celda por celda, a las de la medición completa, y la tabla del partido de ejemplo es idéntica.

## En corto

1. **Tarjeta por jugador: entra, con una mejora más chica que la que decía la primera versión.** En la mirada posterior
   (2.113 filas, 110 partidos) el error baja de 0.1152 a 0.1113, [−0.0055; −0.0023]. Un tercio de eso lo daría también
   la fórmula anterior con un freno más fuerte; lo que el modelo añade encima es −0.0026 [−0.0037; −0.0015]. En la
   elección (347 filas, 31 partidos) empata: 0.1127 → 0.1111, [−0.0059; +0.0028].
2. **Faltas recibidas por jugador: entran como dos columnas nuevas (1 o más y 2 o más).** Contra la fórmula anterior
   aplicada a esa misma estadística: 1 o más, 0.2156 → 0.2107, [−0.0078; −0.0020]; 2 o más, empate (0.1227 → 0.1208,
   [−0.0037; +0.0000]). La casa no vende este mercado: es información, no una apuesta.
3. **Faltas cometidas por jugador: se queda la fórmula de siempre.** El arreglo más simple mejoraba en la elección y
   empeoró después: no entra. El dossier avisa de que, de 70 % para arriba, esa probabilidad sale unos 5 puntos alta.
4. **Reciben número los mismos jugadores que hoy.** No desaparece ni aparece ninguna fila.
5. **Faltas y tarjetas por equipo, mitades y roja en el partido: siguen fuera**, igual que en la primera ronda.
6. **Nada de esto dice que se le gane a la casa.** No hay cuotas pasadas de jugadores con las que compararse.

## Qué cambia para quien usa la app

- En la tabla de jugadores cambia P(tarjeta) y aparece lo nuevo. En la pantalla son tres columnas: P(≥1 falta
  recibida), P(≥2 faltas recibidas) y «Modelo de tarjeta y recibidas (partidos con minutos)». En el resumen para la IA,
  que tiene un tope de tamaño, van en corto: «Recibe ≥1/≥2 faltas (%)», con celdas como «45/12», y «Modelo
  tarjeta/recibidas», con celdas como «J+P 16».
- La columna del modelo dice cuál se usó y los partidos con minutos que lo sostienen. «jugador + partido» (J+P) es el
  completo. «jugador» (J) = faltó el cálculo de los equipos y se usó el siguiente modelo más simple; el análisis lo
  avisa. «(sin posición)» (s/p) = no se conoce su posición y se acercó al promedio de todos los jugadores. «fórmula
  anterior» (ant.) = el modelo no se aplicó.
- Lo demás no cambia. En el partido de abajo, de 1.371 filas de mercado cambian 35, todas de tarjeta por jugador, y el
  resto de la tabla de jugadores queda idéntico.
- Lo mismo en tres dossiers reales, hechos una vez con el código de `main` y otra con el de esta rama (AC Milan – Como
  con alineación y sin ella, e Inter – Lazio de copa). De unas 1.370 filas de mercado cambian entre 35 y 42, todas de
  tarjeta por jugador. De las 490 a 503 selecciones cambian entre 24 y 28, todas de tarjeta por jugador. Ninguna
  selección cambia de columna y se imprimen las mismas.
- En las selecciones, la fila de tarjeta de un jugador dice en la columna «Cálculo» qué modelo la calculó («tarjeta:
  jugador + partido») y por qué. Las demás filas conservan su texto.
- En «Escenarios por jugador» la tarjeta como titular, como suplente y sin alineación es la de este modelo en cada
  papel. Así la base de hoy dice lo mismo que la tabla de jugadores. La nota de la tabla lo avisa; los demás mercados
  siguen con su cuenta de siempre.
- Tamaño del resumen. Su tope es de 66 KB y ya se llenaba. Lo nuevo ocupa entre 1,1 y 1,4 KB, que son hasta cinco
  jugadores menos en la sección 9 cuando el partido va justo: AC Milan – Como sin alineación pasa de 40 a 35 (con 40
  se pasaría del tope por 203 bytes), Inter – Lazio pasa de 30 a 25 (con 30 se pasaría por 568) y AC Milan – Como con
  alineación conserva los 40. Los que salen son los de menos minutos esperados y siguen en `datos_completos.json`. Con
  el tope en 67 KB quedarían los mismos jugadores que hoy. El tope no se tocó: es una decisión de quien coordina.
- Los porteros ya no salen con 0.0 %. Los suplentes suben: su número pasa a ser «si entra al partido».
- El intervalo de la tarjeta se estrecha. En titulares pasa, de media, de «4 % a 34 %» a «9 % a 17 %» (12 partidos de
  liga, 215 filas). Ver la decisión 5.
- La leyenda de la tabla explica los modelos, dice que las faltas recibidas no se venden y lleva la nota sobre la zona
  alta de las faltas cometidas. También aclara que en un suplente conviven dos formas de contar: la tarjeta y las faltas
  recibidas son «si entra»; las demás columnas usan los minutos esperados, que ya cuentan que puede no entrar. Por eso
  un suplente con 5 minutos esperados puede tener 3 % de cometer falta y 22 % de recibirla. En el resumen va una versión
  corta de esa leyenda (497 bytes); en la pantalla, la completa.
- Versión del modelo: `futbol-v9`. La evidencia de la familia de jugadores frente a la casa empieza de cero.
- El análisis tarda de 0.4 a 0.5 segundos más: de 0.2 a 0.3 por el modelo (1.25 → 1.46 en este partido, sin
  remuestreo) y 0.2 por calcular la tarjeta en los tres papeles (0.36 s con los tres frente a 0.14 s con uno, medido
  aparte). Con el equipo muy ocupado, 3.15 → 4.13.

Atalanta – Nápoles, Serie A, 20 de diciembre de 2026, calculado solo con lo anterior a ese día y con su alineación:

| Jugador | Equipo | Papel | Tarjeta antes | Tarjeta ahora | 1+ faltas recibidas | 2+ | Modelo (partidos con minutos) | Lo que pasó |
|---|---|---|---|---|---|---|---|---|
| Marco Sportiello | Atalanta | titular | 0.0 % | 1.9 % | 13.8 % | 1.2 % | jugador + partido (7) | sin tarjeta, 0 recibidas |
| Mario Pasalic | Atalanta | titular | 12.9 % | 11.1 % | 40.5 % | 11.1 % | jugador + partido (17) | sin tarjeta, 2 recibidas |
| Nikola Krstovic | Atalanta | titular | 5.0 % | 10.4 % | 70.5 % | 38.4 % | jugador + partido (18) | sin tarjeta, 1 recibida |
| Giorgio Scalvini | Atalanta | titular | 18.2 % | 16.0 % | 30.3 % | 6.0 % | jugador + partido (16) | sin tarjeta, 0 recibidas |
| Franck Kessié | Atalanta | titular | 21.6 % | 13.7 % | 55.2 % | 21.8 % | jugador + partido (10) | tarjeta, 0 recibidas |
| Thomas Kristensen | Atalanta | titular | 20.3 % | 14.8 % | 25.5 % | 4.4 % | jugador + partido (10) | sin tarjeta, 1 recibida |
| Raoul Bellanova | Atalanta | titular | 5.2 % | 10.0 % | 45.8 % | 14.8 % | jugador + partido (15) | sin tarjeta, 1 recibida |
| Nicola Zalewski | Atalanta | titular | 6.1 % | 12.1 % | 77.9 % | 49.1 % | jugador + partido (18) | sin tarjeta, 1 recibida |
| Eljif Elmas | Atalanta | titular | 9.3 % | 10.7 % | 34.2 % | 7.8 % | jugador + partido (18) | sin tarjeta, 1 recibida |
| Davide Zappacosta | Atalanta | titular | 15.2 % | 12.9 % | 37.4 % | 9.4 % | jugador + partido (18) | sin tarjeta, 0 recibidas |
| Charles de Ketelaere | Atalanta | titular | 7.7 % | 10.3 % | 54.0 % | 21.0 % | jugador + partido (19) | sin tarjeta, 1 recibida |
| Jonathan Rowe | Atalanta | suplente | 12.2 % | 6.9 % | 44.3 % | 14.7 % | jugador + partido (17) | sin tarjeta, 1 recibida |
| Éderson | Atalanta | suplente | 4.6 % | 7.1 % | 28.6 % | 6.3 % | jugador + partido (20) | sin tarjeta, 0 recibidas |
| Sead Kolasinac | Atalanta | suplente | 2.6 % | 6.8 % | 12.4 % | 1.1 % | jugador + partido (13) | sin tarjeta, 0 recibidas |
| Kamaldeen Sulemana | Atalanta | suplente | 3.2 % | 5.8 % | 26.0 % | 5.1 % | jugador + partido (5) | no jugó |
| Lazar Samardzic | Atalanta | suplente | 1.4 % | 6.8 % | 13.5 % | 1.2 % | jugador + partido (14) | no jugó |
| Lorenzo Bernasconi | Atalanta | suplente | 0.3 % | 5.0 % | 12.4 % | 1.2 % | jugador + partido (14) | no jugó |
| Gianluca Gaetano | Atalanta | suplente | 1.1 % | 6.1 % | 24.4 % | 4.5 % | jugador + partido (13) | sin tarjeta, 0 recibidas |
| Gianluca Scamacca | Atalanta | suplente | 0.3 % | 5.0 % | 26.0 % | 5.4 % | jugador + partido (14) | sin tarjeta, 0 recibidas |
| Vanja Milinkovic-Savic | Nápoles | titular | 0.0 % | 1.8 % | 4.3 % | 0.1 % | jugador + partido (13) | sin tarjeta, 1 recibida |
| Scott McTominay | Nápoles | titular | 25.9 % | 14.5 % | 66.1 % | 33.0 % | jugador + partido (17) | sin tarjeta, 2 recibidas |
| Giovanni Di Lorenzo | Nápoles | titular | 8.9 % | 13.5 % | 56.6 % | 23.1 % | jugador + partido (15) | sin tarjeta, 0 recibidas |
| Rasmus Höjlund | Nápoles | titular | 11.6 % | 9.0 % | 55.9 % | 22.4 % | jugador + partido (19) | sin tarjeta, 1 recibida |
| Benoit Badiashile | Nápoles | titular | 8.1 % | 14.3 % | 31.2 % | 6.4 % | jugador + partido (7) | sin tarjeta, 0 recibidas |
| Rafa Marín | Nápoles | titular | 20.1 % | 17.5 % | 37.0 % | 9.1 % | jugador + partido (14) | sin tarjeta, 0 recibidas |
| Billy Gilmour | Nápoles | titular | 16.0 % | 12.3 % | 50.4 % | 17.9 % | jugador + partido (17) | sin tarjeta, 0 recibidas |
| Mathías Olivera | Nápoles | titular | 16.6 % | 16.0 % | 40.9 % | 11.3 % | jugador + partido (16) | sin tarjeta, 0 recibidas |
| Matteo Politano | Nápoles | titular | 4.0 % | 7.9 % | 55.5 % | 22.2 % | jugador + partido (20) | sin tarjeta, 1 recibida |
| Noa Lang | Nápoles | titular | 11.4 % | 9.6 % | 54.7 % | 21.4 % | jugador + partido (17) | sin tarjeta, 0 recibidas |
| Costantino Favasuli | Nápoles | titular | 22.9 % | 14.6 % | 54.1 % | 21.5 % | jugador + partido (8) | sin tarjeta, 2 recibidas |
| Frank Anguissa | Nápoles | suplente | 5.5 % | 7.1 % | 18.4 % | 2.5 % | jugador + partido (15) | sin tarjeta, 0 recibidas |
| David Neres | Nápoles | suplente | 5.7 % | 6.5 % | 26.7 % | 5.1 % | jugador + partido (6) | sin tarjeta, 0 recibidas |
| Alisson Santos | Nápoles | suplente | 0.4 % | 5.0 % | 21.6 % | 3.4 % | jugador + partido (5) | sin tarjeta, 0 recibidas |
| Stanislav Lobotka | Nápoles | suplente | 0.2 % | 6.2 % | 30.9 % | 7.0 % | jugador + partido (12) | sin tarjeta, 0 recibidas |
| Luca Marianucci | Nápoles | suplente | 0.7 % | 8.3 % | 12.0 % | 1.1 % | jugador + partido (4) | no jugó |

## Qué corrige esta versión

| La primera versión decía | La revisión encontró | Qué se hizo |
|---|---|---|
| La tarjeta mejora 0.0042 | Cerca de la mitad era que la fórmula publicada frena poco hacia la posición (270 minutos; 27 filas con 0 exacto), y lo que aportaba el contexto del equipo salía en su mayor parte (73 %) de Serie A | Se midió en las filas que se publican y se partió la mejora en sus fuentes: está abajo |
| Las faltas recibidas mejoran al promedio de la posición | El rival justo es la fórmula publicada aplicada a esa estadística | Esa es ahora la comparación |
| Mínimo de 15 partidos jugados | Producción cuenta partidos en la lista; el mínimo nuevo dejaba sin número a 1.094 de las 2.113 filas | El mismo criterio de producción, en un solo sitio; con pocos partidos el número se acerca al de la posición |
| Los parámetros se eligieron en el periodo de elección | Se eligieron con 6.413 filas de jugadores con 5 o más partidos, el 98.4 % con menos de 15: no era la población del informe | Se dice aquí. Lo que se eligió en la segunda ronda se eligió con reglas escritas antes, y se informa la población que se publica |
| Un suplente comete 1.58 veces las faltas por minuto y recibe 1.88 veces las tarjetas | Medido cuando casi nadie tenía 15 partidos; en habituales que entraban del banquillo decía 33 % de cometer falta y pasó 21 % | Minutos añadidos por entrada, medidos dentro de cada jugador |
| 39 pruebas en verde | 7 de 16 cambios de una línea pasaban todas las pruebas, y 4 movían números que se muestran | Pruebas con valores exactos; hoy 32 cambios de una línea y todos hacen fallar alguna |
| Se puede conectar | Conectado tal cual, lo que se espera del equipo se perdía en silencio | Va por id de equipo, es un error si no corresponde, y una prueba pasa por el análisis real |
| Mercado nuevo de faltas recibidas | No tenía emparejamiento de cuotas | La casa no lo vende: columnas informativas, sin filas de mercado |

## Jugadores

En los 141 partidos con filas con número hay 2.460 filas de jugadores que jugaron (1.828 titulares y 632 suplentes): 347
en la elección (31 partidos) y 2.113 en la mirada posterior (110 partidos). Son pocas en la elección porque antes de
diciembre casi ningún equipo tenía 15 partidos guardados.

### Tarjeta

Con la alineación del partido, que es lo que se ve cuando ya salió la oficial:

| Periodo | Quiénes | Filas | Pasó | Antes decía | Ahora dice | Error antes | Error ahora | Diferencia | |
|---|---|---|---|---|---|---|---|---|---|
| Elección | todos | 347 | 13.3 % | 11.3 % | 14.2 % | 0.1127 | 0.1111 | −0.0015 [−0.0059; +0.0028] | empate |
| Elección | titulares | 253 | 17.0 % | 14.5 % | 16.3 % | 0.1423 | 0.1393 | −0.0030 [−0.0091; +0.0030] | empate |
| Elección | suplentes que entran | 94 | 3.2 % | 2.8 % | 8.7 % | 0.0330 | 0.0355 | +0.0025 [−0.0009; +0.0058] | empate |
| Mirada posterior | todos | 2.113 | 13.2 % | 10.6 % | 13.0 % | 0.1152 | 0.1113 | −0.0039 [−0.0055; −0.0023] | mejora |
| Mirada posterior | titulares | 1.575 | 14.5 % | 13.3 % | 14.8 % | 0.1236 | 0.1203 | −0.0033 [−0.0054; −0.0012] | mejora |
| Mirada posterior | suplentes que entran | 538 | 9.5 % | 2.9 % | 8.0 % | 0.0907 | 0.0850 | −0.0057 [−0.0083; −0.0032] | mejora |

- Pérdida logarítmica: elección 0.4381 → 0.3805, [−0.1198; −0.0066]; mirada posterior 0.4364 → 0.3769,
  [−0.0814; −0.0392]. La fórmula anterior da menos de 1 % a 304 de las 2.460 filas, y en el 8.9 % de ellas hubo tarjeta
  (a 71 les da 0 exacto, con 6 tarjetas). El modelo nuevo no baja de 1.2 %.
- Liga (1.720 filas, 89 partidos): −0.0042 [−0.0058; −0.0024]. Copas y Europa (393 filas, 21 partidos): −0.0028
  [−0.0073; +0.0011].

### De dónde sale la mejora de la tarjeta

Mirada posterior, las mismas 2.113 filas. Cada paso cambia una sola cosa:

| Paso | Todos | Titulares (1.575) | Suplentes que entran (538) |
|---|---|---|---|
| 1. La fórmula anterior, con un freno más fuerte hacia la posición (1.800 minutos en vez de 270) | −0.0013 [−0.0024; −0.0002] | −0.0017 [−0.0031; −0.0003] | −0.0003 [−0.0007; +0.0002] |
| 2. De ahí al modelo nuevo sin el partido de hoy («jugador») | −0.0019 [−0.0031; −0.0007] | −0.0009 [−0.0024; +0.0005] | −0.0048 [−0.0072; −0.0025] |
| 3. Añadir lo que se espera de su equipo hoy («jugador + partido») | −0.0006 [−0.0014; +0.0001] | −0.0006 [−0.0016; +0.0003] | −0.0007 [−0.0014; +0.0000] |
| Total: de la fórmula anterior a lo que se publica | −0.0039 [−0.0055; −0.0023] | −0.0033 [−0.0054; −0.0012] | −0.0057 [−0.0083; −0.0032] |

- **Titulares**: la mitad de la mejora (0.0017 de 0.0033) la tendría la fórmula anterior con solo frenar más. Encima de
  eso, el modelo completo añade −0.0016 [−0.0028; −0.0004].
- **Suplentes**: casi todo es el nivel. De los suplentes que entraron vio tarjeta el 9.5 %; la fórmula anterior decía
  2.9 % y el modelo nuevo dice 8.0 %. Es sobre todo lo que significa el número («si entra»), no mejor puntería.
- **Lo que se espera del equipo hoy** aporta poco y puede ser cero: −0.0006 [−0.0014; +0.0001]. Se mantiene porque así
  se eligió y se midió; quitarlo ahora sería elegir con la mirada posterior.
- **Por liga**: Serie A (742 filas) −0.0033 [−0.0054; −0.0011]; el resto (1.371 filas) −0.0042 [−0.0064; −0.0020]. En
  estas filas la mejora no está concentrada en una liga: Serie A es el 35 % de las filas y el 30 % de la mejora. La
  revisión sí la vio concentrada (el 73 % de lo que aportaba el contexto), con las filas de la primera ronda: 998 filas de
  jugadores con 15 o más partidos jugados, muestras de 40 partidos y los multiplicadores de suplentes de entonces.
- **En la elección** (347 filas) el modelo nuevo y la fórmula anterior con freno fuerte empatan en error: +0.0000
  [−0.0026; +0.0026]; en pérdida logarítmica, −0.0416 [−0.1002; +0.0023].

El tamaño honesto, entonces: frente a la fórmula publicada, −0.0039; frente a esa misma fórmula bien frenada, −0.0026 en
la mirada posterior y nada en la elección.

### Faltas recibidas

«Antes» es aquí la fórmula publicada aplicada a las faltas recibidas, que hoy no se muestran: es el rival justo. La
primera versión comparaba con el promedio de la posición, que es más fácil de superar.

| Mercado | Periodo | Quiénes | Filas | Pasó | Antes decía | Ahora dice | Error antes | Error ahora | Diferencia | |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 o más | Elección | todos | 347 | 46.4 % | 43.5 % | 44.9 % | 0.1985 | 0.1953 | −0.0032 [−0.0091; +0.0037] | empate |
| 1 o más | Mirada posterior | todos | 2.113 | 45.9 % | 44.0 % | 44.7 % | 0.2156 | 0.2107 | −0.0049 [−0.0078; −0.0020] | mejora |
| 1 o más | Mirada posterior | titulares | 1.575 | 52.3 % | 53.3 % | 51.1 % | 0.2206 | 0.2172 | −0.0034 [−0.0064; −0.0006] | mejora |
| 1 o más | Mirada posterior | suplentes que entran | 538 | 27.3 % | 16.9 % | 26.1 % | 0.2012 | 0.1918 | −0.0093 [−0.0166; −0.0023] | mejora |
| 2 o más | Elección | todos | 347 | 22.2 % | 17.5 % | 18.0 % | 0.1423 | 0.1408 | −0.0015 [−0.0053; +0.0029] | empate |
| 2 o más | Mirada posterior | todos | 2.113 | 17.5 % | 17.8 % | 17.9 % | 0.1227 | 0.1208 | −0.0018 [−0.0037; +0.0000] | empate |
| 2 o más | Mirada posterior | titulares | 1.575 | 21.9 % | 23.1 % | 22.0 % | 0.1495 | 0.1474 | −0.0021 [−0.0045; +0.0002] | empate |

Las dos líneas salen de un solo modelo, así que no pueden contradecirse entre sí.

**La casa no vende faltas recibidas por jugador**, hasta donde llegan los registros guardados: las respuestas de Rushbet
y BetPlay de un partido (19 de diciembre) y las de las pruebas. Mercados de jugador que sí aparecen: faltas cometidas,
remates, tiros a puerta, tarjeta, roja, «marca o recibe tarjeta» y asistencias. Por eso no se añadió emparejamiento de
cuotas ni filas de mercado: las dos columnas son informativas.

### ¿Se cumplen los porcentajes?

Mirada posterior, con la alineación. «Dice» es el promedio de lo que dio el modelo en ese tramo; «pasó», lo que ocurrió.

| Mercado y tramo | Ahora dice | pasó | Filas | Antes decía | pasó | Filas |
|---|---|---|---|---|---|---|
| Tarjeta, menos de 10 % | 6.6 % | 7.2 % | 708 | 3.9 % | 9.7 % | 1.221 |
| Tarjeta, de 10 a 20 % | 14.5 % | 14.6 % | 1.122 | 14.9 % | 15.0 % | 519 |
| Tarjeta, de 20 a 30 % | 23.1 % | 22.3 % | 274 | 24.3 % | 20.5 % | 283 |
| Tarjeta, 30 % o más | 31.7 % | 33.3 % | 9 | 34.6 % | 27.8 % | 90 |
| 1 o más recibidas, de 60 a 70 % | 64.5 % | 67.4 % | 340 | 65.2 % | 62.2 % | 270 |
| 1 o más recibidas, 70 % o más | 76.0 % | 77.1 % | 223 | 79.8 % | 74.1 % | 390 |

En la elección, 1 o más recibidas con 70 % o más son 36 filas: dijo 76.2 % y pasó 88.9 %. Los dos periodos juntos: 259
filas, 76.0 % dicho y 78.8 % ocurrido. Ninguna tarjeta llega a 40 %: en tarjeta por jugador no hay zona de 70 %.

### Jugadores con pocos partidos con minutos

Más de la mitad de las filas con número son de jugadores con menos de 15 partidos con minutos en la muestra (ver «La
regla de los 15 partidos»). Ahí el número se acerca más al de su posición. Mirada posterior, diferencia con lo de antes:

| Partidos con minutos | Filas | Tarjeta | 1 o más recibidas | 2 o más recibidas |
|---|---|---|---|---|
| Menos de 15 | 1.071 | −0.0031 [−0.0055; −0.0008] | −0.0047 [−0.0089; −0.0005] | −0.0009 [−0.0033; +0.0015] |
| 15 o más | 1.042 | −0.0048 [−0.0073; −0.0022] | −0.0052 [−0.0087; −0.0016] | −0.0028 [−0.0056; +0.0001] |

### Suplentes

La primera versión multiplicaba la tasa por minuto del suplente (1.58 en faltas, 1.42 en recibidas, 1.88 en tarjeta).
Esos números comparaban suplentes con titulares, que son jugadores y posiciones distintos: dentro de una misma posición
la diferencia en faltas es 1.36 a 1.41, y puesto encima del promedio de la posición la mezcla se contaba dos veces.

Ahora se midió comparando a cada jugador consigo mismo, con todos los partidos oficiales anteriores al 28 de noviembre
(16.681 filas de 3.381 jugadores; 1.275 tienen los dos papeles). Lo que mejor describe los datos no es un multiplicador
sino unos minutos de más por entrada: **6.4 en faltas cometidas [5.2; 7.6], 4.0 en recibidas [2.9; 5.1] y 18.1 en
tarjeta [14.0; 23.4]**. El que entra juega el final del partido, descuento incluido, que los minutos guardados no cuentan.
Con el multiplicador, el exceso del suplente era de 2.16 veces en entradas de hasta 10 minutos y de 1.13 en las de más
de 30: justo lo que dan unos minutos fijos.

Comprobado en la elección con los suplentes de 5 o más partidos (1.189 filas, 178 partidos): recibir falta pasó en el
26.0 %; los multiplicadores decían 29.3 % y los minutos añadidos 26.4 %. Tarjeta: pasó 7.7 % y dicen 8.2 %; sin ningún
ajuste dirían 4.6 %, y eso es peor (+0.0011 [+0.0002; +0.0020]). Los titulares no se mueven.

**Lo que la elección no pudo sostener.** De los suplentes a los que el análisis pone número (15 partidos en la lista)
la elección solo tiene 94 filas, y habituales del banquillo con 15 partidos jugados, 25. Con eso no se puede medir un
trato aparte para ellos, y no se hizo. El tamaño del posible error, como se ve hoy:

| Suplentes con número que entraron | Filas | Tarjeta: dijo / pasó | 1 o más recibidas: dijo / pasó | 2 o más: dijo / pasó |
|---|---|---|---|---|
| Elección | 94 | 8.7 % / 3.2 % | 25.0 % / 21.3 % | 5.4 % / 6.4 % |
| Mirada posterior | 538 | 8.0 % / 9.5 % | 26.1 % / 27.3 % | 5.7 % / 4.6 % |
| Los dos periodos | 632 | 8.1 % / 8.5 % | 26.0 % / 26.4 % | 5.7 % / 4.9 % |
| De ellos, con 15 o más partidos con minutos | 222 | 8.1 % / 7.7 % | 26.8 % / 31.1 % | 6.0 % / 5.9 % |

En la elección la tarjeta de estos suplentes salió alta (3 tarjetas en 94 filas donde se esperaban 8); en la mirada
posterior quedó en su sitio. Con 94 filas no se distingue un error del azar.

El 33 % contra 21 % de la primera versión era de las faltas cometidas con la fórmula nueva, que no se muestra: en
faltas cometidas se queda la de producción.

### Antes de conocer la alineación

El mismo análisis sin alineación (lo que se ve el día anterior). Diferencia con lo de antes:

| Periodo | Filas | Tarjeta | 1 o más recibidas | 2 o más recibidas |
|---|---|---|---|---|
| Elección | 349 | −0.0017 [−0.0059; +0.0023] | −0.0052 [−0.0128; +0.0034] | −0.0076 [−0.0122; −0.0028] |
| Mirada posterior | 2.127 | −0.0047 [−0.0061; −0.0033] | −0.0086 [−0.0131; −0.0041] | −0.0030 [−0.0055; −0.0004] |

Sin alineación el número mezcla «sale de titular» y «entra del banquillo», y nadie sabe cuál será. A los que luego
fueron titulares (1.567 filas) les dijo 43.1 % de recibir falta y pasó 52.2 %; a los que se quedaron en el banquillo y
entraron (560 filas) les dijo 43.0 % y pasó 26.6 % (la fórmula anterior, 37.0 %). En estos últimos, 2 o más recibidas
queda peor que antes: +0.0037 [+0.0006; +0.0068] (dijo 16.5 %, antes 11.7 %, pasó 4.5 %). Los números de jugador se leen
bien con la alineación; sin ella son un promedio de dos casos muy distintos.

### Cuando falta el cálculo de los equipos

En 27 de los 141 partidos (355 de 2.460 filas) las filas dicen «jugador»: son siempre partidos en que el rival tiene
muy poca historia guardada (21 de torneos europeos, 2 de copa y 4 de liga), y no sale lo que se espera de cada equipo.
El análisis lo avisa. En esas filas la tarjeta queda −0.0030 [−0.0077; +0.0015] frente a lo de antes: empate, del mismo
lado.

### Faltas cometidas: la fórmula de siempre y su zona alta

La fórmula publicada promete de más justo donde se apuesta. Con 70 % o más dijo 77.1 % y pasó 71.6 % (419 filas; en la
elección 64 filas, 77.2 % y 60.9 %; en la mirada posterior 355 filas, 77.0 % y 73.5 %).

Se probó el arreglo más simple: en esa misma fórmula, cuánto pesa el promedio de la posición (hoy 270 minutos). La
regla se escribió antes: elegir el valor en la elección por pérdida logarítmica de 1 o más y 2 o más faltas, y que entre
solo si en la elección no empeora el error ni aleja la zona de 70 %, y en la mirada posterior acerca esa zona sin perder.

| Minutos de freno | 1 o más faltas | 2 o más faltas | Tarjeta (fórmula anterior) |
|---|---|---|---|
| 270 (hoy) | 0.7435 | 0.4653 | 0.4381 |
| 450 | 0.7376 | 0.4600 | 0.4309 |
| 720 | 0.7332 | 0.4562 | 0.4262 |
| 900 | 0.7317 | 0.4549 | 0.4247 |
| 1.350 | 0.7297 | 0.4534 | 0.4228 |
| 1.800 | 0.7289 | 0.4529 | 0.4221 |
| 2.700 | 0.7285 | 0.4530 | 0.4219 |
| 3.600 | 0.7285 | 0.4533 | 0.4220 |
| Solo la posición | 0.7306 | 0.4568 | 0.4247 |

(Pérdida logarítmica en la elección, 347 filas.) Elegido: 1.800. Con 2.700 la suma baja 0.0003 más; entre valores así
de cercanos la regla era quedarse con el más parecido al de hoy.

| | Elección (347 filas) | Mirada posterior (2.113 filas) |
|---|---|---|
| Error de 1 o más faltas, de 270 a 1.800 | 0.2306 → 0.2270, −0.0037 [−0.0099; +0.0024] | 0.2134 → 0.2163, **+0.0029 [+0.0008; +0.0051]** |
| Zona de 70 % o más con 270 | 64 filas: dijo 77.2 %, pasó 60.9 % | 355 filas: dijo 77.0 %, pasó 73.5 % |
| Zona de 70 % o más con 1.800 | 44 filas: dijo 74.9 %, pasó 61.4 % | 277 filas: dijo 74.3 %, pasó 74.7 % |
| Zona de 60 a 70 % con 270 | | 420 filas: dijo 64.9 %, pasó 62.1 % |
| Zona de 60 a 70 % con 1.800 | | 667 filas: dijo 64.6 %, pasó 60.1 % |

**Resultado: no entra.** Arregla la zona de 70 %, pero el conjunto empeora con un intervalo que no cruza el cero.
Producción queda sin tocar y el dossier lleva la nota: «P(≥1 falta) de 70 % o más ha salido unos 5 puntos alta (dijo
77 %, pasó 72 %, 419 casos)». Una lectura posible, no probada: el promedio de la posición incluye a los suplentes, y al
acercar más a los titulares a ese promedio se les sube (con 1.800 dice 57.0 % a los titulares; con 270, 54.9 %; pasó
54.3 %).

Dos datos más de la fórmula publicada, sin cambios en esta rama: 2 o más faltas entre 40 % y 70 % dijo 48.1 % y pasó
36.6 % (254 filas); y en la tarjeta el freno de 1.800 sí mejora en los dos periodos (mirada posterior 0.1152 → 0.1139,
[−0.0024; −0.0002]), pero esa fórmula ya solo se usa si el modelo nuevo falla, y se dejó como estaba.

### La regla de los 15 partidos

«Menos de 15 partidos: sin probabilidad.» Hoy la app la aplica así (`analysis/players.py`, `gets_probability`): cuenta
los partidos de la muestra (los últimos 20 de su equipo, de cualquier torneo, amistosos y prórrogas incluidos) en los que
el jugador **figura en la lista del partido, haya jugado o no**, y pide además minutos esperados hoy (una baja, o alguien
sin minutos en sus 5 últimas apariciones, queda sin número).

Con esa cuenta, en los 302 partidos medidos el análisis pone número a 2.897 filas de jugador. De ellas, 1.676 (el 58 %)
tienen **menos de 15 partidos con minutos** en la muestra; 490, menos de 10; 65, menos de 5. La mitad de las filas con
número tiene 14 o menos (lo habitual va de 6 a 18).

Esta rama no cambia la regla: reciben número exactamente los mismos. Si la regla quisiera decir «15 partidos jugados»,
el 58 % de las filas de hoy se quedaría sin número. Es una pregunta para el usuario.

## Equipos

Esta parte es de la primera ronda y no cambió. Se volvió a correr con el código final y da los mismos números. Aquí sí
hubo un veredicto limpio: los parámetros se eligieron con los partidos anteriores al 28 de noviembre (138 partidos) y los
104 posteriores se miraron una sola vez, con todo ya fijado. El motor de equipos sigue fuera; solo se usa por dentro,
para decirle al modelo de jugadores qué se espera de cada equipo hoy.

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

Primera ronda: unas 520 variantes, todas con los partidos del periodo de elección.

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
- No se probó: tarjetas como fracción de las faltas con tasa del árbitro; el marcador esperado dentro del conteo; modelos
  con estado oculto o de bajo rango.

Segunda ronda, todo elegido con partidos anteriores al 28 de noviembre:

- Suplentes, cuatro formas: los multiplicadores de la primera ronda, multiplicadores medidos dentro de cada jugador
  (1.27 / 1.14 / 1.86), minutos añadidos y nada. Se quedaron los minutos añadidos.
- Freno de la fórmula publicada: nueve valores, de 270 minutos a «solo la posición». No entra ninguno.
- No se volvieron a ajustar los pesos de la tarjeta (posición, faltas, tarjetas propias, equipo): con los de la primera
  ronda el nivel ya cuadraba, y reajustarlos habría sido otra elección sobre los mismos partidos.
- La fórmula nueva de faltas cometidas se sigue calculando y midiendo, pero no se muestra.

## Pruebas

- 92 pruebas propias: motor de equipos 23, jugadores 41, herramienta 21, conexión con el análisis 7.
- Valores exactos. Con una historia conocida, la tarjeta de un titular da 0.3664 y la de un suplente 0.2147; 1 o más
  recibidas 0.7504 y 2 o más 0.4485; sus bandas también están fijadas. La cuenta va en el comentario de cada prueba y se
  rehízo aparte, sin el código.
- Cambios de una línea: se rompió el código en 32 sitios, uno cada vez (los 16 de la revisión llevados al código nuevo,
  9 en el paso al análisis y las bandas, 7 en el análisis). Los 32 hacen fallar alguna prueba. En la primera pasada dos
  no la hacían fallar (el árbitro llegando al cálculo con su control apagado; la banda de las faltas recibidas con otra
  distribución): cada uno tiene ahora su prueba. Al montar la rama sobre el dossier nuevo se añadieron los tres papeles
  de la tarjeta, su paso a «Escenarios por jugador», el texto de «Cálculo» y las celdas cortas del resumen: se
  rompieron en 16 sitios más y los 16 hacen fallar alguna prueba.
- La prueba de referencia del dossier (`tests/test_dossier_scope.py`) no hubo que reescribirla: se arma con una tabla
  inventada, sin correr el análisis y sin ninguna fila de tarjeta por jugador, así que este cambio no mueve nada en
  ella. Lo que sí cambia se comprobó en los tres dossiers reales de arriba.
- La conexión se prueba pasando por el análisis real: que lo que se espera de cada equipo llega a sus jugadores, que se
  puede apagar y entonces todo queda como antes, que un fallo deja la fórmula anterior y lo dice, que sin el cálculo de
  los equipos se usa el modelo más simple y lo dice, y que un partido pasado solo ve árbitros de días anteriores.
- Suite completa en una copia limpia: se corre sobre el último commit; el resultado va en el mensaje de entrega.

## Decisiones tomadas y qué pasa si están mal

Del coordinador, tras la revisión: la tarjeta va con el contexto del equipo; las faltas recibidas, con un solo modelo
para toda la escalera; las faltas cometidas se quedan con la fórmula publicada; el motor de equipos, fuera; reciben
número los mismos jugadores que hoy.

De esta ronda:

1. **Suplentes con minutos añadidos, sin multiplicador.** Si está mal: sus números se mueven de 1 a 4 puntos. La forma
   anterior decía 3 puntos de más en faltas recibidas.
2. **No hay trato aparte para habituales que hoy están en el banquillo.** La elección no daba para medirlo (94 filas).
   Si hace falta: su tarjeta podría estar hasta 5 puntos alta, que es lo que se vio en esas 94 filas y no después.
3. **Lo que se espera del equipo hoy se mantiene** aunque en las filas que se publican aporta −0.0006 y puede ser cero.
   Si sobra: una pieza más que mantener, y en uno de cada cinco partidos medidos no se pudo calcular. Ese cálculo se
   ajustó en la primera ronda con hasta 40 partidos por equipo y dentro del análisis recibe los 20 de la app: lo medido
   aquí es con 20.
4. **El árbitro entra en ese cálculo solo si «Ajustar por árbitro» está encendido.** Si está mal: con el control apagado
   la tarjeta por jugador no ve al árbitro, y la mejora se midió con él.
5. **Las bandas de tarjeta y faltas recibidas** son el intervalo del 90 % de la tasa propia del jugador, con los
   partidos que la sostienen. La de la tarjeta queda mucho más estrecha que la de antes: en 12 partidos de liga (365
   filas), de 21 puntos de ancho a 7; en titulares, de 30 a 8, y el borde de abajo sube de 4 % a 9 %. Es lo que
   corresponde a un número que se acerca más a la posición, pero no incluye la duda sobre el equipo. Comprobación
   indirecta, con filas ya leídas: en los 438 jugadores con 3 o más filas no se ve que se aparten del número del modelo
   más de lo que da el azar. En tarjeta, como mucho ±55 % del número, y la banda usa ±33 %; en 1 o más faltas recibidas,
   como mucho ±18 %, y la banda usa ±40 %. Esa banda es la que mira el filtro de CON VALOR («mínimo del intervalo mayor
   que el mercado»). Hoy no mueve ninguna selección: CON VALOR pide cuota de 2.35 o menos, y la tarjeta más alta que dio
   el modelo en las 2.460 filas es 34 %. Si está mal: una banda estrecha dejaría pasar ese filtro antes de tiempo.
6. **Toda la familia de jugadores empieza su evidencia de cero en `futbol-v9`**, no solo la tarjeta: todos los mercados
   de jugador comparten familia. Había empezado en `futbol-v7`, un día antes. Si está mal: se deja de contar un día de
   remates y faltas por jugador.
7. **Faltas recibidas sin filas de mercado.** Si la casa empieza a venderlas: hay que añadir el emparejamiento y las filas.
8. **La fórmula anterior de tarjeta no se tocó**, aunque un freno más fuerte la mejora. Solo se usa si el modelo nuevo
   falla. Si está mal: ese caso raro sale 0.0013 peor de lo que podría.
9. **Producción se corrió con el árbitro limitado a sus partidos anteriores.** Tal como está publicada, al analizar un
   partido pasado usa también ese partido y los siguientes. Si está mal: el «antes» saldría algo mejor de lo medido.
10. **Los suplentes llevan la probabilidad «si entra»** en tarjeta y faltas recibidas; las demás columnas siguen con
    los minutos esperados de producción. No se convirtió una forma en la otra. La app ya liquida así sus propios
    registros: una apuesta de jugador es nula si no jugó (`analysis/tracking.py`, `player_outcome`). Que la casa haga lo
    mismo no se pudo comprobar aquí. Si la da por perdida, esos números están inflados para apostar. En titulares no
    cambia nada.
11. **Equipos (primera ronda):** el veredicto se leyó con 8 o más partidos antes por equipo, no 15; el árbitro se
    comparó con el promedio general, y eso contó dos veces el nivel de la liga; las tarjetas de torneos europeos van al
    nivel de la liga.
12. **En «Escenarios por jugador» la tarjeta sale del modelo en cada papel**, no de la misma tasa con otros minutos como
    los demás mercados de esa tabla. Donde la cuenta de siempre no da número (0 minutos esperados en esa base), la
    tarjeta tampoco lo da. Si está mal: esa columna no es comparable con las otras; la nota de la tabla lo avisa.
13. **En el resumen lo nuevo va en corto y el tope de 66 KB no se tocó.** Si está mal: hasta cinco jugadores menos en la
    sección 9 en los partidos que van justos de tamaño. Se arregla subiendo el tope a 67 KB o sacando del resumen la
    columna de faltas recibidas, que no tiene mercado.

## Qué no está probado

- Que algo de esto le gane a la casa. No hay cuotas pasadas de jugadores; de faltas recibidas no hay ni cuota actual.
- Un veredicto limpio para la segunda ronda. La mirada posterior ya estaba leída, y en la elección las filas que se
  publican son 347 de 31 partidos: ahí todo empata en error. La prueba que falta es la de los partidos que se jueguen
  desde ahora, que la app registra y liquida sola.
- Los habituales que hoy están en el banquillo, como grupo aparte.
- Las bandas: solo la comprobación indirecta de la decisión 5.
- La alineación probable. Se midió con la oficial y sin ninguna.
- Que la casa anule la apuesta de un jugador que no llega a jugar (decisión 10).
- El efecto del árbitro: ni el de este motor ni el de producción.
- Partidos con un rival de poca historia: van con el modelo «jugador», medido en 27 partidos.
- Los tres papeles de «Escenarios por jugador» por separado. El modelo se midió con la alineación (titular o suplente)
  y sin ella; no se midió qué pasa cuando el papel supuesto no es el que tuvo.

## Cómo repetirlo

Con la carpeta de datos en `FOOTBALL_DATA_DIR`:

- `python -m tools.discipline_check --cache CARPETA --jobs 2 --out CARPETA_SALIDA` hace todas las tablas de jugadores y
  equipos. La primera vez corre el análisis real en unos 300 partidos (unos 12 minutos); después, menos de un minuto, y
  da exactamente las mismas tablas.
- `--selection-only` deja fuera la mirada posterior. `--typical` vuelve a medir los valores típicos del archivo
  `config/sports/football_discipline.toml`, incluidos los minutos añadidos de los suplentes.
- En `CARPETA_SALIDA` quedan `discipline_players.csv` y `discipline_teams.csv`: cada predicción con lo que pasó. En la de
  jugadores, `p_old` y `p_new` son antes y ahora con la alineación; `p_old_early` y `p_new_early`, sin ella.
- Los tres dossiers reales se hicieron con el guion de trabajo de la rama del dossier (`make_dossier_football.py`:
  cuotas guardadas, sin red), una vez desde el árbol de `main` y otra desde el de esta rama, y se compararon fila por
  fila por su clave de mercado.
- La partición de la mejora de la tarjeta, la prueba del freno y la de los suplentes se hicieron con guiones de trabajo
  que no están en el repositorio: usan la fórmula publicada con otra constante y el modelo nuevo con y sin contexto,
  sobre las mismas entradas que recibe el análisis. Esas entradas se capturaron otra vez sobre `main` en `ce890dd`: son
  iguales a las de antes en los 302 partidos (solo cambia el ajuste de goles por rival, que aquí no se usa), y la
  partición y la mirada posterior del freno, rehechas, dan los mismos números.
